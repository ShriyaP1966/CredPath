"""Benchmark wiring (SYNTHETIC data only): entry point, report, metrics section, templates."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from credpath.common.errors import RecourseInputError
from credpath.recourse import benchmark
from credpath.recourse.benchmark import (
    BenchmarkSettings,
    ComparisonResult,
    render_markdown,
    run_comparison,
    to_metrics_section,
)
from credpath.recourse.demo import BundleNotAvailableError
from credpath.recourse.evaluation import metric_rows
from credpath.recourse.service import RecourseAssets
from tests.support.lgbm_stub import StubWorld, build_evaluation_ensemble

pytestmark = pytest.mark.slow

REPO = Path(__file__).resolve().parents[2]
CLAIM_WORDS = ("better", "outperform", "beats", "superior", "wins", "best", "guarantee")
SETTINGS = BenchmarkSettings(
    bootstrap_samples=30, seed=1, dice_method="random", dice_limit_steps=100, include_dice=False
)


@pytest.fixture(scope="module")
def result(ensemble_world: StubWorld) -> ComparisonResult:
    world = ensemble_world
    assets = RecourseAssets(
        schema=world.schema,
        policy=world.policy,
        predictor=world.predictor,
        ensemble=world.ensemble,
        background=world.population,
        provenance=world.provenance,
    )
    evaluation = build_evaluation_ensemble(world.schema, size=len(world.ensemble), seed=0)
    applicants = [world.applicant(i) for i in world.rejected_indices()[:8]]
    return run_comparison(
        assets,
        evaluation,
        applicants,  # type: ignore[arg-type]
        data_label="SYNTHETIC",
        settings=SETTINGS,
        ensembles_checked_disjoint=True,
    )


def test_run_comparison_requires_the_disjointness_to_be_confirmed(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    assets = RecourseAssets(
        schema=world.schema,
        policy=world.policy,
        predictor=world.predictor,
        ensemble=world.ensemble,
        background=world.population,
        provenance=world.provenance,
    )
    with pytest.raises(RecourseInputError, match="share no model"):
        run_comparison(
            assets,
            world.ensemble,  # deliberately the SAME ensemble: grading your own homework
            [world.applicant(world.rejected_indices()[0])],  # type: ignore[arg-type]
            data_label="SYNTHETIC",
            settings=SETTINGS,
            ensembles_checked_disjoint=False,
        )


def test_the_result_carries_the_label_methods_and_statuses(result: ComparisonResult) -> None:
    assert result.report.data_label == "SYNTHETIC"
    assert [m.method for m in result.report.methods] == [
        "CredPath (warranty-aware)",
        "naive nearest-boundary",
    ]
    assert sum(result.credpath_statuses.values()) == 8
    assert any("DiCE skipped" in note for note in result.skipped)


def test_the_markdown_report_is_labelled_complete_and_claims_nothing(
    result: ComparisonResult,
) -> None:
    text = render_markdown(result)
    assert text.startswith("# Recourse benchmark: SYNTHETIC data")
    assert "Not real results; do not quote or use in pitch material" in text
    for heading in ("## Setup", "## Metrics", "## Reading this result", "## Caveats"):
        assert heading in text
    metric_lines = [line for line in text.splitlines() if line.startswith("| [")]
    assert metric_lines
    assert all("SYNTHETIC" in line for line in metric_lines)
    assert "TODO(lead)" in text  # an unwritten interpretation stays visibly unwritten
    assert "robustness under an assumed noise model" in text
    for word in CLAIM_WORDS:
        body = text.split("<!--", 1)[0] if "Never write" in text else text
        visible = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
        assert re.search(rf"\b{word}\b", visible.lower()) is None, word


def test_a_written_paragraph_replaces_the_template(result: ComparisonResult) -> None:
    text = render_markdown(result, paragraph="PARAGRAPH-WRITTEN-BY-A-HUMAN")
    assert "PARAGRAPH-WRITTEN-BY-A-HUMAN" in text
    assert "TODO(lead)" not in text


def test_a_real_label_drops_the_synthetic_banner(result: ComparisonResult) -> None:
    relabelled = ComparisonResult(
        result.report.model_copy(update={"data_label": "REAL"}),
        result.settings,
        result.credpath_statuses,
        result.skipped,
    )
    text = render_markdown(relabelled)
    assert text.startswith("# Recourse benchmark: REAL data")
    assert "do not quote" not in text


def test_the_markdown_has_a_heading_and_a_proper_table_for_every_method(
    result: ComparisonResult,
) -> None:
    """Regression: the first method's heading used to be cut off, so its block looked anonymous."""
    text = render_markdown(result)
    metrics = text.split("## Metrics", 1)[1].split("## Reading this result", 1)[0]
    methods = [m.method for m in result.report.methods]
    assert len(methods) >= 2  # DiCE is skipped in this fixture
    headings = [ln for ln in metrics.splitlines() if ln.startswith("### ")]
    assert len(headings) == len(methods)
    for heading, method in zip(headings, methods, strict=True):
        assert method in heading
        assert "SYNTHETIC" in heading
    # each block is a Markdown table (not indented text) with the label on every metric row
    assert not any(ln.startswith("    ") for ln in metrics.splitlines() if ln.strip())
    rows = [ln for ln in metrics.splitlines() if ln.startswith("| [")]
    assert len(rows) == sum(len(r) for _m, r in metric_rows(result.report))
    assert all(row.startswith("| [SYNTHETIC] ") for row in rows)
    assert metrics.count("| Metric |") == len(methods)


