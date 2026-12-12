from fastapi.testclient import TestClient

from credpath.api.audit import AuditLog
from credpath.api.main import create_app
from credpath.api.settings import AppSettings

# HTTP status codes are allowed constants (rules: "Allowed constants").
_UNAUTHORIZED = 401


def _settings(tmp_path, **overrides):  # type: ignore[no-untyped-def]
    """Settings for a test app: no bundle, no CORS, no API key unless overridden."""
    defaults = {
        "service_name": "Test API",
        "version": "0.0.0",
        "host": "127.0.0.1",
        "port": 8000,
        "schema_path": tmp_path / "schema.yaml",
        "cors_origins": (),
        "api_key": None,
        "bundle_dir": None,
    }
    defaults.update(overrides)
    return AppSettings(**defaults)


def _client(tmp_path, **overrides):  # type: ignore[no-untyped-def]
    return TestClient(create_app(_settings(tmp_path, **overrides)))


# ---- health, version, schema -------------------------------------------------------------------


def test_health_endpoint(tmp_path):  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version_endpoint(tmp_path):  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/version")

    assert response.status_code == 200
    assert response.json()["version"] == "0.0.0"


def test_openapi_endpoint(tmp_path):  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert "/healthz" in paths
    assert "/readyz" in paths
    assert "/version" in paths
    assert "/v1/schema" in paths
    assert "/v1/audit/verify" in paths


# ---- readiness and schema: the two 503 paths ---------------------------------------------------


def test_readyz_reports_not_ready_without_a_bundle(tmp_path):  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/readyz")

    assert response.status_code == 503
    assert response.json() == {"key": "service.not_ready", "params": {}}


def test_schema_reports_not_available_without_a_bundle(tmp_path):  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/v1/schema")

    assert response.status_code == 503
    assert response.json() == {"key": "schema.not_available", "params": {}}


def test_schema_is_served_from_the_bundle(tmp_path):  # type: ignore[no-untyped-def]
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "schema.yaml").write_text(
        "dataset_id: test_dataset\nfeatures:\n  - name: f\n",
        encoding="utf-8",
    )
    response = _client(tmp_path, bundle_dir=bundle).get("/v1/schema")

    assert response.status_code == 200
    assert response.json()["dataset_id"] == "test_dataset"
    assert response.json()["features"][0]["name"] == "f"


def test_readyz_is_ready_with_a_bundle_and_reports_a_missing_api_key(tmp_path):  # type: ignore[no-untyped-def]
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "schema.yaml").write_text("dataset_id: test_dataset\n", encoding="utf-8")

    response = _client(tmp_path, bundle_dir=bundle).get("/readyz")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["api_key"] == "not_configured"


def test_readyz_reports_api_key_configured(tmp_path):  # type: ignore[no-untyped-def]
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "schema.yaml").write_text("dataset_id: test_dataset\n", encoding="utf-8")

    response = _client(tmp_path, bundle_dir=bundle, api_key="s3cret").get("/readyz")

    assert response.status_code == 200
    assert "api_key" not in response.json()["checks"]


# ---- CORS ---------------------------------------------------------------------------------------


def test_cors_allows_configured_origin(tmp_path):  # type: ignore[no-untyped-def]
    client = _client(tmp_path, cors_origins=("https://example.vercel.app",))

    response = client.get("/healthz", headers={"Origin": "https://example.vercel.app"})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://example.vercel.app"


def test_cors_does_not_allow_unconfigured_origin(tmp_path):  # type: ignore[no-untyped-def]
    client = _client(tmp_path, cors_origins=("https://example.vercel.app",))

    response = client.get("/healthz", headers={"Origin": "https://evil.example"})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_cors_is_absent_without_configuration(tmp_path):  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/healthz", headers={"Origin": "https://example.vercel.app"})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


# ---- audit chain --------------------------------------------------------------------------------


def test_audit_chain_starts_intact_and_empty(tmp_path):  # type: ignore[no-untyped-def]
    response = _client(tmp_path).get("/v1/audit/verify")

    assert response.status_code == 200
    assert response.json() == {"intact": True, "entries": 0, "first_broken_index": None}


def test_audit_log_appends_and_verifies(tmp_path):  # type: ignore[no-untyped-def]
    log = AuditLog()

    first = log.append("2026-12-12T00:00:00Z", "decision", input_hash="abc123")
    second = log.append("2026-12-12T00:00:01Z", "decision", input_hash="def456")

    assert len(log) == 2
    # The first entry links to the genesis hash; each later entry links to the previous hash.
    assert first.previous_hash != second.previous_hash
    assert second.previous_hash == first.entry_hash
    assert log.verify() == (True, None)


def test_audit_chain_detects_tampering(tmp_path):  # type: ignore[no-untyped-def]
    log = AuditLog()
    log.append("2026-12-12T00:00:00Z", "decision", input_hash="abc123")
    log.append("2026-12-12T00:00:01Z", "decision", input_hash="def456")

    # Tamper with the second entry's metadata without recomputing its hash.
    log._entries[1].metadata["input_hash"] = "tampered"  # tamper-detection test

    intact, broken_index = log.verify()
    assert intact is False
    assert broken_index == 1


def test_audit_chain_detects_removed_entry(tmp_path):  # type: ignore[no-untyped-def]
    log = AuditLog()
    log.append("2026-12-12T00:00:00Z", "decision", input_hash="abc123")
    log.append("2026-12-12T00:00:01Z", "decision", input_hash="def456")

    del log._entries[0]  # tamper-detection test

    intact, broken_index = log.verify()
    assert intact is False
    assert broken_index == 0


# ---- API key authentication ---------------------------------------------------------------------


def test_api_key_guard_rejects_missing_key(tmp_path):  # type: ignore[no-untyped-def]
    client = _client(tmp_path, api_key="s3cret")

    response = client.post("/v1/decisions", json={})

    assert response.status_code == _UNAUTHORIZED
    assert response.json() == {"errors": [{"key": "error.unauthorized", "params": {}}]}


def test_api_key_guard_accepts_the_configured_key(tmp_path):  # type: ignore[no-untyped-def]
    client = _client(tmp_path, api_key="s3cret")

    response = client.post("/v1/decisions", json={}, headers={"X-API-Key": "s3cret"})

    # The key was accepted; the route itself does not exist yet (PR B), so 404 is correct.
    assert response.status_code == 404


def test_api_key_guard_is_absent_without_configuration(tmp_path):  # type: ignore[no-untyped-def]
    client = _client(tmp_path)

    response = client.post("/v1/decisions", json={})

    # No key configured: the guard is off, so the request reaches routing (404 for now).
    assert response.status_code == 404
