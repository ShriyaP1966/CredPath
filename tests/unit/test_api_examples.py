"""The examples in docs/api-integration.md are generated from the code and must match it."""

from __future__ import annotations

import pytest

from credpath.common.models import DecisionResponse, RecourseResult
from tests.support.api_examples import documented, generate

pytestmark = pytest.mark.slow


def test_every_documented_example_equals_what_the_code_produces_now() -> None:
    fresh = generate()
    shown = documented()
    assert set(shown) == set(fresh), (
        "a marked example is missing from the doc or from the generator"
    )
    for name, value in fresh.items():
        assert shown[name] == value, (
            f"docs/api-integration.md example {name!r} is stale: "
            "run `python -m tests.support.api_examples --write`"
        )


def test_documented_bodies_are_valid_contract_objects() -> None:
    shown = documented()
    RecourseResult.model_validate(shown["recourse_response"])
    DecisionResponse.model_validate(shown["decisions_response_before_recourse"])
    for name in (
        "error_409_already_approved",
        "error_422_invalid_field",
        "error_400_invalid_json",
        "error_413_body_too_large",
    ):
        errors = shown[name]["errors"]
        assert set(errors[0]) == {"key", "params"}


def test_the_doc_labels_its_examples_synthetic() -> None:
    from tests.support.api_examples import DOC

    text = DOC.read_text(encoding="utf-8")
    section = text.split("## Request and response examples (SYNTHETIC)", 1)[1].split(
        "## Extraction guard", 1
    )[0]
    assert "SYNTHETIC" in section.splitlines()[2]
    assert "guarantee" not in section.lower()
