"""Candidate single-feature changes, generated from the schema and policy (never from code).

For every actionable feature (mutable or time-gated, not derived, role ``feature``) this lists the
moves the search may try, respecting direction, bounds, step multiples, allowed category
transitions and the range actually observed in real data. Immutable, protected, id, excluded and
derived features never appear here.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from credpath.common.config import RecoursePolicy
from credpath.common.errors import RecourseInputError
from credpath.common.models import Scalar
from credpath.common.schema_models import (
    Direction,
    FeatureSchema,
    FeatureSpec,
    FeatureType,
    Mutability,
)

# Float tolerance when comparing a computed value with a bound (a tolerance, not a policy value).
_TOLERANCE = 1e-9
# A binary feature moves between two values, so its normalised range is one whole unit.
_BINARY_RANGE = 1.0
# Significant digits kept when computing a new value, to drop float noise such as
# 0.30000000000000004 (about 4 digits below double precision; not a policy value).
_VALUE_DIGITS = 12


@dataclass(frozen=True)
class Candidate:
    """One change to one feature. ``cost`` is the weighted, normalised effort (no per-change
    penalty; the search adds ``policy.recourse.change_penalty``)."""

    feature: str
    from_value: Scalar
    to_value: Scalar
    cost: float
    lead_time_months: int
    kind: str  # "increase" | "decrease" | "set" | "category"; picks the message key


def _snap_into(value: float, low: float, high: float) -> float | None:
    """Return ``value`` if inside ``[low, high]`` (within tolerance, clamped), else ``None``."""
    if value < low - _TOLERANCE * max(1.0, abs(low)):
        return None
    if value > high + _TOLERANCE * max(1.0, abs(high)):
        return None
    return min(max(value, low), high)


def _clean(value: float) -> float:
    """Drop floating-point noise from a computed value."""
    return float(f"{value:.{_VALUE_DIGITS}g}")


def _like_original(value: float, original: Scalar) -> Scalar:
    """Keep integers integral when the applicant's value was an integer."""
    if isinstance(original, int) and not isinstance(original, bool) and float(value).is_integer():
        return int(value)
    return float(value)


def _lead_time(feature: FeatureSpec) -> int:
    return feature.lead_time_months if feature.mutability is Mutability.TIME_GATED else 0


def _numeric_candidates(
    feature: FeatureSpec,
    current: Scalar,
    policy: RecoursePolicy,
    observed: tuple[float, float] | None,
) -> list[Candidate]:
    if (
        feature.bounds is None
        or feature.step is None
        or feature.cost_weight is None
        or isinstance(current, (str, bool))
    ):
        raise RecourseInputError(f"feature {feature.name!r}: numeric value or schema is incomplete")
    low, high = feature.bounds.min, feature.bounds.max
    if observed is not None:
        low, high = max(low, observed[0]), min(high, observed[1])
    value_range = feature.bounds.max - feature.bounds.min
    direction = feature.direction or Direction.BOTH
    signs = {
        Direction.INCREASE_ONLY: (1.0,),
        Direction.DECREASE_ONLY: (-1.0,),
        Direction.BOTH: (1.0, -1.0),
    }[direction]
    out: list[Candidate] = []
    for sign in signs:
        for multiple in range(1, policy.max_step_multiples + 1):
            target = _snap_into(_clean(float(current) + sign * multiple * feature.step), low, high)
            if target is None:
                break  # further multiples only go farther out of range
            delta = abs(target - float(current))
            out.append(
                Candidate(
                    feature=feature.name,
                    from_value=current,
                    to_value=_like_original(target, current),
                    cost=feature.cost_weight * delta / value_range,
                    lead_time_months=_lead_time(feature),
                    kind="increase" if sign > 0 else "decrease",
                )
            )
    return out


def _binary_candidates(feature: FeatureSpec, current: Scalar) -> list[Candidate]:
    if feature.cost_weight is None:
        raise RecourseInputError(f"feature {feature.name!r}: actionable but has no cost_weight")
    is_on = bool(current)
    direction = feature.direction or Direction.BOTH
    if (is_on and direction is Direction.INCREASE_ONLY) or (
        not is_on and direction is Direction.DECREASE_ONLY
    ):
        return []
    flipped: Scalar = (not current) if isinstance(current, bool) else int(not is_on)
    return [
        Candidate(
            feature=feature.name,
            from_value=current,
            to_value=flipped,
            cost=feature.cost_weight * 1.0 / _BINARY_RANGE,
            lead_time_months=_lead_time(feature),
            kind="set",
        )
    ]


def _category_candidates(
    feature: FeatureSpec, current: Scalar, policy: RecoursePolicy
) -> list[Candidate]:
    categories = feature.categories or ()
    if feature.cost_weight is None or current not in categories:
        raise RecourseInputError(
            f"feature {feature.name!r}: value is not one of the schema's categories"
        )
    transitions = feature.allowed_transitions or {}
    out: list[Candidate] = []
    if str(current) in transitions:
        for target in transitions[str(current)]:
            out.append(
                Candidate(feature.name, current, target, feature.cost_weight,
                          _lead_time(feature), "category")
            )  # fmt: skip
        return out
    if feature.type is FeatureType.ORDINAL:
        index = categories.index(current)
        direction = feature.direction or Direction.BOTH
        signs = {
            Direction.INCREASE_ONLY: (1,),
            Direction.DECREASE_ONLY: (-1,),
            Direction.BOTH: (1, -1),
        }[direction]
        span = max(len(categories) - 1, 1)
        for sign in signs:
            for multiple in range(1, policy.max_step_multiples + 1):
                position = index + sign * multiple
                if not 0 <= position < len(categories):
                    break
                out.append(
                    Candidate(
                        feature.name,
                        current,
                        categories[position],
                        feature.cost_weight * multiple / span,
                        _lead_time(feature),
                        "category",
                    )
                )
    return out


def generate_candidates(
    schema: FeatureSchema,
    applicant: Mapping[str, Scalar],
    policy: RecoursePolicy,
    observed: Mapping[str, tuple[float, float]],
) -> dict[str, list[Candidate]]:
    """List every allowed single-feature change for this applicant.

    Args:
        schema: The feature schema (source of mutability, direction, bounds, steps, transitions).
        applicant: Current values of the applicant's input features.
        policy: Recourse policy (``max_step_multiples``).
        observed: Observed ``(min, max)`` per numeric feature in real data; candidate values
            outside it are dropped.

    Returns:
        Candidates per actionable feature, in schema order. Features with no allowed move map to
        an empty list. Non-actionable features are never present.

    Raises:
        RecourseInputError: A value is missing, malformed, or not a declared category.
    """
    out: dict[str, list[Candidate]] = {}
    for feature in schema.actionable_features:
        if feature.name not in applicant:
            raise RecourseInputError(f"applicant is missing a value for {feature.name!r}")
        current = applicant[feature.name]
        if isinstance(current, float) and not math.isfinite(current):
            raise RecourseInputError(f"feature {feature.name!r}: value must be finite")
        if feature.type is FeatureType.NUMERIC:
            out[feature.name] = _numeric_candidates(
                feature, current, policy, observed.get(feature.name)
            )
        elif feature.type is FeatureType.BINARY:
            out[feature.name] = _binary_candidates(feature, current)
        else:
            out[feature.name] = _category_candidates(feature, current, policy)
    return out
