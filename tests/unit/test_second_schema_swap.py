"""Swap test (SYNTHETIC): the unchanged engine on a schema with different features and rules.

Recourse is run on ``tests/fixtures/second.schema.yaml`` (other names, other directions, steps,
costs, a time-gated feature, a categorical with transitions, a binary, a derived ratio). No code
differs from the run on the sample schema; every guarantee is re-checked generically.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from credpath.common.models import RecourseResult, RecourseStatus
from credpath.common.safe_expr import compile_formula
from credpath.recourse.evaluation import violations
from credpath.recourse.keys import ALL_KEYS, PARAMS_BY_KEY
from credpath.recourse.robust import find_robust_paths
from credpath.recourse.search import find_paths
from tests.support.generic_world import build_generic_world
from tests.support.lgbm_stub import StubWorld

pytestmark = pytest.mark.slow

SECOND = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "second.schema.yaml"


@pytest.fixture(scope="module")
def world() -> StubWorld:
    return build_generic_world(SECOND, seed=0, ensemble_size=20)


@pytest.fixture(scope="module")
def results(world: StubWorld) -> list[tuple[int, RecourseResult]]:
    out = []
    for index in world.rejected_indices()[:25]:
        result = find_robust_paths(
            world.applicant(index),  # type: ignore[arg-type]
            predictor=world.predictor,
            ensemble=world.ensemble,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )
        out.append((index, result))
    return out


def test_it_is_really_a_different_schema(world: StubWorld) -> None:
    assert {f.name for f in world.schema.actionable_features} == {
        "income_k",
        "debt_k",
        "contract_type",
        "home_owner",
    }
    assert [f.name for f in world.schema.derived_features] == ["debt_ratio"]


def test_engine_gives_useful_results_on_the_second_schema(
    results: list[tuple[int, RecourseResult]],
) -> None:
    statuses = {r.status for _, r in results}
    assert RecourseStatus.FEASIBLE in statuses
    assert any(r.paths for _, r in results)


def test_every_path_obeys_the_second_schemas_own_rules(
    world: StubWorld, results: list[tuple[int, RecourseResult]]
) -> None:
    actionable = {f.name for f in world.schema.actionable_features}
    threshold = world.policy.decision.approval_threshold
    limit = world.policy.recourse.max_changes
    checked = 0
    for index, result in results:
        applicant = world.applicant(index)
        for path in result.paths:
            changes = {s.feature: s.to_value for s in path.steps}
            assert set(changes) <= actionable  # immutable, protected, id and derived never change
            assert violations(world.schema, applicant, changes, limit) == []  # type: ignore[arg-type]
            row = {**applicant, **changes}
            frame = world.schema.compute_derived(pd.DataFrame([row]))
            cols = [f.name for f in world.schema.model_features]
            risk = float(world.predictor.predict_proba(frame[cols])[0])
            assert risk <= threshold - (result.margin_used or 0.0) + 1e-12  # really flips
            assert risk == pytest.approx(path.predicted_risk)
            for derived in world.schema.derived_features:  # independent scalar route
                assert derived.derived is not None
                expected = compile_formula(
                    derived.derived.formula, derived.derived.inputs
                ).evaluate({n: float(frame[n].iloc[0]) for n in derived.derived.inputs})
                assert float(frame[derived.name].iloc[0]) == pytest.approx(expected)
            checked += 1
    assert checked > 5


def test_lead_times_and_steps_come_from_the_second_schema(
    world: StubWorld, results: list[tuple[int, RecourseResult]]
) -> None:
    income = world.schema.feature("income_k")
    seen_gated = False
    for _, result in results:
        for path in result.paths:
            for step in path.steps:
                if step.feature == "income_k":
                    assert step.lead_time_months == income.lead_time_months
                    seen_gated = True
                if step.feature == "contract_type":
                    assert step.from_value == "temporary"  # the only start with transitions
                    assert step.to_value in {"permanent", "self_employed"}
            assert path.lead_time_months == max(s.lead_time_months for s in path.steps)
    assert seen_gated, "no time-gated step appeared; the test would not exercise lead times"


def test_messages_are_registered_keys_with_exact_params(
    results: list[tuple[int, RecourseResult]],
) -> None:
    for _, result in results:
        messages = list(result.reason_keys)
        for path in result.paths:
            messages += [s.message for s in path.steps if s.message]
            messages += [m.message for m in path.roadmap if m.message]
        for message in messages:
            assert message.key in ALL_KEYS
            assert set(message.params) == set(PARAMS_BY_KEY[message.key])


def test_plain_search_also_runs_on_the_second_schema(world: StubWorld) -> None:
    index = world.rejected_indices()[0]
    result = find_paths(
        world.applicant(index),  # type: ignore[arg-type]
        predictor=world.predictor,
        schema=world.schema,
        policy=world.policy,
        background=world.population,
        provenance=world.provenance,
        plausibility=world.plausibility,
    )
    assert result.status in {RecourseStatus.FEASIBLE, RecourseStatus.NO_FEASIBLE_PATH}
