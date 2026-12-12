"""Tests for POST /v1/recourse and the decisions/recourse seam (task T3).

Self-contained on purpose (no LightGBM, no shared test helpers) so Member 4 can copy it: a tiny
analytic model whose risk is the applicant's utilization, a 20-member "ensemble" of that model with
small offsets, and a synthetic background population.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from endpoint import create_app
from fastapi.testclient import TestClient
from numpy.typing import NDArray

from credpath.common.config import PolicyConfig, load_policy
from credpath.common.models import Predictor, Provenance, RecourseResult
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.service import InMemoryRecourseCache, RecourseAssets, RecourseService

REPO = Path(__file__).resolve().parents[3]
BUNDLE_HASH = "c" * 64
BODY_LIMIT = 2048  # test-only value; the app receives it as configuration
CACHE_ENTRIES = 20  # test-only value; the real one comes from app configuration
ENSEMBLE_OFFSETS = np.linspace(-0.04, 0.04, 20)  # members disagree by a few risk points


class _Utilization(Predictor):
    """Test model: risk = utilization (balance / limit) plus ``offset``, clipped to [0, 1]."""

    def __init__(self, offset: float = 0.0) -> None:
        self.offset = offset
        self.calls = 0

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        self.calls += 1
        return np.clip(X["utilization"].to_numpy(dtype=float) + self.offset, 0.0, 1.0)


def _population(n_rows: int = 400, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    limit = np.round(rng.uniform(20_000, 100_000, n_rows) / 1000) * 1000
    return pd.DataFrame(
        {
            "balance": np.round(limit * rng.beta(2, 3, n_rows) / 1000) * 1000,
            "limit": limit,
            "on_time_months": rng.integers(0, 37, n_rows),
            "employment": rng.choice(["unemployed", "part_time", "full_time"], n_rows),
            "education": rng.choice(["school", "college", "graduate"], n_rows),
            "has_guarantor": rng.random(n_rows) < 0.3,
        }
    )


def _applicant(balance: float, limit: float) -> dict[str, Any]:
    return {
        "balance": balance,
        "limit": limit,
        "on_time_months": 12,
        "employment": "full_time",
        "education": "college",
        "has_guarantor": False,
    }


REJECTED = _applicant(balance=18_000, limit=50_000)  # utilization 0.36 -> risk above the threshold
APPROVED = _applicant(balance=5_000, limit=50_000)  # utilization 0.10


@pytest.fixture
def schema() -> FeatureSchema:
    return load_schema(REPO / "tests" / "fixtures" / "sample.schema.yaml")


@pytest.fixture
def policy() -> PolicyConfig:
    return load_policy(REPO / "configs" / "policy.yaml")


class _Setup:
    def __init__(self, schema: FeatureSchema, policy: PolicyConfig) -> None:
        self.predictor = _Utilization()
        self.cache = InMemoryRecourseCache(CACHE_ENTRIES)
        provenance = Provenance(
            model_version="test-model",
            bundle_hash=BUNDLE_HASH,
            config_hash="d" * 64,
            created_at=datetime(2026, 1, 2, tzinfo=UTC),
        )
        self.service = RecourseService(
            RecourseAssets(
                schema=schema,
                policy=policy,
                predictor=self.predictor,
                ensemble=[_Utilization(float(o)) for o in ENSEMBLE_OFFSETS],
                background=_population(),
                provenance=provenance,
            ),
            self.cache,
        )
        self.app = create_app(
            policy=policy,
            schema=schema,
            predictor=self.predictor,
            model_version="test-model",
            bundle_hash=BUNDLE_HASH,
            max_body_bytes=BODY_LIMIT,
            clock=lambda: datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
            recourse_service=self.service,
        )
        self.client = TestClient(self.app)


@pytest.fixture
def setup(schema: FeatureSchema, policy: PolicyConfig) -> _Setup:
    return _Setup(schema, policy)


def test_rejected_applicant_gets_paths_with_a_warranty(setup: _Setup, policy: PolicyConfig) -> None:
    response = setup.client.post("/v1/recourse", json=REJECTED)
    assert response.status_code == 200
    result = RecourseResult.model_validate(response.json())
    assert result.paths
    decimals = policy.api_guard.output_decimals
    for path in result.paths:
        assert path.warranty is not None
        assert path.warranty.ci_low <= path.warranty.value <= path.warranty.ci_high
        assert round(path.cost, decimals) == path.cost  # rounded per policy
        assert {s.feature for s in path.steps} <= {
            "balance",
            "on_time_months",
            "employment",
            "has_guarantor",
        }
    assert result.provenance.bundle_hash == BUNDLE_HASH


def test_raw_json_uses_from_and_to_keys_and_keyed_messages(setup: _Setup) -> None:
    body = setup.client.post("/v1/recourse", json=REJECTED).json()
    step = body["paths"][0]["steps"][0]
    assert {"feature", "from", "to", "lead_time_months", "cost", "message"} <= set(step)
    assert set(step["message"]) == {"key", "params"}
    assert body["reason_keys"][0]["key"].startswith("recourse.")


def test_an_approved_applicant_gets_a_409_with_a_key(setup: _Setup) -> None:
    response = setup.client.post("/v1/recourse", json=APPROVED)
    assert response.status_code == 409
    assert response.json()["errors"][0] == {"key": "error.applicant_not_rejected", "params": {}}


def test_second_request_is_served_from_the_cache(setup: _Setup) -> None:
    first = setup.client.post("/v1/recourse", json=REJECTED)
    calls = setup.predictor.calls
    second = setup.client.post("/v1/recourse", json=REJECTED)
    assert second.json() == first.json()
    assert setup.predictor.calls == calls  # no model call on a cache hit
    assert setup.cache.hits == 1


def test_decisions_attach_recourse_only_once_it_is_cached(setup: _Setup) -> None:
    before = setup.client.post("/v1/decisions", json=REJECTED).json()
    assert before["decision"]["decision"] == "rejected"
    assert before["recourse"] is None  # the fast path never waits for a search
    computed = setup.client.post("/v1/recourse", json=REJECTED).json()
    after = setup.client.post("/v1/decisions", json=REJECTED).json()
    assert after["recourse"] == computed
    approved = setup.client.post("/v1/decisions", json=APPROVED).json()
    assert approved["decision"]["decision"] == "approved"
    assert approved["recourse"] is None


def test_input_errors_are_keyed_like_the_decisions_route(setup: _Setup) -> None:
    bad = dict(REJECTED, balance=-1)
    response = setup.client.post("/v1/recourse", json=bad)
    assert response.status_code == 422
    assert response.json()["errors"][0]["params"] == {
        "field": "balance",
        "reason": "greater_than_equal",
    }
    assert setup.client.post("/v1/recourse", content=b"{nope").status_code == 400
    assert setup.client.post("/v1/recourse", content=b" " * (BODY_LIMIT + 1)).status_code == 413


def test_concurrent_requests_are_safe_and_consistent(
    setup: _Setup, schema: FeatureSchema, policy: PolicyConfig
) -> None:
    expected = TestClient(_Setup(schema, policy).app).post("/v1/recourse", json=REJECTED).json()

    def call(_: int) -> dict[str, Any]:
        client = TestClient(setup.app)  # one client per thread
        body: dict[str, Any] = client.post("/v1/recourse", json=REJECTED).json()
        return body

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(call, range(12)))
    assert all(r == expected for r in results)


def test_without_a_service_the_route_does_not_exist(
    schema: FeatureSchema, policy: PolicyConfig
) -> None:
    app = create_app(
        policy=policy,
        schema=schema,
        predictor=_Utilization(),
        model_version="test-model",
        bundle_hash=BUNDLE_HASH,
        max_body_bytes=BODY_LIMIT,
    )
    client = TestClient(app)
    assert client.post("/v1/recourse", json=REJECTED).status_code == 404
    assert client.post("/v1/decisions", json=REJECTED).json()["recourse"] is None


def test_openapi_documents_the_recourse_route(setup: _Setup) -> None:
    post = setup.client.get("/openapi.json").json()["paths"]["/v1/recourse"]["post"]
    assert {"400", "409", "413", "422", "500"} <= set(post["responses"])
    props = post["requestBody"]["content"]["application/json"]["schema"]["properties"]
    assert "balance" in props
