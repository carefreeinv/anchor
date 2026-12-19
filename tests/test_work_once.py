import argparse
import json
import subprocess
import sys
from pathlib import Path

import pytest
import work_once
from plan_select import Worker


def _plan(path: Path, *, preferred: str = "mid", value: str = "medium",
          assignee: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    asg = f"- **Assignee:** {assignee}\n" if assignee is not None else ""
    path.write_text(
        f"# Plan: t\n\n- **Value:** {value}\n- **Preferred models:** {preferred}\n{asg}\n"
        "## Goal\ng\n\n## Steps\n| 1 | x |\n\n## Done when\n- [ ] ok\n",
        encoding="utf-8",
    )


def _root(tmp_path: Path) -> Path:
    for lane in (
        "bugs",
        "features",
        "in-progress",
        "ambiguous",
        "blocked",
        "drafts",
        "completed",
    ):
        (tmp_path / ".plans" / lane).mkdir(parents=True)
    return tmp_path


def test_list_exit_zero_and_shows_fit(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    code = work_once.main(
        ["--root", str(root), "--list", "--tier", "mid", "--agent-id", "list-me"]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "features/a.md" in out
    assert "good" in out


def test_once_empty_backlog_exits_1(tmp_path, capsys):
    root = _root(tmp_path)
    code = work_once.main(["--root", str(root), "--once", "--no-run", "--tier", "mid", "--agent-id", "t"])
    assert code == 1


def test_once_no_fit_exits_1(tmp_path):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "hard.md", preferred="frontier")
    code = work_once.main(
        ["--root", str(root), "--once", "--no-run", "--tier", "small", "--agent-id", "tiny"]
    )
    assert code == 1


def test_triage_never_claims_and_reports_take(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    code = work_once.main(
        ["--root", str(root), "--triage", "--tier", "mid", "--agent-id", "t1"]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "take: features/a.md" in out
    # Never claimed — still sitting in features/, not moved to in-progress/.
    assert (root / ".plans" / "features" / "a.md").is_file()
    assert not (root / ".plans" / "in-progress" / "a.md").is_file()


def test_triage_reports_reject_for_human_assignee(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "human.md", preferred="mid", assignee="alice")
    work_once.main(
        ["--root", str(root), "--triage", "--tier", "mid", "--agent-id", "t1"]
    )
    out = capsys.readouterr().out
    assert "reject: features/human.md" in out
    assert "alice" in out


def test_triage_reports_reject_for_underqualified(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "hard.md", preferred="frontier")
    code = work_once.main(
        ["--root", str(root), "--triage", "--tier", "small", "--agent-id", "tiny"]
    )
    assert code == 1
    out = capsys.readouterr().out
    assert "reject: features/hard.md" in out
    assert "underqualified" in out


def test_triage_reports_skip_for_overqualified(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "easy.md", preferred="small")
    code = work_once.main(
        ["--root", str(root), "--triage", "--tier", "frontier", "--agent-id", "big"]
    )
    assert code == 1
    out = capsys.readouterr().out
    assert "skip: features/easy.md" in out
    assert "overqualified" in out


def test_triage_reports_reject_for_missing_goal(tmp_path, capsys):
    root = _root(tmp_path)
    path = root / ".plans" / "features" / "no_goal.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Plan: t\n\n- **Preferred models:** mid\n\n## Context read\nnotes\n\n"
        "## Done when\n- [ ] x\n",
        encoding="utf-8",
    )
    code = work_once.main(
        ["--root", str(root), "--triage", "--tier", "mid", "--agent-id", "t1"]
    )
    assert code == 1
    out = capsys.readouterr().out
    assert "reject: features/no_goal.md" in out
    assert "Goal" in out


def test_triage_reports_reject_for_unmet_deps_unless_ignored(tmp_path, capsys):
    root = _root(tmp_path)
    path = root / ".plans" / "features" / "dep.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Plan: t\n\n- **Preferred models:** mid\n- **Depends on:** ghost-plan\n\n"
        "## Goal\ng\n\n## Done when\n- [ ] x\n",
        encoding="utf-8",
    )
    code = work_once.main(
        ["--root", str(root), "--triage", "--tier", "mid", "--agent-id", "t1"]
    )
    assert code == 1
    out = capsys.readouterr().out
    assert "reject: features/dep.md" in out
    assert "ghost-plan" in out

    code2 = work_once.main([
        "--root", str(root), "--triage", "--tier", "mid", "--agent-id", "t1",
        "--no-dep-check",
    ])
    assert code2 == 0
    out2 = capsys.readouterr().out
    assert "take: features/dep.md" in out2


def test_triage_empty_backlog_exits_1(tmp_path, capsys):
    root = _root(tmp_path)
    code = work_once.main(
        ["--root", str(root), "--triage", "--tier", "mid", "--agent-id", "t1"]
    )
    assert code == 1
    assert "no ready" in capsys.readouterr().out


def test_triage_never_touches_network(monkeypatch, tmp_path, capsys):
    """--triage must be pure local file I/O — no anchor_client.Endpoint.chat call."""
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")

    def _boom(*a, **k):
        raise AssertionError("triage must never dispatch a chat request")

    monkeypatch.setattr("anchor_client.Endpoint.chat", _boom, raising=False)
    code = work_once.main(
        ["--root", str(root), "--triage", "--tier", "mid", "--agent-id", "t1"]
    )
    assert code == 0


def test_bare_loop_never_picks_human_assigned(tmp_path):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "hers.md", preferred="mid", assignee="alice")
    code = work_once.main(
        ["--root", str(root), "--once", "--no-run", "--tier", "mid", "--agent-id", "w1"]
    )
    assert code == 1
    assert (root / ".plans" / "features" / "hers.md").is_file()


def test_named_human_assigned_refused_then_forced(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "hers.md", preferred="mid", assignee="alice")
    # Named claim of a human plan is refused by default (exit 2, file stays put).
    code = work_once.main(
        ["--root", str(root), "--slug", "hers", "--no-run", "--tier", "mid", "--agent-id", "w1"]
    )
    assert code == 2
    assert "assigned to alice" in capsys.readouterr().err
    assert (root / ".plans" / "features" / "hers.md").is_file()
    # --allow-assigned forces it (operator override).
    code = work_once.main(
        ["--root", str(root), "--slug", "hers", "--no-run", "--tier", "mid",
         "--agent-id", "w1", "--allow-assigned"]
    )
    assert code == 0
    assert (root / ".plans" / "in-progress" / "hers.md").is_file()


def test_once_moves_to_in_progress_and_blocks_others(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    code = work_once.main(
        ["--root", str(root), "--once", "--no-run", "--tier", "mid", "--agent-id", "w1"]
    )
    assert code == 0
    out = capsys.readouterr().out.strip()
    assert out.endswith("in-progress/a.md")
    assert (root / ".plans" / "in-progress" / "a.md").is_file()
    assert not (root / ".plans" / "features" / "a.md").exists()
    # second worker cannot claim the moved plan
    code2 = work_once.main(
        ["--root", str(root), "--once", "--no-run", "--tier", "mid", "--agent-id", "w2"]
    )
    assert code2 == 1


def test_bare_pick_never_resumes_takes_next_ready(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    _plan(root / ".plans" / "features" / "b.md", preferred="mid")
    work_once.main(
        ["--root", str(root), "--once", "--no-run", "--tier", "mid", "--agent-id", "w1"]
    )
    capsys.readouterr()  # clear first claim (a.md → in-progress)
    # A second bare pick for the same agent does NOT resume in-progress/a.md;
    # it claims the next ready plan (b.md). Resume is an explicit --path claim.
    code = work_once.main(
        ["--root", str(root), "--once", "--no-run", "--tier", "mid", "--agent-id", "w1"]
    )
    assert code == 0
    out = capsys.readouterr().out.strip()
    assert out.endswith("in-progress/b.md")
    assert "in-progress/a.md" not in out


def test_heartbeat_extends_lease(tmp_path, capsys):
    import plan_lease

    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    work_once.main(
        ["--root", str(root), "--once", "--no-run", "--tier", "mid", "--agent-id", "w1"]
    )
    capsys.readouterr()
    plans = root / ".plans"
    before = plan_lease.read_lease(plans, "in-progress/a.md").expires_at
    code = work_once.main(
        ["--root", str(root), "--heartbeat", "in-progress/a.md", "--agent-id", "w1"]
    )
    assert code == 0
    after = plan_lease.read_lease(plans, "in-progress/a.md").expires_at
    assert after >= before


def test_recover_only_takes_over_expired_lease(tmp_path):
    import plan_lease

    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    work_once.main(
        ["--root", str(root), "--once", "--no-run", "--tier", "mid", "--agent-id", "w1"]
    )
    plans = root / ".plans"
    # Active foreign lease → recover refused.
    code = work_once.main(
        ["--root", str(root), "--recover", "--path", "in-progress/a.md",
         "--agent-id", "w2"]
    )
    assert code == 2
    assert plan_lease.owner_of(plans, "in-progress/a.md") == "w1"

    # Expire w1's lease → recover by w2 succeeds and transfers ownership.
    import time

    from plan_lease import Lease, _write_lease_force, lease_path

    _write_lease_force(
        lease_path(plans, "in-progress/a.md"),
        Lease(
            plan_rel="in-progress/a.md",
            agent_id="w1",
            claimed_at=time.time() - 100,
            expires_at=time.time() - 10,
        ),
    )
    code = work_once.main(
        ["--root", str(root), "--recover", "--path", "in-progress/a.md",
         "--agent-id", "w2"]
    )
    assert code == 0
    assert plan_lease.owner_of(plans, "in-progress/a.md") == "w2"


def test_refuse_draft_path(tmp_path):
    root = _root(tmp_path)
    draft = root / ".plans" / "drafts" / "nope.md"
    _plan(draft, preferred="mid")
    code = work_once.main(
        [
            "--root",
            str(root),
            "--path",
            str(draft),
            "--tier",
            "mid",
            "--agent-id",
            "w",
        ]
    )
    assert code == 2


def test_run_refuses_underqualified_without_starting_orchestrate(tmp_path, monkeypatch, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "midwork.md", preferred="small, mid")

    def _boom(*_a, **_k):
        raise AssertionError("orchestrate must not start")

    monkeypatch.setattr(work_once, "run_orchestrate", _boom)
    code = work_once.main(
        [
            "--root", str(root), "--once", "--slug", "midwork",
            "--tier", "small", "--agent-id", "tiny", "--run",
        ]
    )
    assert code == 2
    assert "underqualified" in capsys.readouterr().err
    assert (root / ".plans" / "in-progress" / "midwork.md").is_file()


def test_no_fit_check_picks_mismatch(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "hard.md", preferred="frontier")
    code = work_once.main(
        [
            "--root",
            str(root),
            "--once", "--no-run",
            "--tier",
            "small",
            "--no-fit-check",
            "--agent-id",
            "s",
        ]
    )
    assert code == 0
    assert "in-progress/hard.md" in capsys.readouterr().out


def test_cli_subprocess_list(tmp_path):
    root = _root(tmp_path)
    _plan(root / ".plans" / "bugs" / "b.md", preferred="mid")
    script = Path(__file__).resolve().parent.parent / "scripts" / "work_once.py"
    proc = subprocess.run(
        [
            sys.executable,
            str(script),
            "--root",
            str(root),
            "--list",
            "--tier",
            "mid",
            "--agent-id",
            "cli",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "bugs/b.md" in proc.stdout


def test_resolve_worker_ignores_grok_shaped_agent_id():
    """Lease ids like grok-effort-tier-46 must not promote via --effort."""
    import argparse

    args = argparse.Namespace(
        endpoint=None,
        model=None,
        agent_id="grok-effort-tier-46",
        tier="mid",
        effort="high",
        registry=None,
    )
    w = work_once.resolve_worker(args)
    assert w.name == "work-once"
    assert w.tier == "mid"

    args.effort = "xhigh"
    assert work_once.resolve_worker(args).tier == "mid"

    args.model = "Grok 4.6"
    args.effort = "high"
    w = work_once.resolve_worker(args)
    assert w.tier == "reasoner"


def test_registry_tier_mapping():
    w = Worker("Qwen", "executor-heavy")
    assert w.tier == "mid"


def test_park_via_cli(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "thin.md", preferred="mid")
    code = work_once.main(
        [
            "--root",
            str(root),
            "--path",
            str(root / ".plans" / "features" / "thin.md"),
            "--park",
            "ambiguous",
            "--agent-id",
            "w",
        ]
    )
    assert code == 0
    assert (root / ".plans" / "ambiguous" / "thin.md").is_file()
    assert "ambiguous" in capsys.readouterr().out


# -- site inference-load policy --------------------------------------------

def _registry(tmp_path: Path, *, base_url: str = "http://127.0.0.1:11434/v1",
              local: str = "") -> Path:
    reg = tmp_path / "endpoints.yaml"
    reg.write_text(
        "endpoints:\n"
        "  - name: box\n    tier: swarm\n"
        f"    base_url: {base_url}\n    model: qwen3:4b\n{local}",
        encoding="utf-8",
    )
    return reg


def _set_level(root: Path, level: str) -> None:
    import inference_load as il

    il.write_cache(root / il.DEFAULT_CACHE_REL, il.LoadPolicy(level=level, source="test"))


def test_local_worker_does_not_claim_when_level_is_off(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="small")
    _set_level(root, "off")
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--endpoint", "box",
        "--registry", str(_registry(tmp_path)), "--agent-id", "w",
    ])
    assert code == 1
    assert "capped" in capsys.readouterr().err
    # The plan is left in the ready lane, unclaimed and unleased.
    assert (root / ".plans" / "features" / "a.md").is_file()
    assert not list((root / ".plans" / ".leases").glob("*.json"))


def test_local_worker_claims_when_level_is_full(tmp_path):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="small")
    _set_level(root, "high")
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--endpoint", "box",
        "--registry", str(_registry(tmp_path)), "--agent-id", "w",
    ])
    assert code == 0
    assert (root / ".plans" / "in-progress" / "a.md").is_file()


