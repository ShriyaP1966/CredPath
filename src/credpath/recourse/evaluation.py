"""Evaluating recourse methods on one common yardstick (task T6).

``evaluate_recourse`` runs any number of methods (CredPath, the naive nearest-boundary baseline,
DiCE, ...) on the same rejected applicants and scores every proposed path with the **same**
code, so numbers are comparable:

* ``valid_after_update`` (every proposed path) and ``valid_after_update_feasible_only`` (only paths
  that satisfy every schema rule; both are always reported so neither can be picked after the
  fact): share of a **separate evaluation ensemble** (models retrained on updated
  data; never the warranty ensemble, no grading your own homework) that approves the modified
  applicant, at the lender's real approval threshold (no margin);
* effort (cost, same cost model as the search), sparsity (number of changed features),
  plausibility (same checker as the search), constraint violations (immutable/protected/derived
  changed, out of bounds, wrong direction, disallowed category), coverage and runtime;
* every estimate comes with a confidence interval and its sample size.

**Labelling.** ``data_label`` is mandatory and has no default. It is copied into the report, every
table row and the JSON, so synthetic numbers can never be mistaken for real ones. This module makes
no claim about which method is better: it reports measurements.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import pandas as pd

from credpath.common.config import PolicyConfig
from credpath.common.errors import RecourseInputError
from credpath.common.models import ContractModel, Predictor, Scalar, checked_predict_proba
from credpath.common.schema_models import Direction, FeatureSchema, FeatureType
from credpath.recourse.plausibility import PlausibilityModel
from credpath.recourse.warranty import wilson_interval

# Tolerance when comparing a changed value with a bound or the original value.
_TOLERANCE = 1e-9


@dataclass(frozen=True)
class Proposal:
    """What a method proposes for one applicant."""

    paths: list[dict[str, Scalar]]  # each path: {feature: new value}, changed features only
    error: str | None = None  # name of the exception if the method failed on this applicant


class RecourseMethod(Protocol):
    """A recourse method under evaluation."""

    name: str

    def propose(self, applicant: Mapping[str, Scalar]) -> Proposal:
        """Return up to a few paths (changed features only) for a rejected applicant."""
        ...


class Estimate(ContractModel):
    """A measured value with a confidence interval and sample size ``n``. ``value`` is ``None``
    when there is nothing to measure (``n == 0``)."""

    value: float | None
    ci_low: float | None
    ci_high: float | None
    n: int


class MethodMetrics(ContractModel):
    """All measurements for one method."""

    method: str
    data_label: str
    n_applicants: int
    n_paths: int
    n_errors: int
    coverage: Estimate
    valid_after_update: Estimate
    valid_after_update_feasible_only: Estimate
    valid_under_all_models: Estimate
    effort_median: Estimate
    sparsity_median: Estimate
    plausibility_rate: Estimate
    constraint_violation_rate: Estimate
    runtime_median_seconds: Estimate


class EvaluationReport(ContractModel):
    """The full report. ``data_label`` says what data produced it (for example SYNTHETIC)."""

    data_label: str
    confidence_level: float
    bootstrap_samples: int
    seed: int
    n_applicants: int
    evaluation_models: int
    approval_threshold: float
    methods: list[MethodMetrics]


# ---- scoring one path ---------------------------------------------------------------------------


def _as_float(value: Scalar) -> float:
    """A numeric feature value as float (strings are a data error)."""
    if isinstance(value, str):
        raise RecourseInputError(f"expected a number, got the text {value!r}")
    return float(value)


def path_cost(
    schema: FeatureSchema,
    policy: PolicyConfig,
    applicant: Mapping[str, Scalar],
    changes: Mapping[str, Scalar],
) -> float:
    """Effort of a path on the search's own scale: sum of ``cost_weight * normalised change`` plus
    ``change_penalty`` per changed feature. A feature without a cost weight contributes 0 here (it
    is reported as a violation instead)."""
    total = policy.recourse.change_penalty * len(changes)
    for name, new in changes.items():
        feature = schema.feature(name)
        weight = feature.cost_weight or 0.0
        old = applicant[name]
        if feature.type is FeatureType.NUMERIC and feature.bounds is not None:
            span = feature.bounds.max - feature.bounds.min
            total += weight * abs(_as_float(new) - _as_float(old)) / span
        elif feature.type is FeatureType.ORDINAL and feature.categories:
            cats: list[Scalar] = list(feature.categories)
            if old in cats and new in cats:
                total += weight * abs(cats.index(new) - cats.index(old)) / max(len(cats) - 1, 1)
            else:
                total += weight
        else:
            total += weight
    return total


def violations(
    schema: FeatureSchema,
    applicant: Mapping[str, Scalar],
    changes: Mapping[str, Scalar],
    max_changes: int | None = None,
) -> list[str]:
    """Constraint violations of a path (empty means feasible). Codes: ``not_actionable``,
    ``out_of_bounds``, ``wrong_direction``, ``bad_category`` and, when ``max_changes`` is given,
    ``too_many_changes`` (more features changed than ``policy.recourse.max_changes`` allows)."""
    found: list[str] = []
    if max_changes is not None and len(changes) > max_changes:
        found.append("too_many_changes")
    actionable = {f.name for f in schema.actionable_features}
    for name, new in changes.items():
        if name not in actionable:
            found.append("not_actionable")
            continue
        feature = schema.feature(name)
        old = applicant[name]
        if feature.type is FeatureType.NUMERIC and feature.bounds is not None:
            value = _as_float(new)
            if not feature.bounds.min - _TOLERANCE <= value <= feature.bounds.max + _TOLERANCE:
                found.append("out_of_bounds")
            delta = value - _as_float(old)
            if (feature.direction is Direction.INCREASE_ONLY and delta < -_TOLERANCE) or (
                feature.direction is Direction.DECREASE_ONLY and delta > _TOLERANCE
            ):
                found.append("wrong_direction")
        elif feature.type in (FeatureType.CATEGORICAL, FeatureType.ORDINAL):
            if new not in (feature.categories or ()):
                found.append("bad_category")
            elif feature.allowed_transitions is not None:
                allowed = feature.allowed_transitions.get(str(old), ())
                if new not in allowed:
                    found.append("bad_category")
    return found


@dataclass(frozen=True)
class PathScore:
    """Scores of one path."""

    valid_fraction: float
    valid_under_all: bool
    cost: float
    sparsity: int
    plausible: bool
    violated: bool


def score_path(
    applicant: Mapping[str, Scalar],
    changes: Mapping[str, Scalar],
    *,
    schema: FeatureSchema,
    policy: PolicyConfig,
    evaluation_ensemble: Sequence[Predictor],
    plausibility: PlausibilityModel,
) -> PathScore:
    """Apply ``changes`` to ``applicant`` and score the result on the common yardstick."""
    modified = {**applicant, **changes}
    columns = [f.name for f in schema.input_features]
    frame = schema.compute_derived(pd.DataFrame([modified], columns=columns))
    model_frame = frame[[f.name for f in schema.model_features]]
    threshold = policy.decision.approval_threshold
    approvals = [
        float(checked_predict_proba(member, model_frame)[0]) <= threshold
        for member in evaluation_ensemble
    ]
    return PathScore(
        valid_fraction=sum(approvals) / len(approvals),
        valid_under_all=all(approvals),
        cost=path_cost(schema, policy, applicant, changes),
        sparsity=len(changes),
        plausible=bool(plausibility.is_plausible(model_frame)[0]),
        violated=bool(violations(schema, applicant, changes, policy.recourse.max_changes)),
    )


# ---- statistics ---------------------------------------------------------------------------------


def _empty() -> Estimate:
    return Estimate(value=None, ci_low=None, ci_high=None, n=0)


def _bootstrap(
    groups: Sequence[Sequence[float]],
    statistic: Callable[[np.ndarray], float],
    *,
    level: float,
    samples: int,
    rng: np.random.Generator,
) -> Estimate:
    """Cluster bootstrap: resample applicants (groups) with replacement, so several paths of one
    applicant are not treated as independent. Percentile interval at ``level``."""
    flat = [v for group in groups for v in group]
    if not flat:
        return _empty()
    point = statistic(np.asarray(flat, dtype=np.float64))
    estimates = np.empty(samples, dtype=np.float64)
    for i in range(samples):
        picks = rng.integers(0, len(groups), len(groups))
        pooled = [v for p in picks for v in groups[p]]
        estimates[i] = statistic(np.asarray(pooled, dtype=np.float64)) if pooled else np.nan
    estimates = estimates[~np.isnan(estimates)]
    tail = (1.0 - level) / 2.0 * 100.0
    low, high = np.percentile(estimates, [tail, 100.0 - tail]) if estimates.size else (point, point)
    return Estimate(
        value=point, ci_low=min(float(low), point), ci_high=max(float(high), point), n=len(flat)
    )


def _proportion(successes: int, n: int, level: float) -> Estimate:
    if n == 0:
        return _empty()
    low, high = wilson_interval(successes, n, level)
    return Estimate(value=successes / n, ci_low=low, ci_high=high, n=n)


def _aggregate(
    name: str,
    data_label: str,
    per_applicant: list[tuple[list[PathScore], float, str | None]],
    *,
    level: float,
    samples: int,
    rng: np.random.Generator,
) -> MethodMetrics:
    with_paths = [(scores, secs) for scores, secs, _ in per_applicant if scores]
    path_groups = [scores for scores, _ in with_paths]

    def grouped(select: Callable[[PathScore], float]) -> list[list[float]]:
        return [[select(s) for s in group] for group in path_groups]

    def best(select: Callable[[PathScore], float]) -> list[list[float]]:
        """One value per applicant: that of the cheapest path."""
        return [[select(min(group, key=lambda s: s.cost))] for group in path_groups]

    mean = np.mean
    median = np.median
    return MethodMetrics(
        method=name,
        data_label=data_label,
        n_applicants=len(per_applicant),
        n_paths=sum(len(g) for g in path_groups),
        n_errors=sum(1 for _, _, error in per_applicant if error is not None),
        coverage=_proportion(len(with_paths), len(per_applicant), level),
        valid_after_update=_bootstrap(
            grouped(lambda s: s.valid_fraction), mean, level=level, samples=samples, rng=rng
        ),
        valid_after_update_feasible_only=_bootstrap(
            [[x.valid_fraction for x in group if not x.violated] for group in path_groups],
            mean,
            level=level,
            samples=samples,
            rng=rng,
        ),
        valid_under_all_models=_bootstrap(
            grouped(lambda s: float(s.valid_under_all)), mean, level=level, samples=samples, rng=rng
        ),
        effort_median=_bootstrap(
            best(lambda s: s.cost), median, level=level, samples=samples, rng=rng
        ),
        sparsity_median=_bootstrap(
            best(lambda s: float(s.sparsity)), median, level=level, samples=samples, rng=rng
        ),
        plausibility_rate=_bootstrap(
            grouped(lambda s: float(s.plausible)), mean, level=level, samples=samples, rng=rng
        ),
        constraint_violation_rate=_bootstrap(
            grouped(lambda s: float(s.violated)), mean, level=level, samples=samples, rng=rng
        ),
        runtime_median_seconds=_bootstrap(
            [[secs] for _, secs, _ in per_applicant], median, level=level, samples=samples, rng=rng
        ),
    )


# ---- the entry point ----------------------------------------------------------------------------


def evaluate_recourse(
    methods: Sequence[RecourseMethod],
    applicants: Sequence[Mapping[str, Scalar]],
    *,
    evaluation_ensemble: Sequence[Predictor],
    schema: FeatureSchema,
    policy: PolicyConfig,
    plausibility: PlausibilityModel,
    data_label: str,
    bootstrap_samples: int,
    seed: int,
) -> EvaluationReport:
    """Run every method on the same rejected applicants and measure them on one yardstick.

    Args:
        methods: The methods to compare (each proposes paths as changed values).
        applicants: Rejected applicants (input-feature values).
        evaluation_ensemble: Models retrained on updated data. **Must be different models from the
            warranty ensemble** (the caller is responsible; see ``docs/bundle-format.md``).
        schema: The feature schema.
        policy: Supplies the approval threshold, cost model and ``warranty.confidence_level`` (the
            confidence level of every interval).
        plausibility: The same plausibility checker the search uses.
        data_label: What the data is, for example ``"SYNTHETIC"``. Mandatory, never defaulted, and
            copied into every output.
        bootstrap_samples: Bootstrap resamples for confidence intervals.
        seed: Seed for the bootstrap.

    Returns:
        An :class:`EvaluationReport`. Deterministic for fixed inputs except for the measured
        runtimes.

    Raises:
        RecourseInputError: Empty ``data_label``, no applicants, no methods, or no evaluation
            models.
    """
    if not data_label.strip():
        raise RecourseInputError("data_label is required (for example 'SYNTHETIC' or 'REAL')")
    if not applicants or not methods:
        raise RecourseInputError("need at least one applicant and one method")
    if not evaluation_ensemble:
        raise RecourseInputError("the evaluation ensemble must contain at least one model")
    level = policy.warranty.confidence_level
    rng = np.random.default_rng(seed)
    metrics: list[MethodMetrics] = []
    for method in methods:
        per_applicant: list[tuple[list[PathScore], float, str | None]] = []
        for applicant in applicants:
            start = time.perf_counter()
            proposal = method.propose(applicant)
            seconds = time.perf_counter() - start
            scores = [
                score_path(
                    applicant,
                    changes,
                    schema=schema,
                    policy=policy,
                    evaluation_ensemble=evaluation_ensemble,
                    plausibility=plausibility,
                )
                for changes in proposal.paths
            ]
            per_applicant.append((scores, seconds, proposal.error))
        metrics.append(
            _aggregate(
                method.name,
                data_label,
                per_applicant,
                level=level,
                samples=bootstrap_samples,
                rng=rng,
            )
        )
    return EvaluationReport(
        data_label=data_label,
        confidence_level=level,
        bootstrap_samples=bootstrap_samples,
        seed=seed,
        n_applicants=len(applicants),
        evaluation_models=len(evaluation_ensemble),
        approval_threshold=policy.decision.approval_threshold,
        methods=metrics,
    )


def metric_rows(report: EvaluationReport) -> list[tuple[MethodMetrics, list[tuple[str, str]]]]:
    """Per method, the metric names and their formatted cells ("value [low, high] n=N").

    The single source for every rendering of the report (text table and Markdown), so a method
    can never lose its heading or a metric its row.
    """

    def cell(e: Estimate, fmt: str = "{:.2f}") -> str:
        if e.value is None or e.ci_low is None or e.ci_high is None:
            return "n/a"
        return f"{fmt.format(e.value)} [{fmt.format(e.ci_low)}, {fmt.format(e.ci_high)}] n={e.n}"

    columns: list[tuple[str, Callable[[MethodMetrics], str]]] = [
        ("coverage", lambda m: cell(m.coverage)),
        ("still valid after update", lambda m: cell(m.valid_after_update)),
        (
            "still valid, feasible paths only",
            lambda m: cell(m.valid_after_update_feasible_only),
        ),
        ("valid under all models", lambda m: cell(m.valid_under_all_models)),
        ("effort (median)", lambda m: cell(m.effort_median)),
        ("sparsity (median)", lambda m: cell(m.sparsity_median, "{:.1f}")),
        ("plausible", lambda m: cell(m.plausibility_rate)),
        ("constraint violations", lambda m: cell(m.constraint_violation_rate)),
        ("runtime s (median)", lambda m: cell(m.runtime_median_seconds, "{:.3f}")),
    ]
    return [(m, [(title, getter(m)) for title, getter in columns]) for m in report.methods]


def render_table(report: EvaluationReport) -> str:
    """Plain-text table of the report. The data label is in the title and on every row."""
    label = report.data_label
    caution = ". Not real results; do not quote" if label.strip().upper() == "SYNTHETIC" else ""
    lines = [
        f"=== {label} DATA: recourse evaluation{caution} ===",
        f"[{label}] {report.n_applicants} applicants, "
        f"{report.evaluation_models} evaluation models, "
        f"{report.confidence_level:.0%} intervals, "
        f"approval threshold {report.approval_threshold:g}",
    ]
    for m, rows in metric_rows(report):
        lines.append(f"-- [{label}] {m.method}: {m.n_paths} paths, {m.n_errors} errors")
        for title, value in rows:
            lines.append(f"   [{label}] {title:<26} {value}")
    return "\n".join(lines)
