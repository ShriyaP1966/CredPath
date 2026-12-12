"""CredPath data contracts v0.1 (owner: Member 1, frozen at G0).

Every model here is a *contract*: producers and consumers across ``ml/``, ``xai/``, ``recourse/``,
``api/`` and the web client depend on the field names and meanings. Changing one needs a PR
approved by the producer and every consumer, a version bump and a ``contracts/CHANGELOG.md``
entry. Additive changes (new optional fields) are preferred over breaking ones.

Design rules baked into these models:

* ``extra="forbid"``: unknown fields are rejected, never silently dropped.
* Models are immutable (``frozen=True``); build a new one instead of mutating.
* No prose: user-facing text is a ``KeyedMessage`` (a locale key plus numeric/string params).
  Text lives in ``apps/web/src/locales/*.json`` only.
* Nothing here encodes a threshold, margin, feature name or other configurable value.
  Numeric ranges below are mathematical (probabilities in [0, 1], counts >= 1), not policy.
* No applicant records are stored in contract objects that get logged: use ``input_hash``.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from credpath.common.errors import ContributionsNotSupportedError, PredictorOutputError

# --------------------------------------------------------------------------------------------
# Shared building blocks
# --------------------------------------------------------------------------------------------

# Tolerance for float identities such as warranty == min(model_shift_validity, noise_validity).
_FLOAT_TOLERANCE = 1e-9


def _require_finite_scalar(value: bool | int | float | str) -> bool | int | float | str:
    """Reject NaN and +/-inf so contract payloads are always valid JSON numbers."""
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("numeric values must be finite")
    return value


def _require_safe_relative_path(value: str) -> str:
    """Reject absolute paths, drive letters, backslashes and parent-directory segments."""
    segments = value.split("/")
    if (
        value.startswith("/")
        or "\\" in value
        or ":" in value
        or any(seg in {"", ".", ".."} for seg in segments)
    ):
        raise ValueError("bundle file paths must be clean relative POSIX paths")
    return value


Scalar = Annotated[bool | int | float | str, AfterValidator(_require_finite_scalar)]
"""One applicant/feature value: bool, int, float (finite) or str (categorical)."""

Probability = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]
NonNegativeFloat = Annotated[float, Field(ge=0.0, allow_inf_nan=False)]
FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]
NonNegativeInt = Annotated[int, Field(ge=0)]
PositiveInt = Annotated[int, Field(ge=1)]

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
"""Lower-case hex SHA-256 digest."""

MessageKey = Annotated[
    str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[A-Za-z0-9_]+)+$", max_length=128)
]
"""Locale key such as ``path.step.decrease``: lower-case namespace, then dotted segments."""

FeatureName = Annotated[str, StringConstraints(min_length=1, max_length=128)]
DatasetId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$", max_length=64)]
BundleRelativePath = Annotated[
    str,
    StringConstraints(min_length=1, max_length=256),
    AfterValidator(_require_safe_relative_path),
]


class ContractModel(BaseModel):
    """Base for every contract model: strict, immutable, alias-aware."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        populate_by_name=True,
        serialize_by_alias=True,
    )


class KeyedMessage(ContractModel):
    """A translatable message: a locale ``key`` plus ``params`` (numbers/strings), never prose."""

    key: MessageKey
    params: dict[str, Scalar] = Field(default_factory=dict)


class Provenance(ContractModel):
    """Where a result came from. Required on anything cached, logged or shown as evidence."""

    model_version: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    bundle_hash: Sha256Hex
    config_hash: Sha256Hex
    created_at: AwareDatetime


# --------------------------------------------------------------------------------------------
# Predictor interface (the only thing recourse/ and xai/ may call on a model)
# --------------------------------------------------------------------------------------------


