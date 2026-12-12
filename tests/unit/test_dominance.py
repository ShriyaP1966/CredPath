"""Dominated paths are dropped; the search looks for genuinely different feature sets."""

from __future__ import annotations

import pytest

from credpath.common.models import RecourseResult, RecourseStatus, Warranty
from credpath.recourse.candidates import Candidate
from credpath.recourse.core import (
    Scored,
    State,
    diversified_search,
    drop_dominated,
    prepare,
    run_search,
    select_by_warranty,
    select_paths,
)
from credpath.recourse.robust import find_robust_paths
from credpath.recourse.search import find_paths
from tests.support.lgbm_stub import StubWorld
from tests.support.policy_tools import tweak

# ---- constructed cases ------------------------------------------------------------------------


def path(steps: dict[str, float], cost: float, risk: float = 0.1) -> Scored:
    changes = tuple(Candidate(f, 0, v, cost / len(steps), 0, "increase") for f, v in steps.items())
    return Scored(State(changes, cost), risk)


def warranty(value: float) -> Warranty:
    return Warranty(
        value=value,
        ci_low=max(0.0, value - 0.05),
        ci_high=min(1.0, value + 0.05),
        model_shift_validity=1.0,
        noise_validity=value,
        n_models=20,
        n_noise=100,
    )


def test_a_path_that_adds_a_step_with_a_worse_warranty_is_dropped() -> None:
    base = (path({"a": 1, "b": 2}, cost=2.0), warranty(0.65))
    extended = (path({"a": 1, "b": 2, "c": 3}, cost=2.1), warranty(0.60))  # the reported case
    kept, dropped = drop_dominated([base, extended])
    assert kept == [base]
    assert dropped == 1


def test_an_extra_step_that_raises_the_warranty_beyond_the_interval_is_kept() -> None:
    base = (path({"a": 1}, cost=1.0), warranty(0.5))  # interval 0.45 .. 0.55
    safer = (path({"a": 1, "c": 3}, cost=1.4), warranty(0.9))  # far above 0.55: a real gain
    kept, dropped = drop_dominated([base, safer])
    assert kept == [base, safer]
    assert dropped == 0


def test_a_higher_warranty_inside_the_interval_is_a_statistical_tie_and_is_dropped() -> None:
    base = (path({"a": 1}, cost=1.0), warranty(0.90))  # interval 0.85 .. 0.95
    tie = (path({"a": 1, "c": 3}, cost=1.4), warranty(0.93))  # higher, but within the interval
    kept, dropped = drop_dominated([base, tie])
    assert kept == [base]
    assert dropped == 1


def test_the_interval_boundary_is_inclusive_only_a_value_above_it_is_kept() -> None:
    base = (path({"a": 1}, cost=1.0), warranty(0.80))  # ci_high is exactly 0.85
    at_bound = (path({"a": 1, "c": 3}, cost=1.4), warranty(0.85))
    above = (path({"a": 1, "d": 4}, cost=1.4), warranty(0.86))
    assert drop_dominated([base, at_bound])[1] == 1
    kept, dropped = drop_dominated([base, above])
    assert kept == [base, above]
    assert dropped == 0


def test_the_comparison_uses_the_interval_of_the_smaller_path_not_the_larger_one() -> None:
    wide = Warranty(
        value=0.50, ci_low=0.20, ci_high=0.80, model_shift_validity=1.0, noise_validity=0.5,
        n_models=20, n_noise=10,
    )  # fmt: skip
    base = (path({"a": 1}, cost=1.0), wide)
    extended = (path({"a": 1, "c": 3}, cost=1.4), warranty(0.75))  # above 0.50, below ci_high 0.80
    kept, dropped = drop_dominated([base, extended])
    assert kept == [base]
    assert dropped == 1


def test_only_the_features_decide_not_the_values_chosen_for_them() -> None:
    first = (path({"a": 1}, cost=1.0), warranty(0.7))
    other = (path({"a": 2, "c": 3}, cost=2.0), warranty(0.4))  # features {a, c} contain {a}
    kept, dropped = drop_dominated([first, other])
    assert kept == [first]
    assert dropped == 1


