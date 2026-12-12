"""Plausibility: observed ranges and kNN radius, built from real (here synthetic) rows."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from credpath.common.config import PlausibilityPolicy, load_policy
from credpath.common.errors import RecourseInputError
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.plausibility import build_plausibility
from tests.support.population import make_population

REPO = __import__("pathlib").Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def schema() -> FeatureSchema:
    return load_schema(REPO / "tests" / "fixtures" / "sample.schema.yaml")


@pytest.fixture(scope="module")
def policy() -> PlausibilityPolicy:
    return load_policy(REPO / "configs" / "policy.yaml").plausibility


@pytest.fixture(scope="module")
def background() -> pd.DataFrame:
    return make_population(400, seed=1)


def test_most_real_rows_are_plausible_at_the_policy_percentile(
    schema: FeatureSchema, policy: PlausibilityPolicy, background: pd.DataFrame
) -> None:
    model = build_plausibility(
        background, schema, knn_k=policy.knn_k, radius_percentile=policy.radius_percentile
    )
    frame = schema.compute_derived(background)[[f.name for f in schema.model_features]]
    share = model.is_plausible(frame).mean()
    # leave-one-out radius at the p-th percentile: about p% of real rows fall inside it
    assert share >= policy.radius_percentile / 100 - 0.02


def test_lower_percentile_means_a_smaller_radius(
    schema: FeatureSchema, policy: PlausibilityPolicy, background: pd.DataFrame
) -> None:
    tight = build_plausibility(background, schema, knn_k=policy.knn_k, radius_percentile=50)
    loose = build_plausibility(background, schema, knn_k=policy.knn_k, radius_percentile=99)
    assert tight.radius < loose.radius


def _row(**overrides: object) -> pd.DataFrame:
    base: dict[str, object] = {
        "balance": 100_000.0,
        "limit": 400_000.0,
        "on_time_months": 18,
        "employment": "full_time",
        "education": "college",
        "has_guarantor": False,
    }
    return pd.DataFrame([base | overrides])


def test_value_outside_observed_range_is_rejected(
    schema: FeatureSchema, policy: PlausibilityPolicy, background: pd.DataFrame
) -> None:
    model = build_plausibility(
        background, schema, knn_k=policy.knn_k, radius_percentile=100
    )  # 100th percentile: only the range check can reject
    lowest = float(background["limit"].min())
    frame = schema.compute_derived(_row(limit=lowest - 1000.0))[
        [f.name for f in schema.model_features]
    ]
    assert not model.is_plausible(frame)[0]


def test_far_from_real_applicants_is_rejected_but_typical_is_accepted(
    schema: FeatureSchema, policy: PlausibilityPolicy, background: pd.DataFrame
) -> None:
    model = build_plausibility(
        background, schema, knn_k=policy.knn_k, radius_percentile=policy.radius_percentile
    )
    cols = [f.name for f in schema.model_features]
    typical = schema.compute_derived(background.iloc[[0]])[cols]
    assert model.is_plausible(typical)[0]
    # An unusual combination: tiny limit with maximal balance never co-occurs in the population.
    odd = schema.compute_derived(
        _row(balance=float(background["balance"].max()), limit=float(background["limit"].min()))
    )[cols]
    assert not model.is_plausible(odd)[0]


def test_empty_frame_and_determinism(
    schema: FeatureSchema, policy: PlausibilityPolicy, background: pd.DataFrame
) -> None:
    a = build_plausibility(background, schema, knn_k=policy.knn_k, radius_percentile=90)
    b = build_plausibility(background, schema, knn_k=policy.knn_k, radius_percentile=90)
    assert a.radius == b.radius
    assert a.is_plausible(pd.DataFrame()).shape == (0,)
    np.testing.assert_array_equal(a.encoded_background, b.encoded_background)


def test_input_errors(schema: FeatureSchema, background: pd.DataFrame) -> None:
    with pytest.raises(RecourseInputError, match="missing columns"):
        build_plausibility(
            background.drop(columns=["balance"]), schema, knn_k=3, radius_percentile=90
        )
    with pytest.raises(RecourseInputError, match="need more than"):
        build_plausibility(background.iloc[:3], schema, knn_k=3, radius_percentile=90)
    bad = background.copy()
    bad.loc[bad.index[0], "education"] = "wizard"
    with pytest.raises(RecourseInputError, match="categories"):
        build_plausibility(bad, schema, knn_k=3, radius_percentile=90)


def test_unknown_category_in_candidates_is_not_silently_plausible(
    schema: FeatureSchema, policy: PlausibilityPolicy, background: pd.DataFrame
) -> None:
    model = build_plausibility(background, schema, knn_k=policy.knn_k, radius_percentile=95)
    cols = [f.name for f in schema.model_features]
    frame = schema.compute_derived(_row(education="wizard"))[cols]
    with pytest.raises(RecourseInputError):
        model.is_plausible(frame)
