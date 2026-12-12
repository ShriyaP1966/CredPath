"""configs/policy.yaml matches its typed shape, and docs/policy-keys.md documents every key."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from credpath.common.config import PolicyConfig


def _leaf_keys(model: type[Any], prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for name, field in model.model_fields.items():
        annotation = field.annotation
        if isinstance(annotation, type) and hasattr(annotation, "model_fields"):
            keys |= _leaf_keys(annotation, f"{prefix}{name}.")
        else:
            keys.add(f"{prefix}{name}")
    return keys


def test_policy_yaml_validates(policy_yaml: dict[str, Any]) -> None:
    policy = PolicyConfig.model_validate(policy_yaml)
    assert 0 < policy.decision.approval_threshold < 1


def test_policy_has_no_code_defaults() -> None:
    """Every field is required: values come from YAML, never from code."""
    with pytest.raises(ValidationError):
        PolicyConfig.model_validate({})

    def walk(model: type[Any]) -> None:
        for name, field in model.model_fields.items():
            assert field.is_required(), f"{model.__name__}.{name} has a default in code"
            annotation = field.annotation
            if isinstance(annotation, type) and hasattr(annotation, "model_fields"):
                walk(annotation)

    walk(PolicyConfig)


def test_every_yaml_key_is_known_and_every_known_key_is_in_yaml(
    policy_yaml: dict[str, Any],
) -> None:
    yaml_keys = {f"{sec}.{key}" for sec, body in policy_yaml.items() for key in body}
    assert yaml_keys == _leaf_keys(PolicyConfig)


def test_policy_keys_doc_lists_every_key() -> None:
    text = (Path(__file__).resolve().parents[2] / "docs" / "policy-keys.md").read_text(
        encoding="utf-8"
    )
    documented = set(re.findall(r"^\| `([a-z_]+\.[a-z_]+)` \|", text, flags=re.MULTILINE))
    assert documented == _leaf_keys(PolicyConfig)


def _mutated(policy_yaml: dict[str, Any], section: str, key: str, value: Any) -> dict[str, Any]:
    data = copy.deepcopy(policy_yaml)
    data[section][key] = value
    return data


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("decision", "approval_threshold", 0.0),
        ("decision", "approval_threshold", 1.0),
        ("recourse", "max_paths", 0),
        ("recourse", "beam_width", 0),
        ("recourse", "margin_step", 0),
        ("recourse", "change_penalty", -1),
        ("recourse", "cost_cap", 0),
        ("plausibility", "radius_percentile", 0),
        ("plausibility", "radius_percentile", 101),
        ("warranty", "min_warranty", 1.5),
        ("warranty", "confidence_level", 1.0),
        ("warranty", "n_noise", 0),
        ("ensemble", "warranty_size", 0),
        ("xai", "lime_seeds", []),
        ("xai", "top_k", 0),
        ("xai", "top_k", -3),
        ("xai", "top_k", 2.5),
        ("xai", "top_k", "five"),
        ("reliability", "train_rows", 0),
        ("reliability", "train_rows", -100),
        ("reliability", "train_rows", 1999.5),
        ("reliability", "train_rows", None),
        ("reliability", "review_budget", -0.1),
        ("api_guard", "output_decimals", -1),
        ("recourse", "margin", float("nan")),
    ],
)
def test_out_of_range_values_rejected(
    policy_yaml: dict[str, Any], section: str, key: str, value: Any
) -> None:
    with pytest.raises(ValidationError):
        PolicyConfig.model_validate(_mutated(policy_yaml, section, key, value))


def test_unknown_key_rejected(policy_yaml: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PolicyConfig.model_validate(_mutated(policy_yaml, "recourse", "beamwidth", 5))
    data = copy.deepcopy(policy_yaml)
    data["surprise"] = {}
    with pytest.raises(ValidationError):
        PolicyConfig.model_validate(data)


def test_margin_cross_checks(policy_yaml: dict[str, Any]) -> None:
    threshold = policy_yaml["decision"]["approval_threshold"]
    with pytest.raises(ValidationError, match="margin_max"):
        PolicyConfig.model_validate(
            _mutated(
                policy_yaml, "recourse", "margin", policy_yaml["recourse"]["margin_max"] + 0.01
            )
        )
    with pytest.raises(ValidationError, match="approval_threshold"):
        PolicyConfig.model_validate(_mutated(policy_yaml, "recourse", "margin_max", threshold))


def test_changing_a_yaml_value_changes_the_parsed_policy(policy_yaml: dict[str, Any]) -> None:
    """Mini swap test: behaviour follows the YAML, with no code edit."""
    base = PolicyConfig.model_validate(policy_yaml)
    changed = PolicyConfig.model_validate(_mutated(policy_yaml, "recourse", "max_paths", 7))
    assert changed.recourse.max_paths == 7 != base.recourse.max_paths


@pytest.mark.parametrize(("section", "key"), [("xai", "top_k"), ("reliability", "train_rows")])
def test_the_v0_1_5_keys_are_required_and_flow_through(
    policy_yaml: dict[str, Any], section: str, key: str
) -> None:
    """Required, no code default; a YAML edit changes the parsed policy with no code edit."""
    missing = copy.deepcopy(policy_yaml)
    del missing[section][key]
    with pytest.raises(ValidationError, match=key):
        PolicyConfig.model_validate(missing)
    parsed = PolicyConfig.model_validate(_mutated(policy_yaml, section, key, 7))
    assert getattr(getattr(parsed, section), key) == 7
    assert getattr(getattr(PolicyConfig.model_validate(policy_yaml), section), key) != 7


def test_the_starting_values_are_the_ones_the_lead_chose(policy_yaml: dict[str, Any]) -> None:
    policy = PolicyConfig.model_validate(policy_yaml)
    assert (policy.xai.top_k, policy.reliability.train_rows) == (5, 2000)
