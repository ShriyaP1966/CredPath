"""Append-only audit trail: a hash chain of decision metadata.

Each entry stores the hash of the previous entry, so removing, reordering or altering any
entry breaks the chain and :func:`verify_chain` detects it. Entries contain decision
metadata and an input hash only — never raw applicant values (rules: logs and audit carry
IDs and hashes, never applicant records).
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from credpath.common.hashing import canonical_json_bytes, sha256_hex

# Hash of the empty chain: the "previous hash" of the first entry.
GENESIS_HASH = sha256_hex(b"")


@dataclass(frozen=True)
class AuditEntry:
    """One audited event. ``metadata`` must not contain applicant values."""

    timestamp: str
    event: str
    input_hash: str | None
    metadata: dict[str, Any]
    previous_hash: str
    entry_hash: str


def entry_hash(
    timestamp: str,
    event: str,
    input_hash: str | None,
    metadata: dict[str, Any],
    previous_hash: str,
) -> str:
    """Hash of one entry's fields together with the previous entry's hash (the chain link)."""
    payload = {
        "timestamp": timestamp,
        "event": event,
        "input_hash": input_hash,
        "metadata": metadata,
        "previous_hash": previous_hash,
    }
    return sha256_hex(canonical_json_bytes(payload))


class AuditLog:
    """Thread-safe, append-only hash chain held in memory.

    The chain is the audit trail's integrity mechanism, not durable storage: an in-memory
    chain is appropriate for a prototype and for the demo deploy, where the filesystem is
    ephemeral anyway. Persistence is a later concern.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: list[AuditEntry] = []

    def append(
        self,
        timestamp: str,
        event: str,
        *,
        input_hash: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditEntry:
        """Append one entry, linking it to the current tip. Returns the stored entry."""
        with self._lock:
            previous = self._entries[-1].entry_hash if self._entries else GENESIS_HASH
            digest = entry_hash(timestamp, event, input_hash, metadata or {}, previous)
            entry = AuditEntry(
                timestamp=timestamp,
                event=event,
                input_hash=input_hash,
                metadata=dict(metadata or {}),
                previous_hash=previous,
                entry_hash=digest,
            )
            self._entries.append(entry)
            return entry

    def entries(self) -> Iterator[AuditEntry]:
        """Yield the entries in append order."""
        with self._lock:
            yield from self._entries

    def verify(self) -> tuple[bool, int | None]:
        """Check the chain. Returns ``(intact, first_broken_index)``; ``None`` means intact."""
        with self._lock:
            entries = list(self._entries)
        previous = GENESIS_HASH
        for index, entry in enumerate(entries):
            if entry.previous_hash != previous:
                return False, index
            recomputed = entry_hash(
                entry.timestamp,
                entry.event,
                entry.input_hash,
                entry.metadata,
                entry.previous_hash,
            )
            if entry.entry_hash != recomputed:
                return False, index
            previous = entry.entry_hash
        return True, None

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
