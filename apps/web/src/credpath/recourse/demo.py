"""Command line demo: print recourse paths for one applicant.

    python -m credpath.recourse.demo --dataset taiwan_default --row <id>

The output is the ``RecourseResult`` as JSON (keys and numbers only; the UI turns keys into text).

The dataset, model bundle and test-split row come from Member 3's pipeline (handoff H2:
``artifacts/<dataset>/<version>/`` verified by ``credpath.ml.verify_bundle``). Until that loader
exists, this command stops with a clear message. Meanwhile ``tests/support/dev_demo.py`` runs the
same ``find_paths`` against a small synthetic test model.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from collections.abc import Mapping, Sequence

import pandas as pd

from credpath.common.config import PolicyConfig
from credpath.common.errors import CredPathError
from credpath.common.models import Predictor, Provenance, Scalar
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.output import round_result
from credpath.recourse.search import find_paths


class BundleNotAvailableError(CredPathError):
    """The model bundle loader (Member 3, handoff H2) is not available yet."""


def run(
    applicant: Mapping[str, Scalar],
    *,
    predictor: Predictor,
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    provenance: Provenance,
) -> str:
    """Find paths and return the ``RecourseResult`` as indented JSON, rounded per policy
    (``api_guard.output_decimals``)."""
    result = find_paths(
        applicant,
        predictor=predictor,
        schema=schema,
        policy=policy,
        background=background,
        provenance=provenance,
    )
    return round_result(result, policy.api_guard.output_decimals).model_dump_json(indent=2)


def _require_bundle_loader() -> None:
    if importlib.util.find_spec("credpath.ml") is None:
        raise BundleNotAvailableError(
            "the model bundle loader (credpath.ml, Member 3, handoff H2) is not available yet; "
            "use tests/support/dev_demo.py to try recourse on a synthetic test model"
        )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point. Returns 0 on success, 2 when the bundle loader is not available."""
    parser = argparse.ArgumentParser(description="Print recourse paths for one applicant.")
    parser.add_argument("--dataset", required=True, help="dataset id, e.g. taiwan_default")
    parser.add_argument("--row", required=True, help="id of a (rejected) test-split row")
    parser.parse_args(argv)
    try:
        _require_bundle_loader()
    except BundleNotAvailableError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    # Wiring to M3's loader (dataset config, verified bundle, test-split row) goes here once it
    # exists; it will build the arguments of run() and print its result.
    print("error: bundle loader found but the demo wiring is not implemented yet", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
