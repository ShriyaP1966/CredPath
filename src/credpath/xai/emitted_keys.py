"""Write ``contracts/emitted_keys_xai.json``: every locale key the XAI package can emit.

    python -m credpath.xai.emitted_keys          # (see Makefile: make keys)

Member 2's ``make check-locales`` compares emitted key files with ``apps/web/src/locales/*.json``
so every reason the backend can produce has a translation. Content comes from
``credpath.xai.keys.REGISTRY``; the recourse package keeps its own file.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from credpath.xai.keys import REGISTRY

# Repository layout: this file is src/credpath/xai/emitted_keys.py, contracts/ is at the root.
DEFAULT_OUTPUT = Path(__file__).resolve().parents[3] / "contracts" / "emitted_keys_xai.json"


def build_document() -> dict[str, object]:
    """The JSON document: sorted keys, each with its exact parameter names and a meaning."""
    return {
        "source": "credpath.xai.keys.REGISTRY",
        "keys": {
            spec.key: {"params": list(spec.params), "meaning": spec.meaning}
            for spec in sorted(REGISTRY, key=lambda s: s.key)
        },
    }


def render() -> str:
    """Deterministic text of the JSON file (stable key order, trailing newline)."""
    return json.dumps(build_document(), indent=2, sort_keys=True) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Write the file (or with ``--check`` verify it is up to date). Returns the exit code."""
    parser = argparse.ArgumentParser(description="Write contracts/emitted_keys_xai.json.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true", help="fail if the file is out of date")
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        current = args.output.read_text(encoding="utf-8") if args.output.exists() else None
        if current != text:
            print(f"{args.output} is out of date; run `python -m credpath.xai.emitted_keys`")
            return 1
        return 0
    args.output.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.output} ({len(REGISTRY)} keys)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
