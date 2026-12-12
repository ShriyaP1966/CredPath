"""DEV / TEST ONLY: a small LightGBM model on synthetic data for the sample schema.

Stands in for Member 3's ``bundle_v0`` until that is delivered (handoff H2). It is trained with
the native LightGBM API and wrapped in the ``Predictor`` interface exactly like a real bundle
model would be, so ``recourse/`` is exercised through the same seam. Never used in production
code. The data-generating weights below are test fixtures, not policy.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from numpy.typing import NDArray

from credpath.common.config import PolicyConfig, load_policy, policy_hash
from credpath.common.models import Predictor, Provenance
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import FeatureSchema, FeatureType
from credpath.recourse.plausibility import PlausibilityModel, build_plausibility
from tests.support.population import make_population, true_default_probability

REPO = Path(__file__).resolve().parents[2]
SAMPLE_SCHEMA = REPO / "tests" / "fixtures" / "sample.schema.yaml"
POLICY_PATH = REPO / "configs" / "policy.yaml"


def encode_matrix(schema: FeatureSchema, X: pd.DataFrame) -> NDArray[np.float64]:
    """Model features to a float matrix; categories become their index in the schema."""
    columns: list[NDArray[np.float64]] = []
    for feature in schema.model_features:
        values = X[feature.name]
        if feature.type in (FeatureType.CATEGORICAL, FeatureType.ORDINAL):
            index = {c: i for i, c in enumerate(feature.categories or ())}
            columns.append(np.asarray(values.map(index), dtype=np.float64))
        else:
            columns.append(values.to_numpy(dtype=np.float64))
    return np.column_stack(columns)


class LightGBMPredictor(Predictor):
    """Wraps a native LightGBM booster behind the Predictor interface."""

    def __init__(self, booster: lgb.Booster, schema: FeatureSchema) -> None:
        self._booster = booster
        self._schema = schema

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        return np.asarray(self._booster.predict(encode_matrix(self._schema, X)), dtype=np.float64)


@dataclass(frozen=True)
class StubWorld:
    """Everything recourse needs, built from the sample schema."""

    schema: FeatureSchema
    policy: PolicyConfig
    predictor: LightGBMPredictor
    population: pd.DataFrame  # applicant input features, one row per synthetic applicant
    provenance: Provenance
    plausibility: PlausibilityModel  # built once per world, like the API caches it per bundle
    ensemble: tuple[LightGBMPredictor, ...] = ()  # warranty ensemble (empty unless requested)

    def risks(self) -> NDArray[np.float64]:
        frame = self.schema.compute_derived(self.population)
        return self.predictor.predict_proba(frame[[f.name for f in self.schema.model_features]])

    def rejected_indices(self) -> list[int]:
        threshold = self.policy.decision.approval_threshold
        return [int(i) for i in np.flatnonzero(self.risks() > threshold)]

    def applicant(self, index: int) -> dict[str, object]:
        row = self.population.iloc[index]
        return {f.name: _plain(row[f.name]) for f in self.schema.input_features}


def _plain(value: object) -> object:
    """numpy scalars to plain Python scalars (what the API would pass)."""
    return value.item() if isinstance(value, np.generic) else value


def build_world(seed: int = 0, n_rows: int = 3000, ensemble_size: int = 0) -> StubWorld:
    """Train a deterministic stub model and synthetic population for the sample schema.

    ``ensemble_size`` > 0 also trains that many warranty-ensemble members: bootstrap resamples of
    the training data with small hyperparameter jitter, each with its own seed (the recipe the real
    bundle uses; see docs/bundle-format.md).
    """
    schema = load_schema(SAMPLE_SCHEMA)
    policy = load_policy(POLICY_PATH)
    # Labels need their OWN random stream: sharing default_rng(seed) with make_population would
    # make the label noise a function of `limit` (bug found 2026-12-10: model scored 0.99 for
    # applicants whose true risk was 0.09).
    rng = np.random.default_rng([seed, 1])
    population = make_population(n_rows, seed)
    frame = schema.compute_derived(population)
    labels = (rng.random(n_rows) < true_default_probability(frame)).astype(float)

    matrix = encode_matrix(schema, frame[[f.name for f in schema.model_features]])
    booster = lgb.train(
        {
            "objective": "binary",
            "num_leaves": 15,
            "learning_rate": 0.1,
            "min_data_in_leaf": 20,
            "seed": seed,
            "deterministic": True,
            "force_row_wise": True,
            "num_threads": 1,
            "verbose": -1,
        },
        lgb.Dataset(matrix, label=labels),
        num_boost_round=80,
    )
    members: list[LightGBMPredictor] = []
    for member in range(ensemble_size):
        member_seed = seed * 1000 + member + 1
        member_rng = np.random.default_rng(member_seed)
        rows = member_rng.integers(0, n_rows, n_rows)  # bootstrap resample
        booster_m = lgb.train(
            {
                "objective": "binary",
                "num_leaves": int(member_rng.integers(10, 21)),  # hyperparameter jitter
                "learning_rate": float(member_rng.uniform(0.08, 0.12)),
                "min_data_in_leaf": int(member_rng.integers(15, 26)),
                "seed": member_seed,
                "deterministic": True,
                "force_row_wise": True,
                "num_threads": 1,
                "verbose": -1,
            },
            lgb.Dataset(matrix[rows], label=labels[rows]),
            num_boost_round=80,
        )
        members.append(LightGBMPredictor(booster_m, schema))
    provenance = Provenance(
        model_version="dev-stub",
        bundle_hash="a" * 64,
        config_hash=policy_hash(policy),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    plausibility = build_plausibility(
        population,
        schema,
        knn_k=policy.plausibility.knn_k,
        radius_percentile=policy.plausibility.radius_percentile,
    )
    predictor = LightGBMPredictor(booster, schema)
    return StubWorld(
        schema, policy, predictor, population, provenance, plausibility, tuple(members)
    )


def model_fingerprint(predictor: LightGBMPredictor) -> str:
    """SHA-256 of a member's serialised trees, to prove two ensembles share no model."""
    import hashlib

    return hashlib.sha256(predictor._booster.model_to_string().encode("utf-8")).hexdigest()


