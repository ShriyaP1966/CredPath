"""Record real API responses for the web app's offline demo (``docs/recorded-demo.json``).

    CREDPATH_BUNDLE=<bundle dir> python scripts/record_demo.py [--output docs/recorded-demo.json]

Builds the real API app in-process (``create_app`` plus FastAPI's ``TestClient``, no network)
on the verified model bundle, picks the same three rows ``scripts/demo_real.py`` shows (the first
rejected background row for each recourse status), and calls ``POST /v1/decisions`` and then
``POST /v1/recourse`` for each. The file keeps the exact request bodies and exact responses.

Request bodies contain only the schema's input features: never protected attributes or the ID
column. Nothing is invented or edited; rerunning refreshes the file from the same bundle.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from demo_real import (
    BUNDLE_ENV,
    CACHE_ENTRIES,
    DATASET_LABELS,
    EXIT_USAGE,
    STATUS_ORDER,
    find_cases,
)
from fastapi.testclient import TestClient

from credpath.api.main import create_app
from credpath.api.settings import load_settings
from credpath.common.errors import CredPathError
from credpath.common.models import RecourseStatus
from credpath.common.schema_models import FeatureSchema, FeatureType
from credpath.recourse.service import InMemoryRecourseCache, RecourseAssets, RecourseService

DEFAULT_OUTPUT = Path("docs/recorded-demo.json")  # output location only; not a configurable value
APP_CONFIG = Path("configs/app.yaml")  # the API's own settings file (bundle path, limits)
HTTP_OK = 200
EXIT_FAILURE = 1


def request_body(row: Any, schema: FeatureSchema) -> dict[str, Any]:
    """The applicant as the API expects it: the schema's input features only, as JSON scalars.

    Protected attributes and the ID column are not input features, so they are never included.
    """
    body: dict[str, Any] = {}
    for feature in schema.input_features:
        value = row[feature.name]
        value = value.item() if hasattr(value, "item") else value
        body[feature.name] = bool(value) if feature.type is FeatureType.BINARY else value
    return body


def _post(client: TestClient, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(path, json=body)
    if response.status_code != HTTP_OK:
        raise RuntimeError(f"{path} returned HTTP {response.status_code}: {response.text[:200]}")
    return {"status_code": response.status_code, "body": response.json()}


def record(bundle_dir: Path) -> dict[str, Any]:
    """Call the real API for one case per recourse status and return the document to write."""
    from credpath.ml.bundle import load_bundle  # Member 3's loader; recourse/ never imports it

    bundle = load_bundle(bundle_dir)
    assets = RecourseAssets.from_bundle(bundle)
    service = RecourseService(assets, InMemoryRecourseCache(CACHE_ENTRIES))
    cases, _scanned = find_cases(assets, service)
    missing = [s.value for s in STATUS_ORDER if s not in {c.result.status for c in cases}]
    if missing:
        raise RuntimeError(f"no rejected row found for status: {', '.join(missing)}")

    settings = load_settings(APP_CONFIG)
    if settings.bundle_dir != bundle_dir.resolve():
        raise RuntimeError("the API settings point at a different bundle than the one loaded")
    client = TestClient(create_app(settings))

    protected = {f.name for f in assets.schema.protected_features}
    recorded: list[dict[str, Any]] = []
    for case in cases:
        body = request_body(assets.background.iloc[case.row], assets.schema)
        if protected & set(body):
            raise RuntimeError("a protected attribute reached a request body")
        decision = _post(client, "/v1/decisions", body)
        recourse = _post(client, "/v1/recourse", body)
        status = RecourseStatus(recourse["body"]["status"])
        if status is not case.result.status:
            raise RuntimeError(f"row {case.row}: API status {status} differs from the demo status")
        recorded.append(
            {
                "id": f"row{case.row}-{case.result.status.value}",
                "background_row": case.row,
                "recourse_status": status.value,
                "request": body,
                "decisions_response": decision,
                "recourse_response": recourse,
            }
        )

    dataset = bundle.manifest.dataset_id
    label = DATASET_LABELS.get(dataset, f"dataset {dataset}")
    return {
        "model_version": bundle.provenance.model_version,
        "bundle_hash": bundle.provenance.bundle_hash,
        "config_hash": bundle.provenance.config_hash,
        "recorded_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "note": (
            f"Real recorded output. Each request is a real row from the {label}, taken from the "
            "bundle's background sample (not a test split). Responses are exactly what the API "
            "returned in-process (create_app with the verified bundle, no network). "
            "POST /v1/decisions was called before POST /v1/recourse on a fresh app, so no "
            "recourse is attached to the decision. These are smoke-test cases, not an evaluation."
        ),
        "cases": recorded,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Write the recorded file. Returns 2 when the bundle directory is missing or unusable."""
    parser = argparse.ArgumentParser(description="Record real API outputs for the offline demo.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    bundle_dir = os.environ.get(BUNDLE_ENV)
    if not bundle_dir:
        print(f"error: set {BUNDLE_ENV} to the model bundle directory", file=sys.stderr)
        return EXIT_USAGE
    try:
        document = record(Path(bundle_dir))
    except (ImportError, CredPathError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    args.output.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for case in document["cases"]:
        print(f"{case['id']}: {case['recourse_status']}")
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
