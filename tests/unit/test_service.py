"""RecourseService: the seam the API layer calls (caching, rounding, threads, errors)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest
from numpy.typing import NDArray

from credpath.common.errors import ApplicantNotRejectedError, ConfigError
from credpath.common.models import Predictor, RecourseStatus
from credpath.recourse import service as service_module
from credpath.recourse.output import round_result
from credpath.recourse.robust import find_robust_paths
from credpath.recourse.service import InMemoryRecourseCache, RecourseAssets, RecourseService
from tests.support.lgbm_stub import StubWorld

pytestmark = pytest.mark.slow


class _Counting(Predictor):
    """Counts how often the wrapped model is asked to score (to prove caching avoids work)."""

    def __init__(self, inner: Predictor) -> None:
        self.inner = inner
        self.calls = 0

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        self.calls += 1
        return self.inner.predict_proba(X)


def _assets(world: StubWorld, predictor: Predictor | None = None) -> RecourseAssets:
    return RecourseAssets(
        schema=world.schema,
        policy=world.policy,
        predictor=predictor or world.predictor,
        ensemble=world.ensemble,
        background=world.population,
        provenance=world.provenance,
    )


def _make(
    world: StubWorld, *, max_entries: int = 50
) -> tuple[RecourseService, InMemoryRecourseCache]:
    cache = InMemoryRecourseCache(max_entries)
    return RecourseService(_assets(world), cache), cache


def _first_with_paths(world: StubWorld, service: RecourseService) -> int:
    for index in world.rejected_indices():
        if service.recourse(world.applicant(index)).paths:  # type: ignore[arg-type]
            return index
    raise AssertionError("no applicant with paths")


def test_matches_the_engine_plus_rounding(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    service, _ = _make(world)
    index = world.rejected_indices()[0]
    direct = round_result(
        find_robust_paths(
            world.applicant(index),  # type: ignore[arg-type]
            predictor=world.predictor,
            ensemble=world.ensemble,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        ),
        world.policy.api_guard.output_decimals,
    )
    assert service.recourse(world.applicant(index)) == direct  # type: ignore[arg-type]


def test_second_call_is_served_from_the_cache_without_scoring(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    counting = _Counting(world.predictor)
    cache = InMemoryRecourseCache(10)
    service = RecourseService(_assets(world, counting), cache)
    applicant = world.applicant(world.rejected_indices()[0])
    first = service.recourse(applicant)  # type: ignore[arg-type]
    calls_after_first = counting.calls
    assert calls_after_first > 0
    second = service.recourse(applicant)  # type: ignore[arg-type]
    assert second is first or second == first
    assert counting.calls == calls_after_first  # no model call on a hit
    assert (cache.hits, len(cache)) == (1, 1)


def test_cached_never_computes(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    counting = _Counting(world.predictor)
    service = RecourseService(_assets(world, counting), InMemoryRecourseCache(10))
    applicant = world.applicant(world.rejected_indices()[0])
    calls_before = counting.calls
    assert service.cached(applicant) is None  # type: ignore[arg-type]
    assert counting.calls == calls_before
    computed = service.recourse(applicant)  # type: ignore[arg-type]
    assert service.cached(applicant) == computed  # type: ignore[arg-type]


def test_plausibility_is_built_once_not_per_request(
    ensemble_world: StubWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = ensemble_world
    built: list[int] = []
    real = service_module.build_plausibility

    def counting_build(*args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        built.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(service_module, "build_plausibility", counting_build)
    service, _ = _make(world)
    for index in world.rejected_indices()[:5]:
        service.recourse(world.applicant(index))  # type: ignore[arg-type]
    assert built == [1]


def test_with_and_without_warranty_are_separate_cache_entries(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    service, cache = _make(world)
    index = _first_with_paths(world, service)
    applicant = world.applicant(index)
    robust = service.recourse(applicant)  # type: ignore[arg-type]
    plain = service.recourse(applicant, with_warranty=False)  # type: ignore[arg-type]
    assert all(p.warranty is not None for p in robust.paths)
    assert all(p.warranty is None for p in plain.paths)
    assert service.cache_key(applicant) != service.cache_key(applicant, with_warranty=False)  # type: ignore[arg-type]
    assert len(cache) >= 2


def test_output_is_rounded_per_policy_but_feature_values_are_exact(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    service, _ = _make(world)
    decimals = world.policy.api_guard.output_decimals
    index = _first_with_paths(world, service)
    result = service.recourse(world.applicant(index))  # type: ignore[arg-type]
    assert result.margin_used is not None
    assert round(result.margin_used, decimals) == result.margin_used
    for path in result.paths:
        assert round(path.cost, decimals) == path.cost
        assert round(path.predicted_risk, decimals) == path.predicted_risk
        assert path.warranty is not None
        assert round(path.warranty.value, decimals) == path.warranty.value
    assert result.provenance == world.provenance


def test_an_approved_applicant_raises_and_is_not_cached(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    service, cache = _make(world)
    threshold = world.policy.decision.approval_threshold
    approved = next(i for i, r in enumerate(world.risks()) if r <= threshold)
    with pytest.raises(ApplicantNotRejectedError):
        service.recourse(world.applicant(approved))  # type: ignore[arg-type]
    assert len(cache) == 0


def test_lru_eviction_and_bad_capacity(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    service, cache = _make(world, max_entries=2)
    indices = world.rejected_indices()[:3]
    for index in indices:
        service.recourse(world.applicant(index), with_warranty=False)  # type: ignore[arg-type]
    assert len(cache) == 2
    assert service.cached(world.applicant(indices[0]), with_warranty=False) is None  # type: ignore[arg-type]
    assert service.cached(world.applicant(indices[2]), with_warranty=False) is not None  # type: ignore[arg-type]
    with pytest.raises(ConfigError):
        InMemoryRecourseCache(0)


def test_concurrent_requests_give_the_same_answers_as_serial_ones(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    indices = world.rejected_indices()[:8]
    serial_service, _ = _make(world)
    expected = {i: serial_service.recourse(world.applicant(i)) for i in indices}  # type: ignore[arg-type]
    shared, _ = _make(world)
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [
            (i, pool.submit(shared.recourse, world.applicant(i)))  # type: ignore[arg-type]
            for i in indices * 3  # repeats exercise simultaneous identical requests
        ]
    for index, future in futures:
        assert future.result() == expected[index]


def test_statuses_pass_through(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    service, _ = _make(world)
    seen = {service.recourse(world.applicant(i)).status for i in world.rejected_indices()[:40]}  # type: ignore[arg-type]
    assert RecourseStatus.FEASIBLE in seen
