import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from credpath.api.audit import AuditLog
from credpath.api.main import create_app
from credpath.api.settings import AppSettings

# HTTP status codes are allowed constants (rules: "Allowed constants").
_UNAUTHORIZED = 401
_NOT_FOUND = 404

# The real bundle lives in the repo; tests that need it skip where it is absent.
REPO_ROOT = Path(__file__).resolve().parents[2]
BUNDLE_DIR = REPO_ROOT / "artifacts" / "taiwan_default" / "v0"


def _settings(tmp_path: Path, **overrides: Any) -> AppSettings:  # type: ignore[no-untyped-def]
    """Settings for a test app: no bundle unless overridden."""
    defaults: dict[str, Any] = {
        "service_name": "Test API",
        "version": "0.0.0",
        "host": "127.0.0.1",
        "port": 8000,
        "bundle_dir": None,
        "cors_origins": (),
        "api_key": None,
        "max_body_bytes": 65536,
        "recourse_cache_entries": 8,
    }
    defaults.update(overrides)
    return AppSettings(**defaults)


def _client(tmp_path: Path, **overrides: Any) -> TestClient:  # type: ignore[no-untyped-def]
    return TestClient(create_app(_settings(tmp_path, **overrides)))


# ---- health, version, openapi -------------------------------------------------------------------


