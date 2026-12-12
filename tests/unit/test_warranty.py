"""Warranty maths: Wilson interval, the assumed noise model, model-shift and noise validity."""

from __future__ import annotations

import copy
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st
from numpy.typing import NDArray

from credpath.common.errors import RecourseInputError
from credpath.common.models import Predictor
from credpath.common.schema_loader import schema_from_mapping
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.search import find_paths
from credpath.recourse.warranty import (
    compute_warranties,
    noise_sigma,
    noisy_features,
    wilson_interval,
)
from tests.support.lgbm_stub import SAMPLE_SCHEMA, StubWorld
from tests.support.policy_tools import tweak

# ---- Wilson interval --------------------------------------------------------------------------


def test_wilson_known_values() -> None:
    low, high = wilson_interval(5, 10, 0.95)
    assert (low, high) == (pytest.approx(0.2366, abs=1e-3), pytest.approx(0.7634, abs=1e-3))
    low0, high0 = wilson_interval(0, 10, 0.95)
    assert low0 == 0.0
    assert high0 == pytest.approx(0.2775, abs=1e-3)
    low1, high1 = wilson_interval(10, 10, 0.95)
    assert high1 == 1.0
    assert low1 == pytest.approx(0.7225, abs=1e-3)


@given(
    n=st.integers(1, 2000),
    fraction=st.floats(0, 1),
    confidence=st.floats(0.5, 0.999),
)
def test_wilson_contains_the_estimate_and_stays_in_unit_interval(
    n: int, fraction: float, confidence: float
) -> None:
    k = round(fraction * n)
    low, high = wilson_interval(k, n, confidence)
    assert 0.0 <= low <= k / n <= high <= 1.0


@given(n=st.integers(2, 500), confidence=st.floats(0.6, 0.98))
def test_wilson_narrows_with_more_data_and_widens_with_more_confidence(
    n: int, confidence: float
) -> None:
    def width(k: int, m: int, c: float) -> float:
        low, high = wilson_interval(k, m, c)
        return high - low

    assert width(2 * n, 4 * n, confidence) < width(n, 2 * n, confidence)
    assert width(n, 2 * n, confidence + 0.01) > width(n, 2 * n, confidence)


@pytest.mark.parametrize(
    ("k", "n", "c"), [(0, 0, 0.9), (-1, 5, 0.9), (6, 5, 0.9), (1, 5, 0.0), (1, 5, 1.0)]
)
def test_wilson_rejects_bad_arguments(k: int, n: int, c: float) -> None:
    with pytest.raises(RecourseInputError):
        wilson_interval(k, n, c)


# ---- the assumed noise model ------------------------------------------------------------------


def _sample_schema_dict() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(SAMPLE_SCHEMA.read_text(encoding="utf-8"))
    return loaded


def _with_noise(**overrides: dict[str, Any]) -> FeatureSchema:
    data = copy.deepcopy(_sample_schema_dict())
    for feature in data["features"]:
        if feature["name"] in overrides:
            feature["measurement_noise"] = overrides[feature["name"]]
    return schema_from_mapping(data)


def test_relative_noise_is_a_fraction_of_the_value_not_of_the_range(
    ensemble_world: StubWorld,
) -> None:
    balance = ensemble_world.schema.feature("balance")  # relative 5%, bounds 0..1,000,000
    assert balance.measurement_noise is not None
    assert noise_sigma(balance, 200_000.0) == pytest.approx(0.05 * 200_000.0)  # 10,000
    assert noise_sigma(balance, -200_000.0) == pytest.approx(10_000.0)  # uses |x|
    assert noise_sigma(balance, 0.0) == 0.0
    range_based = 0.05 * (1_000_000 - 0)
    assert noise_sigma(balance, 200_000.0) != range_based


def test_absolute_noise_is_the_declared_value() -> None:
    schema = _with_noise(on_time_months={"kind": "absolute", "value": 2.5})
    feature = schema.feature("on_time_months")
    assert noise_sigma(feature, 7.0) == 2.5
    assert noise_sigma(feature, 70.0) == 2.5


