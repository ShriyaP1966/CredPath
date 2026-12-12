"""CLI: measure explanation quality and Reliability Gate behaviour on a held-out split.

    python -m credpath.xai.evaluate --bundle artifacts/taiwan_default/v0 \
        --split data/processed/taiwan_default/test.parquet --limit 100

Writes ``reports/xai_metrics.json``, which is the only source for numbers quoted in
``reports/m3-status.md``. Nothing here is a policy decision: the bundle's own policy supplies the
threshold, top-k, seeds and budgets, and the split is the untouched test split.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from credpath.common.models import checked_predict_proba
from credpath.ml.bundle import load_bundle
from credpath.ml.data import extract_model_inputs
from credpath.xai.explain import explain_applicant

DEFAULT_OUTPUT = Path(__file__).resolve().parents[3] / "reports" / "xai_metrics.json"


def evaluate_split(
    bundle_dir: Path,
    split_path: Path,
    *,
    limit: int,
    output: Path,
) -> dict[str, Any]:
    """Explain the first ``limit`` rejected applicants of a split and summarise the results."""
    bundle = load_bundle(bundle_dir)
    frame = pd.read_parquet(split_path)
    inputs = extract_model_inputs(frame, bundle.schema)
    risks = checked_predict_proba(bundle.main_model, inputs)
    threshold = bundle.policy.decision.approval_threshold
    rejected = np.flatnonzero(risks > threshold)[:limit]

    scores: list[float] = []
    agreements: list[float] = []
    durations_ms: list[float] = []
    top_features: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    unstable = 0

    for index in rejected:
        started = time.perf_counter()
        explanation = explain_applicant(
            predictor=bundle.main_model,
            applicant=inputs.iloc[[int(index)]],
            schema=bundle.schema,
            policy=bundle.policy,
            background=bundle.background,
            stability_ensemble=bundle.stability_ensemble,
            reliability_meta=bundle.reliability_meta,
        )
        durations_ms.append((time.perf_counter() - started) * 1000.0)
        if explanation.reliability is None:
            raise ValueError("explain_applicant returned no reliability score")
        scores.append(explanation.reliability.score)
        if explanation.agreement is not None:
            agreements.append(explanation.agreement)
        unstable += int(not explanation.reliability.stable)
        top_features[explanation.attributions[0].feature] += 1
        reasons.update(reason.key for reason in explanation.reason_keys)

    metrics: dict[str, Any] = {
        "bundle": {
            "dataset_id": bundle.manifest.dataset_id,
            "version": bundle.manifest.version,
            "bundle_hash": bundle.bundle_hash,
            "warranty_models": len(bundle.warranty_ensemble),
            "stability_models": len(bundle.stability_ensemble),
            "background_rows": len(bundle.background),
            "calibration_scope": "per_model",
        },
        "split": split_path.as_posix(),
        "approval_threshold": threshold,
        "rejected_applicants_in_split": int(np.count_nonzero(risks > threshold)),
        "explained": len(rejected),
        "reliability": {
            "min": min(scores) if scores else None,
            "mean": statistics.fmean(scores) if scores else None,
            "max": max(scores) if scores else None,
            "unstable": unstable,
            "unstable_share": (unstable / len(scores)) if scores else None,
            "review_budget": bundle.policy.reliability.review_budget,
            "top_k": bundle.policy.xai.top_k,
        },
        "agreement": {
            "mean": statistics.fmean(agreements) if agreements else None,
            "min": min(agreements) if agreements else None,
            "max": max(agreements) if agreements else None,
        },
        "reason_counts": dict(sorted(reasons.items())),
        "top_feature_counts": dict(sorted(top_features.items())),
        "latency_ms": {
            "mean": statistics.fmean(durations_ms) if durations_ms else None,
            "min": min(durations_ms) if durations_ms else None,
            "max": max(durations_ms) if durations_ms else None,
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return metrics


def main(argv: Sequence[str] | None = None) -> int:
    """Run the evaluation and print a one-screen summary."""
    parser = argparse.ArgumentParser(description="Measure XAI/reliability metrics on a split.")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    metrics = evaluate_split(args.bundle, args.split, limit=args.limit, output=args.output)
    reliability = metrics["reliability"]
    print(
        f"OK explained {metrics['explained']}/{metrics['rejected_applicants_in_split']} rejected "
        f"applicants | stable {1 - reliability['unstable_share']:.2%} "
        f"| mean reliability {reliability['mean']:.3f} "
        f"| mean latency {metrics['latency_ms']['mean']:.1f} ms"
    )
    print(f"  wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
