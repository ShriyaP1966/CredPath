"""Presentation-time rounding of a ``RecourseResult`` (the extraction guard, policy-driven).

``find_paths`` returns exact numbers because the Warranty and the benchmarks need them. Anything
shown to a person or sent over the API should go through :func:`round_result` with
``policy.api_guard.output_decimals`` so output is readable (``0.108`` not ``0.10800000000000001``)
and leaks less about the model.

What is rounded: scores and costs (path cost, step cost, predicted risk, margin, warranty fields,
and score-like message parameters). What is **never** rounded: feature values (a step's ``from`` /
``to`` and the ``from`` / ``to`` message parameters), because someone applying a path by hand has
to reproduce the decision exactly.
"""

from __future__ import annotations

from credpath.common.models import (
    KeyedMessage,
    RecoursePath,
    RecourseResult,
    RecourseStep,
    Scalar,
    Warranty,
)
from credpath.recourse.keys import FEATURE_VALUE_PARAMS


def _round_message(message: KeyedMessage | None, decimals: int) -> KeyedMessage | None:
    if message is None:
        return None
    params: dict[str, Scalar] = {
        name: round(value, decimals)
        if isinstance(value, float) and name not in FEATURE_VALUE_PARAMS
        else value
        for name, value in message.params.items()
    }
    return KeyedMessage(key=message.key, params=params)


def _round_warranty(warranty: Warranty | None, decimals: int) -> Warranty | None:
    if warranty is None:
        return None
    msv = round(warranty.model_shift_validity, decimals)
    nv = round(warranty.noise_validity, decimals)
    return Warranty(
        value=min(msv, nv),  # rounding is monotone, so this equals round(min(...))
        ci_low=round(warranty.ci_low, decimals),
        ci_high=round(warranty.ci_high, decimals),
        model_shift_validity=msv,
        noise_validity=nv,
        n_models=warranty.n_models,
        n_noise=warranty.n_noise,
    )


def _round_step(step: RecourseStep, decimals: int) -> RecourseStep:
    return RecourseStep(
        feature=step.feature,
        **{"from": step.from_value, "to": step.to_value},  # feature values stay exact
        lead_time_months=step.lead_time_months,
        cost=round(step.cost, decimals),
        message=_round_message(step.message, decimals),
    )


def _round_path(path: RecoursePath, decimals: int) -> RecoursePath:
    return RecoursePath(
        steps=[_round_step(step, decimals) for step in path.steps],
        cost=round(path.cost, decimals),
        lead_time_months=path.lead_time_months,
        predicted_risk=round(path.predicted_risk, decimals),
        warranty=_round_warranty(path.warranty, decimals),
        roadmap=path.roadmap,
    )


def round_result(result: RecourseResult, decimals: int) -> RecourseResult:
    """Return a copy of ``result`` with scores and costs rounded to ``decimals`` places.

    Args:
        result: An exact ``RecourseResult`` from ``find_paths``.
        decimals: Number of decimal places (policy ``api_guard.output_decimals``).

    Returns:
        A new, validated ``RecourseResult``. The input is not modified. Feature values are left
        exactly as computed.
    """
    return RecourseResult(
        status=result.status,
        paths=[_round_path(path, decimals) for path in result.paths],
        reason_keys=[
            m
            for m in (_round_message(msg, decimals) for msg in result.reason_keys)
            if m is not None
        ],
        margin_used=None if result.margin_used is None else round(result.margin_used, decimals),
        provenance=result.provenance,
    )
