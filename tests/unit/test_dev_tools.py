"""The by-hand inspection tools (SYNTHETIC): they run, they label, and they catch real breaks."""

from __future__ import annotations

import pytest

from credpath.common.errors import CredPathError
from credpath.common.models import (
    RecoursePath,
    RecourseResult,
    RecourseStatus,
    RecourseStep,
)
from tests.support import dev_apply, dev_inspect
from tests.support.dev_inspect import Findings, check_result
from tests.support.lgbm_stub import StubWorld

pytestmark = pytest.mark.slow


def forged(world: StubWorld, steps: list[RecourseStep], risk: float = 0.1) -> RecourseResult:
    path = RecoursePath(
        steps=steps,
        cost=1.0,
        lead_time_months=max(s.lead_time_months for s in steps),
        predicted_risk=risk,
    )
    return RecourseResult(
        status=RecourseStatus.FEASIBLE, paths=[path], provenance=world.provenance, margin_used=0.0
    )


def step(feature: str, old: object, new: object) -> RecourseStep:
    return RecourseStep(feature=feature, **{"from": old, "to": new}, lead_time_months=0, cost=1.0)  # type: ignore[arg-type]


# ---- the checker catches each kind of break ----------------------------------------------------


@pytest.mark.parametrize(
    ("changed", "counter"),
    [
        (("limit", 100_000.0, 50_000.0), "not_actionable"),  # immutable feature changed
        (("balance", 20_000.0, 90_000.0), "rule_violations"),  # decrease_only raised
        (("balance", 20_000.0, -5.0), "rule_violations"),  # below the lower bound
        (("on_time_months", 10, 9), "rule_violations"),  # increase_only lowered
        (("employment", "unemployed", "astronaut"), "rule_violations"),  # unknown category
    ],
)
def test_check_result_flags_each_kind_of_rule_break(
    ensemble_world: StubWorld, changed: tuple[str, object, object], counter: str
) -> None:
    world = ensemble_world
    applicant = {
        "balance": 20_000.0,
        "limit": 100_000.0,
        "on_time_months": 10,
        "employment": "unemployed",
        "education": "college",
        "has_guarantor": False,
    }
    findings = Findings()
    lines = check_result(world, applicant, forged(world, [step(*changed)]), findings)
    assert getattr(findings, counter) >= 1
    assert findings.total_breaks >= 1
    assert any("BREAK" in line for line in lines)


def test_check_result_flags_a_value_outside_the_observed_range(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    low, high = world.plausibility.observed["balance"]
    applicant = {
        "balance": high,
        "limit": 100_000.0,
        "on_time_months": 10,
        "employment": "unemployed",
        "education": "college",
        "has_guarantor": False,
    }
    findings = Findings()
    # a legal value (inside the schema bounds, decreasing) that real data never reaches
    check_result(world, applicant, forged(world, [step("balance", high, low - 1000.0)]), findings)
    assert findings.outside_observed_range == 1


def test_check_result_accepts_a_clean_path(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    applicant = {
        "balance": 20_000.0,
        "limit": 100_000.0,
        "on_time_months": 10,
        "employment": "unemployed",
        "education": "college",
        "has_guarantor": False,
    }
    findings = Findings()
    check_result(
        world, applicant, forged(world, [step("balance", 20_000.0, 15_000.0)], 0.1), findings
    )
    assert (
        findings.not_actionable == findings.rule_violations == findings.outside_observed_range == 0
    )


# ---- the tools themselves ----------------------------------------------------------------------


def test_dev_inspect_runs_clean_and_labels_every_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert dev_inspect.main(["--applicants", "4"]) == 0
    out = capsys.readouterr().out
    assert "SYNTHETIC" in out.splitlines()[0]
    assert out.splitlines()[-1].startswith("[SYNTHETIC] checked 4 applicants")
    assert "BREAK" not in out


def test_dev_inspect_also_runs_on_the_second_schema(capsys: pytest.CaptureFixture[str]) -> None:
    assert dev_inspect.main(["--applicants", "6", "--schema", "second"]) == 0
    out = capsys.readouterr().out
    assert "loan_demo" in out
    assert "BREAK" not in out


def test_dev_apply_shows_the_decision_flip_and_the_derived_value(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert dev_apply.main(["--nth", "0"]) == 0
    out = capsys.readouterr().out
    assert "before: risk" in out
    assert "-> rejected" in out
    assert "-> approved" in out
    assert "derived utilization = balance / limit" in out


def test_dev_apply_with_your_own_edits(capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        dev_apply.main(["--nth", "0", "--edit", "balance=1000", "--edit", "has_guarantor=true"])
        == 0
    )
    out = capsys.readouterr().out
    assert "applying your edits" in out
    assert '"has_guarantor": true' in out


def test_dev_apply_rejects_bad_edits(ensemble_world: StubWorld) -> None:
    schema = ensemble_world.schema
    assert dev_apply.parse_edit(schema, "balance=2500") == ("balance", 2500.0)
    assert dev_apply.parse_edit(schema, "has_guarantor=TRUE") == ("has_guarantor", True)
    assert dev_apply.parse_edit(schema, "employment=part_time") == ("employment", "part_time")
    with pytest.raises(CredPathError):
        dev_apply.parse_edit(schema, "has_guarantor=maybe")
    with pytest.raises(CredPathError):
        dev_apply.parse_edit(schema, "employment=astronaut")
    with pytest.raises(KeyError):
        dev_apply.parse_edit(schema, "no_such_feature=1")
