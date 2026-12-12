"""Warranty-aware recourse: statuses, margin widening, keyed messages, determinism, runtime."""

from __future__ import annotations

import itertools
import time
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from credpath.common.errors import ApplicantNotRejectedError, RecourseInputError
from credpath.common.models import RecourseResult, RecourseStatus
from credpath.recourse.keys import ALL_KEYS, PARAMS_BY_KEY
from credpath.recourse.output import round_result
from credpath.recourse.robust import find_robust_paths, margin_schedule, recourse_cache_key
from credpath.recourse.search import find_paths
from credpath.recourse.warranty import compute_warranties
from tests.support.lgbm_stub import StubWorld
from tests.support.policy_tools import tweak

pytestmark = pytest.mark.slow


def robust(world: StubWorld, index: int, **sections: dict[str, Any]) -> RecourseResult:
    policy = tweak(world.policy, **sections) if sections else world.policy
    return find_robust_paths(
        world.applicant(index),  # type: ignore[arg-type]
        predictor=world.predictor,
        ensemble=world.ensemble,
        schema=world.schema,
        policy=policy,
        background=world.population,
        provenance=world.provenance,
        plausibility=world.plausibility,
    )


@pytest.fixture(scope="module")
def results(ensemble_world: StubWorld) -> list[tuple[int, RecourseResult]]:
    """Default-policy results for the first 40 rejected applicants (computed once)."""
    return [(i, robust(ensemble_world, i)) for i in ensemble_world.rejected_indices()[:40]]


# ---- margin schedule --------------------------------------------------------------------------


def test_margin_schedule_follows_policy(ensemble_world: StubWorld) -> None:
    r = ensemble_world.policy.recourse
    schedule = margin_schedule(r)
    assert schedule[0] == r.margin
    assert schedule == sorted(set(schedule))
    assert all(m <= r.margin_max for m in schedule)
    assert schedule[-1] == pytest.approx(r.margin_max)
    assert len(schedule) == round((r.margin_max - r.margin) / r.margin_step) + 1


@given(
    start=st.floats(0.0, 0.2),
    step=st.floats(0.005, 0.1),
    extra=st.floats(0.0, 0.3),
)
def test_margin_schedule_always_terminates_inside_the_limit(
    ensemble_world: StubWorld, start: float, step: float, extra: float
) -> None:
    recourse = ensemble_world.policy.recourse.model_copy(
        update={"margin": start, "margin_step": step, "margin_max": start + extra}
    )
    schedule = margin_schedule(recourse)
    assert schedule[0] == start
    assert all(start <= m <= start + extra for m in schedule)
    assert all(b > a for a, b in itertools.pairwise(schedule))


# ---- the three statuses -----------------------------------------------------------------------


def test_all_three_statuses_occur_on_the_test_model(
    results: list[tuple[int, RecourseResult]],
) -> None:
    statuses = {r.status for _, r in results}
    assert statuses == {
        RecourseStatus.FEASIBLE,
        RecourseStatus.LOW_WARRANTY,
        RecourseStatus.NO_FEASIBLE_PATH,
    }


def test_feasible_results_meet_the_target_and_are_stamped(
    ensemble_world: StubWorld, results: list[tuple[int, RecourseResult]]
) -> None:
    policy = ensemble_world.policy
    feasible = [(i, r) for i, r in results if r.status is RecourseStatus.FEASIBLE]
    assert feasible
    for _index, result in feasible:
        assert 1 <= len(result.paths) <= policy.recourse.max_paths
        assert result.margin_used is not None
        assert policy.recourse.margin <= result.margin_used <= policy.recourse.margin_max + 1e-12
        sets = [frozenset(s.feature for s in p.steps) for p in result.paths]
        assert len(sets) == len(set(sets))
        for path in result.paths:
            assert path.warranty is not None
            assert path.warranty.value >= policy.warranty.min_warranty
            assert path.predicted_risk <= (
                policy.decision.approval_threshold - result.margin_used + 1e-12
            )
        widened = [m for m in result.reason_keys if m.key == "recourse.reason.margin_widened"]
        if result.margin_used > policy.recourse.margin:
            assert len(widened) == 1
            assert widened[0].params == {
                "start_margin": policy.recourse.margin,
                "margin": result.margin_used,
            }
        else:
            assert not widened