def test_absolute_zero_noise_means_no_perturbation() -> None:
    """Member 3's schema declares an absolute noise of 0.0 for one feature (it must not be
    perturbed). A valid declaration with a standard deviation of exactly 0."""
    feature = _with_noise(on_time_months={"kind": "absolute", "value": 0.0}).feature(
        "on_time_months"
    )
    assert feature.measurement_noise is not None
    for value in (0.0, 1.0, -2.0, 36.0):
        assert noise_sigma(feature, value) == 0.0
    assert (
        np.random.default_rng(0).normal(5.0, noise_sigma(feature, 5.0), size=4).tolist()
        == [5.0] * 4
    )


def test_noise_sigma_needs_declared_noise(ensemble_world: StubWorld) -> None:
    with pytest.raises(RecourseInputError, match="measurement_noise"):
        noise_sigma(ensemble_world.schema.feature("limit"), 1.0)


def test_every_noisy_numeric_input_is_perturbed_including_unchanged_and_immutable(
    ensemble_world: StubWorld,
) -> None:
    base = {f.name for f in noisy_features(ensemble_world.schema)}
    assert base == {"balance", "on_time_months"}  # numeric inputs with declared noise
    widened = _with_noise(limit={"kind": "relative", "value": 0.1})  # an immutable feature
    assert {f.name for f in noisy_features(widened)} == base | {"limit"}


# ---- compute_warranties -----------------------------------------------------------------------


class _Recorder(Predictor):
    """Wraps a predictor and remembers every frame it scores."""

    def __init__(self, inner: Predictor) -> None:
        self.inner = inner
        self.frames: list[pd.DataFrame] = []

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        self.frames.append(X.copy())
        return self.inner.predict_proba(X)


def _modified_rows(world: StubWorld, count: int = 12) -> pd.DataFrame:
    """Applicants after applying their cheapest recourse path (input rows for the warranty)."""
    rows = []
    for index in world.rejected_indices():
        result = find_paths(
            world.applicant(index),  # type: ignore[arg-type]
            predictor=world.predictor,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )
        if not result.paths:
            continue
        row = dict(world.applicant(index))
        for step in result.paths[0].steps:
            row[step.feature] = step.to_value
        rows.append(row)
        if len(rows) == count:
            break
    return pd.DataFrame(rows)


def _warranties(
    world: StubWorld, rows: pd.DataFrame, margin: float | None = None, **kw: Any
) -> Any:
    return compute_warranties(
        rows,
        schema=kw.get("schema", world.schema),
        predictor=kw.get("predictor", world.predictor),
        ensemble=kw.get("ensemble", world.ensemble),
        policy=kw.get("policy", world.policy),
        margin=world.policy.recourse.margin if margin is None else margin,
    )


def test_warranty_fields_are_consistent(ensemble_world: StubWorld) -> None:
    rows = _modified_rows(ensemble_world)
    results = _warranties(ensemble_world, rows)
    assert len(results) == len(rows)
    for w in results:
        assert 0.0 <= w.value <= 1.0
        assert w.ci_low <= w.value <= w.ci_high
        assert w.value == min(w.model_shift_validity, w.noise_validity)
        assert w.n_models == len(ensemble_world.ensemble)
        assert w.n_noise == ensemble_world.policy.warranty.n_noise
        assert w.model_shift_validity * w.n_models == pytest.approx(
            round(w.model_shift_validity * w.n_models)
        )


