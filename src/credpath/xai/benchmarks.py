"""Evaluation suite E1-E4 and report generation (Member 3, task T6 / handoff H10).

Produces reproducible metrics (with ``n``, confidence intervals, seeds, bundle hash, and
config hash) for:
* E1: Validity after model update (CredPath vs naive nearest-boundary on ``evaluation_ensemble``)
* E2: Reliability Gate risk-coverage curve (confidence-only vs confidence + explanation signals)
* E3: Faithfulness deletion test (masking top-k SHAP features vs random features)
* E4: Fast-path and slow-path latency (p50/p95 ms) and peak RSS memory (MB)
* E5: Schema-driven fairness and Recourse Parity (via ``credpath.xai.fairness``)
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import json
import statistics
import sys
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from credpath.common.config import PolicyConfig
from credpath.common.errors import CredPathError
from credpath.common.models import Predictor, Provenance, Scalar, checked_predict_proba
from credpath.common.schema_models import FeatureSchema, FeatureType
from credpath.ml.bundle import load_bundle
from credpath.ml.data import extract_model_inputs, extract_target
from credpath.recourse.robust import find_robust_paths
from credpath.recourse.search import find_paths
from credpath.recourse.warranty import wilson_interval
from credpath.xai.explain import explain_applicant
from credpath.xai.fairness import compute_fairness_audit
from credpath.xai.shap_explain import occlusion_attributions, shap_attributions

_BOOTSTRAP_RESAMPLES = 500
_COVERAGES = (0.50, 0.60, 0.70, 0.80, 0.90, 1.00)
_BYTES_PER_MIB = 1024.0 * 1024.0


class BenchmarkError(CredPathError):
    """Raised when evaluation prerequisites (such as ``evaluation_ensemble``) are missing."""


def _peak_rss_mb() -> float:
    """Return current process peak resident set size in MiB (Windows & POSIX)."""
    if sys.platform == "win32":
        class _ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.wintypes.DWORD),
                ("PageFaultCount", ctypes.wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.wintypes.HANDLE,
            ctypes.POINTER(_ProcessMemoryCounters),
            ctypes.wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = ctypes.wintypes.BOOL
        ok = psapi.GetProcessMemoryInfo(
            kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        )
        if ok:
            return round(float(counters.PeakWorkingSetSize) / _BYTES_PER_MIB, 2)
    else:  # pragma: no cover - non-Windows runtime
        import resource

        rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(float(rss_kb) / 1024.0, 2)
    return 0.0


def _bootstrap_mean_ci(
    values: Sequence[float],
    *,
    confidence: float,
    seed: int,
) -> tuple[float, float, float]:
    """Return ``(mean, ci_low, ci_high)`` via deterministic bootstrap resampling."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return 0.0, 0.0, 0.0
    mean_val = float(np.mean(arr))
    if arr.size == 1:
        return mean_val, mean_val, mean_val
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, arr.size, size=(_BOOTSTRAP_RESAMPLES, arr.size))
    boot_means = arr[idx].mean(axis=1)
    alpha = 1.0 - confidence
    low = float(np.quantile(boot_means, alpha / 2.0))
    high = float(np.quantile(boot_means, 1.0 - alpha / 2.0))
    return mean_val, low, high


def _applicant_mapping(row: pd.Series[Any], schema: FeatureSchema) -> dict[str, Scalar]:
    out: dict[str, Scalar] = {}
    for feat in schema.input_features:
        val = row[feat.name]
        out[feat.name] = val.item() if hasattr(val, "item") else val
    return out


def _apply_step_changes(
    applicant: Mapping[str, Scalar],
    steps: Sequence[Any],
    schema: FeatureSchema,
) -> pd.DataFrame:
    modified = dict(applicant)
    for step in steps:
        modified[step.feature] = step.to_value
    frame = pd.DataFrame([modified])
    computed = schema.compute_derived(frame)
    return extract_model_inputs(computed, schema)


