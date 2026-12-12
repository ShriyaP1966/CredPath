"""Recourse Warranty: robustness of a path under an assumed noise model and model retraining.

Wording (rules, ``docs/warranty.md``): the warranty is **robustness under an assumed noise model**,
an estimate with a confidence interval. It is never a guarantee.

For a modified applicant (the applicant after applying a path):

* ``model_shift_validity`` = share of the K warranty-ensemble models (bootstrap resamples with
  hyperparameter jitter) whose calibrated risk is ``<= approval_threshold - margin``.
* ``noise_validity`` = share of N noisy copies that the **main** model approves at the same bar.
  Noise is **Gaussian, independent per feature, centred on the value**. Every numeric input feature
  that declares ``measurement_noise`` is perturbed (changed or not, mutable or not), then clipped
  to its schema bounds; derived features are recomputed from the perturbed inputs. The standard
  deviation is

  - ``absolute``: ``value`` (in the feature's own units);
  - ``relative``: ``value * |x|`` where ``x`` is the feature's current value for that applicant.
    It is a fraction of the value itself, **not** of the feature's range.

* ``warranty`` = ``min(model_shift_validity, noise_validity)`` with a Wilson score interval on the
  component that attains the minimum.

The noise draws are seeded from ``policy.warranty.seed`` and a hash of the modified applicant, so
the same applicant always gets the same warranty, whichever search found the path.
"""

from __future__ import annotations

import zlib
from collections.abc import Hashable, Mapping, Sequence
from math import sqrt
from statistics import NormalDist

import numpy as np
import pandas as pd

from credpath.common.config import PolicyConfig
from credpath.common.errors import RecourseInputError
from credpath.common.hashing import canonical_hash
from credpath.common.models import Predictor, Warranty, checked_predict_proba
from credpath.common.schema_models import FeatureSchema, FeatureSpec, FeatureType, NoiseKind


def wilson_interval(successes: int, n: int, confidence: float) -> tuple[float, float]:
    """Wilson score interval for a proportion.

    Args:
        successes: Number of successes, ``0 <= successes <= n``.
        n: Number of trials, at least 1.
        confidence: Two-sided confidence level in (0, 1), for example from
            ``policy.warranty.confidence_level``.

    Returns:
        ``(low, high)`` within [0, 1] that always contains ``successes / n``.

    Raises:
        RecourseInputError: Arguments out of range.
    """
    if n < 1 or not 0 <= successes <= n or not 0.0 < confidence < 1.0:
        raise RecourseInputError(
            f"invalid Wilson interval arguments: successes={successes}, n={n}, "
            f"confidence={confidence}"
        )
    z = NormalDist().inv_cdf(0.5 + confidence / 2.0)
    p = successes / n
    denominator = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denominator
    half = z * sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denominator
    # min/max guard against ~1e-16 rounding pushing the interval off p at the extremes
    return max(0.0, min(centre - half, p)), min(1.0, max(centre + half, p))


def noise_sigma(feature: FeatureSpec, value: float) -> float:
    """Standard deviation of the assumed Gaussian measurement noise for one feature value.

    ``absolute``: the declared value. ``relative``: the declared value times ``|value|``
    (a fraction of the value itself, not of the feature's range).

    Raises:
        RecourseInputError: The feature declares no measurement noise.
    """
    noise = feature.measurement_noise
    if noise is None:
        raise RecourseInputError(f"feature {feature.name!r} declares no measurement_noise")
    return noise.value if noise.kind is NoiseKind.ABSOLUTE else noise.value * abs(value)


def noisy_features(schema: FeatureSchema) -> tuple[FeatureSpec, ...]:
    """Input features that are numeric and declare measurement noise (all of them get noise)."""
    return tuple(
        f
        for f in schema.input_features
        if f.type is FeatureType.NUMERIC and f.measurement_noise is not None and f.bounds
    )


def _plain(value: object) -> object:
    return value.item() if isinstance(value, np.generic) else value