def test_level_low_bars_a_mid_tier_local_worker(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    _set_level(root, "low")
    reg = _registry(tmp_path)
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--endpoint", "box", "--tier", "mid",
        "--registry", str(reg), "--agent-id", "w",
    ])
    assert code == 1
    assert "not allowed at level=low" in capsys.readouterr().err


def test_cloud_endpoint_is_never_capped_by_site_load(tmp_path):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="small")
    _set_level(root, "off")
    reg = _registry(tmp_path, base_url="https://api.example.com/v1")
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--endpoint", "box",
        "--registry", str(reg), "--agent-id", "w",
    ])
    assert code == 0
    assert (root / ".plans" / "in-progress" / "a.md").is_file()


def test_explicit_local_false_opts_a_private_endpoint_out(tmp_path):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="small")
    _set_level(root, "off")
    reg = _registry(tmp_path, base_url="http://10.0.1.10:8000/v1", local="    local: false\n")
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--endpoint", "box",
        "--registry", str(reg), "--agent-id", "w",
    ])
    assert code == 0


def test_ignore_load_overrides_the_cap(tmp_path):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="small")
    _set_level(root, "off")
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--endpoint", "box", "--ignore-load",
        "--registry", str(_registry(tmp_path)), "--agent-id", "w",
    ])
    assert code == 0