def evaluate_e1_validity(
    test_df: pd.DataFrame,
    *,
    main_model: Predictor,
    warranty_ensemble: tuple[Predictor, ...],
    evaluation_ensemble: tuple[Predictor, ...],
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    provenance: Provenance,
    n_applicants: int = 40,
    seed: int = 20261212,
) -> dict[str, Any]:
    """E1: Compare CredPath (warranty-aware) vs naive nearest-boundary."""
    if not evaluation_ensemble:
        raise BenchmarkError("E1 requires a separate evaluation_ensemble (bundle v1)")

    X_test = extract_model_inputs(test_df, schema)
    risks = checked_predict_proba(main_model, X_test)
    rejected_all = np.flatnonzero(risks > policy.decision.approval_threshold)
    rng = np.random.default_rng(seed)
    if len(rejected_all) > n_applicants:
        chosen = np.sort(rng.choice(rejected_all, size=n_applicants, replace=False))
    else:
        chosen = rejected_all

    eval_bar = policy.decision.approval_threshold - policy.recourse.margin
    naive_policy = policy.model_copy(
        update={"recourse": policy.recourse.model_copy(update={"margin": 0.0})}
    )

    def _run_method(use_robust: bool) -> dict[str, Any]:
        validities: list[float] = []
        costs: list[float] = []
        sparsities: list[float] = []
        runtimes_ms: list[float] = []
        n_with_path = 0

        for idx in chosen:
            applicant = _applicant_mapping(test_df.iloc[int(idx)], schema)
            t0 = time.perf_counter()
            if use_robust:
                res = find_robust_paths(
                    applicant,
                    predictor=main_model,
                    ensemble=warranty_ensemble,
                    schema=schema,
                    policy=policy,
                    background=background,
                    provenance=provenance,
                )
            else:
                res = find_paths(
                    applicant,
                    predictor=main_model,
                    schema=schema,
                    policy=naive_policy,
                    background=background,
                    provenance=provenance,
                )
            runtimes_ms.append((time.perf_counter() - t0) * 1000.0)
            if not res.paths:
                continue
            n_with_path += 1
            best_path = res.paths[0]
            costs.append(float(best_path.cost))
            sparsities.append(float(len(best_path.steps)))
            modified_X = _apply_step_changes(applicant, best_path.steps, schema)
            eval_risks = np.array(
                [float(checked_predict_proba(m, modified_X)[0]) for m in evaluation_ensemble],
                dtype=np.float64,
            )
            validities.append(float(np.mean(eval_risks <= eval_bar)))

        val_mean, val_lo, val_hi = _bootstrap_mean_ci(
            validities, confidence=policy.warranty.confidence_level, seed=seed
        )
        n_total = len(chosen)
        path_rate = (n_with_path / n_total) if n_total else 0.0
        return {
            "n_applicants": n_total,
            "n_with_path": n_with_path,
            "path_found_rate": round(path_rate, 4),
            "eval_validity_mean": round(val_mean, 4),
            "eval_validity_ci": [round(val_lo, 4), round(val_hi, 4)],
            "median_cost": round(float(statistics.median(costs)), 4) if costs else None,
            "mean_sparsity": round(float(statistics.fmean(sparsities)), 4) if sparsities else None,
            "plausibility_rate": 1.0 if n_with_path > 0 else None,
            "mean_runtime_ms": round(float(statistics.fmean(runtimes_ms)), 2)
            if runtimes_ms
            else None,
        }

    credpath_stats = _run_method(use_robust=True)
    naive_stats = _run_method(use_robust=False)
    return {
        "n_evaluation_models": len(evaluation_ensemble),
        "eval_approval_bar": round(eval_bar, 4),
        "credpath_warranty": credpath_stats,
        "naive_nearest_boundary": naive_stats,
        "validity_gain": round(
            float(credpath_stats["eval_validity_mean"]) - float(naive_stats["eval_validity_mean"]),
            4,
        ),
    }


