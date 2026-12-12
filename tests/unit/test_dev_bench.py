"""The dev latency benchmark: it measures, reports and enforces the policy budget."""

from __future__ import annotations

import pytest

from tests.support import dev_bench
from tests.support.dev_bench import measure
from tests.support.lgbm_stub import StubWorld
from tests.support.policy_tools import tweak

pytestmark = pytest.mark.slow


def test_measure_returns_cold_and_warm_timings_and_statuses(ensemble_world: StubWorld) -> None:
    result = measure(ensemble_world, 6)
    assert len(result.cold) == len(result.warm) == 6
    assert sum(result.statuses.values()) == 6
    assert all(t > 0 for t in result.cold)
    assert max(result.warm) < min(result.cold)  # cache hits are far cheaper than searches
    assert result.plausibility_build > 0


def test_main_reports_pass_within_budget_and_fail_over_it(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert dev_bench.main(["--applicants", "4"]) == 0
    out = capsys.readouterr().out
    assert "PASS" in out
    assert "recourse.time_budget_seconds = 8 s" in out
    assert "SYNTHETIC test model" in out

    real_build = dev_bench.build_world

    def tiny_budget_world(**kwargs):  # type: ignore[no-untyped-def]
        world = real_build(**kwargs)
        return StubWorld(
            world.schema,
            tweak(world.policy, recourse={"time_budget_seconds": 1e-9}),
            world.predictor,
            world.population,
            world.provenance,
            world.plausibility,
            world.ensemble,
        )

    monkeypatch.setattr(dev_bench, "build_world", tiny_budget_world)
    assert dev_bench.main(["--applicants", "4"]) == 1
    assert "FAIL" in capsys.readouterr().out
