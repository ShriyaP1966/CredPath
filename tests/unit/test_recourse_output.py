"""Output rounding, message keys, roadmap and emitted_keys.json for recourse results."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from credpath.common.models import (
    KeyedMessage,
    Provenance,
    RecoursePath,
    RecourseResult,
    RecourseStatus,
    RecourseStep,
    Warranty,
)
from credpath.recourse import emitted_keys
from credpath.recourse import search as search_module
from credpath.recourse.keys import ALL_KEYS, FEATURE_VALUE_PARAMS, PARAMS_BY_KEY, REGISTRY
from credpath.recourse.output import round_result
from credpath.recourse.search import find_paths
from tests.support.lgbm_stub import StubWorld, build_world

REPO = Path(__file__).resolve().parents[2]
FIXED_PROVENANCE = Provenance(
    model_version="t",
    bundle_hash="a" * 64,
    config_hash="b" * 64,
    created_at=datetime(2026, 1, 1, tzinfo=UTC),
)

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def world() -> StubWorld:
    return build_world(seed=0)


def _search(world: StubWorld, index: int, **changes: object) -> RecourseResult:
    recourse = world.policy.recourse.model_copy(update=changes)
    policy = world.policy.model_copy(update={"recourse": recourse})
    return find_paths(
        world.applicant(index),  # type: ignore[arg-type]
        predictor=world.predictor,
        schema=world.schema,
        policy=policy,
        background=world.population,
        provenance=world.provenance,
        plausibility=world.plausibility,
    )


@pytest.fixture(scope="module")
def results(world: StubWorld) -> list[RecourseResult]:
    """Searches for the first 60 rejected applicants, computed once for the whole module."""
    return [_search(world, i) for i in world.rejected_indices()[:60]]


# ---- rounding ---------------------------------------------------------------------------------


def _floats_have_at_most(decimals: int, value: object) -> bool:
    return not isinstance(value, float) or round(value, decimals) == value


def test_rounding_cleans_scores_but_leaves_feature_values_exact(
    world: StubWorld, results: list[RecourseResult]
) -> None:
    decimals = world.policy.api_guard.output_decimals
    for result in results[:10]:
        rounded = round_result(result, decimals)
        assert rounded.margin_used is not None
        assert _floats_have_at_most(decimals, rounded.margin_used)
        for before, after in zip(result.paths, rounded.paths, strict=True):
            assert _floats_have_at_most(decimals, after.cost)
            assert _floats_have_at_most(decimals, after.predicted_risk)
            for step_before, step_after in zip(before.steps, after.steps, strict=True):
                assert _floats_have_at_most(decimals, step_after.cost)
                assert step_after.from_value == step_before.from_value  # values never rounded
                assert step_after.to_value == step_before.to_value
                assert step_after.message is not None
                assert step_before.message is not None
                assert step_after.message.params["to"] == step_before.message.params["to"]
        for message in rounded.reason_keys:
            for name, value in message.params.items():
                if name not in FEATURE_VALUE_PARAMS:
                    assert _floats_have_at_most(decimals, value)


def test_rounding_is_idempotent_and_does_not_mutate_the_input(world: StubWorld) -> None:
    result = _search(world, world.rejected_indices()[0])
    snapshot = result.model_dump_json()
    once = round_result(result, 2)
    assert result.model_dump_json() == snapshot
    assert round_result(once, 2) == once


def test_the_ugly_float_from_the_demo_is_gone(world: StubWorld) -> None:
    text = round_result(_search(world, world.rejected_indices()[2]), 2).model_dump_json()
    assert not re.search(r"\d\.\d{6,}", text.replace("predicted_risk", ""))


def test_rounded_result_is_still_a_valid_roundtrip(world: StubWorld) -> None:
    rounded = round_result(_search(world, world.rejected_indices()[0]), 2)
    assert RecourseResult.model_validate_json(rounded.model_dump_json()) == rounded


@given(
    msv=st.floats(0.0, 1.0),
    nv=st.floats(0.0, 1.0),
    slack=st.floats(0.0, 0.5),
    decimals=st.integers(0, 4),
)
def test_rounding_keeps_warranty_invariants(
    msv: float, nv: float, slack: float, decimals: int
) -> None:
    value = min(msv, nv)
    warranty = Warranty(
        value=value,
        ci_low=max(0.0, value - slack),
        ci_high=min(1.0, value + slack),
        model_shift_validity=msv,
        noise_validity=nv,
        n_models=20,
        n_noise=200,
    )
    step = RecourseStep.model_validate(
        {"feature": "f", "from": 1, "to": 2, "lead_time_months": 0, "cost": 0.123456}
    )
    path = RecoursePath(
        steps=[step], cost=0.123456, lead_time_months=0, predicted_risk=0.123456, warranty=warranty
    )
    result = RecourseResult(
        status=RecourseStatus.FEASIBLE,
        paths=[path],
        provenance=FIXED_PROVENANCE,
    )
    rounded = round_result(result, decimals).paths[0].warranty
    assert rounded is not None
    assert rounded.ci_low <= rounded.value <= rounded.ci_high  # model validator would raise


# ---- message keys -----------------------------------------------------------------------------


def test_every_emitted_key_is_registered_with_exactly_its_params(
    results: list[RecourseResult],
) -> None:
    seen: set[str] = set()

    def check(message: KeyedMessage | None) -> None:
        if message is None:
            return
        seen.add(message.key)
        assert message.key in ALL_KEYS
        assert set(message.params) == set(PARAMS_BY_KEY[message.key])

    for result in results[:30]:
        for message in result.reason_keys:
            check(message)
        for path in result.paths:
            for step in path.steps:
                check(step.message)
            for milestone in path.roadmap:
                check(milestone.message)
    assert {"path.step.increase", "path.step.decrease", "path.roadmap.milestone"} <= seen
    assert "recourse.reason.target" in seen


def test_yes_no_steps_use_the_set_key(results: list[RecourseResult]) -> None:
    keys_by_feature: dict[str, set[str]] = {}
    for result in results:
        for path in result.paths:
            for step in path.steps:
                assert step.message is not None
                keys_by_feature.setdefault(step.feature, set()).add(step.message.key)
    assert keys_by_feature["has_guarantor"] == {"path.step.set"}
    assert keys_by_feature["balance"] == {"path.step.decrease"}
    assert keys_by_feature["on_time_months"] == {"path.step.increase"}
    assert keys_by_feature["employment"] == {"path.step.change_category"}


def test_no_key_literal_in_recourse_source_is_missing_from_the_registry() -> None:
    pattern = re.compile(r'"((?:path|recourse)\.[a-z_]+(?:\.[a-z_]+)*)"')
    found: set[str] = set()
    for source in (REPO / "src" / "credpath" / "recourse").glob("*.py"):
        if source.name == "keys.py":
            continue
        found |= set(pattern.findall(source.read_text(encoding="utf-8")))
    assert found <= set(ALL_KEYS), found - set(ALL_KEYS)


def test_registry_has_unique_keys_matching_the_locale_key_pattern() -> None:
    assert len(set(ALL_KEYS)) == len(ALL_KEYS)
    for spec in REGISTRY:
        KeyedMessage(key=spec.key)  # the contract's key pattern


def test_emitted_keys_file_is_up_to_date() -> None:
    path = REPO / "contracts" / "emitted_keys.json"
    assert path.read_text(encoding="utf-8") == emitted_keys.render()
    assert emitted_keys.main(["--check", "--output", str(path)]) == 0
    document = json.loads(path.read_text(encoding="utf-8"))
    assert set(document["keys"]) == set(ALL_KEYS)


def test_emitted_keys_check_detects_a_stale_file(tmp_path: Path) -> None:
    stale = tmp_path / "emitted_keys.json"
    stale.write_text("{}", encoding="utf-8")
    assert emitted_keys.main(["--check", "--output", str(stale)]) == 1
    assert emitted_keys.main(["--output", str(stale)]) == 0
    assert emitted_keys.main(["--check", "--output", str(stale)]) == 0


# ---- roadmap ----------------------------------------------------------------------------------


def test_roadmap_months_match_step_lead_times(results: list[RecourseResult]) -> None:
    saw_multi_milestone = False
    for result in results[:40]:
        for path in result.paths:
            months = [m.months for m in path.roadmap]
            assert months == sorted(set(months))  # ascending, one milestone per lead time
            assert months[-1] == path.lead_time_months
            indices = [i for m in path.roadmap for i in m.step_indices]
            assert sorted(indices) == list(range(len(path.steps)))  # every step exactly once
            for milestone in path.roadmap:
                assert {path.steps[i].lead_time_months for i in milestone.step_indices} == {
                    milestone.months
                }
                assert milestone.message is not None
                assert milestone.message.params == {
                    "months": milestone.months,
                    "n_steps": len(milestone.step_indices),
                }
            leads = [s.lead_time_months for s in path.steps]
            assert leads == sorted(leads)  # steps ordered by lead time
            saw_multi_milestone |= len(path.roadmap) > 1
    assert saw_multi_milestone  # the test model produces mixed immediate and time-gated paths


# ---- result-level reasons ---------------------------------------------------------------------


def test_feasible_results_explain_the_target_and_the_search(world: StubWorld) -> None:
    result = _search(world, world.rejected_indices()[0])
    target, stats = result.reason_keys
    threshold = world.policy.decision.approval_threshold
    margin = world.policy.recourse.margin
    assert target.params["margin"] == margin
    assert target.params["target"] == pytest.approx(threshold - margin)
    assert stats.key == "recourse.reason.search_stats"
    assert all(isinstance(v, int) and v >= 0 for v in stats.params.values())
    assert stats.params["evaluated"] >= stats.params["implausible"]  # type: ignore[operator]


def test_cost_cap_drops_are_counted(world: StubWorld) -> None:
    result = _search(world, world.rejected_indices()[0], cost_cap=1e-9)
    stats = result.reason_keys[-1]
    assert stats.params["over_cost_cap"] > 0  # type: ignore[operator]


def test_no_actionable_moves_has_its_own_reason(world: StubWorld) -> None:
    import yaml

    from credpath.common.schema_loader import schema_from_mapping
    from tests.support.lgbm_stub import SAMPLE_SCHEMA

    data = yaml.safe_load(SAMPLE_SCHEMA.read_text(encoding="utf-8"))
    for feature in data["features"]:
        feature["mutability"] = "immutable"
    frozen = schema_from_mapping(data)
    index = world.rejected_indices()[0]
    result = find_paths(
        world.applicant(index),  # type: ignore[arg-type]
        predictor=world.predictor,
        schema=frozen,
        policy=world.policy,
        background=world.population,
        provenance=world.provenance,
        plausibility=world.plausibility,
    )
    assert result.status is RecourseStatus.NO_FEASIBLE_PATH
    assert result.reason_keys[0].key == "recourse.reason.no_moves_available"
    assert result.reason_keys[0].params == {"n_actionable": 0}


# ---- diversity --------------------------------------------------------------------------------


def _overlap(result: RecourseResult) -> int:
    sets = [frozenset(s.feature for s in p.steps) for p in result.paths]
    return sum(len(a & b) for i, a in enumerate(sets) for b in sets[i + 1 :])


def test_diversity_penalty_reduces_shared_features(
    world: StubWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The penalty alone must lower the total feature overlap between returned paths.

    The dominance filter also removes overlapping paths (a path that only adds features to
    another is dropped), and it can leave a penalised search with *more* surviving paths than an
    unpenalised one, which raises the summed overlap. The two effects are measured separately:
    here the filter is switched off so only the penalty differs; the filter has its own tests in
    ``test_dominance.py``.
    """
    monkeypatch.setattr(search_module, "drop_dominated", lambda entries: (list(entries), 0))
    indices = world.rejected_indices()[:40]
    without = sum(_overlap(_search(world, i, diversity_penalty=0.0)) for i in indices)
    with_penalty = sum(_overlap(_search(world, i, diversity_penalty=10.0)) for i in indices)
    assert without > 0  # the comparison is meaningful: undiversified paths do overlap
    assert with_penalty < without


def test_paths_always_differ_in_at_least_one_feature(results: list[RecourseResult]) -> None:
    for result in results[:40]:
        sets = [frozenset(s.feature for s in p.steps) for p in result.paths]
        assert len(sets) == len(set(sets))