def test_paths_over_unrelated_or_overlapping_feature_sets_are_never_compared() -> None:
    ab = (path({"a": 1, "b": 2}, cost=2.0), warranty(0.7))
    ac = (
        path({"a": 1, "c": 3}, cost=2.0),
        warranty(0.2),
    )  # shares `a` but neither contains the other
    x = (path({"x": 9}, cost=5.0), warranty(0.1))
    kept, dropped = drop_dominated([ab, ac, x])
    assert kept == [ab, ac, x]
    assert dropped == 0


def test_without_warranties_a_superset_is_dropped() -> None:
    small = (path({"a": 1}, cost=1.0), None)
    big = (path({"a": 1, "b": 2}, cost=1.5), None)
    kept, dropped = drop_dominated([small, big])
    assert kept == [small]
    assert dropped == 1


def test_a_missing_warranty_on_either_side_counts_as_a_tie() -> None:
    small = (path({"a": 1}, cost=1.0), warranty(0.5))
    big = (path({"a": 1, "b": 2}, cost=1.5), None)
    assert drop_dominated([small, big])[1] == 1


def test_chains_keep_only_the_smallest_and_input_order_is_preserved() -> None:
    a = (path({"a": 1}, cost=1.0), warranty(0.7))
    ab = (path({"a": 1, "b": 2}, cost=2.0), warranty(0.6))
    abc = (path({"a": 1, "b": 2, "c": 3}, cost=3.0), warranty(0.5))
    unrelated = (path({"x": 9}, cost=5.0), warranty(0.3))
    kept, dropped = drop_dominated([abc, unrelated, ab, a])
    assert kept == [unrelated, a]
    assert dropped == 2


def test_dropping_is_deterministic_and_does_not_mutate_the_input() -> None:
    entries = [
        (path({"a": 1, "b": 2}, cost=2.0), warranty(0.5)),
        (path({"a": 1}, cost=1.0), warranty(0.6)),
    ]
    snapshot = list(entries)
    assert drop_dominated(entries) == drop_dominated(entries)
    assert entries == snapshot


# ---- fallback selection (low_warranty) --------------------------------------------------------


def test_low_warranty_picks_the_best_warranty_first_then_a_different_feature_set() -> None:
    best = (path({"a": 1, "b": 2}, cost=2.0), warranty(0.70))
    same_features_mostly = (path({"a": 5, "b": 2, "c": 3}, cost=2.5), warranty(0.69))
    different = (path({"x": 1}, cost=3.0), warranty(0.50))
    picked = select_by_warranty([same_features_mostly, different, best], 2, 0.5)
    assert picked[0] == best
    assert picked[1] == different  # shares nothing with `best`, despite the lower warranty


def test_switching_diversity_off_orders_purely_by_warranty() -> None:
    best = (path({"a": 1}, cost=2.0), warranty(0.70))
    close = (path({"a": 2, "b": 2}, cost=2.5), warranty(0.69))
    different = (path({"x": 1}, cost=3.0), warranty(0.50))
    assert select_by_warranty([different, close, best], 2, 0.0) == [best, close]


def test_fallback_selection_is_deterministic_and_respects_the_limit() -> None:
    items = [(path({f"f{i}": 1}, cost=1.0 + i), warranty(0.5)) for i in range(5)]
    first = select_by_warranty(items, 3, 0.5)
    assert first == select_by_warranty(list(reversed(items)), 3, 0.5)
    assert len(first) == 3
    assert select_by_warranty([], 3, 0.5) == []


# ---- on the test model ------------------------------------------------------------------------


def _features(path_obj) -> frozenset[str]:  # type: ignore[no-untyped-def]
    return frozenset(s.feature for s in path_obj.steps)


def _assert_no_dominated_pair(result: RecourseResult, *, check_warranty: bool) -> None:
    """No path may be "another path plus extra features" unless its warranty is above the smaller
    path's interval (with no warranty to compare, any such superset is a violation)."""
    for i, b in enumerate(result.paths):
        for j, a in enumerate(result.paths):
            if i == j or not _features(a) < _features(b):
                continue
            if (
                check_warranty
                and a.warranty
                and b.warranty
                and b.warranty.value > a.warranty.ci_high
            ):
                continue
            raise AssertionError(f"path {i} is dominated by path {j}")