def test_local_worker_flag_gates_without_an_endpoint(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="small")
    _set_level(root, "off")
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--tier", "small", "--local-worker",
        "--agent-id", "w",
    ])
    assert code == 1
    assert "capped" in capsys.readouterr().err


def test_tier_worker_without_local_flag_is_not_gated(tmp_path):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="small")
    _set_level(root, "off")
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--tier", "small", "--agent-id", "w",
    ])
    assert code == 0


def test_unconfigured_site_leaves_local_workers_alone(tmp_path):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="small")
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--endpoint", "box",
        "--registry", str(_registry(tmp_path)), "--agent-id", "w",
    ])
    assert code == 0
    assert (root / ".plans" / "in-progress" / "a.md").is_file()


def test_stale_policy_holds_local_work_by_default(tmp_path, capsys):
    import time

    import inference_load as il

    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="small")
    il.write_cache(
        root / il.DEFAULT_CACHE_REL,
        il.LoadPolicy(level="high", ttl_s=30, received_at=time.time() - 600),
    )
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--endpoint", "box",
        "--registry", str(_registry(tmp_path)), "--agent-id", "w",
    ])
    assert code == 1
    assert "failsafe:hold" in capsys.readouterr().err


def test_crude_parser_strips_inline_comments_on_the_shipped_registry():
    # Regression: the repo's own endpoints.yaml annotates `local: true` with a
    # trailing comment. Parsed naively, that string missed the truthy set and
    # read as NOT local — turning the governor off for that endpoint on any
    # install without PyYAML, the exact case this parser exists for.
    registry = Path(work_once.__file__).resolve().parent / "endpoints.yaml"
    parsed = work_once._parse_endpoints_crude(registry.read_text(encoding="utf-8"))
    h100 = next(e for e in parsed if e["name"] == "h100-executor")
    assert h100["local"] == "true"
    assert h100["base_url"] == "http://10.0.1.10:8000/v1"

    import inference_load as il

    assert il.endpoint_is_local(h100) is True


