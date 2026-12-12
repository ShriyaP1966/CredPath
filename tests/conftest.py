"""Shared pytest fixtures and the Hypothesis profile for the whole suite."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import HealthCheck, settings

# Deterministic, CI-friendly Hypothesis runs: no wall-clock deadline flakiness.
settings.register_profile(
    "credpath",
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("credpath")

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def feature_json_schema() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(
        (REPO_ROOT / "contracts" / "feature_schema.json").read_text(encoding="utf-8")
    )
    return loaded


@pytest.fixture(scope="session")
def _sample_schema_master() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(
        (REPO_ROOT / "tests" / "fixtures" / "sample.schema.yaml").read_text(encoding="utf-8")
    )
    return loaded


@pytest.fixture
def sample_schema(_sample_schema_master: dict[str, Any]) -> dict[str, Any]:
    """A fresh, mutable copy of the valid sample schema for each test."""
    return copy.deepcopy(_sample_schema_master)


@pytest.fixture(scope="session")
def policy_yaml() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(
        (REPO_ROOT / "configs" / "policy.yaml").read_text(encoding="utf-8")
    )
    return loaded


@pytest.fixture(scope="session")
def ensemble_world():  # type: ignore[no-untyped-def]
    """The stub world with a 20-model warranty ensemble (built once per test session)."""
    from tests.support.lgbm_stub import build_world

    return build_world(seed=0, ensemble_size=20)
