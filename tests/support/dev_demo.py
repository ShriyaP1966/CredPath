"""DEV ONLY: run recourse on the synthetic stub model until Member 3's bundle_v0 exists.

    python -m tests.support.dev_demo [--nth 0] [--seed 0] [--robust]

Prints the ``RecourseResult`` JSON for the Nth rejected synthetic applicant. With ``--robust`` it
uses the warranty-aware search (and a 20-model test ensemble), so every path carries a warranty.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from credpath.common.models import Scalar
from credpath.recourse.demo import run
from credpath.recourse.output import round_result
from credpath.recourse.robust import find_robust_paths
from tests.support.lgbm_stub import build_world


def world_ensemble_size(robust: bool) -> int:
    """Train the warranty ensemble only when it is needed (K from the policy file)."""
    from credpath.common.config import load_policy
    from tests.support.lgbm_stub import POLICY_PATH

    return load_policy(POLICY_PATH).ensemble.warranty_size if robust else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recourse demo on the synthetic stub model.")
    parser.add_argument("--nth", type=int, default=0, help="which rejected applicant (0-based)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--robust", action="store_true", help="compute the warranty")
    args = parser.parse_args(argv)
    world = build_world(seed=args.seed, ensemble_size=world_ensemble_size(args.robust))
    rejected = world.rejected_indices()
    if args.nth >= len(rejected):
        print(f"only {len(rejected)} rejected applicants")
        return 1
    index = rejected[args.nth]
    applicant: dict[str, Scalar] = world.applicant(index)  # type: ignore[assignment]
    if args.robust:
        result = find_robust_paths(
            applicant,
            predictor=world.predictor,
            ensemble=world.ensemble,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )
        print(json.dumps({"applicant_index": index, "applicant": applicant}))
        shown = round_result(result, world.policy.api_guard.output_decimals)
        print(shown.model_dump_json(indent=2))
        return 0
    print(json.dumps({"applicant_index": index, "applicant": applicant}))
    print(
        run(
            applicant,
            predictor=world.predictor,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
