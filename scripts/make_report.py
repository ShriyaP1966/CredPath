"""Generate CredPath evaluation metrics and figures (`make report`).

    python scripts/make_report.py --dataset taiwan_default --version v1
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from credpath.ml.data import load_dataset_config
from credpath.xai.benchmarks import run_full_evaluation


def main(argv: Sequence[str] | None = None) -> int:
    """Run E1-E5 benchmarks on a verified bundle and emit ``reports/metrics.json``."""
    parser = argparse.ArgumentParser(description="Generate CredPath E1-E5 evaluation report.")
    parser.add_argument("--dataset", default="taiwan_default")
    parser.add_argument("--version", default="v1")
    parser.add_argument("--e1-applicants", type=int, default=40)
    parser.add_argument("--e2-rows", type=int, default=120)
    parser.add_argument("--e3-rows", type=int, default=80)
    parser.add_argument("--seed", type=int, default=20261212)
    args = parser.parse_args(argv)

    root = Path.cwd()
    ds_cfg = load_dataset_config(root / "configs" / "datasets" / f"{args.dataset}.yaml")
    bundle_dir = root / "artifacts" / args.dataset / args.version
    test_path = root / ds_cfg.splits.output_dir / "test.parquet"
    reports_dir = root / "reports"

    metrics = run_full_evaluation(
        bundle_dir=bundle_dir,
        test_split_path=test_path,
        reports_dir=reports_dir,
        e1_applicants=args.e1_applicants,
        e2_rows=args.e2_rows,
        e3_rows=args.e3_rows,
        seed=args.seed,
    )
    e1 = metrics["E1_validity_after_update"]
    e3 = metrics["E3_faithfulness"]
    e4 = metrics["E4_latency_memory"]
    print(f"OK generated {reports_dir / 'metrics.json'} for {args.dataset}/{args.version}")
    print(
        f"  E1 validity: CredPath={e1['credpath_warranty']['eval_validity_mean']} "
        f"vs Naive={e1['naive_nearest_boundary']['eval_validity_mean']}"
    )
    print(
        f"  E3 faithfulness delta: {e3['faithfulness_advantage']:+.4f} "
        f"(top_k={e3['top_k_mean_abs_delta']}, rand={e3['random_k_mean_abs_delta']})"
    )
    print(
        f"  E4 latency p95: fast={e4['fast_path']['p95_ms']}ms, "
        f"slow={e4['slow_path']['p95_ms']}ms, RSS={e4['peak_rss_mb']}MiB"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