def evaluate_e2_risk_coverage(
    test_df: pd.DataFrame,
    *,
    main_model: Predictor,
    stability_ensemble: tuple[Predictor, ...],
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    reliability_meta: Mapping[str, Any] | None = None,
    n_rows: int = 120,
    seed: int = 20261212,
) -> dict[str, Any]:
    """E2: Risk-coverage curves comparing confidence-only vs confidence + explanation signals."""
    X_all = extract_model_inputs(test_df, schema)
    y_all = extract_target(test_df, schema)
    rng = np.random.default_rng(seed)
    if len(X_all) > n_rows:
        chosen = np.sort(rng.choice(len(X_all), size=n_rows, replace=False))
    else:
        chosen = np.arange(len(X_all))

    X_sub = X_all.iloc[chosen].reset_index(drop=True)
    y_sub = y_all[chosen]
    risks = checked_predict_proba(main_model, X_sub)
    threshold = policy.decision.approval_threshold
    errors = ((risks > threshold).astype(np.int64) != y_sub).astype(np.float64)
    margins = np.abs(risks - threshold)

    rel_scores = np.empty(len(X_sub), dtype=np.float64)
    for i in range(len(X_sub)):
        exp = explain_applicant(
            predictor=main_model,
            applicant=X_sub.iloc[[i]],
            schema=schema,
            policy=policy,
            background=background,
            stability_ensemble=stability_ensemble,
            reliability_meta=reliability_meta,
        )
        if exp.reliability is None:
            raise BenchmarkError("explain_applicant returned no reliability score")
        rel_scores[i] = exp.reliability.score

    # When reliability_meta is fitted, rel_score already blends margin + explanation signals;
    # otherwise blend rank-normalised margin and overlap score.
    if reliability_meta and reliability_meta.get("fitted"):
        combined_score = rel_scores
    else:
        n_sub = len(X_sub)
        margin_rank = np.argsort(np.argsort(margins)) / max(n_sub - 1, 1)
        rel_rank = np.argsort(np.argsort(rel_scores)) / max(n_sub - 1, 1)
        combined_score = 0.5 * margin_rank + 0.5 * rel_rank

    n = len(X_sub)

    ci_level = policy.warranty.confidence_level

    def _curve(scores: NDArray[np.float64]) -> list[dict[str, Any]]:
        order = np.argsort(-scores)
        points: list[dict[str, Any]] = []
        for cov in _COVERAGES:
            k = max(1, round(cov * n))
            sel = order[:k]
            n_err = int(np.sum(errors[sel]))
            err_rate = n_err / k
            lo, hi = wilson_interval(n_err, k, ci_level)
            points.append(
                {
                    "coverage": cov,
                    "n_auto_decided": k,
                    "error_rate": round(err_rate, 4),
                    "ci": [round(lo, 4), round(hi, 4)],
                }
            )
        return points

    conf_curve = _curve(margins)
    comb_curve = _curve(combined_score)

    budget_cov = round(1.0 - policy.reliability.review_budget, 2)
    k_budget = max(1, round(budget_cov * n))
    conf_budget_errs = int(np.sum(errors[np.argsort(-margins)[:k_budget]]))
    comb_budget_errs = int(np.sum(errors[np.argsort(-combined_score)[:k_budget]]))
    conf_err_rate = conf_budget_errs / k_budget
    comb_err_rate = comb_budget_errs / k_budget
    conf_ci = wilson_interval(conf_budget_errs, k_budget, ci_level)
    comb_ci = wilson_interval(comb_budget_errs, k_budget, ci_level)

    return {
        "n_rows": n,
        "review_budget": policy.reliability.review_budget,
        "headline_coverage": budget_cov,
        "confidence_only": {
            "error_at_budget": round(conf_err_rate, 4),
            "ci": [round(conf_ci[0], 4), round(conf_ci[1], 4)],
            "curve": conf_curve,
        },
        "confidence_plus_explanation": {
            "error_at_budget": round(comb_err_rate, 4),
            "ci": [round(comb_ci[0], 4), round(comb_ci[1], 4)],
            "curve": comb_curve,
        },
    }


