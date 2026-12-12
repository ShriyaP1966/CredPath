"""DEV ONLY: exercise recourse on Member 3's REAL model bundle (no benchmark).

    python -m tests.support.dev_real_bundle [--bundle artifacts/taiwan_default/v0]
        [--applicants 3] [--latency 20]

Sections: (1) the bundle attributes we agreed, (2) a firewall check that recourse reads only the six
agreed attributes (a recording proxy around the real bundle), (3) recourse for a few rejected rows
of the bundle's own background sample, (4) latency of the full verified recourse call and process
memory against the budgets (``recourse.time_budget_seconds`` in the bundle's policy; API memory
``< 450 MB`` from ``docs/COMMON_RULES.md``, passed as ``--memory-budget-mb``).

Labels: the data is REAL public data (the bundle's background sample of the dataset named in its
manifest), not SYNTHETIC. The background rows may include rows the models were trained on, so this
is a smoke test and a timing run, not an evaluation. It does NOT run the benchmark. Exit code 1 when
an attribute is wrong, the firewall is breached or a budget is exceeded.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from credpath.common.models import Predictor, RecourseResult
from credpath.recourse.service import InMemoryRecourseCache, RecourseAssets, RecourseService

LABEL = "REAL bundle"
EXPECTED_ATTRIBUTES = (
    "main_model",
    "warranty_ensemble",
    "stability_ensemble",
    "evaluation_ensemble",
    "background",
    "schema",
    "policy",
    "provenance",
    "manifest",
    "bundle_hash",
    "reliability_meta",
)
# The only attributes recourse may read (docs/api-integration.md).
RECOURSE_MAY_READ = {
    "main_model",
    "warranty_ensemble",
    "background",
    "schema",
    "policy",
    "provenance",
}
DEFAULT_BUNDLE = Path("artifacts/taiwan_default/v0")
DEFAULT_SHOW = 3
DEFAULT_LATENCY_APPLICANTS = 20
# Budget from docs/COMMON_RULES.md ("API memory < 450 MB RSS"); a command-line default only.
DEFAULT_MEMORY_BUDGET_MB = 450.0
_BYTES_PER_MB = 1024.0 * 1024.0
_KIB_PER_MB = 1024.0


def process_memory_mb() -> tuple[float, float]:
    """(current, peak) working set of this process in MB. Windows via the system API, others via
    ``resource``. Raises ``RuntimeError`` where neither is available."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(Counters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        ok = psapi.GetProcessMemoryInfo(
            kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        )
        if not ok:
            raise RuntimeError("GetProcessMemoryInfo failed")
        return counters.WorkingSetSize / _BYTES_PER_MB, counters.PeakWorkingSetSize / _BYTES_PER_MB
    try:
        import resource
    except ImportError as exc:
        raise RuntimeError("no memory API on this platform") from exc
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes, Linux kibibytes
    peak_mb = peak / _BYTES_PER_MB if sys.platform == "darwin" else peak / _KIB_PER_MB
    return peak_mb, peak_mb


class RecordingBundle:
    """Wraps a loaded bundle and records every attribute read (to prove what recourse touches)."""

    def __init__(self, bundle: object) -> None:
        object.__setattr__(self, "_bundle", bundle)
        object.__setattr__(self, "read", [])

    def __getattr__(self, name: str) -> Any:
        self.read.append(name)  # type: ignore[attr-defined]
        return getattr(object.__getattribute__(self, "_bundle"), name)


def applicant_from_row(schema: Any, row: Any) -> dict[str, Any]:
    """Input-feature values of one background row as plain Python scalars."""
    out: dict[str, Any] = {}
    for feature in schema.input_features:
        value = row[feature.name]
        out[feature.name] = value.item() if hasattr(value, "item") else value
    return out


