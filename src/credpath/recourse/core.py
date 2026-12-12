"""Shared internals of the recourse search (used by ``search.py`` and ``robust.py``).

Not a public API: import ``find_paths`` / ``find_robust_paths`` instead. Holds candidate states,
batch scoring, the beam search for one margin, path selection and conversion to contract objects.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

import pandas as pd

from credpath.common.config import PolicyConfig
from credpath.common.errors import ApplicantNotRejectedError, RecourseInputError
from credpath.common.models import (
    KeyedMessage,
    Predictor,
    Provenance,
    RecoursePath,
    RecourseResult,
    RecourseStatus,
    RecourseStep,
    RoadmapMilestone,
    Scalar,
    Warranty,
    checked_predict_proba,
)
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.candidates import Candidate, generate_candidates
from credpath.recourse.keys import (
    KEY_REASON_NO_FEASIBLE_PATH,
    KEY_REASON_NO_MOVES,
    KEY_REASON_SEARCH_STATS,
    KEY_REASON_TARGET,
    KEY_ROADMAP_MILESTONE,
    KEY_STEP_CHANGE_CATEGORY,
    KEY_STEP_DECREASE,
    KEY_STEP_INCREASE,
    KEY_STEP_SET,
)
from credpath.recourse.plausibility import PlausibilityModel, build_plausibility

_STEP_KEYS = {
    "increase": KEY_STEP_INCREASE,
    "decrease": KEY_STEP_DECREASE,
    "set": KEY_STEP_SET,
    "category": KEY_STEP_CHANGE_CATEGORY,
}


@dataclass(frozen=True)
class State:
    """A set of changes (at most one per feature, kept in schema order) and its total cost."""

    changes: tuple[Candidate, ...]
    cost: float

    @property
    def features(self) -> frozenset[str]:
        return frozenset(c.feature for c in self.changes)

    @property
    def sort_key(self) -> tuple[tuple[str, str], ...]:
        """Deterministic tie-breaker."""
        return tuple((c.feature, repr(c.to_value)) for c in self.changes)


@dataclass(frozen=True)
class Scored:
    state: State
    risk: float


def evaluate_states(
    states: list[State],
    base: Mapping[str, Scalar],
    schema: FeatureSchema,
    predictor: Predictor,
    plausibility: PlausibilityModel,
) -> tuple[list[float], list[bool]]:
    """Score every state in one batch. Returns (risks, plausible flags) aligned with ``states``."""
    rows = []
    for state in states:
        row = dict(base)
        for change in state.changes:
            row[change.feature] = change.to_value
        rows.append(row)
    columns = [f.name for f in schema.input_features]
    frame = schema.compute_derived(pd.DataFrame(rows, columns=columns))
    model_frame = frame[[f.name for f in schema.model_features]]
    risks = checked_predict_proba(predictor, model_frame)
    plausible = plausibility.is_plausible(model_frame)
    return [float(r) for r in risks], [bool(p) for p in plausible]


def select_paths(
    pool: dict[frozenset[str], Scored], max_paths: int, diversity_penalty: float
) -> list[Scored]:
    """Greedy pick: cheapest first, then charge ``diversity_penalty`` per shared feature."""
    remaining = sorted(pool.values(), key=lambda s: (s.state.cost, s.risk, s.state.sort_key))
    chosen: list[Scored] = []
    while remaining and len(chosen) < max_paths:

        def adjusted(item: Scored) -> float:
            shared = sum(len(item.state.features & c.state.features) for c in chosen)
            return item.state.cost + diversity_penalty * shared

        best = min(remaining, key=lambda s: (adjusted(s), s.state.cost, s.risk, s.state.sort_key))
        chosen.append(best)
        remaining.remove(best)
    return chosen


def to_path(
    scored: Scored, change_penalty: float, warranty: Warranty | None = None
) -> RecoursePath:
    """Build the contract path. Steps are ordered by lead time (then schema order) and grouped
    into roadmap milestones, one per distinct lead time, in months."""
    ordered = sorted(scored.state.changes, key=lambda c: c.lead_time_months)  # stable sort
    steps = []
    for change in ordered:
        months = change.lead_time_months
        steps.append(
            RecourseStep(
                feature=change.feature,
                **{"from": change.from_value, "to": change.to_value},
                lead_time_months=months,
                cost=change.cost + change_penalty,
                message=KeyedMessage(
                    key=_STEP_KEYS[change.kind],
                    params={
                        "feature": change.feature,
                        "from": change.from_value,
                        "to": change.to_value,
                        "months": months,
                    },
                ),
            )
        )
    roadmap = []
    for months in sorted({step.lead_time_months for step in steps}):
        indices = [i for i, step in enumerate(steps) if step.lead_time_months == months]
        roadmap.append(
            RoadmapMilestone(
                months=months,
                step_indices=indices,
                message=KeyedMessage(
                    key=KEY_ROADMAP_MILESTONE, params={"months": months, "n_steps": len(indices)}
                ),
            )
        )
    return RecoursePath(
        steps=steps,
        cost=sum(step.cost for step in steps),
        lead_time_months=max(step.lead_time_months for step in steps),
        predicted_risk=scored.risk,
        warranty=warranty,
        roadmap=roadmap,
    )


@dataclass(frozen=True)
class Prepared:
    """Everything about one applicant that does not depend on the margin."""

    base: dict[str, Scalar]
    plausibility: PlausibilityModel
    start_risk: float
    candidates: dict[str, list[Candidate]]


@dataclass(frozen=True)
class SearchOutcome:
    """Result of the beam search at one margin."""

    margin: float
    target: float
    pool: dict[frozenset[str], Scored]
    stats: dict[str, int]


def prepare(
    applicant: Mapping[str, Scalar],
    *,
    predictor: Predictor,
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    plausibility: PlausibilityModel | None,
) -> Prepared:
    """Validate the applicant, score them, and list candidate moves.

    Raises:
        ApplicantNotRejectedError: The model already approves this applicant.
        RecourseInputError: Missing or invalid applicant values or background data.
    """
    missing = [f.name for f in schema.input_features if f.name not in applicant]
    if missing:
        raise RecourseInputError(f"applicant is missing values for {missing}")
    base: dict[str, Scalar] = {f.name: applicant[f.name] for f in schema.input_features}
    if plausibility is None:
        plausibility = build_plausibility(
            background,
            schema,
            knn_k=policy.plausibility.knn_k,
            radius_percentile=policy.plausibility.radius_percentile,
        )
    (start_risk,), _ = evaluate_states([State((), 0.0)], base, schema, predictor, plausibility)
    if start_risk <= policy.decision.approval_threshold:
        raise ApplicantNotRejectedError(
            "the model already approves this applicant; recourse applies to rejected applicants"
        )
    candidates = generate_candidates(schema, base, policy.recourse, plausibility.observed)
    return Prepared(base, plausibility, start_risk, candidates)


def run_search(
    prepared: Prepared,
    *,
    margin: float,
    predictor: Predictor,
    schema: FeatureSchema,
    policy: PolicyConfig,
    exclude: frozenset[str] = frozenset(),
) -> SearchOutcome:
    """Beam search for states that reach ``approval_threshold - margin`` and are plausible.

    ``exclude`` lists features the search may not change (used to look for genuinely different
    paths, see :func:`diversified_search`).
    """
    recourse = policy.recourse
    target = policy.decision.approval_threshold - margin
    order = {f.name: i for i, f in enumerate(schema.features)}
    stats = {"evaluated": 0, "implausible": 0, "over_cost_cap": 0, "dominated": 0}
    beam: list[State] = [State((), 0.0)]
    pool: dict[frozenset[str], Scored] = {}
    for _ in range(recourse.max_changes):
        expansions: dict[tuple[Candidate, ...], State] = {}
        for state in beam:
            for feature, options in prepared.candidates.items():
                if feature in state.features or feature in exclude:
                    continue
                for option in options:
                    cost = state.cost + option.cost + recourse.change_penalty
                    if cost > recourse.cost_cap:
                        stats["over_cost_cap"] += 1
                        continue
                    changes = tuple(
                        sorted((*state.changes, option), key=lambda c: order[c.feature])
                    )
                    expansions.setdefault(changes, State(changes, cost))
        if not expansions:
            break
        states = sorted(expansions.values(), key=lambda s: s.sort_key)
        risks, plausible = evaluate_states(
            states, prepared.base, schema, predictor, prepared.plausibility
        )
        stats["evaluated"] += len(states)

        survivors: list[Scored] = []
        for state, risk, ok in zip(states, risks, plausible, strict=True):
            if not ok:
                stats["implausible"] += 1
                continue
            scored = Scored(state, risk)
            if risk <= target:
                incumbent = pool.get(state.features)
                if incumbent is None or (state.cost, risk, state.sort_key) < (
                    incumbent.state.cost,
                    incumbent.risk,
                    incumbent.state.sort_key,
                ):
                    pool[state.features] = scored
            else:
                survivors.append(scored)
        survivors.sort(key=lambda s: (s.risk, s.state.cost, s.state.sort_key))
        beam = [s.state for s in survivors[: recourse.beam_width]]
        if not beam:
            break
    return SearchOutcome(margin=margin, target=target, pool=pool, stats=stats)


def _prefer(candidate: Scored, incumbent: Scored | None) -> bool:
    """True if ``candidate`` should replace ``incumbent`` in a pool (cheaper, then safer)."""
    if incumbent is None:
        return True
    return (candidate.state.cost, candidate.risk, candidate.state.sort_key) < (
        incumbent.state.cost,
        incumbent.risk,
        incumbent.state.sort_key,
    )


def diversified_search(
    prepared: Prepared,
    *,
    margin: float,
    predictor: Predictor,
    schema: FeatureSchema,
    policy: PolicyConfig,
) -> SearchOutcome:
    """Search, then look for genuinely different paths.

    After the normal search finds the cheapest path, the search is repeated once per feature of
    that path with that feature **forbidden**. Each repeat can only discover paths that do not use
    that feature, so the pool gains alternatives built from a different set of features instead of
    just the same changes plus extras. Skipped when ``recourse.diversity_penalty`` is 0 (diversity
    switched off by policy). Deterministic: features are visited in sorted order.
    """
    main = run_search(prepared, margin=margin, predictor=predictor, schema=schema, policy=policy)
    if policy.recourse.diversity_penalty <= 0 or not main.pool:
        return main
    lead = min(main.pool.values(), key=lambda s: (s.state.cost, s.risk, s.state.sort_key))
    pool = dict(main.pool)
    stats = dict(main.stats)
    for feature in sorted(lead.state.features):
        extra = run_search(
            prepared,
            margin=margin,
            predictor=predictor,
            schema=schema,
            policy=policy,
            exclude=frozenset({feature}),
        )
        for features, scored in extra.pool.items():
            if _prefer(scored, pool.get(features)):
                pool[features] = scored
        for name, count in extra.stats.items():
            stats[name] += count
    return SearchOutcome(margin=margin, target=main.target, pool=pool, stats=stats)


def _step_set(scored: Scored) -> frozenset[tuple[str, Scalar]]:
    return frozenset((c.feature, c.to_value) for c in scored.state.changes)


def drop_dominated(
    entries: Sequence[tuple[Scored, Warranty | None]],
) -> tuple[list[tuple[Scored, Warranty | None]], int]:
    """Remove paths that are strictly worse versions of another path.

    Path B is dominated by path A when A's steps are a strict subset of B's (same feature, same
    target value), A is no more expensive, and A's warranty is at least B's (always true when no
    warranty has been computed, because every feasible path already meets the target, so extra
    steps buy nothing measurable). A path that adds steps *and* earns a higher warranty is a real
    trade-off and is kept.

    Returns:
        ``(kept, n_dropped)``; ``kept`` preserves the input order.
    """
    kept: list[tuple[Scored, Warranty | None]] = []
    for candidate, c_warranty in entries:
        c_steps = _step_set(candidate)
        dominated = False
        for other, o_warranty in entries:
            if other is candidate:
                continue
            o_steps = _step_set(other)
            if not o_steps < c_steps or other.state.cost > candidate.state.cost:
                continue
            if (
                o_warranty is not None
                and c_warranty is not None
                and o_warranty.value < c_warranty.value
            ):
                continue
            dominated = True
            break
        if not dominated:
            kept.append((candidate, c_warranty))
    return kept, len(entries) - len(kept)


def select_by_warranty(
    entries: Sequence[tuple[Scored, Warranty]], max_paths: int, diversity_penalty: float
) -> list[tuple[Scored, Warranty]]:
    """Pick the best paths when none reaches the warranty target (``low_warranty``).

    Best warranty first. With diversity switched on (``diversity_penalty > 0``) every further pick
    first minimises the number of features shared with the paths already chosen, then prefers the
    higher warranty, then the lower cost, so the alternatives really differ. Deterministic.
    """
    ordered = sorted(entries, key=lambda e: (-e[1].value, e[0].state.cost, e[0].state.sort_key))
    if diversity_penalty <= 0 or not ordered:
        return ordered[:max_paths]
    chosen = [ordered[0]]
    remaining = ordered[1:]
    while remaining and len(chosen) < max_paths:

        def key(
            item: tuple[Scored, Warranty],
        ) -> tuple[int, float, float, tuple[tuple[str, str], ...]]:
            shared = sum(len(item[0].state.features & c[0].state.features) for c in chosen)
            return (shared, -item[1].value, item[0].state.cost, item[0].state.sort_key)

        best = min(remaining, key=key)
        chosen.append(best)
        remaining.remove(best)
    return chosen


def with_dominated(outcome: SearchOutcome, dropped: int) -> SearchOutcome:
    """A copy of ``outcome`` whose statistics record how many paths were dropped as dominated."""
    return replace(
        outcome, stats={**outcome.stats, "dominated": outcome.stats["dominated"] + dropped}
    )


def search_stats_message(outcome: SearchOutcome) -> KeyedMessage:
    """The ``recourse.reason.search_stats`` message for this search."""
    return KeyedMessage(key=KEY_REASON_SEARCH_STATS, params=dict(outcome.stats))


def target_message(prepared: Prepared, outcome: SearchOutcome) -> KeyedMessage:
    """The ``recourse.reason.target`` message: current risk, bar to beat, margin."""
    return KeyedMessage(
        key=KEY_REASON_TARGET,
        params={
            "risk": prepared.start_risk,
            "target": outcome.target,
            "margin": outcome.margin,
        },
    )


def no_path_result(
    prepared: Prepared,
    outcome: SearchOutcome,
    policy: PolicyConfig,
    provenance: Provenance,
) -> RecourseResult:
    """``no_feasible_path`` result with a reason key (no moves at all, or none reaches target)."""
    recourse = policy.recourse
    n_actionable = len(prepared.candidates)
    reason = (
        KeyedMessage(key=KEY_REASON_NO_MOVES, params={"n_actionable": n_actionable})
        if not any(prepared.candidates.values())
        else KeyedMessage(
            key=KEY_REASON_NO_FEASIBLE_PATH,
            params={
                "risk": prepared.start_risk,
                "target": outcome.target,
                "max_changes": recourse.max_changes,
                "n_actionable": n_actionable,
            },
        )
    )
    return RecourseResult(
        status=RecourseStatus.NO_FEASIBLE_PATH,
        reason_keys=[reason, search_stats_message(outcome)],
        margin_used=outcome.margin,
        provenance=provenance,
    )
