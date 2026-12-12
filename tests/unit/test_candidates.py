"""Candidate generation: only allowed moves, driven entirely by schema + policy."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from credpath.common.config import RecoursePolicy, load_policy
from credpath.common.errors import RecourseInputError
from credpath.common.schema_loader import load_schema, schema_from_mapping
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.candidates import generate_candidates

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "tests" / "fixtures" / "sample.schema.yaml"


@pytest.fixture
def schema() -> FeatureSchema:
    return load_schema(SAMPLE)


@pytest.fixture
def policy() -> RecoursePolicy:
    return load_policy(REPO / "configs" / "policy.yaml").recourse


def applicant(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "balance": 5000,
        "limit": 100_000,
        "on_time_months": 2,
        "employment": "unemployed",
        "education": "school",
        "has_guarantor": False,
    }
    return base | overrides


def test_only_actionable_features_get_candidates(
    schema: FeatureSchema, policy: RecoursePolicy
) -> None:
    out = generate_candidates(schema, applicant(), policy, {})
    assert list(out) == [f.name for f in schema.actionable_features]
    for forbidden in ("limit", "utilization", "education", "age_years", "applicant_id"):
        assert forbidden not in out


def test_decrease_only_never_increases_and_respects_bounds(
    schema: FeatureSchema, policy: RecoursePolicy
) -> None:
    moves = generate_candidates(schema, applicant(balance=5000), policy, {})["balance"]
    assert [m.to_value for m in moves] == [4000, 3000, 2000, 1000, 0]  # stops at the lower bound
    assert all(m.kind == "decrease" and m.to_value < m.from_value for m in moves)
    assert all(isinstance(m.to_value, int) for m in moves)  # integers stay integral


def test_step_multiples_come_from_policy(schema: FeatureSchema, policy: RecoursePolicy) -> None:
    limited = policy.model_copy(update={"max_step_multiples": 2})
    moves = generate_candidates(schema, applicant(balance=500_000), limited, {})["balance"]
    assert [m.to_value for m in moves] == [499_000, 498_000]


def test_increase_only_time_gated_feature(schema: FeatureSchema, policy: RecoursePolicy) -> None:
    moves = generate_candidates(schema, applicant(on_time_months=34), policy, {})["on_time_months"]
    assert [m.to_value for m in moves] == [35, 36]  # capped by the upper bound
    assert all(m.lead_time_months == 3 and m.kind == "increase" for m in moves)


def test_observed_range_limits_candidates(schema: FeatureSchema, policy: RecoursePolicy) -> None:
    moves = generate_candidates(
        schema, applicant(on_time_months=2), policy, {"on_time_months": (0, 5)}
    )["on_time_months"]
    assert [m.to_value for m in moves] == [3, 4, 5]


def test_cost_is_weight_times_normalised_change(
    schema: FeatureSchema, policy: RecoursePolicy
) -> None:
    move = generate_candidates(schema, applicant(balance=5000), policy, {})["balance"][1]
    # cost_weight 1.0, change 2000 over range 1_000_000
    assert move.cost == pytest.approx(1.0 * 2000 / 1_000_000)


def test_categorical_moves_follow_allowed_transitions(
    schema: FeatureSchema, policy: RecoursePolicy
) -> None:
    out = generate_candidates(schema, applicant(employment="unemployed"), policy, {})
    assert [(m.to_value, m.cost) for m in out["employment"]] == [("part_time", 2.0)]
    assert (
        generate_candidates(schema, applicant(employment="full_time"), policy, {})["employment"]
        == []
    )


def test_binary_toggle_and_direction(schema: FeatureSchema, policy: RecoursePolicy) -> None:
    (move,) = generate_candidates(schema, applicant(has_guarantor=False), policy, {})[
        "has_guarantor"
    ]
    assert move.to_value is True
    assert move.cost == 1.5
    (back,) = generate_candidates(schema, applicant(has_guarantor=True), policy, {})[
        "has_guarantor"
    ]
    assert back.to_value is False
    as_int = generate_candidates(schema, applicant(has_guarantor=0), policy, {})["has_guarantor"]
    assert as_int[0].to_value == 1


def test_binary_direction_is_respected(policy: RecoursePolicy) -> None:
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    for f in data["features"]:
        if f["name"] == "has_guarantor":
            f["direction"] = "increase_only"
    schema = schema_from_mapping(data)
    assert (
        generate_candidates(schema, applicant(has_guarantor=True), policy, {})["has_guarantor"]
        == []
    )
    assert (
        generate_candidates(schema, applicant(has_guarantor=False), policy, {})["has_guarantor"]
        != []
    )


def test_ordinal_moves_by_rank_and_direction(policy: RecoursePolicy) -> None:
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    for f in data["features"]:
        if f["name"] == "education":
            f.update(mutability="mutable", direction="increase_only", cost_weight=3.0)
    schema = schema_from_mapping(data)
    moves = generate_candidates(schema, applicant(education="school"), policy, {})["education"]
    assert [m.to_value for m in moves] == ["college", "graduate"]
    assert [m.cost for m in moves] == [pytest.approx(1.5), pytest.approx(3.0)]
    top = generate_candidates(schema, applicant(education="graduate"), policy, {})["education"]
    assert top == []


@pytest.mark.parametrize(
    "bad",
    [{"balance": float("nan")}, {"employment": "astronaut"}],
)
def test_bad_values_raise(
    schema: FeatureSchema, policy: RecoursePolicy, bad: dict[str, Any]
) -> None:
    with pytest.raises(RecourseInputError):
        generate_candidates(schema, applicant(**bad), policy, {})


def test_missing_value_raises(schema: FeatureSchema, policy: RecoursePolicy) -> None:
    incomplete = applicant()
    del incomplete["balance"]
    with pytest.raises(RecourseInputError, match="balance"):
        generate_candidates(schema, incomplete, policy, {})


def test_swap_test_schema_edit_changes_candidates(policy: RecoursePolicy) -> None:
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    for f in data["features"]:
        if f["name"] == "balance":
            f["direction"] = "both"
    both = generate_candidates(schema_from_mapping(data), applicant(balance=500_000), policy, {})
    kinds = {m.kind for m in both["balance"]}
    assert kinds == {"increase", "decrease"}


def test_immutable_marking_removes_a_feature(policy: RecoursePolicy) -> None:
    data = copy.deepcopy(yaml.safe_load(SAMPLE.read_text(encoding="utf-8")))
    for f in data["features"]:
        if f["name"] == "balance":
            f["mutability"] = "immutable"
    out = generate_candidates(schema_from_mapping(data), applicant(), policy, {})
    assert "balance" not in out


@given(
    current=st.integers(min_value=0, max_value=1_000_000),
    multiples=st.integers(min_value=1, max_value=50),
)
def test_candidates_stay_inside_bounds_for_any_start(current: int, multiples: int) -> None:
    schema = load_schema(SAMPLE)
    policy = load_policy(REPO / "configs" / "policy.yaml").recourse
    limited = policy.model_copy(update={"max_step_multiples": multiples})
    moves = generate_candidates(schema, applicant(balance=current), limited, {})["balance"]
    assert len(moves) <= multiples
    for move in moves:
        assert 0 <= move.to_value <= 1_000_000
        assert move.to_value < current
        assert move.cost >= 0
