"""The bare `/review` Usage row must not drift between the skill twins and the docs.

The row was hand-edited in two skill twins and a docs mirror, and a stale line
survived one pass. These tests read the shipped documents, so the assertion is
about the documentation, not a copy of the expected row kept here.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

TWINS = (
    ".claude/commands/review.md",
    ".grok/skills/review/SKILL.md",
)
DOCS = "docs/docs/skills/review.md"

# Key phrases the docs row must carry. The docs may word the rest differently.
KEY_PHRASES = ("no ask", "batch mode if 2+ eligible", "--promote")

_USAGE_ROW = re.compile(r"^\| `/review` \|.*\|\s*$", re.MULTILINE)


def usage_row(rel: str) -> str:
    """Return the bare `/review` row of the Usage table in a markdown file."""
    text = (REPO / rel).read_text(encoding="utf-8")
    rows = _USAGE_ROW.findall(text)
    assert len(rows) == 1, f"{rel}: expected one bare `/review` Usage row, found {len(rows)}"
    return rows[0]


def test_skill_twins_share_an_identical_usage_row():
    first, second = (usage_row(rel) for rel in TWINS)
    assert first == second, f"{TWINS[0]} and {TWINS[1]} disagree on the `/review` Usage row"


def test_docs_usage_row_carries_the_same_key_phrases():
    row = usage_row(DOCS)
    missing = [p for p in KEY_PHRASES if p not in row]
    assert not missing, f"{DOCS} Usage row lacks {missing}"
    twin = usage_row(TWINS[0])
    assert all(p in twin for p in KEY_PHRASES), "twin row lost a key phrase the docs carry"
