"""Tests for scripts/plan_new.py — the machine half of ``/work <description>``."""
from __future__ import annotations

import json
from pathlib import Path

import plan_new
import pytest

BODY = """# Plan: Fix the login race

- **Value:** medium
- **Priority:** P2
- **Slug:** fix-login-race
- **Depends on:** none

## Goal
Fix the login race so sessions stop clobbering each other.

## Steps
| # | Task | Touches | Verify by |
|---|------|---------|-----------|
| 1 | Add a lock | `src/auth.py` | pytest |

## Done when
- The new test passes on a green tree.
"""

THIN_BODY = """# Plan: vague

## Goal
Do something.

## Steps
1. ?

## Done when
- done
"""


@pytest.fixture
def plans(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    for lane in ("bugs", "features", "in-progress", "review-needed", "drafts",
                 "completed", "ambiguous", "blocked"):
        (root / ".plans" / lane).mkdir(parents=True)
    return root


def _body_file(tmp_path: Path, text: str = BODY) -> Path:
    p = tmp_path / "body.md"
    p.write_text(text, encoding="utf-8")
    return p


def test_plan_new_places_p1_local_in_features(plans, tmp_path):
    code = plan_new.main(["--root", str(plans), "--slug", "fix-login-race",
                          "--lane", "features", "--body-file", str(_body_file(tmp_path))])
    assert code == 0
    dest = plans / ".plans" / "features" / "fix-login-race.local.md"
    assert dest.exists()
    text = dest.read_text(encoding="utf-8")
    assert "- **Priority:** P1" in text
    assert "- **Value:** high" in text
    assert "## Goal" in text


def test_plan_new_never_touches_drafts(plans, tmp_path):
    code = plan_new.main(["--root", str(plans), "--slug", "x1", "--lane", "features",
                          "--body-file", str(_body_file(tmp_path))])
    assert code == 0
    assert list((plans / ".plans" / "drafts").iterdir()) == []


def test_plan_new_slug_collision_across_lanes_exit_3(plans, tmp_path):
    (plans / ".plans" / "bugs" / "fix-login-race.md").write_text(BODY, encoding="utf-8")
    code = plan_new.main(["--root", str(plans), "--slug", "fix-login-race",
                          "--lane", "features", "--body-file", str(_body_file(tmp_path))])
    assert code == 3
    assert not (plans / ".plans" / "features" / "fix-login-race.local.md").exists()


def test_plan_new_thin_body_rejected_exit_2(plans, tmp_path):
    code = plan_new.main(["--root", str(plans), "--slug", "vague", "--lane", "features",
                          "--body-file", str(_body_file(tmp_path, THIN_BODY))])
    assert code == 2
    assert not (plans / ".plans" / "features" / "vague.local.md").exists()


def test_plan_new_shared_writes_tracked_name(plans, tmp_path):
    code = plan_new.main(["--root", str(plans), "--slug", "fix-login-race", "--lane", "bugs",
                          "--shared", "--body-file", str(_body_file(tmp_path))])
    assert code == 0
    assert (plans / ".plans" / "bugs" / "fix-login-race.md").exists()


def test_plan_new_auto_lane_bug_keywords(plans, tmp_path):
    bug_body = BODY.replace("# Plan: Fix the login race", "# Plan: Crash on save")
    bug_body = bug_body.replace("- **Value:** medium\n", "")
    code = plan_new.main(["--root", str(plans), "--slug", "crash-on-save", "--lane", "auto",
                          "--body-file", str(_body_file(tmp_path, bug_body))])
    assert code == 0
    assert (plans / ".plans" / "bugs" / "crash-on-save.local.md").exists()


def test_plan_new_outranked_bug_beats_feature(plans, tmp_path, capsys):
    (plans / ".plans" / "bugs" / "older-bug.md").write_text(
        BODY.replace("fix-login-race", "older-bug").replace("P2", "P1"), encoding="utf-8")
    code = plan_new.main(["--root", str(plans), "--slug", "fix-login-race", "--lane", "features",
                          "--body-file", str(_body_file(tmp_path)), "--outranked", "--json",
                          "--tier", "mid", "--no-fit-check"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["picked"] is False
    assert out["winner"] == "bugs/older-bug.md"
    assert out["reason"] == "bug lane"


def test_outranked_picked_true_on_empty_lanes(plans, tmp_path):
    code = plan_new.main(["--root", str(plans), "--slug", "only-plan", "--lane", "features",
                          "--body-file", str(_body_file(tmp_path)), "--outranked", "--json",
                          "--tier", "mid", "--no-fit-check"])
    assert code == 0
    assert (plans / ".plans" / "features" / "only-plan.local.md").exists()


def test_outranked_json_fields(plans, tmp_path, capsys):
    plan_new.main(["--root", str(plans), "--slug", "only-plan", "--lane", "features",
                   "--body-file", str(_body_file(tmp_path)), "--outranked", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert out["picked"] is True
    assert out["path"] == "features/only-plan.local.md"
