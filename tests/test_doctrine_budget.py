"""Doctrine budget ratchet — no model, no verb behavior change."""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import doctrine_budget as db  # noqa: E402


def test_budgets_hold_on_this_tree():
    root = Path(__file__).resolve().parents[1]
    code, failed, got = db.evaluate(root)
    assert code == 0, failed
    assert got["totals"]["session"]["words"] > 0
    assert got["totals"]["commands"]["words"] > 0


def test_the_flagship_command_files_are_measured():
    root = Path(__file__).resolve().parents[1]
    files = db.measured_files(root)
    assert ".claude/commands/work.md" in files["commands"]
    assert ".grok/skills/work/SKILL.md" in files["commands"]
    assert ".claude/commands/review.md" in files["commands"]
    assert ".grok/skills/review/SKILL.md" in files["commands"]


def test_a_low_ceiling_names_the_file(tmp_path):
    root = Path(__file__).resolve().parents[1]
    budget = (root / "anchor" / "doctrine-budget.toml").read_text(encoding="utf-8")
    budget = re.sub(
        r'"\.claude/commands/work\.md" = \d+',
        '".claude/commands/work.md" = 1000',
        budget,
    )
    (tmp_path / "anchor").mkdir()
    (tmp_path / "anchor" / "doctrine-budget.toml").write_text(budget, encoding="utf-8")
    code, failed, _ = db.evaluate(root, tmp_path)
    assert code == 1
    assert any(".claude/commands/work.md" in f and "1000" in f for f in failed)


def test_a_ceiling_for_an_unmeasured_file_fails(tmp_path):
    root = Path(__file__).resolve().parents[1]
    budget = (root / "anchor" / "doctrine-budget.toml").read_text(encoding="utf-8")
    budget = re.sub(
        r'"\.claude/commands/anchor\.md" = \d+',
        '".claude/commands/anchor.md" = 333\n"old/renamed.md" = 10',
        budget,
    )
    (tmp_path / "anchor").mkdir()
    (tmp_path / "anchor" / "doctrine-budget.toml").write_text(budget, encoding="utf-8")
    code, failed, _ = db.evaluate(root, tmp_path)
    assert code == 1
    assert any("old/renamed.md" in f for f in failed)


def test_a_group_ceiling_is_enforced(tmp_path):
    root = Path(__file__).resolve().parents[1]
    budget = (root / "anchor" / "doctrine-budget.toml").read_text(encoding="utf-8")
    budget = re.sub(r"session_words = \d+", "session_words = 100", budget)
    (tmp_path / "anchor").mkdir()
    (tmp_path / "anchor" / "doctrine-budget.toml").write_text(budget, encoding="utf-8")
    code, failed, _ = db.evaluate(root, tmp_path)
    assert code == 1
    assert any("session_words" in f for f in failed)
