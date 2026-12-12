
from fastapi.testclient import TestClient

from credpath.api.main import app

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version_endpoint():
    response = client.get("/version")

    assert response.status_code == 200
    assert response.json()["version"] == "0.1.0"


def test_openapi_endpoint():
    response = client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert "/healthz" in paths
    assert "/readyz" in paths
    assert "/version" in paths
    assert "/v1/schema" in paths
