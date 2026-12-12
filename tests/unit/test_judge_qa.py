"""docs/JUDGE_QA.md must stay honest: evidence files exist, no unsafe claims, TODOs not invented."""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOC = REPO / "docs" / "JUDGE_QA.md"
TEXT = DOC.read_text(encoding="utf-8")
NEGATION = re.compile(r"\b(not|never|no|n't|nothing|neither)\b|don't", re.IGNORECASE)


def evidence_paths() -> list[str]:
    paths: list[str] = []
    for line in TEXT.splitlines():
        if line.startswith("**Evidence:**") or (line.startswith("**TODO") and "`" in line):
            paths += [p for p in re.findall(r"`([^`]+)`", line) if "/" in p or p.endswith(".md")]
    return paths


def test_every_question_has_a_short_answer_and_evidence() -> None:
    blocks = re.split(r"\n\*\*Q\d+\. ", TEXT)[1:]
    assert len(blocks) >= 20
    for block in blocks:
        assert "**Short answer:**" in block, block[:60]
        assert "**Evidence:**" in block or "**TODO" in block, block[:60]


def test_every_evidence_path_exists() -> None:
    missing = []
    for raw in evidence_paths():
        candidate = raw.split(" ")[0].rstrip(".,;)")
        if candidate.startswith(("make ", "reports/")) or "*" in candidate or " " in raw:
            continue
        if not (REPO / candidate).exists():
            missing.append(candidate)
    assert not missing, f"evidence points at files that do not exist: {missing}"


def test_claim_words_only_appear_negated_or_in_a_never_say_line() -> None:
    for number, line in enumerate(TEXT.splitlines(), start=1):
        if line.startswith("**Q"):
            continue  # question headings may name the word they ask about
        lowered = line.lower()
        for word in ("guarantee", "certified", "compliant", "bank-grade", "better than"):
            if word in lowered and not line.startswith("**Never say:**"):
                assert NEGATION.search(line), f"line {number} uses {word!r} without negating it"


def test_the_two_hard_facts_are_stated() -> None:
    assert "synthetic" in TEXT.lower()
    assert "robustness under an assumed noise model" in TEXT
    assert "not yet complete" in TEXT  # the AI-authorship answer admits the review is unfinished
