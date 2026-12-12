"""The recourse demo CLI and its dev harness."""

from __future__ import annotations

import json

import pytest

from credpath.common.models import RecourseResult
from credpath.recourse.demo import main, run
from tests.support import dev_demo
from tests.support.lgbm_stub import StubWorld, build_world


@pytest.fixture(scope="module")
def world() -> StubWorld:
    return build_world(seed=0)


def test_run_returns_the_result_as_json(world: StubWorld) -> None:
    index = world.rejected_indices()[0]
    text = run(
        world.applicant(index),  # type: ignore[arg-type]
        predictor=world.predictor,
        schema=world.schema,
        policy=world.policy,
        background=world.population,
        provenance=world.provenance,
    )
    parsed = RecourseResult.model_validate_json(text)
    assert parsed.paths
    assert "from" in json.loads(text)["paths"][0]["steps"][0]  # contract uses from/to keys


def test_cli_explains_that_the_bundle_loader_is_missing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--dataset", "taiwan_default", "--row", "1"]) == 2
    err = capsys.readouterr().err
    assert "bundle loader" in err
    assert "H2" in err


def test_cli_requires_its_arguments() -> None:
    with pytest.raises(SystemExit):
        main([])


def test_dev_demo_prints_paths_for_a_rejected_synthetic_applicant(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert dev_demo.main(["--nth", "0"]) == 0
    first_line, _, rest = capsys.readouterr().out.partition("\n")
    assert "applicant_index" in json.loads(first_line)
    assert RecourseResult.model_validate_json(rest).paths


def test_dev_demo_reports_when_nth_is_out_of_range(capsys: pytest.CaptureFixture[str]) -> None:
    assert dev_demo.main(["--nth", "999999"]) == 1
    assert "rejected applicants" in capsys.readouterr().out
