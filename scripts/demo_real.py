"""Demo on the real model bundle: the first rejected applicant for each recourse status.

    CREDPATH_BUNDLE=<bundle dir> python scripts/demo_real.py [--docs docs/demo-cases.md | --no-docs]

The bundle directory comes from the ``CREDPATH_BUNDLE`` environment variable (never from code).
Applicants are the bundle's own background rows (a sample of the public dataset it was trained
on, not a test split), taken in row order, so the output is deterministic. For each status
(feasible, low_warranty, no_feasible_path) the first rejected row with that status is shown: row
index, model risk, status, top path, warranty with its interval, and the search statistics.

The warranty is robustness under an assumed noise model, an estimate with a confidence interval.
These are smoke-test cases that show the machinery on real data; they are not an evaluation.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from credpath.common.errors import CredPathError
from credpath.common.models import KeyedMessage, RecourseResult, RecourseStatus
from credpath.recourse.service import InMemoryRecourseCache, RecourseAssets, RecourseService

BUNDLE_ENV = "CREDPATH_BUNDLE"
DEFAULT_DOCS = Path("docs/demo-cases.md")  # output location only; not a configurable value
# Human-readable name of each dataset id (the label the demo must show).
DATASET_LABELS = {"taiwan_default": "public UCI Taiwan credit-card default dataset"}
STATUS_ORDER = (
    RecourseStatus.FEASIBLE,
    RecourseStatus.LOW_WARRANTY,
    RecourseStatus.NO_FEASIBLE_PATH,
)
CACHE_ENTRIES = 1  # every applicant is looked at once
EXIT_USAGE = 2  # missing or unusable bundle


@dataclass(frozen=True)
class Case:
    """One demo applicant and what recourse returned for them."""

    row: int
    risk: float
    result: RecourseResult


def _number(value: object) -> str:
    return (
        f"{value:g}"
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        else str(value)
    )


def top_path_text(result: RecourseResult) -> str:
    """The first path as ``feature: from -> to`` steps, or a plain statement when there is none."""
    if not result.paths:
        return "no path (the search found none that meets the target)"
    return "; ".join(
        f"{s.feature}: {_number(s.from_value)} -> {_number(s.to_value)}"
        for s in result.paths[0].steps
    )


def warranty_text(result: RecourseResult) -> str:
    """Warranty value with its interval (robustness under an assumed noise model)."""
    if not result.paths or result.paths[0].warranty is None:
        return "none"
    w = result.paths[0].warranty
    return f"{w.value:.2f} (CI {w.ci_low:.2f} to {w.ci_high:.2f})"


def stats_params(result: RecourseResult) -> Mapping[str, Any]:
    """The ``recourse.reason.search_stats`` parameters, or an empty mapping."""
    for message in result.reason_keys:
        if isinstance(message, KeyedMessage) and message.key == "recourse.reason.search_stats":
            return message.params
    return {}


def stats_text(result: RecourseResult) -> str:
    params = stats_params(result)
    return ", ".join(f"{k} {_number(v)}" for k, v in params.items()) or "none"


def find_cases(assets: RecourseAssets, service: RecourseService) -> tuple[list[Case], int]:
    """The first rejected background row for each status, scanning rows in order.

    Returns ``(cases, rejected_rows_scanned)``; a status with no row is simply missing.
    """
    background = assets.background
    threshold = assets.policy.decision.approval_threshold
    risks = assets.predictor.predict_proba(background)
    found: dict[RecourseStatus, Case] = {}
    scanned = 0
    for row_index in (int(i) for i in np.flatnonzero(risks > threshold)):
        scanned += 1
        row = background.iloc[row_index]
        applicant = {
            f.name: (row[f.name].item() if hasattr(row[f.name], "item") else row[f.name])
            for f in assets.schema.input_features
        }
        result = service.recourse(applicant)
        if result.status not in found:
            found[result.status] = Case(row_index, float(risks[row_index]), result)
        if len(found) == len(STATUS_ORDER):
            break
    return [found[s] for s in STATUS_ORDER if s in found], scanned


def render_text(cases: Sequence[Case], label: str, version: str) -> str:
    lines = [f"Real-bundle demo: {label}; bundle version {version}"]
    lines.append("Applicants are rows of the bundle's background sample, taken in row order.")
    for case in cases:
        lines += [
            "",
            f"[{case.result.status.value}] row {case.row}, model risk {case.risk:.3f}",
            f"  top path: {top_path_text(case.result)}",
            f"  warranty (robustness under an assumed noise model): {warranty_text(case.result)}",
            f"  search stats: {stats_text(case.result)}",
        ]
    return "\n".join(lines)


def render_markdown(cases: Sequence[Case], label: str, version: str, bundle_hash: str) -> str:
    """The cases as a clean table for ``docs/demo-cases.md``."""
    lines = [
        "# Demo cases on the real bundle",
        "",
        f"Data: **{label}**. Bundle version {version} (hash `{bundle_hash[:12]}`).",
        "Each case is the first rejected row, in row order, with that recourse status.",
        "The rows are a sample of the dataset's own background rows, not a test split, so these",
        "are smoke-test cases that show the machinery on real data, not an evaluation.",
        "Generated by `scripts/demo_real.py`; rerun it to refresh this file.",
        "",
        "The warranty is *robustness under an assumed noise model*, an estimate with a",
        "confidence interval (CI), not a promise. A status of `no_feasible_path` means the",
        "search found nothing that meets the target within the allowed changes, and the system",
        "says so instead of inventing a path.",
        "",
        "| Status | Row | Model risk | Top path | Warranty (CI) | Search stats |",
        "|---|---|---|---|---|---|",
    ]
    for case in cases:
        lines.append(
            f"| {case.result.status.value} | {case.row} | {case.risk:.3f} | "
            f"{top_path_text(case.result)} | {warranty_text(case.result)} | "
            f"{stats_text(case.result)} |"
        )
    missing = [s.value for s in STATUS_ORDER if s not in {c.result.status for c in cases}]
    if missing:
        lines += ["", f"No rejected row with status {', '.join(missing)} was found in this sample."]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the demo. Returns 2 when the bundle directory is missing or unusable."""
    parser = argparse.ArgumentParser(description="Recourse demo on the real model bundle.")
    parser.add_argument("--docs", type=Path, default=DEFAULT_DOCS, help="where to write the table")
    parser.add_argument("--no-docs", action="store_true", help="print only; write no file")
    args = parser.parse_args(argv)

    bundle_dir = os.environ.get(BUNDLE_ENV)
    if not bundle_dir:
        print(f"error: set {BUNDLE_ENV} to the model bundle directory", file=sys.stderr)
        return EXIT_USAGE
    try:
        from credpath.ml.bundle import load_bundle  # Member 3's loader; recourse/ never imports it

        bundle = load_bundle(Path(bundle_dir))
        assets = RecourseAssets.from_bundle(bundle)
        service = RecourseService(assets, InMemoryRecourseCache(CACHE_ENTRIES))
        cases, scanned = find_cases(assets, service)
    except (ImportError, CredPathError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    dataset = bundle.manifest.dataset_id
    label = DATASET_LABELS.get(dataset, f"dataset {dataset}")
    version = bundle.provenance.model_version
    print(render_text(cases, label, version))
    print(f"\n(scanned {scanned} rejected rows in row order)")
    if not args.no_docs:
        args.docs.write_text(
            render_markdown(cases, label, version, bundle.provenance.bundle_hash), encoding="utf-8"
        )
        print(f"wrote {args.docs}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