def test_crude_value_handles_comments_quotes_and_urls():
    assert work_once._crude_value("tier: swarm   # tiny") == "swarm"
    assert work_once._crude_value('model: "qwen3:4b"') == "qwen3:4b"
    assert work_once._crude_value("base_url: http://x/v1#frag") == "http://x/v1#frag"
    assert work_once._crude_value("name: box") == "box"


def test_ensure_worktree_failure_returns_plan_to_ready(tmp_path, monkeypatch):
    root = _root(tmp_path)
    _plan(root / ".plans" / "bugs" / "a.md", preferred="mid")
    from worktree_for_agent import WorktreeError

    def boom(*_a, **_k):
        raise WorktreeError("already checked out at /tmp/other")

    monkeypatch.setattr("worktree_for_agent.ensure_worktree", boom)
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--ensure-worktree",
        "--tier", "mid", "--agent-id", "w", "--slug", "a",
    ])
    assert code == 2
    assert (root / ".plans" / "bugs" / "a.md").is_file()
    assert not (root / ".plans" / "in-progress" / "a.md").is_file()


def test_run_with_ensure_worktree_forwards_worktree_to_orchestrate(tmp_path, monkeypatch):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    captured: list[list[str]] = []

    class Rec:
        path = tmp_path / "wt"
        branch = "feature/a"
        integration = "dev"

    Rec.path.mkdir()

    def fake_ensure(project, agent_id, slug=None):
        return Rec()

    def fake_run(plan_path, extra):
        captured.append(list(extra))
        return 0

    monkeypatch.setattr("worktree_for_agent.ensure_worktree", fake_ensure)
    monkeypatch.setattr(work_once, "run_orchestrate", fake_run)
    code = work_once.main([
        "--root", str(root), "--once", "--run", "--ensure-worktree",
        "--tier", "mid", "--agent-id", "w", "--slug", "a",
    ])
    assert code == 0
    assert captured and captured[0][:2] == ["--worktree", str(Rec.path)]


def test_orchestrate_worktree_args_uses_ensure(tmp_path, monkeypatch):
    class Rec:
        path = tmp_path / "wt"
        branch = "feature/a"

    Rec.path.mkdir()

    def fake_ensure(project, agent_id, slug=None):
        assert slug == "a"
        return Rec()

    monkeypatch.setattr("worktree_for_agent.ensure_worktree", fake_ensure)
    monkeypatch.setattr(work_once, "_git_branch", lambda _p: "feature/a")
    extra = work_once.orchestrate_worktree_args(tmp_path, "w", "a")
    assert extra == ["--worktree", str(Rec.path)]


