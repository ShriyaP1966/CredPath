"""DEV ONLY: recourse latency on the synthetic test model (until Member 3's bundle exists).

    python -m tests.support.dev_bench [--applicants 40] [--seed 0]     (also: make bench-latency)

Times the full verified recourse call (warranty-aware search + noise + ensemble, through
``RecourseService``) for rejected applicants with a cold cache, then once more with a warm cache,
and compares the 95th percentile with ``recourse.time_budget_seconds`` from ``configs/policy.yaml``.
Exit code 0 when within budget, 1 when over. Memory is not measured here (the API-wide RSS budget is
measured with the real bundle).
"""

from __future__ import annotations

import argparse
import statistics
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from credpath.recourse.plausibility import build_plausibility
from credpath.recourse.service import InMemoryRecourseCache, RecourseAssets, RecourseService
from tests.support.lgbm_stub import StubWorld, build_world

# Default sample size of the benchmark itself (a measurement choice, not a policy value).
DEFAULT_APPLICANTS = 40


@dataclass(frozen=True)
class BenchResult:
    """Timings in seconds and the statuses seen."""

    cold: list[float]
    warm: list[float]
    plausibility_build: float
    statuses: dict[str, int]

    @property
    def cold_p95(self) -> float:
        return float(np.percentile(self.cold, 95))


def measure(world: StubWorld, applicants: int) -> BenchResult:
    """Time ``RecourseService.recourse`` for the first ``applicants`` rejected applicants."""
    start = time.perf_counter()
    build_plausibility(
        world.population,
        world.schema,
        knn_k=world.policy.plausibility.knn_k,
        radius_percentile=world.policy.plausibility.radius_percentile,
    )
    plausibility_build = time.perf_counter() - start

    service = RecourseService(
        RecourseAssets(
            schema=world.schema,
            policy=world.policy,
            predictor=world.predictor,
            ensemble=world.ensemble,
            background=world.population,
            provenance=world.provenance,
        ),
        InMemoryRecourseCache(max_entries=max(applicants, 1)),
    )
    cold: list[float] = []
    warm: list[float] = []
    statuses: Counter[str] = Counter()
    chosen = [world.applicant(i) for i in world.rejected_indices()[:applicants]]
    for applicant in chosen:
        start = time.perf_counter()
        result = service.recourse(applicant)  # type: ignore[arg-type]
        cold.append(time.perf_counter() - start)
        statuses[result.status.value] += 1
    for applicant in chosen:
        start = time.perf_counter()
        service.recourse(applicant)  # type: ignore[arg-type]
        warm.append(time.perf_counter() - start)
    return BenchResult(cold, warm, plausibility_build, dict(statuses))


def main(argv: Sequence[str] | None = None) -> int:
    """Run the benchmark and print a report. Returns 1 when p95 exceeds the policy budget."""
    parser = argparse.ArgumentParser(description="Recourse latency on the synthetic test model.")
    parser.add_argument("--applicants", type=int, default=DEFAULT_APPLICANTS)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    from credpath.common.config import load_policy
    from tests.support.lgbm_stub import POLICY_PATH

    ensemble_size = load_policy(POLICY_PATH).ensemble.warranty_size
    world = build_world(seed=args.seed, ensemble_size=ensemble_size)
    result = measure(world, args.applicants)
    budget = world.policy.recourse.time_budget_seconds

    def row(label: str, values: list[float], unit: float, suffix: str) -> str:
        return (
            f"{label:<28} p50 {np.percentile(values, 50) * unit:8.2f} {suffix} | "
            f"p95 {np.percentile(values, 95) * unit:8.2f} {suffix} | "
            f"max {max(values) * unit:8.2f} {suffix} | "
            f"mean {statistics.fmean(values) * unit:8.2f} {suffix}"
        )

    print(
        f"Recourse latency on the SYNTHETIC test model: {len(result.cold)} rejected applicants, "
        f"ensemble K={len(world.ensemble)}, noise samples N={world.policy.warranty.n_noise}"
    )
    print(
        f"plausibility build ({len(world.population)} background rows): "
        f"{result.plausibility_build:.2f} s (once per bundle, not per request)"
    )
    print(row("cold (search + warranty)", result.cold, 1.0, "s "))
    print(row("cached repeat", result.warm, 1000.0, "ms"))
    print(f"statuses: {result.statuses}")
    verdict = "PASS" if result.cold_p95 < budget else "FAIL"
    print(
        f"budget recourse.time_budget_seconds = {budget:g} s -> {verdict} "
        f"(cold p95 {result.cold_p95:.2f} s)"
    )
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
