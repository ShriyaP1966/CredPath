"""Every message key the XAI package can emit (keys + numbers only; no prose in Python).

``contracts/emitted_keys_xai.json`` is generated from :data:`REGISTRY`
(``python -m credpath.xai.emitted_keys``) so Member 2 can add the matching translations and
``make check-locales`` can verify them. Keys are emitted when the Reliability Gate flags an
unstable explanation.
"""

from __future__ import annotations

from dataclasses import dataclass

KEY_LOW_SEED_STABILITY = "explanation.reason.low_seed_stability"
KEY_LOW_METHOD_AGREEMENT = "explanation.reason.low_method_agreement"
KEY_LOW_ENSEMBLE_STABILITY = "explanation.reason.low_ensemble_stability"


@dataclass(frozen=True)
class ReasonKeySpec:
    """A key the package emits, the parameters it always carries and what it means."""

    key: str
    params: tuple[str, ...]
    meaning: str


REGISTRY: tuple[ReasonKeySpec, ...] = (
    ReasonKeySpec(
        KEY_LOW_SEED_STABILITY,
        ("score", "min_score"),
        "the local surrogate disagrees with itself across perturbation seeds",
    ),
    ReasonKeySpec(
        KEY_LOW_METHOD_AGREEMENT,
        ("score", "min_score"),
        "native attributions and the local surrogate rank different features highest",
    ),
    ReasonKeySpec(
        KEY_LOW_ENSEMBLE_STABILITY,
        ("score", "min_score"),
        "the top features change across the explanation-stability ensemble",
    ),
)

ALL_KEYS: tuple[str, ...] = tuple(spec.key for spec in REGISTRY)
PARAMS_BY_KEY: dict[str, tuple[str, ...]] = {spec.key: spec.params for spec in REGISTRY}
