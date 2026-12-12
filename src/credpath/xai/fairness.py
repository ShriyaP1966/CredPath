"""Schema-driven fairness and Recourse Parity audit (Member 3, E5).

Protected attributes are read strictly from ``schema.protected_features`` (never hardcoded).
Every group reports sample count ``n``, Wilson 95% confidence intervals, and an explicit
``small_sample_warning`` whenever ``n < 30`` so tiny subgroups are never over-interpreted.
"""

from __future__ import annotations

import statistics
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from credpath.common.config import PolicyConfig
from credpath.common.models import Predictor, Provenance, RecourseStatus, checked_predict_proba
from credpath.common.schema_models import FeatureSchema, FeatureSpec, FeatureType
from credpath.ml.data import extract_model_inputs, extract_target
from credpath.recourse.robust import find_robust_paths
from credpath.recourse.warranty import wilson_interval

_MIN_RELIABLE_GROUP_N = 30
_NUMERIC_BINS = 3


def _group_series(frame: pd.DataFrame, feature: FeatureSpec) -> pd.Series[Any]:
    """Map one protected column to readable group labels."""
    series = frame[feature.name]
    if feature.type is FeatureType.NUMERIC:
        numeric = pd.to_numeric(series, errors="coerce")
        try:
            binned = pd.qcut(numeric, q=_NUMERIC_BINS, duplicates="drop")
            return binned.astype(str)
        except ValueError:
            median = float(numeric.median())
            return pd.Series(
                np.where(numeric <= median, f"<= {median:.1f}", f"> {median:.1f}"),
                index=frame.index,
            )
    return series.astype(str)


def _applicant_dict(row: pd.Series[Any], schema: FeatureSchema) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for feat in schema.input_features:
        val = row[feat.name]
        out[feat.name] = val.item() if hasattr(val, "item") else val
    return out


