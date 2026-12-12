"""The 'no feature names in code' rule, checked by scanning the source (rules, section 2)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SCHEMAS = [
    REPO / "tests" / "fixtures" / "sample.schema.yaml",
    REPO / "tests" / "fixtures" / "second.schema.yaml",
]
LIBRARY = REPO / "src" / "credpath"


def feature_names() -> set[str]:
    names: set[str] = set()
    for path in SCHEMAS:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        names |= {f["name"] for f in data["features"]}
        names.add(data["target"]["column"])
    return names


def string_constants(path: Path) -> list[tuple[str, int]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        (node.value, node.lineno)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


@pytest.mark.parametrize(
    "path", sorted(LIBRARY.rglob("*.py")), ids=lambda p: p.relative_to(REPO).as_posix()
)
def test_no_library_module_contains_a_feature_name_as_a_string(path: Path) -> None:
    names = feature_names()
    hits = [(text, line) for text, line in string_constants(path) if text in names]
    assert not hits, f"feature names typed in code (use the schema): {hits}"


def test_the_scan_would_catch_a_hardcoded_name(tmp_path: Path) -> None:
    sneaky = tmp_path / "sneaky.py"
    sneaky.write_text('def f(row):\n    return row["balance"] / row["limit"]\n', encoding="utf-8")
    found = {text for text, _ in string_constants(sneaky)} & feature_names()
    assert found == {"balance", "limit"}


def test_the_two_schemas_share_no_feature_names() -> None:
    """If they did, passing on the second schema would not prove anything new."""
    first, second = (
        {f["name"] for f in yaml.safe_load(p.read_text(encoding="utf-8"))["features"]}
        for p in SCHEMAS
    )
    assert first.isdisjoint(second)
