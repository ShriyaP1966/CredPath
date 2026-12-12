"""Strict, safe YAML reading shared by the schema and policy loaders.

* ``yaml.SafeLoader`` only: arbitrary Python tags such as ``!!python/object/apply`` are refused.
* Duplicate mapping keys are an error (plain PyYAML silently keeps the last one, which could let a
  second ``mutability:`` line quietly override the first).
* Optional size cap so uploaded files cannot exhaust memory.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError

from credpath.common.errors import ConfigError


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate keys in a mapping."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                duplicate = key in seen
            except TypeError:
                raise ConstructorError(
                    None, None, "unhashable mapping key", key_node.start_mark
                ) from None
            if duplicate:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"duplicate key {key!r}",
                    key_node.start_mark,
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def load_yaml_text(text: str, *, source: str, max_bytes: int | None = None) -> Any:
    """Parse YAML text safely.

    Args:
        text: The YAML document.
        source: Name used in error messages (a path or "<upload>").
        max_bytes: Reject documents larger than this many UTF-8 bytes (caller's configuration).

    Returns:
        The parsed value.

    Raises:
        ConfigError: Too large, malformed, uses unsafe tags, or has duplicate keys.
    """
    if max_bytes is not None and len(text.encode("utf-8")) > max_bytes:
        raise ConfigError(f"{source}: file is larger than the allowed {max_bytes} bytes")
    try:
        # Loader is a SafeLoader subclass: python tags are refused (see test_schema_loader).
        return yaml.load(text, Loader=_UniqueKeySafeLoader)  # noqa: S506  # nosec B506
    except yaml.YAMLError as exc:
        raise ConfigError(f"{source}: not valid YAML: {exc}") from exc


def load_yaml_file(path: Path, *, max_bytes: int | None = None) -> Any:
    """Read and parse a YAML file safely (see :func:`load_yaml_text`).

    Raises:
        ConfigError: Missing/unreadable file, or any error from :func:`load_yaml_text`.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path}: cannot read file: {exc}") from exc
    return load_yaml_text(text, source=str(path), max_bytes=max_bytes)
