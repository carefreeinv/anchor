from pathlib import Path
from types import SimpleNamespace

import pytest
from plan_parse import (
    TriageAction,
    has_goal_section,
    safe_read_text,
    strip_code_fences,
    triage_plan,
)

FIXTURES = Path(__file__).parent / "fixtures" / "plans"


def _worker(tier="mid", name="test-worker"):
    return SimpleNamespace(tier=tier, name=name)


def _record(**overrides):
    base = dict(
        parse_error=None,
        has_goal=True,
        agent_assignable=True,
        assignee=None,
        deps_met=True,
        deps_unmet=(),
        fit="good",
        preferred="mid",
        owner=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


# --- strip_code_fences ------------------------------------------------------

def test_strip_code_fences_blanks_fenced_content():
    text = "before\n```\nfenced line 1\nfenced line 2\n```\nafter\n"
    out = strip_code_fences(text)
    assert "fenced line" not in out
    assert "before" in out
    assert "after" in out


def test_strip_code_fences_preserves_line_count():
    text = "a\n```\nb\nc\nd\n```\ne\n"
    out = strip_code_fences(text)
    assert text.count("\n") == out.count("\n")


def test_strip_code_fences_handles_tilde_fences():
    text = "a\n~~~\nsecret\n~~~\nb\n"
    assert "secret" not in strip_code_fences(text)


def test_strip_code_fences_leaves_unfenced_text_untouched():
    text = "# Plan: X\n\n- **Value:** high\n\n## Goal\nDo the thing.\n"
    assert strip_code_fences(text) == text


def test_strip_code_fences_on_fixture_hides_the_quoted_example():
    text = (FIXTURES / "fenced_example_header.md").read_text(encoding="utf-8")
    stripped = strip_code_fences(text)
    assert "**Preferred models:** frontier" not in stripped
    assert "**Assignee:** human" not in stripped
    # the plan's own real header (outside the fence) survives
    assert "**Preferred models:** small" in stripped


# --- has_goal_section --------------------------------------------------------

def test_has_goal_section_true_for_normal_plan():
    text = (FIXTURES / "good_swarm.md").read_text(encoding="utf-8")
    assert has_goal_section(text)


def test_has_goal_section_false_when_missing():
    text = (FIXTURES / "missing_goal.md").read_text(encoding="utf-8")
    assert not has_goal_section(text)


def test_has_goal_section_false_for_empty_goal_body():
    text = "# Plan: X\n\n## Goal\n\n## Done when\n- [ ] x\n"
    assert not has_goal_section(text)


def test_has_goal_section_ignores_a_fenced_example_goal():
    text = (
        "# Plan: X\n\n## Context read\n\n```markdown\n## Goal\nfenced, not real\n```\n"
    )
    assert not has_goal_section(text)


# --- safe_read_text -----------------------------------------------------------

def test_safe_read_text_returns_content_for_real_file():
    text, err = safe_read_text(FIXTURES / "good_swarm.md")
    assert err is None
    assert "Rename a helper function" in text


def test_safe_read_text_returns_error_for_missing_file():
    text, err = safe_read_text(FIXTURES / "does_not_exist.md")
    assert text is None
    assert err is not None


def test_safe_read_text_returns_error_for_bad_encoding(tmp_path):
    bad = tmp_path / "bad.md"
    bad.write_bytes(b"\xff\xfe\x00\x81 not valid utf-8")
    text, err = safe_read_text(bad)
    assert text is None
    assert "utf-8" in err.lower() or "decode" in err.lower()


# --- triage_plan --------------------------------------------------------------

def test_triage_rejects_unreadable():
    rec = _record(parse_error="OSError: boom")
    verdict = triage_plan(rec, _worker())
    assert verdict.action is TriageAction.REJECT
    assert "unreadable" in verdict.reason


def test_triage_rejects_missing_goal():
    rec = _record(has_goal=False)
    verdict = triage_plan(rec, _worker())
    assert verdict.action is TriageAction.REJECT
    assert "Goal" in verdict.reason


def test_triage_rejects_human_assignee():
    rec = _record(agent_assignable=False, assignee="alice@example.com")
    verdict = triage_plan(rec, _worker())
    assert verdict.action is TriageAction.REJECT
    assert "alice@example.com" in verdict.reason


def test_triage_rejects_unmet_deps_by_default():
    rec = _record(deps_met=False, deps_unmet=("some-other-plan",))
    verdict = triage_plan(rec, _worker())
    assert verdict.action is TriageAction.REJECT
    assert "some-other-plan" in verdict.reason


def test_triage_takes_unmet_deps_when_ignored():
    rec = _record(deps_met=False, deps_unmet=("some-other-plan",))
    verdict = triage_plan(rec, _worker(), ignore_deps=True)
    assert verdict.action is TriageAction.TAKE


def test_triage_rejects_underqualified():
    rec = _record(fit="underqualified", preferred="reasoner, frontier")
    verdict = triage_plan(rec, _worker(tier="mid"))
    assert verdict.action is TriageAction.REJECT
    assert "underqualified" in verdict.reason


def test_triage_skips_overqualified():
    rec = _record(fit="overqualified", preferred="small")
    verdict = triage_plan(rec, _worker(tier="frontier"))
    assert verdict.action is TriageAction.SKIP
    assert "overqualified" in verdict.reason


def test_triage_skips_lease_held_by_other_agent():
    rec = _record(owner="other-agent")
    verdict = triage_plan(rec, _worker(), agent_id="me")
    assert verdict.action is TriageAction.SKIP
    assert "other-agent" in verdict.reason


def test_triage_takes_good_fit():
    rec = _record(fit="good", preferred="mid")
    verdict = triage_plan(rec, _worker(tier="mid"))
    assert verdict.action is TriageAction.TAKE


def test_triage_takes_unknown_preferred():
    rec = _record(fit="unknown", preferred=None)
    verdict = triage_plan(rec, _worker(tier="mid"))
    assert verdict.action is TriageAction.TAKE


def test_triage_missing_goal_beats_deps_and_assignee_ordering():
    # parse_error is checked first, has_goal second — both independent of the
    # other checks so ordering never masks a hard reject with a softer reason.
    rec = _record(has_goal=False, deps_met=False, deps_unmet=("x",))
    verdict = triage_plan(rec, _worker())
    assert "Goal" in verdict.reason


def test_step_verify_cells_align_with_rows():
    from plan_parse import step_verify_cells

    plan = (
        "| # | Task | Verify by |\n|---|---|---|\n"
        "| 1 | a | `pytest -q` |\n| 2 | b | `rg a \\| wc` |\n\n"
        "| # | Other |\n|---|---|\n| 1 | c |\n"
    )
    assert step_verify_cells(plan) == ["`pytest -q`", "`rg a | wc`", None]


@pytest.mark.parametrize("cell", [
    "entry present",
    "step 1 test passes",
    "`pytest -q tests/x.py` fails",
    "tests in `tests/test_x.py` pass",
    "no `git push` happens",
    "`pytest -q && rm -rf build`",
    "`python x.py <plan>`",
])
def test_verify_commands_refuses_what_it_cannot_run(cell):
    from plan_parse import verify_commands

    commands, why = verify_commands(cell)
    assert commands == [] and why


def test_verify_commands_extracts_backticked_commands():
    from plan_parse import verify_commands

    commands, _ = verify_commands("`pytest -q` and `gen.py --id 'A|B'` exit 0; see `README`")
    assert commands == [["pytest", "-q"], ["gen.py", "--id", "A|B"]]


def test_steps_section_is_only_the_steps_heading():
    from plan_parse import steps_section

    plan = (
        "## Goal\ng\n\n## Steps\n| 1 | a |\n### detail\nx\n\n"
        "## Run report\n| 1 | a | failed |\n"
    )
    body = steps_section(plan)
    assert "| 1 | a |" in body and "### detail" in body
    assert "Run report" not in body and "failed" not in body


def test_steps_section_ignores_a_steps_heading_inside_a_fence():
    from plan_parse import steps_section

    plan = "```\n## Steps\n| 1 | quoted |\n```\n\n## Steps\n| 1 | real |\n"
    body = steps_section(plan)
    assert "real" in body and "quoted" not in body


def test_steps_section_without_a_heading_is_the_whole_plan():
    from plan_parse import steps_section

    assert steps_section("| 1 | a |\n") == "| 1 | a |\n"


def test_step_verify_cells_skip_run_report_rows():
    from plan_parse import step_verify_cells

    plan = (
        "## Steps\n| # | Task | Verify by |\n|---|---|---|\n"
        "| 1 | a | `pytest -q` |\n| 2 | b | `ruff check .` |\n\n"
        "## Run report\n| Step | Task | Status |\n|---|---|---|\n"
        "| 1 | a | failed |\n| 2 | b | not-run |\n"
    )
    assert step_verify_cells(plan) == ["`pytest -q`", "`ruff check .`"]


def test_steps_section_skips_steps_to_reproduce():
    from plan_parse import step_verify_cells, steps_section

    plan = (
        "# Bug\n\n## Steps to reproduce\n\n1. run x\n2. see y\n\n"
        "## Steps (table)\n\n| # | Task | Touches | Verify by | Route |\n"
        "|---|------|---------|-----------|-------|\n"
        "| 1 | fix a | a.py | `pytest a` | small |\n"
    )
    section = steps_section(plan)
    assert "run x" not in section
    assert "fix a" in section
    assert step_verify_cells(plan) == ["`pytest a`"]