@pytest.mark.slow
def test_the_reported_case_is_fixed(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    index = world.rejected_indices()[2]  # the applicant from the demo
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
    assert result.status is RecourseStatus.LOW_WARRANTY
    stats = result.reason_keys[-1]
    assert stats.key == "recourse.reason.search_stats"
    assert stats.params["dominated"] >= 1  # type: ignore[operator]
    _assert_no_dominated_pair(result, check_warranty=True)


@pytest.mark.slow
def test_no_final_result_contains_a_dominated_path(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    for index in world.rejected_indices()[:40]:
        applicant = world.applicant(index)
        robust = find_robust_paths(
            applicant,  # type: ignore[arg-type]
            predictor=world.predictor,
            ensemble=world.ensemble,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )
        plain = find_paths(
            applicant,  # type: ignore[arg-type]
            predictor=world.predictor,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )
        _assert_no_dominated_pair(robust, check_warranty=True)
        _assert_no_dominated_pair(plain, check_warranty=False)


@pytest.mark.slow
def test_excluded_features_never_appear_and_the_diversified_pool_is_a_superset(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    gained = 0
    for index in world.rejected_indices()[:30]:
        prepared = prepare(
            world.applicant(index),  # type: ignore[arg-type]
            predictor=world.predictor,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            plausibility=world.plausibility,
        )
        kwargs = {
            "margin": world.policy.recourse.margin,
            "predictor": world.predictor,
            "schema": world.schema,
            "policy": world.policy,
        }
        base = run_search(prepared, **kwargs)  # type: ignore[arg-type]
        wide = diversified_search(prepared, **kwargs)  # type: ignore[arg-type]
        assert set(base.pool) <= set(wide.pool)
        gained += len(set(wide.pool) - set(base.pool))
        for feature in world.schema.actionable_features:
            without = run_search(prepared, exclude=frozenset({feature.name}), **kwargs)  # type: ignore[arg-type]
            assert all(feature.name not in features for features in without.pool)
        again = diversified_search(prepared, **kwargs)  # type: ignore[arg-type]
        assert {k: (v.state.cost, v.risk) for k, v in wide.pool.items()} == {
            k: (v.state.cost, v.risk) for k, v in again.pool.items()
        }  # deterministic
    assert gained > 0  # the exclusion search really discovers feature sets the plain search misses


@pytest.mark.slow
def test_diversity_can_be_switched_off_by_policy(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    index = world.rejected_indices()[0]
    policy = tweak(world.policy, recourse={"diversity_penalty": 0.0})
    prepared = prepare(
        world.applicant(index),  # type: ignore[arg-type]
        predictor=world.predictor,
        schema=world.schema,
        policy=policy,
        background=world.population,
        plausibility=world.plausibility,
    )
    kwargs = {
        "margin": policy.recourse.margin,
        "predictor": world.predictor,
        "schema": world.schema,
        "policy": policy,
    }
    plain = run_search(prepared, **kwargs)  # type: ignore[arg-type]
    wide = diversified_search(prepared, **kwargs)  # type: ignore[arg-type]
    assert wide.stats == plain.stats  # no extra searches were run
    assert set(wide.pool) == set(plain.pool)


def test_a_disjoint_path_wins_over_a_slightly_cheaper_overlapping_one() -> None:
    """With diversity on, the second pick prefers a different feature set (feasible case)."""
    first = path({"a": 1, "b": 2}, cost=2.0)
    overlapping = path({"a": 5, "c": 3}, cost=2.2)  # shares `a`, a little cheaper
    disjoint = path({"x": 1, "y": 2}, cost=2.6)
    pool = {s.state.features: s for s in (first, overlapping, disjoint)}
    picked = select_paths(pool, 2, 0.5)  # 0.5 per shared feature: 2.2 + 0.5 > 2.6
    assert picked == [first, disjoint]
    assert select_paths(pool, 2, 0.0) == [first, overlapping]  # diversity off: purely by cost