def test_metrics_section_is_self_describing(result: ComparisonResult) -> None:
    section = to_metrics_section(result)["recourse_benchmark"]
    assert section["data_label"] == "SYNTHETIC"
    assert section["settings"]["seed"] == 1
    assert section["report"]["data_label"] == "SYNTHETIC"
    json.dumps(section)  # serialisable for reports/metrics.json


def _real_run_args(tmp_path: Path) -> list[str]:
    applicants = tmp_path / "applicants.json"
    applicants.write_text("[]", encoding="utf-8")
    return [
        "--bundle", str(tmp_path), "--label", "REAL", "--applicants-json", str(applicants),
        "--ensembles-disjoint", "--bootstrap", "10", "--seed", "0", "--dice-limit-steps", "100",
    ]  # fmt: skip


def test_real_run_stops_clearly_when_the_loader_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(_name: str) -> object:
        raise ModuleNotFoundError("credpath.ml.bundle")

    monkeypatch.setattr(benchmark.importlib, "import_module", missing)
    assert benchmark.main(_real_run_args(tmp_path)) == 2
    assert "credpath.ml.bundle" in capsys.readouterr().err
    with pytest.raises(BundleNotAvailableError):
        benchmark.load_bundle_dynamically(tmp_path)


def test_real_run_stops_clearly_on_a_directory_that_is_not_a_bundle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With the real loader present, a bad directory is a clean error and exit 2, no traceback."""
    assert benchmark.main(_real_run_args(tmp_path)) == 2
    assert "manifest.json" in capsys.readouterr().err


def test_real_run_stops_clearly_when_the_evaluation_ensemble_is_empty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Member 3's v0 bundle has no evaluation models; the run must refuse, not crash."""
    fake = SimpleNamespace(evaluation_ensemble=())
    monkeypatch.setattr(benchmark, "load_bundle_dynamically", lambda _dir: fake)
    assert benchmark.main(_real_run_args(tmp_path)) == 2
    assert "empty evaluation_ensemble" in capsys.readouterr().err


def test_templates_exist_and_keep_their_todos_and_rules() -> None:
    paragraph = (REPO / "docs" / "templates" / "recourse_result_paragraph.md").read_text(
        encoding="utf-8"
    )
    caveats = (REPO / "docs" / "templates" / "benchmark_caveats.md").read_text(encoding="utf-8")
    assert paragraph.count("TODO") >= 8  # every number is a fill-in, none is invented
    assert "Weaknesses first" in paragraph
    assert "robustness under an assumed noise model" in caveats.replace("**", "")
    assert not re.search(r"\d+(\.\d+)?%", re.sub(r"<!--.*?-->", "", paragraph, flags=re.DOTALL))
