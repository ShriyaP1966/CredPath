"""DEV / TEST ONLY (SYNTHETIC): a model, population and ensemble built for ANY feature schema.

Nothing here names a feature. The population is drawn from the schema (bounds, categories), the
labels from weights whose signs follow each feature's declared direction, and the model is a small
LightGBM exactly like ``lgbm_stub``. It exists to prove the "swap test": the recourse engine runs
unchanged on a schema it has never seen.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from credpath.common.config import load_policy, policy_hash
from credpath.common.models import Provenance
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import Direction, FeatureSchema, FeatureType
from credpath.recourse.plausibility import build_plausibility
from tests.support.lgbm_stub import POLICY_PATH, LightGBMPredictor, StubWorld, encode_matrix

# Intended share of rejected applicants (a test-design choice for the synthetic labels).
_TARGET_RISK = 0.25
_NORMALISER_FLOOR = 1e-9


def _population(schema: FeatureSchema, n_rows: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng([seed, 0])
    columns: dict[str, np.ndarray] = {}
    for f in schema.input_features:
        if f.type is FeatureType.NUMERIC and f.bounds is not None:
            value = f.bounds.min + rng.beta(2, 3, n_rows) * (f.bounds.max - f.bounds.min)
            if f.step is not None:  # keep values on the feature's step grid
                value = f.bounds.min + np.round((value - f.bounds.min) / f.step) * f.step
            columns[f.name] = np.clip(value, f.bounds.min, f.bounds.max)
        elif f.type is FeatureType.BINARY:
            columns[f.name] = rng.random(n_rows) < 0.3
        else:
            columns[f.name] = rng.choice(list(f.categories or ()), n_rows)
    return pd.DataFrame(columns)


def _risk_score(schema: FeatureSchema, frame: pd.DataFrame, rng: np.random.Generator) -> np.ndarray:
    """A logit: numeric features scaled to [0, 1]; signs follow the declared direction."""
    z = np.zeros(len(frame))
    for f in schema.model_features:
        if f.type is FeatureType.NUMERIC and f.bounds is not None:
            span = max(f.bounds.max - f.bounds.min, _NORMALISER_FLOOR)
            x = (frame[f.name].to_numpy(dtype=float) - f.bounds.min) / span
            if f.is_derived or f.direction is Direction.DECREASE_ONLY:
                sign = 1.0  # more of it means more risk
            elif f.direction is Direction.INCREASE_ONLY:
                sign = -1.0  # more of it means less risk
            else:
                sign = float(rng.choice([-1.0, 1.0]))
            z += sign * float(rng.uniform(1.0, 3.0)) * x
        elif f.type is FeatureType.BINARY:
            z += float(rng.normal(0, 0.8)) * frame[f.name].to_numpy(dtype=float)
        else:
            cats = list(f.categories or ())
            index = frame[f.name].map({c: i for i, c in enumerate(cats)}).to_numpy(dtype=float)
            z += float(rng.normal(0, 0.8)) * index / max(len(cats) - 1, 1)
    return z


def build_generic_world(
    schema_path: Path, *, seed: int = 0, n_rows: int = 3000, ensemble_size: int = 0
) -> StubWorld:
    """Train a synthetic model for ``schema_path`` and return a ``StubWorld`` for it."""
    schema = load_schema(schema_path)
    policy = load_policy(POLICY_PATH)
    population = _population(schema, n_rows, seed)
    frame = schema.compute_derived(population)
    rng = np.random.default_rng([seed, 1])
    z = _risk_score(schema, frame, rng)
    logit_target = np.log(_TARGET_RISK / (1 - _TARGET_RISK))
    probability = 1.0 / (1.0 + np.exp(-(z - z.mean() + logit_target)))
    labels = (rng.random(n_rows) < probability).astype(float)
    matrix = encode_matrix(schema, frame[[f.name for f in schema.model_features]])

    def train(
        rows: np.ndarray, member_seed: int, jitter: np.random.Generator | None
    ) -> lgb.Booster:
        params = {
            "objective": "binary",
            "num_leaves": 15 if jitter is None else int(jitter.integers(10, 21)),
            "learning_rate": 0.1 if jitter is None else float(jitter.uniform(0.08, 0.12)),
            "min_data_in_leaf": 20 if jitter is None else int(jitter.integers(15, 26)),
            "seed": member_seed,
            "deterministic": True,
            "force_row_wise": True,
            "num_threads": 1,
            "verbose": -1,
        }
        return lgb.train(params, lgb.Dataset(matrix[rows], label=labels[rows]), num_boost_round=80)

    everyone = np.arange(n_rows)
    predictor = LightGBMPredictor(train(everyone, seed, None), schema)
    members = []
    for k in range(ensemble_size):
        member_seed = seed * 1000 + k + 1
        member_rng = np.random.default_rng(member_seed)
        rows = member_rng.integers(0, n_rows, n_rows)
        members.append(LightGBMPredictor(train(rows, member_seed, member_rng), schema))
    provenance = Provenance(
        model_version="generic-stub",
        bundle_hash="b" * 64,
        config_hash=policy_hash(policy),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    plausibility = build_plausibility(
        population,
        schema,
        knn_k=policy.plausibility.knn_k,
        radius_percentile=policy.plausibility.radius_percentile,
    )
    return StubWorld(
        schema, policy, predictor, population, provenance, plausibility, tuple(members)
    )
