"""Reliability Gate: validation-fitted error-risk meta-model + deterministic overlap signals.

Signals per decision:
* ``margin`` — distance ``|risk - approval_threshold|`` from the decision boundary.
* ``seed_stability`` — mean pairwise top-k overlap across ``xai.lime_seeds``.
* ``method_agreement`` — top-k overlap between native attributions and the mean local surrogate.
* ``ensemble_disagreement`` — share of ``stability_ensemble`` models whose binary decision differs.
* ``ensemble_stability`` — mean top-k attribution overlap against ``stability_ensemble``.

At train time (task T3), :func:`fit_reliability_meta` trains a logistic regression meta-model on up
to ``policy.reliability.train_rows`` validation rows to predict whether the automated decision is
wrong, chooses a cutoff matching ``policy.reliability.review_budget``, and exports plain JSON to
``reliability_meta.json`` (no pickle).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

import numpy as np
from numpy.typing import NDArray
from sklearn.linear_model import LogisticRegression

from credpath.common.models import Attribution, KeyedMessage, Reliability
from credpath.xai.keys import (
    KEY_LOW_ENSEMBLE_STABILITY,
    KEY_LOW_METHOD_AGREEMENT,
    KEY_LOW_SEED_STABILITY,
)

META_FEATURE_NAMES: tuple[str, ...] = (
    "margin",
    "seed_stability",
    "method_agreement",
    "ensemble_disagreement",
    "ensemble_stability",
)
_STD_FLOOR = 1e-6


@dataclass(frozen=True)
class ReliabilityBreakdown:
    """All reliability signals, final score in [0, 1], and the resulting gate outcome."""

    score: float
    seed_stability: float
    method_agreement: float
    ensemble_stability: float
    stable: bool
    margin: float = 0.0
    ensemble_disagreement: float = 0.0

    def as_reliability(self) -> Reliability:
        """Project onto the contract ``Reliability`` object."""
        return Reliability(score=self.score, stable=self.stable)


@dataclass(frozen=True)
class ReliabilityMetaModel:
    """JSON-serialisable logistic regression meta-model for predicting decision error risk."""

    feature_names: tuple[str, ...]
    means: tuple[float, ...]
    stds: tuple[float, ...]
    coef: tuple[float, ...]
    intercept: float
    cutoff: float
    review_budget: float
    train_rows_used: int

    def predict_error_risk(self, signals: Sequence[float]) -> float:
        """Return calibrated-style probability in [0, 1] that the automated decision is wrong."""
        x = np.asarray(signals, dtype=np.float64)
        mu = np.asarray(self.means, dtype=np.float64)
        sd = np.maximum(np.asarray(self.stds, dtype=np.float64), _STD_FLOOR)
        z = float(np.dot((x - mu) / sd, np.asarray(self.coef, dtype=np.float64)) + self.intercept)
        return float(1.0 / (1.0 + np.exp(-np.clip(z, -60.0, 60.0))))

    def to_dict(self) -> dict[str, Any]:
        """Serialise parameters as plain JSON (never pickle)."""
        return {
            "fitted": True,
            "method": "logistic_regression_meta",
            "feature_names": list(self.feature_names),
            "means": list(self.means),
            "stds": list(self.stds),
            "coef": list(self.coef),
            "intercept": self.intercept,
            "cutoff": self.cutoff,
            "review_budget": self.review_budget,
            "train_rows_used": self.train_rows_used,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> ReliabilityMetaModel | None:
        """Reconstruct a fitted meta-model from ``reliability_meta.json``, or return ``None``."""
        if not payload or not payload.get("fitted"):
            return None
        return cls(
            feature_names=tuple(str(v) for v in payload["feature_names"]),
            means=tuple(float(v) for v in payload["means"]),
            stds=tuple(float(v) for v in payload["stds"]),
            coef=tuple(float(v) for v in payload["coef"]),
            intercept=float(payload["intercept"]),
            cutoff=float(payload["cutoff"]),
            review_budget=float(payload["review_budget"]),
            train_rows_used=int(payload["train_rows_used"]),
        )


def top_k_names(attributions: Sequence[Attribution], k: int) -> tuple[str, ...]:
    """Return the names of the ``k`` most important attributions, in their given order."""
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    return tuple(a.feature for a in attributions[:k])


def top_k_overlap(left: Sequence[Attribution], right: Sequence[Attribution], k: int) -> float:
    """Overlap of the two top-k sets: ``|A ∩ B| / k``, in [0, 1]."""
    if not left or not right:
        raise ValueError("both attribution lists must be non-empty")
    left_names = top_k_names(left, k)
    right_names = top_k_names(right, k)
    effective = min(k, len(left_names), len(right_names))
    return len(set(left_names[:effective]) & set(right_names[:effective])) / effective


def mean_pairwise_overlap(runs: Sequence[Sequence[Attribution]], k: int) -> float:
    """Mean top-k overlap over every unordered pair of runs."""
    if len(runs) < 2:
        return 1.0
    scores = [top_k_overlap(a, b, k) for a, b in combinations(runs, 2)]
    return sum(scores) / len(scores)


def average_attributions(runs: Sequence[Sequence[Attribution]]) -> list[Attribution]:
    """Mean weight per feature across runs, sorted by absolute value with a name tie-break."""
    if not runs:
        raise ValueError("runs must contain at least one attribution list")
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    for run in runs:
        for attribution in run:
            totals[attribution.feature] = totals.get(attribution.feature, 0.0) + attribution.value
            counts[attribution.feature] = counts.get(attribution.feature, 0) + 1
    features = sorted(totals)
    if len({counts[name] for name in features}) != 1:
        raise ValueError("every run must attribute the same features")
    merged = [Attribution(feature=name, value=totals[name] / counts[name]) for name in features]
    return sorted(merged, key=lambda a: (-abs(a.value), a.feature))


def fit_reliability_meta(
    signal_matrix: NDArray[np.float64],
    is_error: NDArray[np.int64],
    *,
    review_budget: float,
    seed: int,
) -> ReliabilityMetaModel:
    """Fit the logistic regression Reliability Gate on validation signals and decision errors."""
    X = np.asarray(signal_matrix, dtype=np.float64)
    y = np.asarray(is_error, dtype=np.int64)
    if X.ndim != 2 or X.shape[1] != len(META_FEATURE_NAMES) or len(X) == 0:
        raise ValueError(
            "signal_matrix must be non-empty with 5 columns matching META_FEATURE_NAMES"
        )

    means = np.mean(X, axis=0)
    stds = np.maximum(np.std(X, axis=0), _STD_FLOOR)
    X_std = (X - means) / stds

    if len(np.unique(y)) >= 2:
        lr = LogisticRegression(max_iter=1000, random_state=seed)
        lr.fit(X_std, y)
        coef = tuple(float(v) for v in lr.coef_[0])
        intercept = float(lr.intercept_[0])
    else:
        # Degenerate single-class fixture: rely inversely on margin & agreement signals.
        coef = (-1.0, -0.5, -0.5, 0.5, -0.5)
        intercept = 0.0

    # Score validation rows to pick cutoff where review rate equals policy review_budget.
    temp_model = ReliabilityMetaModel(
        feature_names=META_FEATURE_NAMES,
        means=tuple(float(v) for v in means),
        stds=tuple(float(v) for v in stds),
        coef=coef,
        intercept=intercept,
        cutoff=1.0,
        review_budget=review_budget,
        train_rows_used=len(X),
    )
    risks = np.array([temp_model.predict_error_risk(row) for row in X], dtype=np.float64)
    if review_budget <= 0.0:
        cutoff = 1.0
    elif review_budget >= 1.0:
        cutoff = 0.0
    else:
        cutoff = float(np.quantile(risks, 1.0 - review_budget))

    return ReliabilityMetaModel(
        feature_names=META_FEATURE_NAMES,
        means=temp_model.means,
        stds=temp_model.stds,
        coef=coef,
        intercept=intercept,
        cutoff=cutoff,
        review_budget=review_budget,
        train_rows_used=len(X),
    )


def _reason_if_low(key: str, score: float, min_score: float) -> KeyedMessage | None:
    if score >= min_score:
        return None
    return KeyedMessage(key=key, params={"score": score, "min_score": min_score})


def _reason_keys_for_signals(
    *,
    seed_stability: float,
    method_agreement: float,
    ensemble_stability: float,
    min_score: float,
    stable: bool,
) -> tuple[KeyedMessage, ...]:
    reasons = [
        reason
        for reason in (
            _reason_if_low(KEY_LOW_SEED_STABILITY, seed_stability, min_score),
            _reason_if_low(KEY_LOW_METHOD_AGREEMENT, method_agreement, min_score),
            _reason_if_low(KEY_LOW_ENSEMBLE_STABILITY, ensemble_stability, min_score),
        )
        if reason is not None
    ]
    if not stable and not reasons:
        components = [
            (seed_stability, KEY_LOW_SEED_STABILITY),
            (method_agreement, KEY_LOW_METHOD_AGREEMENT),
            (ensemble_stability, KEY_LOW_ENSEMBLE_STABILITY),
        ]
        weakest_val, weakest_key = min(components, key=lambda pair: pair[0])
        reasons.append(
            KeyedMessage(key=weakest_key, params={"score": weakest_val, "min_score": min_score})
        )
    return tuple(reasons)


def assess_reliability(
    *,
    attributions: Sequence[Attribution],
    surrogate_runs: Sequence[Sequence[Attribution]],
    ensemble_runs: Sequence[Sequence[Attribution]],
    top_k: int,
    min_score: float,
    margin: float = 0.0,
    ensemble_disagreement: float = 0.0,
    meta_model: ReliabilityMetaModel | None = None,
) -> tuple[ReliabilityBreakdown, tuple[KeyedMessage, ...]]:
    """Score explanation & decision reliability using the meta-model when fitted, else overlap."""
    if not attributions:
        raise ValueError("attributions must not be empty")
    if not surrogate_runs:
        raise ValueError("surrogate_runs must contain at least one run")

    surrogate_mean = average_attributions(surrogate_runs)
    seed_stability = mean_pairwise_overlap(surrogate_runs, top_k)
    method_agreement = top_k_overlap(attributions, surrogate_mean, top_k)
    if ensemble_runs:
        ensemble_stability = sum(
            top_k_overlap(attributions, run, top_k) for run in ensemble_runs
        ) / len(ensemble_runs)
    else:
        ensemble_stability = 1.0

    if meta_model is not None:
        error_risk = meta_model.predict_error_risk(
            (margin, seed_stability, method_agreement, ensemble_disagreement, ensemble_stability)
        )
        score = float(np.clip(1.0 - error_risk, 0.0, 1.0))
        stable = error_risk <= meta_model.cutoff
        threshold_ref = max(0.0, min(1.0, 1.0 - meta_model.cutoff))
    else:
        score = min(seed_stability, method_agreement, ensemble_stability)
        stable = score >= min_score
        threshold_ref = min_score

    breakdown = ReliabilityBreakdown(
        score=score,
        seed_stability=seed_stability,
        method_agreement=method_agreement,
        ensemble_stability=ensemble_stability,
        stable=stable,
        margin=margin,
        ensemble_disagreement=ensemble_disagreement,
    )
    reasons = (
        ()
        if stable
        else _reason_keys_for_signals(
            seed_stability=seed_stability,
            method_agreement=method_agreement,
            ensemble_stability=ensemble_stability,
            min_score=threshold_ref,
            stable=stable,
        )
    )
    return breakdown, reasons