def test_orchestrate_worktree_args_ensure_fail_omits_worktree(tmp_path, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("not a git repository")

    monkeypatch.setattr("worktree_for_agent.ensure_worktree", boom)
    monkeypatch.setattr(work_once, "_git_branch", lambda _p: "feature/x")
    extra = work_once.orchestrate_worktree_args(tmp_path, "w", "a")
    assert extra == []


def test_orchestrate_worktree_args_skips_mainline(tmp_path, monkeypatch):
    class Rec:
        path = tmp_path / "wt"

    Rec.path.mkdir()

    monkeypatch.setattr(
        "worktree_for_agent.ensure_worktree",
        lambda *a, **k: Rec(),
    )
    monkeypatch.setattr(work_once, "_git_branch", lambda _p: "main")
    extra = work_once.orchestrate_worktree_args(tmp_path, "w", "a")
    assert extra == []


def test_run_forwards_endpoint_and_registry_before_worktree(tmp_path, monkeypatch):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    captured: list[list[str]] = []
    reg = tmp_path / "ep.yaml"
    reg.write_text(
        "endpoints:\n  - name: pin\n    tier: executor\n    model: x\n",
        encoding="utf-8",
    )

    class Rec:
        path = tmp_path / "wt"
        branch = "feature/a"
        integration = "dev"

    Rec.path.mkdir()

    def fake_ensure(project, agent_id, slug=None):
        return Rec()

    def fake_run(plan_path, extra):
        captured.append(list(extra))
        return 0

    monkeypatch.setattr("worktree_for_agent.ensure_worktree", fake_ensure)
    monkeypatch.setattr(work_once, "run_orchestrate", fake_run)
    monkeypatch.setattr(
        work_once,
        "resolve_worker",
        lambda args: work_once.Worker(name="pin", tier="mid"),
    )
    code = work_once.main([
        "--root", str(root), "--once", "--run", "--ensure-worktree",
        "--endpoint", "pin", "--registry", str(reg),
        "--no-fit-check", "--agent-id", "w", "--slug", "a",
    ])
    assert code == 0
    assert captured
    extra = captured[0]
    assert extra[:4] == ["--registry", str(reg), "--endpoint", "pin"]
    assert extra[4:6] == ["--worktree", str(Rec.path)]


def test_run_exit_0_finishes_to_review_needed(tmp_path, monkeypatch):
    root = _root(tmp_path)
    (root / ".plans" / "review-needed").mkdir()
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: 0)

    from plan_finish_gate import FinishGate

    monkeypatch.setattr(work_once, "check_finish", lambda *a, **k: FinishGate(True, "test"))
    code = work_once.main([
        "--root", str(root), "--once", "--slug", "a", "--run",
        "--tier", "mid", "--agent-id", "t", "--no-fit-check",
    ])
    assert code == 0
    assert (root / ".plans" / "review-needed" / "a.md").is_file()
    assert not (root / ".plans" / "in-progress" / "a.md").is_file()


def test_run_exit_0_empty_work_stays_in_progress(tmp_path, monkeypatch):
    root = _root(tmp_path)
    (root / ".plans" / "review-needed").mkdir()
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: 0)
    from plan_finish_gate import FinishGate
    monkeypatch.setattr(
        work_once, "check_finish", lambda *a, **k: FinishGate(False, "plan-only"),
    )
    code = work_once.main([
        "--root", str(root), "--once", "--slug", "a", "--run",
        "--tier", "mid", "--agent-id", "t", "--no-fit-check",
    ])
    assert code == 0
    assert (root / ".plans" / "in-progress" / "a.md").is_file()
    assert not (root / ".plans" / "review-needed" / "a.md").is_file()


def test_run_exit_2_does_not_finish(tmp_path, monkeypatch):
    root = _root(tmp_path)
    (root / ".plans" / "review-needed").mkdir()
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: 2)
    code = work_once.main([
        "--root", str(root), "--once", "--slug", "a", "--run",
        "--tier", "mid", "--agent-id", "t", "--no-fit-check",
    ])
    assert code == 2
    assert (root / ".plans" / "in-progress" / "a.md").is_file()
    assert not (root / ".plans" / "review-needed" / "a.md").is_file()


def _partial_payload() -> dict:
    return {"time": "t", "results": [
        {"task": "one", "status": "ok", "attempts": 1},
        {"task": "two", "status": "escalate", "attempts": 2,
         "history": ["apply: hunk context mismatch in docs/x.md"]},
    ]}


def test_partial_run_is_not_resumed_from_scratch(tmp_path):
    from commit_prep import PARTIAL_RUN_EXIT

    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    calls: list[int] = []

    def fake(_dest, extra):
        calls.append(1)
        _write_out(extra, _partial_payload())
        return PARTIAL_RUN_EXIT

    code = work_once.run_orchestrate_with_resume(
        fake, dest, [], resume=True, out_dir=tmp_path / "runs"
    )
    assert code == PARTIAL_RUN_EXIT and calls == [1]