def test_low_warranty_is_a_keyed_message_with_the_numbers(
    ensemble_world: StubWorld, results: list[tuple[int, RecourseResult]]
) -> None:
    policy = ensemble_world.policy
    low = [r for _, r in results if r.status is RecourseStatus.LOW_WARRANTY]
    assert low
    for result in low:
        status = result.reason_keys[0]  # first, so the UI can show it prominently
        assert status.key == "recourse.status.low_warranty"
        warranties = [p.warranty.value for p in result.paths if p.warranty]
        assert len(warranties) == len(result.paths) >= 1
        assert status.params == {
            "min_warranty": policy.warranty.min_warranty,
            "best_warranty": max(warranties),
            "margin": result.margin_used,
        }
        assert max(warranties) < policy.warranty.min_warranty
        assert warranties[0] == max(warranties)  # best first; the rest are ordered for diversity


def test_no_feasible_path_matches_the_plain_search_reasons(
    ensemble_world: StubWorld, results: list[tuple[int, RecourseResult]]
) -> None:
    infeasible = [r for _, r in results if r.status is RecourseStatus.NO_FEASIBLE_PATH]
    assert infeasible
    for result in infeasible:
        assert result.paths == []
        assert result.reason_keys[0].key in {
            "recourse.reason.no_feasible_path",
            "recourse.reason.no_moves_available",
        }


def test_every_emitted_key_is_registered_with_its_exact_params(
    results: list[tuple[int, RecourseResult]],
) -> None:
    seen: set[str] = set()
    for _, result in results:
        for message in result.reason_keys:
            seen.add(message.key)
            assert message.key in ALL_KEYS
            assert set(message.params) == set(PARAMS_BY_KEY[message.key])
    assert {"recourse.status.low_warranty", "recourse.reason.margin_widened"} <= seen


# ---- correctness against an independent computation -------------------------------------------


def test_reported_warranty_matches_an_independent_recomputation(
    ensemble_world: StubWorld, results: list[tuple[int, RecourseResult]]
) -> None:
    world = ensemble_world
    checked = 0
    for index, result in results:
        for path in result.paths:
            row = dict(world.applicant(index))
            for step in path.steps:
                row[step.feature] = step.to_value
            assert result.margin_used is not None
            (again,) = compute_warranties(
                pd.DataFrame([row]),
                schema=world.schema,
                predictor=world.predictor,
                ensemble=world.ensemble,
                policy=world.policy,
                margin=world.policy.recourse.margin,  # the warranty bar is fixed at the base margin
            )
            assert again == path.warranty
            # and the decision really flips on the main model at the margin used
            frame = world.schema.compute_derived(pd.DataFrame([row]))
            risk = float(
                world.predictor.predict_proba(frame[[f.name for f in world.schema.model_features]])[
                    0
                ]
            )
            assert risk <= world.policy.decision.approval_threshold - result.margin_used + 1e-12
            checked += 1
    assert checked > 20


def test_deterministic_reruns(ensemble_world: StubWorld) -> None:
    for index in ensemble_world.rejected_indices()[:5]:
        first = robust(ensemble_world, index).model_dump_json()
        assert first == robust(ensemble_world, index).model_dump_json()


# ---- swap tests: policy edits change behaviour, no code edit ----------------------------------


def test_raising_the_target_never_adds_feasible_results(ensemble_world: StubWorld) -> None:
    indices = ensemble_world.rejected_indices()[:20]

    def feasible_count(min_warranty: float) -> int:
        return sum(
            robust(ensemble_world, i, warranty={"min_warranty": min_warranty}).status
            is RecourseStatus.FEASIBLE
            for i in indices
        )

    counts = [feasible_count(t) for t in (0.0, 0.5, 0.8, 0.95)]
    assert counts == sorted(counts, reverse=True)
    assert counts[0] > counts[-1]  # the setting has a visible effect


def test_a_zero_target_starts_from_the_same_cheapest_path_as_the_plain_search(
    ensemble_world: StubWorld,
) -> None:
    """With no warranty requirement the first path is the plain search's cheapest path.

    The later paths may differ on purpose: the plain search has no warranty, so it drops a path
    that merely adds steps; the robust search keeps one when the extra step earns a higher
    warranty (a real trade-off).
    """
    world = ensemble_world
    for index in world.rejected_indices()[:10]:
        plain = find_paths(
            world.applicant(index),  # type: ignore[arg-type]
            predictor=world.predictor,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )
        relaxed = robust(world, index, warranty={"min_warranty": 0.0})
        assert relaxed.margin_used == world.policy.recourse.margin
        assert bool(relaxed.paths) == bool(plain.paths)  # target 0: same feasibility
        if not plain.paths:
            continue
        assert [(s.feature, s.to_value) for s in relaxed.paths[0].steps] == [
            (s.feature, s.to_value) for s in plain.paths[0].steps
        ]
        assert all(p.warranty is not None for p in relaxed.paths)


