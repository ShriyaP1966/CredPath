"""Typed shape of ``configs/policy.yaml``.

This module defines *which keys exist and what they may contain*, never their values: there are
deliberately **no defaults** here. Every value must be present in the YAML, so changing behaviour
never needs a code edit. ``docs/policy-keys.md`` documents the meaning of every key and a test
keeps that document in sync with these models.

Use :func:`load_policy` to read the YAML safely and :func:`policy_hash` for cache keys and
provenance.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from credpath.common.errors import ConfigError
from credpath.common.hashing import canonical_hash
from credpath.common.yaml_io import load_yaml_file

_Fraction = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]
_OpenFraction = Annotated[float, Field(gt=0.0, lt=1.0, allow_inf_nan=False)]
_NonNegative = Annotated[float, Field(ge=0.0, allow_inf_nan=False)]
_Positive = Annotated[float, Field(gt=0.0, allow_inf_nan=False)]
_PositiveInt = Annotated[int, Field(ge=1)]
_NonNegativeInt = Annotated[int, Field(ge=0)]


class _Section(BaseModel):
    """Base for policy sections: unknown keys are errors (catches typos), values are immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class DecisionPolicy(_Section):
    """How a risk score becomes approve / reject."""

    approval_threshold: _OpenFraction


class RecoursePolicy(_Section):
    """Search budget, margins and cost model for recourse (task T2/T4/T5)."""

    margin: _Fraction
    margin_step: _Positive
    margin_max: _Fraction
    max_paths: _PositiveInt
    max_changes: _PositiveInt
    beam_width: _PositiveInt
    max_step_multiples: _PositiveInt
    change_penalty: _NonNegative
    cost_cap: _Positive
    diversity_penalty: _NonNegative
    seed: _NonNegativeInt
    time_budget_seconds: _Positive


class PlausibilityPolicy(_Section):
    """Distance-to-real-data check that stops unrealistic recourse."""

    knn_k: _PositiveInt
    radius_percentile: Annotated[float, Field(gt=0.0, le=100.0, allow_inf_nan=False)]


class WarrantyPolicy(_Section):
    """Recourse Warranty targets and sampling (task T5)."""

    min_warranty: _Fraction
    n_noise: _PositiveInt
    confidence_level: _OpenFraction
    seed: _NonNegativeInt


class EnsemblePolicy(_Section):
    """Ensemble sizes used at train time (Member 3). The warranty and evaluation ensembles must
    be different models (see docs/COMMON_RULES.md, section 3)."""

    warranty_size: _PositiveInt
    evaluation_size: _PositiveInt
    stability_size: _PositiveInt


class XaiPolicy(_Section):
    """Explanation sampling (Member 3)."""

    lime_num_samples: _PositiveInt
    lime_seeds: Annotated[list[int], Field(min_length=1)]
    top_k: _PositiveInt  # features compared (SHAP vs LIME agreement) and shown as reasons


class ReliabilityPolicy(_Section):
    """Reliability Gate (Member 3)."""

    review_budget: _Fraction
    train_rows: _PositiveInt  # rows used to train the Reliability meta-model


class ApiGuardPolicy(_Section):
    """Extraction guard (Member 4): outputs are rounded so repeated queries leak less."""

    output_decimals: _NonNegativeInt


class PolicyConfig(_Section):
    """Root of ``configs/policy.yaml``."""

    decision: DecisionPolicy
    recourse: RecoursePolicy
    plausibility: PlausibilityPolicy
    warranty: WarrantyPolicy
    ensemble: EnsemblePolicy
    xai: XaiPolicy
    reliability: ReliabilityPolicy
    api_guard: ApiGuardPolicy

    @model_validator(mode="after")
    def _cross_checks(self) -> Self:
        rec = self.recourse
        if rec.margin > rec.margin_max:
            raise ValueError("recourse.margin must not exceed recourse.margin_max")
        if rec.margin_max >= self.decision.approval_threshold:
            raise ValueError(
                "recourse.margin_max must be below decision.approval_threshold "
                "(approval needs risk <= threshold - margin)"
            )
        return self


def load_policy(path: Path, *, max_bytes: int | None = None) -> PolicyConfig:
    """Read and validate ``configs/policy.yaml``.

    Args:
        path: Policy YAML file.
        max_bytes: Optional size cap (caller's configuration).

    Returns:
        The validated, immutable policy.

    Raises:
        ConfigError: Unreadable or unsafe YAML, or any validation problem (all are listed).
    """
    data = load_yaml_file(path, max_bytes=max_bytes)
    try:
        return PolicyConfig.model_validate(data)
    except ValidationError as exc:
        problems = [
            ".".join(str(part) for part in err["loc"]) + ": " + str(err["msg"])
            for err in exc.errors(include_url=False, include_input=False)
        ]
        listed = "\n".join(f"  - {p}" for p in problems)
        raise ConfigError(f"{path}: invalid policy:\n{listed}") from exc


def policy_hash(policy: PolicyConfig) -> str:
    """SHA-256 (hex) of the canonical JSON of the policy: the ``config_hash`` in provenance."""
    return canonical_hash(policy.model_dump(mode="json"))
