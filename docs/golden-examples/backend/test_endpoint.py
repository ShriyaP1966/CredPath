"""Tests for the golden endpoint. Copy this structure: happy path, every error branch, a swap test,
and a check that nothing sensitive leaks."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml
from endpoint import build_applicant_model, create_app
from fastapi.testclient import TestClient
from numpy.typing import NDArray

from credpath.common.config import PolicyConfig, load_policy, policy_hash
from credpath.common.models import Predictor
from credpath.common.schema_loader import load_schema, schema_from_mapping
from credpath.common.schema_models import FeatureSchema, FeatureType

REPO = Path(__file__).resolve().parents[3]
SCHEMA_PATH = REPO / "tests" / "fixtures" / "sample.schema.yaml"
FIXED_NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
BUNDLE_HASH = "c" * 64
BODY_LIMIT = 2048  # test-only value; the app receives it as configuration


class _UtilizationPredictor(Predictor):
    """Test stub: risk = the *derived* utilization column (balance / limit), clipped to [0, 1].

    Proves the derived feature is computed by the endpoint before the model is called.
    """

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        return np.clip(X["utilization"].to_numpy(dtype=float), 0, 1)


class _RecordingPredictor(_UtilizationPredictor):
    """Remembers the frame it was given so tests can inspect what the model sees."""

    def __init__(self) -> None:
        self.seen: pd.DataFrame | None = None

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        self.seen = X.copy()
        return super().predict_proba(X)


class _BrokenPredictor(Predictor):
    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        return np.full(len(X), 7.0)


@pytest.fixture
def schema() -> FeatureSchema:
    return load_schema(SCHEMA_PATH)


@pytest.fixture
def policy() -> PolicyConfig:
    return load_policy(REPO / "configs" / "policy.yaml")


def _client(
    policy: PolicyConfig, schema: FeatureSchema, predictor: Predictor | None = None
) -> TestClient:
    app = create_app(
        policy=policy,
        schema=schema,
        predictor=predictor or _UtilizationPredictor(),
        model_version="test-model",
        bundle_hash=BUNDLE_HASH,
        max_body_bytes=BODY_LIMIT,
        clock=lambda: FIXED_NOW,
    )
    return TestClient(app)


def _applicant(schema: FeatureSchema, balance: float, limit: float) -> dict[str, Any]:
    """Build a valid applicant from the schema: lower bound / first category per field."""
    out: dict[str, Any] = {}
    for f in schema.input_features:
        if f.type is FeatureType.NUMERIC and f.bounds is not None:
            out[f.name] = f.bounds.min
        elif f.type is FeatureType.BINARY:
            out[f.name] = False
        else:
            out[f.name] = (f.categories or ())[0]
    out["balance"], out["limit"] = balance, limit
    return out


def test_approved_and_rejected_follow_policy_threshold(
    policy: PolicyConfig, schema: FeatureSchema
) -> None:
    client = _client(policy, schema)
    threshold = policy.decision.approval_threshold
    low = client.post(
        "/v1/decisions", json=_applicant(schema, balance=0.5 * threshold * 1000, limit=1000)
    )
    high = client.post("/v1/decisions", json=_applicant(schema, balance=1000, limit=1000))
    assert low.status_code == 200
    assert low.json()["decision"]["decision"] == "approved"
    assert high.json()["decision"]["decision"] == "rejected"
    assert high.json()["decision"]["approval_threshold"] == threshold


def test_model_sees_derived_features_and_only_model_columns(
    policy: PolicyConfig, schema: FeatureSchema
) -> None:
    recorder = _RecordingPredictor()
    client = _client(policy, schema, recorder)
    assert client.post("/v1/decisions", json=_applicant(schema, 250, 1000)).status_code == 200
    assert recorder.seen is not None
    assert list(recorder.seen.columns) == [f.name for f in schema.model_features]
    assert recorder.seen["utilization"].tolist() == pytest.approx([0.25])
    for hidden in schema.protected_features:
        assert hidden.name not in recorder.seen.columns
    assert "applicant_id" not in recorder.seen.columns


def test_response_carries_provenance_and_hash_not_the_applicant(
    policy: PolicyConfig, schema: FeatureSchema
) -> None:
    body = _client(policy, schema).post("/v1/decisions", json=_applicant(schema, 100, 1000)).json()
    prov = body["decision"]["provenance"]
    assert prov["model_version"] == "test-model"
    assert prov["bundle_hash"] == BUNDLE_HASH
    assert prov["config_hash"] == policy_hash(policy)
    assert prov["created_at"].startswith("2026-01-02T03:04:05")
    assert len(body["decision"]["input_hash"]) == 64
    assert "balance" not in str(body)  # no applicant fields echoed back


def test_output_is_rounded_per_policy(policy: PolicyConfig, schema: FeatureSchema) -> None:
    decimals = policy.api_guard.output_decimals
    resp = _client(policy, schema).post("/v1/decisions", json=_applicant(schema, 123_456, 777_777))
    risk = resp.json()["decision"]["risk"]
    assert risk == round(risk, decimals)


def test_same_input_gives_same_output(policy: PolicyConfig, schema: FeatureSchema) -> None:
    client = _client(policy, schema)
    payload = _applicant(schema, 100, 1000)
    first = client.post("/v1/decisions", json=payload).json()
    assert first == client.post("/v1/decisions", json=payload).json()


@pytest.mark.parametrize(
    ("mutate", "field", "reason"),
    [
        (lambda a: a.pop("balance"), "balance", "missing"),
        (lambda a: a.update(surprise=1), "surprise", "extra_forbidden"),
        (lambda a: a.update(balance=-1), "balance", "greater_than_equal"),
        (lambda a: a.update(balance=10**9), "balance", "less_than_equal"),
        (lambda a: a.update(balance="100"), "balance", "float_type"),
        (lambda a: a.update(employment="astronaut"), "employment", "literal_error"),
        (lambda a: a.update(has_guarantor="yes"), "has_guarantor", "bool_type"),
        (lambda a: a.update(utilization=0.5), "utilization", "extra_forbidden"),  # derived
        (lambda a: a.update(age_years=40), "age_years", "extra_forbidden"),  # protected
    ],
)
def test_invalid_input_returns_keyed_422(
    policy: PolicyConfig,
    schema: FeatureSchema,
    mutate: Any,
    field: str,
    reason: str,
) -> None:
    payload = _applicant(schema, 100, 1000)
    mutate(payload)
    resp = _client(policy, schema).post("/v1/decisions", json=payload)
    assert resp.status_code == 422
    error = resp.json()["errors"][0]
    assert error == {"key": "error.invalid_input", "params": {"field": field, "reason": reason}}


def test_invalid_json_returns_400(policy: PolicyConfig, schema: FeatureSchema) -> None:
    resp = _client(policy, schema).post(
        "/v1/decisions", content=b"{not json", headers={"content-type": "application/json"}
    )
    assert resp.status_code == 400
    assert resp.json()["errors"][0]["key"] == "error.invalid_json"


def test_oversized_body_returns_413(policy: PolicyConfig, schema: FeatureSchema) -> None:
    resp = _client(policy, schema).post("/v1/decisions", content=b" " * (BODY_LIMIT + 1))
    assert resp.status_code == 413
    assert resp.json()["errors"][0] == {
        "key": "error.body_too_large",
        "params": {"max_bytes": BODY_LIMIT},
    }


def test_bad_model_output_is_a_500_and_logs_only_a_hash(
    policy: PolicyConfig, schema: FeatureSchema, caplog: pytest.LogCaptureFixture
) -> None:
    payload = _applicant(schema, 123_456, 1000)
    with caplog.at_level(logging.ERROR):
        resp = _client(policy, schema, _BrokenPredictor()).post("/v1/decisions", json=payload)
    assert resp.status_code == 500
    assert resp.json()["errors"][0]["key"] == "error.model_output_invalid"
    assert "123456" not in caplog.text
    assert "input_hash=" in caplog.text


def test_failing_derived_feature_is_a_500_with_a_key_and_no_values(
    policy: PolicyConfig, caplog: pytest.LogCaptureFixture
) -> None:
    data = yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))
    for f in data["features"]:
        if f["name"] == "utilization":
            f["derived"]["formula"] = "balance / (limit - limit)"  # always divides by zero
    broken = schema_from_mapping(data)
    with caplog.at_level(logging.ERROR):
        resp = _client(policy, broken).post("/v1/decisions", json=_applicant(broken, 123_456, 1000))
    assert resp.status_code == 500
    assert resp.json()["errors"][0]["key"] == "error.derived_feature_failed"
    assert "123456" not in caplog.text
    assert "input_hash=" in caplog.text


def test_swap_test_schema_change_changes_validation(
    policy: PolicyConfig, schema: FeatureSchema
) -> None:
    """Editing the schema (no code edit) changes what is accepted."""
    payload = _applicant(schema, 500, 1000)
    assert _client(policy, schema).post("/v1/decisions", json=payload).status_code == 200
    data = yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))
    for f in data["features"]:
        if f["name"] == "balance":
            f["bounds"]["max"] = 100
            f["step"] = 10  # the loader also requires step <= range
    tighter = schema_from_mapping(data)
    assert _client(policy, tighter).post("/v1/decisions", json=payload).status_code == 422


def test_swap_test_formula_change_changes_the_score(
    policy: PolicyConfig, schema: FeatureSchema
) -> None:
    payload = _applicant(schema, 500, 1000)
    base = _client(policy, schema).post("/v1/decisions", json=payload).json()
    data = yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))
    for f in data["features"]:
        if f["name"] == "utilization":
            f["derived"]["formula"] = "balance / limit / 2"
    halved = schema_from_mapping(data)
    changed = _client(policy, halved).post("/v1/decisions", json=payload).json()
    assert changed["decision"]["risk"] < base["decision"]["risk"]


def test_swap_test_policy_change_changes_decision(
    policy: PolicyConfig, schema: FeatureSchema
) -> None:
    payload = _applicant(schema, 500, 1000)  # utilization 0.5
    base = _client(policy, schema).post("/v1/decisions", json=payload).json()
    assert base["decision"]["decision"] == "rejected"
    lenient = policy.model_copy(
        update={"decision": policy.decision.model_copy(update={"approval_threshold": 0.9})}
    )
    changed = _client(lenient, schema).post("/v1/decisions", json=payload).json()
    assert changed["decision"]["decision"] == "approved"


def test_openapi_documents_the_runtime_built_body(
    policy: PolicyConfig, schema: FeatureSchema
) -> None:
    spec = _client(policy, schema).get("/openapi.json").json()
    post = spec["paths"]["/v1/decisions"]["post"]
    body_schema = post["requestBody"]["content"]["application/json"]["schema"]
    assert set(body_schema["properties"]) == {f.name for f in schema.input_features}
    assert {"400", "413", "422", "500"} <= set(post["responses"])


def test_applicant_model_is_immutable_and_strict(schema: FeatureSchema) -> None:
    model = build_applicant_model(schema)
    assert model.model_config["extra"] == "forbid"
    assert model.model_config["frozen"] is True
