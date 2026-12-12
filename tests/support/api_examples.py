"""DEV / TEST ONLY (SYNTHETIC): build the reference API app and generate the doc examples from it.

The examples in ``docs/api-integration.md`` are produced by running the reference endpoint (the
golden example) with a small analytic test model, so they show real response shapes and cannot
drift from the behaviour: a test regenerates them and compares. The numbers are SYNTHETIC.

    python -m tests.support.api_examples            # print the examples as JSON
    python -m tests.support.api_examples --write    # rewrite the marked blocks in the doc
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from types import ModuleType
from typing import Any

from credpath.common.config import PolicyConfig, load_policy
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import FeatureSchema
from tests.support.lgbm_stub import POLICY_PATH, REPO, SAMPLE_SCHEMA

GOLDEN_BACKEND = REPO / "docs" / "golden-examples" / "backend"
DOC = REPO / "docs" / "api-integration.md"
MARKER = re.compile(
    r"(<!-- example:(?P<name>[a-z0-9_]+) -->\n```json\n)(?P<body>.*?)(\n```)", re.DOTALL
)


def golden() -> ModuleType:
    """The golden recourse-endpoint test module (it builds the reference app and test data)."""
    path = str(GOLDEN_BACKEND)
    if path not in sys.path:
        sys.path.insert(0, path)
    import test_recourse_endpoint

    return test_recourse_endpoint


class ReferenceApi:
    """The reference app plus the data and settings a contract run needs."""

    def __init__(self, schema: FeatureSchema | None = None, policy: PolicyConfig | None = None):
        module = golden()
        self.schema = schema or load_schema(SAMPLE_SCHEMA)
        self.policy = policy or load_policy(POLICY_PATH)
        self.setup = module._Setup(self.schema, self.policy)
        self.client = self.setup.client
        self.rejected: dict[str, Any] = module.REJECTED
        self.approved: dict[str, Any] = module.APPROVED
        self.body_limit: int = module.BODY_LIMIT
        self.decimals = self.policy.api_guard.output_decimals


def generate() -> dict[str, Any]:
    """Run the reference API and collect named request/response examples."""
    api = ReferenceApi()
    client = api.client
    bad_value = dict(api.rejected, balance=-1)
    return {
        "request_applicant": api.rejected,
        "decisions_response_before_recourse": client.post(
            "/v1/decisions", json=api.rejected
        ).json(),
        "recourse_response": client.post("/v1/recourse", json=api.rejected).json(),
        "error_409_already_approved": client.post("/v1/recourse", json=api.approved).json(),
        "error_422_invalid_field": client.post("/v1/recourse", json=bad_value).json(),
        "error_400_invalid_json": client.post("/v1/recourse", content=b"{not json").json(),
        "error_413_body_too_large": client.post(
            "/v1/recourse", content=b" " * (api.body_limit + 1)
        ).json(),
    }


def render(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=False)


def write_doc(examples: dict[str, Any]) -> list[str]:
    """Replace the marked blocks in the doc with freshly generated examples. Returns names."""
    text = DOC.read_text(encoding="utf-8")
    crlf = "\r\n" in text
    text = text.replace("\r\n", "\n")
    names: list[str] = []

    def swap(match: re.Match[str]) -> str:
        name = match.group("name")
        names.append(name)
        return match.group(1) + render(examples[name]) + match.group(4)

    text = MARKER.sub(swap, text)
    DOC.write_text(text.replace("\n", "\r\n") if crlf else text, encoding="utf-8", newline="")
    return names


def documented() -> dict[str, Any]:
    """The examples currently embedded in the doc, by name."""
    text = DOC.read_text(encoding="utf-8").replace("\r\n", "\n")
    return {m.group("name"): json.loads(m.group("body")) for m in MARKER.finditer(text)}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SYNTHETIC API examples from the reference app.")
    parser.add_argument("--write", action="store_true", help="rewrite the marked doc blocks")
    args = parser.parse_args(argv)
    examples = generate()
    if args.write:
        print("rewrote:", ", ".join(write_doc(examples)))
    else:
        print(render(examples))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