def describe(result: RecourseResult) -> list[str]:
    lines = [f"status {result.status.value}, margin used {result.margin_used}"]
    for number, path in enumerate(result.paths):
        steps = "; ".join(f"{s.feature} {s.from_value:g} -> {s.to_value:g}" for s in path.steps)
        w = path.warranty
        warranty = (
            f"warranty {w.value:.2f} (CI {w.ci_low:.2f}..{w.ci_high:.2f}; model shift "
            f"{w.model_shift_validity:.2f}, noise {w.noise_validity:.2f}; "
            f"robustness under an assumed noise model)"
            if w
            else "warranty not computed"
        )
        lines.append(
            f"  path {number}: {steps} | cost {path.cost:g}, lead {path.lead_time_months} months, "
            f"risk after {path.predicted_risk:.3f} | {warranty}"
        )
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    """Run the four sections on the real bundle. Returns 1 on any failure."""
    parser = argparse.ArgumentParser(
        description="Recourse on Member 3's real bundle (no benchmark)."
    )
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--applicants", type=int, default=DEFAULT_SHOW)
    parser.add_argument("--latency", type=int, default=DEFAULT_LATENCY_APPLICANTS)
    parser.add_argument("--memory-budget-mb", type=float, default=DEFAULT_MEMORY_BUDGET_MB)
    args = parser.parse_args(argv)

    from credpath.ml.bundle import load_bundle  # dev tool only; recourse/ never imports credpath.ml

    problems: list[str] = []
    start_memory = process_memory_mb()[0]
    started = time.perf_counter()
    bundle = load_bundle(args.bundle)
    load_seconds = time.perf_counter() - started
    print(f"*** {LABEL}: {bundle.manifest.dataset_id}/{bundle.manifest.version}, public data; ***")
    print("*** background rows are not a test split; smoke test and timing only ***")
    print(f"load_bundle (verify + load): {load_seconds:.2f} s")

    # 1. attributes
    print("\n[1] bundle attributes")
    for name in EXPECTED_ATTRIBUTES:
        if not hasattr(bundle, name):
            problems.append(f"bundle has no attribute {name}")
            print(f"  MISSING {name}")
    sizes = {
        "warranty_ensemble": len(bundle.warranty_ensemble),
        "stability_ensemble": len(bundle.stability_ensemble),
        "evaluation_ensemble": len(bundle.evaluation_ensemble),
    }
    print(
        f"  ensembles: {sizes}; background {bundle.background.shape[0]} rows x "
        f"{bundle.background.shape[1]} columns; reliability_meta keys "
        f"{sorted(bundle.reliability_meta)}"
    )
    policy = bundle.policy
    if sizes["warranty_ensemble"] != policy.ensemble.warranty_size:
        problems.append("warranty ensemble size differs from policy.ensemble.warranty_size")
    if list(bundle.background.columns) != [f.name for f in bundle.schema.model_features]:
        problems.append("background columns are not in schema.model_features order")
    members = [bundle.main_model, *bundle.warranty_ensemble]
    if not all(isinstance(m, Predictor) for m in members):
        problems.append("a model is not a Predictor")
    frame = bundle.background
    for label, model in (
        ("main_model", bundle.main_model),
        ("warranty[0]", bundle.warranty_ensemble[0]),
    ):
        risk = model.predict_proba(frame)
        if not (np.all(risk >= 0.0) and np.all(risk <= 1.0)):
            problems.append(f"{label} returned risk outside [0, 1]")
        print(
            f"  {label}: risk over background min {risk.min():.3f} mean {risk.mean():.3f} "
            f"max {risk.max():.3f}"
        )
    print(
        f"  provenance: model_version {bundle.provenance.model_version}, "
        f"bundle_hash {bundle.provenance.bundle_hash[:12]}..., "
        f"config_hash {bundle.provenance.config_hash[:12]}..."
    )

    # 2. firewall: recourse reads only the six agreed attributes
    recorder = RecordingBundle(bundle)
    assets = RecourseAssets.from_bundle(recorder)  # type: ignore[arg-type]
    after_load = process_memory_mb()[0]
    service_started = time.perf_counter()
    service = RecourseService(assets, InMemoryRecourseCache(max_entries=max(args.latency, 1)))
    plausibility_seconds = time.perf_counter() - service_started
    after_plausibility = process_memory_mb()[0]

    threshold = policy.decision.approval_threshold
    risks = bundle.main_model.predict_proba(bundle.background)
    rejected = [int(i) for i in np.flatnonzero(risks > threshold)]
    print(
        f"\n[3] recourse on rejected background rows ({len(rejected)} of "
        f"{len(bundle.background)} rejected at threshold {threshold:g})"
    )
    show = rejected[: args.applicants]
    for index in show:
        row = bundle.background.iloc[index]
        applicant = applicant_from_row(bundle.schema, row)
        result = service.recourse(applicant)
        print(f"- row {index}, risk {risks[index]:.3f}")
        for line in describe(result):
            print(f"  {line}")

    # latency (cold cache) on the first N rejected rows, then warm
    chosen = [
        applicant_from_row(bundle.schema, bundle.background.iloc[i])
        for i in rejected[: args.latency]
    ]
    fresh = RecourseService(assets, InMemoryRecourseCache(max_entries=max(len(chosen), 1)))
    cold: list[float] = []
    statuses: dict[str, int] = {}
    for applicant in chosen:
        t = time.perf_counter()
        result = fresh.recourse(applicant)
        cold.append(time.perf_counter() - t)
        statuses[result.status.value] = statuses.get(result.status.value, 0) + 1
    warm: list[float] = []
    for applicant in chosen:
        t = time.perf_counter()
        fresh.recourse(applicant)
        warm.append(time.perf_counter() - t)
    current, peak = process_memory_mb()

    print("\n[2] firewall (recording proxy around the real bundle)")
    read = sorted(set(recorder.read))  # type: ignore[attr-defined]
    print(
        f"  attributes read from the bundle (only RecourseAssets.from_bundle touches it; the "
        f"service holds the assets, never the bundle): {read}"
    )
    forbidden = sorted(set(read) - RECOURSE_MAY_READ)
    if forbidden:
        problems.append(f"recourse read attributes outside the agreed six: {forbidden}")
        print(f"  BREACH: {forbidden}")
    else:
        print("  ok: stability_ensemble and evaluation_ensemble were never read")

    print(
        f"\n[4] latency and memory ({len(cold)} rejected rows, K={sizes['warranty_ensemble']}, "
        f"N noise={policy.warranty.n_noise})"
    )
    budget = policy.recourse.time_budget_seconds
    p95 = float(np.percentile(cold, 95))
    print(
        f"  plausibility build ({len(bundle.background)} rows): {plausibility_seconds:.2f} s "
        f"(once per bundle)"
    )
    print(
        f"  cold  p50 {np.percentile(cold, 50):.2f} s | p95 {p95:.2f} s | "
        f"max {max(cold):.2f} s | mean {statistics.fmean(cold):.2f} s"
    )
    print(f"  warm  p50 {np.percentile(warm, 50) * 1000:.2f} ms | max {max(warm) * 1000:.2f} ms")
    print(f"  statuses {statuses}")
    verdict = "PASS" if p95 < budget else "FAIL"
    print(
        f"  budget recourse.time_budget_seconds = {budget:g} s -> {verdict} (cold p95 {p95:.2f} s)"
    )
    if p95 >= budget:
        problems.append("recourse p95 latency is over budget")
    print(
        f"  memory (this process, working set): before load {start_memory:.0f} MB, "
        f"after load {after_load:.0f} MB, after plausibility {after_plausibility:.0f} MB, "
        f"after the runs {current:.0f} MB, peak {peak:.0f} MB"
    )
    memory_verdict = "PASS" if peak < args.memory_budget_mb else "FAIL"
    print(
        f"  budget API memory < {args.memory_budget_mb:g} MB RSS -> {memory_verdict} "
        f"(peak {peak:.0f} MB; this process has no web server, so the API adds some on top)"
    )
    if peak >= args.memory_budget_mb:
        problems.append("peak memory is over budget")

    print("\nRESULT:", "all checks passed" if not problems else "; ".join(problems))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
