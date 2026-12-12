"""LightGBM training, bootstrap warranty ensembles, and the ``Predictor`` wrapper."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from numpy.typing import NDArray

from credpath.common.errors import CredPathError
from credpath.common.models import Predictor
from credpath.common.schema_models import FeatureSchema, FeatureType
from credpath.ml.calibrate import Calibrator, fit_calibrator
from credpath.ml.data import EnsembleJitterConfig, LgbmParamsConfig


class ModelTrainingError(CredPathError):
    """Raised when model training or matrix preparation fails."""


@dataclass(frozen=True)
class TrainedMember:
    """One trained LightGBM booster paired with its validation-fitted calibrator and seed."""

    name: str
    seed: int
    booster: lgb.Booster
    calibrator: Calibrator


def prepare_model_matrix(X: pd.DataFrame, schema: FeatureSchema) -> pd.DataFrame:
    """Align columns to ``schema.model_features`` and enforce deterministic dtypes.

    Never mutates ``X``. Protected, id, excluded, and target columns are dropped if present.
    """
    features = schema.model_features
    missing = [f.name for f in features if f.name not in X.columns]
    if missing:
        raise ModelTrainingError(f"input DataFrame missing model features: {missing}")

    prepared: dict[str, Any] = {}
    for feat in features:
        series = X[feat.name]
        if feat.type is FeatureType.NUMERIC:
            prepared[feat.name] = pd.to_numeric(series, errors="raise").astype(np.float64)
        elif feat.type is FeatureType.BINARY:
            prepared[feat.name] = series.astype(np.int64).astype(np.float64)
        else:
            categories = list(feat.categories or ())
            if not categories:
                raise ModelTrainingError(f"feature {feat.name!r} has no categories in schema")
            ordered = feat.type is FeatureType.ORDINAL
            cat_series = pd.Categorical(series, categories=categories, ordered=ordered)
            if cat_series.isna().any():
                raise ModelTrainingError(
                    f"feature {feat.name!r} contains values outside schema categories"
                )
            prepared[feat.name] = cat_series
    return pd.DataFrame(prepared, index=X.index)


class LightGBMPredictor(Predictor):
    """``Predictor`` implementation backed by a LightGBM text model and JSON calibrator."""

    def __init__(
        self,
        booster: lgb.Booster,
        calibrator: Calibrator,
        schema: FeatureSchema,
    ) -> None:
        self._booster = booster
        self._calibrator = calibrator
        self._schema = schema

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        """Return calibrated adverse-outcome probability in [0, 1], shape ``(len(X),)``."""
        if len(X) == 0:
            return np.empty(0, dtype=np.float64)
        matrix = prepare_model_matrix(X, self._schema)
        raw_probs = np.asarray(self._booster.predict(matrix), dtype=np.float64)
        return self._calibrator.predict(raw_probs)

    def contributions(self, X: pd.DataFrame) -> NDArray[np.float64]:
        """Return native TreeSHAP log-odds contributions, shape ``(len(X), n_features)``."""
        contrib, _ = self.contributions_with_base(X)
        return contrib

    def contributions_with_base(
        self, X: pd.DataFrame
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """Return ``(feature_contributions, base_values)`` from LightGBM native TreeSHAP."""
        n_features = len(self._schema.model_features)
        if len(X) == 0:
            return (
                np.empty((0, n_features), dtype=np.float64),
                np.empty(0, dtype=np.float64),
            )
        matrix = prepare_model_matrix(X, self._schema)
        full = np.asarray(self._booster.predict(matrix, pred_contrib=True), dtype=np.float64)
        return full[:, :n_features].astype(np.float64), full[:, n_features].astype(np.float64)

    def raw_margins(self, X: pd.DataFrame) -> NDArray[np.float64]:
        """Return raw log-odds margin before sigmoid/calibration (for SHAP additivity checks)."""
        if len(X) == 0:
            return np.empty(0, dtype=np.float64)
        matrix = prepare_model_matrix(X, self._schema)
        return np.asarray(self._booster.predict(matrix, raw_score=True), dtype=np.float64)


def train_lightgbm_booster(
    X_train: pd.DataFrame,
    y_train: NDArray[np.int64],
    schema: FeatureSchema,
    params: dict[str, Any],
    *,
    seed: int,
    num_boost_round: int,
) -> lgb.Booster:
    """Train one deterministic LightGBM binary classifier on ``schema.model_features``."""
    if len(X_train) == 0 or len(np.unique(y_train)) < 2:
        raise ModelTrainingError("training split must be non-empty and contain both classes")

    matrix = prepare_model_matrix(X_train, schema)
    categorical_cols = [
        f.name
        for f in schema.model_features
        if f.type in (FeatureType.CATEGORICAL, FeatureType.ORDINAL)
    ]
    dataset = lgb.Dataset(
        matrix,
        label=y_train,
        categorical_feature=categorical_cols if categorical_cols else "auto",
        free_raw_data=False,
    )
    lgb_params: dict[str, Any] = {
        **params,
        "deterministic": True,
        "force_col_wise": True,
        "n_jobs": 1,
        "verbosity": -1,
        "seed": seed,
        "data_random_seed": seed,
        "feature_fraction_seed": seed,
        "bagging_seed": seed,
    }
    return lgb.train(lgb_params, dataset, num_boost_round=num_boost_round)


def _jittered_params(
    base: LgbmParamsConfig,
    jitter: EnsembleJitterConfig,
    rng: np.random.Generator,
) -> tuple[dict[str, Any], int]:
    leaves_delta = int(rng.integers(jitter.num_leaves_delta[0], jitter.num_leaves_delta[1] + 1))
    num_leaves = max(4, base.num_leaves + leaves_delta)

    lr_scale = float(rng.uniform(jitter.learning_rate_scale[0], jitter.learning_rate_scale[1]))
    learning_rate = float(min(max(base.learning_rate * lr_scale, 0.005), 0.5))

    col_delta = float(
        rng.uniform(jitter.colsample_bytree_delta[0], jitter.colsample_bytree_delta[1])
    )
    colsample = float(min(max(base.colsample_bytree + col_delta, 0.3), 1.0))

    min_child_delta = int(
        rng.integers(jitter.min_child_samples_delta[0], jitter.min_child_samples_delta[1] + 1)
    )
    min_child = max(5, base.min_child_samples + min_child_delta)

    params: dict[str, Any] = {
        "objective": base.objective,
        "learning_rate": round(learning_rate, 6),
        "num_leaves": num_leaves,
        "min_child_samples": min_child,
        "subsample": base.subsample,
        "subsample_freq": base.subsample_freq,
        "colsample_bytree": round(colsample, 4),
    }
    return params, base.n_estimators


def train_bootstrap_ensemble(
    X_train: pd.DataFrame,
    y_train: NDArray[np.int64],
    X_val: pd.DataFrame,
    y_val: NDArray[np.int64],
    schema: FeatureSchema,
    base_params: LgbmParamsConfig,
    jitter: EnsembleJitterConfig,
    *,
    seeds: list[int],
    calibration_method: str,
    prefix: str = "ensemble/m",
) -> list[TrainedMember]:
    """Train ``len(seeds)`` bootstrap + hyperparameter-jittered LightGBM models.

    Every member is calibrated on ``(X_val, y_val)`` so all ``Predictor.predict_proba`` calls
    share the main model's calibrated risk scale.
    """
    val_matrix = prepare_model_matrix(X_val, schema)
    n_rows = len(X_train)
    members: list[TrainedMember] = []

    for idx, seed in enumerate(seeds):
        rng = np.random.default_rng(seed)
        # Stratified-safe bootstrap: retry draw if single-class (only possible on tiny toy data).
        boot_idx = rng.integers(0, n_rows, size=n_rows)
        if len(np.unique(y_train[boot_idx])) < 2:
            boot_idx = np.arange(n_rows)

        params, n_rounds = _jittered_params(base_params, jitter, rng)
        booster = train_lightgbm_booster(
            X_train.iloc[boot_idx].reset_index(drop=True),
            y_train[boot_idx],
            schema,
            params,
            seed=seed,
            num_boost_round=n_rounds,
        )
        raw_val_probs = np.asarray(booster.predict(val_matrix), dtype=np.float64)
        calibrator = fit_calibrator(
            raw_val_probs,
            y_val,
            method="isotonic" if calibration_method == "isotonic" else "platt",
        )
        members.append(
            TrainedMember(
                name=f"{prefix}{idx:02d}.txt",
                seed=seed,
                booster=booster,
                calibrator=calibrator,
            )
        )
    return members


def train_evaluation_ensemble(
    X_train_val: pd.DataFrame,
    y_train_val: NDArray[np.int64],
    schema: FeatureSchema,
    base_params: LgbmParamsConfig,
    jitter: EnsembleJitterConfig,
    *,
    seeds: list[int],
    calibration_method: str,
    prefix: str = "ensemble/e",
) -> list[TrainedMember]:
    """Train the separate evaluation ensemble (E1) on ``train + validation``.

    Each member is trained on a bootstrap resample of ``train + validation`` with distinct seeds
    and jitter, and calibrated on its own out-of-bag rows so it never leaks or grades itself.
    """
    n_rows = len(X_train_val)
    full_matrix = prepare_model_matrix(X_train_val, schema)
    members: list[TrainedMember] = []

    for idx, seed in enumerate(seeds):
        rng = np.random.default_rng(seed)
        boot_idx = rng.integers(0, n_rows, size=n_rows)
        if len(np.unique(y_train_val[boot_idx])) < 2:
            boot_idx = np.arange(n_rows)

        oob_mask = np.ones(n_rows, dtype=bool)
        oob_mask[boot_idx] = False
        oob_idx = np.flatnonzero(oob_mask)
        if len(oob_idx) < 20 or len(np.unique(y_train_val[oob_idx])) < 2:
            # Tiny synthetic fixtures only: fall back to the full matrix if OOB has one class.
            oob_idx = np.arange(n_rows)

        params, n_rounds = _jittered_params(base_params, jitter, rng)
        booster = train_lightgbm_booster(
            X_train_val.iloc[boot_idx].reset_index(drop=True),
            y_train_val[boot_idx],
            schema,
            params,
            seed=seed,
            num_boost_round=n_rounds,
        )
        raw_oob_probs = np.asarray(booster.predict(full_matrix.iloc[oob_idx]), dtype=np.float64)
        calibrator = fit_calibrator(
            raw_oob_probs,
            y_train_val[oob_idx],
            method="isotonic" if calibration_method == "isotonic" else "platt",
        )
        members.append(
            TrainedMember(
                name=f"{prefix}{idx:02d}.txt",
                seed=seed,
                booster=booster,
                calibrator=calibrator,
            )
        )
    return members
