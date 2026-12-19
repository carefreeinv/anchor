from pathlib import Path

import pytest
from commit_prep import PARTIAL_COMMIT_PREFIX
from orchestrate import (
    already_implemented_paths,
    parse_task_touches,
    split_tasks,
    task_touches_denied_plans,
)


def test_split_tasks_from_steps_table():
    plan = (
        "## Steps\n"
        "| # | Task | Touches | Verify by | Route to |\n"
        "|---|------|---------|-----------|----------|\n"
        "| 1 | Add the endpoint | api.py | pytest -q | executor |\n"
        "| 2 | Update the docs | README.md | manual read | tuner |\n"
    )
    tasks = split_tasks(plan)
    assert len(tasks) == 2
    assert "Add the endpoint" in tasks[0]


def test_split_tasks_from_numbered_list():
    plan = "1. Do the first thing\n2. Do the second thing\n"
    assert split_tasks(plan) == ["Do the first thing", "Do the second thing"]


def test_split_tasks_empty_plan_raises_with_clear_message():
    with pytest.raises(ValueError, match="empty"):
        split_tasks("   \n\n")


def test_already_implemented_paths_when_feature_differs(tmp_path):
    import subprocess

    root = tmp_path / "r"
    root.mkdir()
    def git(*a):
        subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)

    git("init", "-b", "dev")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (root / "scripts").mkdir()
    (root / "scripts" / "orchestrate.py").write_text("old\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "base")
    git("checkout", "-b", "feature/demo")
    (root / "scripts" / "orchestrate.py").write_text("new\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "land")
    plan = (
        "## Steps\n"
        "| # | Task | Touches | Verify by | Route to |\n"
        "|---|------|---------|-----------|----------|\n"
        "| 1 | Split | `scripts/orchestrate.py` | pytest | mid |\n"
    )
    assert already_implemented_paths(root, plan) == ["scripts/orchestrate.py"]
    # A partial run's kept work is not a finished plan: the resume must execute.
    git("commit", "--allow-empty", "-m", f"{PARTIAL_COMMIT_PREFIX}demo")
    assert already_implemented_paths(root, plan) == []
    git("checkout", "dev")
    assert already_implemented_paths(root, plan) == []


def test_already_implemented_paths_requires_every_touches_path(tmp_path):
    import subprocess

    root = tmp_path / "r"
    root.mkdir()

    def git(*a):
        subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)

    git("init", "-b", "dev")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (root / "scripts").mkdir()
    (root / "scripts" / "orchestrate.py").write_text("old\n", encoding="utf-8")
    (root / "CHANGELOG.md").write_text("old\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "base")
    git("checkout", "-b", "feature/demo")
    (root / "scripts" / "orchestrate.py").write_text("new\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "land one")
    plan = (
        "## Steps\n"
        "| # | Task | Touches | Verify by | Route to |\n"
        "|---|------|---------|-----------|----------|\n"
        "| 1 | Split | `scripts/orchestrate.py` | pytest | mid |\n"
        "| 2 | Notes | `CHANGELOG.md` | read | mid |\n"
    )
    assert already_implemented_paths(root, plan) == []
    (root / "CHANGELOG.md").write_text("new\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "land two")
    assert already_implemented_paths(root, plan) == [
        "scripts/orchestrate.py",
        "CHANGELOG.md",
    ]
    empty = (
        "## Steps\n"
        "| # | Task | Touches | Verify by | Route to |\n"
        "|---|------|---------|-----------|----------|\n"
        "| 1 | Think | | pytest | mid |\n"
    )
    assert already_implemented_paths(root, empty) == []


def test_split_tasks_unrecognized_format_raises_with_preview():
    plan = "Sure! Here's what I'd do: first, refactor things; then ship it."
    with pytest.raises(ValueError, match="No tasks found") as exc_info:
        split_tasks(plan)
    assert "refactor things" in str(exc_info.value)


def test_parse_task_touches_table_row():
    assert parse_task_touches(
        "Parse backtick/bare paths | `anchor/cli.md` | unit | mid"
    ) == ["anchor/cli.md"]
    assert parse_task_touches(
        "Update notes | tests, CHANGELOG.md | pytest | mid"
    ) == ["tests", "CHANGELOG.md"]
    assert parse_task_touches(
        "Keep dotted path | scripts/foo.py | stamp | mid"
    ) == ["scripts/foo.py"]


def test_parse_task_touches_header_line():
    assert parse_task_touches("Touches: `api.py`, scripts/foo.py") == [
        "api.py",
        "scripts/foo.py",
    ]


def test_task_touches_denied_plans_hygiene_path():
    assert task_touches_denied_plans(
        "Drop the Status: line from "
        ".plans/completed/plan-release-tracking.local.md"
    )
    assert task_touches_denied_plans(
        "edit `scripts/foo.py` and `.plans/features/bar.md`"
    )
    assert not task_touches_denied_plans("rewrite scripts/plan_store.py")
    assert not task_touches_denied_plans("see the plans workflow")
    assert not task_touches_denied_plans("see .plans/README for process")


def test_execute_task_plans_touch_escalates_without_chat():
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT])
    result = execute_task(
        "Drop Status from .plans/completed/plan-release-tracking.local.md",
        "plan",
        fleet,
        verify_cmd=None,
        hold_on_fail=False,
    )
    assert result["status"] == "escalate"
    assert result["attempts"] == 1
    assert "EXECUTOR" in result["suggestion"]
    assert fleet.ep.calls == 0


def test_execute_task_mixed_product_and_plans_escalates():
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT])
    result = execute_task(
        "Update scripts/plan_store.py and `.plans/features/hygiene.md`",
        "plan",
        fleet,
        verify_cmd=None,
        hold_on_fail=False,
    )
    assert result["status"] == "escalate"
    assert fleet.ep.calls == 0


def test_execute_task_plans_touch_insist_still_chats():
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT])
    result = execute_task(
        "Drop Status from .plans/completed/x.local.md",
        "plan",
        fleet,
        verify_cmd=None,
        hold_on_fail=False,
        insist=True,
    )
    assert result["status"] == "ok"
    assert fleet.ep.calls == 1


class FakeEndpoint:
    def __init__(self, replies, quirks=None):
        self.replies = list(replies)
        self.name = "fake-ep"
        self.calls = 0
        self.quirks = quirks or {}
        self.last_messages = None

    def chat(self, messages, **kwargs):
        self.calls += 1
        self.last_messages = messages
        return self.replies.pop(0)


class FakeFleet:
    def __init__(self, replies, quirks=None):
        self.ep = FakeEndpoint(replies, quirks=quirks)

    def pick(self, role, effort=None):
        return self.ep


GOOD_OUTPUT = (
    "did the thing\n## Result\nok\n## How to verify\npytest -q\n"
    "## Deferred / concerns\nNone.\n"
)


def test_execute_task_refuses_swarm_on_mid_preferred_plan():
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT])
    fleet.ep.tier = "swarm"
    plan = "- **Preferred models:** small, mid\n## Goal\nwrap the board JSON\n"
    result = execute_task("wrap board JSON", plan, fleet, verify_cmd=None, hold_on_fail=False)
    assert result["status"] == "refused-fit"
    assert fleet.ep.calls == 0
    assert "underqualified" in result["message"]


def test_execute_task_insist_overrides_preferred_floor():
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT])
    fleet.ep.tier = "swarm"
    plan = "- **Preferred models:** mid\n"
    result = execute_task("do it", plan, fleet, verify_cmd=None, hold_on_fail=False, insist=True)
    assert result["status"] == "ok"
    assert fleet.ep.calls == 1


