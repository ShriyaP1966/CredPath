"""Plausibility: reject recourse that moves an applicant somewhere real applicants never are.

Two checks, both driven by policy and the bundle's ``background`` sample (real rows):

1. **Observed range**: a numeric feature may not take a value outside the min/max seen in the
   background data.
2. **kNN distance**: the distance from the candidate to its ``knn_k``-th nearest background row
   must not exceed the ``radius_percentile`` of the same distance measured for the background rows
   themselves (leave-one-out).

Features are encoded for distance without naming any: numeric by schema bounds, ordinal by rank,
binary as 0/1, categorical one-hot.

Building the model is O(n_background^2). It is an immutable object so the caller (API layer) can
cache it **per bundle hash** instead of rebuilding for every request.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from credpath.common.errors import RecourseInputError
from credpath.common.schema_models import FeatureSchema, FeatureSpec, FeatureType

# Rows of the distance matrix computed at once (memory/speed trade-off, not a policy value).
_CHUNK_ROWS = 256
# Float tolerance for the observed-range comparison.
_TOLERANCE = 1e-9
# Distances come from a sqrt of a difference of squares, so they carry ~1e-8 rounding noise.
_DISTANCE_TOLERANCE = 1e-6


def _encode(frame: pd.DataFrame, features: tuple[FeatureSpec, ...]) -> NDArray[np.float64]:
    """Encode model features to a numeric matrix for distance computation."""
    columns: list[NDArray[np.float64]] = []
    for feature in features:
        values = frame[feature.name]
        if feature.type is FeatureType.NUMERIC:
            if feature.bounds is None:
                raise RecourseInputError(f"numeric feature {feature.name!r} has no bounds")
            span = feature.bounds.max - feature.bounds.min
            scaled = (values.to_numpy(dtype=np.float64) - feature.bounds.min) / (span or 1.0)
            columns.append(scaled)
        elif feature.type is FeatureType.BINARY:
            columns.append(values.to_numpy(dtype=np.float64))
        elif feature.type is FeatureType.ORDINAL:
            categories = list(feature.categories or ())
            span = max(len(categories) - 1, 1)
            ranks = values.map({c: i for i, c in enumerate(categories)})
            if ranks.isna().any():
                raise RecourseInputError(
                    f"feature {feature.name!r}: value not in schema categories"
                )
            columns.append(ranks.to_numpy(dtype=np.float64) / span)
        else:  # categorical: one-hot
            for category in feature.categories or ():
                columns.append((values == category).to_numpy().astype(np.float64))
    if not columns:
        raise RecourseInputError("schema has no model features to encode")
    return np.column_stack(columns)


def _kth_neighbour_distance(
    queries: NDArray[np.float64], reference: NDArray[np.float64], k: int
) -> NDArray[np.float64]:
    """Distance from each query row to its k-th nearest reference row (k counts from 1).

    Uses |a-b|^2 = |a|^2 + |b|^2 - 2ab so memory is chunk x n_reference, not chunk x n x dims.
    """
    out = np.empty(len(queries), dtype=np.float64)
    reference_sq = np.einsum("ij,ij->i", reference, reference)
    for start in range(0, len(queries), _CHUNK_ROWS):
        block = queries[start : start + _CHUNK_ROWS]
        block_sq = np.einsum("ij,ij->i", block, block)
        squared = block_sq[:, None] + reference_sq[None, :] - 2.0 * (block @ reference.T)
        distances = np.sqrt(np.maximum(squared, 0.0))
        out[start : start + len(block)] = np.partition(distances, k - 1, axis=1)[:, k - 1]
    return out


@dataclass(frozen=True)
class PlausibilityModel:
    """Immutable plausibility checker for one bundle. Build with :func:`build_plausibility`."""

    features: tuple[FeatureSpec, ...]
    encoded_background: NDArray[np.float64]
    knn_k: int
    radius: float
    observed: dict[str, tuple[float, float]]

    def is_plausible(self, frame: pd.DataFrame) -> NDArray[np.bool_]:
        """Check each row of ``frame`` (model features, derived columns included).

        Returns:
            A boolean array: True where the row is inside the observed ranges and within the
            kNN radius.
        """
        if frame.empty:
            return np.zeros(0, dtype=np.bool_)
        ok = np.ones(len(frame), dtype=np.bool_)
        for name, (low, high) in self.observed.items():
            values = frame[name].to_numpy(dtype=np.float64)
            slack = _TOLERANCE * max(1.0, abs(low), abs(high))
            ok &= (values >= low - slack) & (values <= high + slack)
        distances = _kth_neighbour_distance(
            _encode(frame, self.features), self.encoded_background, self.knn_k
        )
        return ok & (distances <= self.radius + _DISTANCE_TOLERANCE)


def build_plausibility(
    background: pd.DataFrame,
    schema: FeatureSchema,
    *,
    knn_k: int,
    radius_percentile: float,
) -> PlausibilityModel:
    """Build the plausibility checker from real background rows.

    Args:
        background: Real rows with the schema's model-input columns (derived columns are added
            if missing).
        schema: The feature schema.
        knn_k: Neighbours used (policy ``plausibility.knn_k``).
        radius_percentile: Percentile of leave-one-out kNN distances used as the radius (policy
            ``plausibility.radius_percentile``).

    Returns:
        An immutable :class:`PlausibilityModel`.

    Raises:
        RecourseInputError: Missing columns, too few background rows for ``knn_k``, or values
            that are not valid for the schema.
    """
    needed = [f.name for f in schema.input_features]
    missing = [name for name in needed if name not in background.columns]
    if missing:
        raise RecourseInputError(f"background is missing columns {missing}")
    if len(background) <= knn_k:
        raise RecourseInputError(
            f"background has {len(background)} rows; need more than knn_k={knn_k}"
        )
    frame = schema.compute_derived(background)
    features = schema.model_features
    encoded = _encode(frame, features)
    # k-th nearest *other* row: the row itself is the 0th neighbour at distance 0.
    leave_one_out = _kth_neighbour_distance(encoded, encoded, knn_k + 1)
    radius = float(np.percentile(leave_one_out, radius_percentile))
    observed = {
        f.name: (float(frame[f.name].min()), float(frame[f.name].max()))
        for f in features
        if f.type is FeatureType.NUMERIC
    }
    return PlausibilityModel(features, encoded, knn_k, radius, observed)