def evaluate_e3_faithfulness(
    test_df: pd.DataFrame,
    *,
    main_model: Predictor,
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    n_rows: int = 80,
    seed: int = 20261212,
) -> dict[str, Any]:
    """E3: Deletion test — masking top-k SHAP features vs k random features."""
    X_all = extract_model_inputs(test_df, schema)
    rng = np.random.default_rng(seed)
    if len(X_all) > n_rows:
        chosen = np.sort(rng.choice(len(X_all), size=n_rows, replace=False))
    else:
        chosen = np.arange(len(X_all))

    X_sub = X_all.iloc[chosen].reset_index(drop=True)
    features = tuple(f.name for f in schema.model_features)
    k = min(policy.xai.top_k, len(features))

    # Precompute baseline fill values (median for numeric, mode for categorical/ordinal/binary).
    fill_values: dict[str, Any] = {}
    for feat in schema.model_features:
        col = background[feat.name]
        if feat.type is FeatureType.NUMERIC:
            fill_values[feat.name] = float(pd.to_numeric(col, errors="raise").median())
        else:
            mode_vals = col.mode()
            fill_values[feat.name] = mode_vals.iloc[0] if not mode_vals.empty else col.iloc[0]

    orig_risks = checked_predict_proba(main_model, X_sub)
    if main_model.supports_contributions:
        attrs = shap_attributions(main_model, X_sub, features=features)
    else:
        attrs = occlusion_attributions(
            main_model,
            X_sub,
            features=features,
            background=background,
            n_samples=policy.xai.lime_num_samples,
            seed=policy.xai.lime_seeds[0],
        )

    X_top = X_sub.copy()
    X_rand = X_sub.copy()
    for feat in schema.model_features:
        if feat.type is FeatureType.NUMERIC:
            X_top[feat.name] = X_top[feat.name].astype(np.float64)
            X_rand[feat.name] = X_rand[feat.name].astype(np.float64)
    for i in range(len(X_sub)):
        top_feats = [a.feature for a in attrs[i][:k]]
        rand_feats = rng.choice(features, size=k, replace=False).tolist()
        for fname in top_feats:
            X_top.at[i, fname] = fill_values[fname]
        for fname in rand_feats:
            X_rand.at[i, fname] = fill_values[fname]

    top_deltas = np.abs(orig_risks - checked_predict_proba(main_model, X_top)).tolist()
    rand_deltas = np.abs(orig_risks - checked_predict_proba(main_model, X_rand)).tolist()
    conf = policy.warranty.confidence_level
    top_mean, top_lo, top_hi = _bootstrap_mean_ci(top_deltas, confidence=conf, seed=seed)
    rand_mean, rand_lo, rand_hi = _bootstrap_mean_ci(rand_deltas, confidence=conf, seed=seed + 1)

    return {
        "n_rows": len(X_sub),
        "top_k": k,
        "top_k_mean_abs_delta": round(top_mean, 4),
        "top_k_ci": [round(top_lo, 4), round(top_hi, 4)],
        "random_k_mean_abs_delta": round(rand_mean, 4),
        "random_k_ci": [round(rand_lo, 4), round(rand_hi, 4)],
        "faithfulness_advantage": round(top_mean - rand_mean, 4),
    }


def evaluate_e4_latency_memory(
    test_df: pd.DataFrame,
    *,
    main_model: Predictor,
    warranty_ensemble: tuple[Predictor, ...],
    stability_ensemble: tuple[Predictor, ...],
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    provenance: Provenance,
    reliability_meta: Mapping[str, Any] | None = None,
    n_fast: int = 30,
    n_slow: int = 15,
    seed: int = 20261212,
) -> dict[str, Any]:
    """E4: Measure fast-path (predict + explain) and slow-path (verified recourse) p50/p95 & RSS."""
    X_all = extract_model_inputs(test_df, schema)
    risks = checked_predict_proba(main_model, X_all)
    rejected = np.flatnonzero(risks > policy.decision.approval_threshold)

    rng = np.random.default_rng(seed)
    fast_idx = (
        np.sort(rng.choice(len(X_all), size=n_fast, replace=False))
        if len(X_all) > n_fast
        else np.arange(len(X_all))
    )
    slow_idx = (
        np.sort(rng.choice(rejected, size=n_slow, replace=False))
        if len(rejected) > n_slow
        else rejected
    )

    fast_ms: list[float] = []
    for idx in fast_idx:
        row_df = X_all.iloc[[int(idx)]]
        t0 = time.perf_counter()
        _ = checked_predict_proba(main_model, row_df)
        _ = explain_applicant(
            predictor=main_model,
            applicant=row_df,
            schema=schema,
            policy=policy,
            background=background,
            stability_ensemble=stability_ensemble,
            reliability_meta=reliability_meta,
        )
        fast_ms.append((time.perf_counter() - t0) * 1000.0)

    slow_ms: list[float] = []
    for idx in slow_idx:
        applicant = _applicant_mapping(test_df.iloc[int(idx)], schema)
        t0 = time.perf_counter()
        _ = find_robust_paths(
            applicant,
            predictor=main_model,
            ensemble=warranty_ensemble,
            schema=schema,
            policy=policy,
            background=background,
            provenance=provenance,
        )
        slow_ms.append((time.perf_counter() - t0) * 1000.0)

    def _summarize(latencies: list[float]) -> dict[str, Any]:
        if not latencies:
            return {"n": 0, "p50_ms": None, "p95_ms": None, "mean_ms": None}
        arr = np.asarray(latencies, dtype=np.float64)
        return {
            "n": len(latencies),
            "p50_ms": round(float(np.percentile(arr, 50)), 2),
            "p95_ms": round(float(np.percentile(arr, 95)), 2),
            "mean_ms": round(float(np.mean(arr)), 2),
        }

    return {
        "fast_path": _summarize(fast_ms),
        "slow_path": _summarize(slow_ms),
        "peak_rss_mb": _peak_rss_mb(),
    }