@pytest.mark.parametrize("tests_green", [True, False])
def test_run_with_one_ok_and_one_failed_task_keeps_work_and_never_finishes(
    git_repo, monkeypatch, tests_green
):
    import commit_prep

    root = git_repo
    for lane in ("features", "in-progress", "review-needed"):
        (root / ".plans" / lane).mkdir(parents=True, exist_ok=True)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    worktrees: list[Path] = []

    def fake_run(_plan, extra):
        wt = Path(extra[extra.index("--worktree") + 1])
        worktrees.append(wt)
        (wt / "step_one.txt").write_text("done\n", encoding="utf-8")
        _write_out(extra, _partial_payload())
        return commit_prep.PARTIAL_RUN_EXIT

    monkeypatch.setattr(work_once, "run_orchestrate", fake_run)
    monkeypatch.setattr(commit_prep, "run_tests", lambda _r: (tests_green, "tests"))
    code = work_once.main([
        "--root", str(root), "--once", "--slug", "a", "--run",
        "--tier", "mid", "--agent-id", "t", "--no-fit-check",
    ])
    assert code == 2
    assert (root / ".plans" / "in-progress" / "a.md").is_file()
    assert not (root / ".plans" / "review-needed" / "a.md").is_file()
    wt = worktrees[0]
    assert (wt / "step_one.txt").is_file()
    committed = subprocess.run(
        ["git", "log", "feature/a", "--format=%s", "--", "step_one.txt"],
        cwd=root, capture_output=True, text=True, check=True,
    ).stdout
    assert committed.startswith("Partial run: ") if tests_green else committed == ""


def test_run_exit_0_no_finish_flag(tmp_path, monkeypatch):
    root = _root(tmp_path)
    (root / ".plans" / "review-needed").mkdir()
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: 0)
    code = work_once.main([
        "--root", str(root), "--once", "--slug", "a", "--run", "--no-finish",
        "--tier", "mid", "--agent-id", "t", "--no-fit-check",
    ])
    assert code == 0
    assert (root / ".plans" / "in-progress" / "a.md").is_file()


def test_once_without_run_flag_still_orchestrates(tmp_path, monkeypatch):
    root = _root(tmp_path)
    (root / ".plans" / "review-needed").mkdir()
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    called: list[int] = []

    def fake_run(plan_path, extra):
        called.append(1)
        return 0

    monkeypatch.setattr(work_once, "run_orchestrate", fake_run)
    from plan_finish_gate import FinishGate
    monkeypatch.setattr(work_once, "check_finish", lambda *a, **k: FinishGate(True, "test"))
    code = work_once.main([
        "--root", str(root), "--once", "--slug", "a",
        "--tier", "mid", "--agent-id", "t", "--no-fit-check",
    ])
    assert code == 0
    assert called == [1]
    assert (root / ".plans" / "review-needed" / "a.md").is_file()


def _write_out(extra, payload: dict) -> None:
    if "--out" not in extra:
        return
    path = Path(extra[extra.index("--out") + 1])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _fmt_payload() -> dict:
    return {
        "time": "2026-11-23T16:37:47",
        "results": [
            {"status": "failed-noop", "history": ["NOOP: explore-only"]},
            {"status": "failed-noop", "history": ["FORMAT: missing footer"]},
            {"status": "escalate", "history": ["APPLY: missing file x"]},
        ],
    }


def _scope_payload() -> dict:
    return {"time": "t", "results": [{"status": "failed-scope", "history": []}]}


def test_classify_format_noop_vs_failed_scope():
    assert work_once.classify_orchestrate_run(
        _fmt_payload(), exit_code=2
    ) == work_once.CLASS_REMOTE
    shuffled = _fmt_payload()
    shuffled["results"] = list(reversed(shuffled["results"]))
    shuffled["results"][0]["status"] = "escalate"
    assert work_once.classify_orchestrate_run(
        shuffled, exit_code=2
    ) == work_once.CLASS_REMOTE
    assert work_once.classify_orchestrate_run(
        _scope_payload(), exit_code=2
    ) == work_once.CLASS_HARD
    assert work_once.classify_orchestrate_run(
        None, exit_code=2, stderr="No healthy endpoint for role 'executor'"
    ) == work_once.CLASS_REMOTE
    assert work_once.classify_orchestrate_run(None, exit_code=0) == work_once.CLASS_OK


def test_resume_loop_succeeds_on_attempt_3(tmp_path):
    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    calls: list[int] = []
    seq = [2, 2, 0]

    def fake(_dest, extra):
        i = len(calls)
        calls.append(1)
        code = seq[i]
        _write_out(extra, _fmt_payload() if code != 0 else {"results": [{"status": "ok"}]})
        return code

    code = work_once.run_orchestrate_with_resume(
        fake, dest, [], resume=True, out_dir=tmp_path / "runs"
    )
    assert code == 0 and calls == [1, 1, 1]


def test_resume_loop_caps_at_five(tmp_path):
    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    calls: list[int] = []

    def fake(_dest, extra):
        calls.append(1)
        _write_out(extra, _fmt_payload())
        return 2

    code = work_once.run_orchestrate_with_resume(
        fake, dest, [], resume=True, out_dir=tmp_path / "runs"
    )
    assert code == 2 and len(calls) == 5


def _explore_only_payload() -> dict:
    hist = ["NOOP: explore-only reply (preflight / fake shell, no patch); not retrying FORMAT"]
    return {"time": "t", "results": [
        {"status": "failed-noop", "history": list(hist)},
        {"status": "failed-noop", "history": list(hist)},
    ]}


def test_resume_loop_uses_full_cap_on_explore_only_and_adds_retry_note(tmp_path):
    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    noted: list[bool] = []

    def fake(_dest, extra):
        noted.append("--no-tools-retry" in extra)
        _write_out(extra, _explore_only_payload())
        return 2

    code = work_once.run_orchestrate_with_resume(
        fake, dest, [], resume=True, out_dir=tmp_path / "runs"
    )
    assert code == 2 and noted == [False, True, True, True, True]


