"""DEV ONLY (SYNTHETIC): apply a recourse path to an applicant by hand and score the result.

    python -m tests.support.dev_apply [--nth 0] [--path 0] [--seed 0]
    python -m tests.support.dev_apply --nth 0 --edit balance=100000 --edit has_guarantor=true

Prints the applicant, the edited applicant, the derived values recomputed from the edited inputs
(with an independent scalar check), and the model's risk and decision before and after. This is the
plan's "apply a path by hand" check done against the model directly; the same check through
``POST /v1/decisions`` needs Member 4's API. With ``--edit feature=value`` you make the edits
yourself instead of taking a path.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

import pandas as pd

from credpath.common.config import load_policy
from credpath.common.errors import CredPathError
from credpath.common.models import Scalar
from credpath.common.safe_expr import compile_formula
from credpath.common.schema_models import FeatureSchema, FeatureType
from credpath.recourse.robust import find_robust_paths
from tests.support.lgbm_stub import POLICY_PATH, StubWorld, build_world

LABEL = "SYNTHETIC"


def parse_edit(schema: FeatureSchema, text: str) -> tuple[str, Scalar]:
    """``feature=value`` cast to the feature's type (numbers, true/false, categories)."""
    name, _, raw = text.partition("=")
    feature = schema.feature(name)  # KeyError for an unknown feature
    if feature.type is FeatureType.NUMERIC:
        return name, float(raw)
    if feature.type is FeatureType.BINARY:
        if raw.lower() not in {"true", "false", "1", "0"}:
            raise CredPathError(f"{name}: expected true/false, got {raw!r}")
        return name, raw.lower() in {"true", "1"}
    by_text = {str(c): c for c in feature.categories or ()}
    if raw not in by_text:
        raise CredPathError(f"{name}: {raw!r} is not one of {sorted(by_text)}")
    return name, by_text[raw]


def score(world: StubWorld, values: dict[str, Scalar]) -> tuple[float, str, pd.DataFrame]:
    frame = world.schema.compute_derived(pd.DataFrame([values]))
    risk = float(
        world.predictor.predict_proba(frame[[f.name for f in world.schema.model_features]])[0]
    )
    decision = "approved" if risk <= world.policy.decision.approval_threshold else "rejected"
    return risk, decision, frame


def main(argv: Sequence[str] | None = None) -> int:
    """Apply a path (or your own edits) to a rejected synthetic applicant and show the effect."""
    parser = argparse.ArgumentParser(description="SYNTHETIC: apply a recourse path by hand.")
    parser.add_argument("--nth", type=int, default=0, help="which rejected applicant (0-based)")
    parser.add_argument("--path", type=int, default=0, help="which returned path to apply")
    parser.add_argument("--edit", action="append", default=[], help="feature=value (repeatable)")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    world = build_world(
        seed=args.seed, ensemble_size=load_policy(POLICY_PATH).ensemble.warranty_size
    )
    rejected = world.rejected_indices()
    if args.nth >= len(rejected):
        print(f"only {len(rejected)} rejected applicants")
        return 1
    index = rejected[args.nth]
    applicant: dict[str, Scalar] = world.applicant(index)  # type: ignore[assignment]
    print(f"*** {LABEL} DATA: synthetic model and applicant ***")
    print(f"[{LABEL}] applicant {index}: {json.dumps(applicant)}")

    if args.edit:
        changes = dict(parse_edit(world.schema, e) for e in args.edit)
        source = "your edits"
    else:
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
        if args.path >= len(result.paths):
            print(f"[{LABEL}] status {result.status.value}: only {len(result.paths)} path(s)")
            return 1
        changes = {s.feature: s.to_value for s in result.paths[args.path].steps}
        source = (
            f"path {args.path} (status {result.status.value}, margin used {result.margin_used})"
        )
    edited = {**applicant, **changes}
    print(f"[{LABEL}] applying {source}: {json.dumps(changes)}")
    print(f"[{LABEL}] edited applicant: {json.dumps(edited)}")

    risk_before, decision_before, _ = score(world, applicant)
    risk_after, decision_after, frame = score(world, edited)
    for derived in world.schema.derived_features:
        assert derived.derived is not None
        inputs = {n: float(frame[n].iloc[0]) for n in derived.derived.inputs}
        by_hand = compile_formula(derived.derived.formula, derived.derived.inputs).evaluate(inputs)
        print(
            f"[{LABEL}] derived {derived.name} = {derived.derived.formula} = {by_hand:.4f} "
            f"(model sees {float(frame[derived.name].iloc[0]):.4f})"
        )
    print(f"[{LABEL}] before: risk {risk_before:.3f} -> {decision_before}")
    print(
        f"[{LABEL}] after:  risk {risk_after:.3f} -> {decision_after} "
        f"(approval threshold {world.policy.decision.approval_threshold:g})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
