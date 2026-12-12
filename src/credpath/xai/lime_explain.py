"""Local surrogate attributions (LIME, Ribeiro et al. 2016) in the house style.

Why not ``lime.lime_tabular``: its tabular explainer returns weights in a *binarised* interpretable
space (one indicator per category, one bin per continuous feature), so a weight cannot be mapped
back to a schema feature without parsing human-readable strings. CredPath needs exact feature
identity (attributions name schema features) and byte-identical reruns, so the method is
implemented directly:

1. Draw ``num_samples`` binary masks over the features (each feature present with probability ½).
2. Build a neighbour: present features keep the applicant's value; an absent numeric feature takes
   the background **mean** and an absent categorical feature takes a value from a real background
   row (so categoricals can never become invented categories). This mirrors LIME's reference
   behaviour, where a discretised continuous feature is replaced by its bin mean.
3. Score every neighbour with the model (one batched ``predict_proba`` call).
4. Fit a weighted ridge regression from masks to risk; the coefficients are the attributions.

Constants below are the method's published defaults, not policy: budgets, seeds and how many
features to show all come from ``configs/policy.yaml``.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from sklearn.linear_model import Ridge

from credpath.common.errors import CredPathError
from credpath.common.models import Attribution, Predictor, checked_predict_proba
from credpath.xai.shap_explain import ExplanationInputError, row_key, sorted_attributions

# Kernel width = sqrt(n_features) * 0.75, the value used in the LIME paper and reference code.
_KERNEL_WIDTH_SCALE = 0.75
# LIME's reference implementation fits its local model with Ridge(alpha=1).
_RIDGE_ALPHA = 1.0
# Symmetric binary sampling of the interpretable representation.
_PRESENT_PROBABILITY = 0.5


class SurrogateError(CredPathError):
    """Raised when a local surrogate cannot be fitted on the given inputs."""


def local_surrogate_weights(
    predictor: Predictor,
    X: pd.DataFrame,
    *,
    features: Sequence[str],
    background: pd.DataFrame,
    categorical_features: Sequence[str] = (),
    num_samples: int,
    seed: int,
) -> list[list[Attribution]]:
    """Fit one local linear surrogate per row and return its per-feature coefficients.

    Coefficients are in probability points: the estimated change in calibrated risk when the
    feature is present (the applicant's value) instead of replaced by a background value.

    Args:
        predictor: Any ``Predictor`` (called only through ``predict_proba``).
        X: Applicants as rows, model-input features as columns.
        features: Feature names to explain; must be columns of ``X`` and ``background``.
        background: Real rows used both for neighbour values and as the sampling reference.
        categorical_features: Subset of ``features`` that must keep their integer dtype.
        num_samples: Neighbours drawn per row (from policy ``xai.lime_num_samples``).
        seed: Seed for the draws (from policy ``xai.lime_seeds``); same input + seed is identical.

    Returns:
        One list per row, each sorted by absolute weight, largest first.

    Raises:
        ExplanationInputError: Bad ``X``, features or background.
        SurrogateError: ``num_samples`` too small for the number of features, or a failed fit.
    """
    if len(X) == 0:
        raise ExplanationInputError("X must contain at least one row")
    if len(set(features)) != len(features):
        raise ExplanationInputError("features must not repeat")
    missing = [name for name in features if name not in X.columns or name not in background.columns]
    if missing:
        raise ExplanationInputError(f"features missing from X or background: {sorted(missing)}")
    if background.empty:
        raise ExplanationInputError("background must contain at least one row")
    if num_samples < len(features):
        raise SurrogateError(
            f"num_samples ({num_samples}) must be at least the number of features ({len(features)})"
        )

    names = list(features)
    n_features = len(names)
    kernel_width = float(np.sqrt(n_features) * _KERNEL_WIDTH_SCALE)
    bg_frame = background[names]
    bg_values = bg_frame.to_numpy(dtype=object)
    categorical = set(categorical_features)
    numeric_positions = [j for j, name in enumerate(names) if name not in categorical]
    baseline = bg_values.copy()
    if numeric_positions:
        for j in numeric_positions:
            col_vals = pd.to_numeric(bg_frame[names[j]], errors="raise")
            value = float(col_vals.mean())
            if not np.isfinite(value):
                raise SurrogateError(f"background mean for {names[j]!r} is not finite")
            baseline[:, j] = value
    dtypes = bg_frame.dtypes.to_dict()
    row_values = X[names].to_numpy(dtype=object)

    results: list[list[Attribution]] = []
    for row_index in range(len(X)):
        row = row_values[row_index]
        rng = np.random.default_rng([seed, row_key(row)])
        masks = rng.random((num_samples, n_features)) < _PRESENT_PROBABILITY
        # Guard against a degenerate draw that cannot separate features.
        present = masks.sum(axis=1).tolist()
        if min(present) == n_features or max(present) == 0:
            masks[0, :] = ~masks[0, :]
        picks = rng.integers(0, len(bg_values), size=num_samples)
        neighbours = np.where(masks, row.reshape(1, -1), baseline[picks])
        frame = pd.DataFrame(neighbours, columns=names)
        for name, dtype in dtypes.items():
            if name in categorical:
                frame[name] = frame[name].astype(dtype)
            else:
                frame[name] = pd.to_numeric(frame[name], errors="raise").astype(np.float64)

        risks = checked_predict_proba(predictor, frame)
        distances = n_features - masks.sum(axis=1)
        weights = np.exp(-((distances.astype(np.float64) ** 2) / (kernel_width**2)))

        model = Ridge(alpha=_RIDGE_ALPHA, fit_intercept=True)
        try:
            model.fit(masks.astype(np.float64), risks, sample_weight=weights)
        except ValueError as exc:  # pragma: no cover - defensive, shapes are checked above
            raise SurrogateError(f"could not fit local surrogate: {exc}") from exc

        coefficients: NDArray[np.float64] = np.asarray(model.coef_, dtype=np.float64)
        results.append(sorted_attributions(names, coefficients))
    return results