class Predictor(ABC):
    """Model-agnostic scoring interface.

    ``recourse/`` and ``xai/`` call *only* this interface, so a second model family (for example
    an ONNX neural network) can be added later without touching recourse or explanation code.

    Conventions (part of the contract):

    * ``X`` is a ``pandas.DataFrame`` with one row per applicant and one column per model input
      feature, in schema order, already pre-processed by the bundle loader.
    * ``predict_proba`` returns a 1-D ``float64`` array of length ``len(X)`` holding the
      *calibrated probability of the target's positive label* (the adverse outcome, e.g.
      default). Lower is better. Approval compares this risk with the policy threshold.
    * ``contributions`` is optional: per-feature additive contributions, shape
      ``(len(X), X.shape[1])``, same column order as ``X``. Models without it must leave the
      default in place; callers check :attr:`supports_contributions` and otherwise fall back to a
      model-agnostic explainer. ``recourse/`` never calls it.
    * Implementations must be pure with respect to ``X`` (no mutation, no hidden state changes)
      and deterministic for fixed inputs.
    """

    @abstractmethod
    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        """Return calibrated risk, shape ``(len(X),)``, values in [0, 1].

        Args:
            X: Applicants as rows, model-input features as columns.

        Returns:
            Probability of the positive (adverse) label for every row.

        Raises:
            PredictorOutputError: Raised by callers using :func:`checked_predict_proba` when the
                output violates this contract.
        """

    def contributions(self, X: pd.DataFrame) -> NDArray[np.float64]:
        """Return per-feature additive contributions, shape ``(len(X), X.shape[1])``.

        Optional. The default implementation raises.

        Raises:
            ContributionsNotSupportedError: When the model family provides no contributions.
        """
        raise ContributionsNotSupportedError(
            f"{type(self).__name__} does not provide contributions(); "
            "use a model-agnostic explainer instead"
        )

    @property
    def supports_contributions(self) -> bool:
        """True when the subclass overrides :meth:`contributions`."""
        return type(self).contributions is not Predictor.contributions


def checked_predict_proba(predictor: Predictor, X: pd.DataFrame) -> NDArray[np.float64]:
    """Call ``predictor.predict_proba`` and enforce the Predictor output contract.

    Args:
        predictor: Any Predictor implementation.
        X: Applicants as rows, model-input features as columns.

    Returns:
        A 1-D ``float64`` array of probabilities, one per row of ``X``.

    Raises:
        PredictorOutputError: If the output is not 1-D with ``len(X)`` entries, or contains
            non-finite values or values outside [0, 1].
    """
    out = np.asarray(predictor.predict_proba(X), dtype=np.float64)
    if out.shape != (len(X),):
        raise PredictorOutputError(f"predict_proba must return shape ({len(X)},), got {out.shape}")
    if not np.all(np.isfinite(out)):
        raise PredictorOutputError("predict_proba returned non-finite values")
    if out.size and (float(np.min(out)) < 0.0 or float(np.max(out)) > 1.0):
        raise PredictorOutputError("predict_proba returned values outside [0, 1]")
    return out


# --------------------------------------------------------------------------------------------
# Decision and Explanation
# --------------------------------------------------------------------------------------------


class DecisionLabel(StrEnum):
    """Outcome of an automated decision."""

    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"


class Decision(ContractModel):
    """An automated credit decision with just enough context to audit and replay it."""

    decision: DecisionLabel
    risk: Probability
    approval_threshold: Probability
    input_hash: Sha256Hex
    provenance: Provenance
    review_reason_keys: list[KeyedMessage] = Field(default_factory=list)

    @model_validator(mode="after")
    def _review_needs_reason(self) -> Self:
        if self.decision is DecisionLabel.NEEDS_REVIEW and not self.review_reason_keys:
            raise ValueError("needs_review decisions must carry at least one review reason key")
        return self


class Attribution(ContractModel):
    """One feature's contribution (SHAP value or LIME weight). ``feature`` is a schema name."""

    feature: FeatureName
    value: FiniteFloat