def compute_fairness_audit(
    frame: pd.DataFrame,
    *,
    predictor: Predictor,
    ensemble: tuple[Predictor, ...],
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    provenance: Provenance,
    max_recourse_per_group: int = 15,
    seed: int = 20261212,
) -> dict[str, Any]:
    """Compute E5 fairness metrics and Recourse Parity across all schema protected attributes.

    Args:
        frame: Test split DataFrame containing protected columns, inputs, and target.
        predictor: Calibrated main ``Predictor``.
        ensemble: Warranty ensemble predictors for Recourse Parity checks.
        schema: Feature schema supplying ``protected_features`` and ``input_features``.
        policy: Policy supplying ``decision.approval_threshold`` and warranty params.
        background: Bundle background rows for recourse plausibility.
        provenance: Bundle provenance.
        max_recourse_per_group: Deterministic cap on rejected rows audited per group.
        seed: Seed for deterministic subgroup sampling.

    Returns:
        Structured dictionary with per-attribute group metrics, disparate impact,
        equal-opportunity gap, and Recourse Parity stats.
    """
    X_model = extract_model_inputs(frame, schema)
    y_true = extract_target(frame, schema)
    risks = checked_predict_proba(predictor, X_model)
    threshold = policy.decision.approval_threshold
    approved = risks <= threshold
    # Positive favourable outcome is non-default (y_true == 0) getting approved.
    favorable_true = y_true == 0

    rng = np.random.default_rng(seed)
    ci_level = policy.warranty.confidence_level
    attributes_report: dict[str, Any] = {}

    for feat in schema.protected_features:
        if feat.name not in frame.columns:
            continue
        labels = _group_series(frame, feat)
        groups_out: list[dict[str, Any]] = []
        reliable_approval_rates: list[float] = []
        reliable_tprs: list[float] = []
        reliable_recourse_rates: list[float] = []
        reliable_efforts: list[float] = []

        for group_label in sorted(labels.unique().tolist()):
            mask: NDArray[np.bool_] = (labels == group_label).to_numpy(dtype=bool)
            n_group = int(np.count_nonzero(mask))
            if n_group == 0:
                continue
            n_app = int(np.count_nonzero(approved[mask]))
            app_rate = n_app / n_group
            app_ci_low, app_ci_high = wilson_interval(n_app, n_group, ci_level)

            fav_mask = mask & favorable_true
            n_fav = int(np.count_nonzero(fav_mask))
            if n_fav > 0:
                n_fav_app = int(np.count_nonzero(approved[fav_mask]))
                tpr: float | None = n_fav_app / n_fav
                tpr_ci = wilson_interval(n_fav_app, n_fav, ci_level)
            else:
                tpr = None
                tpr_ci = (0.0, 1.0)

            rejected_indices = np.flatnonzero(mask & (~approved))
            n_rejected = len(rejected_indices)
            if n_rejected > max_recourse_per_group:
                sampled_rej = np.sort(
                    rng.choice(rejected_indices, size=max_recourse_per_group, replace=False)
                )
            else:
                sampled_rej = rejected_indices

            n_feasible = 0
            efforts: list[float] = []
            for idx in sampled_rej:
                applicant = _applicant_dict(frame.iloc[int(idx)], schema)
                res = find_robust_paths(
                    applicant,
                    predictor=predictor,
                    ensemble=ensemble,
                    schema=schema,
                    policy=policy,
                    background=background,
                    provenance=provenance,
                )
                if res.status is RecourseStatus.FEASIBLE and res.paths:
                    n_feasible += 1
                    efforts.append(float(res.paths[0].cost))
                elif res.paths:
                    efforts.append(float(res.paths[0].cost))

            n_audited = len(sampled_rej)
            rec_rate = (n_feasible / n_audited) if n_audited > 0 else None
            rec_ci = wilson_interval(n_feasible, n_audited, ci_level) if n_audited > 0 else None
            med_effort = float(statistics.median(efforts)) if efforts else None

            small_warn = n_group < _MIN_RELIABLE_GROUP_N
            if not small_warn:
                reliable_approval_rates.append(app_rate)
                if tpr is not None:
                    reliable_tprs.append(tpr)
                if rec_rate is not None:
                    reliable_recourse_rates.append(rec_rate)
                if med_effort is not None:
                    reliable_efforts.append(med_effort)

            groups_out.append(
                {
                    "group": group_label,
                    "n": n_group,
                    "small_sample_warning": small_warn,
                    "approval_rate": round(app_rate, 4),
                    "approval_ci": [round(app_ci_low, 4), round(app_ci_high, 4)],
                    "favorable_n": n_fav,
                    "true_positive_approval_rate": round(tpr, 4) if tpr is not None else None,
                    "tpr_ci": (
                        [round(tpr_ci[0], 4), round(tpr_ci[1], 4)] if tpr is not None else None
                    ),
                    "rejected_n": n_rejected,
                    "recourse_audited_n": n_audited,
                    "feasible_recourse_rate": round(rec_rate, 4) if rec_rate is not None else None,
                    "feasible_recourse_ci": (
                        [round(rec_ci[0], 4), round(rec_ci[1], 4)] if rec_ci is not None else None
                    ),
                    "median_recourse_effort": (
                        round(med_effort, 4) if med_effort is not None else None
                    ),
                }
            )

        di: float | None = None
        if len(reliable_approval_rates) >= 2 and max(reliable_approval_rates) > 0:
            di = round(min(reliable_approval_rates) / max(reliable_approval_rates), 4)
        eo_gap = (
            round(max(reliable_tprs) - min(reliable_tprs), 4)
            if len(reliable_tprs) >= 2
            else None
        )
        rec_rate_gap = (
            round(max(reliable_recourse_rates) - min(reliable_recourse_rates), 4)
            if len(reliable_recourse_rates) >= 2
            else None
        )
        effort_gap = (
            round(max(reliable_efforts) - min(reliable_efforts), 4)
            if len(reliable_efforts) >= 2
            else None
        )

        attributes_report[feat.name] = {
            "feature_type": feat.type.value,
            "groups": groups_out,
            "disparate_impact": di,
            "equal_opportunity_gap": eo_gap,
            "recourse_feasible_rate_gap": rec_rate_gap,
            "recourse_median_effort_gap": effort_gap,
        }

    return {
        "protected_attributes": list(attributes_report.keys()),
        "min_reliable_group_n": _MIN_RELIABLE_GROUP_N,
        "by_attribute": attributes_report,
    }
