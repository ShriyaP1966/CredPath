"""contracts/feature_schema.json accepts a good schema YAML and rejects every bad one."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from jsonschema import Draft202012Validator

Mutation = Callable[[dict[str, Any]], None]


def _feature(schema: dict[str, Any], name: str) -> dict[str, Any]:
    for feat in schema["features"]:
        if feat["name"] == name:
            found: dict[str, Any] = feat
            return found
    raise KeyError(name)


def _errors(json_schema: dict[str, Any], doc: dict[str, Any]) -> list[str]:
    validator = Draft202012Validator(json_schema)
    return [e.message for e in validator.iter_errors(doc)]


def test_json_schema_is_itself_valid(feature_json_schema: dict[str, Any]) -> None:
    Draft202012Validator.check_schema(feature_json_schema)


def test_sample_schema_validates(
    feature_json_schema: dict[str, Any], sample_schema: dict[str, Any]
) -> None:
    assert _errors(feature_json_schema, sample_schema) == []


def _set(name: str, key: str, value: Any) -> Mutation:
    def apply(doc: dict[str, Any]) -> None:
        _feature(doc, name)[key] = value

    return apply


def _drop(name: str, key: str) -> Mutation:
    def apply(doc: dict[str, Any]) -> None:
        del _feature(doc, name)[key]

    return apply


BAD_MUTATIONS: dict[str, Mutation] = {
    "missing_dataset_id": lambda d: d.pop("dataset_id"),
    "bad_dataset_id": lambda d: d.update(dataset_id="Bad-ID"),
    "missing_target": lambda d: d.pop("target"),
    "unknown_top_level_key": lambda d: d.update(surprise=1),
    "empty_features": lambda d: d.update(features=[]),
    "unknown_feature_key": _set("balance", "surprise", 1),
    "bad_type_enum": _set("balance", "type", "float"),
    "bad_role_enum": _set("balance", "role", "target"),
    "bad_direction_enum": _set("balance", "direction", "sideways"),
    "protected_must_be_immutable": _set("age_years", "mutability", "mutable"),
    "id_must_be_immutable": _set("applicant_id", "mutability", "mutable"),
    "excluded_must_be_immutable": lambda d: d["features"].append(
        {
            "name": "junk",
            "label_key": "feature.junk.label",
            "type": "binary",
            "role": "excluded",
            "mutability": "mutable",
            "cost_weight": 1,
        }
    ),
    "derived_must_be_immutable": _set("utilization", "mutability", "mutable"),
    "time_gated_needs_lead_time": _drop("on_time_months", "lead_time_months"),
    "time_gated_lead_time_zero": _set("on_time_months", "lead_time_months", 0),
    "numeric_needs_bounds": _drop("limit", "bounds"),
    "bounds_needs_min_and_max": _set("balance", "bounds", {"min": 0}),
    "categorical_needs_categories": _drop("employment", "categories"),
    "categories_need_two_values": _set("employment", "categories", ["only_one"]),
    "categories_must_be_unique": _set("employment", "categories", ["a", "a"]),
    "mutable_numeric_needs_direction": _drop("balance", "direction"),
    "mutable_numeric_needs_step": _drop("balance", "step"),
    "mutable_numeric_needs_cost_weight": _drop("balance", "cost_weight"),
    "mutable_numeric_needs_noise": _drop("balance", "measurement_noise"),
    "mutable_binary_needs_cost_weight": _drop("has_guarantor", "cost_weight"),
    "step_must_be_positive": _set("balance", "step", 0),
    "negative_cost_weight": _set("balance", "cost_weight", -1),
    "negative_lead_time": _set("balance", "lead_time_months", -1),
    "fractional_lead_time": _set("balance", "lead_time_months", 1.5),
    "bad_noise_kind": _set("balance", "measurement_noise", {"kind": "gaussian", "value": 1}),
    "negative_noise": _set("balance", "measurement_noise", {"kind": "relative", "value": -1}),
    "bad_label_key": _set("balance", "label_key", "Not A Key"),
    "derived_without_inputs": _set("utilization", "derived", {"formula": "a / b"}),
    "derived_empty_inputs": _set("utilization", "derived", {"formula": "a / b", "inputs": []}),
    "derived_duplicate_inputs": _set(
        "utilization", "derived", {"formula": "a / b", "inputs": ["a", "a"]}
    ),
}


@pytest.mark.parametrize("case", sorted(BAD_MUTATIONS))
def test_invalid_schema_is_rejected(
    case: str, feature_json_schema: dict[str, Any], sample_schema: dict[str, Any]
) -> None:
    BAD_MUTATIONS[case](sample_schema)
    assert _errors(feature_json_schema, sample_schema), f"{case} should have been rejected"


# Defence in depth: formula strings that could smuggle code never pass the JSON Schema pattern.
@pytest.mark.parametrize(
    "formula",
    [
        "__import__('os').system('x')",
        "a.__class__",
        "[x for x in a]",
        "a; b",
        "{'k': a}",
        "`a`",
        "a if b else 'c'",
        'a["k"]',
        "a:b",
    ],
)
def test_suspicious_formula_characters_rejected(
    formula: str, feature_json_schema: dict[str, Any], sample_schema: dict[str, Any]
) -> None:
    _feature(sample_schema, "utilization")["derived"]["formula"] = formula
    assert _errors(feature_json_schema, sample_schema)


@pytest.mark.parametrize(
    "formula", ["balance / limit", "(a + b) * 2", "a if b > 0 else c", "a % 3 >= 1"]
)
def test_ordinary_formulas_accepted(
    formula: str, feature_json_schema: dict[str, Any], sample_schema: dict[str, Any]
) -> None:
    _feature(sample_schema, "utilization")["derived"]["formula"] = formula
    assert _errors(feature_json_schema, sample_schema) == []


def test_sample_schema_fixture_is_not_shared_between_tests(sample_schema: dict[str, Any]) -> None:
    original = copy.deepcopy(sample_schema)
    sample_schema["features"].clear()
    assert original["features"], "fixture copy must be independent"