def test_health_endpoint(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version_endpoint(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/version")

    assert response.status_code == 200
    assert response.json()["version"] == "0.0.0"


def test_openapi_endpoint(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert "/healthz" in paths
    assert "/readyz" in paths
    assert "/version" in paths
    assert "/v1/schema" in paths
    assert "/v1/audit/verify" in paths


# ---- readiness and schema: the two 503 paths ---------------------------------------------------


def test_readyz_reports_not_ready_without_a_bundle(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/readyz")

    assert response.status_code == 503
    assert response.json() == {"key": "service.not_ready", "params": {}}


def test_schema_reports_not_available_without_a_bundle(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/v1/schema")

    assert response.status_code == 503
    assert response.json() == {"key": "schema.not_available", "params": {}}


def test_readyz_reports_not_ready_when_the_bundle_fails_to_verify(
    tmp_path: Path,
) -> None:  # type: ignore[no-untyped-def]
    broken = tmp_path / "broken-bundle"
    broken.mkdir()
    (broken / "manifest.json").write_text("{not json", encoding="utf-8")

    response = _client(tmp_path, bundle_dir=broken).get("/readyz")

    assert response.status_code == 503
    assert response.json() == {"key": "service.not_ready", "params": {}}


# ---- CORS ---------------------------------------------------------------------------------------


def test_cors_allows_configured_origin(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, cors_origins=("https://example.vercel.app",))

    response = client.get("/healthz", headers={"Origin": "https://example.vercel.app"})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://example.vercel.app"


def test_cors_does_not_allow_unconfigured_origin(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, cors_origins=("https://example.vercel.app",))

    response = client.get("/healthz", headers={"Origin": "https://evil.example"})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


# ---- audit chain --------------------------------------------------------------------------------


def test_audit_chain_starts_intact_and_empty(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/v1/audit/verify")

    assert response.status_code == 200
    assert response.json() == {"intact": True, "entries": 0, "first_broken_index": None}


def test_audit_log_appends_and_verifies() -> None:
    log = AuditLog()

    first = log.append("2026-12-12T00:00:00Z", "decision", input_hash="abc123")
    second = log.append("2026-12-12T00:00:01Z", "decision", input_hash="def456")

    assert len(log) == 2
    assert first.previous_hash != second.previous_hash
    assert second.previous_hash == first.entry_hash
    assert log.verify() == (True, None)


def test_audit_chain_detects_tampering() -> None:
    log = AuditLog()
    log.append("2026-12-12T00:00:00Z", "decision", input_hash="abc123")
    log.append("2026-12-12T00:00:01Z", "decision", input_hash="def456")

    # Tamper with the second entry's metadata without recomputing its hash.
    log._entries[1].metadata["input_hash"] = "tampered"  # tamper-detection test

    intact, broken_index = log.verify()
    assert intact is False
    assert broken_index == 1


# ---- API key authentication ---------------------------------------------------------------------


def test_api_key_guard_rejects_missing_key(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, api_key="s3cret")

    response = client.post("/v1/decisions", json={})

    assert response.status_code == _UNAUTHORIZED
    assert response.json() == {"errors": [{"key": "error.unauthorized", "params": {}}]}


def test_api_key_guard_is_absent_without_configuration(tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path)

    response = client.post("/v1/decisions", json={})

    # No key configured: the guard is off, so the request reaches the route (503: no bundle).
    assert response.status_code == 503


# ---- the real bundle: decisions and recourse ----------------------------------------------------


@pytest.fixture(scope="module")
def real_client() -> TestClient:  # type: ignore[ignore-no-untyped-def]
    """An app wired to the real v0 bundle. Skipped where the bundle is absent."""
    if not BUNDLE_DIR.is_dir():
        pytest.skip("real bundle not in the repo")
    settings = _settings(
        Path("."),
        bundle_dir=BUNDLE_DIR,
    )
    return TestClient(create_app(settings))


def _first_rejected_applicant(client: TestClient) -> dict[str, Any]:
    """Find an applicant the real model rejects, by scanning the bundle's background rows."""
    from credpath.ml.bundle import load_bundle

    bundle = load_bundle(BUNDLE_DIR)
    threshold = bundle.policy.decision.approval_threshold
    import numpy as np

    risks = bundle.main_model.predict_proba(bundle.background)
    for index in np.flatnonzero(risks > threshold):
        row = bundle.background.iloc[index]
        return {
            f.name: (row[f.name].item() if hasattr(row[f.name], "item") else row[f.name])
            for f in bundle.schema.input_features
        }
    raise AssertionError("no rejected row found in the bundle background")


def test_decisions_endpoint_scores_a_real_applicant(real_client: TestClient) -> None:  # type: ignore[no-untyped-def]
    applicant = _first_rejected_applicant(real_client)

    response = real_client.post("/v1/decisions", json=applicant)

    assert response.status_code == 200
    body = response.json()
    assert body["decision"]["decision"] == "rejected"
    assert body["decision"]["provenance"]["bundle_hash"]
    assert body["recourse"] is None  # fast path: nothing cached yet
    assert len(body["decision"]["input_hash"]) == 64


def test_recourse_endpoint_returns_paths_and_warranty(real_client: TestClient) -> None:  # type: ignore[no-untyped-def]
    applicant = _first_rejected_applicant(real_client)

    response = real_client.post("/v1/recourse", json=applicant)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"feasible", "low_warranty", "no_feasible_path"}
    assert body["provenance"]["bundle_hash"]
    for path in body["paths"]:
        assert path["warranty"] is not None  # warranty on every path


def test_decisions_attaches_cached_recourse(real_client: TestClient) -> None:  # type: ignore[no-untyped-def]
    applicant = _first_rejected_applicant(real_client)

    real_client.post("/v1/recourse", json=applicant)
    response = real_client.post("/v1/decisions", json=applicant)

    assert response.status_code == 200
    assert response.json()["recourse"] is not None


def test_recourse_is_deterministic_for_the_same_applicant(real_client: TestClient) -> None:  # type: ignore[no-untyped-def]
    applicant = _first_rejected_applicant(real_client)

    first = real_client.post("/v1/recourse", json=applicant).json()
    second = real_client.post("/v1/recourse", json=applicant).json()

    assert first == second


def test_invalid_input_is_rejected_without_echoing_values(real_client: TestClient) -> None:  # type: ignore[no-untyped-def]
    response = real_client.post("/v1/decisions", json={"not_a_feature": 1})

    assert response.status_code == 422
    body = response.json()
    assert body["errors"][0]["key"] == "error.invalid_input"
    assert "not_a_feature" not in json.dumps(body["errors"][0]["params"])


def test_oversized_body_is_rejected(real_client: TestClient) -> None:  # type: ignore[no-untyped-def]
    response = real_client.post("/v1/recourse", content=b" " * (65536 + 1))

    assert response.status_code == 413
    assert response.json()["errors"][0]["key"] == "error.body_too_large"


def test_audit_records_every_decision(real_client: TestClient) -> None:  # type: ignore[no-untyped-def]
    applicant = _first_rejected_applicant(real_client)
    before = real_client.get("/v1/audit/verify").json()["entries"]

    real_client.post("/v1/decisions", json=applicant)
    real_client.post("/v1/recourse", json=applicant)

    after = real_client.get("/v1/audit/verify").json()
    assert after["entries"] == before + 2
    assert after["intact"] is True
