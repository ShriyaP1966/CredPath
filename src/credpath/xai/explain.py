"""One applicant in, one contract ``Explanation`` out (handoff H4 for the API).

``explain_applicant`` is the entry point Member 4 calls. It runs the model's own attributions (or
the model-agnostic occlusion fallback), one local surrogate per ``xai.lime_seeds`` entry, and the
explanation-stability ensemble, then scores reliability via the validation-fitted
``reliability_meta.json`` model (or deterministic overlap fallback when unfitted).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd

from credpath.common.config import PolicyConfig
from credpath.common.models import Attribution, Explanation, Predictor, checked_predict_proba
from credpath.common.schema_models import FeatureSchema, FeatureType
from credpath.xai.lime_explain import local_surrogate_weights
from credpath.xai.reliability import (
    ReliabilityBreakdown,
    ReliabilityMetaModel,
    assess_reliability,
    average_attributions,
)
from credpath.xai.shap_explain import (
    ExplanationInputError,
    occlusion_attributions,
    shap_attributions,
)

_CATEGORICAL_TYPES = (FeatureType.CATEGORICAL, FeatureType.ORDINAL, FeatureType.BINARY)


def _categorical_names(schema: FeatureSchema) -> tuple[str, ...]:
    """Categorical/ordinal/binary model features, so surrogates never invent categories."""
    return tuple(
        feature.name for feature in schema.model_features if feature.type in _CATEGORICAL_TYPES
    )


def compute_applicant_signals(
    *,
    predictor: Predictor,
    X: pd.DataFrame,
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    stability_ensemble: Sequence[Predictor] = (),
    reliability_meta: Mapping[str, Any] | None = None,
) -> tuple[
    list[Attribution],
    list[list[Attribution]],
    ReliabilityBreakdown,
    tuple[Any, ...],
]:
    """Compute attributions, surrogate runs, reliability breakdown, and reason keys for 1 row."""
    features = tuple(feature.name for feature in schema.model_features)
    categorical = _categorical_names(schema)
    threshold = policy.decision.approval_threshold

    main_risk = float(checked_predict_proba(predictor, X)[0])
    margin = abs(main_risk - threshold)
    main_approved = main_risk <= threshold

    if predictor.supports_contributions:
        attributions = shap_attributions(predictor, X, features=features)[0]
    else:
        attributions = occlusion_attributions(
            predictor,
            X,
            features=features,
            background=background,
            n_samples=policy.xai.lime_num_samples,
            seed=policy.xai.lime_seeds[0],
        )[0]

    surrogate_runs: list[list[Attribution]] = [
        local_surrogate_weights(
            predictor,
            X,
            features=features,
            background=background,
            categorical_features=categorical,
            num_samples=policy.xai.lime_num_samples,
            seed=seed,
        )[0]
        for seed in policy.xai.lime_seeds
    ]

    ensemble_runs = [
        shap_attributions(member, X, features=features)[0]
        for member in stability_ensemble
        if member.supports_contributions
    ]
    if stability_ensemble:
        disagreements = [
            int((float(checked_predict_proba(member, X)[0]) <= threshold) != main_approved)
            for member in stability_ensemble
        ]
        ensemble_disagreement = float(np.mean(disagreements))
    else:
        ensemble_disagreement = 0.0

    meta_model = ReliabilityMetaModel.from_dict(reliability_meta) if reliability_meta else None
    fallback_min_score = max(0.0, min(1.0, 1.0 - policy.reliability.review_budget))
    breakdown, reasons = assess_reliability(
        attributions=attributions,
        surrogate_runs=surrogate_runs,
        ensemble_runs=ensemble_runs,
        top_k=policy.xai.top_k,
        min_score=fallback_min_score,
        margin=margin,
        ensemble_disagreement=ensemble_disagreement,
        meta_model=meta_model,
    )
    return attributions, surrogate_runs, breakdown, reasons


def explain_applicant(
    *,
    predictor: Predictor,
    applicant: pd.DataFrame,
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    stability_ensemble: Sequence[Predictor] = (),
    reliability_meta: Mapping[str, Any] | None = None,
) -> Explanation:
    """Explain one automated decision and score how reliable that explanation is."""
    if len(applicant) != 1:
        raise ExplanationInputError(f"applicant must contain exactly one row, got {len(applicant)}")
    features = tuple(feature.name for feature in schema.model_features)
    missing = [name for name in features if name not in applicant.columns]
    if missing:
        raise ExplanationInputError(f"applicant missing model features: {sorted(missing)}")
    X = applicant[list(features)]

    attributions, surrogate_runs, breakdown, reasons = compute_applicant_signals(
        predictor=predictor,
        X=X,
        schema=schema,
        policy=policy,
        background=background,
        stability_ensemble=stability_ensemble,
        reliability_meta=reliability_meta,
    )

    top_k = policy.xai.top_k
    return Explanation(
        attributions=attributions[:top_k],
        lime_weights=average_attributions(surrogate_runs)[:top_k],
        agreement=breakdown.method_agreement,
        reliability=breakdown.as_reliability(),
        reason_keys=list(reasons),
    )


__all__ = ["ExplanationInputError", "compute_applicant_signals", "explain_applicant"]
