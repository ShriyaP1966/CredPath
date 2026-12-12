"""Every message key the recourse package can emit (keys + numbers only; no prose in Python).

:data:`REGISTRY` is the single source of truth: each entry names the locale key and the exact
parameters that accompany it. ``python -m credpath.recourse.emitted_keys`` (``make keys``) writes it
to ``contracts/emitted_keys.json`` so ``make check-locales`` can compare it with the locale files,
and tests assert that nothing is emitted that is not listed here.
"""

from __future__ import annotations

from dataclasses import dataclass

# ---- path steps (one per changed feature) -----------------------------------------------------
KEY_STEP_INCREASE = "path.step.increase"  # numeric / ordinal feature goes up
KEY_STEP_DECREASE = "path.step.decrease"  # numeric / ordinal feature goes down
KEY_STEP_SET = "path.step.set"  # yes/no (binary) feature is switched on or off
KEY_STEP_CHANGE_CATEGORY = "path.step.change_category"  # categorical feature moves to a category

# ---- roadmap (steps grouped by how long they take) --------------------------------------------
KEY_ROADMAP_MILESTONE = "path.roadmap.milestone"

# ---- result status (warranty-aware search) -----------------------------------------------------
# Present as the first reason key of a result whose status is `low_warranty`, so the UI can show
# the situation clearly with numbers: the target, the best warranty reached, the margin tried.
KEY_STATUS_LOW_WARRANTY = "recourse.status.low_warranty"

# ---- result-level reasons ("why this result") --------------------------------------------------
KEY_REASON_TARGET = "recourse.reason.target"
KEY_REASON_SEARCH_STATS = "recourse.reason.search_stats"
KEY_REASON_NO_FEASIBLE_PATH = "recourse.reason.no_feasible_path"
KEY_REASON_NO_MOVES = "recourse.reason.no_moves_available"
KEY_REASON_MARGIN_WIDENED = "recourse.reason.margin_widened"

# Parameter names whose values are feature values, never scores. Output rounding must not touch
# them: a person applying a path by hand has to reproduce the decision exactly.
FEATURE_VALUE_PARAMS = frozenset({"from", "to"})


@dataclass(frozen=True)
class MessageKeySpec:
    """A key the package emits and the parameters it always carries."""

    key: str
    params: tuple[str, ...]
    meaning: str


REGISTRY: tuple[MessageKeySpec, ...] = (
    MessageKeySpec(KEY_STEP_INCREASE, ("feature", "from", "to", "months"), "raise a numeric value"),
    MessageKeySpec(KEY_STEP_DECREASE, ("feature", "from", "to", "months"), "lower a numeric value"),
    MessageKeySpec(KEY_STEP_SET, ("feature", "from", "to", "months"), "switch a yes/no feature"),
    MessageKeySpec(
        KEY_STEP_CHANGE_CATEGORY, ("feature", "from", "to", "months"), "move to another category"
    ),
    MessageKeySpec(KEY_ROADMAP_MILESTONE, ("months", "n_steps"), "steps achievable by this month"),
    MessageKeySpec(
        KEY_REASON_TARGET, ("risk", "target", "margin"), "risk to beat, including the safety margin"
    ),
    MessageKeySpec(
        KEY_REASON_SEARCH_STATS,
        ("evaluated", "implausible", "over_cost_cap"),
        "how many alternatives were tried and why others were dropped",
    ),
    MessageKeySpec(
        KEY_REASON_NO_FEASIBLE_PATH,
        ("risk", "target", "max_changes", "n_actionable"),
        "no combination of allowed changes reaches the target",
    ),
    MessageKeySpec(KEY_REASON_NO_MOVES, ("n_actionable",), "no feature has an allowed move"),
    MessageKeySpec(
        KEY_STATUS_LOW_WARRANTY,
        ("min_warranty", "best_warranty", "margin"),
        "paths exist but none reaches the warranty target; shows the best one reached",
    ),
    MessageKeySpec(
        KEY_REASON_MARGIN_WIDENED,
        ("start_margin", "margin"),
        "the safety margin was raised to reach the warranty target",
    ),
)

ALL_KEYS: tuple[str, ...] = tuple(spec.key for spec in REGISTRY)
PARAMS_BY_KEY: dict[str, tuple[str, ...]] = {spec.key: spec.params for spec in REGISTRY}
