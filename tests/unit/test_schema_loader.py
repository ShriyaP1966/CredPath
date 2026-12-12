"""Schema loader: typed objects from good YAML, every kind of bad YAML refused with clear errors."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import yaml

from credpath.common.config import PolicyConfig, load_policy, policy_hash
from credpath.common.errors import ConfigError, FormulaEvaluationError, SchemaError
from credpath.common.schema_loader import (
    load_schema,
    load_schema_text,
    main,
    schema_from_mapping,
)
from credpath.common.schema_models import FeatureType, Mutability
from credpath.common.yaml_io import load_yaml_text

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "tests" / "fixtures" / "sample.schema.yaml"
MALICIOUS = REPO / "tests" / "fixtures" / "malicious.schema.yaml"


def _feature(data: dict[str, Any], name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(f for f in data["features"] if f["name"] == name)
    return found


# ---- good schema ------------------------------------------------------------------------------


def test_sample_schema_loads_into_typed_objects() -> None:
    schema = load_schema(SAMPLE)
    assert schema.dataset_id == "sample_ds"
    balance = schema.feature("balance")
    assert balance.type is FeatureType.NUMERIC
    assert balance.mutability is Mutability.MUTABLE
    assert balance.bounds is not None
    assert (balance.bounds.min, balance.bounds.max) == (0, 1_000_000)
    assert schema.feature("on_time_months").lead_time_months == 3


def test_views_are_derived_from_the_schema_not_from_code() -> None:
    schema = load_schema(SAMPLE)
    names = lambda feats: [f.name for f in feats]  # noqa: E731
    assert names(schema.actionable_features) == [
        "balance",
        "on_time_months",
        "employment",
        "has_guarantor",
    ]
    assert names(schema.protected_features) == ["age_years"]
    assert names(schema.derived_features) == ["utilization"]
    assert "utilization" in names(schema.model_features)
    assert "utilization" not in names(schema.input_features)
    assert "applicant_id" not in names(schema.model_features)
    assert "age_years" not in names(schema.model_features)


def test_unknown_feature_lookup_raises_keyerror() -> None:
    with pytest.raises(KeyError):
        load_schema(SAMPLE).feature("nope")


def test_schema_objects_are_immutable() -> None:
    schema = load_schema(SAMPLE)
    with pytest.raises(Exception, match="frozen"):
        schema.dataset_id = "other"  # type: ignore[misc]


# ---- derived features -------------------------------------------------------------------------


def test_derived_feature_updates_when_its_inputs_change() -> None:
    schema = load_schema(SAMPLE)
    frame = pd.DataFrame({"balance": [100.0, 500.0], "limit": [1000.0, 1000.0]})
    out = schema.compute_derived(frame)
    assert out["utilization"].tolist() == pytest.approx([0.1, 0.5])
    frame["balance"] = [900.0, 100.0]
    assert schema.compute_derived(frame)["utilization"].tolist() == pytest.approx([0.9, 0.1])


def test_compute_derived_does_not_mutate_and_overwrites_stale_values() -> None:
    schema = load_schema(SAMPLE)
    frame = pd.DataFrame({"balance": [100.0], "limit": [1000.0], "utilization": [99.0]})
    before = frame.copy()
    out = schema.compute_derived(frame)
    pd.testing.assert_frame_equal(frame, before)
    assert out["utilization"].tolist() == pytest.approx([0.1])


def test_compute_derived_reports_missing_inputs_and_bad_data() -> None:
    schema = load_schema(SAMPLE)
    with pytest.raises(FormulaEvaluationError, match="utilization"):
        schema.compute_derived(pd.DataFrame({"balance": [1.0]}))
    with pytest.raises(FormulaEvaluationError, match="non-finite"):
        schema.compute_derived(pd.DataFrame({"balance": [1.0], "limit": [0.0]}))


def test_swap_test_editing_the_formula_changes_values_with_no_code_edit() -> None:
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    _feature(data, "utilization")["derived"]["formula"] = "balance * limit"
    schema = schema_from_mapping(data)
    out = schema.compute_derived(pd.DataFrame({"balance": [2.0], "limit": [3.0]}))
    assert out["utilization"].tolist() == [6.0]


def test_derived_depending_on_derived_is_ordered_correctly() -> None:
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    base = _feature(data, "utilization")
    data["features"].insert(  # dependent listed BEFORE the feature it depends on
        0,
        {
            **copy.deepcopy(base),
            "name": "double_util",
            "label_key": "feature.double_util.label",
            "bounds": {"min": 0, "max": 20},
            "derived": {"formula": "utilization * 2", "inputs": ["utilization"]},
        },
    )
    schema = schema_from_mapping(data)
    assert [f.name for f in schema.derived_features] == ["utilization", "double_util"]
    out = schema.compute_derived(pd.DataFrame({"balance": [100.0], "limit": [1000.0]}))
    assert out["double_util"].tolist() == pytest.approx([0.2])


# ---- bad schemas ------------------------------------------------------------------------------

Mutate = Callable[[dict[str, Any]], None]


def _add_feature(extra: dict[str, Any]) -> Mutate:
    def apply(d: dict[str, Any]) -> None:
        d["features"].append(
            {
                "label_key": "feature.x.label",
                "type": "numeric",
                "role": "feature",
                "mutability": "immutable",
                "bounds": {"min": 0, "max": 1},
                **extra,
            }
        )

    return apply


def _set_derived(formula: str, inputs: list[str]) -> Mutate:
    def apply(d: dict[str, Any]) -> None:
        _feature(d, "utilization")["derived"] = {"formula": formula, "inputs": inputs}

    return apply


BAD: dict[str, tuple[Mutate, str]] = {
    "duplicate_names": (_add_feature({"name": "balance"}), "more than once"),
    "name_with_space": (_add_feature({"name": "has space"}), "must start with a letter"),
    "name_with_dot": (_add_feature({"name": "a.b"}), "must start with a letter"),
    "name_starts_underscore": (_add_feature({"name": "_x"}), "must start with a letter"),
    "target_is_a_feature": (lambda d: d["target"].update(column="balance"), "target column"),
    "bounds_reversed": (
        lambda d: _feature(d, "limit").update(bounds={"min": 10, "max": 1}),
        "min must not exceed",
    ),
    "step_larger_than_range": (
        lambda d: _feature(d, "balance").update(step=10**9),
        "step is larger",
    ),
    "unknown_transition_category": (
        lambda d: _feature(d, "employment").update(allowed_transitions={"unemployed": ["pilot"]}),
        "unknown categories",
    ),
    "transitions_on_numeric": (
        lambda d: _feature(d, "balance").update(allowed_transitions={"a": ["b"]}),
        "only apply to categorical",
    ),
    "categories_on_numeric": (
        lambda d: _feature(d, "balance").update(categories=["a", "b"]),
        "categories only apply",
    ),
    "derived_unknown_input": (_set_derived("balance / nope", ["balance", "nope"]), "not a feature"),
    "derived_self_reference": (
        _set_derived("utilization + balance", ["utilization", "balance"]),
        "refers to itself",
    ),
    "derived_from_protected": (
        _set_derived("age_years + balance", ["age_years", "balance"]),
        "not a model feature",
    ),
    "derived_not_numeric": (
        lambda d: _feature(d, "utilization").update(type="binary"),
        "must be numeric",
    ),
    "formula_attribute_access_in_yaml": (
        _set_derived("balance.real + limit", ["balance", "limit"]),
        "formula",
    ),
    "formula_unknown_name": (_set_derived("balance + zzz", ["balance", "limit"]), "zzz"),
    "formula_unknown_function": (_set_derived("foo(balance, limit)", ["balance", "limit"]), "foo"),
    "formula_private_name": (_set_derived("_a + limit", ["_a", "limit"]), "private"),
    "formula_unused_input": (_set_derived("balance", ["balance", "limit"]), "not used"),
    "no_model_features": (
        lambda d: (
            [f.update(role="excluded", mutability="immutable") for f in d["features"]] and None
        ),
        "at least one feature",
    ),
}


@pytest.mark.parametrize("case", sorted(BAD))
def test_bad_schema_is_refused_with_a_clear_message(case: str) -> None:
    mutate, expected = BAD[case]
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    mutate(data)
    with pytest.raises(SchemaError) as info:
        schema_from_mapping(data)
    assert expected in str(info.value), str(info.value)
    assert info.value.problems


def test_derived_cycle_is_detected() -> None:
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    util = _feature(data, "utilization")
    other = {
        **copy.deepcopy(util),
        "name": "other_util",
        "label_key": "feature.other_util.label",
        "derived": {"formula": "utilization + 1", "inputs": ["utilization"]},
    }
    util["derived"] = {"formula": "other_util + 1", "inputs": ["other_util"]}
    data["features"].append(other)
    with pytest.raises(SchemaError, match="cycle"):
        schema_from_mapping(data)


def test_all_problems_are_reported_together() -> None:
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    _feature(data, "balance")["direction"] = "sideways"
    _feature(data, "limit")["bounds"] = {"min": 5}
    del data["target"]
    with pytest.raises(SchemaError) as info:
        schema_from_mapping(data)
    assert len(info.value.problems) >= 3


def test_json_schema_errors_include_a_path() -> None:
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    _feature(data, "balance")["direction"] = "sideways"
    with pytest.raises(SchemaError, match=r"features\[2\] \(balance\)\.direction"):
        schema_from_mapping(data)


# ---- malicious files (manual check 9) ---------------------------------------------------------


def test_malicious_schema_file_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    ran: list[str] = []
    monkeypatch.setattr(os, "system", lambda cmd: ran.append(str(cmd)))
    with pytest.raises(SchemaError, match="formula"):
        load_schema(MALICIOUS)
    assert ran == []


def test_yaml_python_object_tag_is_refused_not_executed(tmp_path: Path) -> None:
    marker = tmp_path / "pwned.txt"
    text = f"dataset_id: !!python/object/apply:builtins.open [{str(marker)!r}, w]\n"
    with pytest.raises(SchemaError, match="not valid YAML"):
        load_schema_text(text)
    assert not marker.exists()


def test_duplicate_yaml_keys_are_refused() -> None:
    text = SAMPLE.read_text(encoding="utf-8").replace(
        "role: protected\n    mutability: immutable",
        "role: protected\n    mutability: immutable\n    mutability: mutable",
        1,
    )
    with pytest.raises(SchemaError, match="duplicate key"):
        load_schema_text(text)


def test_non_mapping_and_garbage_yaml() -> None:
    with pytest.raises(SchemaError, match="mapping"):
        load_schema_text("- just\n- a list\n")
    with pytest.raises(SchemaError, match="not valid YAML"):
        load_schema_text("a: [unclosed\n")
    with pytest.raises(SchemaError):
        load_schema_text("")


def test_oversized_file_is_refused() -> None:
    with pytest.raises(SchemaError, match="larger than"):
        load_schema_text(SAMPLE.read_text(encoding="utf-8"), max_bytes=100)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(SchemaError, match="cannot read"):
        load_schema(tmp_path / "nope.yaml")


# ---- command line -----------------------------------------------------------------------------


def test_cli_ok_and_failure(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(SAMPLE)]) == 0
    assert capsys.readouterr().out.startswith("OK sample_ds")
    assert main([str(MALICIOUS)]) == 1
    assert "invalid feature schema" in capsys.readouterr().err


# ---- policy loading ---------------------------------------------------------------------------


def test_load_policy_and_hash(tmp_path: Path) -> None:
    policy = load_policy(REPO / "configs" / "policy.yaml")
    assert isinstance(policy, PolicyConfig)
    assert len(policy_hash(policy)) == 64
    assert policy_hash(policy) == policy_hash(load_policy(REPO / "configs" / "policy.yaml"))


def test_policy_hash_changes_when_a_value_changes(tmp_path: Path) -> None:
    text = (REPO / "configs" / "policy.yaml").read_text(encoding="utf-8")
    changed = tmp_path / "policy.yaml"
    changed.write_text(text.replace("max_paths: 3", "max_paths: 4"), encoding="utf-8")
    assert policy_hash(load_policy(changed)) != policy_hash(
        load_policy(REPO / "configs" / "policy.yaml")
    )


def test_load_policy_lists_problems(tmp_path: Path) -> None:
    bad = tmp_path / "policy.yaml"
    bad.write_text("decision:\n  approval_threshold: 5\nsurprise: 1\n", encoding="utf-8")
    with pytest.raises(ConfigError) as info:
        load_policy(bad)
    message = str(info.value)
    assert "decision.approval_threshold" in message
    assert "surprise" in message
    assert "recourse" in message  # missing sections are reported too


def test_load_yaml_text_rejects_duplicates_in_policy_too() -> None:
    with pytest.raises(ConfigError, match="duplicate key"):
        load_yaml_text("a: 1\na: 2\n", source="<test>")


def test_json_schema_error_names_the_feature_for_a_bad_formula() -> None:
    with pytest.raises(SchemaError, match=r"features\[2\] \(utilization\)\.derived\.formula"):
        load_schema(MALICIOUS)
