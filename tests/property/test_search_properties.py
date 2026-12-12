"""Property tests for recourse (hypothesis): the guarantees the rest of the system relies on."""

from __future__ import annotations

import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from credpath.common.models import RecourseResult
from credpath.common.safe_expr import compile_formula
from credpath.common.schema_models import Direction, FeatureType
from credpath.recourse.plausibility import PlausibilityModel, build_plausibility
from credpath.recourse.search import find_paths
from tests.support.lgbm_stub import StubWorld, build_world

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def world() -> StubWorld:
    return build_world(seed=0)


@pytest.fixture(scope="module")
def plausibility(world: StubWorld) -> PlausibilityModel:
    return build_plausibility(
        world.population,
        world.schema,
        knn_k=world.policy.plausibility.knn_k,
        radius_percentile=world.policy.plausibility.radius_percentile,
    )


def _search(
    world: StubWorld, plaus: PlausibilityModel, index: int, **changes: object
) -> RecourseResult:
    recourse = world.policy.recourse.model_copy(update=changes)
    policy = world.policy.model_copy(update={"recourse": recourse})
    return find_paths(
        world.applicant(index),  # type: ignore[arg-type]
        predictor=world.predictor,
        schema=world.schema,
        policy=policy,
        background=world.population,
        provenance=world.provenance,
        plausibility=plaus,
    )


knobs = st.fixed_dictionaries(
    {
        "max_changes": st.integers(1, 3),
        "beam_width": st.integers(1, 15),
        "max_paths": st.integers(1, 4),
        "max_step_multiples": st.integers(1, 10),
        "margin": st.sampled_from([0.0, 0.01, 0.03]),
        "diversity_penalty": st.sampled_from([0.0, 0.5, 5.0]),
    }
)

SETTINGS = settings(
    max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)


@SETTINGS
@given(pick=st.integers(min_value=0, max_value=10_000), changes=knobs)
def test_every_returned_path_obeys_the_schema_and_flips_the_decision(
    world: StubWorld, plausibility: PlausibilityModel, pick: int, changes: dict[str, object]
) -> None:
    rejected = world.rejected_indices()
    index = rejected[pick % len(rejected)]
    applicant = world.applicant(index)
    result = _search(world, plausibility, index, **changes)
    threshold = world.policy.decision.approval_threshold
    margin = float(changes["margin"])  # type: ignore[arg-type]
    actionable = {f.name for f in world.schema.actionable_features}
    assert len(result.paths) <= changes["max_paths"]  # type: ignore[operator]

    for path in result.paths:
        assert len(path.steps) <= changes["max_changes"]  # type: ignore[operator]
        # 1. immutable / protected / derived-source-only fields are never touched
        assert {s.feature for s in path.steps} <= actionable

        modified = dict(applicant)
        for step in path.steps:
            feature = world.schema.feature(step.feature)
            # 2. bounds and direction respected
            if feature.type is FeatureType.NUMERIC:
                assert feature.bounds is not None
                assert feature.bounds.min <= float(step.to_value) <= feature.bounds.max  # type: ignore[arg-type]
                delta = float(step.to_value) - float(step.from_value)  # type: ignore[arg-type]
                if feature.direction is Direction.INCREASE_ONLY:
                    assert delta > 0
                if feature.direction is Direction.DECREASE_ONLY:
                    assert delta < 0
            else:
                assert step.to_value in (feature.categories or (True, False, 0, 1))
            assert step.from_value == applicant[step.feature]
            modified[step.feature] = step.to_value

        # 3. every other input is unchanged
        for name, value in applicant.items():
            if name not in {s.feature for s in path.steps}:
                assert modified[name] == value
        frame = world.schema.compute_derived(pd.DataFrame([modified]))
        # 3b. derived values follow their formulas, checked by an independent route: each formula
        # evaluated row by row on the scalar values, not by the vectorised compute_derived
        for derived in world.schema.derived_features:
            assert derived.derived is not None
            expected = compile_formula(derived.derived.formula, derived.derived.inputs).evaluate(
                {name: float(frame[name].iloc[0]) for name in derived.derived.inputs}
            )
            assert float(frame[derived.name].iloc[0]) == pytest.approx(expected)
        cols = [f.name for f in world.schema.model_features]
        risk = float(world.predictor.predict_proba(frame[cols])[0])
        # 4. the decision really flips on the main model, at the requested margin
        assert risk <= threshold - margin + 1e-12
        assert risk == pytest.approx(path.predicted_risk)
        # 5. plausible
        assert bool(plausibility.is_plausible(frame[cols])[0])


@SETTINGS
@given(pick=st.integers(min_value=0, max_value=10_000), changes=knobs)
def test_same_input_and_policy_give_identical_output(
    world: StubWorld, plausibility: PlausibilityModel, pick: int, changes: dict[str, object]
) -> None:
    rejected = world.rejected_indices()
    index = rejected[pick % len(rejected)]
    first = _search(world, plausibility, index, **changes)
    second = _search(world, plausibility, index, **changes)
    assert first.model_dump_json() == second.model_dump_json()


@SETTINGS
@given(pick=st.integers(min_value=0, max_value=10_000))
def test_cost_and_lead_time_bookkeeping(
    world: StubWorld, plausibility: PlausibilityModel, pick: int
) -> None:
    rejected = world.rejected_indices()
    result = _search(world, plausibility, rejected[pick % len(rejected)])
    for path in result.paths:
        assert path.cost == pytest.approx(sum(s.cost for s in path.steps))
        assert path.lead_time_months == max(s.lead_time_months for s in path.steps)
        assert path.cost <= world.policy.recourse.cost_cap
