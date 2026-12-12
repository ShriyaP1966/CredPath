"""evaluate_recourse: exact numbers on constructed cases, labelling, honesty guards."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from numpy.typing import NDArray

from credpath.common.config import PolicyConfig, load_policy
from credpath.common.errors import RecourseInputError
from credpath.common.models import Predictor, Scalar
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.evaluation import (
    Proposal,
    evaluate_recourse,
    path_cost,
    render_table,
    score_path,
    violations,
)
from credpath.recourse.plausibility import PlausibilityModel, build_plausibility
from tests.support.population import make_population

REPO = Path(__file__).resolve().parents[2]
BOOTSTRAP = 60  # test-only value


class _Const(Predictor):
    """Constant-risk model (an evaluation-ensemble member that always says the same thing)."""

    def __init__(self, risk: float) -> None:
        self.risk = risk

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        return np.full(len(X), self.risk)


class _LimitSensitive(Predictor):
    """Rejects (risk 0.9) when the applicant's limit was raised above 100,000, else approves."""

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        return np.where(X["limit"].to_numpy(dtype=float) > 100_000, 0.9, 0.0)


class _Fixed:
    """A method that proposes the same paths for everybody (or nothing)."""

    def __init__(self, name: str, paths: list[dict[str, Scalar]]) -> None:
        self.name = name
        self._paths = paths

    def propose(self, applicant: Mapping[str, Scalar]) -> Proposal:
        return Proposal(paths=[dict(p) for p in self._paths])


@pytest.fixture(scope="module")
def schema() -> FeatureSchema:
    return load_schema(REPO / "tests" / "fixtures" / "sample.schema.yaml")


@pytest.fixture(scope="module")
def policy() -> PolicyConfig:
    return load_policy(REPO / "configs" / "policy.yaml")


@pytest.fixture(scope="module")
def population() -> pd.DataFrame:
    return make_population(300, seed=5)


@pytest.fixture(scope="module")
def plausibility(
    schema: FeatureSchema, policy: PolicyConfig, population: pd.DataFrame
) -> PlausibilityModel:
    return build_plausibility(
        population, schema, knn_k=policy.plausibility.knn_k, radius_percentile=100
    )


def applicant() -> dict[str, Scalar]:
    return {
        "balance": 20_000.0,
        "limit": 100_000.0,
        "on_time_months": 10,
        "employment": "unemployed",
        "education": "college",
        "has_guarantor": False,
    }


def run(methods, applicants, schema, policy, plausibility, ensemble, label="SYNTHETIC"):  # type: ignore[no-untyped-def]
    return evaluate_recourse(
        methods,
        applicants,
        evaluation_ensemble=ensemble,
        schema=schema,
        policy=policy,
        plausibility=plausibility,
        data_label=label,
        bootstrap_samples=BOOTSTRAP,
        seed=1,
    )


# ---- exact numbers on constructed cases ----------------------------------------------------------