def test_a_target_of_one_gives_low_warranty_or_perfect_paths(ensemble_world: StubWorld) -> None:
    for index in ensemble_world.rejected_indices()[:15]:
        result = robust(ensemble_world, index, warranty={"min_warranty": 1.0})
        if result.status is RecourseStatus.FEASIBLE:
            assert all(p.warranty and p.warranty.value == 1.0 for p in result.paths)
        elif result.status is RecourseStatus.LOW_WARRANTY:
            assert all(p.warranty and p.warranty.value < 1.0 for p in result.paths)


def test_tiny_cost_cap_gives_no_feasible_path(ensemble_world: StubWorld) -> None:
    result = robust(
        ensemble_world, ensemble_world.rejected_indices()[0], recourse={"cost_cap": 1e-9}
    )
    assert result.status is RecourseStatus.NO_FEASIBLE_PATH


def test_more_margin_means_higher_warranty_on_average(ensemble_world: StubWorld) -> None:
    """Paths searched with more margin reach lower risk, so measured against the same (base) bar
    they survive retraining more often. (Measured against their own widened bar they would not:
    a path on its bar is approved by about half of the models whatever the bar.)"""
    world = ensemble_world
    recourse = world.policy.recourse
    means = []
    for margin in (0.0, recourse.margin_max):
        values = []
        for index in world.rejected_indices()[:25]:
            policy = tweak(world.policy, recourse={"margin": margin, "margin_max": margin + 0.0})
            plain = find_paths(
                world.applicant(index),  # type: ignore[arg-type]
                predictor=world.predictor,
                schema=world.schema,
                policy=policy,
                background=world.population,
                provenance=world.provenance,
                plausibility=world.plausibility,
            )
            if not plain.paths:
                continue
            row = dict(world.applicant(index))
            for step in plain.paths[0].steps:
                row[step.feature] = step.to_value
            (w,) = compute_warranties(
                pd.DataFrame([row]),
                schema=world.schema,
                predictor=world.predictor,
                ensemble=world.ensemble,
                policy=world.policy,
                margin=recourse.margin,  # one fixed bar for every search margin
            )
            values.append(w.value)
        means.append(float(np.mean(values)))
    assert means[1] >= means[0]
    assert means[1] > means[0]  # strictly, on this model: the effect is real


# ---- errors, output, caching ------------------------------------------------------------------


def test_approved_applicant_and_empty_ensemble_are_refused(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    threshold = world.policy.decision.approval_threshold
    approved = next(i for i, r in enumerate(world.risks()) if r <= threshold)
    with pytest.raises(ApplicantNotRejectedError):
        robust(world, approved)
    with pytest.raises(RecourseInputError, match="ensemble"):
        find_robust_paths(
            world.applicant(world.rejected_indices()[0]),  # type: ignore[arg-type]
            predictor=world.predictor,
            ensemble=(),
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )


def test_rounded_robust_results_stay_valid(
    ensemble_world: StubWorld, results: list[tuple[int, RecourseResult]]
) -> None:
    decimals = ensemble_world.policy.api_guard.output_decimals
    for _, result in results[:15]:
        rounded = round_result(result, decimals)
        assert RecourseResult.model_validate_json(rounded.model_dump_json()) == rounded
        for path in rounded.paths:
            assert path.warranty is not None
            assert path.warranty.ci_low <= path.warranty.value <= path.warranty.ci_high


def test_cache_key_depends_on_input_bundle_and_policy_only(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    applicant = world.applicant(0)
    key = recourse_cache_key(applicant, world.schema, world.provenance)  # type: ignore[arg-type]
    assert key == recourse_cache_key(
        {**applicant, "extra_ignored_key": 1},  # type: ignore[arg-type]
        world.schema,
        world.provenance,
    )
    changed = dict(applicant, balance=float(applicant["balance"]) + 1000)  # type: ignore[arg-type]
    assert key != recourse_cache_key(changed, world.schema, world.provenance)  # type: ignore[arg-type]
    other_bundle = world.provenance.model_copy(update={"bundle_hash": "c" * 64})
    assert key != recourse_cache_key(applicant, world.schema, other_bundle)  # type: ignore[arg-type]
    other_config = world.provenance.model_copy(update={"config_hash": "d" * 64})
    assert key != recourse_cache_key(applicant, world.schema, other_config)  # type: ignore[arg-type]


# ---- latency ----------------------------------------------------------------------------------


def test_p95_latency_is_within_the_policy_budget(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    durations = []
    for index in world.rejected_indices()[:30]:
        start = time.perf_counter()
        robust(world, index)
        durations.append(time.perf_counter() - start)
    p95 = float(np.percentile(durations, 95))
    assert p95 < world.policy.recourse.time_budget_seconds, f"p95 {p95:.2f}s over budget"