def test_resume_retry_note_stays_after_explore_only_and_success_stops(tmp_path):
    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    seq = [(2, _fmt_payload()), (2, _explore_only_payload()), (2, _fmt_payload()),
           (0, {"results": [{"status": "ok"}]})]
    noted: list[bool] = []

    def fake(_dest, extra):
        code, payload = seq[len(noted)]
        noted.append("--no-tools-retry" in extra)
        _write_out(extra, payload)
        return code

    code = work_once.run_orchestrate_with_resume(
        fake, dest, [], resume=True, out_dir=tmp_path / "runs"
    )
    assert code == 0 and noted == [False, False, True, True]


def test_resume_loop_does_not_retry_failed_scope(tmp_path):
    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    calls: list[int] = []

    def fake(_dest, extra):
        calls.append(1)
        _write_out(extra, _scope_payload())
        return 2

    code = work_once.run_orchestrate_with_resume(
        fake, dest, [], resume=True, out_dir=tmp_path / "runs"
    )
    assert code == 2 and calls == [1]


def test_no_resume_flag_is_one_call(tmp_path):
    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    calls: list[int] = []

    def fake(_dest, extra):
        calls.append(1)
        _write_out(extra, _fmt_payload())
        return 2

    code = work_once.run_orchestrate_with_resume(
        fake, dest, [], resume=False, out_dir=tmp_path / "runs"
    )
    assert code == 2 and calls == [1]


def test_work_once_run_resumes_then_parks(tmp_path, monkeypatch):
    root = _root(tmp_path)
    (root / ".plans" / "review-needed").mkdir()
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    seq = [2, 2, 0]
    calls: list[int] = []

    def fake(_dest, extra):
        i = len(calls)
        calls.append(1)
        code = seq[i]
        _write_out(extra, _fmt_payload() if code else {"results": [{"status": "ok"}]})
        return code

    monkeypatch.setattr(work_once, "run_orchestrate", fake)
    from plan_finish_gate import FinishGate
    monkeypatch.setattr(work_once, "check_finish", lambda *a, **k: FinishGate(True, "test"))
    code = work_once.main([
        "--root", str(root), "--once", "--slug", "a", "--run",
        "--tier", "mid", "--agent-id", "t", "--no-fit-check",
    ])
    assert code == 0 and calls == [1, 1, 1]
    assert (root / ".plans" / "review-needed" / "a.md").is_file()


def test_no_run_skips_orchestrate(tmp_path, monkeypatch):
    root = _root(tmp_path)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")

    def boom(*a, **k):
        raise AssertionError("orchestrate must not run with --no-run")

    monkeypatch.setattr(work_once, "run_orchestrate", boom)
    code = work_once.main([
        "--root", str(root), "--once", "--no-run", "--slug", "a",
        "--tier", "mid", "--agent-id", "t", "--no-fit-check",
    ])
    assert code == 0
    assert (root / ".plans" / "in-progress" / "a.md").is_file()


def test_nick_effort_applies_unless_cli_effort_wins(tmp_path):
    root = _root(tmp_path)
    reg = tmp_path / "ep.yaml"
    overlay = root / "var" / "endpoints.local.yaml"
    overlay.parent.mkdir()
    reg.write_text(
        "endpoints:\n"
        "  - name: pin\n    tier: executor\n    model: grok-4.6\n"
        "    base_url: http://x/v1\n",
        encoding="utf-8",
    )
    overlay.write_text(
        "endpoints:\n  - name: pin\n    aliases: [lightning]\n    effort: low\n",
        encoding="utf-8",
    )
    ns = argparse.Namespace(
        endpoint="lightning", registry=str(reg), root=str(root),
        model=None, tier=None, effort=None,
    )
    w = work_once.resolve_worker(ns)
    assert w.tier == "mid"  # grok + low
    ns.effort = "high"
    w2 = work_once.resolve_worker(ns)
    assert w2.tier == "reasoner"  # CLI --effort wins


def test_orchestrate_worktree_args_propagates_dirty_refusal(monkeypatch, tmp_path: Path):
    import worktree_for_agent

    def boom(*a, **k):
        raise worktree_for_agent.DirtyWorktreeError("dirty")

    monkeypatch.setattr(worktree_for_agent, "ensure_worktree", boom)
    import pytest

    with pytest.raises(worktree_for_agent.DirtyWorktreeError):
        work_once.orchestrate_worktree_args(tmp_path, "agent-a", "slug")


def test_orchestrate_worktree_args_refuses_worktree_error_in_git_project(
    monkeypatch, git_repo: Path
):
    import pytest
    import worktree_for_agent

    def boom(*a, **k):
        raise worktree_for_agent.WorktreeError("path exists but is not a registered git worktree")

    monkeypatch.setattr(worktree_for_agent, "ensure_worktree", boom)
    with pytest.raises(worktree_for_agent.WorktreeError, match="not a registered"):
        work_once.orchestrate_worktree_args(git_repo, "agent-a", "slug")