def test_validity_is_the_share_of_evaluation_models_that_approve(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    threshold = policy.decision.approval_threshold
    ensemble = [_Const(threshold - 0.1)] * 3 + [_Const(threshold + 0.1)]  # 3 of 4 approve
    method = _Fixed("fixed", [{"balance": 10_000.0}])
    report = run([method], [applicant()] * 5, schema, policy, plausibility, ensemble)
    m = report.methods[0]
    assert m.valid_after_update.value == 0.75
    assert m.valid_under_all_models.value == 0.0
    assert m.coverage.value == 1.0
    assert (m.n_applicants, m.n_paths, m.n_errors) == (5, 5, 0)
    assert m.sparsity_median.value == 1.0
    assert m.constraint_violation_rate.value == 0.0


def test_a_boundary_exactly_at_the_threshold_counts_as_approved(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    at = _Const(policy.decision.approval_threshold)
    report = run(
        [_Fixed("f", [{"balance": 10_000.0}])], [applicant()], schema, policy, plausibility, [at]
    )
    assert report.methods[0].valid_after_update.value == 1.0


def test_coverage_and_empty_methods(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    ensemble = [_Const(0.0)]
    nothing = _Fixed("nothing", [])
    report = run([nothing], [applicant()] * 4, schema, policy, plausibility, ensemble)
    m = report.methods[0]
    assert m.coverage.value == 0.0
    assert m.n_paths == 0
    assert m.valid_after_update.value is None  # nothing to measure: no invented number
    assert m.valid_after_update.n == 0
    assert m.coverage.ci_low == 0.0
    assert m.coverage.ci_high is not None
    assert m.coverage.ci_high > 0.0  # Wilson, not zero width


def test_intervals_contain_their_estimates_and_runs_repeat(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    ensemble = [_Const(0.0), _Const(1.0)]
    method = _Fixed("m", [{"balance": 10_000.0}, {"balance": 5_000.0, "has_guarantor": True}])
    first = run([method], [applicant()] * 6, schema, policy, plausibility, ensemble)
    second = run([method], [applicant()] * 6, schema, policy, plausibility, ensemble)
    metrics = first.methods[0]
    for name in (
        "coverage",
        "valid_after_update",
        "valid_under_all_models",
        "effort_median",
        "sparsity_median",
        "plausibility_rate",
        "constraint_violation_rate",
    ):
        e = getattr(metrics, name)
        assert e.ci_low is not None
        assert e.value is not None
        assert e.ci_high is not None
        assert e.ci_low <= e.value <= e.ci_high, name
    # deterministic apart from measured runtimes
    again = second.methods[0]
    for name in ("coverage", "valid_after_update", "effort_median", "sparsity_median"):
        assert getattr(metrics, name) == getattr(again, name)


# ---- cost and constraints -----------------------------------------------------------------------


def test_path_cost_uses_the_search_cost_model(schema: FeatureSchema, policy: PolicyConfig) -> None:
    a = applicant()
    cost = path_cost(schema, policy, a, {"balance": 10_000.0, "has_guarantor": True})
    balance = schema.feature("balance")
    guarantor = schema.feature("has_guarantor")
    assert balance.cost_weight is not None
    assert guarantor.cost_weight is not None
    expected = (
        balance.cost_weight * 10_000 / 1_000_000
        + guarantor.cost_weight
        + 2 * policy.recourse.change_penalty
    )
    assert cost == pytest.approx(expected)


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"balance": 10_000.0}, []),
        ({"limit": 50_000.0}, ["not_actionable"]),  # immutable
        ({"age_years": 40}, ["not_actionable"]),  # protected (absent from inputs but still flagged)
        ({"utilization": 0.1}, ["not_actionable"]),  # derived
        ({"balance": 25_000.0}, ["wrong_direction"]),  # decrease_only raised
        ({"balance": -5.0}, ["out_of_bounds"]),
        ({"on_time_months": 5}, ["wrong_direction"]),  # increase_only lowered
        ({"on_time_months": 99}, ["out_of_bounds"]),
        ({"employment": "astronaut"}, ["bad_category"]),
        ({"employment": "full_time"}, ["bad_category"]),  # unemployed -> full_time not a transition
        ({"employment": "part_time"}, []),
    ],
)
def test_constraint_violations(
    schema: FeatureSchema, changes: dict[str, Scalar], expected: list[str]
) -> None:
    a = applicant()
    a["age_years"] = 30
    a["utilization"] = 0.2
    assert violations(schema, a, changes) == expected


