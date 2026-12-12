"""Load and validate a feature schema YAML into typed objects.

Pipeline: strict YAML parse (safe, no duplicate keys) -> JSON Schema check against
``contracts/feature_schema.json`` -> typed objects with cross-feature checks (formula safety,
references, ordering). Every problem found is reported together in one :class:`SchemaError`.

Command line (handy for manual checks)::

    python -m credpath.common.schema_loader path/to/dataset.schema.yaml
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import ValidationError

from credpath.common.errors import ConfigError, SchemaError
from credpath.common.schema_models import FeatureSchema
from credpath.common.yaml_io import load_yaml_file, load_yaml_text

# Repository layout: this file is src/credpath/common/schema_loader.py, contracts/ is at the root.
DEFAULT_JSON_SCHEMA_PATH = Path(__file__).resolve().parents[3] / "contracts" / "feature_schema.json"


def load_json_schema(path: Path | None = None) -> dict[str, Any]:
    """Read the feature JSON Schema (``contracts/feature_schema.json`` unless ``path`` is given).

    Raises:
        ConfigError: File missing or not valid JSON.
    """
    target = path or DEFAULT_JSON_SCHEMA_PATH
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"{target}: cannot read JSON Schema: {exc}") from exc
    if not isinstance(loaded, dict):
        raise ConfigError(f"{target}: JSON Schema must be an object")
    return loaded


def _json_path(parts: Sequence[object], data: object = None) -> str:
    """Render ``features[2].derived.formula``; with ``data``, also name the feature:
    ``features[2] (utilization).derived.formula``."""
    out = ""
    for index, part in enumerate(parts):
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
        if index == 1 and parts[0] == "features" and isinstance(part, int):
            features = data.get("features") if isinstance(data, dict) else None
            if isinstance(features, list) and part < len(features):
                entry = features[part]
                if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                    out += f" ({entry['name']})"
    return out.lstrip(".") or "<root>"


def schema_from_mapping(
    data: object, *, json_schema: Mapping[str, Any] | None = None
) -> FeatureSchema:
    """Validate an already-parsed schema mapping and build typed objects.

    Args:
        data: The parsed YAML (normally a dict).
        json_schema: The JSON Schema to validate against; defaults to the contract file.

    Returns:
        The validated :class:`FeatureSchema`.

    Raises:
        SchemaError: With every problem found (JSON Schema violations, unsafe formulas, bad
            references, ...).
    """
    if not isinstance(data, dict):
        raise SchemaError(["the schema file must contain a mapping at the top level"])
    validator = Draft202012Validator(dict(json_schema) if json_schema else load_json_schema())
    problems = [
        f"{_json_path(list(err.absolute_path), data)}: {err.message}"
        for err in sorted(
            validator.iter_errors(data), key=lambda e: list(map(str, e.absolute_path))
        )
    ]
    if problems:
        raise SchemaError(problems)
    try:
        return FeatureSchema.model_validate(data)
    except ValidationError as exc:
        messages: list[str] = []
        for err in exc.errors(include_url=False, include_input=False):
            text = str(err["msg"]).removeprefix("Value error, ")
            lines = text.splitlines() or [text]
            prefix = _json_path(list(err["loc"])) + ": " if err["loc"] else ""
            messages.extend(prefix + line for line in lines)
        raise SchemaError(messages) from exc


def load_schema_text(
    text: str,
    *,
    source: str = "<text>",
    max_bytes: int | None = None,
    json_schema: Mapping[str, Any] | None = None,
) -> FeatureSchema:
    """Parse schema YAML text safely, validate it and build typed objects.

    Args:
        text: YAML document.
        source: Name for error messages.
        max_bytes: Reject larger documents (caller's configuration, e.g. for uploads).
        json_schema: Override the contract JSON Schema (tests).

    Raises:
        SchemaError: Unreadable YAML, too large, or any validation problem.
    """
    try:
        data = load_yaml_text(text, source=source, max_bytes=max_bytes)
    except ConfigError as exc:
        raise SchemaError([str(exc)]) from exc
    return schema_from_mapping(data, json_schema=json_schema)


def load_schema(
    path: Path,
    *,
    max_bytes: int | None = None,
    json_schema: Mapping[str, Any] | None = None,
) -> FeatureSchema:
    """Read a schema YAML file, validate it and build typed objects.

    Raises:
        SchemaError: Missing file, unreadable YAML, too large, or any validation problem.
    """
    try:
        data = load_yaml_file(path, max_bytes=max_bytes)
    except ConfigError as exc:
        raise SchemaError([str(exc)]) from exc
    return schema_from_mapping(data, json_schema=json_schema)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: validate a schema file. Exit code 0 when valid, 1 with the problems when not."""
    parser = argparse.ArgumentParser(description="Validate a CredPath feature schema YAML.")
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    try:
        schema = load_schema(args.path)
    except SchemaError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(
        f"OK {schema.dataset_id}: {len(schema.features)} features, "
        f"{len(schema.input_features)} applicant inputs, "
        f"{len(schema.actionable_features)} actionable, "
        f"{len(schema.derived_features)} derived, "
        f"{len(schema.protected_features)} protected"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