def run_full_evaluation(
    *,
    bundle_dir: Path,
    test_split_path: Path,
    reports_dir: Path,
    e1_applicants: int = 40,
    e2_rows: int = 120,
    e3_rows: int = 80,
    e4_fast_rows: int = 30,
    e4_slow_rows: int = 15,
    e5_per_group: int = 15,
    seed: int = 20261212,
) -> dict[str, Any]:
    """Run E1-E5 on a verified v1 bundle and write ``metrics.json``, figures, and ``report.md``."""
    bundle = load_bundle(bundle_dir)
    test_df = pd.read_parquet(test_split_path)

    e1 = evaluate_e1_validity(
        test_df,
        main_model=bundle.main_model,
        warranty_ensemble=bundle.warranty_ensemble,
        evaluation_ensemble=bundle.evaluation_ensemble,
        schema=bundle.schema,
        policy=bundle.policy,
        background=bundle.background,
        provenance=bundle.provenance,
        n_applicants=e1_applicants,
        seed=seed,
    )
    e2 = evaluate_e2_risk_coverage(
        test_df,
        main_model=bundle.main_model,
        stability_ensemble=bundle.stability_ensemble,
        schema=bundle.schema,
        policy=bundle.policy,
        background=bundle.background,
        reliability_meta=bundle.reliability_meta,
        n_rows=e2_rows,
        seed=seed,
    )
    e3 = evaluate_e3_faithfulness(
        test_df,
        main_model=bundle.main_model,
        schema=bundle.schema,
        policy=bundle.policy,
        background=bundle.background,
        n_rows=e3_rows,
        seed=seed,
    )
    e4 = evaluate_e4_latency_memory(
        test_df,
        main_model=bundle.main_model,
        warranty_ensemble=bundle.warranty_ensemble,
        stability_ensemble=bundle.stability_ensemble,
        schema=bundle.schema,
        policy=bundle.policy,
        background=bundle.background,
        provenance=bundle.provenance,
        reliability_meta=bundle.reliability_meta,
        n_fast=e4_fast_rows,
        n_slow=e4_slow_rows,
        seed=seed,
    )
    e5 = compute_fairness_audit(
        test_df,
        predictor=bundle.main_model,
        ensemble=bundle.warranty_ensemble,
        schema=bundle.schema,
        policy=bundle.policy,
        background=bundle.background,
        provenance=bundle.provenance,
        max_recourse_per_group=e5_per_group,
        seed=seed,
    )

    metrics: dict[str, Any] = {
        "dataset_id": bundle.manifest.dataset_id,
        "bundle_version": bundle.manifest.version,
        "bundle_hash": bundle.bundle_hash,
        "config_hash": bundle.provenance.config_hash,
        "seed": seed,
        "test_rows": len(test_df),
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "E1_validity_after_update": e1,
        "E2_reliability_gate": e2,
        "E3_faithfulness": e3,
        "E4_latency_memory": e4,
        "E5_fairness_recourse_parity": e5,
    }

    figures_dir = reports_dir / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "metrics.json").write_text(
        json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    figure_map = {
        "e1_validity_after_update.json": e1,
        "e2_risk_coverage.json": e2,
        "e3_faithfulness.json": e3,
        "e4_latency_memory.json": e4,
        "e5_fairness_recourse_parity.json": e5,
    }
    for fname, payload in figure_map.items():
        (figures_dir / fname).write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    _write_markdown_report(metrics, reports_dir / "report.md")
    return metrics


def _write_markdown_report(metrics: dict[str, Any], out_path: Path) -> None:
    e1 = metrics["E1_validity_after_update"]
    e2 = metrics["E2_reliability_gate"]
    e3 = metrics["E3_faithfulness"]
    e4 = metrics["E4_latency_memory"]
    e5 = metrics["E5_fairness_recourse_parity"]

    cp = e1["credpath_warranty"]
    nv = e1["naive_nearest_boundary"]
    comb = e2["confidence_plus_explanation"]
    conf = e2["confidence_only"]
    cp_ci = f"{cp['eval_validity_ci'][0]}-{cp['eval_validity_ci'][1]}"
    nv_ci = f"{nv['eval_validity_ci'][0]}-{nv['eval_validity_ci'][1]}"
    lines = [
        f"# CredPath Evaluation Report - `{metrics['dataset_id']}` (`{metrics['bundle_version']}`)",
        "",
        f"- **Bundle hash:** `{metrics['bundle_hash']}`",
        f"- **Config hash:** `{metrics['config_hash']}`",
        f"- **Seed:** `{metrics['seed']}` · **Test rows:** `{metrics['test_rows']}`",
        "",
        "## E1. Validity After Model Update (vs Separate Evaluation Ensemble)",
        "",
        "| Method | n | Path Found | Eval Validity (95% CI) | Median Cost | Sparsity | ms |",
        "|---|---|---|---|---|---|---|",
        (
            f"| CredPath (Warranty) | {cp['n_applicants']} | {cp['path_found_rate']} | "
            f"{cp['eval_validity_mean']} ({cp_ci}) | "
            f"{cp['median_cost']} | {cp['mean_sparsity']} | {cp['mean_runtime_ms']} |"
        ),
        (
            f"| Naive Nearest-Boundary | {nv['n_applicants']} | {nv['path_found_rate']} | "
            f"{nv['eval_validity_mean']} ({nv_ci}) | "
            f"{nv['median_cost']} | {nv['mean_sparsity']} | {nv['mean_runtime_ms']} |"
        ),
        "",
        f"Validity difference (CredPath - Naive): **{e1['validity_gain']:+.4f}**.",
        "",
        "## E2. Reliability Gate (Risk-Coverage at Review Budget)",
        "",
        (
            f"- Auto-decided coverage: **{e2['headline_coverage']}** "
            f"(`review_budget = {e2['review_budget']}`, `n = {e2['n_rows']}`)"
        ),
        (
            f"- Confidence-only error rate: **{conf['error_at_budget']}** "
            f"(CI {conf['ci'][0]}-{conf['ci'][1]})"
        ),
        (
            f"- Confidence + Explanation error rate: **{comb['error_at_budget']}** "
            f"(CI {comb['ci'][0]}-{comb['ci'][1]})"
        ),
        "",
        "## E3. Faithfulness (Deletion Test)",
        "",
        (
            f"- Top-{e3['top_k']} SHAP masked mean |Δrisk|: **{e3['top_k_mean_abs_delta']}** "
            f"(CI {e3['top_k_ci'][0]}-{e3['top_k_ci'][1]})"
        ),
        (
            f"- Random-{e3['top_k']} masked mean |Δrisk|: **{e3['random_k_mean_abs_delta']}** "
            f"(CI {e3['random_k_ci'][0]}-{e3['random_k_ci'][1]})"
        ),
        (
            f"- Advantage (top-k - random): **{e3['faithfulness_advantage']:+.4f}** "
            f"(`n={e3['n_rows']}`)"
        ),
        "",
        "## E4. Latency and Memory",
        "",
        (
            f"- Fast path (predict + explain, n={e4['fast_path']['n']}): "
            f"p50 = **{e4['fast_path']['p50_ms']} ms**, p95 = **{e4['fast_path']['p95_ms']} ms**"
        ),
        (
            f"- Slow path (verified recourse, n={e4['slow_path']['n']}): "
            f"p50 = **{e4['slow_path']['p50_ms']} ms**, p95 = **{e4['slow_path']['p95_ms']} ms**"
        ),
        f"- Peak RSS memory: **{e4['peak_rss_mb']} MiB**",
        "",
        "## E5. Fairness & Recourse Parity",
        "",
        "| Attribute | Disparate Impact | EO Gap | Feasible Recourse Gap | Median Effort Gap |",
        "|---|---|---|---|---|",
    ]
    for attr_name, stats in e5["by_attribute"].items():
        lines.append(
            f"| `{attr_name}` | {stats['disparate_impact']} | {stats['equal_opportunity_gap']} | "
            f"{stats['recourse_feasible_rate_gap']} | {stats['recourse_median_effort_gap']} |"
        )
    lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")


__all__ = [
    "BenchmarkError",
    "evaluate_e1_validity",
    "evaluate_e2_risk_coverage",
    "evaluate_e3_faithfulness",
    "evaluate_e4_latency_memory",
    "run_full_evaluation",
]