def _row_seed(row: Mapping[Hashable, object]) -> int:
    """Stable integer derived from the modified applicant (for seeding its noise draws)."""
    plain = {str(name): _plain(value) for name, value in row.items()}
    return zlib.crc32(canonical_hash(plain).encode("ascii"))


def compute_warranties(
    modified: pd.DataFrame,
    *,
    schema: FeatureSchema,
    predictor: Predictor,
    ensemble: Sequence[Predictor],
    policy: PolicyConfig,
    margin: float,
) -> list[Warranty]:
    """Compute the warranty of each modified applicant (one per row of ``modified``).

    Args:
        modified: One row per candidate path: the applicant's input features after applying it.
        schema: The feature schema (noise declarations, bounds, derived features).
        predictor: The main model, used for ``noise_validity``.
        ensemble: The K warranty-ensemble models, used for ``model_shift_validity``. Each must
            accept the same frame as ``predictor`` and return calibrated risk.
        policy: Supplies the approval threshold, ``warranty.n_noise``, ``warranty.seed`` and
            ``warranty.confidence_level``.
        margin: The margin defining the approval bar, risk ``<= approval_threshold - margin``,
            for both components. ``find_robust_paths`` always passes the base
            ``recourse.margin`` (not the widened search margin); see ``robust.py``.

    Returns:
        One :class:`Warranty` per row, aligned with ``modified``. Deterministic.

    Raises:
        RecourseInputError: Empty ensemble.
        PredictorOutputError: A model violated the Predictor output contract.
    """
    if not ensemble:
        raise RecourseInputError("the warranty ensemble must contain at least one model")
    paths = len(modified)
    if paths == 0:
        return []
    bar = policy.decision.approval_threshold - margin
    n_noise = policy.warranty.n_noise
    n_models = len(ensemble)
    columns = [f.name for f in schema.model_features]

    # model shift: every member scores every modified applicant in one call each
    frame = schema.compute_derived(modified)[columns]
    member_risks = np.vstack([checked_predict_proba(member, frame) for member in ensemble])
    approved_by_models = (member_risks <= bar).sum(axis=0)

    # noise: all copies of all applicants go through the main model in one batch
    noisy = noisy_features(schema)
    blocks: list[pd.DataFrame] = []
    for position in range(paths):
        row = modified.iloc[position]
        rng = np.random.default_rng([policy.warranty.seed, _row_seed(row.to_dict())])
        copies = pd.concat([modified.iloc[[position]]] * n_noise, ignore_index=True)
        for feature in noisy:
            if feature.bounds is None:  # unreachable: noisy_features() only returns bounded ones
                raise RecourseInputError(f"feature {feature.name!r} has no bounds")
            value = float(row[feature.name])
            draws = value + rng.normal(0.0, noise_sigma(feature, value), size=n_noise)
            copies[feature.name] = np.clip(draws, feature.bounds.min, feature.bounds.max)
        blocks.append(copies)
    noisy_frame = schema.compute_derived(pd.concat(blocks, ignore_index=True))[columns]
    noise_risks = checked_predict_proba(predictor, noisy_frame).reshape(paths, n_noise)
    approved_by_noise = (noise_risks <= bar).sum(axis=1)

    confidence = policy.warranty.confidence_level
    out: list[Warranty] = []
    for position in range(paths):
        k_models, k_noise = int(approved_by_models[position]), int(approved_by_noise[position])
        model_shift, noise = k_models / n_models, k_noise / n_noise
        binding = (k_models, n_models) if model_shift <= noise else (k_noise, n_noise)
        low, high = wilson_interval(binding[0], binding[1], confidence)
        out.append(
            Warranty(
                value=min(model_shift, noise),
                ci_low=low,
                ci_high=high,
                model_shift_validity=model_shift,
                noise_validity=noise,
                n_models=n_models,
                n_noise=n_noise,
            )
        )
    return out
