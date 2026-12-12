"""DEV ONLY: compare recourse methods on the SYNTHETIC test model (until Member 3's bundle exists).

    python -m tests.support.dev_bench_recourse [--applicants 40] [--seed 0] [--skip-dice]
                                               [--dice-method random] [--dice-limit-steps 100]
                                               [--bootstrap 200]
                                               [--output PATH]   (also: make bench-recourse)

The default output is build/synthetic/recourse_bench_SYNTHETIC.json.

Runs CredPath, the naive nearest-boundary baseline and (if installed) DiCE on the same rejected
synthetic applicants and scores every path on one yardstick, including "still valid after a model
update" against a **separate** evaluation ensemble retrained on a fresh synthetic draw.

EVERYTHING THIS PRINTS OR WRITES IS LABELLED SYNTHETIC. It is a groundwork check of the machinery,
not a result: the data, the model and the "model update" are made up. It makes no claim about being
better or worse than any method. Real numbers come from Member 3's bundle and ``make report`` (T6).
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from credpath.common.config import load_policy
from credpath.recourse.benchmark import BenchmarkSettings, render_markdown, run_comparison
from credpath.recourse.evaluation import render_table
from credpath.recourse.service import RecourseAssets
from tests.support.lgbm_stub import (
    POLICY_PATH,
    REPO,
    build_evaluation_ensemble,
    build_world,
    model_fingerprint,
)

DATA_LABEL = "SYNTHETIC"
# Benchmark sample sizes (measurement choices, not policy values).
DEFAULT_APPLICANTS = 40
DEFAULT_BOOTSTRAP = 200
# DiCE's own post-hoc sparsity cap (limit_steps_ls) is 10000 and took 76 s for one applicant on the
# synthetic model. On 12 applicants (with each applicant's permitted ranges) the proposals at 100
# and at 1000 were identical while 1000 was about 8 times slower, so 100 is used. The value is
# printed in the method name of every report.
DEFAULT_DICE_LIMIT_STEPS = 100
DEFAULT_OUTPUT = REPO / "build" / "synthetic" / "recourse_bench_SYNTHETIC.json"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the synthetic comparison, print the labelled table and write the labelled JSON."""
    parser = argparse.ArgumentParser(description="SYNTHETIC recourse method comparison.")
    parser.add_argument("--applicants", type=int, default=DEFAULT_APPLICANTS)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--bootstrap", type=int, default=DEFAULT_BOOTSTRAP)
    parser.add_argument("--dice-method", default="random")
    parser.add_argument("--dice-limit-steps", type=int, default=DEFAULT_DICE_LIMIT_STEPS)
    parser.add_argument("--skip-dice", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    policy = load_policy(POLICY_PATH)
    world = build_world(seed=args.seed, ensemble_size=policy.ensemble.warranty_size)
    evaluation = build_evaluation_ensemble(
        world.schema, size=policy.ensemble.evaluation_size, seed=args.seed
    )
    shared = {model_fingerprint(m) for m in world.ensemble} & {
        model_fingerprint(m) for m in evaluation
    }
    if shared:  # never grade your own homework
        raise SystemExit("the evaluation ensemble shares models with the warranty ensemble")

    assets = RecourseAssets(
        schema=world.schema,
        policy=world.policy,
        predictor=world.predictor,
        ensemble=world.ensemble,
        background=world.population,
        provenance=world.provenance,
    )
    applicants = [world.applicant(i) for i in world.rejected_indices()[: args.applicants]]
    print(
        f"*** {DATA_LABEL} DATA: synthetic model, synthetic population, synthetic model update ***"
    )
    result = run_comparison(
        assets,
        evaluation,
        applicants,  # type: ignore[arg-type]
        data_label=DATA_LABEL,
        settings=BenchmarkSettings(
            bootstrap_samples=args.bootstrap,
            seed=args.seed,
            dice_method=args.dice_method,
            dice_limit_steps=args.dice_limit_steps,
            include_dice=not args.skip_dice,
        ),
        ensembles_checked_disjoint=True,  # verified above by model fingerprint
    )
    report, skipped = result.report, result.skipped
    print(render_table(report))
    for note in skipped:
        print(f"[{DATA_LABEL}] {note}")
    print(f"[{DATA_LABEL}] CredPath result statuses: {dict(result.credpath_statuses)}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.loads(report.model_dump_json())
    payload["skipped"] = skipped
    payload["warning"] = f"{DATA_LABEL}: groundwork for the benchmark machinery, not a result"
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"[{DATA_LABEL}] wrote {args.output}")
    markdown = args.output.with_suffix(".md")
    markdown.write_text(render_markdown(result), encoding="utf-8")
    print(f"[{DATA_LABEL}] wrote {markdown} (interpretation paragraph left as TODO)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
