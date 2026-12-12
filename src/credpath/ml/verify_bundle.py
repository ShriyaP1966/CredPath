"""CLI to verify a CredPath model bundle's SHA-256 manifest before loading.

python -m credpath.ml.verify_bundle artifacts/taiwan_default/v0
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from credpath.common.hashing import canonical_hash
from credpath.ml.bundle import BundleVerificationError, verify_bundle


def main(argv: Sequence[str] | None = None) -> int:
    """Verify ``manifest.json`` and every file hash in ``bundle_dir``."""
    parser = argparse.ArgumentParser(description="Verify a CredPath model bundle against manifest.")
    parser.add_argument("bundle_dir", type=Path, help="Path to artifacts/<dataset>/<version>/")
    args = parser.parse_args(argv)

    try:
        manifest = verify_bundle(args.bundle_dir)
    except BundleVerificationError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    bundle_hash = canonical_hash(manifest.model_dump(mode="json"))
    print(
        f"OK {manifest.dataset_id}/{manifest.version}: "
        f"{len(manifest.files)} files verified, bundle_hash={bundle_hash[:16]}..."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
