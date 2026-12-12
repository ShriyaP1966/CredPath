"""DEV ONLY (SYNTHETIC): inspect recourse paths against every rule, for the by-hand plan checks.

    python -m tests.support.dev_inspect [--applicants 5] [--schema sample|second] [--seed 0]

For the first N rejected synthetic applicants it prints each path step with the rules that apply
(role, mutability, direction, bounds, observed range) and whether the step obeys them, then a
summary. Covers plan checks 2 (immutable/protected never change), 3 (direction and bounds),
7 (derived values consistent) and 8 (no value outside the observed data range). Exit code 1 if any
rule is broken. Real-bundle runs wait for Member 3's bundle.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass, field

import pandas as pd

from credpath.common.models import RecourseResult
from credpath.common.safe_expr import compile_formula
from credpath.common.schema_models import FeatureType
from credpath.recourse.evaluation import violations
from credpath.recourse.robust import find_robust_paths
from tests.support.generic_world import build_generic_world
from tests.support.lgbm_stub import REPO, StubWorld, build_world

LABEL = "SYNTHETIC"
SECOND_SCHEMA = REPO / "tests" / "fixtures" / "second.schema.yaml"
_TOLERANCE = 1e-9


@dataclass
class Findings:
    """Counts of rule breaks across everything inspected."""

    applicants: int = 0
    paths: int = 0
    steps: int = 0
    not_actionable: int = 0
    rule_violations: int = 0
    outside_observed_range: int = 0
    derived_mismatches: int = 0
    not_flipping: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def total_breaks(self) -> int:
        return (
            self.not_actionable
            + self.rule_violations
            + self.outside_observed_range
            + self.derived_mismatches
            + self.not_flipping
        )


def check_result(
    world: StubWorld, applicant: dict[str, object], result: RecourseResult, findings: Findings
) -> list[str]:
    """Check every path of ``result`` and return printable lines. Updates ``findings``."""
    schema = world.schema
    actionable = {f.name for f in schema.actionable_features}
    threshold = world.policy.decision.approval_threshold
    lines: list[str] = []
    for number, path in enumerate(result.paths):
        findings.paths += 1
        changes = {s.feature: s.to_value for s in path.steps}
        step_notes: list[str] = []
        for step in path.steps:
            findings.steps += 1
            feature = schema.feature(step.feature)
            rule = (
                f"{feature.role.value}/{feature.mutability.value}"
                + (f"/{feature.direction.value}" if feature.direction else "")
                + (
                    f", bounds {feature.bounds.min:g}..{feature.bounds.max:g}"
                    if feature.bounds
                    else ""
                )
            )
            note = "ok"
            if step.feature not in actionable:
                findings.not_actionable += 1
                note = "BREAK: changed a feature that must not change"
            elif violations(schema, applicant, {step.feature: step.to_value}):  # type: ignore[arg-type]
                findings.rule_violations += 1
                note = "BREAK: direction/bounds/category rule"
            observed = world.plausibility.observed.get(step.feature)
            seen = ""
            if observed is not None and feature.type is FeatureType.NUMERIC:
                seen = f", observed {observed[0]:g}..{observed[1]:g}"
                value = float(step.to_value)  # type: ignore[arg-type]
                if not observed[0] - _TOLERANCE <= value <= observed[1] + _TOLERANCE:
                    findings.outside_observed_range += 1
                    note = "BREAK: outside the observed data range"
            step_notes.append(
                f"    {step.feature}: {step.from_value} -> {step.to_value}  [{rule}{seen}]  {note}"
            )
        row = {**applicant, **changes}
        frame = schema.compute_derived(pd.DataFrame([row]))
        for derived in schema.derived_features:
            assert derived.derived is not None
            expected = compile_formula(derived.derived.formula, derived.derived.inputs).evaluate(
                {n: float(frame[n].iloc[0]) for n in derived.derived.inputs}
            )
            if abs(float(frame[derived.name].iloc[0]) - expected) > 1e-6 * max(1.0, abs(expected)):
                findings.derived_mismatches += 1
                step_notes.append(f"    BREAK: derived {derived.name} disagrees with its formula")
        cols = [f.name for f in schema.model_features]
        risk = float(world.predictor.predict_proba(frame[cols])[0])
        flips = risk <= threshold - (result.margin_used or 0.0) + 1e-12
        if not flips:
            findings.not_flipping += 1
        lines.append(
            f"  path {number}: risk after {risk:.3f} (threshold {threshold:g}, "
            f"margin {result.margin_used}) -> "
            f"{'flips the decision' if flips else 'BREAK: does not flip'}"
        )
        lines += step_notes
    return lines


def build(schema: str, seed: int, ensemble_size: int) -> StubWorld:
    if schema == "second":
        return build_generic_world(SECOND_SCHEMA, seed=seed, ensemble_size=ensemble_size)
    return build_world(seed=seed, ensemble_size=ensemble_size)


def main(argv: Sequence[str] | None = None) -> int:
    """Inspect paths for the first N rejected synthetic applicants; exit 1 on any rule break."""
    parser = argparse.ArgumentParser(
        description="SYNTHETIC: inspect recourse paths against the rules."
    )
    parser.add_argument("--applicants", type=int, default=5)
    parser.add_argument("--schema", choices=["sample", "second"], default="sample")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    from credpath.common.config import load_policy
    from tests.support.lgbm_stub import POLICY_PATH

    world = build(args.schema, args.seed, load_policy(POLICY_PATH).ensemble.warranty_size)
    print(
        f"*** {LABEL} DATA: schema '{world.schema.dataset_id}', synthetic model and applicants ***"
    )
    findings = Findings()
    for index in world.rejected_indices()[: args.applicants]:
        applicant = world.applicant(index)
        result = find_robust_paths(
            applicant,  # type: ignore[arg-type]
            predictor=world.predictor,
            ensemble=world.ensemble,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )
        findings.applicants += 1
        print(f"[{LABEL}] applicant {index}: {result.status.value}, {len(result.paths)} path(s)")
        for line in check_result(world, applicant, result, findings):
            print(line)
    print(
        f"[{LABEL}] checked {findings.applicants} applicants, {findings.paths} paths, "
        f"{findings.steps} steps: changed-but-not-allowed {findings.not_actionable}, "
        f"direction/bounds/category breaks {findings.rule_violations}, "
        f"outside observed range {findings.outside_observed_range}, "
        f"derived mismatches {findings.derived_mismatches}, not flipping {findings.not_flipping}"
    )
    return 0 if findings.total_breaks == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