def test_score_path_flags_violation_and_implausibility(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    ensemble = [_Const(0.0)]
    fine = score_path(
        applicant(), {"balance": 10_000.0}, schema=schema, policy=policy,
        evaluation_ensemble=ensemble, plausibility=plausibility,
    )  # fmt: skip
    assert fine.violated is False
    assert fine.sparsity == 1
    bad = score_path(
        applicant(), {"limit": 5_000_000.0}, schema=schema, policy=policy,
        evaluation_ensemble=ensemble, plausibility=plausibility,
    )  # fmt: skip
    assert bad.violated is True
    assert bad.plausible is False  # outside the observed range of the background


# ---- labelling and honesty guards ---------------------------------------------------------------


def test_a_data_label_is_mandatory(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    for label in ("", "   "):
        with pytest.raises(RecourseInputError, match="data_label"):
            run(
                [_Fixed("m", [])], [applicant()], schema, policy, plausibility, [_Const(0.0)], label
            )


@pytest.mark.parametrize("bad", ["no_applicants", "no_methods", "no_models"])
def test_other_input_errors(
    bad: str, schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    methods = [] if bad == "no_methods" else [_Fixed("m", [])]
    applicants = [] if bad == "no_applicants" else [applicant()]
    ensemble = [] if bad == "no_models" else [_Const(0.0)]
    with pytest.raises(RecourseInputError):
        run(methods, applicants, schema, policy, plausibility, ensemble)


def test_synthetic_label_is_on_the_report_every_table_row_and_the_json(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    report = run(
        [_Fixed("a", [{"balance": 10_000.0}]), _Fixed("b", [])],
        [applicant()] * 3,
        schema,
        policy,
        plausibility,
        [_Const(0.0)],
    )
    assert report.data_label == "SYNTHETIC"
    assert all(m.data_label == "SYNTHETIC" for m in report.methods)
    table = render_table(report)
    lines = table.splitlines()
    assert "SYNTHETIC" in lines[0]
    assert "do not quote" in lines[0]
    assert all("[SYNTHETIC]" in line for line in lines[2:]), "every table line carries the label"
    assert json.loads(report.model_dump_json())["data_label"] == "SYNTHETIC"


def test_the_table_makes_no_superiority_claims(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    report = run(
        [_Fixed("a", [{"balance": 10_000.0}])],
        [applicant()],
        schema,
        policy,
        plausibility,
        [_Const(0.0)],
    )
    table = render_table(report).lower()
    for claim in ("better", "outperform", "beats", "superior", "wins", "best", "guarantee"):
        assert re.search(rf"\b{claim}\b", table) is None, claim


def test_a_real_label_does_not_carry_the_synthetic_caution(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    report = run(
        [_Fixed("a", [{"balance": 10_000.0}])], [applicant()], schema, policy, plausibility,
        [_Const(0.0)], label="REAL",
    )  # fmt: skip
    assert "do not quote" not in render_table(report)
    assert "REAL DATA" in render_table(report)


def test_validity_among_feasible_paths_is_reported_separately_from_validity_of_all_paths(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    """One path is fine (valid); the other changes an immutable feature (violation, not valid)."""
    method = _Fixed("m", [{"balance": 10_000.0}, {"limit": 500_000.0}])
    report = run([method], [applicant()] * 4, schema, policy, plausibility, [_LimitSensitive()])
    m = report.methods[0]
    assert m.constraint_violation_rate.value == 0.5
    assert m.valid_after_update.value == 0.5  # half of all proposed paths survive the update
    assert m.valid_after_update_feasible_only.value == 1.0  # every rule-abiding path does
    assert m.valid_after_update_feasible_only.n == 4  # only the 4 feasible paths are counted
    table = render_table(report)
    assert "feasible paths only" in table


def test_feasible_only_validity_is_empty_when_every_path_breaks_a_rule(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    method = _Fixed("m", [{"limit": 500_000.0}])
    m = run([method], [applicant()] * 3, schema, policy, plausibility, [_LimitSensitive()]).methods[
        0
    ]
    assert m.valid_after_update_feasible_only.value is None
    assert m.valid_after_update_feasible_only.n == 0


def test_too_many_changes_is_a_violation_only_when_a_limit_is_given(
    schema: FeatureSchema, policy: PolicyConfig
) -> None:
    a = applicant()
    changes: dict[str, Scalar] = {"balance": 10_000.0, "on_time_months": 12, "has_guarantor": True}
    assert violations(schema, a, changes) == []  # no limit given: not checked
    assert violations(schema, a, changes, max_changes=3) == []
    assert violations(schema, a, changes, max_changes=2) == ["too_many_changes"]


def test_score_path_applies_the_policy_change_limit(
    schema: FeatureSchema, policy: PolicyConfig, plausibility: PlausibilityModel
) -> None:
    limit = policy.recourse.max_changes
    too_many = {
        "balance": 10_000.0,
        "on_time_months": 12,
        "has_guarantor": True,
        "employment": "part_time",
    }
    assert len(too_many) > limit
    scored = score_path(
        applicant(), too_many, schema=schema, policy=policy,
        evaluation_ensemble=[_Const(0.0)], plausibility=plausibility,
    )  # fmt: skip
    assert scored.violated is True