def test_orchestrate_worktree_args_wraps_other_errors_in_git_project(
    monkeypatch, git_repo: Path
):
    import pytest
    import worktree_for_agent

    for err in (
        subprocess.CalledProcessError(128, ["git", "branch"], stderr="index.lock exists"),
        PermissionError("registry.json"),
        ValueError("corrupt registry"),
    ):
        def boom(*a, _err=err, **k):
            raise _err

        monkeypatch.setattr(worktree_for_agent, "ensure_worktree", boom)
        with pytest.raises(worktree_for_agent.WorktreeError, match="worktree ensure failed") as info:
            work_once.orchestrate_worktree_args(git_repo, "agent-a", "slug")
        assert info.value.__cause__ is err


def test_orchestrate_worktree_args_non_git_project_runs_without_worktree(
    monkeypatch, tmp_path: Path, capsys
):
    import worktree_for_agent

    def boom(*a, **k):
        raise worktree_for_agent.WorktreeError(f"not a git repository: {tmp_path}")

    monkeypatch.setattr(worktree_for_agent, "ensure_worktree", boom)
    assert work_once.orchestrate_worktree_args(tmp_path, "agent-a", "slug") == []
    assert "worktree ensure skipped" in capsys.readouterr().err


def test_run_refuses_before_any_executor_call_when_worktree_path_is_stale(
    monkeypatch, git_repo: Path, capsys
):
    root = _root(git_repo)
    _plan(root / ".plans" / "features" / "a.md", preferred="mid")
    stale = root / "var" / "worktrees" / "w"
    stale.mkdir(parents=True)
    calls: list[list[str]] = []
    monkeypatch.setattr(
        work_once, "run_orchestrate", lambda plan_path, extra: calls.append(extra) or 0
    )
    code = work_once.main([
        "--root", str(root), "--once", "--run",
        "--tier", "mid", "--agent-id", "w", "--slug", "a",
    ])
    assert code == 2
    assert calls == []
    assert stale.is_dir()
    assert (root / ".plans" / "in-progress" / "a.md").is_file()
    assert "not a registered git worktree" in capsys.readouterr().err


def test_named_slug_in_review_needed_stderr_names_lane(tmp_path, capsys):
    root = _root(tmp_path)
    _plan(root / ".plans" / "review-needed" / "parked.md")
    code = work_once.main(
        ["--root", str(root), "--once", "--no-run", "--slug", "parked", "--agent-id", "t"]
    )
    err = capsys.readouterr().err
    assert code == 1
    assert "no matching plan" in err
    assert "review-needed/" in err and "anchor review parked" in err


def test_named_slug_missing_stderr_has_no_lane(tmp_path, capsys):
    root = _root(tmp_path)
    work_once.main(
        ["--root", str(root), "--once", "--no-run", "--slug", "ghost", "--agent-id", "t"]
    )
    err = capsys.readouterr().err
    assert "no matching plan for slug/path" in err


def test_resumes_share_one_deadline_and_hand_back_the_payload(tmp_path):
    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    deadlines: list[str] = []

    def fake(_dest, extra):
        deadlines.append(extra[extra.index("--deadline") + 1])
        _write_out(extra, _fmt_payload())
        return 2

    sink: dict = {}
    work_once.run_orchestrate_with_resume(
        fake, dest, [], resume=True, out_dir=tmp_path / "runs", payload_sink=sink,
    )
    assert len(deadlines) == 5 and len(set(deadlines)) == 1
    assert sink["payload"]["results"]


def test_a_step_driver_run_is_not_resumed(tmp_path):
    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    calls: list[int] = []

    def fake(_dest, extra):
        calls.append(1)
        _write_out(extra, {**_fmt_payload(), "budget": {"spent": False}})
        return 2

    code = work_once.run_orchestrate_with_resume(fake, dest, [], out_dir=tmp_path / "runs")
    assert code == 2 and calls == [1]


def test_no_resume_starts_after_the_deadline(tmp_path):
    import time

    dest = tmp_path / "plan.md"
    dest.write_text("# p\n", encoding="utf-8")
    calls: list[int] = []

    def fake(_dest, extra):
        calls.append(1)
        _write_out(extra, _fmt_payload())
        return 2

    work_once.run_orchestrate_with_resume(
        fake, dest, ["--deadline", str(time.time() - 1)], out_dir=tmp_path / "runs",
    )
    assert calls == [1]


@pytest.mark.parametrize("extra", [
    ["--deadline=12345"], ["--deadline", "12345"],
])
def test_an_explicit_deadline_is_kept_once(extra):
    out, deadline = work_once.with_deadline(list(extra))
    assert deadline == 12345
    assert sum(t == "--deadline" or t.startswith("--deadline=") for t in out) == 1


def test_a_time_budget_in_extra_sets_the_deadline():
    import time

    out, deadline = work_once.with_deadline(["--time-budget", "2"])
    assert 100 < deadline - time.time() <= 120
    assert out[-2:] == ["--deadline", f"{deadline:.0f}"]


def test_a_dangling_deadline_flag_does_not_crash():
    out, _ = work_once.with_deadline(["--deadline"])
    assert out.count("--deadline") == 1 and out[-1] != "--deadline"
