"""One entry point for recourse benchmarks (task T6): synthetic today, real once the bundle exists.

``run_comparison`` takes the same ``RecourseAssets`` the API uses, a separate evaluation ensemble,
rejected applicants and a mandatory data label, runs CredPath, the naive baseline and (if installed)
DiCE through ``evaluate_recourse`` and returns the report. ``render_markdown`` produces the report
file (all prose comes from ``docs/templates/``, none from Python) and ``to_metrics_section`` the
fragment Member 3's report script merges into ``reports/metrics.json``.

Nothing here runs on real data by itself and nothing claims a method is better: it measures and
reports, with the label on every output.

Real run (needs Member 3's loader, ``credpath.ml.bundle.load_bundle``, and the evaluation ensemble):

    python -m credpath.recourse.benchmark --bundle <dir> --label REAL --applicants-json <file> \\
        --ensembles-disjoint
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from credpath.common.errors import BaselineDependencyError, CredPathError, RecourseInputError
from credpath.common.models import Predictor, Scalar
from credpath.recourse.baselines import CredPathRobust, DiceBaseline, NaiveNearestBoundary
from credpath.recourse.demo import BundleNotAvailableError
from credpath.recourse.evaluation import (
    EvaluationReport,
    RecourseMethod,
    evaluate_recourse,
    metric_rows,
    render_table,
)
from credpath.recourse.plausibility import build_plausibility
from credpath.recourse.service import RecourseAssets, VerifiedBundleLike

TEMPLATES = Path(__file__).resolve().parents[3] / "docs" / "templates"


class BenchmarkBundleLike(VerifiedBundleLike, Protocol):
    """A verified bundle that also carries the separate evaluation ensemble.

    TODO(M3): the announced ``VerifiedBundle`` has no ``evaluation_ensemble``; the plan puts it in
    the next bundle version (``artifacts/<dataset>/v1/``). Confirm how it is exposed.
    """

    @property
    def evaluation_ensemble(self) -> Sequence[Predictor]:
        """Models retrained on updated data; different from ``warranty_ensemble``."""
        ...


@dataclass(frozen=True)
class BenchmarkSettings:
    """Measurement choices of a run (reported in the output; none are policy values)."""

    bootstrap_samples: int
    seed: int
    dice_method: str
    dice_limit_steps: int
    include_dice: bool


@dataclass(frozen=True)
class ComparisonResult:
    """A report plus what produced it."""

    report: EvaluationReport
    settings: BenchmarkSettings
    credpath_statuses: dict[str, int]
    skipped: list[str] = field(default_factory=list)


def run_comparison(
    assets: RecourseAssets,
    evaluation_ensemble: Sequence[Predictor],
    applicants: Sequence[Mapping[str, Scalar]],
    *,
    data_label: str,
    settings: BenchmarkSettings,
    ensembles_checked_disjoint: bool,
) -> ComparisonResult:
    """Compare CredPath, the naive baseline and DiCE on the same rejected applicants.

    Args:
        assets: Schema, policy, main model, warranty ensemble, background, provenance.
        evaluation_ensemble: Models retrained on updated data.
        applicants: Rejected applicants (input-feature values).
        data_label: What the data is (``SYNTHETIC`` or ``REAL``); required, copied everywhere.
        settings: Bootstrap size, seed and DiCE settings (reported).
        ensembles_checked_disjoint: The caller must state that it verified the evaluation ensemble
            shares no model with the warranty ensemble (no grading your own homework).

    Raises:
        RecourseInputError: The disjointness was not confirmed, or any input is unusable.
    """
    if not ensembles_checked_disjoint:
        raise RecourseInputError(
            "the evaluation ensemble must be verified to share no model with the warranty "
            "ensemble before benchmarking (pass ensembles_checked_disjoint=True once it is)"
        )
    plausibility = build_plausibility(
        assets.background,
        assets.schema,
        knn_k=assets.policy.plausibility.knn_k,
        radius_percentile=assets.policy.plausibility.radius_percentile,
    )
    common: dict[str, Any] = {
        "predictor": assets.predictor,
        "schema": assets.schema,
        "policy": assets.policy,
        "background": assets.background,
        "provenance": assets.provenance,
        "plausibility": plausibility,
    }
    credpath = CredPathRobust(ensemble=assets.ensemble, **common)
    methods: list[RecourseMethod] = [credpath, NaiveNearestBoundary(**common)]
    skipped: list[str] = []
    if settings.include_dice:
        try:
            methods.append(
                DiceBaseline(
                    predictor=assets.predictor,
                    schema=assets.schema,
                    policy=assets.policy,
                    background=assets.background,
                    method=settings.dice_method,
                    plausibility=plausibility,
                    limit_steps=settings.dice_limit_steps,
                )
            )
        except BaselineDependencyError as exc:
            skipped.append(f"DiCE skipped: {exc}")
    else:
        skipped.append("DiCE skipped by request")
    report = evaluate_recourse(
        methods,
        applicants,
        evaluation_ensemble=evaluation_ensemble,
        schema=assets.schema,
        policy=assets.policy,
        plausibility=plausibility,
        data_label=data_label,
        bootstrap_samples=settings.bootstrap_samples,
        seed=settings.seed,
    )
    return ComparisonResult(report, settings, dict(Counter(credpath.status_counts)), skipped)


def _read_template(name: str) -> str:
    return (TEMPLATES / name).read_text(encoding="utf-8")


def render_markdown(result: ComparisonResult, *, paragraph: str | None = None) -> str:
    """The benchmark report as Markdown. ``paragraph`` is the interpretation; if omitted, the
    template with its TODO markers is inserted (so an unwritten interpretation is visible).

    The data label is in the title and on every table row.
    """
    report = result.report
    label = report.data_label
    banner = (
        f"> **{label} DATA.** Not real results; do not quote or use in pitch material."
        if label.strip().upper() == "SYNTHETIC"
        else f"> **{label} DATA.**"
    )
    s = result.settings
    lines = [
        f"# Recourse benchmark: {label} data",
        "",
        banner,
        "",
        "## Setup",
        "",
        f"* [{label}] applicants: {report.n_applicants}; "
        f"evaluation models: {report.evaluation_models}",
        f"* [{label}] approval threshold: {report.approval_threshold:g}; intervals: "
        f"{report.confidence_level:.0%}; bootstrap samples: {s.bootstrap_samples}; seed: {s.seed}",
        f"* [{label}] CredPath result statuses: "
        f"{json.dumps(result.credpath_statuses, sort_keys=True)}",
    ]
    if s.include_dice:
        lines.append(f"* [{label}] DiCE: method {s.dice_method}, limit_steps {s.dice_limit_steps}")
    lines += [f"* [{label}] {note}" for note in result.skipped]
    lines += ["", "## Metrics", ""]
    for method, rows in metric_rows(report):
        lines += [
            f"### [{label}] {method.method}",
            "",
            f"{method.n_paths} paths, {method.n_errors} errors.",
            "",
            "| Metric | Estimate [interval], n |",
            "|---|---|",
        ]
        lines += [f"| [{label}] {title} | {value} |" for title, value in rows]
        lines.append("")
    lines += ["", "## Reading this result", ""]
    lines.append(
        paragraph if paragraph is not None else _read_template("recourse_result_paragraph.md")
    )
    lines += ["", "## Caveats", "", _read_template("benchmark_caveats.md")]
    return "\n".join(lines).rstrip("\n") + "\n"


def to_metrics_section(result: ComparisonResult) -> dict[str, Any]:
    """The fragment for ``reports/metrics.json`` (``make report``, Member 3's script merges it).

    TODO(M3): wire into ``scripts/make_report.py``; the section is self-describing and labelled.
    """
    return {
        "recourse_benchmark": {
            "data_label": result.report.data_label,
            "settings": {
                "bootstrap_samples": result.settings.bootstrap_samples,
                "seed": result.settings.seed,
                "dice_method": result.settings.dice_method,
                "dice_limit_steps": result.settings.dice_limit_steps,
                "include_dice": result.settings.include_dice,
            },
            "credpath_statuses": result.credpath_statuses,
            "skipped": result.skipped,
            "report": json.loads(result.report.model_dump_json()),
        }
    }


def load_bundle_dynamically(bundle_dir: Path) -> BenchmarkBundleLike:
    """Load a bundle through Member 3's loader, imported only at run time.

    Raises:
        BundleNotAvailableError: ``credpath.ml.bundle`` does not exist yet.
    """
    try:
        module = importlib.import_module("credpath.ml.bundle")
    except ModuleNotFoundError as exc:
        raise BundleNotAvailableError(
            "credpath.ml.bundle (Member 3's loader, handoff H2) is not available yet; real "
            "benchmarks cannot run. Use `make bench-recourse` for the SYNTHETIC groundwork."
        ) from exc
    bundle: BenchmarkBundleLike = module.load_bundle(bundle_dir)
    return bundle


def main(argv: Sequence[str] | None = None) -> int:
    """CLI for the real run. Returns 2 when the loader, the bundle or the inputs are unusable."""
    parser = argparse.ArgumentParser(description="Recourse benchmark on a verified model bundle.")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--label", required=True, help="data label, for example REAL")
    parser.add_argument("--applicants-json", type=Path, required=True)
    parser.add_argument("--ensembles-disjoint", action="store_true", required=True)
    parser.add_argument("--bootstrap", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--dice-method", default="random")
    parser.add_argument("--dice-limit-steps", type=int, required=True)
    parser.add_argument("--skip-dice", action="store_true")
    args = parser.parse_args(argv)
    try:
        bundle = load_bundle_dynamically(args.bundle)
        if not len(bundle.evaluation_ensemble):
            raise RecourseInputError(
                "this bundle has an empty evaluation_ensemble; the benchmark needs the separate "
                "evaluation models (TODO(M3): the next bundle version carries them)"
            )
        assets = RecourseAssets.from_bundle(bundle)
        applicants = json.loads(args.applicants_json.read_text(encoding="utf-8"))
        result = run_comparison(
            assets,
            list(bundle.evaluation_ensemble),
            applicants,
            data_label=args.label,
            settings=BenchmarkSettings(
                args.bootstrap,
                args.seed,
                args.dice_method,
                args.dice_limit_steps,
                not args.skip_dice,
            ),
            ensembles_checked_disjoint=args.ensembles_disjoint,
        )
    except (BundleNotAvailableError, CredPathError) as exc:  # includes the loader's own errors
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(render_table(result.report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
