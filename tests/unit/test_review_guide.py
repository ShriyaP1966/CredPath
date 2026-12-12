"""docs/REVIEW_GUIDE.md covers every library module (it is the lead's review checklist)."""

from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
GUIDE = (REPO / "docs" / "REVIEW_GUIDE.md").read_text(encoding="utf-8")
MODULES = sorted(p for p in (REPO / "src" / "credpath").rglob("*.py") if p.name != "__init__.py")


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.relative_to(REPO / "src").as_posix())
def test_every_module_is_in_the_review_guide_and_its_log(path: Path) -> None:
    name = path.name
    folder = path.parent.name
    assert f"`{name}`" in GUIDE or f"`{folder}/{name}`" in GUIDE, f"{name} is not described"
    assert f"| `{folder}/{name}` |" in GUIDE, f"{folder}/{name} is missing from the review log"


def test_the_guide_does_not_claim_the_review_was_done() -> None:
    log = GUIDE.split("## Review log", 1)[1]
    assert "TODO(lead)" in log
    assert "Pass" not in log
