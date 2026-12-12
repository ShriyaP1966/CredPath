"""Contracts v0.1: models import, round-trip, and enforce their invariants."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st
from numpy.typing import NDArray
from pydantic import ValidationError

from credpath.common.errors import ContributionsNotSupportedError, PredictorOutputError
from credpath.common.models import (
    Attribution,
    AuditEventType,
    AuditRecord,
    BundleManifest,
    Decision,
    DecisionLabel,
    DecisionResponse,
    Explanation,
    KeyedMessage,
    Predictor,
    Provenance,
    RecoursePath,
    RecourseResult,
    RecourseStatus,
    RecourseStep,
    Reliability,
    RoadmapMilestone,
    Warranty,
    checked_predict_proba,
)

H1 = "a" * 64
H2 = "b" * 64


def provenance() -> Provenance:
    return Provenance(
        model_version="v0", bundle_hash=H1, config_hash=H2, created_at=datetime.now(UTC)
    )


def step(feature: str = "f1", lead: int = 0, frm: Any = 10, to: Any = 5) -> RecourseStep:
    return RecourseStep(feature=feature, **{"from": frm, "to": to}, lead_time_months=lead, cost=1.0)


def warranty(msv: float = 0.9, nv: float = 0.95) -> Warranty:
    value = min(msv, nv)
    return Warranty(
        value=value,
        ci_low=max(0.0, value - 0.05),
        ci_high=min(1.0, value + 0.05),
        model_shift_validity=msv,
        noise_validity=nv,
        n_models=20,
        n_noise=200,
    )


def path(**kw: Any) -> RecoursePath:
    base: dict[str, Any] = {
        "steps": [step("f1", 0), step("f2", 3)],
        "cost": 2.5,
        "lead_time_months": 3,
        "predicted_risk": 0.1,
    }
    base.update(kw)
    return RecoursePath(**base)


# ---- KeyedMessage / scalars -----------------------------------------------------------------


@pytest.mark.parametrize("key", ["path.step.decrease", "feature.LIMIT_BAL.label", "a.b"])
def test_valid_message_keys(key: str) -> None:
    assert KeyedMessage(key=key).key == key


@pytest.mark.parametrize("key", ["", "nodot", "Upper.case", "has space.x", "a..b", ".a.b", "a.b."])
def test_invalid_message_keys(key: str) -> None:
    with pytest.raises(ValidationError):
        KeyedMessage(key=key)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_params_rejected(bad: float) -> None:
    with pytest.raises(ValidationError):
        KeyedMessage(key="a.b", params={"x": bad})


def test_unknown_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        KeyedMessage(key="a.b", surprise=1)  # type: ignore[call-arg]


def test_models_are_immutable() -> None:
    msg = KeyedMessage(key="a.b")
    with pytest.raises(ValidationError):
        msg.key = "c.d"  # type: ignore[misc]


# ---- Warranty -------------------------------------------------------------------------------

unit = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)


@given(msv=unit, nv=unit, slack=st.floats(0.0, 1.0, allow_nan=False))
def test_warranty_accepts_consistent_values(msv: float, nv: float, slack: float) -> None:
    value = min(msv, nv)
    w = Warranty(
        value=value,
        ci_low=max(0.0, value - slack),
        ci_high=min(1.0, value + slack),
        model_shift_validity=msv,
        noise_validity=nv,
        n_models=5,
        n_noise=50,
    )
    assert 0.0 <= w.value <= 1.0
    assert w.ci_low <= w.value <= w.ci_high


@given(msv=unit, nv=unit)
def test_warranty_value_must_be_the_minimum(msv: float, nv: float) -> None:
    wrong = max(msv, nv)
    if abs(wrong - min(msv, nv)) < 1e-6:
        return
    with pytest.raises(ValidationError):
        Warranty(
            value=wrong,
            ci_low=0.0,
            ci_high=1.0,
            model_shift_validity=msv,
            noise_validity=nv,
            n_models=5,
            n_noise=50,
        )


def test_warranty_ci_must_contain_value() -> None:
    with pytest.raises(ValidationError):
        Warranty(
            value=0.5, ci_low=0.6, ci_high=0.9, model_shift_validity=0.5,
            noise_validity=0.7, n_models=5, n_noise=50,
        )  # fmt: skip


@pytest.mark.parametrize("field", ["value", "ci_low", "ci_high", "model_shift_validity"])
@pytest.mark.parametrize("bad", [-0.01, 1.01, float("nan")])
def test_warranty_probabilities_bounded(field: str, bad: float) -> None:
    data = warranty().model_dump()
    data[field] = bad
    with pytest.raises(ValidationError):
        Warranty(**data)


@pytest.mark.parametrize("field", ["n_models", "n_noise"])
def test_warranty_counts_positive(field: str) -> None:
    data = warranty().model_dump()
    data[field] = 0
    with pytest.raises(ValidationError):
        Warranty(**data)


# ---- RecourseStep / RecoursePath ------------------------------------------------------------


def test_step_json_uses_from_and_to_keys() -> None:
    dumped = json.loads(step(frm=10, to=5).model_dump_json())
    assert dumped["from"] == 10
    assert dumped["to"] == 5
    assert "from_value" not in dumped
    assert RecourseStep.model_validate(dumped) == step(frm=10, to=5)


def test_step_must_change_something() -> None:
    with pytest.raises(ValidationError):
        step(frm=5, to=5)


def test_step_supports_categorical_and_bool_values() -> None:
    assert step(frm="part_time", to="full_time").to_value == "full_time"
    assert step(frm=False, to=True).to_value is True


def test_path_lead_time_is_max_of_steps() -> None:
    assert path().lead_time_months == 3
    with pytest.raises(ValidationError):
        path(lead_time_months=1)


def test_path_changes_each_feature_once() -> None:
    with pytest.raises(ValidationError):
        path(steps=[step("f1"), step("f1", frm=1, to=2)], lead_time_months=0)


def test_path_needs_a_step() -> None:
    with pytest.raises(ValidationError):
        path(steps=[], lead_time_months=0)


def test_roadmap_indices_must_exist() -> None:
    ok = path(roadmap=[RoadmapMilestone(months=3, step_indices=[0, 1])])
    assert len(ok.roadmap) == 1
    with pytest.raises(ValidationError):
        path(roadmap=[RoadmapMilestone(months=3, step_indices=[2])])


def test_warranty_is_optional_on_path() -> None:
    assert path().warranty is None
    assert path(warranty=warranty()).warranty is not None


# ---- RecourseResult -------------------------------------------------------------------------


def test_result_status_matches_paths() -> None:
    for status in (RecourseStatus.FEASIBLE, RecourseStatus.LOW_WARRANTY):
        RecourseResult(status=status, paths=[path()], provenance=provenance())
        with pytest.raises(ValidationError):
            RecourseResult(status=status, paths=[], provenance=provenance())
    RecourseResult(status=RecourseStatus.NO_FEASIBLE_PATH, provenance=provenance())
    with pytest.raises(ValidationError):
        RecourseResult(
            status=RecourseStatus.NO_FEASIBLE_PATH, paths=[path()], provenance=provenance()
        )


def test_result_roundtrips_through_json() -> None:
    result = RecourseResult(
        status=RecourseStatus.FEASIBLE,
        paths=[path(warranty=warranty())],
        reason_keys=[KeyedMessage(key="recourse.note.margin", params={"margin": 0.04})],
        margin_used=0.04,
        provenance=provenance(),
    )
    assert RecourseResult.model_validate_json(result.model_dump_json()) == result


# ---- Decision / Explanation -----------------------------------------------------------------


def test_decision_review_needs_reason() -> None:
    kwargs: dict[str, Any] = {
        "risk": 0.4,
        "approval_threshold": 0.3,
        "input_hash": H1,
        "provenance": provenance(),
    }
    Decision(decision=DecisionLabel.REJECTED, **kwargs)
    with pytest.raises(ValidationError):
        Decision(decision=DecisionLabel.NEEDS_REVIEW, **kwargs)
    ok = Decision(
        decision=DecisionLabel.NEEDS_REVIEW,
        review_reason_keys=[KeyedMessage(key="review.unstable_explanation")],
        **kwargs,
    )
    assert ok.decision is DecisionLabel.NEEDS_REVIEW


def test_explanation_reliability_fields_may_be_empty() -> None:
    exp = Explanation(attributions=[Attribution(feature="f1", value=0.2)])
    assert exp.reliability is None
    assert exp.agreement is None
    full = Explanation(
        attributions=[Attribution(feature="f1", value=0.2)],
        lime_weights=[Attribution(feature="f1", value=0.1)],
        base_value=-1.2,
        agreement=0.8,
        reliability=Reliability(score=0.9, stable=True),
    )
    assert full.agreement == 0.8


def test_explanation_agreement_bounded() -> None:
    with pytest.raises(ValidationError):
        Explanation(attributions=[], agreement=1.5)


def test_decision_response_envelope() -> None:
    decision = Decision(
        decision=DecisionLabel.REJECTED,
        risk=0.4,
        approval_threshold=0.3,
        input_hash=H1,
        provenance=provenance(),
    )
    resp = DecisionResponse(decision=decision)
    assert resp.explanation is None
    assert resp.recourse is None


# ---- AuditRecord ----------------------------------------------------------------------------


def _audit(seq: int, prev: str | None) -> AuditRecord:
    return AuditRecord(
        seq=seq,
        created_at=datetime.now(UTC),
        event_type=AuditEventType.DECISION,
        input_hash=H1,
        output_hash=H2,
        provenance=provenance(),
        prev_hash=prev,
        record_hash=H2,
    )


def test_audit_chain_start_rule() -> None:
    _audit(0, None)
    _audit(1, H1)
    with pytest.raises(ValidationError):
        _audit(0, H1)
    with pytest.raises(ValidationError):
        _audit(1, None)


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValidationError):
        Provenance(
            model_version="v0", bundle_hash=H1, config_hash=H2, created_at=datetime(2026, 1, 1)
        )


@pytest.mark.parametrize("bad_hash", ["", "abc", "A" * 64, "g" * 64, "a" * 63, "a" * 65])
def test_hash_format_enforced(bad_hash: str) -> None:
    with pytest.raises(ValidationError):
        Provenance(
            model_version="v0", bundle_hash=bad_hash, config_hash=H2, created_at=datetime.now(UTC)
        )


# ---- BundleManifest -------------------------------------------------------------------------


def _manifest(files: dict[str, str] | None = None) -> dict[str, Any]:
    return {
        "format_version": 1,
        "dataset_id": "sample_ds",
        "version": "v0",
        "model_type": "lightgbm",
        "files": files or {"model.txt": H1, "ensemble/m0.txt": H2},
        "library_versions": {"lightgbm": "4.5.0"},
        "seeds": {"warranty_ensemble": [1, 2], "evaluation_ensemble": [3, 4]},
        "data_hash": H1,
        "git_commit": "abc1234",
    }


def test_manifest_valid() -> None:
    assert BundleManifest.model_validate(_manifest()).model_type.value == "lightgbm"


@pytest.mark.parametrize(
    "bad_path",
    ["/etc/passwd", "../x.txt", "a/../../x", "C:/x", "a\\b", "", "a//b", "./a", "manifest.json"],
)
def test_manifest_rejects_unsafe_paths(bad_path: str) -> None:
    with pytest.raises(ValidationError):
        BundleManifest.model_validate(_manifest({bad_path: H1}))


def test_manifest_rejects_unknown_model_type() -> None:
    data = _manifest()
    data["model_type"] = "pickle"
    with pytest.raises(ValidationError):
        BundleManifest.model_validate(data)


# ---- Predictor ------------------------------------------------------------------------------


class _Constant(Predictor):
    def __init__(self, out: Any) -> None:
        self._out = out

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        return np.asarray(self._out, dtype=np.float64)


class _WithContributions(_Constant):
    def contributions(self, X: pd.DataFrame) -> NDArray[np.float64]:
        return np.zeros(X.shape, dtype=np.float64)


X3 = pd.DataFrame({"a": [1.0, 2.0, 3.0]})


def test_predictor_is_abstract() -> None:
    with pytest.raises(TypeError):
        Predictor()  # type: ignore[abstract]


def test_contributions_optional() -> None:
    plain = _Constant([0.1, 0.2, 0.3])
    assert not plain.supports_contributions
    with pytest.raises(ContributionsNotSupportedError):
        plain.contributions(X3)
    rich = _WithContributions([0.1, 0.2, 0.3])
    assert rich.supports_contributions
    assert rich.contributions(X3).shape == X3.shape


def test_checked_predict_proba_accepts_valid_output() -> None:
    out = checked_predict_proba(_Constant([0.0, 0.5, 1.0]), X3)
    assert out.dtype == np.float64
    assert out.shape == (3,)


@pytest.mark.parametrize(
    "bad",
    [
        [0.1, 0.2],
        [[0.1], [0.2], [0.3]],
        [0.1, float("nan"), 0.3],
        [0.1, 1.2, 0.3],
        [-0.1, 0.2, 0.3],
    ],
)
def test_checked_predict_proba_rejects_contract_violations(bad: Any) -> None:
    with pytest.raises(PredictorOutputError):
        checked_predict_proba(_Constant(bad), X3)


def test_checked_predict_proba_empty_input() -> None:
    empty = pd.DataFrame({"a": []})
    assert checked_predict_proba(_Constant([]), empty).shape == (0,)