class Reliability(ContractModel):
    """Reliability Gate output for one decision."""

    score: Probability
    stable: bool


class Explanation(ContractModel):
    """Why a decision came out the way it did.

    ``reliability`` and ``agreement`` may be ``None`` until the Reliability Gate lands (B+16).
    ``agreement`` is the SHAP/LIME agreement statistic chosen by the producer (rank correlation
    or top-k overlap); both live in [-1, 1].
    """

    attributions: list[Attribution]
    lime_weights: list[Attribution] = Field(default_factory=list)
    base_value: FiniteFloat | None = None
    agreement: Annotated[float, Field(ge=-1.0, le=1.0, allow_inf_nan=False)] | None = None
    reliability: Reliability | None = None
    reason_keys: list[KeyedMessage] = Field(default_factory=list)


# --------------------------------------------------------------------------------------------
# Recourse and Warranty
# --------------------------------------------------------------------------------------------


class Warranty(ContractModel):
    """Recourse Warranty: how likely a path still gets approved after a model update or noise.

    ``value == min(model_shift_validity, noise_validity)``; ``[ci_low, ci_high]`` is the Wilson
    score interval and must contain ``value``.
    """

    value: Probability
    ci_low: Probability
    ci_high: Probability
    model_shift_validity: Probability
    noise_validity: Probability
    n_models: PositiveInt
    n_noise: PositiveInt

    @model_validator(mode="after")
    def _check_invariants(self) -> Self:
        expected = min(self.model_shift_validity, self.noise_validity)
        if abs(self.value - expected) > _FLOAT_TOLERANCE:
            raise ValueError("value must equal min(model_shift_validity, noise_validity)")
        if not self.ci_low <= self.value <= self.ci_high:
            raise ValueError("confidence interval must satisfy ci_low <= value <= ci_high")
        return self


class RecourseStep(ContractModel):
    """One feature change. JSON keys are ``from`` and ``to`` (``from`` is a Python keyword)."""

    feature: FeatureName
    from_value: Scalar = Field(alias="from")
    to_value: Scalar = Field(alias="to")
    lead_time_months: NonNegativeInt
    cost: NonNegativeFloat
    message: KeyedMessage | None = None

    @model_validator(mode="after")
    def _must_change(self) -> Self:
        if self.from_value == self.to_value:
            raise ValueError("a recourse step must change the value")
        return self


class RoadmapMilestone(ContractModel):
    """Steps that become achievable together, ``months`` from now. ``step_indices`` index
    into ``RecoursePath.steps``."""

    months: NonNegativeInt
    step_indices: Annotated[list[NonNegativeInt], Field(min_length=1)]
    message: KeyedMessage | None = None


class RecoursePath(ContractModel):
    """A set of feature changes that flips the decision, with cost, timing and warranty.

    ``warranty`` is ``None`` until the Warranty engine is live (B+18). ``lead_time_months`` is the
    maximum lead time over the steps (time-gated features).
    """

    steps: Annotated[list[RecourseStep], Field(min_length=1)]
    cost: NonNegativeFloat
    lead_time_months: NonNegativeInt
    predicted_risk: Probability
    warranty: Warranty | None = None
    roadmap: list[RoadmapMilestone] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        features = [step.feature for step in self.steps]
        if len(set(features)) != len(features):
            raise ValueError("a path may change each feature at most once")
        if self.lead_time_months != max(step.lead_time_months for step in self.steps):
            raise ValueError("lead_time_months must equal the maximum step lead time")
        for milestone in self.roadmap:
            if any(i >= len(self.steps) for i in milestone.step_indices):
                raise ValueError("roadmap step_indices must index into steps")
        return self


class RecourseStatus(StrEnum):
    """Outcome of the recourse search."""

    FEASIBLE = "feasible"
    LOW_WARRANTY = "low_warranty"
    NO_FEASIBLE_PATH = "no_feasible_path"


