"""Per-row feature attributions: native TreeSHAP when available, occlusion otherwise.

Both estimators answer one question per feature: *how much did this applicant's value move the
risk away from a typical value?* Positive means the value raised the adverse risk.

* Native contributions come from the model itself (LightGBM ``pred_contrib`` = exact TreeSHAP) and
  are expressed in log-odds, which is why they are compared by rank/top-k overlap, never by adding
  them to a probability.
* The occlusion fallback is model-agnostic (only ``Predictor.predict_proba``), so a second model
  family still gets explanations. It is measured in probability points.

Both estimators are pure, seeded and deterministic, and they return contract ``Attribution``
objects sorted by absolute value with a name tie-break, so output order never depends on hashing.
"""

from __future__ import annotations

import zlib
from collections.abc import Iterable, Sequence

import numpy as np
import pandas as pd

from credpath.common.errors import ContributionsNotSupportedError, CredPathError
from credpath.common.models import Attribution, Predictor, checked_predict_proba

# Occlusion draws at least one replacement per feature; the caller supplies the real budget from
# policy (``xai.occlusion_samples``). This floor only rejects nonsensical input.
_MIN_OCCLUSION_SAMPLES = 1


class ExplanationInputError(CredPathError):
    """Raised when inputs to an attribution function are unusable."""


def sorted_attributions(features: Sequence[str], values: Iterable[float]) -> list[Attribution]:
    """Pair names with values and sort by absolute value, ties broken by feature name."""
    pairs = [
        Attribution(feature=name, value=float(value))
        for name, value in zip(features, values, strict=True)
    ]
    return sorted(pairs, key=lambda a: (-abs(a.value), a.feature))


def _validate(
    X: pd.DataFrame,
    features: Sequence[str],
    background: pd.DataFrame | None,
) -> None:
    """Reject unusable inputs with one clear message instead of failing deep inside the model."""
    if len(X) == 0:
        raise ExplanationInputError("X must contain at least one row")
    if len(set(features)) != len(features):
        raise ExplanationInputError("features must not repeat")
    missing = [name for name in features if name not in X.columns]
    if missing:
        raise ExplanationInputError(f"features missing from X: {sorted(missing)}")
    if background is not None:
        if background.empty:
            raise ExplanationInputError("background must contain at least one row")
        missing_bg = [name for name in features if name not in background.columns]
        if missing_bg:
            raise ExplanationInputError(f"features missing from background: {sorted(missing_bg)}")


def row_key(row: np.ndarray) -> int:
    """Stable, platform-independent key for one row so draws do not depend on batch position."""
    if row.dtype != object and np.issubdtype(row.dtype, np.number):
        return int(zlib.crc32(np.ascontiguousarray(row, dtype=np.float64).tobytes()))
    encoded = "|".join(repr(v.item() if hasattr(v, "item") else v) for v in row).encode("utf-8")
    return int(zlib.crc32(encoded))


def shap_attributions(
    predictor: Predictor,
    X: pd.DataFrame,
    *,
    features: Sequence[str],
) -> list[list[Attribution]]:
    """Return the model's own additive contributions for every row of ``X``.

    Args:
        predictor: Model exposing ``contributions`` (``supports_contributions`` is True).
        X: Applicants as rows, model-input features as columns.
        features: Model-input feature names in ``X`` column order.

    Returns:
        One list per row, each sorted by absolute contribution, largest first.

    Raises:
        ExplanationInputError: Empty ``X``, repeated or unknown feature names.
        ContributionsNotSupportedError: The model has no native contributions.
    """
    _validate(X, features, None)
    if not predictor.supports_contributions:
        raise ContributionsNotSupportedError(
            f"{type(predictor).__name__} has no native contributions; "
            "use occlusion_attributions instead"
        )
    matrix = np.asarray(predictor.contributions(X[list(features)]), dtype=np.float64)
    if matrix.shape != (len(X), len(features)):
        raise ExplanationInputError(
            f"contributions must have shape ({len(X)}, {len(features)}), got {matrix.shape}"
        )
    return [sorted_attributions(features, row) for row in matrix]


def occlusion_attributions(
    predictor: Predictor,
    X: pd.DataFrame,
    *,
    features: Sequence[str],
    background: pd.DataFrame,
    n_samples: int,
    seed: int,
) -> list[list[Attribution]]:
    """Estimate contributions for every row by replacing each feature with background values.

    For feature ``f`` the contribution is ``risk(row) - mean(risk(row with f replaced))`` in
    probability points. Each row gets its own generator derived from ``(seed, feature, row)``, so
    the value for a row never depends on which other rows are in the batch.

    Args:
        predictor: Any ``Predictor`` (called only through ``predict_proba``).
        X: Applicants as rows, model-input features as columns.
        features: Feature names to explain; must be columns of ``X`` and ``background``.
        background: Real rows to draw replacement values from (the bundle's background sample).
        n_samples: Replacement draws per feature, at least 1.
        seed: Seed for the draws (from policy).

    Returns:
        One list per row, each sorted by absolute contribution, largest first.

    Raises:
        ExplanationInputError: Bad ``X``, features, background or ``n_samples``.
    """
    _validate(X, features, background)
    if n_samples < _MIN_OCCLUSION_SAMPLES:
        raise ExplanationInputError(f"n_samples must be >= {_MIN_OCCLUSION_SAMPLES}")

    names = list(features)
    bg_frame = background[names]
    bg_values = bg_frame.to_numpy(dtype=object)
    dtypes = bg_frame.dtypes.to_dict()
    feature_keys = [int(zlib.crc32(name.encode("utf-8"))) for name in names]
    base_risks = checked_predict_proba(predictor, X[names])

    results: list[list[Attribution]] = []
    x_values = X[names].to_numpy(dtype=object)
    for row_index in range(len(X)):
        row = x_values[row_index]
        stable_key = row_key(row)
        blocks: list[pd.DataFrame] = []
        for column, (_name, feature_key) in enumerate(zip(names, feature_keys, strict=True)):
            rng = np.random.default_rng([seed, feature_key, stable_key])
            picks = rng.integers(0, len(bg_values), size=n_samples)
            block_arr = np.repeat(row.reshape(1, -1), n_samples, axis=0)
            block_arr[:, column] = bg_values[picks, column]
            block = pd.DataFrame(block_arr, columns=names)
            for col_name, col_dtype in dtypes.items():
                block[col_name] = block[col_name].astype(col_dtype)
            blocks.append(block)
        risks = checked_predict_proba(predictor, pd.concat(blocks, ignore_index=True))
        replaced = risks.reshape(len(names), n_samples).mean(axis=1)
        results.append(sorted_attributions(names, base_risks[row_index] - replaced))
    return results
