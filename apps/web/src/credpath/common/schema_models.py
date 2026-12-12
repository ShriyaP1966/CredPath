"""Typed objects for a feature schema (Python view of ``configs/schemas/<dataset>.schema.yaml``).

Build these with :func:`credpath.common.schema_loader.load_schema`, which first validates the YAML
against ``contracts/feature_schema.json``. The checks here are the ones JSON Schema cannot express
(cross-feature references, ``min <= max``, formula safety, derived-feature ordering).

Recourse, xai and the API iterate over these objects instead of naming features in code.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated, Self

import pandas as pd
from pydantic import Field, PrivateAttr, model_validator

from credpath.common.errors import FormulaError, FormulaEvaluationError
from credpath.common.models import ContractModel, FiniteFloat, NonNegativeFloat, NonNegativeInt
from credpath.common.safe_expr import SafeFormula, compile_formula

# Feature names become Python/formula identifiers, DataFrame columns and API field names.
_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")

Category = str | int


class FeatureType(StrEnum):
    NUMERIC = "numeric"
    CATEGORICAL = "categorical"
    ORDINAL = "ordinal"
    BINARY = "binary"


class FeatureRole(StrEnum):
    FEATURE = "feature"
    PROTECTED = "protected"
    ID = "id"
    EXCLUDED = "excluded"


class Mutability(StrEnum):
    IMMUTABLE = "immutable"
    MUTABLE = "mutable"
    TIME_GATED = "time_gated"


class Direction(StrEnum):
    INCREASE_ONLY = "increase_only"
    DECREASE_ONLY = "decrease_only"
    BOTH = "both"


class NoiseKind(StrEnum):
    RELATIVE = "relative"
    ABSOLUTE = "absolute"


class Bounds(ContractModel):
    min: FiniteFloat
    max: FiniteFloat


class MeasurementNoise(ContractModel):
    kind: NoiseKind
    value: NonNegativeFloat


class DerivedSpec(ContractModel):
    formula: str
    inputs: tuple[str, ...]


class TargetSpec(ContractModel):
    column: str
    positive_label: str | int | bool


class FeatureSpec(ContractModel):
    """One column of the dataset and everything the engines may do with it."""

    name: str
    label_key: str
    type: FeatureType
    role: FeatureRole
    mutability: Mutability
    direction: Direction | None = None
    bounds: Bounds | None = None
    step: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None
    cost_weight: NonNegativeFloat | None = None
    lead_time_months: NonNegativeInt = 0
    measurement_noise: MeasurementNoise | None = None
    categories: tuple[Category, ...] | None = None
    allowed_transitions: dict[str, tuple[Category, ...]] | None = None
    derived: DerivedSpec | None = None

    @property
    def is_derived(self) -> bool:
        """True when the value is computed from other features (never searched or supplied)."""
        return self.derived is not None

    @property
    def is_actionable(self) -> bool:
        """True when recourse may change this feature."""
        return (
            self.role is FeatureRole.FEATURE
            and not self.is_derived
            and self.mutability is not Mutability.IMMUTABLE
        )


def _derived_order(features: tuple[FeatureSpec, ...]) -> tuple[list[str], list[str]]:
    """Return ``(order, cyclic)``: derived names in evaluation order, and any in a cycle."""
    derived = {f.name: f for f in features if f.derived is not None}
    remaining = {
        name: {i for i in spec.derived.inputs if i in derived}
        for name, spec in derived.items()
        if spec.derived
    }
    order: list[str] = []
    while remaining:
        ready = sorted(name for name, deps in remaining.items() if not deps - set(order))
        if not ready:
            return order, sorted(remaining)
        for name in ready:
            order.append(name)
            del remaining[name]
    return order, []


def find_problems(target: TargetSpec, features: tuple[FeatureSpec, ...]) -> list[str]:
    """Return every cross-feature problem in a schema (empty list means valid)."""
    problems: list[str] = []
    names = [f.name for f in features]
    by_name = {f.name: f for f in features}

    for name in sorted({n for n in names if names.count(n) > 1}):
        problems.append(f"feature name {name!r} is used more than once")
    for name in names:
        if not _IDENTIFIER.match(name):
            problems.append(
                f"feature name {name!r} must start with a letter and contain only letters, "
                "digits and underscores (it is used as a column, API field and formula name)"
            )
    if target.column in by_name:
        problems.append(f"target column {target.column!r} must not also be listed as a feature")
    if not any(f.role is FeatureRole.FEATURE for f in features):
        problems.append("at least one feature with role 'feature' is required")

    for f in features:
        where = f"feature {f.name!r}"
        if f.bounds is not None and f.bounds.min > f.bounds.max:
            problems.append(f"{where}: bounds.min must not exceed bounds.max")
        if (
            f.is_actionable
            and f.type is FeatureType.NUMERIC
            and f.bounds is not None
            and f.step is not None
            and f.step > f.bounds.max - f.bounds.min
        ):
            problems.append(f"{where}: step is larger than the whole bounds range")
        if f.categories is not None and f.type in (FeatureType.NUMERIC, FeatureType.BINARY):
            problems.append(f"{where}: categories only apply to categorical/ordinal features")
        if f.allowed_transitions is not None:
            if f.type not in (FeatureType.CATEGORICAL, FeatureType.ORDINAL):
                problems.append(f"{where}: allowed_transitions only apply to categorical/ordinal")
            elif f.categories is not None:
                allowed = {str(c) for c in f.categories}
                for source, targets in f.allowed_transitions.items():
                    unknown = ({source} | {str(t) for t in targets}) - allowed
                    if unknown:
                        problems.append(
                            f"{where}: allowed_transitions mention unknown categories "
                            f"{sorted(unknown)}"
                        )
        if f.derived is not None:
            if f.type is not FeatureType.NUMERIC:
                problems.append(f"{where}: a derived feature must be numeric")
            for source in f.derived.inputs:
                if source == f.name:
                    problems.append(f"{where}: derived formula refers to itself")
                elif source not in by_name:
                    problems.append(f"{where}: derived input {source!r} is not a feature")
                elif by_name[source].role is not FeatureRole.FEATURE:
                    problems.append(
                        f"{where}: derived input {source!r} is not a model feature "
                        f"(role {by_name[source].role.value!r})"
                    )
            try:
                compile_formula(f.derived.formula, f.derived.inputs)
            except FormulaError as exc:
                problems.append(f"{where}: {exc}")

    _, cyclic = _derived_order(features)
    if cyclic:
        problems.append(f"derived features depend on each other in a cycle: {cyclic}")
    return problems


class FeatureSchema(ContractModel):
    """A validated dataset schema with convenient, order-preserving views."""

    dataset_id: str
    target: TargetSpec
    features: tuple[FeatureSpec, ...]

    _compiled: dict[str, SafeFormula] = PrivateAttr(default_factory=dict)
    _derived_names: tuple[str, ...] = PrivateAttr(default=())

    @model_validator(mode="after")
    def _cross_checks(self) -> Self:
        problems = find_problems(self.target, self.features)
        if problems:
            raise ValueError("\n".join(problems))
        return self

    def model_post_init(self, __context: object) -> None:
        order, _ = _derived_order(self.features)
        self._derived_names = tuple(order)
        for f in self.features:
            if f.derived is not None:
                try:
                    self._compiled[f.name] = compile_formula(f.derived.formula, f.derived.inputs)
                except FormulaError:
                    # pydantic runs this hook before the "after" validator; an unsafe formula is
                    # reported there (with every other problem), so just skip it here.
                    continue

    # ---- views -------------------------------------------------------------------------------
    def feature(self, name: str) -> FeatureSpec:
        """Return the feature called ``name``.

        Raises:
            KeyError: If there is no such feature.
        """
        for f in self.features:
            if f.name == name:
                return f
        raise KeyError(name)

    @property
    def model_features(self) -> tuple[FeatureSpec, ...]:
        """Columns the model sees, in schema order (includes derived features)."""
        return tuple(f for f in self.features if f.role is FeatureRole.FEATURE)

    @property
    def input_features(self) -> tuple[FeatureSpec, ...]:
        """Model features an applicant must supply (not derived)."""
        return tuple(f for f in self.model_features if not f.is_derived)

    @property
    def derived_features(self) -> tuple[FeatureSpec, ...]:
        """Derived features in a valid evaluation order (inputs before dependents)."""
        return tuple(self.feature(name) for name in self._derived_names)

    @property
    def actionable_features(self) -> tuple[FeatureSpec, ...]:
        """Features recourse may change (mutable or time-gated, not derived)."""
        return tuple(f for f in self.features if f.is_actionable)

    @property
    def protected_features(self) -> tuple[FeatureSpec, ...]:
        """Protected attributes: excluded from model inputs, used only in audits."""
        return tuple(f for f in self.features if f.role is FeatureRole.PROTECTED)

    def compute_derived(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Return a copy of ``frame`` with every derived column (re)computed from its inputs.

        Call this after any change to input features so derived values stay consistent.

        Raises:
            FormulaEvaluationError: A needed input column is missing, or a formula fails.
        """
        out = frame.copy()
        for name in self._derived_names:
            try:
                out[name] = self._compiled[name].evaluate_frame(out)
            except FormulaEvaluationError as exc:
                raise FormulaEvaluationError(f"derived feature {name!r}: {exc}") from exc
        return out