class RecourseResult(ContractModel):
    """Result of ``find_paths()``.

    * ``feasible``: at least one path meets the policy's minimum warranty (or warranty is not yet
      computed).
    * ``low_warranty``: paths exist but the best ones fall below the policy's minimum warranty.
    * ``no_feasible_path``: no path flips the decision within constraints; ``paths`` is empty.
    """

    status: RecourseStatus
    paths: list[RecoursePath] = Field(default_factory=list)
    reason_keys: list[KeyedMessage] = Field(default_factory=list)
    margin_used: NonNegativeFloat | None = None
    provenance: Provenance

    @model_validator(mode="after")
    def _status_matches_paths(self) -> Self:
        if self.status is RecourseStatus.NO_FEASIBLE_PATH:
            if self.paths:
                raise ValueError("no_feasible_path results must not contain paths")
        elif not self.paths:
            raise ValueError(f"{self.status.value} results must contain at least one path")
        return self


class DecisionResponse(ContractModel):
    """Envelope returned by ``POST /v1/decisions``; optional parts fill in as engines land."""

    decision: Decision
    explanation: Explanation | None = None
    recourse: RecourseResult | None = None


# --------------------------------------------------------------------------------------------
# Audit trail
# --------------------------------------------------------------------------------------------


class AuditEventType(StrEnum):
    """Kinds of events appended to the audit hash chain."""

    DECISION = "decision"
    RECOURSE = "recourse"
    REVIEW = "review"


class AuditRecord(ContractModel):
    """One link in the tamper-evident hash chain. Holds hashes only, never applicant data.

    ``record_hash`` is the SHA-256 of the canonical JSON (see ``credpath.common.hashing``) of this
    record *without* the ``record_hash`` field. The first record (``seq == 0``) has no
    ``prev_hash``; every later record links to the previous record's ``record_hash``.
    """

    seq: NonNegativeInt
    created_at: AwareDatetime
    event_type: AuditEventType
    input_hash: Sha256Hex
    output_hash: Sha256Hex
    provenance: Provenance
    prev_hash: Sha256Hex | None = None
    record_hash: Sha256Hex

    @model_validator(mode="after")
    def _chain_start(self) -> Self:
        if (self.seq == 0) != (self.prev_hash is None):
            raise ValueError("prev_hash must be absent exactly when seq == 0")
        return self


# --------------------------------------------------------------------------------------------
# Model bundle manifest (format described in docs/bundle-format.md)
# --------------------------------------------------------------------------------------------


class ModelType(StrEnum):
    """Model family stored in a bundle. Never pickle."""

    LIGHTGBM = "lightgbm"
    ONNX = "onnx"


class BundleManifest(ContractModel):
    """``manifest.json`` of a model bundle: file hashes plus reproducibility metadata."""

    format_version: PositiveInt
    dataset_id: DatasetId
    version: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]+$", max_length=64)]
    model_type: ModelType
    files: Annotated[dict[BundleRelativePath, Sha256Hex], Field(min_length=1)]
    library_versions: dict[str, str]
    seeds: dict[str, list[int]]
    data_hash: Sha256Hex
    git_commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{7,40}$")] | None = None
    created_at: datetime | None = None

    @model_validator(mode="after")
    def _manifest_does_not_hash_itself(self) -> Self:
        if "manifest.json" in self.files:
            raise ValueError("manifest.json cannot be listed in its own files map")
        return self


__all__ = [
    "Attribution",
    "AuditEventType",
    "AuditRecord",
    "BundleManifest",
    "ContractModel",
    "Decision",
    "DecisionLabel",
    "DecisionResponse",
    "Explanation",
    "KeyedMessage",
    "ModelType",
    "Predictor",
    "Provenance",
    "RecoursePath",
    "RecourseResult",
    "RecourseStatus",
    "RecourseStep",
    "Reliability",
    "RoadmapMilestone",
    "Scalar",
    "Warranty",
    "checked_predict_proba",
]
