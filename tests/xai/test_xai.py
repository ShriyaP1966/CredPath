"""Unit tests for M3-T2/T3: attributions, local surrogate, reliability gate, explanation."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from credpath.common.config import PolicyConfig, load_policy
from credpath.common.models import Attribution, Explanation, KeyedMessage, Predictor
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import FeatureSchema
from credpath.ml.calibrate import fit_calibrator
from credpath.ml.data import extract_model_inputs, extract_target, load_dataset_config
from credpath.ml.ensemble import LightGBMPredictor, prepare_model_matrix, train_lightgbm_booster
from credpath.xai.emitted_keys import main as emitted_keys_main
from credpath.xai.explain import explain_applicant
from credpath.xai.keys import ALL_KEYS
from credpath.xai.lime_explain import SurrogateError, local_surrogate_weights
from credpath.xai.reliability import (
    assess_reliability,
    average_attributions,
    mean_pairwise_overlap,
    top_k_overlap,
)
from credpath.xai.shap_explain import (
    ExplanationInputError,
    occlusion_attributions,
    shap_attributions,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
_DRIVER = "BILL_AMT1"


def _fixtures() -> tuple[FeatureSchema, PolicyConfig]:
    cfg = load_dataset_config(REPO_ROOT / "configs/datasets/taiwan_default.yaml")
    schema = load_schema(REPO_ROOT / cfg.schema_path)
    policy = load_policy(REPO_ROOT / "configs/policy.yaml")
    return schema, policy


def _synthetic_frame(schema: FeatureSchema, n_rows: int = 240, seed: int = 7) -> pd.DataFrame:
    """Small synthetic dataset in the real schema, with signal in PAY_0 and utilisation."""
    rng = np.random.default_rng(seed)
    data: dict[str, object] = {}
    for feature in schema.features:
        if feature.is_derived:
            continue
        if feature.role.value == "id":
            data[feature.name] = np.arange(1, n_rows + 1, dtype=np.int64)
        elif feature.categories is not None:
            data[feature.name] = rng.choice(list(feature.categories), size=n_rows)
        elif feature.type.value == "binary":
            data[feature.name] = rng.integers(0, 2, size=n_rows)
        else:
            assert feature.bounds is not None
            low = max(feature.bounds.min, 0.0)
            high = min(feature.bounds.max, 120000.0)
            data[feature.name] = rng.uniform(low, high, size=n_rows).round(2)
    frame = pd.DataFrame(data)
    logit = 0.8 * frame["PAY_0"].astype(float) + (frame["BILL_AMT1"] / frame["LIMIT_BAL"]) - 1.0
    probability = 1.0 / (1.0 + np.exp(-logit))
    frame[schema.target.column] = (rng.uniform(0.0, 1.0, size=n_rows) < probability).astype(int)
    return schema.compute_derived(frame)


def _trained_predictor(schema: FeatureSchema, frame: pd.DataFrame) -> LightGBMPredictor:
    X = extract_model_inputs(frame, schema)
    y = extract_target(frame, schema)
    params = {
        "objective": "binary",
        "learning_rate": 0.1,
        "num_leaves": 8,
        "min_child_samples": 10,
        "subsample": 1.0,
        "subsample_freq": 0,
        "colsample_bytree": 1.0,
    }
    booster = train_lightgbm_booster(X, y, schema, params, seed=3, num_boost_round=25)
    raw = np.asarray(booster.predict(prepare_model_matrix(X, schema)), dtype=np.float64)
    calibrator = fit_calibrator(raw, y, method="isotonic")
    return LightGBMPredictor(booster, calibrator, schema)


class _LinearRiskPredictor(Predictor):
    """Model with no contributions: risk is a fixed linear function of one feature."""

    def __init__(self, driver: str, weight: float) -> None:
        self._driver = driver
        self._weight = weight

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        z = self._weight * (X[self._driver].to_numpy(dtype=np.float64) - 50000.0) / 50000.0
        return 1.0 / (1.0 + np.exp(-z))


def _as_pairs(attributions: list[Attribution]) -> list[tuple[str, float]]:
    return [(a.feature, a.value) for a in attributions]


def test_native_attributions_are_exact_deterministic_and_sorted() -> None:
    schema, _ = _fixtures()
    frame = _synthetic_frame(schema)
    predictor = _trained_predictor(schema, frame)
    features = tuple(f.name for f in schema.model_features)
    X = extract_model_inputs(frame, schema).iloc[:4]

    first = shap_attributions(predictor, X, features=features)
    second = shap_attributions(predictor, X, features=features)
    assert first == second
    assert len(first) == len(X)
    for row, raw_row in zip(first, predictor.contributions(X), strict=True):
        assert len(row) == len(features)
        assert dict(_as_pairs(row)) == pytest.approx(
            dict(zip(features, raw_row.tolist(), strict=True))
        )
        values = [abs(a.value) for a in row]
        assert values == sorted(values, reverse=True)
        expected = [a.feature for a in sorted(row, key=lambda a: (-abs(a.value), a.feature))]
        assert [a.feature for a in row] == expected

    with pytest.raises(ExplanationInputError, match="at least one row"):
        shap_attributions(predictor, X.iloc[:0], features=features)


def test_occlusion_fallback_is_seeded_and_finds_the_driver() -> None:
    schema, _ = _fixtures()
    frame = _synthetic_frame(schema)
    background = extract_model_inputs(frame, schema)
    features = tuple(f.name for f in schema.model_features)
    X = background.iloc[[0]]
    predictor = _LinearRiskPredictor(_DRIVER, 2.0)

    first = occlusion_attributions(
        predictor, X, features=features, background=background, n_samples=40, seed=99
    )
    second = occlusion_attributions(
        predictor, X, features=features, background=background, n_samples=40, seed=99
    )
    assert first == second
    assert len(first[0]) == len(features)
    # The only feature with a non-zero slope must dominate the explanation.
    assert first[0][0].feature == _DRIVER
    assert all(abs(a.value) <= 1.0 for a in first[0])


def test_local_surrogate_is_deterministic_and_finds_the_driver() -> None:
    schema, _ = _fixtures()
    frame = _synthetic_frame(schema)
    X = extract_model_inputs(frame, schema).iloc[[3]]
    background = X  # single-row background keeps the driver's contrast small but non-zero
    background = pd.concat([background] * 5, ignore_index=True).assign(
        BILL_AMT1=np.linspace(1000.0, 90000.0, 5)
    )
    features = tuple(f.name for f in schema.model_features)
    categorical = tuple(
        f.name
        for f in schema.model_features
        if f.type.value in {"categorical", "ordinal", "binary"}
    )
    predictor = _LinearRiskPredictor(_DRIVER, 2.0)

    kwargs = {
        "features": features,
        "background": background,
        "categorical_features": categorical,
        "num_samples": 200,
    }
    first = local_surrogate_weights(predictor, X, seed=5, **kwargs)
    second = local_surrogate_weights(predictor, X, seed=5, **kwargs)
    assert first == second
    assert first[0][0].feature == _DRIVER
    assert len(first[0]) == len(features)

    with pytest.raises(SurrogateError):
        local_surrogate_weights(predictor, X, seed=5, **{**kwargs, "num_samples": 3})

    schema_frame = extract_model_inputs(frame, schema)
    real = _trained_predictor(schema, frame)
    runs = local_surrogate_weights(
        real,
        schema_frame.iloc[[2]],
        features=features,
        background=schema_frame.iloc[:60],
        categorical_features=categorical,
        num_samples=300,
        seed=11,
    )
    assert runs == local_surrogate_weights(
        real,
        schema_frame.iloc[[2]],
        features=features,
        background=schema_frame.iloc[:60],
        categorical_features=categorical,
        num_samples=300,
        seed=11,
    )


def test_reliability_statistics_and_gate() -> None:
    a = [Attribution(feature="PAY_0", value=0.5), Attribution(feature="BILL_AMT1", value=0.2)]
    b = [Attribution(feature="PAY_0", value=0.4), Attribution(feature="BILL_AMT1", value=0.1)]
    disjoint = [Attribution(feature="AGE", value=0.3), Attribution(feature="PAY_6", value=0.1)]

    assert top_k_overlap(a, b, 2) == 1.0
    assert top_k_overlap(a, disjoint, 2) == 0.0
    assert top_k_overlap(a, b, 1) == 1.0
    assert mean_pairwise_overlap([a, b, disjoint], 2) == pytest.approx(1 / 3)
    assert mean_pairwise_overlap([a], 2) == 1.0
    with pytest.raises(ValueError, match="non-empty"):
        top_k_overlap([], b, 1)

    averaged = average_attributions([a, b])
    assert averaged[0].feature == "PAY_0"
    assert averaged[0].value == pytest.approx(0.45)

    stable, stable_reasons = assess_reliability(
        attributions=a, surrogate_runs=[a, b], ensemble_runs=[a], top_k=2, min_score=0.5
    )
    assert stable.stable is True
    assert stable.score == 1.0
    assert stable_reasons == ()

    unstable, reasons = assess_reliability(
        attributions=a,
        surrogate_runs=[a, disjoint],
        ensemble_runs=[disjoint],
        top_k=2,
        min_score=0.6,
    )
    assert unstable.stable is False
    assert unstable.score == 0.0
    assert {reason.key for reason in reasons} == set(ALL_KEYS)
    assert all(reason.params["min_score"] == 0.6 for reason in reasons)
    assert isinstance(reasons[0], KeyedMessage)


def test_explain_applicant_returns_contract_explanation() -> None:
    schema, policy = _fixtures()
    frame = _synthetic_frame(schema)
    predictor = _trained_predictor(schema, frame)
    second = _trained_predictor(schema, frame.assign(PAY_0=frame["PAY_0"] * 0 + 1))
    X = extract_model_inputs(frame, schema)
    background = X.iloc[:80]

    result = explain_applicant(
        predictor=predictor,
        applicant=X.iloc[[10]],
        schema=schema,
        policy=policy,
        background=background,
        stability_ensemble=(second,),
    )
    assert isinstance(result, Explanation)
    assert len(result.attributions) == policy.xai.top_k
    assert len(result.lime_weights) == policy.xai.top_k
    assert result.reliability is not None
    assert 0.0 <= result.reliability.score <= 1.0
    assert result.agreement is not None
    assert -1.0 <= result.agreement <= 1.0
    assert (not result.reason_keys) is result.reliability.stable
    repeat = explain_applicant(
        predictor=predictor,
        applicant=X.iloc[[10]],
        schema=schema,
        policy=policy,
        background=background,
        stability_ensemble=(second,),
    )
    assert repeat.model_dump() == result.model_dump()

    with pytest.raises(ExplanationInputError, match="exactly one row"):
        explain_applicant(
            predictor=predictor,
            applicant=X.iloc[:2],
            schema=schema,
            policy=policy,
            background=background,
        )


def test_explain_applicant_uses_occlusion_for_models_without_contributions() -> None:
    schema, policy = _fixtures()
    frame = _synthetic_frame(schema)
    X = extract_model_inputs(frame, schema)
    result = explain_applicant(
        predictor=_LinearRiskPredictor(_DRIVER, 3.0),
        applicant=X.iloc[[1]],
        schema=schema,
        policy=policy,
        background=X.iloc[:40],
    )
    assert result.reliability is not None
    assert result.attributions[0].feature == _DRIVER
    assert result.lime_weights


def test_emitted_keys_file_is_current() -> None:
    assert emitted_keys_main(["--check"]) == 0


def test_native_treeshap_matches_shap_library() -> None:
    import shap

    schema, _ = _fixtures()
    frame = _synthetic_frame(schema)
    predictor = _trained_predictor(schema, frame)
    X = extract_model_inputs(frame, schema).iloc[:5]
    features = tuple(f.name for f in schema.model_features)

    native = shap_attributions(predictor, X, features=features)
    explainer = shap.TreeExplainer(predictor._booster)
    sv = explainer.shap_values(prepare_model_matrix(X, schema))
    sv_arr = np.asarray(sv[1] if isinstance(sv, list) else sv, dtype=np.float64)

    for row_idx, row_attrs in enumerate(native):
        by_feat = dict(_as_pairs(row_attrs))
        expected = dict(zip(features, sv_arr[row_idx].tolist(), strict=True))
        assert by_feat == pytest.approx(expected, abs=1e-5)


def test_surrogate_and_occlusion_handle_string_categoricals() -> None:
    schema = load_schema(REPO_ROOT / "tests/fixtures/sample.schema.yaml")
    policy = load_policy(REPO_ROOT / "configs/policy.yaml")
    rng = np.random.default_rng(19)
    n_rows = 40
    df = pd.DataFrame(
        {
            "applicant_id": np.arange(1, n_rows + 1),
            "age_years": rng.integers(20, 65, size=n_rows),
            "balance": rng.uniform(1000.0, 50000.0, size=n_rows),
            "limit": rng.uniform(20000.0, 100000.0, size=n_rows),
            "on_time_months": rng.integers(0, 24, size=n_rows),
            "employment": pd.Categorical(
                rng.choice(["unemployed", "part_time", "full_time"], size=n_rows),
                categories=["unemployed", "part_time", "full_time"],
            ),
            "education": pd.Categorical(
                rng.choice(["school", "college", "graduate"], size=n_rows),
                categories=["school", "college", "graduate"],
                ordered=True,
            ),
            "has_guarantor": rng.integers(0, 2, size=n_rows),
        }
    )
    df = schema.compute_derived(df)
    X = extract_model_inputs(df, schema)

    class _MixedPredictor(Predictor):
        def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
            emp_pen = np.where(frame["employment"] == "unemployed", 0.35, 0.05)
            bal_term = np.clip(frame["balance"].to_numpy(dtype=np.float64) / 100000.0, 0.0, 0.5)
            return np.clip(emp_pen + bal_term, 0.0, 1.0)

    exp = explain_applicant(
        predictor=_MixedPredictor(),
        applicant=X.iloc[[0]],
        schema=schema,
        policy=policy,
        background=X,
    )
    assert exp.reliability is not None
    assert len(exp.attributions) == policy.xai.top_k
    assert len(exp.lime_weights) == policy.xai.top_k


def test_fitted_reliability_meta_roundtrip_and_scoring() -> None:
    from credpath.xai.reliability import ReliabilityMetaModel, fit_reliability_meta

    rng = np.random.default_rng(11)
    X_sig = np.column_stack(
        [
            rng.uniform(0.0, 0.5, size=60),
            rng.uniform(0.2, 1.0, size=60),
            rng.uniform(0.2, 1.0, size=60),
            rng.uniform(0.0, 0.5, size=60),
            rng.uniform(0.2, 1.0, size=60),
        ]
    )
    # Higher error rate when margin is small and disagreement is high.
    err_prob = 1.0 / (1.0 + np.exp(4.0 * X_sig[:, 0] - 3.0 * X_sig[:, 3]))
    y_err = (rng.uniform(0.0, 1.0, size=60) < err_prob).astype(np.int64)

    meta = fit_reliability_meta(X_sig, y_err, review_budget=0.15, seed=9)
    restored = ReliabilityMetaModel.from_dict(meta.to_dict())
    assert restored is not None
    assert restored.train_rows_used == 60
    # Clear low-margin high-disagreement case should carry higher error risk than high-margin case.
    risky = restored.predict_error_risk((0.01, 0.2, 0.2, 0.8, 0.2))
    safe = restored.predict_error_risk((0.45, 1.0, 1.0, 0.0, 1.0))
    assert risky > safe
