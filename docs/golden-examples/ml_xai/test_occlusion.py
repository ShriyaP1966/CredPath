"""Tests for the golden ML/XAI function: behaviour, determinism, properties, error handling."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from numpy.typing import NDArray
from occlusion import AttributionInputError, occlusion_attributions

from credpath.common.config import PolicyConfig
from credpath.common.models import Predictor

REPO = Path(__file__).resolve().parents[3]


class _LinearPredictor(Predictor):
    """Test stub: risk = sigmoid(2 * a - b); column `c` is deliberately ignored."""

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        z = 2.0 * X["a"].to_numpy(dtype=float) - X["b"].to_numpy(dtype=float)
        return 1.0 / (1.0 + np.exp(-z))


@pytest.fixture
def background() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    return pd.DataFrame(
        {"a": rng.normal(size=200), "b": rng.normal(size=200), "c": rng.normal(size=200)}
    )


@pytest.fixture
def row() -> pd.DataFrame:
    return pd.DataFrame({"a": [2.0], "b": [-1.0], "c": [5.0]})


@pytest.fixture
def policy() -> PolicyConfig:
    text = (REPO / "configs" / "policy.yaml").read_text(encoding="utf-8")
    return PolicyConfig.model_validate(yaml.safe_load(text))


def _features_from_schema() -> list[str]:
    """The feature list comes from the schema, never from a literal in the code under test."""
    text = (REPO / "tests" / "fixtures" / "sample.schema.yaml").read_text(encoding="utf-8")
    schema: dict[str, Any] = yaml.safe_load(text)
    return [f["name"] for f in schema["features"] if f["role"] == "feature" and "derived" not in f]


def test_sizes_and_seed_come_from_policy(
    policy: PolicyConfig, row: pd.DataFrame, background: pd.DataFrame
) -> None:
    result = occlusion_attributions(
        _LinearPredictor(),
        row,
        background,
        ["a", "b", "c"],
        n_samples=policy.xai.lime_num_samples,
        seed=policy.xai.lime_seeds[0],
    )
    assert {a.feature for a in result} == {"a", "b", "c"}


def test_ignored_feature_gets_zero(row: pd.DataFrame, background: pd.DataFrame) -> None:
    result = {
        a.feature: a.value
        for a in occlusion_attributions(
            _LinearPredictor(), row, background, ["a", "b", "c"], n_samples=50, seed=1
        )
    }
    assert result["c"] == pytest.approx(0.0, abs=1e-12)  # float rounding, not exact


def test_signs_match_the_model(row: pd.DataFrame, background: pd.DataFrame) -> None:
    # a=2 is high (raises risk vs typical), b=-1 is low (raises risk because b lowers z).
    result = {
        a.feature: a.value
        for a in occlusion_attributions(
            _LinearPredictor(), row, background, ["a", "b"], n_samples=200, seed=1
        )
    }
    assert result["a"] > 0
    assert result["b"] > 0


def test_sorted_by_absolute_value(row: pd.DataFrame, background: pd.DataFrame) -> None:
    result = occlusion_attributions(
        _LinearPredictor(), row, background, ["c", "b", "a"], n_samples=50, seed=1
    )
    magnitudes = [abs(a.value) for a in result]
    assert magnitudes == sorted(magnitudes, reverse=True)


def test_deterministic_for_a_fixed_seed(row: pd.DataFrame, background: pd.DataFrame) -> None:
    args = (_LinearPredictor(), row, background, ["a", "b", "c"])
    first = occlusion_attributions(*args, n_samples=50, seed=7)
    assert first == occlusion_attributions(*args, n_samples=50, seed=7)
    assert first != occlusion_attributions(*args, n_samples=50, seed=8)


def test_inputs_are_not_mutated(row: pd.DataFrame, background: pd.DataFrame) -> None:
    row_before, bg_before = row.copy(), background.copy()
    occlusion_attributions(_LinearPredictor(), row, background, ["a", "b"], n_samples=20, seed=1)
    pd.testing.assert_frame_equal(row, row_before)
    pd.testing.assert_frame_equal(background, bg_before)


@settings(max_examples=30, deadline=None)
@given(order=st.permutations(["a", "b", "c"]), subset=st.integers(min_value=1, max_value=3))
def test_a_features_value_does_not_depend_on_order_or_company(
    order: list[str], subset: int
) -> None:
    rng = np.random.default_rng(0)
    bg = pd.DataFrame({k: rng.normal(size=50) for k in "abc"})
    row = pd.DataFrame({"a": [2.0], "b": [-1.0], "c": [5.0]})
    alone = {
        a.feature: a.value
        for a in occlusion_attributions(_LinearPredictor(), row, bg, ["a"], n_samples=30, seed=3)
    }
    chosen = occlusion_attributions(
        _LinearPredictor(), row, bg, order[:subset], n_samples=30, seed=3
    )
    for attribution in chosen:
        if attribution.feature == "a":
            assert attribution.value == pytest.approx(alone["a"])


def test_empty_feature_list_gives_empty_result(row: pd.DataFrame, background: pd.DataFrame) -> None:
    assert (
        occlusion_attributions(_LinearPredictor(), row, background, [], n_samples=5, seed=1) == []
    )


def test_schema_features_missing_from_data_raise_a_clear_error(
    row: pd.DataFrame, background: pd.DataFrame
) -> None:
    with pytest.raises(AttributionInputError, match="missing"):
        occlusion_attributions(
            _LinearPredictor(), row, background, _features_from_schema(), n_samples=5, seed=1
        )


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"n_samples": 0}, "n_samples"),
        ({"features": ["a", "a"]}, "repeat"),
        ({"features": ["nope"]}, "missing"),
    ],
)
def test_bad_arguments_raise(
    row: pd.DataFrame, background: pd.DataFrame, kwargs: dict[str, Any], match: str
) -> None:
    args: dict[str, Any] = {"features": ["a"], "n_samples": 5, "seed": 1} | kwargs
    with pytest.raises(AttributionInputError, match=match):
        occlusion_attributions(
            _LinearPredictor(),
            row,
            background,
            args.pop("features"),
            n_samples=args["n_samples"],
            seed=args["seed"],
        )


def test_needs_exactly_one_row_and_a_background(background: pd.DataFrame) -> None:
    two_rows = pd.DataFrame({"a": [1.0, 2.0], "b": [0.0, 0.0], "c": [0.0, 0.0]})
    with pytest.raises(AttributionInputError, match="exactly one"):
        occlusion_attributions(_LinearPredictor(), two_rows, background, ["a"], n_samples=5, seed=1)
    one_row = two_rows.iloc[:1]
    with pytest.raises(AttributionInputError, match="background"):
        occlusion_attributions(
            _LinearPredictor(), one_row, background.iloc[:0], ["a"], n_samples=5, seed=1
        )
