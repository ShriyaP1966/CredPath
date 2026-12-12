"""Canonical JSON and SHA-256 helpers so every module hashes the same way.

Used for input hashes, cache keys (input + bundle + config hash) and the audit hash chain.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialise ``obj`` to canonical JSON bytes.

    Canonical means: keys sorted, no whitespace, UTF-8, no NaN/inf. Two equal structures always
    give identical bytes.

    Args:
        obj: Any JSON-serialisable structure (dicts, lists, str, int, float, bool, None).

    Returns:
        The canonical UTF-8 encoding.

    Raises:
        ValueError: If ``obj`` contains NaN or infinity.
        TypeError: If ``obj`` contains a value JSON cannot represent.
    """
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    """Return the lower-case hex SHA-256 digest of ``data``."""
    return hashlib.sha256(data).hexdigest()


def canonical_hash(obj: Any) -> str:
    """Return the SHA-256 (hex) of the canonical JSON encoding of ``obj``."""
    return sha256_hex(canonical_json_bytes(obj))