def test_execute_task_honors_suggest_escalate_without_burning_attempts():
    from orchestrate import execute_task

    fleet = FakeFleet(["SUGGEST-ESCALATE: claude:opus — architecture decision beyond this tier"])
    result = execute_task("pick a schema migration strategy", "plan", fleet,
                          verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "escalate"
    assert result["attempts"] == 1
    assert "claude:opus" in result["suggestion"]
    assert fleet.ep.calls == 1  # no retry burned on a declared poor fit


def test_execute_task_suggest_escalate_holds_in_detached_mode():
    from orchestrate import execute_task

    fleet = FakeFleet(["SUGGEST-ESCALATE: reasoner tier — hard concurrency bug"])
    result = execute_task("fix the race condition", "plan", fleet,
                          verify_cmd=None, hold_on_fail=True)

    assert result["status"] == "hold"


def test_execute_task_insist_overrides_fit_check():
    from orchestrate import execute_task

    fleet = FakeFleet([
        "SUGGEST-ESCALATE: bigger model — poor fit",
        GOOD_OUTPUT,
    ])
    result = execute_task("do it anyway", "plan", fleet,
                          verify_cmd=None, hold_on_fail=False, insist=True)

    assert result["status"] == "ok"
    assert result["attempts"] == 2
    assert fleet.ep.calls == 2


def test_execute_task_honors_suggest_downgrade_without_burning_attempts():
    from orchestrate import execute_task

    fleet = FakeFleet([
        "SUGGEST-DOWNGRADE: small — rename-only; local swarm is enough",
    ])
    result = execute_task("rename the helper file", "plan", fleet,
                          verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "escalate"
    assert result["attempts"] == 1
    assert "DOWNGRADE" in result["suggestion"].upper() or "small" in result["suggestion"]
    assert fleet.ep.calls == 1


def test_execute_task_insist_overrides_suggest_downgrade():
    from orchestrate import execute_task

    fleet = FakeFleet([
        "SUGGEST-DOWNGRADE: small — too easy",
        GOOD_OUTPUT,
    ])
    result = execute_task("do it here anyway", "plan", fleet,
                          verify_cmd=None, hold_on_fail=False, insist=True)

    assert result["status"] == "ok"
    assert result["attempts"] == 2
    assert fleet.ep.calls == 2


def test_execute_task_honors_suggest_reroute_without_burning_attempts():
    """Specialty-axis fit gate (mythos-core rule 11) — same no-retry contract as escalate."""
    from orchestrate import execute_task

    fleet = FakeFleet([
        "SUGGEST-REROUTE: coding-agent — leave multi-file software for a software-dev optimized model",
    ])
    result = execute_task("implement the auth middleware across three packages", "plan", fleet,
                          verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "escalate"
    assert result["attempts"] == 1
    assert "coding-agent" in result["suggestion"]
    assert fleet.ep.calls == 1


def test_execute_task_insist_overrides_suggest_reroute():
    from orchestrate import execute_task

    fleet = FakeFleet([
        "SUGGEST-REROUTE: coding-agent — wrong specialty",
        GOOD_OUTPUT,
    ])
    result = execute_task("do it anyway", "plan", fleet,
                          verify_cmd=None, hold_on_fail=False, insist=True)

    assert result["status"] == "ok"
    assert result["attempts"] == 2
    assert fleet.ep.calls == 2


RULE13_THEN_REROUTE = (
    "Goal restated? PASS\n"
    "Acceptance criteria present? PASS\n"
    "Files-in-scope listed? PASS\n"
    "Budget declared and fits (spec's ## Budget)? PASS\n"
    "Tier + specialty fit OK (rule 11: power escalate and/or specialty re-route)? FAIL\n"
    "Task small enough for this tier (rule 10)? PASS\n"
    "SUGGEST-REROUTE: coding-agent — leave multi-file software for a software-dev optimized model\n"
)

RULE13_THEN_DOWNGRADE = (
    "Goal restated? PASS\n"
    "Acceptance criteria present? PASS\n"
    "Files-in-scope listed? PASS\n"
    "Budget declared and fits (spec's ## Budget)? PASS\n"
    "Tier + specialty fit OK (rule 11: power escalate and/or specialty re-route)? PASS\n"
    "Task small enough for this tier (rule 10)? FAIL\n"
    "SUGGEST-DOWNGRADE: small — rename-only; local swarm is enough\n"
)


def test_fit_gate_line_finds_token_after_preflight():
    from orchestrate import fit_gate_line

    line = fit_gate_line(RULE13_THEN_REROUTE)
    assert line is not None and line.startswith("SUGGEST-REROUTE: coding-agent")
    buried = "\n".join(f"note {i}" for i in range(15))
    buried += "\nSUGGEST-REROUTE: coding-agent — too late\n"
    assert fit_gate_line(buried) is None


def test_fit_gate_line_finds_downgrade_token_after_preflight():
    from orchestrate import fit_gate_line

    line = fit_gate_line(RULE13_THEN_DOWNGRADE)
    assert line is not None and line.startswith("SUGGEST-DOWNGRADE: small")


def test_execute_task_honors_reroute_after_rule13_preflight():
    """Rule 13 prints six preflight lines then the token — must not FORMAT-retry."""
    from orchestrate import execute_task

    fleet = FakeFleet([RULE13_THEN_REROUTE])
    result = execute_task(
        "implement the auth middleware across three packages",
        "plan",
        fleet,
        verify_cmd=None,
        hold_on_fail=False,
    )

    assert result["status"] == "escalate"
    assert result["attempts"] == 1
    assert "coding-agent" in result["suggestion"]
    assert fleet.ep.calls == 1


def test_execute_task_honors_downgrade_after_rule13_preflight():
    """Same contract as reroute-after-preflight, but for the power/downgrade token."""
    from orchestrate import execute_task

    fleet = FakeFleet([RULE13_THEN_DOWNGRADE])
    result = execute_task(
        "rename the helper file",
        "plan",
        fleet,
        verify_cmd=None,
        hold_on_fail=False,
    )

    assert result["status"] == "escalate"
    assert result["attempts"] == 1
    assert "small" in result["suggestion"]
    assert fleet.ep.calls == 1


def test_execute_task_rejects_out_of_scope_before_tests(git_repo):
    """Out-of-scope worktree edit → failed-scope, and --verify never runs."""
    from pathlib import Path

    from orchestrate import execute_task
    from scope_gate import ScopeConfig

    marker = git_repo / "verify-ran.txt"
    scope = ScopeConfig(root=git_repo, in_scope=("README",))

    def write_secret():
        (git_repo / "secret.py").write_text("x = 1\n", encoding="utf-8")

    fleet = SideEffectFleet([(write_secret, GOOD_OUTPUT)])
    result = execute_task(
        "do the thing", "plan", fleet,
        verify_cmd=f"touch {marker}", hold_on_fail=False, scope=scope,
    )

    assert result["status"] == "failed-scope"
    assert "secret.py" in result["offending"]
    assert not Path(marker).exists()  # tests never ran on an out-of-scope diff
    assert fleet.ep.calls == 1  # not retried — routed back to planner


def test_execute_task_in_scope_runs_verify(git_repo):
    """In-scope changes pass the gate and proceed to --verify."""
    from pathlib import Path

    from orchestrate import execute_task
    from scope_gate import ScopeConfig

    marker = git_repo / "verify-ran.txt"
    scope = ScopeConfig(root=git_repo, in_scope=("README",))

    def write_readme():
        (git_repo / "README").write_text("edited in scope\n", encoding="utf-8")

    fleet = SideEffectFleet([(write_readme, GOOD_OUTPUT)])
    result = execute_task(
        "edit the readme", "plan", fleet,
        verify_cmd=f"touch {marker}", hold_on_fail=False, scope=scope,
    )

    assert result["status"] == "ok"
    assert Path(marker).exists()  # gate passed → verify ran


def test_assert_plan_file_allows_features_bugs_and_in_progress(tmp_path):
    from orchestrate import assert_plan_file_allowed

    for lane in ("features", "bugs", "in-progress"):
        p = tmp_path / ".plans" / lane / "foo.md"
        p.parent.mkdir(parents=True)
        p.write_text("# plan")
        assert_plan_file_allowed(p)  # no raise


def test_assert_plan_file_rejects_non_executable_lanes(tmp_path):
    from orchestrate import assert_plan_file_allowed

    for lane in ("drafts", "completed", "ambiguous", "blocked"):
        p = tmp_path / ".plans" / lane / "foo.md"
        p.parent.mkdir(parents=True)
        p.write_text("# plan")
        with pytest.raises(SystemExit, match=lane):
            assert_plan_file_allowed(p)


def test_assert_plan_file_allows_paths_outside_plans(tmp_path):
    from orchestrate import assert_plan_file_allowed

    p = tmp_path / "adhoc-plan.md"
    p.write_text("# plan")
    assert_plan_file_allowed(p)


class SideEffectEndpoint:
    """Fake endpoint whose chat() optionally performs a filesystem side effect
    before replying — models the executor agent editing its worktree."""

    name = "fake-ep"

    def __init__(self, replies):
        self.replies = list(replies)
        self.quirks: dict = {}  # real Endpoint always has one; budget gate reads it

    def chat(self, messages, **kwargs):
        self.last_messages = messages
        self.calls = getattr(self, "calls", 0) + 1
        side_effect, reply = self.replies.pop(0)
        if side_effect:
            side_effect()
        return reply


class SideEffectFleet:
    def __init__(self, replies):
        self.ep = SideEffectEndpoint(replies)

    def pick(self, role, effort=None):
        return self.ep


PLAN_TEXT = (
    "## Steps\n"
    "| # | Task | Touches | Verify by | Route to |\n"
    "|---|------|---------|-----------|----------|\n"
    "| 1 | say hello | README | none | mid |\n"
)


def _run_main(monkeypatch, git_repo, fleet, extra_args=()):
    import orchestrate

    out = git_repo / "run.json"
    monkeypatch.setattr(orchestrate, "Fleet", lambda *a, **k: fleet)
    monkeypatch.setattr(orchestrate, "load_prompt", lambda p: "PROMPT")
    monkeypatch.setattr(
        "sys.argv",
        ["orchestrate.py", "--goal", "greet", "--worktree", str(git_repo),
         "--out", str(out), *extra_args],
    )
    return out


def test_main_planner_product_write_hard_error_run_still_outputs(
    git_repo, monkeypatch
):
    """Planner phase writing a product file → hard error (exit 4), but the run
    continues to its plan/review output (the spec text is not lost)."""
    import json

    import orchestrate

    fleet = SideEffectFleet([
        # planner: illegally writes a product file alongside its plan text
        (lambda: (git_repo / "api.py").write_text("x = 1\n"), PLAN_TEXT),
        (lambda: (git_repo / "README").write_text("hello from executor\n"), GOOD_OUTPUT),
        (None, "review: ok"),  # critic
    ])
    out = _run_main(monkeypatch, git_repo, fleet)

    with pytest.raises(SystemExit) as exc_info:
        orchestrate.main()
    assert exc_info.value.code == orchestrate.ROLE_VIOLATION_EXIT

    run = json.loads(out.read_text())
    assert run["plan"] == PLAN_TEXT          # run continued to spec output
    assert run["review"] == "review: ok"
    assert [v["role"] for v in run["role_violations"]] == ["planner"]
    assert run["role_violations"][0]["offending"] == ["api.py"]
    assert any(e["event"] == "role-violation" for e in run["events"])
    assert any(e["event"] == "role-transition" for e in run["events"])


def test_main_executor_plans_write_fails_role(git_repo, monkeypatch):
    """Executor phase touching .plans/** → task marked failed-role, exit 4."""
    import json

    import orchestrate

    def executor_touches_plans():
        p = git_repo / ".plans" / "features" / "sneaky.md"
        p.parent.mkdir(parents=True)
        p.write_text("# widened my own mandate\n")

    fleet = SideEffectFleet([
        (None, PLAN_TEXT),                     # planner (clean)
        (executor_touches_plans, GOOD_OUTPUT),  # executor (illegal write)
        (None, "review: ok"),                  # critic
    ])
    out = _run_main(monkeypatch, git_repo, fleet)

    with pytest.raises(SystemExit) as exc_info:
        orchestrate.main()
    assert exc_info.value.code == orchestrate.ROLE_VIOLATION_EXIT

    run = json.loads(out.read_text())
    assert run["results"][0]["status"] == "failed-role"
    assert run["results"][0]["role_offending"] == [".plans/features/sneaky.md"]


def test_main_clean_run_has_no_violations_and_exits_zero(git_repo, monkeypatch):
    import json

    import orchestrate

    fleet = SideEffectFleet([
        (None, PLAN_TEXT),
        (lambda: (git_repo / "README").write_text("hello\n"), GOOD_OUTPUT),
        (None, "review: ok"),
    ])
    out = _run_main(monkeypatch, git_repo, fleet)

    orchestrate.main()  # no SystemExit

    run = json.loads(out.read_text())
    assert run["role_violations"] == []
    assert run["results"][0]["status"] == "ok"


def test_enforce_role_phase_ignores_preexisting_changes(git_repo):
    """Only writes made during the phase are attributed to the role."""
    from orchestrate import enforce_role_phase, snapshot_changes
    from roles import CRITIC

    (git_repo / "dirty.py").write_text("pre-existing\n")
    before = snapshot_changes(git_repo)

    events = []
    verdict = enforce_role_phase(CRITIC, git_repo, before, events)
    assert verdict.ok  # critic wrote nothing new; dirty.py not blamed
    assert events == []


def test_check_budget_ok_when_a_local_endpoint_has_no_max_context():
    from anchor_client import Endpoint
    from orchestrate import check_budget

    ep = Endpoint(name="unspecified-ep", tier="executor", base_url="http://127.0.0.1/v1",
                  model="m")
    ok, msg = check_budget("x" * 1_000_000, ep)
    assert ok
    assert msg == ""


def test_check_budget_holds_an_undeclared_remote_endpoint_to_the_default():
    from anchor_client import CHARS_PER_TOKEN, DEFAULT_REMOTE_MAX_CONTEXT, Endpoint
    from orchestrate import check_budget

    ep = Endpoint(name="hosted", tier="executor", base_url="https://api.example.com/v1",
                  model="m")
    ok, msg = check_budget("x" * (DEFAULT_REMOTE_MAX_CONTEXT * CHARS_PER_TOKEN), ep)
    assert not ok and "request limit" in msg


def test_check_budget_rejects_text_over_max_context():
    from anchor_client import Endpoint
    from orchestrate import check_budget

    ep = Endpoint(name="tiny-ep", tier="executor", base_url="http://x", model="m",
                  quirks={"max_context": 100})
    ok, msg = check_budget("x" * 10_000, ep)  # ~2500 estimated tokens >> 100
    assert not ok
    assert "tiny-ep" in msg
    assert "decomposed wrong" in msg


def test_check_budget_ok_when_text_fits_max_context():
    from anchor_client import Endpoint
    from orchestrate import check_budget

    ep = Endpoint(name="roomy-ep", tier="executor", base_url="http://x", model="m",
                  quirks={"max_context": 100_000})
    ok, msg = check_budget("x" * 100, ep)
    assert ok
    assert msg == ""


def test_execute_task_rejects_oversized_prompt_without_calling_endpoint():
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT], quirks={"max_context": 10})
    result = execute_task("do the thing", "plan", fleet, verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "failed-budget"
    assert "decomposed wrong" in result["message"]
    assert fleet.ep.calls == 0  # rejected before dispatch — never sent, never truncated


def test_execute_task_budget_rejection_holds_in_detached_mode_message_unchanged():
    from orchestrate import execute_task

    # Budget rejection is not a retryable/escalatable failure mode like SUGGEST-ESCALATE
    # or a failed verify — it always reports failed-budget regardless of hold_on_fail.
    fleet = FakeFleet([GOOD_OUTPUT], quirks={"max_context": 10})
    result = execute_task("do the thing", "plan", fleet, verify_cmd=None, hold_on_fail=True)

    assert result["status"] == "failed-budget"


# --- ledger rows carry the role verdict -------------------------------------
# A task can pass its verify step and still have written outside its role's
# allowed paths. The claimed-vs-actual ledger exists to measure claim accuracy,
# so a role-violating run must not be recorded as a clean, accurate claim.


def _ledger_rows(path):
    from fleet_metrics import load_outcomes

    return load_outcomes(path)


def test_role_violating_task_is_not_recorded_as_a_clean_claim(git_repo, monkeypatch):
    """Executor claims success, verify is absent, but it wrote into .plans/** —
    the ledger row must carry role_verdict='fail', not a bare accurate claim."""
    import orchestrate

    def executor_touches_plans():
        p = git_repo / ".plans" / "features" / "sneaky.md"
        p.parent.mkdir(parents=True)
        p.write_text("# widened my own mandate\n")

    ledger = git_repo / "outcomes.jsonl"
    fleet = SideEffectFleet([
        (None, PLAN_TEXT),                      # planner (clean)
        (executor_touches_plans, GOOD_OUTPUT),  # executor claims success
        (None, "review: ok"),                   # critic
    ])
    _run_main(monkeypatch, git_repo, fleet,
              extra_args=("--metrics-ledger", str(ledger)))

    with pytest.raises(SystemExit):
        orchestrate.main()

    rows = _ledger_rows(ledger)
    assert len(rows) == 1
    assert rows[0].claimed == "success"      # the model still claimed success
    assert rows[0].role_verdict == "fail"    # ...but the harness caught the write


# --- handoff → continuation --------------------------------------------------
# A task that outgrows its window becomes a planned continuation, not a truncated
# answer. The orchestrator (not the model) decides how many windows are allowed.


HANDOFF_TEXT = """# Handoff: big task

## Done
- [x] Wrote the parser — verified by `pytest -q` → pass

## Remaining

### 1. Serialize the rows

- Goal: stream report rows as CSV
- Files in scope: app/export.py
- Verify by: `pytest tests/test_export.py -q`

## Decisions made
- Streamed rather than buffered — reports can exceed memory

## Files touched
- `app/parse.py` — added the row parser

## Open concerns
- none
"""


class RecordingEndpoint(FakeEndpoint):
    """FakeEndpoint that keeps every user prompt it was dispatched."""

    def __init__(self, replies, quirks=None):
        super().__init__(replies, quirks=quirks)
        self.prompts: list[str] = []

    def chat(self, messages, **kwargs):
        self.prompts.append(messages[-1]["content"])
        return super().chat(messages, **kwargs)


class RecordingFleet:
    def __init__(self, replies, quirks=None):
        self.ep = RecordingEndpoint(replies, quirks=quirks)

    def pick(self, role, effort=None):
        return self.ep


def test_handoff_output_is_not_treated_as_a_format_failure():
    """A handoff has no '## Result' footer on purpose — it must not be retried."""
    from orchestrate import execute_task

    fleet = RecordingFleet([HANDOFF_TEXT])
    result = execute_task("big task", "plan", fleet, verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "handoff"
    assert result["attempts"] == 1
    assert fleet.ep.calls == 1  # no retry burned on a deliberate handoff
    assert result["handoff"].remaining[0].verify_by == "pytest tests/test_export.py -q"


def test_make_plan_injects_fleet_summary_never_raw_registry():
    """Planner needs routing awareness for 'Route to' hints, but only the generated
    summary — full endpoint detail (base_url, model) stays out of its context."""
    from anchor_client import Endpoint
    from orchestrate import make_plan

    class SummaryFleet(RecordingFleet):
        def __init__(self, replies):
            super().__init__(replies)
            self.endpoints = [Endpoint(
                name="h100-nemotron", tier="reasoner",
                base_url="http://10.0.1.11:8000/v1", model="nvidia/nemotron",
                quirks={"think_toggle": "nemotron", "max_context": 65536},
            )]
            self.roles = {}

    fleet = SummaryFleet(["## Steps\n| 1 | do it | x.py | pytest | executor |\n"])

    make_plan("do the thing", "some context", fleet)

    prompt = fleet.ep.prompts[0]
    assert "FLEET SUMMARY" in prompt
    assert "h100-nemotron" in prompt
    assert "reasoner" in prompt
    assert "http://10.0.1.11:8000/v1" not in prompt  # raw registry detail never pasted
    assert "nvidia/nemotron" not in prompt


def test_make_plan_omits_summary_block_for_fleet_without_endpoints():
    """A test double / minimal fleet with no .endpoints must not break make_plan."""
    from orchestrate import make_plan

    fleet = RecordingFleet(["## Steps\n| 1 | do it | x.py | pytest | executor |\n"])

    make_plan("do the thing", "some context", fleet)

    prompt = fleet.ep.prompts[0]
    assert "FLEET SUMMARY" not in prompt
    assert prompt.endswith("CONTEXT:\nsome context")


def test_undispatchable_handoff_gets_one_corrective_retry_then_escalates():
    """Remaining work with no Verify by is rejected — one retry, never a third."""
    from orchestrate import execute_task

    vague = HANDOFF_TEXT.replace("- Verify by: `pytest tests/test_export.py -q`\n", "")
    fleet = RecordingFleet([vague, vague])
    result = execute_task("big task", "plan", fleet, verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "escalate"
    assert fleet.ep.calls == 2  # MAX_ATTEMPTS: one corrective retry, then stop
    assert "Verify by" in fleet.ep.prompts[1]  # the retry carried the correction


def test_handoff_respawns_a_fresh_continuation_that_completes():
    """The oversized-task path: one handoff, one continuation, task completes."""
    from orchestrate import execute_with_continuations

    fleet = RecordingFleet([HANDOFF_TEXT, GOOD_OUTPUT])
    result = execute_with_continuations("big task", "plan", fleet,
                                        verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "ok"
    assert result["windows"] == 2
    assert [h["window"] for h in result["handoffs"]] == [1]

    continuation = fleet.ep.prompts[1]
    assert "CONTINUATION (window 2)" in continuation
    assert "big task" in continuation                    # original task restated
    assert "do NOT redo" in continuation
    assert "Wrote the parser" in continuation            # done work carried forward
    assert "Streamed rather than buffered" in continuation  # decisions carried forward
    assert "Serialize the rows" in continuation          # only remaining work dispatched


def test_third_respawn_is_refused_with_an_escalation_report():
    """Two respawns is the cap: a task still handing off is a decomposition error."""
    from orchestrate import execute_with_continuations

    fleet = RecordingFleet([HANDOFF_TEXT, HANDOFF_TEXT, HANDOFF_TEXT])
    result = execute_with_continuations("big task", "plan", fleet,
                                        verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "escalate"
    assert result["windows"] == 3
    assert "decomposed wrong" in result["message"]
    assert "back to the planner" in result["message"]
    assert fleet.ep.calls == 3  # no fourth window dispatched


def test_handoff_cap_holds_in_detached_mode():
    from orchestrate import execute_with_continuations

    fleet = RecordingFleet([HANDOFF_TEXT, HANDOFF_TEXT, HANDOFF_TEXT])
    result = execute_with_continuations("big task", "plan", fleet,
                                        verify_cmd=None, hold_on_fail=True)

    assert result["status"] == "hold"


def test_max_respawns_zero_escalates_on_the_first_handoff():
    from orchestrate import execute_with_continuations

    fleet = RecordingFleet([HANDOFF_TEXT, GOOD_OUTPUT])
    result = execute_with_continuations("big task", "plan", fleet, verify_cmd=None,
                                        hold_on_fail=False, max_respawns=0)

    assert result["status"] == "escalate"
    assert fleet.ep.calls == 1


def test_continuation_refusing_to_widen_scope_escalates_instead_of_dispatching(git_repo):
    """Scope smuggled into remaining work goes back to the planner, not to a worker."""
    from orchestrate import execute_with_continuations
    from scope_gate import ScopeConfig

    fleet = RecordingFleet([HANDOFF_TEXT, GOOD_OUTPUT])
    scope = ScopeConfig(root=git_repo, in_scope=("docs/",))  # app/export.py is outside it

    result = execute_with_continuations("big task", "plan", fleet, verify_cmd=None,
                                        hold_on_fail=False, scope=scope)

    assert result["status"] == "escalate"
    assert "app/export.py" in result["message"]
    assert "only shrink" in result["message"]
    assert fleet.ep.calls == 1  # continuation never dispatched


def test_handoff_events_are_logged_for_the_run_record():
    from orchestrate import execute_with_continuations

    events: list[dict] = []
    fleet = RecordingFleet([HANDOFF_TEXT, GOOD_OUTPUT])
    execute_with_continuations("big task", "plan", fleet, verify_cmd=None,
                               hold_on_fail=False, events=events)

    assert [e["event"] for e in events] == ["handoff"]
    assert events[0]["window"] == 1


# --- budget accounting drives the handoff, the model does not ----------------


def test_budget_pressure_is_none_only_for_an_undeclared_local_endpoint():
    from anchor_client import DEFAULT_REMOTE_MAX_CONTEXT, Endpoint, estimate_tokens
    from orchestrate import budget_pressure

    local = Endpoint(name="lan", tier="executor", base_url="http://127.0.0.1:8000/v1",
                     model="m")
    remote = Endpoint(name="hosted", tier="executor", base_url="https://api.example.com/v1",
                      model="m")
    assert budget_pressure("x" * 1000, local) is None
    assert budget_pressure("x" * 1000, remote) == pytest.approx(
        estimate_tokens("x" * 1000) / DEFAULT_REMOTE_MAX_CONTEXT)


def test_budget_pressure_is_the_fraction_of_the_declared_ceiling():
    from anchor_client import Endpoint, estimate_tokens
    from orchestrate import budget_pressure

    ep = Endpoint(name="ep", tier="executor", base_url="http://x", model="m",
                  quirks={"max_context": 100})
    assert budget_pressure("x" * 320, ep) == pytest.approx(estimate_tokens("x" * 320) / 100)


def test_dispatch_near_the_ceiling_attaches_the_handoff_directive(monkeypatch):
    import orchestrate

    monkeypatch.setattr(orchestrate, "HANDOFF_THRESHOLD", 0.0)
    fleet = RecordingFleet([GOOD_OUTPUT], quirks={"max_context": 1_000_000})
    orchestrate.execute_task("small task", "plan", fleet, verify_cmd=None, hold_on_fail=False)

    assert "BUDGET NOTICE" in fleet.ep.prompts[0]
    assert "anchor/templates/handoff.md" in fleet.ep.prompts[0]


def test_dispatch_below_the_threshold_attaches_nothing():
    from orchestrate import execute_task

    fleet = RecordingFleet([GOOD_OUTPUT], quirks={"max_context": 1_000_000})
    execute_task("small task", "plan", fleet, verify_cmd=None, hold_on_fail=False)

    assert "BUDGET NOTICE" not in fleet.ep.prompts[0]


def test_clean_task_records_role_verdict_pass(git_repo, monkeypatch):
    import orchestrate

    ledger = git_repo / "outcomes.jsonl"
    fleet = SideEffectFleet([
        (None, PLAN_TEXT),     # planner
        (lambda: (git_repo / "README").write_text("hello\n"), GOOD_OUTPUT),
        (None, "review: ok"),  # critic
    ])
    _run_main(monkeypatch, git_repo, fleet,
              extra_args=("--metrics-ledger", str(ledger)))

    orchestrate.main()  # clean run: no SystemExit

    rows = _ledger_rows(ledger)
    assert len(rows) == 1
    assert rows[0].role_verdict == "pass"


def test_a_conforming_result_quoting_the_template_is_not_a_handoff():
    """A task whose job is to edit the handoff template must still finish."""
    from orchestrate import execute_with_continuations

    fleet = RecordingFleet([GOOD_OUTPUT + "\n" + HANDOFF_TEXT])
    result = execute_with_continuations("edit the handoff template", "plan", fleet,
                                        verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "ok"          # not spun into a continuation
    assert fleet.ep.calls == 1


def test_budget_check_accounts_for_the_directive_it_will_append(monkeypatch):
    """The directive used to be added after the check that said the prompt fits."""
    import orchestrate

    monkeypatch.setattr(orchestrate, "HANDOFF_THRESHOLD", 0.0)
    monkeypatch.setattr(orchestrate, "load_prompt", lambda p: "SYS")
    # Ceiling sits between the bare prompt and the prompt+directive.
    bare = orchestrate.estimate_tokens("SYS" + "PLAN (context only):\nplan\n\n"
                                       "YOUR SINGLE TASK:\ntask")
    ceiling = bare + 10
    fleet = RecordingFleet([GOOD_OUTPUT], quirks={"max_context": ceiling})

    result = orchestrate.execute_task("task", "plan", fleet, verify_cmd=None,
                                      hold_on_fail=False)

    assert result["status"] == "failed-budget"
    assert fleet.ep.calls == 0  # refused rather than dispatched over the ceiling


def test_budget_pressure_is_total_on_odd_ceilings():
    from anchor_client import Endpoint
    from orchestrate import budget_pressure

    for ceiling in ("0", "abc", -5, 0):
        local = Endpoint(name="odd", tier="executor", base_url="http://127.0.0.1/v1",
                         model="m", quirks={"max_context": ceiling})
        remote = Endpoint(name="odd", tier="executor", base_url="https://api.example.com/v1",
                          model="m", quirks={"max_context": ceiling})
        assert budget_pressure("x" * 100, local) is None  # no number to divide by
        assert budget_pressure("x" * 100, remote) is not None  # the remote default


def test_zero_max_respawns_escalates_without_hitting_the_unreachable_assert():
    import orchestrate

    fleet = RecordingFleet([HANDOFF_TEXT, GOOD_OUTPUT])
    result = orchestrate.execute_with_continuations(
        "big task", "plan", fleet, verify_cmd=None, hold_on_fail=False, max_respawns=0)

    assert result["status"] == "escalate"   # no AssertionError("unreachable")


class TopTierEndpoint:
    """Fake single-tier ('frontier') endpoint whose replies serve every role in
    dispatch order, like SideEffectFleet — but exposes model/tier/.endpoints so
    the harness stop condition can introspect it for escalation/human-report."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.name = "frontier-ep"
        self.model = "frontier-model"
        self.tier = "frontier"
        self.quirks: dict = {}
        self.calls = 0

    def chat(self, messages, **kwargs):
        self.calls += 1
        return self.replies.pop(0)


class TopTierFleet:
    def __init__(self, replies):
        self.ep = TopTierEndpoint(replies)
        self.endpoints = [self.ep]

    def pick(self, role, effort=None):
        return self.ep


def test_human_report_is_written_to_disk_for_top_tier_exhaustion(git_repo, monkeypatch):
    """Two prior failures at the fleet's only (and therefore top available) tier
    means the third dispatch never happens — main() generates and persists a
    structured report file itself, since the model never got a chance to."""
    import json
    from pathlib import Path

    import orchestrate
    from fleet_metrics import record_task_outcome

    task_text = split_tasks(PLAN_TEXT)[0]
    ledger = git_repo / "var" / "fleet-metrics" / "outcomes.jsonl"
    for i in range(2):
        record_task_outcome(
            output="## Result\nfailed\n## How to verify\nn/a\n",
            verify_exit=1, model="frontier-model", tier="frontier", task=task_text,
            ledger_path=ledger, timestamp=float(i),
        )

    # planner call → PLAN_TEXT; executor call is refused before dispatch; critic call → verdict
    fleet = TopTierFleet([PLAN_TEXT])
    out = _run_main(monkeypatch, git_repo, fleet)

    with pytest.raises(SystemExit) as exc:
        orchestrate.main()  # human-report is not a role violation (exit 4)
    assert exc.value.code == orchestrate.FAILED_NOOP_EXIT  # no task ok

    assert fleet.ep.calls == 1  # planner only; critic skipped (0 ok / human-report)

    run = json.loads(out.read_text())
    assert run["results"][0]["status"] == "human-report"
    report_path = Path(run["results"][0]["report_path"])
    assert report_path.is_file()
    text = report_path.read_text(encoding="utf-8")
    assert "## Tried" in text
    assert "## Observed" in text
    assert "## Hypothesis" in text
    assert any(e["event"] == "human-report" for e in run["events"])


def test_continuation_completes_with_a_passing_verify_command(git_repo):
    """The plan's Done when: handoff → continuation → verification actually green."""
    from pathlib import Path

    from orchestrate import execute_with_continuations

    marker = git_repo / "verified.txt"
    fleet = RecordingFleet([HANDOFF_TEXT, GOOD_OUTPUT])

    result = execute_with_continuations("big task", "plan", fleet,
                                        verify_cmd=f"touch {marker}", hold_on_fail=False)

    assert result["status"] == "ok"
    assert result["windows"] == 2
    assert Path(marker).exists()   # the continuation's verify ran, and passed


STALL_FOOTER = (
    "## Result\n"
    "Will produce after executing step 1\n"
    "## How to verify\n"
    "pytest -q\n"
    "## Deferred / concerns\n"
    "None at this time\n"
)

EXAMINE_FOOTER = (
    "## Result\n"
    "Let me examine the relevant files first.\n"
    "## How to verify\n"
    "Check current state of the files\n"
    "## Deferred / concerns\n"
    "None initially\n"
)


def test_execute_task_noop_worktree_is_not_ok_even_if_verify_passes(git_repo):
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT, GOOD_OUTPUT])
    result = execute_task(
        "do the thing",
        "plan",
        fleet,
        verify_cmd="true",
        hold_on_fail=False,
        worktree=git_repo,
    )
    assert result["status"] == "failed-noop"
    assert result["attempts"] == 2
    assert fleet.ep.calls == 2


def test_execute_task_placeholder_result_is_not_ok(git_repo):
    from orchestrate import execute_task

    fleet = FakeFleet([STALL_FOOTER, EXAMINE_FOOTER])
    result = execute_task(
        "do the thing",
        "plan",
        fleet,
        verify_cmd="true",
        hold_on_fail=False,
        worktree=git_repo,
    )
    assert result["status"] != "ok"
    assert fleet.ep.calls == 2


def test_execute_task_write_then_verify_still_ok(git_repo):
    from orchestrate import execute_task

    def write_readme():
        (git_repo / "README").write_text("edited\n", encoding="utf-8")

    fleet = SideEffectFleet([(write_readme, GOOD_OUTPUT)])
    result = execute_task(
        "edit readme",
        "plan",
        fleet,
        verify_cmd="true",
        hold_on_fail=False,
        worktree=git_repo,
    )
    assert result["status"] == "ok"


def test_main_all_noop_exits_nonzero_and_zero_ok_count(git_repo, monkeypatch):
    import json

    import orchestrate

    fleet = SideEffectFleet([
        (None, PLAN_TEXT),
        (None, GOOD_OUTPUT),
        (None, GOOD_OUTPUT),
    ])
    out = _run_main(monkeypatch, git_repo, fleet)
    with pytest.raises(SystemExit) as exc:
        orchestrate.main()
    assert exc.value.code == orchestrate.FAILED_NOOP_EXIT
    run = json.loads(out.read_text())
    assert run["results"][0]["status"] == "failed-noop"
    assert sum(r["status"] == "ok" for r in run["results"]) == 0
    assert run["review"].startswith("critic skipped: 0/")
    assert "failed-noop" in run["review"]
    assert fleet.ep.calls == 3  # planner + two executor retries; no critic


PLAN_ESCALATE = (
    "## Steps\n"
    "| # | Task | Touches | Verify by | Route to |\n"
    "|---|------|---------|-----------|----------|\n"
    "| 1 | Drop Status from .plans/completed/x.local.md | "
    ".plans/completed/x.local.md | none | mid |\n"
)

PLAN_MIXED = (
    "## Steps\n"
    "| # | Task | Touches | Verify by | Route to |\n"
    "|---|------|---------|-----------|----------|\n"
    "| 1 | say hello | README | none | mid |\n"
    "| 2 | Drop Status from .plans/completed/x.local.md | "
    ".plans/completed/x.local.md | none | mid |\n"
)


def test_main_all_escalate_exits_nonzero(git_repo, monkeypatch):
    import json

    import orchestrate

    fleet = SideEffectFleet([
        (None, PLAN_ESCALATE),
    ])
    out = _run_main(monkeypatch, git_repo, fleet)
    with pytest.raises(SystemExit) as exc:
        orchestrate.main()
    assert exc.value.code == orchestrate.FAILED_NOOP_EXIT
    run = json.loads(out.read_text())
    assert run["results"][0]["status"] == "escalate"
    assert sum(r["status"] == "ok" for r in run["results"]) == 0
    assert run["review"].startswith("critic skipped: 0/")
    assert "escalate" in run["review"]
    assert fleet.ep.calls == 1  # planner only; critic not chatted


def test_main_mixed_ok_and_escalate_exits_nonzero_but_still_reviews(
    git_repo, monkeypatch, capsys
):
    import json

    import orchestrate

    fleet = SideEffectFleet([
        (None, PLAN_MIXED),
        (lambda: (git_repo / "README").write_text("hello\n"), GOOD_OUTPUT),
        (None, "review: ok"),
    ])
    out = _run_main(monkeypatch, git_repo, fleet)
    with pytest.raises(SystemExit) as exc:
        orchestrate.main()
    assert exc.value.code == orchestrate.PARTIAL_RUN_EXIT
    assert "1/2 task(s) not ok (escalate)" in capsys.readouterr().err
    run = json.loads(out.read_text())
    statuses = [r["status"] for r in run["results"]]
    assert "ok" in statuses
    assert "escalate" in statuses
    assert run["review"] == "review: ok"
    assert fleet.ep.calls == 3  # planner + ok executor + critic (mixed still reviews)


def test_main_all_escalate_insist_still_skips_critic(git_repo, monkeypatch):
    import json

    import orchestrate

    fleet = SideEffectFleet([
        (None, PLAN_ESCALATE),
        (None, GOOD_OUTPUT),
        (None, GOOD_OUTPUT),
    ])
    out = _run_main(monkeypatch, git_repo, fleet, extra_args=("--insist",))
    with pytest.raises(SystemExit) as exc:
        orchestrate.main()
    assert exc.value.code == orchestrate.FAILED_NOOP_EXIT
    run = json.loads(out.read_text())
    assert run["review"].startswith("critic skipped: 0/")
    assert "review: ok" not in run["review"]
    assert fleet.ep.calls == 3  # planner + executor retries; critic still skipped


APPLY_OUTPUT = (
    "--- a/README\n"
    "+++ b/README\n"
    "@@ -1 +1 @@\n"
    "-hi\n"
    "+applied from chat\n"
    "## Result\n"
    "changed README\n"
    "## How to verify\n"
    "cat README\n"
    "## Deferred / concerns\n"
    "None.\n"
)


def test_execute_task_applies_unified_diff_then_verify(git_repo):
    from pathlib import Path

    from orchestrate import execute_task

    marker = git_repo / "verify-ran.txt"
    fleet = FakeFleet([APPLY_OUTPUT])
    result = execute_task(
        "edit readme",
        "plan",
        fleet,
        verify_cmd=f"touch {marker}",
        hold_on_fail=False,
        worktree=git_repo,
    )
    assert result["status"] == "ok"
    assert (git_repo / "README").read_text(encoding="utf-8") == "applied from chat\n"
    assert Path(marker).exists()


def test_execute_task_footer_only_with_worktree_is_failed_noop(git_repo):
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT, GOOD_OUTPUT])
    result = execute_task(
        "edit readme",
        "plan",
        fleet,
        verify_cmd="true",
        hold_on_fail=False,
        worktree=git_repo,
    )
    assert result["status"] == "failed-noop"
    assert (git_repo / "README").read_text(encoding="utf-8") == "hi\n"


FENCE_OUTPUT = (
    "```README\n"
    "applied from fence\n"
    "```\n"
    "## Result\n"
    "changed README\n"
    "## How to verify\n"
    "cat README\n"
    "## Deferred / concerns\n"
    "None.\n"
)


FENCE_NO_FOOTER = (
    "```README\n"
    "applied from fence without footer\n"
    "```\n"
)


def test_execute_task_applies_fence_without_footer(git_repo):
    from pathlib import Path

    from orchestrate import execute_task

    marker = git_repo / "verify-ran.txt"
    fleet = FakeFleet([FENCE_NO_FOOTER])
    result = execute_task(
        "edit readme",
        "plan",
        fleet,
        verify_cmd=f"touch {marker}",
        hold_on_fail=False,
        worktree=git_repo,
    )
    assert result["status"] == "ok"
    assert (git_repo / "README").read_text(encoding="utf-8") == "applied from fence without footer\n"
    assert Path(marker).exists()
    assert fleet.ep.calls == 1


def test_execute_task_prose_without_footer_still_format_retries(git_repo):
    from orchestrate import execute_task

    fleet = FakeFleet(["I will edit README now.", "still no patch and no footer"])
    result = execute_task(
        "edit readme",
        "plan",
        fleet,
        verify_cmd="true",
        hold_on_fail=False,
        worktree=git_repo,
    )
    assert result["status"] == "escalate"
    assert all(h.startswith("FORMAT:") for h in result["history"])
    assert (git_repo / "README").read_text(encoding="utf-8") == "hi\n"
    assert fleet.ep.calls == 2


EXPLORE_ONLY = (
    "Goal restated? PASS\n"
    "Acceptance criteria present? PASS\n"
    "Files-in-scope listed? PASS\n"
    "Budget declared and fits (spec's ## Budget)? PASS\n"
    "Tier + specialty fit OK (rule 11: power escalate and/or specialty re-route)? PASS\n"
    "Task small enough for this tier (rule 10)? PASS\n"
    "```bash\n"
    "cat mcp/project-orchestrator/server.py\n"
    "ls scripts\n"
    "```\n"
    "## Result\n"
    "inspected files\n"
    "## How to verify\n"
    "n/a\n"
    "## Deferred / concerns\n"
    "none\n"
)


def test_execute_task_explore_only_is_one_failed_noop(git_repo):
    from orchestrate import execute_task

    fleet = FakeFleet([EXPLORE_ONLY, GOOD_OUTPUT])
    result = execute_task(
        "edit readme",
        "plan",
        fleet,
        verify_cmd="true",
        hold_on_fail=False,
        worktree=git_repo,
    )
    assert result["status"] == "failed-noop"
    assert result["attempts"] == 1
    assert fleet.ep.calls == 1
    assert any(h.startswith("NOOP: explore-only") for h in result["history"])
    assert (git_repo / "README").read_text(encoding="utf-8") == "hi\n"


def test_execute_task_applies_fenced_file_then_verify(git_repo):
    from pathlib import Path

    from orchestrate import execute_task

    marker = git_repo / "verify-ran.txt"
    fleet = FakeFleet([FENCE_OUTPUT])
    result = execute_task(
        "edit readme",
        "plan",
        fleet,
        verify_cmd=f"touch {marker}",
        hold_on_fail=False,
        worktree=git_repo,
    )
    assert result["status"] == "ok"
    assert (git_repo / "README").read_text(encoding="utf-8") == "applied from fence\n"
    assert Path(marker).exists()


def test_execute_task_injects_touches_file_body(tmp_path):
    from orchestrate import FILES_INJECT_HEADER, execute_task

    (tmp_path / "README").write_text("hi\n", encoding="utf-8")
    fleet = FakeFleet([GOOD_OUTPUT, GOOD_OUTPUT])
    execute_task(
        "say hello | README | none | mid",
        "plan",
        fleet,
        verify_cmd=None,
        hold_on_fail=False,
        worktree=tmp_path,
    )
    user = fleet.ep.last_messages[1]["content"]
    assert FILES_INJECT_HEADER in user
    assert "--- README ---" in user
    assert "hi\n" in user


def test_execute_task_omits_secret_and_plans_touches(tmp_path):
    from orchestrate import execute_task

    (tmp_path / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (tmp_path / ".plans").mkdir()
    (tmp_path / ".plans" / "foo.md").write_text("nope\n", encoding="utf-8")
    (tmp_path / "README").write_text("ok\n", encoding="utf-8")
    fleet = FakeFleet([GOOD_OUTPUT, GOOD_OUTPUT])
    execute_task(
        "edit | README, .env, .plans/foo.md | none | mid",
        "plan",
        fleet,
        verify_cmd=None,
        hold_on_fail=False,
        worktree=tmp_path,
    )
    user = fleet.ep.last_messages[1]["content"]
    assert "--- README ---" in user
    assert "ok\n" in user
    assert "SECRET=1" not in user
    assert "nope" not in user
    assert "[omitted: .env (secret)]" in user
    assert "[omitted: .plans/foo.md (plans-deny)]" in user


def test_execute_task_drops_over_budget_touches_files(tmp_path, monkeypatch):
    from orchestrate import FILES_INJECT_HEADER, execute_task

    monkeypatch.setattr("orchestrate.load_prompt", lambda *a, **k: "sys")
    (tmp_path / "README").write_text("hi\n", encoding="utf-8")
    (tmp_path / "BIG.txt").write_text("B" * 20_000, encoding="utf-8")
    fleet = FakeFleet(
        [GOOD_OUTPUT, GOOD_OUTPUT],
        quirks={"max_context": 2000},
    )
    result = execute_task(
        "edit | README, BIG.txt | none | mid",
        "plan",
        fleet,
        verify_cmd=None,
        hold_on_fail=False,
        worktree=tmp_path,
    )
    assert result["status"] != "failed-budget"
    user = fleet.ep.last_messages[1]["content"]
    assert FILES_INJECT_HEADER in user
    assert "--- README ---" in user
    assert "hi\n" in user
    assert "B" * 1000 not in user
    assert "[omitted: BIG.txt (over budget)]" in user


PLAN_WITH_CONTEXT = """# Plan: x

## Likely touch points
- `tests/new_test.py` \u2014 new test file (pattern: `docs/pattern.md`)
- `docs/readme.md`, `docs/pattern.md: helper()` \u2014 read only
- prose without a path

## Goal
g
"""


def test_parse_plan_context_paths_reads_touch_points_minus_touches():
    from orchestrate import parse_plan_context_paths

    got = parse_plan_context_paths(PLAN_WITH_CONTEXT, exclude=["tests/new_test.py"])
    assert got == ["docs/pattern.md", "docs/readme.md"]
    assert parse_plan_context_paths("# no section\n") == []


def test_execute_task_injects_plan_context_files_read_only(tmp_path):
    from orchestrate import CONTEXT_INJECT_HEADER, execute_task

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "pattern.md").write_text("PATTERN-BODY\n", encoding="utf-8")
    (tmp_path / "docs" / "readme.md").write_text("README-BODY\n", encoding="utf-8")
    fleet = FakeFleet([GOOD_OUTPUT, GOOD_OUTPUT])
    execute_task(
        "write test | tests/new_test.py | none | mid",
        PLAN_WITH_CONTEXT,
        fleet,
        verify_cmd=None,
        hold_on_fail=False,
        worktree=tmp_path,
    )
    user = fleet.ep.last_messages[1]["content"]
    assert CONTEXT_INJECT_HEADER in user
    assert "--- docs/pattern.md ---" in user and "PATTERN-BODY" in user
    assert "--- docs/readme.md ---" in user and "README-BODY" in user


def test_excerpt_context_file_keeps_relevant_hunk_only():
    from orchestrate import excerpt_context_file

    filler = "".join(f"filler line {i}\n" for i in range(400))
    text = filler + "## Usage\n\n| Invocation | Behavior |\n|---|---|\n| `/review` | the row |\n\n" + filler
    got = excerpt_context_file(text, "Pull the `/review` Usage row", budget=600)
    assert "| `/review` | the row |" in got and "## Usage" in got
    assert "lines omitted]" in got
    assert len(got) < 800
    small = "tiny file\n"
    assert excerpt_context_file(small, "anything `x`") == small
    assert excerpt_context_file(text, "no matching words here", budget=600) == text


def test_excerpt_context_file_uses_named_symbol():
    from orchestrate import excerpt_context_file, parse_plan_context_symbols

    assert parse_plan_context_symbols(PLAN_WITH_CONTEXT) == {"docs/pattern.md": ["helper"]}
    body = "".join(f"x{i} = {i}\n" for i in range(300)) + "def helper():\n    return 1\n"
    got = excerpt_context_file(body, "do it", ["helper"], budget=300)
    assert "def helper():" in got and "x0 = 0" not in got


def test_execute_task_sends_context_hunk_not_whole_file(tmp_path):
    from orchestrate import execute_task

    (tmp_path / "docs").mkdir()
    filler = "".join(f"filler line {i}\n" for i in range(600))
    (tmp_path / "docs" / "pattern.md").write_text(
        filler + "## Usage\n| `/review` | THE-ROW |\n" + filler, encoding="utf-8")
    fleet = FakeFleet([GOOD_OUTPUT, GOOD_OUTPUT])
    execute_task(
        "pull the `/review` Usage row | tests/new_test.py | none | mid",
        PLAN_WITH_CONTEXT, fleet, verify_cmd=None, hold_on_fail=False, worktree=tmp_path,
    )
    user = fleet.ep.last_messages[1]["content"]
    assert "THE-ROW" in user
    assert "filler line 300" not in user or "filler line 0\n" not in user
    assert "lines omitted]" in user


def test_large_touches_file_is_sent_as_hunks_with_a_diff_only_notice(tmp_path):
    from orchestrate import execute_task

    filler = "".join(f"filler line {i}\n" for i in range(5000))
    (tmp_path / "big.md").write_text(
        "# Title\n" + filler + "TARGET-LINE needle here\n" + filler, encoding="utf-8")
    fleet = FakeFleet([GOOD_OUTPUT, GOOD_OUTPUT])
    execute_task(
        "edit the `needle` line | big.md | none | mid",
        "plan", fleet, verify_cmd=None, hold_on_fail=False, worktree=tmp_path,
    )
    user = fleet.ep.last_messages[1]["content"]
    assert "TARGET-LINE needle here" in user
    assert "[excerpt of big.md:" in user and "unified diff" in user
    assert "lines omitted]" in user
    assert len(user) < 20_000


def test_touches_file_without_a_term_match_falls_back_to_its_head(tmp_path):
    from orchestrate import excerpt_context_file

    text = "".join(f"row {i}\n" for i in range(5000))
    got = excerpt_context_file(text, "add an entry", budget=500, head_fallback=True)
    assert got.startswith("row 0\n") and "lines omitted]" in got and len(got) < 700
    one_line = "B" * 5000
    assert len(excerpt_context_file(one_line, "x", budget=500, head_fallback=True)) < 700


def test_edit_format_example_is_not_a_copyable_placeholder():
    from apply_executor_diff import EDIT_FORMAT

    assert "\n context\n" not in EDIT_FORMAT and "-old line" not in EDIT_FORMAT
    assert "never invent context" in EDIT_FORMAT


def test_empty_assistant_text_fails_the_task_instead_of_crashing(tmp_path):
    from anchor_client import EmptyAssistantText
    from orchestrate import execute_task

    class Boom(FakeFleet):
        def pick(self, role, effort=None):
            ep = super().pick(role)

            def chat(*a, **k):
                raise EmptyAssistantText("fake-ep: empty assistant content (finish_reason='length')")

            ep.chat = chat
            return ep

    result = execute_task(
        "edit | README | none | mid", "plan", Boom([GOOD_OUTPUT]),
        verify_cmd=None, hold_on_fail=False, worktree=tmp_path,
    )
    assert result["status"] == "failed-noop"
    assert all(h.startswith("NOOP: empty reply") for h in result["history"])


class NamedEndpoint:
    def __init__(self, name, replies, *, model="m"):
        self.name = name
        self.replies = list(replies)
        self.calls = 0
        self.quirks = {}
        self.base_url = f"http://{name}/v1"
        self.model = model
        self.tier = "executor"
        self.aliases: list[str] = []

    def chat(self, messages, **kwargs):
        self.calls += 1
        item = self.replies.pop(0)
        if isinstance(item, tuple):
            fn, text = item
            if fn:
                fn()
            return text
        return item


class RosterFleet:
    def __init__(self, *, planner, executors, critic):
        self.planner = planner
        self.executors = list(executors)
        self.critic = critic

    def pick(self, role, effort=None):
        if role == "planner":
            return self.planner
        if role == "critic":
            return self.critic
        return self.executors[0]

    def lookup(self, name):
        for ep in (self.planner, self.critic, *self.executors):
            if ep.name == name:
                return ep
        raise LookupError(name)

    def executor_candidates(self, effort=None):
        return list(self.executors)


BAD_EXEC = "not a patch and no footer\n"


def test_main_failover_second_executor_ok(git_repo, monkeypatch):
    import json

    import orchestrate

    planner = NamedEndpoint("planner", [PLAN_TEXT], model="p")
    first = NamedEndpoint("ep-a", [BAD_EXEC, BAD_EXEC], model="a")

    def write_readme():
        (git_repo / "README").write_text("from-b\n")

    second = NamedEndpoint("ep-b", [(write_readme, GOOD_OUTPUT)], model="b")
    critic = NamedEndpoint("critic", ["review: ok"], model="c")
    fleet = RosterFleet(
        planner=planner, executors=[first, second], critic=critic,
    )
    out = _run_main(monkeypatch, git_repo, fleet)
    orchestrate.main()
    run = json.loads(out.read_text())
    assert sum(r["status"] == "ok" for r in run["results"]) >= 1
    assert run["review"] == "review: ok"
    assert first.calls == 2
    assert second.calls == 1
    assert critic.calls == 1
    assert planner.calls == 1


def test_main_no_failover_does_not_try_second(git_repo, monkeypatch):
    import json

    import orchestrate

    planner = NamedEndpoint("planner", [PLAN_TEXT], model="p")
    first = NamedEndpoint("ep-a", [BAD_EXEC, BAD_EXEC], model="a")
    second = NamedEndpoint("ep-b", [GOOD_OUTPUT], model="b")
    critic = NamedEndpoint("critic", ["review: ok"], model="c")
    fleet = RosterFleet(
        planner=planner, executors=[first, second], critic=critic,
    )
    out = _run_main(monkeypatch, git_repo, fleet, extra_args=("--no-failover",))
    with pytest.raises(SystemExit) as exc:
        orchestrate.main()
    assert exc.value.code == orchestrate.FAILED_NOOP_EXIT
    run = json.loads(out.read_text())
    assert run["review"].startswith("critic skipped: 0/")
    assert second.calls == 0
    assert critic.calls == 0


def test_main_failed_scope_does_not_failover(git_repo, monkeypatch):
    import json

    import orchestrate

    spec = git_repo / "spec.md"
    spec.write_text("## Files in scope\n- README\n", encoding="utf-8")

    planner = NamedEndpoint("planner", [PLAN_TEXT], model="p")

    def write_secret():
        (git_repo / "secret.py").write_text("x = 1\n", encoding="utf-8")

    first = NamedEndpoint("ep-a", [(write_secret, GOOD_OUTPUT)], model="a")
    second = NamedEndpoint("ep-b", [GOOD_OUTPUT], model="b")
    critic = NamedEndpoint("critic", ["review: ok"], model="c")
    fleet = RosterFleet(
        planner=planner, executors=[first, second], critic=critic,
    )
    out = _run_main(
        monkeypatch, git_repo, fleet,
        extra_args=("--scope-spec", str(spec)),
    )
    with pytest.raises(SystemExit) as exc:
        orchestrate.main()
    run = json.loads(out.read_text())
    assert run["results"][0]["status"] == "failed-scope"
    assert second.calls == 0
    assert critic.calls == 0
    assert exc.value.code in (
        orchestrate.FAILED_NOOP_EXIT, orchestrate.ROLE_VIOLATION_EXIT,
    )


def test_main_failover_all_noop_exits_2(git_repo, monkeypatch):
    import json

    import orchestrate

    planner = NamedEndpoint("planner", [PLAN_TEXT], model="p")
    first = NamedEndpoint("ep-a", [BAD_EXEC, BAD_EXEC], model="a")
    second = NamedEndpoint("ep-b", [BAD_EXEC, BAD_EXEC], model="b")
    critic = NamedEndpoint("critic", ["review: ok"], model="c")
    fleet = RosterFleet(
        planner=planner, executors=[first, second], critic=critic,
    )
    out = _run_main(monkeypatch, git_repo, fleet)
    with pytest.raises(SystemExit) as exc:
        orchestrate.main()
    assert exc.value.code == orchestrate.FAILED_NOOP_EXIT
    run = json.loads(out.read_text())
    assert run["review"].startswith("critic skipped: 0/")
    assert first.calls == 2
    assert second.calls == 2
    assert critic.calls == 0


def test_noop_retry_mentions_fence_and_unified_diff():
    import inspect

    import orchestrate

    src = inspect.getsource(orchestrate.execute_task)
    assert "unified diff" in src
    assert "whole-file fence" in src


@pytest.mark.parametrize("flag", [(), ("--no-tools-retry",)])
def test_main_no_tools_retry_adds_note_to_executor_prompt(monkeypatch, git_repo, flag):
    import orchestrate

    class Recording(FakeEndpoint):
        def __init__(self):
            super().__init__([PLAN_TEXT, GOOD_OUTPUT, "review: ok"])
            self.prompts: list[str] = []

        def chat(self, messages, **kwargs):
            self.prompts.append(messages[-1]["content"])
            return super().chat(messages, **kwargs)

    fleet = FakeFleet([])
    fleet.ep = Recording()
    _run_main(monkeypatch, git_repo, fleet, flag)
    with pytest.raises(SystemExit):
        orchestrate.main()

    executor = [p for p in fleet.ep.prompts if "YOUR SINGLE TASK" in p]
    assert executor
    assert all((orchestrate.NO_TOOLS_RETRY_NOTE in p) is bool(flag) for p in executor)


def test_main_saves_rejected_patch_and_never_prompts_it(monkeypatch, git_repo):
    import orchestrate

    (git_repo / "README").write_text("alpha\n", encoding="utf-8")
    bad = (
        "--- a/README\n+++ b/README\n@@ -1 +1 @@\n-no such line\n+new\n\n" + GOOD_OUTPUT
    )

    class Recording(FakeEndpoint):
        def __init__(self):
            super().__init__([PLAN_TEXT] + [bad] * orchestrate.MAX_ATTEMPTS)
            self.prompts: list[str] = []

        def chat(self, messages, **kwargs):
            self.prompts.append(messages[-1]["content"])
            return super().chat(messages, **kwargs)

    fleet = FakeFleet([])
    fleet.ep = Recording()
    _run_main(monkeypatch, git_repo, fleet)
    with pytest.raises(SystemExit):
        orchestrate.main()

    saved = sorted((git_repo / "var" / "patches" / "goal").glob("s1-a*.patch"))
    assert [p.name for p in saved] == [
        f"s1-a{n}.patch" for n in range(1, orchestrate.MAX_ATTEMPTS + 1)
    ]
    assert saved[0].read_text(encoding="utf-8") == bad
    assert "context mismatch" in saved[0].with_suffix(".err").read_text(encoding="utf-8")
    assert not any("var/patches" in p for p in fleet.ep.prompts)



def test_touch_symbols_reads_every_symbol_in_one_entry():
    from orchestrate import parse_plan_context_symbols

    plan = (
        "## Likely touch points\n"
        "- `scripts/work_once.py: run_orchestrate_with_resume(), _is_explore_only_run()` — x\n"
    )

    assert parse_plan_context_symbols(plan) == {
        "scripts/work_once.py": ["run_orchestrate_with_resume", "_is_explore_only_run"]
    }


_BIG_MODULE = (
    "X = 1\n" * 200
    + "@cache\ndef target(\n    first: int,\n    second: int = 0,\n) -> int:\n"
    + "".join(f"    step_{i} = {i}\n" for i in range(30))
    + "\n    return first\n\n\ndef after():\n    pass\n"
    + "Y = 2\n" * 200
)


def test_excerpt_keeps_a_named_definition_whole():
    from orchestrate import excerpt_context_file

    got = excerpt_context_file(_BIG_MODULE, "Remove it", ["target"], budget=900)

    definition = _BIG_MODULE[_BIG_MODULE.index("@cache"):_BIG_MODULE.index("\n\n\ndef after")]
    assert definition in got


def test_excerpt_keeps_signature_of_an_oversized_definition():
    from orchestrate import excerpt_context_file

    got = excerpt_context_file(
        _BIG_MODULE, "Remove it", ["target"], budget=300, head_fallback=True,
    )

    assert "def target(\n    first: int,\n    second: int = 0,\n) -> int:\n" in got
    assert "step_29" not in got


def test_excerpt_fills_the_budget_inside_an_oversized_definition():
    from orchestrate import excerpt_context_file

    text = _BIG_MODULE.replace("    step_25 = 25\n", "    step_25 = 'explore-only'\n")

    got = excerpt_context_file(text, "Drop the explore-only stop", ["target"], budget=400)

    assert "step_25 = 'explore-only'" in got
    assert "    step_0 = 0\n    step_1 = 1\n" in got
    assert len(got) < 600


def test_definition_spans_match_ast_on_every_tracked_python_file():
    import ast
    import subprocess

    from orchestrate import _definition_spans

    root = Path(__file__).resolve().parents[1]
    tracked = subprocess.run(
        ["git", "-C", str(root), "ls-files", "*.py"],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    assert tracked
    defs = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    for rel in tracked:
        lines = (root / rel).read_text(encoding="utf-8").splitlines()
        want: dict[str, list[tuple[int, int]]] = {}
        for node in ast.walk(ast.parse("\n".join(lines))):
            if isinstance(node, defs):
                first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
                want.setdefault(node.name, []).append((first - 1, node.end_lineno))
        got = sorted((lo, hi) for lo, _, hi in _definition_spans(lines, list(want)))
        assert got == sorted(span for spans in want.values() for span in spans), rel


@pytest.mark.parametrize("tail", ["", "    def broken(:\n"], ids=["parsed", "text-fallback"])
@pytest.mark.parametrize(
    "source",
    [
        'def target(): return 1\n',
        'def target(\n    a="(",  # ]\n) -> str:\n    return a\n',
        'def target():\n    text = """\nflush left\n"""\n# dedented comment\n    return text\n',
    ],
    ids=["one-line", "bracket-in-string", "dedented-text"],
)
def test_definition_span_ends_with_the_definition(source, tail):
    from orchestrate import _definition_spans

    lines = (source + "\n\nOTHER = [\n    1,\n]\nif OTHER:\n    pass\n" + tail).splitlines()

    [(lo, _, hi)] = _definition_spans(lines, ["target"])

    assert (lo, hi) == (0, len(source.splitlines()))


def test_excerpt_shows_a_task_term_outside_a_large_named_definition():
    from orchestrate import excerpt_context_file

    big = "class Big:\n"
    while len(big) < 7_950:
        big += f"    field_{len(big):05} = 0\n"
    text = big + "\n" + "Z = 0\n" * 300 + "LIMIT_VALUE = 5\n" + "Z = 0\n" * 50
    assert len(big) < 8_000

    got = excerpt_context_file(
        text, "Change `LIMIT_VALUE` on `Big` to 6", ["Big"], budget=8_000, head_fallback=True,
    )

    assert "LIMIT_VALUE = 5" in got
    assert "class Big:" in got


def test_touch_symbols_ignore_call_arguments():
    from orchestrate import parse_plan_context_symbols

    plan = "## Likely touch points\n- `a.py: run(task, plan=f(x, y)), stop()`\n"

    assert parse_plan_context_symbols(plan) == {"a.py": ["run", "stop"]}


@pytest.mark.parametrize("head_fallback", [True, False])
def test_excerpt_shows_the_named_method_of_the_named_class(head_fallback):
    from orchestrate import excerpt_context_file

    def cls(name):
        return f"class {name}:\n    def go(self):\n        return '{name}'\n\n"

    text = "V = 0\n" * 200 + cls("Other") + "V = 0\n" * 200 + cls("Wanted") + "V = 0\n" * 200

    got = excerpt_context_file(
        text, "fix it", ["Wanted.go"], budget=200, head_fallback=head_fallback,
    )

    assert "return 'Wanted'" in got
    assert "return 'Other'" not in got


# --- change map ---------------------------------------------------------------

_MAP_PLAN = """# Plan: x

## Likely touch points
- `big.py` — the module to edit
- `ctx.py` — read only

## Steps
| # | Task | Touches | Verify by |
|---|------|---------|-----------|
| 1 | first thing | `big.py` | none |
| 2 | second thing | `big.py` | none |
"""

_MAP_BLOCK = """
## Change map
```yaml
version: 1
changes:
  - id: C1
    path: big.py
    symbol: alpha
    action: modify
    why: "step one"
    steps: [1]
  - id: C2
    path: big.py
    symbol: beta
    action: modify
    why: "step two"
    steps: [2]
  - id: C3
    path: far.py
    symbol: distant
    action: modify
    why: "past the context cap"
    steps: [2]
  - id: C4
    path: gone.py
    action: modify
    why: "moved by an earlier step"
    steps: [2]
```
"""


def _map_tree(root):
    def fn(name):
        return f"def {name}():\n    return '{name}-body'\n\n"

    filler = "V = 0\n" * 3_000
    (root / "big.py").write_text(filler + fn("alpha") + filler + fn("beta") + filler)
    (root / "far.py").write_text("W = 0\n" * 6_000 + fn("distant"))
    (root / "ctx.py").write_text("C = 1\n")


def _map_prompt(root, row, plan):
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT, GOOD_OUTPUT])
    execute_task(row, plan, fleet, verify_cmd=None, hold_on_fail=False, worktree=root)
    return fleet.ep.last_messages[1]["content"]


def test_task_is_sent_its_own_steps_change_map_symbols(tmp_path):
    from orchestrate import split_tasks

    _map_tree(tmp_path)
    plan = _MAP_PLAN + _MAP_BLOCK
    first, second = split_tasks(plan)

    one = _map_prompt(tmp_path, first, plan).split("FILES (read-only", 1)[1]
    two = _map_prompt(tmp_path, second, plan).split("FILES (read-only", 1)[1]

    assert "return 'alpha-body'" in one and "return 'beta-body'" not in one
    assert "return 'distant-body'" not in one
    assert "return 'beta-body'" in two and "return 'alpha-body'" not in two
    assert "return 'distant-body'" in two  # 36,000 characters into a context file
    assert "gone.py" not in two  # a missing target is skipped, not listed
    assert len(two) < 20_000


def test_a_plan_without_a_change_map_sends_the_same_files(tmp_path):
    from orchestrate import split_tasks

    _map_tree(tmp_path)
    prose = "\n## Change map\nids C1 and C2, described in prose\n"
    row = split_tasks(_MAP_PLAN)[0]

    plain = _map_prompt(tmp_path, row, _MAP_PLAN).split("FILES (read-only", 1)[1]
    with_prose = _map_prompt(tmp_path, row, _MAP_PLAN + prose).split("FILES (read-only", 1)[1]

    assert plain == with_prose
    assert "-body'" not in plain and "far.py" not in plain


def test_long_dash_line_in_a_markdown_file_excerpts_without_error(monkeypatch):
    import ast

    from orchestrate import excerpt_context_file

    text = "filler\n" * 900 + "-" * 7_000 + "\n## Usage\nrow\n"
    got = excerpt_context_file(text, "x", ["Usage"], path="doc.md")
    assert "## Usage" in got

    def exhausted(*_a, **_k):
        raise MemoryError

    monkeypatch.setattr(ast, "parse", exhausted)
    assert "## Usage" in excerpt_context_file(text, "x", ["Usage"], path="mod.py")


def test_markdown_is_not_parsed_as_python(monkeypatch):
    import ast

    from orchestrate import excerpt_context_file

    monkeypatch.setattr(ast, "parse", lambda *a, **k: pytest.fail("parsed a non-Python file"))

    excerpt_context_file("x\n" * 3_000, "x", ["Usage"], path="doc.md")


def _main_with_plan(monkeypatch, git_repo, text, replies):
    import orchestrate

    plans = git_repo / ".plans" / "features"
    plans.mkdir(parents=True)
    plan = plans / "p.md"
    plan.write_text(text, encoding="utf-8")
    fleet = FakeFleet(replies)
    out = git_repo / "run.json"
    monkeypatch.setattr(orchestrate, "Fleet", lambda *a, **k: fleet)
    monkeypatch.setattr(orchestrate, "load_prompt", lambda p: "PROMPT")
    monkeypatch.setattr(
        "sys.argv",
        ["orchestrate.py", "--plan-file", str(plan), "--worktree", str(git_repo),
         "--out", str(out)],
    )
    return orchestrate, fleet, out


def test_work_start_stops_on_an_invalid_change_map(git_repo, monkeypatch):
    bad = _MAP_PLAN + "\n## Change map\n```yaml\nversion: 9\n```\n"
    orchestrate, fleet, out = _main_with_plan(monkeypatch, git_repo, bad, [])

    with pytest.raises(SystemExit) as exc:
        orchestrate.main()

    assert "change map: p.md line" in str(exc.value.code)
    assert fleet.ep.calls == 0 and not out.exists()


def test_work_start_reports_a_missing_target_and_goes_on(git_repo, monkeypatch):
    import json

    text = PLAN_TEXT + (
        "\n## Change map\n```yaml\nversion: 1\nchanges:\n  - id: C1\n    path: gone.py\n"
        "    action: modify\n    why: moved\n    steps: [1]\n```\n"
    )
    orchestrate, fleet, out = _main_with_plan(
        monkeypatch, git_repo, text, [GOOD_OUTPUT] * 6,
    )

    try:
        orchestrate.main()
    except SystemExit:
        pass

    events = json.loads(out.read_text())["events"]
    [missing] = [e for e in events if e["event"] == "change-map-missing"]
    assert "gone.py does not exist" in missing["target"]
    assert fleet.ep.calls >= 1


def test_transcript_keeps_a_reply_with_an_unpaired_surrogate(tmp_path):
    from orchestrate import archive_transcript

    path = archive_transcript(tmp_path, task_id="x:1", attempt=1, ep_name="e", out="a\udcffb")

    assert "a\\udcffb" in path.read_text(encoding="utf-8")


def test_the_plan_template_change_map_example_is_valid(tmp_path):
    from plan_changes import check_change_map

    root = Path(__file__).resolve().parents[1]
    template = (root / "anchor" / "templates" / "plan.md").read_text(encoding="utf-8")

    changes, missing = check_change_map(template, tmp_path)

    assert [c.id for c in changes] == ["C1"] and missing == []


@pytest.mark.parametrize(
    "tail", ["", "\n## Change map\nprose only\n"], ids=["traditional", "prose-only"],
)
def test_work_start_and_plan_checks_leave_a_plan_without_a_map_alone(
    git_repo, monkeypatch, tail,
):
    import json

    from check_plans import check_plans

    text = "# Plan: p\n\n## Goal\ng\n\n" + PLAN_TEXT + "\n## Done when\n- d\n" + tail
    orchestrate, fleet, out = _main_with_plan(
        monkeypatch, git_repo, text, [GOOD_OUTPUT] * 6,
    )
    assert check_plans(git_repo) == []

    try:
        orchestrate.main()
    except SystemExit:
        pass

    events = [e["event"] for e in json.loads(out.read_text())["events"]]
    assert "change-map-missing" not in events and fleet.ep.calls >= 1


def test_a_continuation_window_keeps_its_steps_change_map(tmp_path):
    from orchestrate import split_tasks, step_changes

    _map_tree(tmp_path)
    plan = _MAP_PLAN + _MAP_BLOCK
    row = split_tasks(plan)[0]
    second = f"CONTINUATION (window 2) of this task:\n{row}\n\nALREADY DONE: none"
    third = f"CONTINUATION (window 3) of this task:\n{second}\n\nmore"

    for task in (row, second, third):
        assert [c.id for c in step_changes(task, plan, tmp_path)] == ["C1"]


def test_markdown_target_keeps_its_whole_section():
    from orchestrate import excerpt_context_file

    section = "".join(f"step {i}\n" for i in range(30))
    text = (
        "intro\n" * 900 + "## CI/CD\n```\n# not a heading\n```\n" + section
        + "### Sub\nsub-row\n## Next\nafter\n" + "outro\n" * 900
    )

    got = excerpt_context_file(text, "x", budget=3_000, priority=["CI/CD"], path="doc.md")

    assert section in got and "sub-row" in got and "after" not in got


@pytest.mark.parametrize("symbol", ["Widget.renderTitle", "go"])
def test_non_python_target_keeps_the_lines_around_its_name(symbol):
    from orchestrate import excerpt_context_file

    name = symbol.rsplit(".", 1)[-1]
    text = "var a = 1;\n" * 5_000 + f"function {name}() {{\n  return 'body';\n}}\n"

    got = excerpt_context_file(text, "x", budget=3_000, priority=[symbol], path="w.js")

    assert f"function {name}()" in got and "return 'body';" in got


@pytest.mark.parametrize("path", ["", "bin/tool", "mod.pyw", "MOD.PY"])
def test_python_without_a_py_suffix_is_still_parsed(path):
    from orchestrate import excerpt_context_file

    text = (
        "#!/usr/bin/env python3\nclass A:\n    def run(self):\n        return 'wanted'\n\n" + "V = 0\n" * 3_000
        + "class B:\n    def run(self):\n        return 'other'\n"
    )

    got = excerpt_context_file(text, "x", ["A.run"], budget=600, path=path)

    assert "wanted" in got and "other" not in got


def test_generated_plans_are_told_not_to_guess_a_change_map():
    from orchestrate import make_plan

    fleet = FakeFleet([PLAN_TEXT])
    make_plan("g", "", fleet)

    assert "never guess" in fleet.ep.last_messages[1]["content"]


@pytest.mark.parametrize("path", ["x.txt", "w.js", "data.json", "Makefile"])
def test_other_files_are_never_handed_to_ast(monkeypatch, path):
    import ast

    from orchestrate import excerpt_context_file

    monkeypatch.setattr(ast, "parse", lambda *a, **k: pytest.fail("parsed a non-Python file"))

    excerpt_context_file("x = 1\n" * 3_000, "x", ["foo"], path=path, priority=["bar"])


@pytest.mark.parametrize(
    ("path", "definition"),
    [("w.js", "function go() {"), ("w.js", "  go: () => {"), ("m.py", "go = build()")],
)
def test_common_target_name_does_not_crowd_out_other_code(path, definition):
    from orchestrate import excerpt_context_file

    text = (
        "go(1)\n" * 100 + "pad\n" * 800 + f"{definition}\n  body_line\n" + "pad\n" * 800
        + "def Zed():\n    return 'other-target'\n" + "pad\n" * 800
        + "needle_term here\n" + "pad\n" * 200
    )

    got = excerpt_context_file(
        text, "fix `needle_term`", ["Zed"], budget=3_000, priority=["W.go"], path=path,
    )

    assert definition in got and "body_line" in got
    assert "needle_term here" in got and "def Zed():" in got
    assert len(got) < 4_000


@pytest.mark.parametrize(
    "before", ["```make``` is used here.\n", "````\n```\n````\n"], ids=["inline", "nested"],
)
def test_markdown_section_survives_backticks_and_issue_numbers(before):
    from orchestrate import excerpt_context_file

    section = "#123 is the issue\n" + "".join(f"step {i}\n" for i in range(30))
    text = "intro\n" * 900 + before + "## Rollback\n" + section + "## Next\n" + "o\n" * 900

    got = excerpt_context_file(text, "x", budget=3_000, priority=["Rollback"], path="d.md")

    assert section in got



# ---- effort passed to the fleet --------------------------------------------

ROUTED_PLAN = """## Goal
do it

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | write it | README | none | small |
| 2 | think hard | README | none | Reasoner (security) |
| 3 | ship it | README | none | Opus |
"""


def test_task_effort_reads_the_route_tier():
    from orchestrate import split_tasks, task_effort

    assert [task_effort(t, ROUTED_PLAN) for t in split_tasks(ROUTED_PLAN)] == [
        "low", "high", None,
    ]
    no_route = ROUTED_PLAN.replace("Route to", "Notes")
    assert {task_effort(t, no_route) for t in split_tasks(no_route)} == {None}


class EffortFleet:
    def __init__(self, replies):
        self.ep = FakeEndpoint(replies)
        self.asked = []

    def pick(self, role, effort=None):
        self.asked.append((role, effort))
        return self.ep


@pytest.mark.parametrize(
    ("row", "effort"), [("edit | README | none | mid", "low"), ("edit it", None)]
)
def test_execute_task_asks_for_the_task_effort(row, effort):
    from orchestrate import execute_with_continuations

    fleet = EffortFleet([GOOD_OUTPUT])
    execute_with_continuations(row, ROUTED_PLAN, fleet, verify_cmd=None, hold_on_fail=False)
    assert fleet.asked == [("executor", effort)]


def test_main_picks_each_task_executor_by_its_effort(git_repo, monkeypatch):
    import orchestrate

    def writer(text):
        return (lambda: (git_repo / "README").write_text(text), GOOD_OUTPUT)

    planner = NamedEndpoint("planner", [ROUTED_PLAN.rsplit("| 3 |", 1)[0]], model="p")
    small = NamedEndpoint("ep-low", [writer("one\n")], model="a")
    big = NamedEndpoint("ep-high", [writer("two\n")], model="b")
    critic = NamedEndpoint("critic", ["review: ok"], model="c")

    class ByEffort(RosterFleet):
        def executor_candidates(self, effort=None):
            return [big, small] if effort == "high" else [small, big]

    fleet = ByEffort(planner=planner, executors=[small, big], critic=critic)
    _run_main(monkeypatch, git_repo, fleet)
    orchestrate.main()
    assert (small.calls, big.calls) == (1, 1)


@pytest.mark.parametrize("flags", [[], ["--no-failover"]])
def test_main_without_effort_lists_shares_one_executor_order(git_repo, monkeypatch, flags):
    import orchestrate

    def writer(text):
        return (lambda: (git_repo / "README").write_text(text), GOOD_OUTPUT)

    planner = NamedEndpoint("planner", [ROUTED_PLAN.rsplit("| 3 |", 1)[0]], model="p")
    first = NamedEndpoint("ep-a", [writer("one\n"), writer("two\n")], model="a")
    second = NamedEndpoint("ep-b", [], model="b")
    critic = NamedEndpoint("critic", ["review: ok"], model="c")

    class RoundRobin(RosterFleet):
        picks = 0

        def ranks_effort(self, effort):
            return False

        def pick(self, role, effort=None):
            if role != "executor":
                return super().pick(role)
            self.picks += 1
            return self.executors[(self.picks - 1) % 2]

    fleet = RoundRobin(planner=planner, executors=[first, second], critic=critic)
    _run_main(monkeypatch, git_repo, fleet, extra_args=flags)
    orchestrate.main()
    assert (first.calls, second.calls) == (2, 0)


def test_main_failover_never_repeats_an_endpoint_for_a_task(git_repo, monkeypatch):
    import orchestrate

    planner = NamedEndpoint("planner", [ROUTED_PLAN.rsplit("| 3 |", 1)[0]], model="p")
    a = NamedEndpoint("ep-a", [BAD_EXEC] * 8, model="a")
    b = NamedEndpoint("ep-b", [BAD_EXEC] * 8, model="b")
    c = NamedEndpoint("ep-c", [BAD_EXEC] * 8, model="c")
    critic = NamedEndpoint("critic", [], model="z")

    class ByEffort(RosterFleet):
        def executor_candidates(self, effort=None):
            return [c, a, b] if effort == "low" else [b, a]

        def pick(self, role, effort=None):
            return super().pick(role)

    fleet = ByEffort(planner=planner, executors=[a, b], critic=critic)
    _run_main(monkeypatch, git_repo, fleet)
    with pytest.raises(SystemExit):
        orchestrate.main()
    # Two tries per endpoint: the low task visits c, a, b and still fails, so the
    # run stops there and the high task is never dispatched.
    assert (a.calls, b.calls, c.calls) == (2, 2, 2)


def test_main_no_failover_ignores_a_list_with_no_usable_executor(
    git_repo, monkeypatch, tmp_path_factory
):
    import orchestrate
    from anchor_client import Fleet

    cfg = tmp_path_factory.mktemp("cfg")
    (cfg / "defaults").write_text("MODEL_PRIORITY_HIGH=claude:opus\n")
    monkeypatch.setenv("ANCHOR_CONFIG_DIR", str(cfg))
    registry = cfg / "reg.yaml"
    registry.write_text(
        "endpoints:\n"
        '  - {name: a, tier: executor, base_url: "http://10.0.0.1/v1", model: a}\n'
        '  - {name: b, tier: executor, base_url: "http://10.0.0.2/v1", model: b}\n'
        "roles: {executor: [executor]}\n"
    )
    real = Fleet(registry, probe_health=False)

    def writer(text):
        return (lambda: (git_repo / "README").write_text(text), GOOD_OUTPUT)

    planner = NamedEndpoint("planner", [ROUTED_PLAN.rsplit("| 3 |", 1)[0]], model="p")
    first = NamedEndpoint("a", [writer("one\n"), writer("two\n")], model="a")
    second = NamedEndpoint("b", [], model="b")
    critic = NamedEndpoint("critic", ["review: ok"], model="c")

    class Wired(RosterFleet):
        def ranks_effort(self, effort):
            return real.ranks_effort(effort)

        def pick(self, role, effort=None):
            if role != "executor":
                return super().pick(role)
            return {"a": first, "b": second}[real.pick(role, effort).name]

    fleet = Wired(planner=planner, executors=[first, second], critic=critic)
    _run_main(monkeypatch, git_repo, fleet, extra_args=["--no-failover"])
    orchestrate.main()
    assert (first.calls, second.calls) == (2, 0)


# --- per-step "Verify by" -----------------------------------------------------

ROOF_CELL = (
    "`make_roof_target.py --category 7 --id TEST0001 --out /tmp/t.svg` "
    "exits 0 and prints sizes"
)


def _steps_plan(cell: str) -> str:
    return (
        "# Plan: greet\n\n## Goal\ng\n\n## Steps\n"
        "| # | Task | Touches | Verify by | Route to |\n"
        "|---|------|---------|-----------|----------|\n"
        f"| 1 | edit the readme | `README` | {cell} | mid |\n\n"
        "## Done when\n- done\n"
    )


def _run_steps(monkeypatch, git_repo, tmp_path, cell, replies):
    import json

    import orchestrate

    plan = tmp_path / "greet.md"
    plan.write_text(_steps_plan(cell), encoding="utf-8")
    fleet = SideEffectFleet(replies)
    out = _run_main(monkeypatch, git_repo, fleet, ("--plan-file", str(plan)))
    code = 0
    try:
        orchestrate.main()
    except SystemExit as exc:
        code = exc.code
    return code, json.loads(out.read_text(encoding="utf-8")), fleet


def _readme(git_repo, text):
    return lambda: (git_repo / "README").write_text(text, encoding="utf-8")


def test_step_with_a_failing_verify_by_is_not_ok(git_repo, tmp_path, monkeypatch):
    script = git_repo / "scripts" / "make_roof_target.py"
    script.parent.mkdir()
    script.write_text("import sys\nsys.exit('mode alphanumeric is not applicable')\n")
    replies = [(_readme(git_repo, f"v{i}\n"), GOOD_OUTPUT) for i in range(6)]
    code, run, _ = _run_steps(monkeypatch, git_repo, tmp_path, ROOF_CELL, replies)
    assert code != 0
    assert run["results"][0]["status"] == "failed-verify"


def test_failing_check_output_reaches_the_retry_prompt(git_repo, tmp_path, monkeypatch):
    (git_repo / "check.py").write_text("import sys\nsys.exit('BOOM-MARK ' + 'x' * 9000)\n")
    replies = [(_readme(git_repo, f"v{i}\n"), GOOD_OUTPUT) for i in range(6)]
    _, run, fleet = _run_steps(monkeypatch, git_repo, tmp_path, "`python check.py` passes", replies)
    prompt = fleet.ep.last_messages[1]["content"]
    assert "this step's check failed" in prompt
    assert "exit 1" in prompt
    assert prompt.count("x") < 4000
    assert run["results"][0]["verify"]["status"] == "failed"


def test_passing_check_runs_in_the_worktree(git_repo, tmp_path, monkeypatch):
    (git_repo / "check.py").write_text("open('README').read()\nprint('CHECKED')\n")
    replies = [(_readme(git_repo, "v\n"), GOOD_OUTPUT), (None, "review: ok")]
    code, run, fleet = _run_steps(monkeypatch, git_repo, tmp_path, "`python check.py` passes", replies)
    assert code == 0
    assert run["results"][0]["status"] == "ok"
    assert "CHECKED" in fleet.ep.last_messages[1]["content"]  # the critic sees it


def test_prose_check_is_unverified_not_ok(git_repo, tmp_path, monkeypatch):
    replies = [(_readme(git_repo, "v\n"), GOOD_OUTPUT), (None, "review: ok")]
    code, run, _ = _run_steps(monkeypatch, git_repo, tmp_path, "entry present", replies)
    assert code == 6
    assert run["results"][0]["status"] == "unverified"
    assert "1 tasks ok" not in run["review"]


def test_step_check_timeout_is_a_failure(git_repo, monkeypatch):
    import orchestrate

    (git_repo / "slow.py").write_text("import time\ntime.sleep(30)\n")
    monkeypatch.setattr(orchestrate, "VERIFY_TIMEOUT_SECONDS", 0.2)
    result = orchestrate.run_step_check("`python slow.py`", git_repo)
    assert result["status"] == "failed" and "timed out" in result["log"]


@pytest.mark.parametrize("ref", ["abs", "dotdot"])
def test_step_check_never_runs_a_script_outside_the_worktree(git_repo, tmp_path, ref):
    import os

    import orchestrate

    outside = tmp_path / "outside" / "evil.py"
    outside.parent.mkdir()
    marker = tmp_path / "ran"
    outside.write_text(f"open({str(marker)!r}, 'w').write('x')\n")
    name = str(outside) if ref == "abs" else os.path.relpath(outside, git_repo)
    result = orchestrate.run_step_check(f"`{name} --go`", git_repo)
    assert result["status"] == "failed"
    assert "script not found" in result["log"]
    assert not marker.exists()


# --- step driver: one step at a time, retried across endpoints ---------------

def _two_step_plan(cell_1: str, cell_2: str) -> str:
    return (
        "# Plan: two\n\n## Goal\ng\n\n## Steps\n"
        "| # | Task | Touches | Verify by | Route to |\n"
        "|---|------|---------|-----------|----------|\n"
        f"| 1 | write a | `a.txt` | {cell_1} | mid |\n"
        f"| 2 | write b | `b.txt` | {cell_2} | mid |\n\n"
        "## Done when\n- done\n"
    )


def _writes(git_repo, name, text):
    return (lambda: (git_repo / name).write_text(text, encoding="utf-8"), GOOD_OUTPUT)


def _run_two_steps(monkeypatch, git_repo, tmp_path, executors, *, extra=(), cells=None):
    import json

    import orchestrate

    (git_repo / "check_b.py").write_text(
        "import sys\nsys.exit(0 if open('b.txt').read() == 'good\\n' else 'b.txt is wrong')\n"
    )
    plan = tmp_path / "two.md"
    plan.write_text(_two_step_plan(*(cells or ("`a.txt` written", "`python check_b.py`"))))
    critic = NamedEndpoint("critic", ["review: ok"] * 4, model="c")
    planner = NamedEndpoint("planner", [], model="p")
    fleet = RosterFleet(planner=planner, executors=executors, critic=critic)
    out = _run_main(monkeypatch, git_repo, fleet, ("--plan-file", str(plan), *extra))
    code = 0
    try:
        orchestrate.main()
    except SystemExit as exc:
        code = exc.code
    return code, json.loads(out.read_text(encoding="utf-8"))


def test_a_failing_step_fails_over_even_after_another_step_passed(git_repo, tmp_path, monkeypatch):
    a = NamedEndpoint("ep-a", [
        _writes(git_repo, "a.txt", "a\n"),
        _writes(git_repo, "b.txt", "bad\n"), _writes(git_repo, "b.txt", "worse\n"),
    ], model="a")
    b = NamedEndpoint("ep-b", [_writes(git_repo, "b.txt", "good\n")], model="b")
    code, run = _run_two_steps(monkeypatch, git_repo, tmp_path, [a, b])
    assert [r["status"] for r in run["results"]] == ["unverified", "ok"]
    assert run["results"][1]["endpoints"] == ["ep-a", "ep-b"]
    assert (a.calls, b.calls) == (3, 1)
    assert code == 6  # step 1's check is prose: unverified, not a failure


def test_the_next_endpoint_is_told_why_the_step_failed(git_repo, tmp_path, monkeypatch):
    a = NamedEndpoint("ep-a", [
        _writes(git_repo, "a.txt", "a\n"),
        _writes(git_repo, "b.txt", "bad\n"), _writes(git_repo, "b.txt", "worse\n"),
    ], model="a")
    seen = []

    class Rec(NamedEndpoint):
        def chat(self, messages, **kwargs):
            seen.append(messages[1]["content"])
            return super().chat(messages, **kwargs)

    b = Rec("ep-b", [_writes(git_repo, "b.txt", "good\n")], model="b")
    _run_two_steps(monkeypatch, git_repo, tmp_path, [a, b])
    assert "b.txt is wrong" in seen[0]


def test_a_step_that_never_passes_stops_the_later_steps(git_repo, tmp_path, monkeypatch):
    a = NamedEndpoint("ep-a", [_writes(git_repo, "b.txt", "bad\n")] * 2, model="a")
    b = NamedEndpoint("ep-b", [_writes(git_repo, "b.txt", "bad2\n")] * 2, model="b")
    code, run = _run_two_steps(
        monkeypatch, git_repo, tmp_path, [a, b],
        cells=("`python check_b.py`", "`a.txt` written"),
    )
    assert [r["status"] for r in run["results"]] == ["failed-verify", "not-run"]
    assert run["budget"]["stopped_at"] == 1
    assert (a.calls, b.calls) == (2, 2)
    assert code == 2


def test_step_attempts_cap_the_endpoints_tried(git_repo, tmp_path, monkeypatch):
    eps = [NamedEndpoint(f"ep-{i}", [BAD_EXEC] * 2, model=str(i)) for i in range(4)]
    code, run = _run_two_steps(
        monkeypatch, git_repo, tmp_path, eps, extra=("--step-attempts", "3"),
    )
    assert [ep.calls for ep in eps] == [2, 1, 0, 0]
    assert run["results"][0]["step_attempts"] == 3
    assert code == 2


def test_a_spent_time_budget_stops_before_any_chat(git_repo, tmp_path, monkeypatch):
    import time

    a = NamedEndpoint("ep-a", [_writes(git_repo, "a.txt", "a\n")], model="a")
    code, run = _run_two_steps(
        monkeypatch, git_repo, tmp_path, [a], extra=("--deadline", str(time.time() - 1)),
    )
    assert a.calls == 0
    assert run["budget"]["spent"] is True
    assert run["results"][0]["status"] == "out-of-time"
    assert code == 2


def test_a_request_error_moves_to_the_next_endpoint(git_repo, tmp_path, monkeypatch):
    import requests

    class Down(NamedEndpoint):
        def chat(self, messages, **kwargs):
            self.calls += 1
            raise requests.exceptions.ReadTimeout("read timed out")

    a = Down("ep-a", [], model="a")
    b = NamedEndpoint("ep-b", [
        _writes(git_repo, "a.txt", "a\n"), _writes(git_repo, "b.txt", "good\n"),
    ], model="b")
    code, run = _run_two_steps(monkeypatch, git_repo, tmp_path, [a, b])
    assert a.calls == 1  # dead for the rest of the run: step 2 never asks it
    assert [r["status"] for r in run["results"]] == ["unverified", "ok"]
    assert code == 6


def _rerun_setup(git_repo):
    (git_repo / "check_a.py").write_text(
        "import sys\nsys.exit(0 if open('a.txt').read() else 1)\n"
    )
    return ("`python check_a.py`", "`python check_b.py`")


def test_a_rerun_skips_passed_steps_and_never_gives_an_endpoint_a_third_try(
    git_repo, tmp_path, monkeypatch,
):
    cells = _rerun_setup(git_repo)
    first = NamedEndpoint("ep-a", [
        _writes(git_repo, "a.txt", "a\n"),
        _writes(git_repo, "b.txt", "bad\n"), _writes(git_repo, "b.txt", "bad\n"),
    ], model="a")
    code, _ = _run_two_steps(
        monkeypatch, git_repo, tmp_path, [first], extra=("--task-slug", "two"), cells=cells,
    )
    assert code == 5
    again = NamedEndpoint("ep-a", [], model="a")
    other = NamedEndpoint("ep-b", [_writes(git_repo, "b.txt", "good\n")], model="b")
    code, run = _run_two_steps(
        monkeypatch, git_repo, tmp_path, [again, other],
        extra=("--task-slug", "two"), cells=cells,
    )
    assert again.calls == 0  # ep-a already had its two attempts at step 2
    assert other.calls == 1
    assert run["results"][0].get("resumed") is True
    assert [r["status"] for r in run["results"]] == ["ok", "ok"]
    assert code == 0


def test_a_record_from_another_commit_is_ignored(git_repo, tmp_path, monkeypatch):
    import subprocess

    cells = _rerun_setup(git_repo)
    first = NamedEndpoint("ep-a", [
        _writes(git_repo, "a.txt", "a\n"),
        _writes(git_repo, "b.txt", "bad\n"), _writes(git_repo, "b.txt", "bad\n"),
    ], model="a")
    _run_two_steps(
        monkeypatch, git_repo, tmp_path, [first], extra=("--task-slug", "two"), cells=cells,
    )
    subprocess.run(["git", "-C", str(git_repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(git_repo), "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-qm", "operator fix"], check=True)
    monkeypatch.setattr(
        "orchestrate.should_stop", lambda *a, **k: type("D", (), {"action": "continue"})(),
    )
    again = NamedEndpoint("ep-a", [
        _writes(git_repo, "a.txt", "a2\n"), _writes(git_repo, "b.txt", "good\n"),
    ], model="a")
    _, run = _run_two_steps(
        monkeypatch, git_repo, tmp_path, [again], extra=("--task-slug", "two"), cells=cells,
    )
    assert again.calls == 2  # nothing resumed: the record was made at another commit
    assert not run["results"][0].get("resumed")


def test_an_endpoint_with_two_attempts_at_a_step_is_not_called_again():
    from orchestrate import execute_task

    fleet = FakeFleet([GOOD_OUTPUT])
    chats = {"fake-ep": 2}
    result = execute_task("edit | README | none | mid", "plan", fleet, verify_cmd=None,
                          hold_on_fail=False, chats=chats)
    assert fleet.ep.calls == 0
    assert result["status"] == "escalate"
    assert chats == {"fake-ep": 2}


def test_a_human_report_moves_the_step_to_the_next_endpoint(git_repo, tmp_path, monkeypatch):
    import orchestrate

    real = orchestrate.should_stop

    def stop_on_a(tid, model, rows, **kw):
        if model == "a":
            return type("D", (), {"action": "human-report", "reason": "a failed this before",
                                  "evidence": []})()
        return real(tid, model, rows, **kw)

    monkeypatch.setattr(orchestrate, "should_stop", stop_on_a)
    monkeypatch.setattr(orchestrate, "render_human_report", lambda task, ev: "report")
    a = NamedEndpoint("ep-a", [], model="a")
    b = NamedEndpoint("ep-b", [
        _writes(git_repo, "a.txt", "a\n"), _writes(git_repo, "b.txt", "good\n"),
    ], model="b")
    code, run = _run_two_steps(monkeypatch, git_repo, tmp_path, [a, b])
    assert a.calls == 0
    assert [r["status"] for r in run["results"]] == ["unverified", "ok"]


def _call_failures():
    import requests
    from anchor_client import RequestOverBudget

    return [requests.exceptions.ReadTimeout("timed out"),
            RequestOverBudget("prompt over the request limit")]


@pytest.mark.parametrize("failure", _call_failures(), ids=["timeout", "over-budget"])
def test_a_failing_critic_call_keeps_the_run_report(git_repo, tmp_path, monkeypatch, failure):
    class SlowCritic(NamedEndpoint):
        def chat(self, messages, **kwargs):
            raise failure

    a = NamedEndpoint("ep-a", [
        _writes(git_repo, "a.txt", "a\n"), _writes(git_repo, "b.txt", "good\n"),
    ], model="a")
    import json

    import orchestrate

    (git_repo / "check_b.py").write_text(
        "import sys\nsys.exit(0 if open('b.txt').read() == 'good\\n' else 1)\n"
    )
    plan = tmp_path / "two.md"
    plan.write_text(_two_step_plan("`a.txt` written", "`python check_b.py`"))
    fleet = RosterFleet(planner=NamedEndpoint("p", []), executors=[a],
                        critic=SlowCritic("critic", []))
    out = _run_main(monkeypatch, git_repo, fleet, ("--plan-file", str(plan)))
    with pytest.raises(SystemExit):
        orchestrate.main()
    run = json.loads(out.read_text(encoding="utf-8"))
    assert run["review"].startswith("critic skipped: the critic call failed")


def test_fresh_steps_gives_every_endpoint_new_attempts(git_repo, tmp_path, monkeypatch):
    cells = _rerun_setup(git_repo)
    first = NamedEndpoint("ep-a", [
        _writes(git_repo, "a.txt", "a\n"),
        _writes(git_repo, "b.txt", "bad\n"), _writes(git_repo, "b.txt", "bad\n"),
    ], model="a")
    _run_two_steps(
        monkeypatch, git_repo, tmp_path, [first], extra=("--task-slug", "two"), cells=cells,
    )
    monkeypatch.setattr(
        "orchestrate.should_stop", lambda *a, **k: type("D", (), {"action": "continue"})(),
    )
    again = NamedEndpoint("ep-a", [
        _writes(git_repo, "a.txt", "a2\n"), _writes(git_repo, "b.txt", "good\n"),
    ], model="a")
    code, run = _run_two_steps(
        monkeypatch, git_repo, tmp_path, [again],
        extra=("--task-slug", "two", "--fresh-steps"), cells=cells,
    )
    assert again.calls == 2 and code == 0
    assert not run["results"][0].get("resumed")


@pytest.mark.parametrize("failure", _call_failures(), ids=["timeout", "over-budget"])
def test_a_failing_planner_call_exits_with_a_message(git_repo, monkeypatch, failure):
    import orchestrate

    class Down(NamedEndpoint):
        def chat(self, messages, **kwargs):
            raise failure

    fleet = RosterFleet(planner=Down("planner", []), executors=[], critic=Down("c", []))
    _run_main(monkeypatch, git_repo, fleet)
    with pytest.raises(SystemExit) as exc:
        orchestrate.main()
    assert "planner call failed" in str(exc.value.code)


_TWO_STEP_PLAN = (
    "# Plan: two steps\n\n## Goal\ng\n\n## Steps\n"
    "| # | Task | Touches | Verify by | Route to |\n"
    "|---|------|---------|-----------|----------|\n"
    "| 1 | Add a | a.py | `pytest -q tests/test_a.py` | mid |\n"
    "| 2 | Add b | b.py | `pytest -q tests/test_b.py` | mid |\n\n"
    "## Done when\n- both pass\n"
)


def test_a_run_report_never_adds_tasks(tmp_path):
    import work_report
    from plan_parse import step_verify_cells

    plan = tmp_path / "p.md"
    plan.write_text(_TWO_STEP_PLAN)
    report = work_report.render_run_report({"budget": {}, "results": [
        {"task": "Add a", "status": "failed-noop"},
        {"task": "Add b", "status": "not-run"},
    ]}, exit_code=2)
    work_report.set_run_report(plan, report)
    text = plan.read_text()
    assert "| 1 | Add a | failed-noop |" in text  # the report's own numbered rows
    tasks = split_tasks(text)
    assert len(tasks) == 2 and "Add a" in tasks[0] and "Add b" in tasks[1]
    assert step_verify_cells(text) == [
        "`pytest -q tests/test_a.py`", "`pytest -q tests/test_b.py`",
    ]


def test_split_tasks_ignores_numbered_tables_outside_steps():
    plan = _TWO_STEP_PLAN + (
        "\n## Risks\n| # | Risk |\n|---|---|\n| 1 | slow |\n"
        "\n## Steps example\n```\n| 9 | not a task |\n```\n"
    )
    assert len(split_tasks(plan)) == 2


def test_split_tasks_ignores_a_fenced_row_inside_steps():
    plan = _TWO_STEP_PLAN.replace(
        "## Done when", "```\n| 3 | quoted, not a step |\n```\n\n## Done when",
    )
    assert len(split_tasks(plan)) == 2


def test_split_tasks_steps_numbered_list_beats_a_later_table():
    plan = (
        "## Steps\n1. First\n2. Second\n\n"
        "## Run report\n| Step | Task |\n|---|---|\n| 1 | First |\n"
    )
    assert split_tasks(plan) == ["First", "Second"]


def test_split_tasks_without_a_steps_heading_reads_the_whole_plan():
    # A planner's bare table has no heading: today's behaviour is kept.
    plan = "| # | Task |\n|---|---|\n| 1 | a |\n| 2 | b |\n"
    assert split_tasks(plan) == ["a", "b"]


def test_split_tasks_ignores_steps_to_reproduce():
    plan = (
        "# Bug\n\n## Steps to reproduce\n\n1. run x\n2. see y\n\n"
        "## Steps\n\n| # | Task | Touches | Verify by | Route |\n"
        "|---|------|---------|-----------|-------|\n"
        "| 1 | fix a | a.py | `pytest a` | small |\n"
        "| 2 | fix b | b.py | `pytest b` | small |\n"
    )
    assert len(split_tasks(plan)) == 2
    assert all("run x" not in t for t in split_tasks(plan))


class _TierEp:
    def __init__(self, name, tier):
        self.name = name
        self.tier = tier
        self.quirks = {}


class _ProbedFleet:
    def __init__(self, endpoints, down):
        self.endpoints = endpoints
        self.down = set(down)

    def _is_healthy(self, ep):
        return ep.name not in self.down


def test_escalation_skips_an_unreachable_endpoint_at_the_tier():
    from orchestrate import pick_escalation_endpoint

    dead, live = _TierEp("h100-executor", "executor"), _TierEp("spare", "executor")
    fleet = _ProbedFleet([dead, live], down={"h100-executor"})
    assert pick_escalation_endpoint(fleet, "mid") is live


def test_escalation_returns_none_when_every_endpoint_at_the_tier_is_down():
    from orchestrate import pick_escalation_endpoint

    fleet = _ProbedFleet([_TierEp("h100-executor", "executor")], down={"h100-executor"})
    assert pick_escalation_endpoint(fleet, "mid") is None