def test_model_shift_validity_matches_an_independent_count(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    rows = _modified_rows(world, 6)
    bar = world.policy.decision.approval_threshold - world.policy.recourse.margin
    frame = world.schema.compute_derived(rows)[[f.name for f in world.schema.model_features]]
    for position, w in enumerate(_warranties(world, rows)):
        approvals = sum(
            1
            for member in world.ensemble
            if float(member.predict_proba(frame.iloc[[position]])[0]) <= bar
        )
        assert w.model_shift_validity == pytest.approx(approvals / len(world.ensemble))


def test_deterministic_and_independent_of_batch_composition(ensemble_world: StubWorld) -> None:
    rows = _modified_rows(ensemble_world, 6)
    first = _warranties(ensemble_world, rows)
    assert first == _warranties(ensemble_world, rows)
    last_alone = _warranties(ensemble_world, rows.iloc[[len(rows) - 1]])
    assert last_alone[0] == first[-1]  # same modified applicant, same warranty, whatever the batch


def test_empty_inputs(ensemble_world: StubWorld) -> None:
    assert _warranties(ensemble_world, _modified_rows(ensemble_world, 1).iloc[:0]) == []
    with pytest.raises(RecourseInputError, match="ensemble"):
        _warranties(ensemble_world, _modified_rows(ensemble_world, 1), ensemble=())


def test_a_higher_margin_never_raises_either_component(ensemble_world: StubWorld) -> None:
    rows = _modified_rows(ensemble_world)
    low = _warranties(ensemble_world, rows, margin=0.0)
    high = _warranties(ensemble_world, rows, margin=ensemble_world.policy.recourse.margin_max)
    for a, b in zip(low, high, strict=True):
        assert b.model_shift_validity <= a.model_shift_validity
        assert b.noise_validity <= a.noise_validity  # same draws, stricter bar


def test_noise_samples_have_the_documented_spread_and_respect_bounds(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    policy = tweak(world.policy, warranty={"n_noise": 4000})
    row = pd.DataFrame([world.applicant(world.rejected_indices()[0])])
    row["balance"] = 200_000.0
    row["limit"] = 800_000.0
    recorder = _Recorder(world.predictor)
    _warranties(world, row, policy=policy, predictor=recorder)
    noisy = recorder.frames[-1]  # the main model's frame = the noisy copies
    expected_sigma = 0.05 * 200_000.0  # relative 5% of the VALUE (not of the 1,000,000 range)
    assert noisy["balance"].std() == pytest.approx(expected_sigma, rel=0.05)
    assert noisy["balance"].mean() == pytest.approx(200_000.0, abs=4 * expected_sigma / 4000**0.5)
    assert noisy["limit"].nunique() == 1  # no noise declared, so unchanged
    # derived feature recomputed from the perturbed inputs
    np.testing.assert_allclose(noisy["utilization"], noisy["balance"] / noisy["limit"])


def test_perturbed_values_are_clipped_to_schema_bounds(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    schema = _with_noise(balance={"kind": "absolute", "value": 500_000.0})  # huge noise
    row = pd.DataFrame([world.applicant(world.rejected_indices()[0])])
    row["balance"] = 1000.0
    recorder = _Recorder(world.predictor)
    _warranties(world, row, schema=schema, predictor=recorder)
    noisy = recorder.frames[-1]
    assert noisy["balance"].min() >= 0.0
    assert noisy["balance"].max() <= 1_000_000.0
    assert (noisy["balance"] == 0.0).any()  # clipping actually happened


def test_unchanged_and_immutable_noisy_features_are_perturbed_too(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    schema = _with_noise(
        on_time_months={"kind": "absolute", "value": 2.0},  # mutable, but unchanged by the path
        limit={"kind": "relative", "value": 0.1},  # immutable
    )
    row = pd.DataFrame([world.applicant(world.rejected_indices()[0])])
    recorder = _Recorder(world.predictor)
    _warranties(world, row, schema=schema, predictor=recorder)
    noisy = recorder.frames[-1]
    assert noisy["on_time_months"].nunique() > 1
    assert noisy["limit"].nunique() > 1


def test_more_noise_never_helps_on_average(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    rows = _modified_rows(world)
    calm = _with_noise(balance={"kind": "relative", "value": 0.01})
    rough = _with_noise(balance={"kind": "relative", "value": 0.5})
    mean_calm = np.mean([w.noise_validity for w in _warranties(world, rows, schema=calm)])
    mean_rough = np.mean([w.noise_validity for w in _warranties(world, rows, schema=rough)])
    assert mean_rough <= mean_calm
    assert mean_rough < mean_calm  # the effect is visible, not just non-negative


def test_zero_noise_means_noise_validity_is_decided_by_the_model_alone(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    quiet = _with_noise(
        balance={"kind": "absolute", "value": 0.0},
        on_time_months={"kind": "absolute", "value": 0.0},
    )
    rows = _modified_rows(world, 8)
    for w in _warranties(world, rows, schema=quiet):
        assert w.noise_validity in (0.0, 1.0)  # all N copies identical
