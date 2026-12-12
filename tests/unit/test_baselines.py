"""Baselines (naive nearest-boundary, CredPath wrapper, DiCE) and the SYNTHETIC bench runner."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from credpath.common.errors import BaselineDependencyError
from credpath.recourse.baselines import CredPathRobust, DiceBaseline, NaiveNearestBoundary
from credpath.recourse.evaluation import violations
from credpath.recourse.search import find_paths
from tests.support import dev_bench_recourse
from tests.support.lgbm_stub import (
    StubWorld,
    build_evaluation_ensemble,
    model_fingerprint,
)
from tests.support.policy_tools import tweak

pytestmark = pytest.mark.slow


def common(world: StubWorld) -> dict[str, object]:
    return {
        "predictor": world.predictor,
        "schema": world.schema,
        "policy": world.policy,
        "background": world.population,
        "provenance": world.provenance,
        "plausibility": world.plausibility,
    }


# ---- naive nearest-boundary ----------------------------------------------------------------------


def test_naive_is_the_search_at_margin_zero_without_warranty_or_diversity(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    naive = NaiveNearestBoundary(**common(world))  # type: ignore[arg-type]
    boundary_policy = tweak(
        world.policy, recourse={"margin": 0.0, "margin_max": 0.0, "diversity_penalty": 0.0}
    )
    threshold = world.policy.decision.approval_threshold
    for index in world.rejected_indices()[:15]:
        applicant = world.applicant(index)
        expected = find_paths(
            applicant,  # type: ignore[arg-type]
            predictor=world.predictor,
            schema=world.schema,
            policy=boundary_policy,
            background=world.population,
            provenance=world.provenance,
            plausibility=world.plausibility,
        )
        proposal = naive.propose(applicant)  # type: ignore[arg-type]
        assert proposal.paths == [{s.feature: s.to_value for s in p.steps} for p in expected.paths]
        assert proposal.error is None
        for path in expected.paths:
            assert path.warranty is None  # no warranty filter
            assert path.predicted_risk <= threshold  # lands on the boundary, no safety margin


def test_naive_does_not_change_the_callers_policy(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    before = world.policy.model_dump_json()
    NaiveNearestBoundary(**common(world)).propose(world.applicant(world.rejected_indices()[0]))  # type: ignore[arg-type]
    assert world.policy.model_dump_json() == before


# ---- CredPath wrapper ---------------------------------------------------------------------------


def test_credpath_wrapper_returns_changed_values_and_counts_statuses(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    method = CredPathRobust(ensemble=world.ensemble, **common(world))  # type: ignore[arg-type]
    for index in world.rejected_indices()[:10]:
        proposal = method.propose(world.applicant(index))  # type: ignore[arg-type]
        for changes in proposal.paths:
            assert changes
            assert set(changes) <= {f.name for f in world.schema.actionable_features}
    assert sum(method.status_counts.values()) == 10


# ---- evaluation ensemble is a different set of models --------------------------------------------


def test_the_evaluation_ensemble_shares_no_model_with_the_warranty_ensemble(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    evaluation = build_evaluation_ensemble(world.schema, size=len(world.ensemble), seed=0)
    warranty = {model_fingerprint(m) for m in world.ensemble}
    held_out = {model_fingerprint(m) for m in evaluation}
    assert len(held_out) == len(evaluation)
    assert warranty.isdisjoint(held_out)
    assert model_fingerprint(world.predictor) not in held_out  # nor with the main model


# ---- the SYNTHETIC bench runner -----------------------------------------------------------------


DICE_TEST_STEPS = (
    100  # test-only: keeps DiCE fast; the output matched larger caps in the 8-applicant check
)
CLAIM_WORDS = ("better", "outperform", "beats", "superior", "wins", "best", "guarantee")


def test_bench_labels_everything_synthetic_and_claims_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "recourse_bench.json"
    code = dev_bench_recourse.main(
        ["--applicants", "6", "--bootstrap", "30", "--skip-dice", "--output", str(output)]
    )
    assert code == 0
    text = capsys.readouterr().out
    lines = [line for line in text.splitlines() if line.strip()]
    assert "SYNTHETIC" in lines[0]  # banner
    assert "SYNTHETIC" in lines[1]  # table title
    assert all("SYNTHETIC" in line for line in lines), "every printed line is labelled"
    for word in CLAIM_WORDS:
        assert re.search(rf"\b{word}\b", text.lower()) is None, word
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["data_label"] == "SYNTHETIC"
    assert all(m["data_label"] == "SYNTHETIC" for m in document["methods"])
    assert "SYNTHETIC" in document["warning"]
    assert any("DiCE skipped" in note for note in document["skipped"])
    assert {m["method"] for m in document["methods"]} >= {
        "CredPath (warranty-aware)",
        "naive nearest-boundary",
    }


def test_bench_default_output_says_synthetic_in_its_folder_and_its_name() -> None:
    assert "synthetic" in dev_bench_recourse.DEFAULT_OUTPUT.parts
    assert "SYNTHETIC" in dev_bench_recourse.DEFAULT_OUTPUT.name


# ---- DiCE (needs the optional `bench` extra) ----------------------------------------------------


def test_dice_reports_a_clear_error_when_not_installed(
    ensemble_world: StubWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    import builtins

    real_import = builtins.__import__

    def refuse(name: str, *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        if name == "dice_ml":
            raise ImportError("simulated: no dice_ml")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    world = ensemble_world
    with pytest.raises(BaselineDependencyError, match="bench"):
        DiceBaseline(
            predictor=world.predictor,
            schema=world.schema,
            policy=world.policy,
            background=world.population,
            method="random",
            plausibility=world.plausibility,
            limit_steps=DICE_TEST_STEPS,
        )


def test_dice_proposals_use_only_actionable_features_and_are_repeatable(
    ensemble_world: StubWorld,
) -> None:
    pytest.importorskip("dice_ml")
    world = ensemble_world
    method = DiceBaseline(
        predictor=world.predictor,
        schema=world.schema,
        policy=world.policy,
        background=world.population,
        method="random",
        plausibility=world.plausibility,
        limit_steps=DICE_TEST_STEPS,
    )
    actionable = {f.name for f in world.schema.actionable_features}
    found = 0
    for index in world.rejected_indices()[:6]:
        applicant = world.applicant(index)
        first = method.propose(applicant)  # type: ignore[arg-type]
        assert first.error is None
        for changes in first.paths:
            assert set(changes) <= actionable  # features_to_vary is respected
            found += 1
        assert first == method.propose(applicant)  # type: ignore[arg-type]  # seeded: repeatable
    assert found > 0  # DiCE produced something on this model


def test_dice_is_given_each_applicants_own_permitted_values_and_obeys_them(
    ensemble_world: StubWorld,
) -> None:
    """The baseline gets the same feasibility information as the search: per-applicant direction,
    bounds, step cap and allowed category transitions. So its proposals must not violate any of
    them (only the max-changes limit and the step grid are DiCE's own business)."""
    pytest.importorskip("dice_ml")
    world = ensemble_world
    method = DiceBaseline(
        predictor=world.predictor,
        schema=world.schema,
        policy=world.policy,
        background=world.population,
        method="random",
        plausibility=world.plausibility,
        limit_steps=DICE_TEST_STEPS,
    )
    step_cap = world.policy.recourse.max_step_multiples
    checked = 0
    for index in world.rejected_indices()[:12]:
        applicant = world.applicant(index)
        for changes in method.propose(applicant).paths:  # type: ignore[arg-type]
            assert violations(world.schema, applicant, changes) == []  # type: ignore[arg-type]
            for name, new in changes.items():
                feature = world.schema.feature(name)
                if feature.step is not None and not isinstance(new, (bool, str)):
                    old = float(applicant[name])  # type: ignore[arg-type]
                    assert abs(float(new) - old) <= step_cap * feature.step + 1e-6  # the step cap
            checked += 1
    assert checked > 0
