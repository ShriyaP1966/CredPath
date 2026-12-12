"""GOLDEN EXAMPLE (for Member 3): one complete ML/XAI function. Follow this pattern.

``occlusion_attributions`` is a small, model-agnostic attribution method: for each feature it
replaces that feature's value with values drawn from a background sample and measures how much the
risk drops. It is *not* SHAP and is not meant to replace it; it exists to show the house style:

* **Calls the model only through ``Predictor``** (``predict_proba``), so any model family works.
* **Schema-driven**: the caller passes the feature list (taken from the schema); nothing is named
  here. Sizes and seeds are parameters the caller reads from ``configs/policy.yaml``.
* **Seeded and deterministic**: randomness comes from an explicit ``seed``; each feature gets its
  own generator derived from ``(seed, feature name)``, so one feature's result does not depend on
  which other features are requested or in what order.
* **Pure and vectorised**: no I/O, no global state, inputs are never mutated, and the model is
  called once with one big batch rather than once per sample.
* **Returns a contract type** (``Attribution``) and raises a typed error with a clear message.
"""

from __future__ import annotations

import zlib
from collections.abc import Sequence

import numpy as np
import pandas as pd

from credpath.common.errors import CredPathError
from credpath.common.models import Attribution, Predictor, checked_predict_proba


class AttributionInputError(CredPathError):
    """Raised when the inputs to an attribution function are unusable."""


def occlusion_attributions(
    predictor: Predictor,
    row: pd.DataFrame,
    background: pd.DataFrame,
    features: Sequence[str],
    *,
    n_samples: int,
    seed: int,
) -> list[Attribution]:
    """Estimate each feature's contribution to one applicant's risk by occlusion.

    For feature ``f`` the value is ``risk(row) - mean(risk(row with f replaced by background
    values))``. Positive means the applicant's actual value of ``f`` raises the risk compared with
    typical background values.

    Args:
        predictor: Model to explain (called only through ``predict_proba``).
        row: Exactly one applicant, one column per model input.
        background: Real rows to draw replacement values from (the bundle's background sample).
        features: Names to explain, taken from the schema by the caller. Must be columns of
            both ``row`` and ``background``.
        n_samples: Replacement draws per feature (from policy), at least 1.
        seed: Seed for the draws (from policy).

    Returns:
        One ``Attribution`` per requested feature, sorted by absolute value (largest first), ties
        broken by feature name so the order is deterministic.

    Raises:
        AttributionInputError: Wrong number of rows, empty background, unknown feature, repeated
            feature or ``n_samples < 1``.
    """
    if len(row) != 1:
        raise AttributionInputError(f"row must contain exactly one applicant, got {len(row)}")
    if background.empty:
        raise AttributionInputError("background must contain at least one row")
    if n_samples < 1:
        raise AttributionInputError(f"n_samples must be >= 1, got {n_samples}")
    if len(set(features)) != len(features):
        raise AttributionInputError("features must not repeat")
    missing = [f for f in features if f not in row.columns or f not in background.columns]
    if missing:
        raise AttributionInputError(f"features missing from row or background: {sorted(missing)}")
    if not features:
        return []

    base_risk = float(checked_predict_proba(predictor, row)[0])

    # One batch for all features: block i holds n_samples copies of `row` with feature i replaced.
    blocks: list[pd.DataFrame] = []
    for name in features:
        rng = np.random.default_rng([seed, zlib.crc32(name.encode("utf-8"))])
        picks = rng.integers(0, len(background), size=n_samples)
        block = pd.concat([row] * n_samples, ignore_index=True)
        block[name] = background[name].to_numpy()[picks]
        blocks.append(block)
    risks = checked_predict_proba(predictor, pd.concat(blocks, ignore_index=True))
    mean_replaced = risks.reshape(len(features), n_samples).mean(axis=1)

    result = [
        Attribution(feature=name, value=base_risk - float(mean))
        for name, mean in zip(features, mean_replaced, strict=True)
    ]
    return sorted(result, key=lambda a: (-abs(a.value), a.feature))
