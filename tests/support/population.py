"""DEV / TEST ONLY: a synthetic applicant population for the sample schema (no ML imports).

The distributions and weights are test fixtures, not policy. Used to build plausibility
background data and, with ``lgbm_stub``, a small trainable model.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from credpath.common.schema_models import FeatureSchema


def make_population(n_rows: int, seed: int) -> pd.DataFrame:
    """Synthetic applicants: one row each, columns are the sample schema's input features."""
    rng = np.random.default_rng(seed)
    limit = np.round(rng.uniform(20_000, 800_000, n_rows) / 1000) * 1000
    balance = np.round(limit * rng.beta(2, 3, n_rows) / 1000) * 1000
    return pd.DataFrame(
        {
            "balance": balance,
            "limit": limit,
            "on_time_months": rng.integers(0, 37, n_rows),
            "employment": rng.choice(
                ["unemployed", "part_time", "full_time"], n_rows, p=[0.2, 0.3, 0.5]
            ),
            "education": rng.choice(["school", "college", "graduate"], n_rows),
            "has_guarantor": rng.random(n_rows) < 0.3,
        }
    )


def true_default_probability(frame: pd.DataFrame) -> NDArray[np.float64]:
    """The synthetic ground-truth risk (frame must include the derived ``utilization``)."""
    logit = (
        -2.0
        + 3.5 * frame["utilization"]
        - 0.06 * frame["on_time_months"]
        + 0.8 * (frame["employment"] == "unemployed")
        - 0.4 * (frame["employment"] == "full_time")
        - 0.7 * frame["has_guarantor"].astype(float)
        + 0.3 * (frame["education"] == "school")
    )
    return np.asarray(1.0 / (1.0 + np.exp(-logit.to_numpy(dtype=np.float64))), dtype=np.float64)


def with_derived(schema: FeatureSchema, population: pd.DataFrame) -> pd.DataFrame:
    return schema.compute_derived(population)
