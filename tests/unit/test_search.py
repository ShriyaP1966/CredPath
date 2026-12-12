"""Recourse engine v0 on a small LightGBM test model (stands in for M3's bundle_v0)."""

from __future__ import annotations

import pandas as pd
import pytest

from credpath.common.errors import ApplicantNotRejectedError, RecourseInputError
from credpath.common.models import RecoursePath, RecourseResult, RecourseStatus
from credpath.recourse.keys import ALL_KEYS
from credpath.recourse.search import find_paths
from tests.support.lgbm_stub import StubWorld, build_world


@pytest.fixture(scope="module")
def world() -> StubWorld:
    return build_world(seed=0)


def run(world: StubWorld, index: int, **policy_changes: object) -> RecourseResult:
    policy = world.policy
    if policy_changes:
        recourse = policy.recourse.model_copy(update=policy_changes)
        policy = policy.model_copy(update={"recourse": recourse})
    return find_paths(
        world.applicant(index),  # type: ignore[arg-type]
        predictor=world.predictor,
        schema=world.schema,
        policy=policy,
        background=world.population,
        provenance=world.provenance,
        plausibility=world.plausibility,
    )


def apply_path(world: StubWorld, index: int, path: RecoursePath) -> float:
    """Independently re-score the applicant after applying a path's steps by hand."""
    values = dict(world.applicant(index))
    for step in path.steps:
        values[step.feature] = step.to_value
    frame = world.schema.compute_derived(pd.DataFrame([values]))
    return float(
        world.predictor.predict_proba(frame[[f.name for f in world.schema.model_features]])[0]
    )


def test_world_has_rejected_applicants_with_paths(world: StubWorld) -> None:
    rejected = world.rejected_indices()
    assert len(rejected) >= 20
    feasible = [run(world, i).status is RecourseStatus.FEASIBLE for i in rejected[:20]]
    assert sum(feasible) >= 10


def test_paths_really_flip_the_decision(world: StubWorld) -> None:
    threshold = world.policy.decision.approval_threshold
    margin = world.policy.recourse.margin
    checked = 0
    for index in world.rejected_indices()[:15]:
        result = run(world, index)
        for path in result.paths:
            risk = apply_path(world, index, path)
            assert risk <= threshold - margin + 1e-12
            assert risk == pytest.approx(path.predicted_risk)
            checked += 1
    assert checked > 0


def test_result_shape_and_bookkeeping(world: StubWorld) -> None:
    policy = world.policy.recourse
    index = next(i for i in world.rejected_indices() if run(world, i).paths)
    result = run(world, index)
    assert result.status is RecourseStatus.FEASIBLE
    assert 1 <= len(result.paths) <= policy.max_paths
    assert result.margin_used == policy.margin
    assert result.provenance == world.provenance
    for path in result.paths:
        assert len(path.steps) <= policy.max_changes
        assert path.warranty is None  # warranty arrives with T5
        assert path.cost == pytest.approx(sum(s.cost for s in path.steps))
        assert path.cost <= policy.cost_cap
        assert path.lead_time_months == max(s.lead_time_months for s in path.steps)
        for step in path.steps:
            assert step.cost >= policy.change_penalty
            assert step.message is not None
            assert step.message.key in ALL_KEYS
    assert RecourseResult.model_validate_json(result.model_dump_json()) == result


def test_only_actionable_features_change(world: StubWorld) -> None:
    actionable = {f.name for f in world.schema.actionable_features}
    for index in world.rejected_indices()[:15]:
        for path in run(world, index).paths:
            assert {s.feature for s in path.steps} <= actionable


def test_paths_use_different_feature_sets(world: StubWorld) -> None:
    for index in world.rejected_indices()[:20]:
        sets = [frozenset(s.feature for s in p.steps) for p in run(world, index).paths]
        assert len(sets) == len(set(sets))


def test_deterministic(world: StubWorld) -> None:
    index = world.rejected_indices()[0]
    assert run(world, index).model_dump_json() == run(world, index).model_dump_json()


def test_plausibility_built_inside_matches_the_cached_one(world: StubWorld) -> None:
    index = world.rejected_indices()[0]
    built_inside = find_paths(
        world.applicant(index),  # type: ignore[arg-type]
        predictor=world.predictor,
        schema=world.schema,
        policy=world.policy,
        background=world.population,
        provenance=world.provenance,
        # plausibility omitted: find_paths builds it from the background itself
    )
    assert built_inside.model_dump_json() == run(world, index).model_dump_json()


def test_approved_applicant_is_refused(world: StubWorld) -> None:
    threshold = world.policy.decision.approval_threshold
    approved = next(i for i, r in enumerate(world.risks()) if r <= threshold)
    with pytest.raises(ApplicantNotRejectedError):
        run(world, approved)


def test_missing_applicant_value_is_refused(world: StubWorld) -> None:
    applicant = world.applicant(world.rejected_indices()[0])
    del applicant["balance"]
    with pytest.raises(RecourseInputError, match="balance"):
        find_paths(
            applicant,  # type: ignore[arg-type]
            predictor=world.predictor,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )


# ---- swap tests: policy edits change behaviour, no code edit ----------------------------------


def test_max_paths_from_policy(world: StubWorld) -> None:
    index = next(i for i in world.rejected_indices() if len(run(world, i).paths) > 1)
    assert len(run(world, index, max_paths=1).paths) == 1


def test_impossible_budget_gives_no_feasible_path_with_a_reason_key(world: StubWorld) -> None:
    index = world.rejected_indices()[0]
    result = run(world, index, cost_cap=1e-9)
    assert result.status is RecourseStatus.NO_FEASIBLE_PATH
    assert result.paths == []
    reason, stats = result.reason_keys
    assert stats.key == "recourse.reason.search_stats"
    assert reason.key in ALL_KEYS
    assert set(reason.params) == {"risk", "target", "max_changes", "n_actionable"}


def test_a_bigger_margin_never_makes_paths_easier(world: StubWorld) -> None:
    for index in world.rejected_indices()[:10]:
        loose = run(world, index, margin=0.0)
        strict = run(world, index, margin=world.policy.recourse.margin_max)
        if loose.paths and strict.paths:
            assert min(p.cost for p in strict.paths) >= min(p.cost for p in loose.paths) - 1e-12
        if not loose.paths:
            assert not strict.paths


def test_max_changes_one_means_single_step_paths(world: StubWorld) -> None:
    for index in world.rejected_indices()[:10]:
        for path in run(world, index, max_changes=1).paths:
            assert len(path.steps) == 1


def test_diversity_penalty_changes_the_selection_not_the_validity(world: StubWorld) -> None:
    threshold = world.policy.decision.approval_threshold
    margin = world.policy.recourse.margin
    for index in world.rejected_indices()[:10]:
        for penalty in (0.0, 10.0):
            for path in run(world, index, diversity_penalty=penalty).paths:
                assert apply_path(world, index, path) <= threshold - margin + 1e-12


def test_derived_values_follow_their_formula_after_applying_a_path(world: StubWorld) -> None:
    """Independent of compute_derived: utilization equals balance / limit by plain arithmetic."""
    checked = 0
    for index in world.rejected_indices()[:20]:
        for path in run(world, index).paths:
            values = dict(world.applicant(index))
            for step in path.steps:
                values[step.feature] = step.to_value
            frame = world.schema.compute_derived(pd.DataFrame([values]))
            expected = float(values["balance"]) / float(values["limit"])  # type: ignore[arg-type]
            assert float(frame["utilization"].iloc[0]) == pytest.approx(expected)
            checked += 1
    assert checked > 0