def build_evaluation_ensemble(
    schema: FeatureSchema, *, size: int, seed: int, n_rows: int = 3000
) -> tuple[LightGBMPredictor, ...]:
    """Synthetic stand-in for the *evaluation ensemble* (models retrained on updated data).

    Draws a **fresh synthetic population** (a different seed from the one the main model and the
    warranty ensemble were trained on), labels it with its own random stream, and trains ``size``
    members on bootstrap resamples with hyperparameter jitter, each with its own seed. The result
    shares no data draw, seed or tree with the warranty ensemble. SYNTHETIC: it models "the lender
    retrained on new data", nothing more.
    """
    population = make_population(n_rows, seed + 1_000_003)  # a different draw, not a resample
    frame = schema.compute_derived(population)
    rng = np.random.default_rng([seed, 3])
    labels = (rng.random(n_rows) < true_default_probability(frame)).astype(float)
    matrix = encode_matrix(schema, frame[[f.name for f in schema.model_features]])
    members: list[LightGBMPredictor] = []
    for member in range(size):
        member_seed = seed * 1000 + 500 + member
        member_rng = np.random.default_rng([member_seed, 4])
        rows = member_rng.integers(0, n_rows, n_rows)
        booster = lgb.train(
            {
                "objective": "binary",
                "num_leaves": int(member_rng.integers(10, 21)),
                "learning_rate": float(member_rng.uniform(0.08, 0.12)),
                "min_data_in_leaf": int(member_rng.integers(15, 26)),
                "seed": member_seed,
                "deterministic": True,
                "force_row_wise": True,
                "num_threads": 1,
                "verbose": -1,
            },
            lgb.Dataset(matrix[rows], label=labels[rows]),
            num_boost_round=80,
        )
        members.append(LightGBMPredictor(booster, schema))
    return tuple(members)
