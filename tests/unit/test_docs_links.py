"""Every relative link in the Markdown documents points at a file that exists."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SKIP_PARTS = {".venv", "node_modules", "dist", "build", ".git", ".pytest_cache", ".mypy_cache"}
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def markdown_files() -> list[Path]:
    found = [REPO / "README.md", REPO / "AGENTS.md", REPO / "SECURITY.md"]
    for folder in ("docs", "contracts"):
        found += [
            p
            for p in (REPO / folder).rglob("*.md")
            if not (set(p.relative_to(REPO).parts) & SKIP_PARTS)
        ]
    return sorted(set(found))


def relative_links(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)  # ignore code blocks
    targets = []
    for target in LINK.findall(text):
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        targets.append(target.split("#", 1)[0])
    return [t for t in targets if t]


@pytest.mark.parametrize("path", markdown_files(), ids=lambda p: p.relative_to(REPO).as_posix())
def test_relative_links_resolve(path: Path) -> None:
    broken = [t for t in relative_links(path) if not (path.parent / t).exists()]
    assert not broken, f"{path.relative_to(REPO)} links to missing files: {broken}"


def test_the_checker_finds_links_and_would_catch_a_broken_one(tmp_path: Path) -> None:
    note = tmp_path / "note.md"
    note.write_text(
        "[ok](note.md) [bad](missing.md#part) [web](https://example.org)\n", encoding="utf-8"
    )
    assert relative_links(note) == ["note.md", "missing.md"]
    assert [t for t in relative_links(note) if not (tmp_path / t).exists()] == ["missing.md"]
    assert len(markdown_files()) >= 15  # README, AGENTS, ADRs, architecture, ...
