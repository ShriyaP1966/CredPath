"""Property tests for the Recourse Warranty (hypothesis)."""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from credpath.common.models import RecourseResult, RecourseStatus
from credpath.recourse.robust import find_robust_paths
from tests.support.lgbm_stub import StubWorld
from tests.support.policy_tools import tweak

SETTINGS = settings(
    max_examples=20, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)

knobs = st.fixed_dictionaries(
    {
        "min_warranty": st.sampled_from([0.0, 0.5, 0.8, 0.95, 1.0]),
        "n_noise": st.integers(20, 300),
        "confidence_level": st.sampled_from([0.8, 0.9, 0.95, 0.99]),
        "max_paths": st.integers(1, 4),
        "max_changes": st.integers(1, 3),
    }
)

pytestmark = pytest.mark.slow


def _run(world: StubWorld, pick: int, k: dict[str, object]) -> RecourseResult:
    rejected = world.rejected_indices()
    policy = tweak(
        world.policy,
        warranty={
            "min_warranty": k["min_warranty"],
            "n_noise": k["n_noise"],
            "confidence_level": k["confidence_level"],
        },
        recourse={"max_paths": k["max_paths"], "max_changes": k["max_changes"]},
    )
    return find_robust_paths(
        world.applicant(rejected[pick % len(rejected)]),  # type: ignore[arg-type]
        predictor=world.predictor,
        ensemble=world.ensemble,
        schema=world.schema,
        policy=policy,
        background=world.population,
        provenance=world.provenance,
        plausibility=world.plausibility,
    )


@SETTINGS
@given(pick=st.integers(0, 10_000), k=knobs)
def test_warranty_is_a_proportion_and_its_interval_contains_it(
    ensemble_world: StubWorld, pick: int, k: dict[str, object]
) -> None:
    result = _run(ensemble_world, pick, k)
    assert len(result.paths) <= k["max_paths"]  # type: ignore[operator]
    for path in result.paths:
        w = path.warranty
        assert w is not None
        assert 0.0 <= w.ci_low <= w.value <= w.ci_high <= 1.0
        assert w.value == min(w.model_shift_validity, w.noise_validity)
        assert w.n_noise == k["n_noise"]
        # the components are exact proportions of their sample sizes
        assert w.model_shift_validity * w.n_models == pytest.approx(
            round(w.model_shift_validity * w.n_models)
        )
        assert w.noise_validity * w.n_noise == pytest.approx(round(w.noise_validity * w.n_noise))


@SETTINGS
@given(pick=st.integers(0, 10_000), k=knobs)
def test_status_and_target_are_consistent(
    ensemble_world: StubWorld, pick: int, k: dict[str, object]
) -> None:
    result = _run(ensemble_world, pick, k)
    target = float(k["min_warranty"])  # type: ignore[arg-type]
    values = [p.warranty.value for p in result.paths if p.warranty]
    if result.status is RecourseStatus.FEASIBLE:
        assert values
        assert all(v >= target for v in values)
    elif result.status is RecourseStatus.LOW_WARRANTY:
        assert values
        assert all(v < target for v in values)
        assert result.reason_keys[0].key == "recourse.status.low_warranty"
    else:
        assert not result.paths


@SETTINGS
@given(pick=st.integers(0, 10_000), k=knobs)
def test_same_input_and_policy_give_identical_warranties(
    ensemble_world: StubWorld, pick: int, k: dict[str, object]
) -> None:
    first = _run(ensemble_world, pick, k)
    assert first.model_dump_json() == _run(ensemble_world, pick, k).model_dump_json()
