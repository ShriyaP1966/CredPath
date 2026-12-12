"""docs/ARCHITECTURE.md must not claim something is built when the files do not exist."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DOC = REPO / "docs" / "ARCHITECTURE.md"


def built_rows() -> list[tuple[str, list[str]]]:
    """Rows of the section-3 table whose status starts with 'built': (area, paths in backticks)."""
    text = DOC.read_text(encoding="utf-8")
    section = text.split("## 3.", 1)[1].split("## 4.", 1)[0]
    rows = []
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[3].lower().startswith("built"):
            rows.append((cells[0], re.findall(r"`([^`]+)`", cells[1])))
    return rows


@pytest.mark.parametrize(("area", "paths"), built_rows(), ids=lambda v: str(v)[:40])
def test_every_path_of_a_built_row_exists(area: str, paths: list[str]) -> None:
    assert paths, f"row {area!r} names no path"
    missing = [p for p in paths if not (REPO / p.split(",")[0].strip()).exists()]
    assert not missing, f"{area!r} is marked built but these paths are missing: {missing}"


def test_the_table_is_found_and_unbuilt_areas_are_flagged_as_todo() -> None:
    rows = built_rows()
    assert len(rows) >= 5
    text = DOC.read_text(encoding="utf-8")
    for unbuilt in ("src/credpath/ml/", "src/credpath/xai/", "src/credpath/api/", "apps/web/"):
        row = next(
            line for line in text.splitlines() if f"`{unbuilt}`" in line and line.startswith("|")
        )
        assert "planned" in row.lower(), f"{unbuilt} must be marked planned while it does not exist"


def test_numbers_in_the_performance_table_are_either_targets_or_marked_todo() -> None:
    text = DOC.read_text(encoding="utf-8")
    section = text.split("## 8.", 1)[1].split("## 9.", 1)[0]
    for line in section.splitlines():
        if line.startswith("| ") and not line.startswith("| Item") and not line.startswith("|---"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            measured = cells[2]
            assert "TODO" in measured or "synthetic" in measured.lower() or "about" in measured, (
                line
            )
