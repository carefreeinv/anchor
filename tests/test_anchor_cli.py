"""`anchor plans|work|review|draft` — the dual-mode contract, proven rather than asserted.

Headless runs (the default whenever stdio is not a terminal) must never block on
input and always emit parseable JSON. `--run` / `--delegate` start a model when
asked; `--list` / `--no-run` do not. Merge still needs an operator decision
(`--approve` or a TTY), through merge_feature's gate onto the integration branch.
"""
from __future__ import annotations

import argparse
import dataclasses
import io
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import anchor_cli
import anchor_ops
import plan_lease
import plan_select
import plan_store
import pytest
import work_once

SCRIPTS = Path(anchor_cli.__file__).resolve().parent

PLAN = """# Plan: {slug}

- **Value:** medium
- **Priority:** {priority}
- **Preferred models:** mid
- **Depends on:** none

## Goal
Do {slug}.

## Steps
1. thing

## Done when
- done
"""


class TTY(io.StringIO):
    def isatty(self) -> bool:
        return True


def cli(argv, *, interactive=False, answers=()):
    """Run the CLI in-process. Returns (exit_code, parsed JSON or text)."""
    out = TTY() if interactive else io.StringIO()
    stdin = TTY() if interactive else io.StringIO()
    feed = iter(answers)

    def read(_prompt: str) -> str:
        try:
            return next(feed)
        except StopIteration:
            raise EOFError from None

    code = anchor_cli.main(argv, stdin=stdin, stdout=out, env={}, read=read)
    text = out.getvalue()
    if not interactive or "--json" in argv:
        return code, json.loads(text)
    return code, text


def test_work_no_run_tty_prints_next_command(project):
    write(project, "features", "f1")
    code, text = cli(
        ["work", "--no-run", "--root", str(project), "--agent-id", "a1"],
        interactive=True,
    )
    assert code == 0
    assert "Run `anchor work --finish f1` to park Plan: f1 in review-needed." in text


def write(project: Path, lane: str, slug: str, priority: str = "P2") -> Path:
    path = project / ".plans" / lane / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(PLAN.format(slug=slug, priority=priority), encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    for lane in ("bugs", "features", "in-progress", "review-needed", "drafts",
                 "completed", "ambiguous", "blocked"):
        (root / ".plans" / lane).mkdir(parents=True)
    return root


# --- mode detection -------------------------------------------------------------


def test_mode_is_interactive_only_with_two_ttys_and_no_override():
    assert anchor_cli.detect_mode(False, stdin=TTY(), stdout=TTY(), env={}).interactive


@pytest.mark.parametrize(
    "flag,stdin,stdout,env,reason",
    [
        (True, TTY(), TTY(), {}, "--non-interactive"),
        (False, TTY(), TTY(), {"ANCHOR_NONINTERACTIVE": "1"}, "ANCHOR_NONINTERACTIVE"),
        (False, io.StringIO(), TTY(), {}, "stdin is not a terminal"),
        (False, TTY(), io.StringIO(), {}, "stdout is not a terminal"),
        (False, object(), TTY(), {}, "stdio not inspectable"),
    ],
)
def test_every_doubt_resolves_to_headless(flag, stdin, stdout, env, reason):
    mode = anchor_cli.detect_mode(flag, stdin=stdin, stdout=stdout, env=env)
    assert not mode.interactive and mode.reason == reason


def test_closed_stdin_is_headless():
    closed = io.StringIO()
    closed.close()
    assert not anchor_cli.detect_mode(False, stdin=closed, stdout=TTY(), env={}).interactive


def test_headless_prompter_cannot_ask():
    ask = anchor_cli.Prompter(anchor_cli.Mode(False, "test"), read=lambda _p: pytest.fail("asked"))
    with pytest.raises(anchor_cli.NeedsOperator):
        ask.choose("x", "Pick", ("a", "b"))
    with pytest.raises(anchor_cli.NeedsOperator):
        ask.text("x", "Say")


# --- plans ------------------------------------------------------------------------


def test_plans_lists_every_lane(project):
    write(project, "bugs", "b1")
    write(project, "drafts", "d1")
    code, doc = cli(["plans", "--root", str(project)])
    assert code == 0 and doc["schema_version"] == 1 and doc["mode"] == "non-interactive"
    assert [(p["lane"], p["slug"]) for p in doc["result"]["plans"]] == [
        ("bugs", "b1"), ("drafts", "d1"),
    ]
    assert doc["result"]["counts"]["bugs"] == 1


def test_missing_plans_tree_is_a_hard_error(tmp_path):
    code, doc = cli(["plans", "--root", str(tmp_path)])
    assert code == 2 and "no .plans/" in doc["error"]


# --- work -------------------------------------------------------------------------


def _mini_registry(root: Path) -> Path:
    reg = root / "endpoints.yaml"
    reg.write_text(
        "endpoints:\n"
        "  - name: nemotron-build\n    tier: executor\n"
        "    base_url: https://integrate.api.nvidia.com/v1\n"
        "    model: pin-model\n"
        "roles:\n  executor: [executor]\n",
        encoding="utf-8",
    )
    return reg


def test_models_list_json_includes_aliases(project):
    reg = _mini_registry(project)
    overlay = project / "var" / "endpoints.local.yaml"
    overlay.parent.mkdir()
    overlay.write_text(
        "endpoints:\n"
        "  - name: nemotron-build\n    aliases: [lightning]\n"
        "    machine: flippy\n    effort: low\n",
        encoding="utf-8",
    )
    code, doc = cli(
        ["models", "list", "--root", str(project), "--registry", str(reg), "--json"]
    )
    assert code == 0
    row = next(r for r in doc["result"]["endpoints"] if r["name"] == "nemotron-build")
    assert row["aliases"] == ["lightning"]
    assert row["machine"] == "flippy"
    assert row["effort"] == "low"
    assert row["model"]


def test_models_nick_writes_overlay_not_shared(project, tmp_path):
    reg = _mini_registry(project)
    overlay = tmp_path / "nick.yaml"
    code, doc = cli([
        "models", "nick", "lightning",
        "--root", str(project),
        "--endpoint", "nemotron-build",
        "--machine", "flippy",
        "--effort", "low",
        "--overlay", str(overlay),
        "--registry", str(reg),
        "--json",
    ])
    assert code == 0
    assert overlay.is_file()
    assert "lightning" in overlay.read_text(encoding="utf-8")
    assert "aliases:" not in reg.read_text(encoding="utf-8")
    assert doc["result"]["name"] == "nemotron-build"
    assert "lightning" in doc["result"]["aliases"]


def test_models_nick_finds_overlay_only_endpoint(project, monkeypatch, tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    overlay = cfg / "endpoints.local.yaml"
    overlay.write_text(
        "endpoints:\n"
        "  - name: nemotron-build\n    tier: executor\n"
        "    base_url: https://integrate.api.nvidia.com/v1\n"
        "    model: pin-model\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ANCHOR_CONFIG_DIR", str(cfg))
    empty = tmp_path / "empty.yaml"
    empty.write_text("endpoints: []\n", encoding="utf-8")
    code, doc = cli([
        "models", "nick", "lightning",
        "--root", str(project),
        "--endpoint", "nemotron-build",
        "--registry", str(empty),
        "--json",
    ])
    assert code == 0, doc
    assert "lightning" in overlay.read_text(encoding="utf-8")
    assert "lightning" in doc["result"]["aliases"]


def test_work_list_resolves_endpoint_nickname(project):
    write(project, "features", "f1")
    reg = _mini_registry(project)
    overlay = project / "var" / "endpoints.local.yaml"
    overlay.parent.mkdir()
    overlay.write_text(
        "endpoints:\n  - name: nemotron-build\n    aliases: [lightning]\n",
        encoding="utf-8",
    )
    code, doc = cli([
        "work", "--list", "--root", str(project),
        "--endpoint", "lightning", "--registry", str(reg), "--tier", "mid",
    ])
    assert code == 0
    (row,) = doc["result"]["plans"]
    assert row["rel"] == "features/f1.md"
    assert row["fit"] == "good"


def test_work_list_uses_plan_select_fit(project):
    write(project, "features", "f1")
    code, doc = cli(["work", "--list", "--root", str(project), "--tier", "mid"])
    assert code == 0
    (row,) = doc["result"]["plans"]
    assert row["rel"] == "features/f1.md" and row["fit"] == "good" and row["deps"] == "met"


def test_work_list_empty_is_nothing_to_do(project):
    code, doc = cli(["work", "--list", "--root", str(project)])
    assert code == 1 and doc["result"]["plans"] == []


def test_work_list_from_nested_cwd_without_root(project, monkeypatch):
    write(project, "features", "f1")
    nested = project / "src" / "pkg"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)
    code, doc = cli(["work", "--list"])
    assert code == 0
    (row,) = doc["result"]["plans"]
    assert row["rel"] == "features/f1.md"


def test_work_list_from_worktree_sees_primary_local_plans(git_repo, monkeypatch):
    features = git_repo / ".plans" / "features"
    features.mkdir(parents=True)
    (features / ".gitkeep").write_text("", encoding="utf-8")
    (git_repo / ".gitignore").write_text("*.local.md\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", ".plans", ".gitignore"],
        cwd=git_repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "-m", "plans skeleton"],
        cwd=git_repo, check=True, capture_output=True,
    )
    write(git_repo, "features", "init-me")
    (features / "init-me.md").rename(features / "init-me.local.md")
    wt = git_repo / "var" / "worktrees" / "agent"
    wt.parent.mkdir(parents=True)
    subprocess.run(
        ["git", "worktree", "add", "-b", "feat-work-list", str(wt)],
        cwd=git_repo, check=True, capture_output=True,
    )
    monkeypatch.chdir(wt)
    code, doc = cli(["work", "--list", "--tier", "mid"])
    assert code == 0
    (row,) = doc["result"]["plans"]
    assert row["slug"] == "init-me"
    code, doc = cli(
        ["work", "--no-run", "init-me", "--tier", "mid", "--agent-id", "wt-agent"],
    )
    assert code == 0
    assert doc["result"]["plan"] == "in-progress/init-me.local.md"


def test_work_list_no_ancestor_plans_is_hard_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, doc = cli(["work", "--list"])
    assert code == 2 and "no .plans/" in doc["error"]


def test_work_claims_and_hands_execution_back(project):
    write(project, "features", "f1", priority="P3")
    write(project, "bugs", "b1")
    code, doc = cli(["work", "--no-run", "--root", str(project), "--agent-id", "a1"])
    assert code == 0
    assert doc["result"]["plan"] == "in-progress/b1.md"
    assert plan_store.owner(project / ".plans", "in-progress/b1.md") == "a1"
    assert [p["step"] for p in doc["pending"]] == ["execute"]
    assert doc["pending"][0]["needs"] == "model"
    assert doc["pending"][0]["detail"] == (
        "Run `anchor work --finish b1` to park Plan: b1 in review-needed."
    )


def test_bare_work_starts_orchestrate(project, monkeypatch):
    import work_once

    seen: list = []

    def fake_orch(dest, extra, **_):
        seen.append(dest)
        return 0

    monkeypatch.setattr(work_once, "run_orchestrate", fake_orch)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1", priority="P3")
    write(project, "bugs", "b1")
    code, doc = cli(["work", "--root", str(project), "--agent-id", "a1"])
    assert code == 0
    assert seen
    assert doc["result"]["plan"] == "review-needed/b1.md"


def test_work_run_headless_starts_orchestrate(project, monkeypatch):
    import work_once

    seen: list = []

    def fake_orch(dest, extra, **_):
        seen.append(dest)
        return 0

    monkeypatch.setattr(work_once, "run_orchestrate", fake_orch)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, doc = cli(["work", "--root", str(project), "--agent-id", "a1", "--run"])
    assert code == 0
    assert seen
    assert doc["result"]["plan"] == "review-needed/f1.md"


def test_work_run_missing_registry_errors(project, tmp_path, monkeypatch):
    import work_once

    ran: list = []
    monkeypatch.setattr(
        work_once, "run_orchestrate", lambda *a, **k: ran.append(True) or 0,
    )
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    missing = tmp_path / "missing.yaml"
    code, doc = cli(
        [
            "work", "--root", str(project), "--agent-id", "a1", "--run",
            "--endpoint", "h100-executor", "--registry", str(missing),
            "--no-fit-check",
        ],
    )
    assert code == 4
    assert "registry not found" in (doc.get("error") or "")
    assert doc["result"]["cannot_delegate"].startswith("registry not found")
    assert not ran
    assert (project / ".plans" / "features" / "f1.md").is_file()
    assert not (project / ".plans" / "in-progress" / "f1.md").exists()


def test_work_run_cannot_delegate_before_claiming(project, monkeypatch):
    """No usable model: a distinct exit 4, said before any claim or lane commit."""
    import anchor_cli
    import work_once

    ran: list = []
    seen: list = []
    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: ran.append(True) or 0)

    def blocker(**kw):
        seen.append(kw)
        return anchor_cli.ExecutorCheck(
            blocker="no reachable executor endpoint in r.yaml, and no NVIDIA Build fallback")

    monkeypatch.setattr(anchor_cli, "executor_blocker", blocker)
    write(project, "bugs", "b1")
    code, doc = cli(["work", "--root", str(project), "--agent-id", "a1", "--run",
                     "--endpoint", "e1", "--effort", "low"])
    assert code == 4
    assert doc["ok"] is False
    assert doc["error"].startswith("cannot delegate: no reachable executor")
    assert "no plan was claimed" in doc["error"]
    assert doc["pending"] == [{
        "step": "execute", "needs": "harness",
        "detail": "no model can run the plan: the calling agent works it itself, "
                  "or fix the fleet and run `anchor work` again",
    }]
    assert seen and seen[0]["endpoint"] == "e1" and seen[0]["effort"] == "low"
    assert not ran
    assert (project / ".plans" / "bugs" / "b1.md").is_file()
    assert not list((project / ".plans" / "in-progress").glob("*.md"))
    assert not (project / ".plans" / ".leases").exists() or not any(
        (project / ".plans" / ".leases").iterdir())


def test_work_no_run_claims_without_checking_executors(project, monkeypatch):
    import anchor_cli

    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **kw: pytest.fail("--no-run must not probe the fleet"))
    write(project, "bugs", "b1")
    code, doc = cli(["work", "--root", str(project), "--agent-id", "a1", "--no-run"])
    assert code == 0
    assert doc["result"]["plan"] == "in-progress/b1.md"


@pytest.mark.real_executor_check
def test_executor_blocker_reasons(tmp_path, monkeypatch):
    import anchor_cli

    monkeypatch.setenv("ANCHOR_PREFER_LOCAL", "1")  # no NVIDIA Build fallback
    kw = dict(endpoint=None, effort=None, overlay_root=tmp_path)
    missing = tmp_path / "missing.yaml"
    assert anchor_cli.executor_blocker(registry=str(missing), **kw).blocker == (
        f"no endpoint registry at {missing}")
    reg = tmp_path / "r.yaml"
    reg.write_text(
        "endpoints:\n"
        "  - name: dead\n"
        "    tier: executor\n"
        "    base_url: http://127.0.0.1:9/v1\n"
        "    model: m\n"
        "roles:\n"
        "  executor: [executor]\n",
        encoding="utf-8",
    )
    why = anchor_cli.executor_blocker(registry=str(reg), **kw).blocker
    assert why == f"no reachable executor endpoint in {reg}, and no NVIDIA Build fallback"
    named = anchor_cli.executor_blocker(registry=str(reg), **{**kw, "endpoint": "nope"}).blocker
    assert named == f"no endpoint named 'nope' in {reg}"
    bad = tmp_path / "bad.yaml"
    bad.write_text("endpoints: [", encoding="utf-8")
    assert anchor_cli.executor_blocker(registry=str(bad), **kw).blocker.startswith(
        f"cannot load {bad}")


@pytest.mark.real_executor_check
def test_executor_check_reports_the_best_reachable_fit_tier(tmp_path, monkeypatch):
    import anchor_client

    class Ep:
        def __init__(self, tier):
            self.tier = tier

    class StubFleet:
        def __init__(self, *_a, **_kw):
            self.endpoints = []

        def executor_candidates(self, _effort=None):
            return [Ep("swarm"), Ep("swarm")]

    reg = tmp_path / "r.yaml"
    reg.write_text("endpoints: []\n", encoding="utf-8")
    monkeypatch.setattr(anchor_client, "Fleet", StubFleet)
    check = anchor_cli.executor_blocker(registry=str(reg), endpoint=None, effort=None,
                                        overlay_root=tmp_path)
    assert check == anchor_cli.ExecutorCheck(fit_tier="small")

    StubFleet.executor_candidates = lambda self, _e=None: [Ep("swarm"), Ep("reasoner")]
    check = anchor_cli.executor_blocker(registry=str(reg), endpoint=None, effort=None,
                                        overlay_root=tmp_path)
    assert check.fit_tier == "reasoner"


def _small_fleet_run(project, monkeypatch, argv=()):
    import work_once

    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **_kw: anchor_cli.ExecutorCheck(fit_tier="small"))
    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: 0)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    return cli(["work", "--root", str(project), "--agent-id", "a1", "--run", *argv])


def _plan_with_preferred(project, lane, slug, preferred, priority="P2"):
    path = write(project, lane, slug, priority=priority)
    text = path.read_text(encoding="utf-8")
    path.write_text(re.sub(r"(?m)^- \*\*Preferred models:\*\*.*$",
                           f"- **Preferred models:** {preferred}", text)
                    if "Preferred models" in text
                    else text.replace("\n\n", f"\n- **Preferred models:** {preferred}\n\n", 1),
                    encoding="utf-8")


def test_small_executors_only_never_claim_a_mid_plan(project, monkeypatch):
    _plan_with_preferred(project, "bugs", "needs-mid", "mid", priority="P1")
    _plan_with_preferred(project, "features", "tiny", "small", priority="P3")
    code, doc = _small_fleet_run(project, monkeypatch)
    assert code == 0, doc
    assert doc["result"]["worker_tier"] == "small"
    assert doc["result"]["plan"] == "review-needed/tiny.md"
    assert (project / ".plans" / "bugs" / "needs-mid.md").is_file()


def test_small_executors_only_and_only_mid_plans_say_why(project, monkeypatch):
    _plan_with_preferred(project, "bugs", "needs-mid", "mid")
    code, doc = _small_fleet_run(project, monkeypatch)
    assert code == 1
    assert any("best executor this machine can reach is small" in n for n in doc["notes"])
    assert (project / ".plans" / "bugs" / "needs-mid.md").is_file()


def test_no_fit_check_or_explicit_tier_still_claims_a_mid_plan(project, monkeypatch):
    _plan_with_preferred(project, "bugs", "needs-mid", "mid")
    code, doc = _small_fleet_run(project, monkeypatch, ["--no-fit-check"])
    assert code == 0 and doc["result"]["plan"] == "review-needed/needs-mid.md"
    assert "worker_tier" not in doc["result"]


def _list_next(project, argv=()):
    code, doc = cli(["work", "--next", "--root", str(project), "--agent-id", "a1", *argv])
    assert code == (1 if doc["result"]["next"]["slug"] is None else 0), doc
    return doc["result"]["next"]


def test_work_next_names_what_a_small_fleet_run_claims(project, monkeypatch):
    _plan_with_preferred(project, "bugs", "needs-mid", "mid", priority="P1")
    _plan_with_preferred(project, "features", "tiny", "small", priority="P3")
    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **_kw: anchor_cli.ExecutorCheck(fit_tier="small"))
    nxt = _list_next(project)
    assert nxt["slug"] == "tiny" and nxt["worker_tier"] == "small"
    assert nxt["command"] == f"anchor work tiny --agent-id a1 --root {project}"
    assert (project / ".plans" / "features" / "tiny.md").is_file()  # nothing claimed
    code, doc = _small_fleet_run(project, monkeypatch)
    assert doc["result"]["plan"] == "review-needed/tiny.md"


def test_work_next_keeps_the_callers_flags(project, monkeypatch):
    _plan_with_preferred(project, "bugs", "needs-mid", "mid")
    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **_kw: anchor_cli.ExecutorCheck(fit_tier="small"))
    nxt = _list_next(project, ["--tier", "mid", "--model", "Some Model"])
    assert nxt["slug"] == "needs-mid" and nxt["worker_tier"] == "mid"
    assert nxt["command"] == (
        f"anchor work needs-mid --tier mid --model 'Some Model' --agent-id a1 --root {project}")
    assert _list_next(project, ["--no-fit-check"])["command"] == (
        f"anchor work needs-mid --agent-id a1 --root {project} --no-fit-check")


def test_work_next_without_an_executor_names_the_no_run_claim(project, monkeypatch):
    write(project, "bugs", "b1")
    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **_kw: anchor_cli.ExecutorCheck(blocker="no reachable executor"))
    nxt = _list_next(project, ["--tier", "mid"])
    assert nxt["cannot_delegate"] == "no reachable executor"
    assert nxt["command"] == f"anchor work --no-run b1 --tier mid --agent-id a1 --root {project}"


def test_work_next_command_claims_as_the_caller(project, monkeypatch, tmp_path):
    """Run verbatim, the command keeps the lease identity, registry and project."""
    write(project, "bugs", "b1")
    registry = tmp_path / "my fleet.yaml"
    registry.write_text(
        "endpoints:\n  - name: box\n    tier: executor\n"
        "    base_url: http://127.0.0.1:8000/v1\n    model: local-model\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **_kw: anchor_cli.ExecutorCheck(fit_tier="mid"))
    monkeypatch.chdir(project)
    code, doc = cli(["work", "--next", "--agent-id", "me 2", "--endpoint", "box",
                     "--registry", str(registry)])
    assert code == 0, doc
    assert doc["result"]["next"]["command"] == (
        f"anchor work b1 --endpoint box --registry '{registry}' --agent-id 'me 2'")


def test_work_next_no_run_previews_the_no_run_claim(project, monkeypatch):
    """`--next --no-run` neither probes nor derives a tier, like the claim it names."""
    _plan_with_preferred(project, "bugs", "needs-mid", "mid", priority="P1")
    _plan_with_preferred(project, "features", "tiny", "small", priority="P3")
    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **_kw: pytest.fail("--no-run must not probe the fleet"))
    monkeypatch.chdir(project)
    code, doc = cli(["work", "--next", "--no-run"])
    assert code == 0, doc
    nxt = doc["result"]["next"]
    assert nxt["slug"] == "needs-mid" and nxt["command"] == "anchor work --no-run needs-mid"
    code, doc = cli(["work", "--no-run"])
    assert doc["result"]["plan"] == "in-progress/needs-mid.md"


def test_work_next_refuses_a_plan_slug(project, monkeypatch):
    """``--next <slug>`` must never answer with some other plan."""
    write(project, "bugs", "aaa")
    write(project, "bugs", "bbb")
    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **_kw: pytest.fail("a refused preview must not probe"))
    code, doc = cli(["work", "--next", "bbb", "--root", str(project)])
    assert code != 0 and doc["action"] == "next"
    assert "anchor work bbb" in doc["error"]
    assert "aaa" not in json.dumps(doc)


def test_work_next_selects_as_the_agent_it_prints(project, monkeypatch):
    write(project, "bugs", "b1")
    seen = []
    import work_once

    def spy(_plans, _worker, args, **_kw):
        seen.append(args.agent_id)
        return iter(())

    monkeypatch.setattr(work_once, "bare_candidates", spy)
    ops_params = anchor_ops.WorkListParams(root=str(project), run=False, agent_id="other")
    ctx = anchor_ops.Ctx(mode=anchor_ops.Mode(False, "test"), agent_id="ambient")
    anchor_ops._preview_next(project / ".plans", ops_params, ctx)
    assert seen == ["other"]


def test_work_next_is_empty_when_nothing_fits(project, monkeypatch):
    _plan_with_preferred(project, "bugs", "needs-mid", "mid")
    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **_kw: anchor_cli.ExecutorCheck(fit_tier="small"))
    nxt = _list_next(project)
    assert nxt["slug"] is None and nxt["command"] is None


def test_work_next_text_line(project):
    write(project, "bugs", "b1")
    code, text = cli(["work", "--next", "--root", str(project), "--tier", "mid"],
                     interactive=True)
    assert "next: anchor work b1 --tier mid" in text


def test_list_does_not_probe_the_fleet(project, monkeypatch):
    write(project, "bugs", "b1")
    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **kw: pytest.fail("--list must stay off the network"))
    code, doc = cli(["work", "--list", "--root", str(project)])
    assert code == 0 and "next" not in doc["result"]


def test_work_run_forwards_endpoint_interactive(project, monkeypatch, tmp_path):
    import work_once

    seen: list[list[str]] = []

    def fake_orch(_dest, extra):
        seen.append(list(extra))
        return 0

    monkeypatch.setattr(work_once, "run_orchestrate", fake_orch)
    monkeypatch.setattr(
        work_once,
        "orchestrate_worktree_args",
        lambda *a, **k: ["--worktree", str(tmp_path / "wt")],
    )
    write(project, "features", "f1")
    reg = tmp_path / "ep.yaml"
    reg.write_text(
        "endpoints:\n  - name: nemoclaw\n    tier: executor\n    model: qwen3:8b\n",
        encoding="utf-8",
    )
    code, _doc = cli(
        [
            "work", "--root", str(project), "--agent-id", "a1", "--run",
            "--endpoint", "nemoclaw", "--registry", str(reg), "--no-fit-check",
        ],
        interactive=True,
    )
    assert code == 0
    assert seen
    extra = seen[0]
    assert extra[:4] == ["--registry", str(reg), "--endpoint", "nemoclaw"]
    assert extra[4:6][0] == "--worktree"
    assert len(extra) >= 6


def test_work_run_refuses_when_worktree_cannot_be_prepared(project, monkeypatch, capsys):
    import work_once
    import worktree_for_agent

    seen: list[list[str]] = []
    monkeypatch.setattr(work_once, "run_orchestrate", lambda _d, extra: seen.append(extra) or 0)

    def boom(*a, **k):
        raise worktree_for_agent.WorktreeError("path exists but is not a registered git worktree")

    monkeypatch.setattr(work_once, "orchestrate_worktree_args", boom)
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--no-fit-check"],
        interactive=True,
    )
    assert code != 0
    assert seen == []
    assert "not a registered git worktree" in capsys.readouterr().err
    assert (project / ".plans" / "in-progress" / "f1.md").is_file()


def test_work_run_interactive_extras_include_worktree(project, monkeypatch, tmp_path):
    import work_once

    seen: list[list[str]] = []
    wt = tmp_path / "agent-wt"
    wt.mkdir()

    class Rec:
        path = wt

    def fake_orch(_dest, extra):
        seen.append(list(extra))
        return 0

    monkeypatch.setattr(work_once, "run_orchestrate", fake_orch)
    monkeypatch.setattr(
        work_once,
        "orchestrate_worktree_args",
        lambda *a, **k: ["--worktree", str(wt)],
    )
    write(project, "features", "f1")
    code, _doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run"],
        interactive=True,
    )
    assert code == 0
    assert seen and seen[0][:2] == ["--worktree", str(wt)]


def test_work_run_interactive_exit_0_parks_review_needed(project, monkeypatch):
    import work_once

    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: 0)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 0
    assert doc["result"]["plan"] == "review-needed/f1.md"
    assert (project / ".plans" / "review-needed" / "f1.md").is_file()
    assert not (project / ".plans" / "in-progress" / "f1.md").is_file()


def test_work_run_interactive_exit_2_stays_in_progress(project, monkeypatch):
    import work_once

    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: 2)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run"],
        interactive=True,
    )
    assert code == 2
    assert (project / ".plans" / "in-progress" / "f1.md").is_file()
    assert not (project / ".plans" / "review-needed" / "f1.md").is_file()
    assert "Run `anchor work f1` to resume Plan: f1." in doc
    incident = project / ".plans" / "bugs" / "cli-fail-work-f1.local.md"
    assert incident.is_file()
    body = incident.read_text(encoding="utf-8")
    assert "in-progress/f1.md" in body
    assert "orchestrate.py exited 2" in body
    assert "bugs/cli-fail-work-f1.local.md" in doc


def test_work_run_unverified_parks_flagged_without_incident(project, monkeypatch):
    import work_once

    payload = {
        "budget": {"spent": False, "stopped_at": None, "reason": "", "step_attempts": 6},
        "results": [{"task": "edit | README | it reads well | mid", "status": "unverified",
                     "attempts": 1, "endpoints": ["ep-a"],
                     "verify": {"status": "unverified", "cell": "it reads well",
                                "log": "no runnable command"}}],
    }
    monkeypatch.setattr(work_once, "run_orchestrate", _spent_run(6, payload))
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run"],
        interactive=True,
    )
    assert code == 0
    parked = project / ".plans" / "review-needed" / "f1.md"
    assert "| 1 | edit | unverified |" in parked.read_text(encoding="utf-8")
    assert not (project / ".plans" / "bugs" / "cli-fail-work-f1.local.md").exists()
    assert not (project / ".plans" / "bugs" / "work-incomplete-f1.local.md").exists()


def test_work_run_format_noop_resumes_until_ok(project, monkeypatch, tmp_path):
    import work_once

    seq = [2, 2, 0]
    calls: list[int] = []
    payload = {
        "results": [
            {"status": "failed-noop", "history": ["FORMAT: missing footer"]},
            {"status": "escalate", "history": ["NOOP: x"]},
        ]
    }

    def fake(_dest, extra, **_):
        i = len(calls)
        calls.append(1)
        code = seq[i]
        if "--out" in extra:
            p = Path(extra[extra.index("--out") + 1])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(payload if code else {"results": [{"status": "ok"}]}))
        return code

    monkeypatch.setattr(work_once, "run_orchestrate", fake)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 0 and calls == [1, 1, 1]
    assert doc["result"]["plan"] == "review-needed/f1.md"


def test_work_run_no_resume_stops_after_one_give_up(project, monkeypatch):
    import work_once

    calls: list[int] = []

    def fake(_dest, extra):
        calls.append(1)
        if "--out" in extra:
            p = Path(extra[extra.index("--out") + 1])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({
                "results": [{"status": "failed-noop", "history": ["FORMAT: x"]}],
            }))
        return 2

    monkeypatch.setattr(work_once, "run_orchestrate", fake)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, _doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--no-resume"],
        interactive=True,
    )
    assert code == 2 and calls == [1]
    assert (project / ".plans" / "in-progress" / "f1.md").is_file()


def test_work_run_interactive_no_finish_keeps_lease(project, monkeypatch):
    import work_once

    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: 0)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--no-finish", "--json"],
        interactive=True,
    )
    assert code == 0
    assert (project / ".plans" / "in-progress" / "f1.md").is_file()
    assert any("no-finish" in n for n in doc["notes"])


def test_work_run_headless_forwards_endpoint(project, monkeypatch):
    import work_once

    seen: list[list[str]] = []

    def fake_orch(_dest, extra, **_):
        seen.append(list(extra))
        return 0

    monkeypatch.setattr(work_once, "run_orchestrate", fake_orch)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run",
         "--endpoint", "h100-executor", "--no-fit-check"],
    )
    assert code == 0
    assert seen and "--endpoint" in seen[0] and "h100-executor" in seen[0]


def test_work_finish_missing_plan_does_not_file_incident(project):
    code, doc = cli(
        ["work", "--finish", "foo", "--root", str(project), "--agent-id", "a1"],
    )
    assert code == 2
    assert "no plan" in (doc.get("error") or "")
    assert not list((project / ".plans" / "bugs").glob("cli-fail*"))
    assert "incident_plan" not in (doc.get("result") or {})


def test_uncaught_work_exception_files_incident_with_traceback(project, monkeypatch):
    import work_once

    def boom(*_a, **_k):
        raise RuntimeError("synthetic crash")

    monkeypatch.setattr(work_once, "pick_claim_one", boom)
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--no-run", "--root", str(project), "--agent-id", "a1"],
    )
    assert code == 2
    assert "RuntimeError" in (doc.get("error") or "")
    incident = project / ".plans" / "bugs" / "cli-fail-work-claim.local.md"
    assert incident.is_file()
    text = incident.read_text(encoding="utf-8")
    assert "synthetic crash" in text
    assert "Traceback" in text
    assert doc["result"]["incident_plan"] == "bugs/cli-fail-work-claim.local.md"


def test_work_heartbeat_finish_return(project):
    plans = project / ".plans"
    write(project, "features", "f1")
    write(project, "features", "f2")
    cli(["work", "f1", "--no-run", "--root", str(project), "--agent-id", "a1"])
    cli(["work", "f2", "--no-run", "--root", str(project), "--agent-id", "a1"])

    code, doc = cli(["work", "--heartbeat", "f1", "--root", str(project), "--agent-id", "a1"])
    assert code == 0 and doc["result"]["plan"] == "in-progress/f1.md"

    code, doc = cli(["work", "--heartbeat", "f1", "--root", str(project), "--agent-id", "other"])
    assert code == 2 and doc["action"] == "heartbeat"
    assert "a1" in doc["error"]

    code, doc = cli(["work", "--finish", "f1", "--root", str(project), "--agent-id", "someone-else"])
    assert code == 2 and "lease holder" in doc["error"]
    assert doc["action"] == "finish"

    code, doc = cli(["work", "--finish", "f1", "--root", str(project), "--agent-id", "a1"])
    assert code == 0 and doc["result"]["plan"] == "review-needed/f1.md"
    assert plan_lease.read_lease(plans, "in-progress/f1.md") is None
    assert doc["pending"][0]["detail"] == "Run `anchor review f1` to review Plan: f1."

    code, doc = cli(["work", "--return", "f2", "--root", str(project), "--agent-id", "a1"])
    assert code == 0 and doc["result"]["plan"] == "features/f2.md"


# --- review -----------------------------------------------------------------------


def test_bare_review_picks_highest_priority(project):
    write(project, "review-needed", "r-low", priority="P3")
    write(project, "review-needed", "b1", priority="P1")
    code, doc = cli(["review", "--no-delegate", "--root", str(project)])
    assert code == 3
    assert doc["result"]["plan"] == "review-needed/b1.md"
    assert doc["action"] == "review"


def test_review_list(project):
    write(project, "review-needed", "r1")
    code, doc = cli(["review", "--list", "--root", str(project)])
    assert code == 0 and [p["slug"] for p in doc["result"]["plans"]] == ["r1"]


def test_review_empty_queue_suggests_promote_when_dev_ahead(git_repo):
    root = git_repo
    for lane in ("bugs", "features", "in-progress", "review-needed", "drafts",
                 "completed", "ambiguous", "blocked"):
        (root / ".plans" / lane).mkdir(parents=True)
    subprocess.run(["git", "checkout", "-b", "dev"], cwd=root, check=True, capture_output=True)
    (root / "extra.txt").write_text("ahead\n", encoding="utf-8")
    subprocess.run(["git", "add", "extra.txt"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "dev ahead"], cwd=root, check=True, capture_output=True)

    code, doc = cli(["review", "--root", str(root)])
    assert code == 2
    assert doc["error"]
    assert "anchor review --promote" in doc["error"]
    assert doc["result"]["promote"]["ahead"] >= 1
    assert doc["result"]["plans"] == []

    code, doc = cli(["review", "--list", "--root", str(root)])
    assert code == 1
    assert doc["error"] is None
    assert doc["result"]["plans"] == []


def test_review_promote_flag_needs_operator_when_ahead(git_repo):
    root = git_repo
    (root / ".plans" / "review-needed").mkdir(parents=True)
    subprocess.run(["git", "checkout", "-b", "dev"], cwd=root, check=True, capture_output=True)
    (root / "extra.txt").write_text("ahead\n", encoding="utf-8")
    subprocess.run(["git", "add", "extra.txt"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "dev ahead"], cwd=root, check=True, capture_output=True)

    code, doc = cli(["review", "--promote", "--root", str(root)])
    assert code == 3
    assert doc["action"] == "promote"
    assert any(p["step"] == "promote-decision" for p in doc["pending"])
    main_sha = subprocess.check_output(
        ["git", "rev-parse", "main"], cwd=root, text=True,
    ).strip()
    dev_sha = subprocess.check_output(
        ["git", "rev-parse", "dev"], cwd=root, text=True,
    ).strip()
    assert main_sha != dev_sha


def test_review_promote_tty_fast_forwards_main(git_repo):
    root = git_repo
    (root / ".plans" / "review-needed").mkdir(parents=True)
    subprocess.run(["git", "checkout", "-b", "dev"], cwd=root, check=True, capture_output=True)
    (root / "extra.txt").write_text("ahead\n", encoding="utf-8")
    subprocess.run(["git", "add", "extra.txt"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "dev ahead"], cwd=root, check=True, capture_output=True)
    dev_sha = subprocess.check_output(
        ["git", "rev-parse", "dev"], cwd=root, text=True,
    ).strip()

    code, doc = cli(
        ["review", "--promote", "--root", str(root), "--json"],
        interactive=True, answers=["promote"],
    )
    assert code == 0, doc
    assert doc["result"]["merged"] is True
    assert doc["result"]["head"] == dev_sha
    assert not doc.get("pending")
    main_sha = subprocess.check_output(
        ["git", "rev-parse", "main"], cwd=root, text=True,
    ).strip()
    assert main_sha == dev_sha
    assert subprocess.check_output(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=root, text=True,
    ).strip() == "dev"


def test_review_promote_skip_leaves_main(git_repo):
    root = git_repo
    (root / ".plans" / "review-needed").mkdir(parents=True)
    subprocess.run(["git", "checkout", "-b", "dev"], cwd=root, check=True, capture_output=True)
    (root / "extra.txt").write_text("ahead\n", encoding="utf-8")
    subprocess.run(["git", "add", "extra.txt"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "dev ahead"], cwd=root, check=True, capture_output=True)
    before = subprocess.check_output(
        ["git", "rev-parse", "main"], cwd=root, text=True,
    ).strip()
    code, doc = cli(
        ["review", "--promote", "--root", str(root), "--json"],
        interactive=True, answers=["skip"],
    )
    assert code == 0, doc
    assert "not promoted" in " ".join(doc.get("notes") or [])
    after = subprocess.check_output(
        ["git", "rev-parse", "main"], cwd=root, text=True,
    ).strip()
    assert after == before


def test_review_headless_stops_for_the_decision_with_the_package(project, tmp_path):
    write(project, "review-needed", "r1")
    code, doc = cli(
        [
            "review", "r1", "--root", str(project),
            "--registry", str(tmp_path / "missing.yaml"),
        ],
    )
    assert code == anchor_cli.EXIT_NEEDS_OPERATOR
    assert doc["result"]["plan"] == "review-needed/r1.md"
    steps = {(p["step"], p["needs"]) for p in doc["pending"]}
    assert steps == {("critic", "model"), ("review-decision", "operator")}
    assert (project / ".plans" / "review-needed" / "r1.md").is_file()


def test_review_delegate_headless_records_verdict(project, critic_fleet):
    write(project, "review-needed", "r1")
    code, doc = cli(
        [
            "review", "r1", "--delegate", "--root", str(project),
            "--registry", str(critic_fleet),
        ],
    )
    assert code == anchor_cli.EXIT_NEEDS_OPERATOR
    assert doc["result"]["critic"]["verdict"] == "REVISE"
    steps = {(p["step"], p["needs"]) for p in doc["pending"]}
    assert ("review-decision", "operator") in steps
    assert ("critic", "model") not in steps
    notes = " ".join(doc.get("notes") or [])
    assert "critic not delegated" not in notes
    assert (project / ".plans" / "review-needed" / "r1.md").is_file()


def test_review_interactive_skip_changes_nothing(project):
    write(project, "review-needed", "r1")
    code, doc = cli(["review", "r1", "--no-delegate", "--root", str(project), "--json"],
                    interactive=True, answers=["skip"])
    assert code == 0 and doc["result"]["decision"] == "skip"
    assert (project / ".plans" / "review-needed" / "r1.md").is_file()


def test_review_needs_work_requires_notes_and_moves(project):
    write(project, "review-needed", "r1")
    code, doc = cli(["review", "r1", "--no-delegate", "--root", str(project), "--json"],
                    interactive=True, answers=["needs-work", "bugs", ""])
    assert code == 3 and doc["pending"][-1]["step"] == "needs-work-notes"
    assert (project / ".plans" / "review-needed" / "r1.md").is_file()

    code, doc = cli(["review", "r1", "--no-delegate", "--root", str(project), "--json"],
                    interactive=True, answers=["needs-work", "bugs", "Done when #1 fails"])
    assert code == 0 and doc["result"]["moved_to"] == "bugs/r1.md"
    body = (project / ".plans" / "bugs" / "r1.md").read_text(encoding="utf-8")
    assert "## Review notes\nDone when #1 fails" in body


def test_review_defer_moves_to_blocked(project):
    write(project, "review-needed", "r1")
    code, doc = cli(["review", "r1", "--no-delegate", "--root", str(project), "--json"],
                    interactive=True, answers=["defer", "waiting on staging"])
    assert code == 0 and doc["result"]["moved_to"] == "blocked/r1.md"


def _bytes(project, rel):
    return (project / ".plans" / rel).read_bytes()


def test_review_needs_work_into_an_occupied_lane_changes_nothing(project):
    write(project, "review-needed", "r1")
    write(project, "features", "r1")
    src, dest = _bytes(project, "review-needed/r1.md"), _bytes(project, "features/r1.md")

    code, doc = cli(["review", "r1", "--no-delegate", "--needs-work", "--to", "features",
                     "--notes", "fix it", "--root", str(project), "--json"])

    assert code == 2
    assert "features/r1.md" in doc["error"] and "review-needed/r1.md" in doc["error"]
    assert _bytes(project, "review-needed/r1.md") == src
    assert _bytes(project, "features/r1.md") == dest


def test_review_defer_into_an_occupied_blocked_changes_nothing(project):
    write(project, "review-needed", "r1")
    write(project, "blocked", "r1")
    src, dest = _bytes(project, "review-needed/r1.md"), _bytes(project, "blocked/r1.md")

    code, doc = cli(["review", "r1", "--no-delegate", "--defer", "--notes", "waiting",
                     "--root", str(project), "--json"])

    assert code == 2
    assert "blocked/r1.md" in doc["error"] and "review-needed/r1.md" in doc["error"]
    assert _bytes(project, "review-needed/r1.md") == src
    assert _bytes(project, "blocked/r1.md") == dest


def test_review_needs_work_move_failure_restores_the_plan(project, monkeypatch):
    import plan_store

    write(project, "review-needed", "r1")
    src = _bytes(project, "review-needed/r1.md")

    def boom(*_a, **_k):
        raise plan_store.PlanMoveError("could not move: disk on fire")

    monkeypatch.setattr(plan_store, "move", boom)
    code, doc = cli(["review", "r1", "--no-delegate", "--needs-work", "--to", "bugs",
                     "--notes", "fix it", "--root", str(project), "--json"])

    assert code == 2 and "disk on fire" in doc["error"]
    assert _bytes(project, "review-needed/r1.md") == src


def test_review_approve_without_branch_archives(project):
    write(project, "review-needed", "r1")
    code, doc = cli(["review", "r1", "--no-delegate", "--root", str(project), "--json"],
                    interactive=True, answers=["approve"])
    assert code == 0 and doc["result"]["moved_to"] == "completed/r1.md"
    assert "merge" not in doc["result"]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo_project(git_repo: Path) -> Path:
    """git repo on main with dev, a feature/r1 branch one commit ahead, .plans ignored."""
    (git_repo / ".gitignore").write_text(".plans/\n", encoding="utf-8")
    _git(git_repo, "add", ".gitignore")
    _git(git_repo, "commit", "-m", "ignore plans")
    _git(git_repo, "branch", "dev")
    _git(git_repo, "checkout", "-b", "feature/r1", "dev")
    (git_repo / "thing.txt").write_text("x\n", encoding="utf-8")
    _git(git_repo, "add", "thing.txt")
    _git(git_repo, "commit", "-m", "r1 work")
    _git(git_repo, "checkout", "dev")
    write(git_repo, "review-needed", "r1")
    return git_repo


def test_review_approve_fast_forwards_through_the_gate(repo_project):
    head = _git(repo_project, "rev-parse", "feature/r1")
    code, doc = cli(["review", "r1", "--no-delegate", "--root", str(repo_project), "--json"],
                    interactive=True, answers=["approve"])
    assert code == 0, doc
    assert doc["result"]["target"] == "dev" and doc["result"]["fast_forward"] is True
    assert doc["result"]["merge"]["ok"] and doc["result"]["merge"]["outcome"] == head
    assert _git(repo_project, "rev-parse", "dev") == head
    assert _git(repo_project, "rev-parse", "main") != head
    assert doc["result"]["moved_to"] == "completed/r1.md"


def test_review_approve_never_makes_a_merge_commit(repo_project):
    (repo_project / "other.txt").write_text("y\n", encoding="utf-8")
    _git(repo_project, "add", "other.txt")
    _git(repo_project, "commit", "-m", "dev moved on")
    dev_before = _git(repo_project, "rev-parse", "dev")
    code, doc = cli(["review", "r1", "--no-delegate", "--root", str(repo_project), "--json"],
                    interactive=True, answers=["approve"])
    assert code == 3
    assert doc["pending"][-1]["step"] == "merge-commit"
    assert doc["pending"][-1]["needs"] == "harness"
    assert _git(repo_project, "rev-parse", "dev") == dev_before
    assert (repo_project / ".plans" / "review-needed" / "r1.md").is_file()


def test_review_headless_never_merges(repo_project):
    dev_before = _git(repo_project, "rev-parse", "dev")
    code, _doc = cli(["review", "r1", "--no-delegate", "--root", str(repo_project)])
    assert code == 3
    assert _git(repo_project, "rev-parse", "dev") == dev_before


def test_review_approve_flag_headless_fast_forwards(repo_project):
    head = _git(repo_project, "rev-parse", "feature/r1")
    code, doc = cli(
        ["review", "r1", "--approve", "--no-delegate", "--root", str(repo_project)],
    )
    assert code == 0, doc
    assert doc["result"]["decision"] == "approve"
    assert _git(repo_project, "rev-parse", "dev") == head
    assert (repo_project / ".plans" / "completed" / "r1.md").is_file()


def test_review_approve_flag_blocks_revise_without_force(project, critic_fleet):
    write(project, "review-needed", "r1")
    code, doc = cli(
        ["review", "r1", "--approve", "--delegate", "--root", str(project),
         "--registry", str(critic_fleet)],
    )
    assert code == 3, doc
    assert (project / ".plans" / "review-needed" / "r1.md").is_file()
    assert not (project / ".plans" / "completed" / "r1.md").exists()
    pending = " ".join(p.get("detail", "") for p in doc.get("pending") or [])
    assert "--force-approve" in pending or "force-approve" in pending.lower() or (
        "REVISE" in (doc.get("error") or "") or "REVISE" in pending
    )


def test_review_force_approve_merges_revise(project, critic_fleet):
    write(project, "review-needed", "r1")
    code, doc = cli(
        ["review", "r1", "--approve", "--force-approve", "--delegate",
         "--root", str(project), "--registry", str(critic_fleet)],
    )
    assert code == 0, doc
    assert doc["result"]["decision"] == "approve"
    assert (project / ".plans" / "completed" / "r1.md").is_file()


# --- draft ------------------------------------------------------------------------


def test_draft_scaffolds_and_hands_prose_back(project):
    code, doc = cli([
        "draft", "new-thing", "--no-delegate", "--shared",
        "--root", str(project), "--goal", "Ship it.",
    ])
    assert code == 0 and doc["result"]["plan"] == "drafts/new-thing.md"
    text = (project / ".plans" / "drafts" / "new-thing.md").read_text(encoding="utf-8")
    assert "## Goal\nShip it." in text
    assert doc["pending"][0]["step"] == "plan-prose"
    assert any(
        p["detail"] == "Run `anchor draft --promote new-thing` to promote new-thing."
        for p in doc["pending"]
    )


def test_draft_title_and_goal_without_a_brief_creates_the_skeleton(project):
    """The skeleton form /draft documents: --title and --goal, no positional brief."""
    code, doc = cli([
        "draft", "--no-delegate", "--root", str(project),
        "--title", "Bare anchor offers init", "--goal", "Say whether the folder is set up.",
    ])
    assert code == 0 and doc["action"] == "create", doc
    assert doc["result"]["plan"] == "drafts/bare-anchor-offers-init.local.md"
    text = (project / ".plans" / "drafts" / "bare-anchor-offers-init.local.md").read_text(
        encoding="utf-8")
    assert "Bare anchor offers init" in text
    assert "## Goal\nSay whether the folder is set up." in text


def test_draft_goal_alone_creates_and_bare_draft_still_lists(project):
    code, doc = cli(["draft", "--no-delegate", "--root", str(project), "--goal", "Fix the thing"])
    assert code == 0 and doc["result"]["plan"] == "drafts/fix-the-thing.local.md"
    code, doc = cli(["draft", "--root", str(project)])
    assert code == 0 and doc["action"] == "list"


def test_draft_local_and_duplicate(project):
    code, doc = cli(["draft", "mine", "--no-delegate", "--root", str(project)])
    assert doc["result"]["plan"] == "drafts/mine.local.md"
    write(project, "features", "taken")
    code, doc = cli(["draft", "taken", "--no-delegate", "--root", str(project)])
    assert code == 2 and "already used" in doc["error"]


def test_infer_ready_lane():
    from anchor_ops import infer_ready_lane

    bug = (
        "# Plan: parser empty verdict\n\n"
        "- **Priority:** P1\n\n"
        "## Goal\nFix the critic parser crash.\n\n"
        "## Steps\n| 1 | Restore parse | x | t | mid |\n"
    )
    feat = (
        "# Plan: add fleet-watch\n\n"
        "- **Value:** high\n\n"
        "## Goal\nAdd a fleet-watch skill.\n"
    )
    skeleton = "# Plan: x\n\n## Goal\nTODO — the outcome, in one paragraph.\n"
    assert infer_ready_lane(bug) == ("bugs", "Goal/title: fix")
    assert infer_ready_lane(feat)[0] == "features"
    assert infer_ready_lane(feat)[1].startswith("Value:")
    assert infer_ready_lane(skeleton) is None
    fix_with_value = "# Plan: fix the TUI\n\n- **Value:** medium\n\n## Goal\nFix the TUI.\n"
    assert infer_ready_lane(fix_with_value)[0] == "features"


def test_draft_promote(project):
    write(project, "drafts", "d1")
    code, doc = cli(["draft", "--promote", "d1", "--root", str(project)])
    assert code == 0, doc
    assert doc["result"]["plan"] == "features/d1.md"
    assert doc["result"]["lane"] == "features"
    assert doc["result"]["lane_reason"].startswith("Value:")
    assert doc["pending"][0]["detail"] == "Run `anchor work d1` to work Plan: d1."


def test_draft_promote_bug_without_to(project):
    path = project / ".plans" / "drafts" / "parser.md"
    path.write_text(
        "# Plan: parser crash\n\n## Goal\nFix the empty-verdict parser.\n\n"
        "## Steps\n1. restore parse\n\n## Done when\n- done\n",
        encoding="utf-8",
    )
    code, doc = cli(["draft", "--promote", "parser", "--root", str(project)])
    assert code == 0, doc
    assert doc["result"]["plan"] == "bugs/parser.md"
    assert doc["result"]["lane"] == "bugs"


def test_draft_promote_to_overrides_value(project):
    write(project, "drafts", "d1")
    code, doc = cli(["draft", "--promote", "d1", "--to", "bugs", "--root", str(project)])
    assert code == 0, doc
    assert doc["result"]["plan"] == "bugs/d1.md"
    assert doc["result"]["lane_reason"] == "--to"


def test_draft_promote_ambiguous_asks(project):
    path = project / ".plans" / "drafts" / "d1.md"
    path.write_text("# Plan: d1\n\n## Goal\nTODO — the outcome, in one paragraph.\n", encoding="utf-8")
    code, doc = cli(["draft", "--promote", "d1", "--root", str(project)])
    assert code == 3 and doc["pending"][0]["step"] == "promote-lane"


# --- delegation -------------------------------------------------------------------


class _StubEndpoint:
    name = "stub"
    last_kw: dict | None = None
    last_system: str | None = None
    last_user: str | None = None
    users: list[str] = []

    def __init__(self, reply: str | list[str]) -> None:
        self.replies = [reply] if isinstance(reply, str) else list(reply)
        self.reply = self.replies[0]
        self.calls = 0
        self.users = []

    def chat(self, messages, **kw) -> str:
        self.calls += 1
        self.last_kw = kw
        _StubEndpoint.last_kw = kw
        sys_txt = next((m["content"] for m in messages if m["role"] == "system"), "")
        user_txt = next((m["content"] for m in messages if m["role"] == "user"), "")
        _StubEndpoint.last_system = sys_txt
        _StubEndpoint.last_user = user_txt
        self.users.append(user_txt)
        return self.replies[min(self.calls - 1, len(self.replies) - 1)]


@pytest.fixture
def stub_fleet(monkeypatch, tmp_path):
    anchor_client = pytest.importorskip("anchor_client")
    reply = PLAN.format(slug="delegated", priority="P2")
    ep = _StubEndpoint(reply)

    class StubFleet:
        def __init__(self, _path, **_kw):
            self.endpoints = [ep]

        def pick(self, _role, effort=None):
            return ep

        def lookup(self, _name):
            return ep

    reg = tmp_path / "endpoints.yaml"
    reg.write_text("endpoints: []\n", encoding="utf-8")
    monkeypatch.setattr(anchor_client, "Fleet", StubFleet)
    return ep, reg


def test_delegation_round_trips_one_step_interactively(project, stub_fleet):
    ep, reg = stub_fleet
    code, doc = cli(["draft", "d2", "--shared", "--root", str(project), "--delegate", "--registry", str(reg),
                     "--json"], interactive=True)
    assert code == 0 and ep.calls == 1
    assert doc["result"]["delegated_to"] == "stub"
    assert doc["pending"][0]["detail"] == (
        "Run `anchor draft --promote d2` to promote d2."
    )
    text = (project / ".plans" / "drafts" / "d2.md").read_text(encoding="utf-8")
    assert text.startswith("# Plan: delegated")


def test_draft_brief_kebabs_and_writes_planner_plan(project, stub_fleet):
    ep, reg = stub_fleet
    code, doc = cli([
        "draft", "a", "short", "brief", "--root", str(project),
        "--registry", str(reg),
    ])
    assert code == 0 and ep.calls == 1
    rel = doc["result"]["plan"]
    assert rel == "drafts/a-short-brief.local.md"
    text = (project / ".plans" / rel).read_text(encoding="utf-8")
    assert "## Goal" in text and "## Steps" in text and "## Done when" in text


def _named_fleet(monkeypatch, tmp_path, name):
    anchor_client = pytest.importorskip("anchor_client")
    ep = _StubEndpoint(PLAN.format(slug="delegated", priority="P2"))
    picked: list[str] = []

    class NamedFleet:
        def __init__(self, _path, **_kw):
            self.endpoints = [ep]

        def pick(self, _role, effort=None):
            picked.append("pick")
            return ep

        def lookup(self, got):
            if got != name:
                raise LookupError(got)
            picked.append(got)
            return ep

    reg = tmp_path / "endpoints.yaml"
    reg.write_text("endpoints: []\n", encoding="utf-8")
    monkeypatch.setattr(anchor_client, "Fleet", NamedFleet)
    return ep, reg, picked


def test_draft_delegate_does_not_swallow_a_quoted_brief(project, monkeypatch, tmp_path):
    ep, reg, picked = _named_fleet(monkeypatch, tmp_path, "h100-planner")
    code, doc = cli([
        "draft", "--delegate", "High-priority feature: ship it", "--root", str(project),
        "--registry", str(reg), "--json",
    ])
    assert code == 0 and doc["action"] != "list"
    assert doc["result"]["plan"] == "drafts/high-priority-feature-ship-it.local.md"
    assert ep.calls == 1 and picked == ["pick"]


def test_draft_delegate_single_unknown_word_is_the_brief(project, monkeypatch, tmp_path):
    ep, reg, picked = _named_fleet(monkeypatch, tmp_path, "h100-planner")
    code, doc = cli([
        "draft", "--delegate", "refactor", "--root", str(project),
        "--registry", str(reg), "--json",
    ])
    assert code == 0 and doc["action"] != "list"
    assert doc["result"]["plan"] == "drafts/refactor.local.md"
    assert picked == ["pick"]


def test_draft_delegate_known_endpoint_then_brief_keeps_both(project, monkeypatch, tmp_path):
    ep, reg, picked = _named_fleet(monkeypatch, tmp_path, "h100-planner")
    code, doc = cli([
        "draft", "--delegate", "h100-planner", "a", "short", "brief",
        "--root", str(project), "--registry", str(reg), "--json",
    ])
    assert code == 0
    assert doc["result"]["plan"] == "drafts/a-short-brief.local.md"
    assert "h100-planner" in picked and "pick" not in picked


def test_draft_delegate_typo_endpoint_with_words_is_announced(
    project, monkeypatch, tmp_path, capsys
):
    ep, reg, picked = _named_fleet(monkeypatch, tmp_path, "h100-planner")
    code, doc = cli([
        "draft", "--delegate", "h100-plannr", "a", "brief", "--root", str(project),
        "--registry", str(reg), "--json",
    ])
    assert code == 0
    assert doc["result"]["plan"] == "drafts/h100-plannr-a-brief.local.md"
    assert picked == ["pick"]
    assert "names no registry endpoint" in capsys.readouterr().err


def test_draft_delegate_brief_with_tab_or_newline_is_the_brief(project, monkeypatch, tmp_path):
    ep, reg, picked = _named_fleet(monkeypatch, tmp_path, "h100-planner")
    code, doc = cli([
        "draft", "--delegate", "ship\tit\nnow", "--root", str(project),
        "--registry", str(reg), "--json",
    ])
    assert code == 0 and doc["action"] != "list"
    assert picked == ["pick"]


def test_draft_delegate_brief_with_no_delegate_still_slugs_from_brief(
    project, monkeypatch, tmp_path
):
    ep, reg, picked = _named_fleet(monkeypatch, tmp_path, "h100-planner")
    code, doc = cli([
        "draft", "--delegate", "High-priority feature: x", "--no-delegate",
        "--root", str(project), "--registry", str(reg), "--json",
    ])
    assert code == 0 and doc["action"] != "list"
    assert doc["result"]["plan"] == "drafts/high-priority-feature-x.local.md"
    assert ep.calls == 0 and picked == []


def test_draft_delegate_malformed_registry_keeps_endpoint_reading(
    project, monkeypatch, tmp_path
):
    anchor_client = pytest.importorskip("anchor_client")

    class BadFleet:
        def __init__(self, *_a, **_kw):
            raise KeyError("name")  # a registry row without `name`

    monkeypatch.setattr(anchor_client, "Fleet", BadFleet)
    reg = tmp_path / "endpoints.yaml"
    reg.write_text("endpoints: []\n", encoding="utf-8")
    import anchor_cli as cli_mod

    ns = argparse.Namespace(
        delegate="refactor", list=False, no_delegate=False,
        registry=str(reg), root=str(project),
    )
    assert cli_mod._brief_after_delegate(ns, ()) == ()
    assert ns.delegate == "refactor"


def test_draft_list_with_delegate_stays_a_list(project, monkeypatch, tmp_path):
    ep, reg, _picked = _named_fleet(monkeypatch, tmp_path, "h100-planner")
    write(project, "drafts", "d1")
    code, doc = cli([
        "draft", "--list", "--delegate", "--root", str(project),
        "--registry", str(reg), "--json",
    ])
    assert code == 0 and doc["action"] == "list" and ep.calls == 0


def test_draft_list_from_inner_skeleton_cwd(tmp_path, monkeypatch):
    outer = tmp_path / "A"
    inner = outer / "B"
    src = inner / "src"
    (outer / ".plans" / "drafts").mkdir(parents=True)
    (inner / ".plans" / "drafts").mkdir(parents=True)
    src.mkdir()
    write(outer, "drafts", "outer-plan")
    (inner / ".plans" / "drafts" / ".gitkeep").write_text("", encoding="utf-8")
    monkeypatch.chdir(inner)
    code, doc = cli(["draft", "--list"])
    assert code == 1, doc
    assert doc["result"]["plans"] == []
    monkeypatch.chdir(src)
    code, doc = cli(["draft", "foo", "--no-delegate"])
    assert code == 0, doc
    assert doc["result"]["plan"] == "drafts/foo.local.md"
    assert (inner / ".plans" / "drafts" / "foo.local.md").is_file()
    assert not (outer / ".plans" / "drafts" / "foo.local.md").exists()


def test_draft_from_outer_gap_binds_outer(tmp_path, monkeypatch):
    outer = tmp_path / "A"
    inner = outer / "B"
    gap = outer / "gap"
    (outer / ".plans" / "drafts").mkdir(parents=True)
    (inner / ".plans" / "drafts").mkdir(parents=True)
    gap.mkdir()
    write(outer, "drafts", "outer-plan")
    write(inner, "drafts", "inner-plan")
    monkeypatch.chdir(gap)
    code, doc = cli(["draft", "--list"])
    assert code == 0, doc
    slugs = {p["slug"] for p in doc["result"]["plans"]}
    assert slugs == {"outer-plan"}


def test_headless_planner_delegates(project, stub_fleet):
    ep, reg = stub_fleet
    code, doc = cli(["draft", "d3", "--root", str(project), "--delegate", "--registry", str(reg)])
    assert code == 0 and ep.calls == 1
    assert doc["result"].get("delegated_to") == "stub"


def test_draft_planner_accepts_fenced_plan(project, stub_fleet):
    ep, reg = stub_fleet
    inner = PLAN.format(slug="fenced", priority="P2")
    ep.replies = [f"Sure.\n```markdown\n{inner}\n```\n"]
    code, doc = cli(["draft", "fenced", "--root", str(project), "--registry", str(reg)])
    assert code == 0 and ep.calls == 1, doc
    assert doc["result"].get("delegated_to") == "stub"
    assert not any(p["step"] == "plan-prose" for p in doc["pending"])
    text = (project / ".plans" / "drafts" / "fenced.local.md").read_text(encoding="utf-8")
    assert text.startswith("# Plan: fenced")
    assert "## Goal" in text


def test_draft_planner_accepts_heading_spacing(project, stub_fleet):
    ep, reg = stub_fleet
    ep.replies = ["""# Plan: spaced

##  Goal
Ship it.

## STEPS
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | TODO | | | |

## Done When
- shipped
"""]
    code, doc = cli(["draft", "spaced", "--root", str(project), "--registry", str(reg)])
    assert code == 0 and ep.calls == 1, doc
    assert doc["result"].get("delegated_to") == "stub"
    assert not any(p["step"] == "plan-prose" for p in doc["pending"])


def test_draft_planner_retries_then_keeps_skeleton_with_snippet(project, stub_fleet):
    ep, reg = stub_fleet
    ep.replies = ["sorry, here is commentary without headings", "still no headings at all"]
    code, doc = cli(["draft", "reject-me", "--root", str(project), "--registry", str(reg)])
    assert code == 0 and ep.calls == 2, doc
    assert any(p["step"] == "plan-prose" for p in doc["pending"])
    notes = " ".join(doc["notes"])
    assert "draft rejected" in notes and "kept skeleton" in notes
    assert "still no headings" in notes
    text = (project / ".plans" / "drafts" / "reject-me.local.md").read_text(encoding="utf-8")
    assert "| 1 | TODO |" in text


def test_draft_planner_retry_writes_second_reply(project, stub_fleet):
    ep, reg = stub_fleet
    ep.replies = ["nope", PLAN.format(slug="recovered", priority="P2")]
    code, doc = cli(["draft", "recovered", "--root", str(project), "--registry", str(reg)])
    assert code == 0 and ep.calls == 2, doc
    assert doc["result"].get("delegated_to") == "stub"
    assert not any(p["step"] == "plan-prose" for p in doc["pending"])
    text = (project / ".plans" / "drafts" / "recovered.local.md").read_text(encoding="utf-8")
    assert text.startswith("# Plan: recovered")


def test_delegate_overlay_root_is_bound_project(tmp_path, monkeypatch):
    anchor_client = pytest.importorskip("anchor_client")
    inner = tmp_path / "A" / "B"
    (inner / ".plans" / "drafts").mkdir(parents=True)
    (inner / "src").mkdir()
    (tmp_path / "A" / ".plans" / "drafts").mkdir(parents=True)
    write(tmp_path / "A", "drafts", "outer-plan")
    seen: list[Path] = []
    ep = _StubEndpoint(PLAN.format(slug="nick", priority="P2"))

    class StubFleet:
        def __init__(self, _path, **kw):
            overlay = kw.get("overlay_root")
            if overlay is not None:
                seen.append(Path(overlay).resolve())
            self.endpoints = [ep]

        def pick(self, _role, effort=None):
            return ep

        def lookup(self, _name):
            return ep

    reg = tmp_path / "endpoints.yaml"
    reg.write_text("endpoints: []\n", encoding="utf-8")
    monkeypatch.setattr(anchor_client, "Fleet", StubFleet)
    monkeypatch.chdir(inner / "src")
    code, doc = cli(["draft", "nick", "--registry", str(reg)])
    assert code == 0, doc
    assert seen and seen[0] == inner.resolve()
    assert (inner / ".plans" / "drafts" / "nick.local.md").is_file()


def test_delegation_without_an_endpoint_names_the_step(project, tmp_path):
    pytest.importorskip("anchor_client")
    write(project, "review-needed", "r1")
    code, doc = cli(["review", "r1", "--root", str(project), "--json", "--delegate",
                     "--registry", str(tmp_path / "missing.yaml")],
                    interactive=True, answers=["skip"])
    assert code == 0
    assert any("no endpoint registry" in n for n in doc["notes"])


# --- no verb blocks with stdin closed (subprocess, real stdio) --------------------

HEADLESS_ARGVS = [
    ["plans"],
    ["plans", "--board"],
    ["work", "--list"],
    ["work", "--no-run"],
    ["review", "--list"],
    ["review", "r1", "--no-delegate"],
    ["review", "r1", "--no-delegate"],
    ["draft"],
    ["draft", "fresh", "--no-delegate"],
    ["draft", "--promote", "d1"],
    ["work", "--heartbeat", "f1"],
    ["work", "--finish", "f1"],
    ["work", "--return", "f1"],
]
OWNED_VERBS = ("--heartbeat", "--finish", "--return")


@pytest.mark.parametrize("close", [False, True], ids=["devnull", "closed"])
@pytest.mark.parametrize("argv", HEADLESS_ARGVS, ids=lambda a: " ".join(a))
def test_no_verb_blocks_with_stdin_closed(project, argv, close):
    write(project, "features", "f1")
    write(project, "review-needed", "r1")
    write(project, "drafts", "d1")
    if any(flag in argv for flag in OWNED_VERBS):
        plan_lease.claim_and_move(project / ".plans", "features/f1.md", "sub")
    cmd = [sys.executable, str(SCRIPTS / "anchor.py"), *argv, "--root", str(project),
           "--agent-id", "sub"] if argv[0] == "work" else [
        sys.executable, str(SCRIPTS / "anchor.py"), *argv, "--root", str(project)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    if close:
        proc.stdin.close()
        proc.stdin = None  # the child sees EOF on a closed pipe; communicate must not flush it
        out, _err = proc.communicate(timeout=30)
    else:
        out, _err = proc.communicate(input="", timeout=30)
    assert proc.returncode in (0, 1, 3), _err
    doc = json.loads(out)
    assert doc["mode"] == "non-interactive" and doc["exit_code"] == proc.returncode
    if "--board" in argv:
        assert doc["verb"] == "plans" and doc["action"] == "board"
        assert "board" in (doc.get("result") or {})


# --- a pip-installed `anchor` can import everything it uses -------------------------


def _script_imports(name: str) -> set[str]:
    import ast

    tree = ast.parse((SCRIPTS / f"{name}.py").read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return {m for m in found if (SCRIPTS / f"{m}.py").is_file()}


def test_pyproject_ships_the_whole_import_closure():
    import re

    text = (SCRIPTS.parent / "pyproject.toml").read_text(encoding="utf-8")
    block = re.search(r"py-modules\s*=\s*\[(.*?)\]", text, re.DOTALL)
    assert block, "py-modules list not found"
    shipped = set(re.findall(r'"([^"]+)"', block.group(1)))

    closure: set[str] = set()
    todo = ["anchor", "anchor_cli"]
    while todo:
        mod = todo.pop()
        if mod not in closure:
            closure.add(mod)
            todo.extend(_script_imports(mod) - closure)
    assert closure <= shipped, f"imported but not packaged: {sorted(closure - shipped)}"


# --- documented commands match --help exactly ------------------------------------


@pytest.mark.parametrize("verb", anchor_cli.VERBS)
def test_docs_quote_help_verbatim(verb):
    page = (SCRIPTS.parent / "docs" / "docs" / "tooling" / "plan-verbs.md").read_text(encoding="utf-8")
    help_text = subprocess.run(
        [sys.executable, str(SCRIPTS / "anchor.py"), verb, "--help"],
        capture_output=True, text=True, check=True,
        env={"COLUMNS": "80", "PATH": "/usr/bin:/bin"},
    ).stdout.rstrip("\n")
    assert f"```text\n{help_text}\n```" in page, (
        f"docs/docs/tooling/plan-verbs.md is stale for `anchor {verb} --help`; "
        "regenerate its Command reference section"
    )


# --- review fixes: race, remote-only branch, critic confirmation ----------------


def test_review_approve_race_never_leaves_a_staged_merge(repo_project):
    """dev advances while the operator is at the prompt (the critic's H1 repro)."""

    def answer_after_dev_moves(_prompt: str) -> str:
        _git(repo_project, "checkout", "-q", "dev")
        (repo_project / "race.txt").write_text("r\n", encoding="utf-8")
        _git(repo_project, "add", "race.txt")
        _git(repo_project, "commit", "-q", "-m", "dev moved during the prompt")
        return "approve"

    out, stdin = TTY(), TTY()
    code = anchor_cli.main(["review", "r1", "--no-delegate", "--root", str(repo_project), "--json"],
                           stdin=stdin, stdout=out, env={}, read=answer_after_dev_moves)
    doc = json.loads(out.getvalue())
    assert code == anchor_cli.EXIT_NEEDS_OPERATOR, doc
    assert doc["pending"][-1]["step"] == "merge-commit"
    assert _git(repo_project, "status", "--porcelain") == ""
    probe = subprocess.run(["git", "-C", str(repo_project), "rev-parse", "-q", "--verify", "MERGE_HEAD"],
                           capture_output=True, text=True)
    assert probe.returncode != 0, "a merge was left staged"
    assert (repo_project / ".plans" / "review-needed" / "r1.md").is_file()


def test_review_approve_with_remote_only_branch_does_not_archive(repo_project, tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    _git(repo_project, "remote", "add", "origin", str(remote))
    _git(repo_project, "push", "-q", "origin", "feature/r1")
    _git(repo_project, "fetch", "-q", "origin")
    _git(repo_project, "branch", "-D", "feature/r1")
    code, doc = cli(["review", "r1", "--no-delegate", "--root", str(repo_project), "--json"],
                    interactive=True, answers=["approve"])
    assert code == 3
    assert doc["result"]["remote_only"] == ["origin/feature/r1"]
    assert doc["pending"][-1]["step"] == "local-branch"
    assert (repo_project / ".plans" / "review-needed" / "r1.md").is_file()


@pytest.mark.parametrize(
    "text,verdict",
    [
        ("## Verdict\n**Verdict: ACCEPT**", "ACCEPT"),
        ("Checklist ok.\n\nVerdict: REVISE — fix H1", "REVISE"),
        ("**Verdict:** escalate", "ESCALATE"),
        ("looks fine but I would REVISE the docs; ACCEPT otherwise", "REVISE"),
        ("no verdict here", "UNKNOWN"),
        # M-A: template options / strikethrough / prior ACCEPT must not fail open
        ("## Verdict\nACCEPT | REVISE (with …) | ESCALATE\n\nREVISE: fix H1", "REVISE"),
        ("## Verdict\n~~ACCEPT~~ **REVISE**", "REVISE"),
        ("Prior round verdict: ACCEPT was premature.\n**Verdict: REVISE**", "REVISE"),
        ("## Verdict\nACCEPT | REVISE | ESCALATE\n\nESCALATE — needs a bigger model", "ESCALATE"),
        # M-A: a prior-round ACCEPT must not fill an empty ## Verdict section
        ("Prior round verdict: ACCEPT was premature.\n## Verdict\n", "UNKNOWN"),
        ("Prior round verdict: ACCEPT was premature.\n## Verdict\nLooks fine.\n\n"
         "## Notes for next task\nACCEPT this later", "UNKNOWN"),
        # Lightning: empty heading then same-line / following word
        ("## Verdict\n## Verdict ACCEPT", "ACCEPT"),
        ("## Verdict ACCEPT", "ACCEPT"),
        ("## Verdict: REVISE", "REVISE"),
        ("## Verdict\n## Verdict\nREVISE", "REVISE"),
        # Lightning ACCEPT + meta mention of REVISE in the same section
        ("## Verdict\nACCEPT\n\nThe constraints against REVISE do not trigger.", "ACCEPT"),
        ("## Verdict\nACCEPT\nDo not REVISE because verification was not pasted.", "ACCEPT"),
        ("## Verdict ACCEPT\nREVISE if VERIFICATION shows pytest exit non-zero.", "ACCEPT"),
        ("## Verdict\nACCEPT\n\n**Verdict: REVISE**", "REVISE"),
        # Packaged critic: ### Verdict ACCEPT, then ### Notes with a backticked example
        ("### Verdict\n**ACCEPT**\n\n### Notes for next task\n"
         "- later `Verdict: REVISE` labeled lines still win.\n", "ACCEPT"),
        ("## Verdict\nACCEPT\n\npytest TIMEOUT after 60s; do not REVISE solely for TIMEOUT.\n",
         "ACCEPT"),
        ("## Verdict\n## ACCEPT", "ACCEPT"),
        ("## Verdict\n## REVISE", "REVISE"),
        ("## Verdict\n## ESCALATE", "ESCALATE"),
    ],
)
def test_critic_verdict(text, verdict):
    assert anchor_cli.critic_verdict(text) == verdict


@pytest.fixture
def critic_fleet(monkeypatch, tmp_path):
    anchor_client = pytest.importorskip("anchor_client")
    ep = _StubEndpoint("Findings: H1 is real.\n\n**Verdict: REVISE**")

    class StubFleet:
        def __init__(self, _path, **_kw):
            self.endpoints = [ep]

        def pick(self, _role, effort=None):
            return ep

        def lookup(self, _name):
            return ep

    reg = tmp_path / "endpoints.yaml"
    reg.write_text("endpoints: []\n", encoding="utf-8")
    monkeypatch.setattr(anchor_client, "Fleet", StubFleet)
    return reg


def test_approve_after_revise_critic_needs_explicit_yes(project, critic_fleet):
    write(project, "review-needed", "r1")
    argv = ["review", "r1", "--root", str(project), "--json", "--delegate",
            "--registry", str(critic_fleet)]
    code, doc = cli(argv, interactive=True, answers=["approve", "no"])
    assert code == 0 and doc["result"]["critic"]["verdict"] == "REVISE"
    assert doc["result"]["decision"] == "skip"
    assert (project / ".plans" / "review-needed" / "r1.md").is_file()

    code, doc = cli(argv, interactive=True, answers=["approve", "yes"])
    assert code == 0 and doc["result"]["moved_to"] == "completed/r1.md"


def test_delegation_reports_a_bad_registry_instead_of_crashing(project, tmp_path):
    pytest.importorskip("anchor_client")
    write(project, "drafts", "d0")
    bad = tmp_path / "endpoints.yaml"
    bad.write_text("endpoints: [ {name: x, tier: mid}\n", encoding="utf-8")  # invalid YAML
    code, doc = cli(["draft", "d9", "--root", str(project), "--json", "--delegate",
                     "--registry", str(bad)], interactive=True)
    assert code == 0
    assert any("cannot load" in n for n in doc["notes"])


def test_delegation_reports_missing_doctrine(project, stub_fleet, monkeypatch):
    import anchor_client

    ep, reg = stub_fleet

    def missing(_rel):
        raise FileNotFoundError("anchor/system-prompts/mythos-core.md")

    monkeypatch.setattr(anchor_client, "load_prompt", missing)
    code, doc = cli(["draft", "d8", "--root", str(project), "--json", "--delegate",
                     "--registry", str(reg)], interactive=True)
    assert code == 0 and ep.calls == 0
    assert any("doctrine" in n for n in doc["notes"])


def test_review_interactive_critic_without_delegate_flag(project, critic_fleet):
    write(project, "review-needed", "r1")
    code, doc = cli(
        ["review", "r1", "--root", str(project), "--json",
         "--registry", str(critic_fleet)],
        interactive=True, answers=["skip"],
    )
    assert code == 0
    assert doc["result"]["critic"]["verdict"] == "REVISE"


def test_review_no_delegate_skips_critic_chat(project, critic_fleet):
    write(project, "review-needed", "r1")
    code, doc = cli(
        ["review", "r1", "--root", str(project), "--json", "--no-delegate",
         "--registry", str(critic_fleet)],
        interactive=True, answers=["skip"],
    )
    assert code == 0
    assert "critic" not in (doc.get("result") or {})


def test_review_delegate_critic_thinks_on(project, critic_fleet):
    write(project, "review-needed", "r1")
    _StubEndpoint.last_kw = None
    code, doc = cli(
        ["review", "r1", "--root", str(project), "--json", "--delegate",
         "--registry", str(critic_fleet)],
        interactive=True, answers=["skip"],
    )
    assert code == 0
    assert _StubEndpoint.last_kw is not None
    assert _StubEndpoint.last_kw.get("thinking") is True
    assert _StubEndpoint.last_kw.get("max_tokens") == 8192
    assert "code critic" in (_StubEndpoint.last_system or "").lower()
    assert "mythos" not in (_StubEndpoint.last_system or "").lower()
    assert doc["result"]["critic"]["verdict"] == "REVISE"
    assert len(doc["result"]["critic"].get("passes") or []) == 2


def test_merge_critic_verdicts():
    from anchor_ops import merge_critic_verdicts

    assert merge_critic_verdicts("ACCEPT", "ACCEPT") == "ACCEPT"
    assert merge_critic_verdicts("ACCEPT", "REVISE") == "REVISE"
    assert merge_critic_verdicts("UNKNOWN", "ACCEPT") == "UNKNOWN"
    assert merge_critic_verdicts("ACCEPT", "UNKNOWN") == "UNKNOWN"
    assert merge_critic_verdicts("UNKNOWN", "REVISE") == "REVISE"


def test_review_critic_passes_disagreement_is_revise(project, monkeypatch, tmp_path):
    pytest.importorskip("anchor_client")
    import anchor_client

    ep = _StubEndpoint([
        "Findings: none.\n\n## Verdict\nACCEPT",
        "H1 is real.\n\n## Verdict\nREVISE",
    ])

    class StubFleet:
        def __init__(self, _path, **_kw):
            self.endpoints = [ep]

        def pick(self, _role, effort=None):
            return ep

        def lookup(self, _name):
            return ep

    reg = tmp_path / "endpoints.yaml"
    reg.write_text("endpoints: []\n", encoding="utf-8")
    monkeypatch.setattr(anchor_client, "Fleet", StubFleet)
    write(project, "review-needed", "r1")
    code, doc = cli(
        ["review", "r1", "--root", str(project), "--json", "--delegate",
         "--registry", str(reg)],
        interactive=True, answers=["skip"],
    )
    assert code == 0
    assert doc["result"]["critic"]["verdict"] == "REVISE"
    assert doc["result"]["critic"]["passes"] == ["ACCEPT", "REVISE"]
    assert any("disagreed" in n for n in doc["notes"])


def test_critic_instruct_last_slice_forbids_chunk_false_revise():
    from anchor_ops import critic_instruct

    mid = critic_instruct(1, 3, last=False)
    assert "do not emit a Verdict" in mid.lower() or "Do not emit a Verdict" in mid
    assert "found = [fb, *found]" not in mid
    last = critic_instruct(3, 3, last=True)
    assert "WHOLE plan" in last
    assert "exactly one word" in last
    assert "No other text in that section" in last
    assert "## Notes" in last
    assert "pytest exit non-zero" in last
    assert "or pytest TIMEOUT" not in last
    assert "TIMEOUT is evidence" in last
    assert "docs-sync OK" in last
    assert "docs-sync OK (or skipped) and earlier slices" not in last
    assert "PICK-ORDER" in last
    assert "found = [fb, *found]" not in last
    assert last.count("REVISE") <= 2


def test_critic_instruct_quotes_prepend_hunk_only_when_flagged():
    from anchor_ops import critic_instruct

    mid = critic_instruct(1, 3, last=False, pick_order=True)
    last = critic_instruct(3, 3, last=True, pick_order=True)
    assert "found = [fb, *found]" in mid
    assert "Pick-order" in mid
    assert "found = [fb, *found]" in last
    assert "Pick-order" in last
    assert "PICK-ORDER" in last
    assert last.count("REVISE") <= 2


PREPEND_BUILD_HUNK = '''
diff --git a/scripts/anchor_client.py b/scripts/anchor_client.py
--- a/scripts/anchor_client.py
+++ b/scripts/anchor_client.py
@@ -620,6 +620,8 @@
                 found.append(ep)
+        fb, _ = self._nvidia_build_fallback()
+        found = [fb, *found]
         return found
'''

APPEND_BUILD_HUNK = '''
diff --git a/scripts/anchor_client.py b/scripts/anchor_client.py
--- a/scripts/anchor_client.py
+++ b/scripts/anchor_client.py
@@ -620,6 +620,8 @@
                 found.append(ep)
+        if not found:
+            found.append(fb)
         return found
'''


# Packaging-only diff: quotes the prepend pattern in ops + tests, no product hunk.
PACKAGING_QUOTE_HUNK = '''
diff --git a/scripts/anchor_ops.py b/scripts/anchor_ops.py
--- a/scripts/anchor_ops.py
+++ b/scripts/anchor_ops.py
@@ -1,3 +1,6 @@
+_PREPEND_BUILD_RE = re.compile(
+    r"found\\s*=\\s*\\[\\s*(?:fb|fallback)\\s*,\\s*\\*\\s*found\\s*\\]"
+)
+    "`found = [fb, *found]` with a non-empty LAN list is a defect"
diff --git a/tests/test_anchor_cli.py b/tests/test_anchor_cli.py
--- a/tests/test_anchor_cli.py
+++ b/tests/test_anchor_cli.py
@@ -1,2 +1,5 @@
+PREPEND_BUILD_HUNK = """
++        found = [fb, *found]
+"""
diff --git a/CHANGELOG.md b/CHANGELOG.md
--- a/CHANGELOG.md
+++ b/CHANGELOG.md
@@ -1,2 +1,3 @@
+- A `found = [fb, *found]` hunk is flagged in VERIFICATION.
'''


def test_critic_pick_order_note_flags_prepend_not_append():
    from anchor_ops import critic_instruct, critic_pick_order_note, critic_verification_block

    bad = critic_pick_order_note(PREPEND_BUILD_HUNK)
    assert bad is not None and "REVISE" in bad
    assert critic_pick_order_note(APPEND_BUILD_HUNK) is None
    assert critic_pick_order_note(PACKAGING_QUOTE_HUNK) is None
    flagged = critic_instruct(1, 1, last=True, pick_order=True)
    assert "found = [fb, *found]" in flagged
    clean_instruct = critic_instruct(1, 1, last=True, pick_order=False)
    assert "found = [fb, *found]" not in clean_instruct
    block = critic_verification_block(
        __import__("pathlib").Path("/tmp"), {}, PREPEND_BUILD_HUNK,
    )
    assert "PICK-ORDER" in block
    clean = critic_verification_block(
        __import__("pathlib").Path("/tmp"), {}, APPEND_BUILD_HUNK,
    )
    assert "PICK-ORDER" not in clean
    quoted = critic_verification_block(
        __import__("pathlib").Path("/tmp"), {}, PACKAGING_QUOTE_HUNK,
    )
    assert "PICK-ORDER" not in quoted


def test_critic_docs_sync_skipped_without_script(tmp_path):
    from anchor_ops import critic_docs_sync, critic_verification_block

    note = critic_docs_sync(tmp_path)
    assert "skipped" in note
    block = critic_verification_block(tmp_path, {}, "")
    assert "VERIFICATION" not in block
    assert "check_docs_sync.py" in block
    assert "pytest skipped (no tests/ in range)" in block
    assert "pytest is not auto-run" not in block


def test_critic_pytest_touched_skips_without_tests(tmp_path):
    from anchor_ops import critic_pytest_paths, critic_pytest_touched

    assert critic_pytest_paths({}) == []
    assert critic_pytest_paths({"changed": ["scripts/anchor_ops.py"]}) == []
    assert critic_pytest_paths(
        {"changed": ["scripts/anchor_ops.py"]}, tmp_path,
    ) == []
    note = critic_pytest_touched(tmp_path, {"changed": ["scripts/foo.py"]})
    assert "skipped" in note
    assert "no tests/" in note


def test_critic_pytest_touched_attaches_failure(tmp_path):
    from anchor_ops import critic_pytest_touched, critic_verification_block

    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_boom.py").write_text(
        "def test_boom():\n    assert False\n", encoding="utf-8",
    )
    pkg = {"changed": ["tests/test_boom.py", "scripts/anchor_ops.py"]}
    note = critic_pytest_touched(tmp_path, pkg)
    assert "pytest exit" in note
    assert "exit 0" not in note.split("\n", 1)[0]
    assert "FAILED" in note or "assert False" in note
    block = critic_verification_block(tmp_path, pkg, "")
    assert "pytest exit" in block
    assert "check_docs_sync.py" in block


def test_critic_pytest_paths_adds_ops_transport_when_ops_changes(tmp_path):
    from anchor_ops import critic_pytest_paths

    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_anchor_ops_transport.py").write_text("# stub\n", encoding="utf-8")
    pkg_ops = {"changed": ["scripts/anchor_ops.py"]}
    paths = critic_pytest_paths(pkg_ops, tmp_path)
    assert paths == ["tests/test_anchor_ops_transport.py"]
    assert critic_pytest_paths({"changed": ["anchor/cli.md"]}, tmp_path) == []
    already = {
        "changed": [
            "scripts/anchor_ops.py",
            "tests/test_anchor_ops_transport.py",
        ],
    }
    assert critic_pytest_paths(already, tmp_path) == [
        "tests/test_anchor_ops_transport.py",
    ]


def test_critic_verification_pytest_uses_feature_worktree(tmp_path, monkeypatch):
    from anchor_ops import critic_verification_block

    root = tmp_path / "primary"
    wt = tmp_path / "wt"
    for p in (root, wt):
        (p / "tests").mkdir(parents=True)
    (root / "tests" / "test_x.py").write_text(
        "def test_x():\n    assert False\n", encoding="utf-8",
    )
    (wt / "tests" / "test_x.py").write_text(
        "def test_x():\n    assert True\n", encoding="utf-8",
    )

    def fake_infer(r, slug, agent_id=None):
        assert slug == "foo"
        return wt

    monkeypatch.setattr("plan_finish_gate.infer_finish_git_dir", fake_infer)
    pkg = {"changed": ["tests/test_x.py"], "slug": "foo"}
    block = critic_verification_block(root, pkg, "")
    assert f"verification cwd: {wt}" in block
    assert "(no feature worktree)" not in block
    assert "pytest exit 0" in block
    assert "assert False" not in block


def test_critic_pytest_timeout_is_evidence_not_revise(tmp_path, monkeypatch):
    import subprocess

    from anchor_ops import critic_pytest_touched

    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_slow.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8",
    )

    def boom(*_a, **_k):
        raise subprocess.TimeoutExpired(cmd="pytest", timeout=1)

    monkeypatch.setattr("anchor_ops.subprocess.run", boom)
    note = critic_pytest_touched(
        tmp_path, {"changed": ["tests/test_slow.py"]}, timeout=1,
    )
    assert "TIMEOUT" in note
    assert "do not ACCEPT" not in note
    assert "treat as failure" not in note


def test_review_critic_prompt_includes_verification(project, critic_fleet):
    write(project, "review-needed", "r1")
    code, doc = cli(
        ["review", "r1", "--root", str(project), "--json", "--delegate",
         "--registry", str(critic_fleet)],
        interactive=True, answers=["skip"],
    )
    assert code == 0
    user = _StubEndpoint.last_user or ""
    assert "VERIFICATION:" in user
    assert "check_docs_sync.py" in user
    assert "Do not REVISE because" in user or "WHOLE plan" in user


def test_diff_chunks_split_on_file_boundaries():
    from anchor_ops import diff_chunks

    a = "diff --git a/a.py b/a.py\n" + ("A" * 100) + "\n"
    b = "diff --git a/b.py b/b.py\n" + ("B" * 100) + "\n"
    chunks = diff_chunks(a + b, limit=150)
    assert len(chunks) == 2
    assert chunks[0].startswith("diff --git a/a.py")
    assert chunks[1].startswith("diff --git a/b.py")
    assert diff_chunks("short") == ["short"]


def _stdout_before_first_prompt(argv):
    """Run interactive review; capture stdout at the first Decision prompt."""
    stdout = TTY()
    seen: list[str] = []

    def read(_prompt: str) -> str:
        seen.append(stdout.getvalue())
        return "skip"

    code = anchor_cli.main(
        argv, stdin=TTY(), stdout=stdout, env={}, read=read,
    )
    return code, seen


def test_delegate_critic_banner_on_stdout_before_first_prompt(project, critic_fleet):
    """Interactive non-JSON review shows the critic on stdout before Decision."""
    write(project, "review-needed", "r1")
    code, seen = _stdout_before_first_prompt(
        ["review", "r1", "--root", str(project), "--delegate",
         "--registry", str(critic_fleet)],
    )
    assert code == 0
    assert seen, "decision prompt never ran"
    assert "--- critic" in seen[0]
    assert "REVISE" in seen[0]


def test_review_not_delegated_prints_skip_before_prompt(project):
    write(project, "review-needed", "r1")
    missing = project / "no-such-endpoints.yaml"
    code, seen = _stdout_before_first_prompt(
        ["review", "r1", "--root", str(project), "--delegate",
         "--registry", str(missing)],
    )
    assert code == 0
    assert seen, "decision prompt never ran"
    assert "critic not delegated" in seen[0]


def test_review_no_delegate_prints_skip_before_prompt(project):
    write(project, "review-needed", "r1")
    code, seen = _stdout_before_first_prompt(
        ["review", "r1", "--root", str(project), "--no-delegate"],
    )
    assert code == 0
    assert seen, "decision prompt never ran"
    assert "critic not delegated" in seen[0]


def test_review_json_skip_needs_no_tty_banner(project, critic_fleet):
    write(project, "review-needed", "r1")
    code, doc = cli(
        ["review", "r1", "--root", str(project), "--json", "--skip",
         "--registry", str(critic_fleet)],
    )
    assert code == 0
    assert doc["result"]["decision"] == "skip"


def test_scaffold_collision_hint_on_platform_flag():
    assert "anchor ./work" in (anchor_cli.scaffold_collision_hint(
        ["work", "--platform", "claude"]) or "")
    with pytest.raises(SystemExit) as ei:
        anchor_cli.main(["work", "--platform", "claude"])
    assert ei.value.code == 2


def test_scaffold_collision_hint_when_verb_named_dir_exists(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    named = tmp_path / "named"
    named.mkdir()
    (named / "review").mkdir()
    assert "anchor ./review" in (anchor_cli.scaffold_collision_hint(
        ["review", "--bogus"], cwd=named) or "")
    assert anchor_cli.scaffold_collision_hint(["review", "--bogus"], cwd=empty) is None


def _release_repo(git_repo: Path) -> Path:
    (git_repo / ".plans" / "features").mkdir(parents=True)
    (git_repo / ".plans" / "features" / "extra.local.md").write_text(
        "# Plan: extra\n- **Priority:** P2\n", encoding="utf-8",
    )
    (git_repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- thing\n",
        encoding="utf-8",
    )
    _git(git_repo, "add", "CHANGELOG.md")
    _git(git_repo, "commit", "-m", "changelog")
    _git(git_repo, "tag", "-a", "v0.1.0", "-m", "v0.1.0")
    _git(git_repo, "checkout", "-b", "feature/extra")
    (git_repo / "extra.txt").write_text("x\n", encoding="utf-8")
    _git(git_repo, "add", "extra.txt")
    _git(git_repo, "commit", "-m", "extra")
    _git(git_repo, "checkout", "main")
    return git_repo


def test_release_dry_run_json_lists_pending(git_repo):
    repo = _release_repo(git_repo)
    code, doc = cli(
        ["release", "--dry-run", "--json", "--skip-review", "--all-pending",
         "--root", str(repo)],
    )
    assert code == 0, doc
    assert doc["action"] == "report"
    assert doc["result"]["suggested_tag"] == "v0.2.0"
    branches = [p["branch"] for p in doc["result"]["pending"]]
    assert "feature/extra" in branches
    tags = subprocess.run(
        ["git", "-C", str(repo), "tag"], capture_output=True, text=True, check=True,
    ).stdout
    assert "v0.2.0" not in tags


def test_release_yes_headless_does_not_tag(git_repo):
    repo = _release_repo(git_repo)
    code, doc = cli(
        ["release", "--yes", "--skip-review", "--json", "--root", str(repo)],
    )
    assert code == 3, doc
    tags = subprocess.run(
        ["git", "-C", str(repo), "tag"], capture_output=True, text=True, check=True,
    ).stdout.split()
    assert "v0.2.0" not in tags


def test_release_yes_tty_tags(git_repo):
    repo = _release_repo(git_repo)
    code, doc = cli(
        ["release", "--yes", "--skip-review", "--json", "--root", str(repo)],
        interactive=True,
    )
    assert code == 0, doc
    assert doc["result"]["tag"] == "v0.2.0"
    tags = subprocess.run(
        ["git", "-C", str(repo), "tag"], capture_output=True, text=True, check=True,
    ).stdout.split()
    assert "v0.2.0" in tags
    cl = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [0.2.0]" in cl


def test_watch_once_help_is_the_verb(tmp_path):
    help_watch = subprocess.run(
        [sys.executable, str(SCRIPTS / "anchor.py"), "watch", "--help"],
        capture_output=True, text=True, check=True,
        env={"COLUMNS": "80", "PATH": "/usr/bin:/bin"},
        cwd=tmp_path,
    ).stdout
    help_flag = subprocess.run(
        [sys.executable, str(SCRIPTS / "anchor.py"), "--watch", "--help"],
        capture_output=True, text=True, check=True,
        env={"COLUMNS": "80", "PATH": "/usr/bin:/bin"},
        cwd=tmp_path,
    ).stdout
    assert help_watch == help_flag
    assert "default 600" in help_watch
    scaffold = subprocess.run(
        [sys.executable, str(SCRIPTS / "anchor.py"), "--help"],
        capture_output=True, text=True, check=True,
        env={"COLUMNS": "80", "PATH": "/usr/bin:/bin"},
        cwd=tmp_path,
    ).stdout
    assert "scaffold a project" in scaffold.lower() or "Anchor doctrine" in scaffold


def test_git_ff_pull_clean_dev_and_skips(tmp_path):
    import anchor_ops as ops

    origin = tmp_path / "origin.git"
    origin.mkdir()
    subprocess.run(["git", "init", "--bare"], cwd=origin, check=True, capture_output=True)
    work = tmp_path / "work"
    subprocess.run(
        ["git", "clone", str(origin), str(work)], check=True, capture_output=True,
    )
    subprocess.run(["git", "-C", str(work), "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", str(work), "config", "user.name", "t"], check=True)
    subprocess.run(["git", "-C", str(work), "checkout", "-b", "dev"], check=True, capture_output=True)
    (work / "f").write_text("a\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "a"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(work), "push", "-u", "origin", "dev"],
        check=True, capture_output=True,
    )
    pulled = ops.git_ff_pull(work)
    assert pulled["ok"] is True
    (work / "f").write_text("dirty\n", encoding="utf-8")
    skipped = ops.git_ff_pull(work)
    assert skipped["skipped"] == "dirty"
    subprocess.run(["git", "-C", str(work), "checkout", "--", "f"], check=True)
    subprocess.run(
        ["git", "-C", str(work), "checkout", "-b", "feature/x"],
        check=True, capture_output=True,
    )
    feat = ops.git_ff_pull(work)
    assert feat["skipped"] == "not-mainline"


def test_watch_once_idle_empty_backlog(project):
    code, doc = cli(
        ["watch", "--once", "--no-run", "--json", "--root", str(project)],
    )
    assert code == 1, doc
    assert doc["result"]["work"]["skipped"] == "no-run"
    assert doc["result"]["review"]["idle"] is True
    assert doc["result"]["interval"] == 600


def test_watch_release_skips_when_head_already_tagged(git_repo):
    import anchor_ops as ops

    for lane in ("bugs", "features", "in-progress", "review-needed", "drafts",
                 "completed", "ambiguous", "blocked"):
        (git_repo / ".plans" / lane).mkdir(parents=True)
    (git_repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n- leftover\n\n## [0.1.0] - 2026-01-01\n",
        encoding="utf-8",
    )
    _git(git_repo, "add", "CHANGELOG.md")
    _git(git_repo, "commit", "-m", "changelog")
    _git(git_repo, "tag", "-a", "v0.1.0", "-m", "v0.1.0")
    assert ops.watch_release_idle_reason(git_repo) == "head-already-tagged"
    code, doc = cli(
        ["watch", "--once", "--no-run", "--release", "--json", "--root", str(git_repo)],
    )
    assert code == 1, doc
    assert doc["result"]["release"]["skipped"] == "head-already-tagged"
    tags = _git(git_repo, "tag")
    assert tags.split() == ["v0.1.0"]
    code2, doc2 = cli(
        ["watch", "--once", "--no-run", "--release", "--json", "--root", str(git_repo)],
    )
    assert code2 == 1, doc2
    assert doc2["result"]["release"]["skipped"] == "head-already-tagged"
    assert _git(git_repo, "tag").split() == ["v0.1.0"]


def test_watch_release_skips_when_unreleased_empty(git_repo):
    import anchor_ops as ops

    for lane in ("bugs", "features", "in-progress", "review-needed", "drafts",
                 "completed", "ambiguous", "blocked"):
        (git_repo / ".plans" / lane).mkdir(parents=True)
    (git_repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Added\n\n## [0.1.0] - 2026-01-01\n",
        encoding="utf-8",
    )
    _git(git_repo, "add", "CHANGELOG.md")
    _git(git_repo, "commit", "-m", "empty unreleased")
    assert ops.watch_release_idle_reason(git_repo) == "unreleased-empty"
    code, doc = cli(
        ["watch", "--once", "--no-run", "--release", "--json", "--root", str(git_repo)],
    )
    assert code == 1, doc
    assert doc["result"]["release"]["skipped"] == "unreleased-empty"
    assert _git(git_repo, "tag") == ""


def test_watch_revise_returns_to_bugs(project, monkeypatch):
    import anchor_ops as ops

    write(project, "review-needed", "r1")

    def fake_critic(params, ctx, ref, pkg, root, res):
        res.data["critic"] = {
            "endpoint": "x",
            "verdict": "REVISE",
            "text": "## Verdict\nREVISE\n\n## Notes\n- overlapping hunks still raise\n",
            "chunks": 1,
            "passes": ["REVISE"],
        }

    monkeypatch.setattr(ops, "_critic", fake_critic)
    code, doc = cli(
        ["watch", "--once", "--no-run", "--json", "--root", str(project)],
    )
    assert code == 0, doc
    assert doc["result"]["review"]["verdict"] == "REVISE"
    assert doc["result"]["review"]["moved_to"] == "bugs/r1.md"
    assert (project / ".plans" / "bugs" / "r1.md").is_file()


def test_watch_accept_without_land_stays(project, monkeypatch):
    import anchor_ops as ops

    write(project, "review-needed", "r1")

    def fake_critic(params, ctx, ref, pkg, root, res):
        res.data["critic"] = {
            "endpoint": "x", "verdict": "ACCEPT",
            "text": "## Verdict\nACCEPT\n", "chunks": 1, "passes": ["ACCEPT"],
        }

    monkeypatch.setattr(ops, "_critic", fake_critic)
    code, doc = cli(
        ["watch", "--once", "--no-run", "--json", "--root", str(project)],
    )
    assert code == 0, doc
    assert doc["result"]["review"]["decision"] == "skip"
    assert (project / ".plans" / "review-needed" / "r1.md").is_file()


def test_watch_land_accept_fast_forwards(repo_project, monkeypatch):
    import anchor_ops as ops

    def fake_critic(params, ctx, ref, pkg, root, res):
        res.data["critic"] = {
            "endpoint": "x", "verdict": "ACCEPT",
            "text": "## Verdict\nACCEPT\n", "chunks": 1, "passes": ["ACCEPT"],
        }

    monkeypatch.setattr(ops, "_critic", fake_critic)
    head = _git(repo_project, "rev-parse", "feature/r1")
    code, doc = cli(
        ["watch", "--once", "--no-run", "--land", "--json", "--root", str(repo_project)],
    )
    assert code == 0, doc
    assert doc["result"]["review"]["decision"] == "approve"
    assert _git(repo_project, "rev-parse", "dev") == head
    assert (repo_project / ".plans" / "completed" / "r1.md").is_file()


def test_watch_land_does_not_force_revise(project, monkeypatch):
    import anchor_ops as ops

    write(project, "review-needed", "r1")

    def fake_critic(params, ctx, ref, pkg, root, res):
        res.data["critic"] = {
            "endpoint": "x", "verdict": "REVISE",
            "text": "## Verdict\nREVISE\n\n- still broken\n",
            "chunks": 1, "passes": ["REVISE"],
        }

    monkeypatch.setattr(ops, "_critic", fake_critic)
    code, doc = cli(
        ["watch", "--once", "--no-run", "--land", "--json", "--root", str(project)],
    )
    assert code == 0, doc
    assert doc["result"]["review"]["decision"] == "needs-work"
    assert (project / ".plans" / "bugs" / "r1.md").is_file()
    assert not (project / ".plans" / "completed" / "r1.md").exists()


def test_watch_work_then_critic_same_tick(project, monkeypatch):
    import anchor_ops as ops

    write(project, "features", "f1")

    def fake_claim(params, answers, ctx):
        (project / ".plans" / "features" / "f1.md").unlink()
        write(project, "review-needed", "f1")
        r = ops.Result("work", "claim")
        r.data["plan"] = "review-needed/f1.md"
        r.data["orchestrate_exit"] = 0
        return r

    def fake_critic(params, ctx, ref, pkg, root, res):
        res.data["critic"] = {
            "endpoint": "x", "verdict": "ACCEPT",
            "text": "## Verdict\nACCEPT\n", "chunks": 1, "passes": ["ACCEPT"],
        }

    monkeypatch.setattr(ops, "op_work_claim", fake_claim)
    monkeypatch.setattr(ops, "_critic", fake_critic)
    code, doc = cli(["watch", "--once", "--json", "--root", str(project)])
    assert code == 0, doc
    assert doc["result"]["work"]["plan"] == "review-needed/f1.md"
    assert doc["result"]["review"]["slug"] == "f1"
    assert doc["result"]["review"]["decision"] == "skip"
    assert (project / ".plans" / "review-needed" / "f1.md").is_file()


def test_watch_cycles_one_returns(project):
    code, doc = cli(
        ["watch", "--watch-cycles", "1", "--no-run", "--json", "--root", str(project)],
    )
    assert code == 1, doc
    assert doc["action"] == "loop"
    assert doc["result"]["ticks"] == 1


def test_git_ff_pull_ignores_untracked_plans(tmp_path):
    import anchor_ops as ops

    origin = tmp_path / "origin.git"
    origin.mkdir()
    subprocess.run(["git", "init", "--bare"], cwd=origin, check=True, capture_output=True)
    work = tmp_path / "work"
    subprocess.run(
        ["git", "clone", str(origin), str(work)], check=True, capture_output=True,
    )
    subprocess.run(["git", "-C", str(work), "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", str(work), "config", "user.name", "t"], check=True)
    subprocess.run(["git", "-C", str(work), "checkout", "-b", "dev"], check=True, capture_output=True)
    (work / "f").write_text("a\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "a"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(work), "push", "-u", "origin", "dev"],
        check=True, capture_output=True,
    )
    (work / ".plans" / "features").mkdir(parents=True)
    (work / ".plans" / "features" / "x.md").write_text("plan\n", encoding="utf-8")
    (work / "scratch.local.md").write_text("local\n", encoding="utf-8")
    pulled = ops.git_ff_pull(work)
    assert pulled["ok"] is True


@pytest.mark.parametrize(
    "text,truncated",
    [
        ("- [x] Done when holds\n- [x] No dead", True),
        ("", False),
        ("   \n", False),
        ("## Verdict\nACCEPT", False),
        ("## Verdict\n", False),
        ("### Verdict\nmaybe", False),
        ("Findings: none. Verdict: ACCEPT", False),
    ],
)
def test_critic_last_truncated(text, truncated):
    import anchor_ops

    assert anchor_ops.critic_last_truncated(text) is truncated


def _critic_retry_run(project, monkeypatch, tmp_path, replies):
    pytest.importorskip("anchor_client")
    import anchor_client

    ep = _StubEndpoint(replies)

    class StubFleet:
        def __init__(self, _path, **_kw):
            self.endpoints = [ep]

        def pick(self, _role, effort=None):
            return ep

        def lookup(self, _name):
            return ep

    reg = tmp_path / "endpoints.yaml"
    reg.write_text("endpoints: []\n", encoding="utf-8")
    monkeypatch.setattr(anchor_client, "Fleet", StubFleet)
    write(project, "review-needed", "r1")
    code, doc = cli(
        ["review", "r1", "--root", str(project), "--json", "--delegate",
         "--critic-passes", "1", "--registry", str(reg)],
        interactive=True, answers=["skip"],
    )
    assert code == 0
    return ep, doc["result"]["critic"]


def test_critic_truncated_last_chunk_retries_succinctly_then_accepts(
    project, monkeypatch, tmp_path
):
    ep, critic = _critic_retry_run(
        project, monkeypatch, tmp_path,
        ["- [x] Done when holds\n- [x] No dead", "## Verdict\nACCEPT"],
    )
    assert critic["verdict"] == "ACCEPT"
    assert ep.calls == 2
    assert "cut off before the verdict" in ep.users[1]
    assert len(ep.users[1]) < len(ep.users[0])
    assert "TEMPLATE:" not in ep.users[1] and "DIFF:" not in ep.users[1]


def test_critic_truncated_last_chunk_stays_unknown_after_cap(
    project, monkeypatch, tmp_path
):
    import anchor_ops

    ep, critic = _critic_retry_run(
        project, monkeypatch, tmp_path, ["- [x] No dead"],
    )
    assert critic["verdict"] == "UNKNOWN"
    assert ep.calls == 1 + anchor_ops.CRITIC_TRUNC_RETRIES


def test_critic_untruncated_reply_is_not_retried(project, monkeypatch, tmp_path):
    ep, critic = _critic_retry_run(
        project, monkeypatch, tmp_path, ["Findings: none.\n\n## Verdict\nREVISE"],
    )
    assert critic["verdict"] == "REVISE"
    assert ep.calls == 1


def test_critic_empty_last_slice_retries_succinctly_then_accepts(
    project, monkeypatch, tmp_path
):
    import anchor_client

    class Empty(anchor_client.EmptyAssistantText):
        pass

    class Ep(_StubEndpoint):
        def chat(self, messages, **kw):
            self.calls += 1
            user = next(m["content"] for m in messages if m["role"] == "user")
            self.users.append(user)
            if "was empty" in user:
                return "## Verdict\nACCEPT"
            raise Empty("nemotron-build: empty assistant content after HTTP 200 "
                        "(finish_reason='length')")

    ep, critic = _critic_retry_run_with(project, monkeypatch, tmp_path, Ep(""))
    assert critic["verdict"] == "ACCEPT"
    assert any("was empty" in u and "TEMPLATE:" not in u for u in ep.users)


def test_critic_empty_last_slice_stays_not_delegated_after_cap(
    project, monkeypatch, tmp_path
):
    import anchor_client

    class Ep(_StubEndpoint):
        def chat(self, messages, **kw):
            self.calls += 1
            raise anchor_client.EmptyAssistantText("empty (finish_reason='length')")

    write(project, "review-needed", "r1")
    reg = _stub_registry(monkeypatch, tmp_path, Ep(""))
    code, doc = cli(
        ["review", "r1", "--root", str(project), "--json", "--delegate",
         "--critic-passes", "1", "--registry", str(reg)],
        interactive=True, answers=["skip"],
    )
    assert "critic" not in doc["result"]
    assert any("critic not delegated" in n for n in doc["notes"])


def test_critic_raised_empty_reply_is_retried_with_thinking_off(
    project, monkeypatch, tmp_path
):
    import anchor_client

    class Ep(_StubEndpoint):
        def chat(self, messages, **kw):
            self.calls += 1
            self.users.append(next(m["content"] for m in messages if m["role"] == "user"))
            self.kws = [*getattr(self, "kws", []), kw]
            if kw.get("thinking", True):
                raise anchor_client.EmptyAssistantText("empty (finish_reason='length')")
            return "## Verdict\nACCEPT"

    ep = Ep("")
    ep, critic = _critic_retry_run_with(project, monkeypatch, tmp_path, ep)
    assert critic["verdict"] == "ACCEPT"
    assert [k.get("thinking", True) for k in ep.kws] == [True, False]


def _two_slice_critic(project, monkeypatch, tmp_path, ep):
    import anchor_ops

    monkeypatch.setattr(anchor_ops, "diff_chunks", lambda _d, limit=0: ["slice-one", "slice-two"])
    write(project, "review-needed", "r1")
    reg = _stub_registry(monkeypatch, tmp_path, ep)
    return cli(
        ["review", "r1", "--root", str(project), "--json", "--delegate",
         "--critic-passes", "1", "--registry", str(reg)],
        interactive=True, answers=["skip"],
    )


def test_critic_empty_earlier_slice_is_retried_then_continues(
    project, monkeypatch, tmp_path
):
    import anchor_client

    class Ep(_StubEndpoint):
        def chat(self, messages, **kw):
            self.calls += 1
            user = next(m["content"] for m in messages if m["role"] == "user")
            self.users.append(user)
            if "slice-one" in user and self.calls <= 2:  # both modes of the first ask
                raise anchor_client.EmptyAssistantText("empty (finish_reason='length')")
            return "## Verdict\nACCEPT" if "slice-two" in user else "no defects here"

    ep = Ep("")
    code, doc = _two_slice_critic(project, monkeypatch, tmp_path, ep)
    assert doc["result"]["critic"]["verdict"] == "ACCEPT"
    assert sum("slice-one" in u for u in ep.users) == 3
    assert any("critic slice was empty" in n for n in doc["notes"])


def test_critic_empty_earlier_slice_stays_not_delegated_after_cap(
    project, monkeypatch, tmp_path
):
    import anchor_client
    import anchor_ops

    class Ep(_StubEndpoint):
        def chat(self, messages, **kw):
            self.calls += 1
            raise anchor_client.EmptyAssistantText("empty (finish_reason='length')")

    ep = Ep("")
    code, doc = _two_slice_critic(project, monkeypatch, tmp_path, ep)
    assert "critic" not in doc["result"]
    assert any("critic not delegated" in n for n in doc["notes"])
    assert ep.calls == 2 * (1 + anchor_ops.CRITIC_TRUNC_RETRIES)  # thinking on + off per ask


def test_critic_hung_endpoint_fails_closed_within_bound(project, monkeypatch, tmp_path):
    import threading as _t

    gate = _t.Event()

    class Ep(_StubEndpoint):
        def chat(self, messages, **kw):
            self.calls += 1
            gate.wait(5)
            return "## Verdict\nACCEPT"

    monkeypatch.setenv("ANCHOR_CRITIC_WALL_SECONDS", "0.2")
    t0 = time.monotonic()
    write(project, "review-needed", "r1")
    reg = _stub_registry(monkeypatch, tmp_path, Ep(""))
    try:
        code, doc = cli(
            ["review", "r1", "--root", str(project), "--json", "--delegate",
             "--critic-passes", "1", "--registry", str(reg)],
            interactive=True, answers=["skip"],
        )
    finally:
        gate.set()
    assert "critic" not in doc["result"]
    assert any("critic wait bound" in n for n in doc["notes"])
    assert time.monotonic() - t0 < 3


def test_critic_wall_seconds_env(monkeypatch):
    monkeypatch.delenv("ANCHOR_CRITIC_WALL_SECONDS", raising=False)
    assert anchor_cli.critic_wall_seconds() == anchor_cli.CRITIC_WALL_SECONDS
    monkeypatch.setenv("ANCHOR_CRITIC_WALL_SECONDS", "12")
    assert anchor_cli.critic_wall_seconds() == 12.0
    monkeypatch.setenv("ANCHOR_CRITIC_WALL_SECONDS", "junk")
    assert anchor_cli.critic_wall_seconds() == anchor_cli.CRITIC_WALL_SECONDS
    for bad in ("0", "-5"):
        monkeypatch.setenv("ANCHOR_CRITIC_WALL_SECONDS", bad)
        assert anchor_cli.critic_wall_seconds() == anchor_cli.CRITIC_WALL_SECONDS


def test_critic_empty_retry_reply_keeps_revise_and_endpoint_name(
    project, monkeypatch, tmp_path
):
    import anchor_client

    class Ep(_StubEndpoint):
        name = "retry-ep"

        def chat(self, messages, **kw):
            self.calls += 1
            user = next(m["content"] for m in messages if m["role"] == "user")
            if "was empty" in user:
                return "## Verdict\nREVISE"
            raise anchor_client.EmptyAssistantText("empty (finish_reason='length')")

    _ep, critic = _critic_retry_run_with(project, monkeypatch, tmp_path, Ep(""))
    assert critic["verdict"] == "REVISE"
    assert critic["endpoint"] == "retry-ep"


def _stub_registry(monkeypatch, tmp_path, ep):
    pytest.importorskip("anchor_client")
    import anchor_client

    class StubFleet:
        def __init__(self, _path, **_kw):
            self.endpoints = [ep]

        def pick(self, _role, effort=None):
            return ep

        def lookup(self, _name):
            return ep

    reg = tmp_path / "endpoints.yaml"
    reg.write_text("endpoints: []\n", encoding="utf-8")
    monkeypatch.setattr(anchor_client, "Fleet", StubFleet)
    return reg


def _critic_retry_run_with(project, monkeypatch, tmp_path, ep):
    write(project, "review-needed", "r1")
    reg = _stub_registry(monkeypatch, tmp_path, ep)
    code, doc = cli(
        ["review", "r1", "--root", str(project), "--json", "--delegate",
         "--critic-passes", "1", "--registry", str(reg)],
        interactive=True, answers=["skip"],
    )
    assert code == 0
    return ep, doc["result"]["critic"]


def _list_fit(project, *extra):
    code, doc = cli(["work", "--list", "--root", str(project), *extra])
    assert code == 0, doc
    (row,) = doc["result"]["plans"]
    return row["fit"]


def _plan_fit_fit(project, *extra):
    import plan_fit

    args = plan_fit.argparse.Namespace(
        endpoint=None, registry=None, tier="mid", model=None, effort=None,
    )
    for k, v in zip(extra[::2], extra[1::2]):
        setattr(args, k, v)
    worker = plan_fit._resolve_worker(args)
    (rec,) = plan_fit.inventory_ready(project / ".plans", worker)
    return rec.fit.value


def test_work_list_grok_effort_high_matches_plan_fit(project):
    write(project, "bugs", "b1")  # Preferred: mid
    got = _list_fit(project, "--tier", "mid", "--model", "Grok 4.6", "--effort", "high")
    assert got == "overqualified"
    assert got == _plan_fit_fit(project, "model", "Grok 4.6", "effort", "high")


def test_work_list_effort_without_model_stays_mid(project):
    """Documented rule: the Grok effort map needs a Grok --model."""
    write(project, "bugs", "b1")
    assert _list_fit(project, "--effort", "high") == "good"
    assert _list_fit(project, "--tier", "mid", "--effort", "high") == "good"


def test_work_list_non_grok_model_effort_does_not_change_fit(project):
    write(project, "bugs", "b1")
    assert _list_fit(project, "--tier", "mid", "--model", "gpt-5", "--effort", "high") == "good"


def test_work_help_mentions_grok_effort_map(capsys):
    with pytest.raises(SystemExit):
        anchor_cli.main(["work", "--help"], stdin=io.StringIO(), stdout=io.StringIO(), env={})
    out = capsys.readouterr().out
    assert "Grok" in out and "--model" in out and "xhigh" in out


def test_work_named_slug_in_review_needed_names_lane_and_verb(project):
    write(project, "review-needed", "parked")
    code, doc = cli(["work", "--no-run", "--json", "--root", str(project), "parked"])
    assert code == 1
    data = doc["result"]
    assert data["lane"] == "review-needed"
    assert data["rel"] == "review-needed/parked.md"
    assert "anchor review parked" in data["hint"]


def test_work_named_slug_missing_has_no_false_lane(project):
    code, doc = cli(["work", "--no-run", "--json", "--root", str(project), "ghost"])
    assert code == 1
    assert "lane" not in doc["result"]
    assert "hint" not in doc["result"]


@pytest.mark.parametrize(
    ("lane", "verb"),
    [
        ("blocked", "unblock it by hand"),
        ("completed", "already done"),
        ("drafts", "/draft --load"),
        ("ambiguous", "clarify it by hand"),
    ],
)
def test_work_named_slug_names_lane_and_next_verb(project, lane, verb):
    write(project, lane, "parked")
    code, doc = cli(["work", "--no-run", "--json", "--root", str(project), "parked"])
    assert code == 1
    assert doc["result"]["lane"] == lane
    assert f"{lane}/" in doc["result"]["hint"]
    assert f"next: {verb}" in doc["result"]["hint"]


def test_work_named_slug_foreign_in_progress_is_hard_refuse(project):
    write(project, "in-progress", "theirs")
    code, doc = cli(["work", "--no-run", "--json", "--root", str(project), "theirs"])
    assert code == 2
    text = json.dumps(doc)
    assert "in-progress/theirs.md" in text
    assert "no active lease" in text
    assert "owned by another agent" not in text


def test_work_named_slug_live_lease_names_holder_without_recover(project):
    write(project, "in-progress", "theirs")
    plan_lease.claim(project / ".plans", "in-progress/theirs.md", "agent-other")
    code, doc = cli(["work", "--no-run", "--json", "--root", str(project), "theirs"])
    assert code == 2
    text = json.dumps(doc)
    assert "agent-other" in text
    assert "leave it alone" in text
    assert "recover" not in text


def test_work_named_slug_expired_lease_suggests_recover(project):
    write(project, "in-progress", "theirs")
    plans = project / ".plans"
    plan_lease.claim(plans, "in-progress/theirs.md", "agent-other")
    stale = plan_lease.read_lease(plans, "in-progress/theirs.md")
    stale = dataclasses.replace(stale, expires_at=stale.claimed_at - 1)
    plan_lease._write_lease_force(plan_lease.lease_path(plans, stale.plan_rel), stale)
    code, doc = cli(["work", "--no-run", "--json", "--root", str(project), "theirs"])
    assert code == 2
    text = json.dumps(doc)
    assert "no active lease" in text
    assert "recover it explicitly" in text
    assert "agent-other" not in text


def test_lane_miss_ranks_live_lanes_above_completed(project):
    write(project, "completed", "twin")
    write(project, "review-needed", "twin")
    ref, hint = plan_select.lane_miss(project / ".plans", "twin")
    assert ref.lane == "review-needed"
    assert "anchor review twin" in hint
    write(project, "in-progress", "twin")
    ref, _hint = plan_select.lane_miss(project / ".plans", "twin")
    assert ref.lane == "in-progress"


def test_lane_miss_is_none_for_ready_lane_slug(project):
    write(project, "bugs", "live")
    write(project, "completed", "live")
    assert plan_select.lane_miss(project / ".plans", "live") is None


def test_work_claim_error_on_ready_plan_adds_no_lane_hint(project, monkeypatch):
    write(project, "bugs", "busy")

    def refuse(*_a, **_k):
        raise plan_lease.ClaimError("held elsewhere")

    monkeypatch.setattr(work_once, "claim_and_move", refuse)
    code, doc = cli(["work", "--no-run", "--json", "--root", str(project), "busy"])
    assert code == 1
    assert "hint" not in doc["result"]
    assert "not a ready lane" not in json.dumps(doc)


# --- critic plan core / per-slice excerpts -------------------------------------

_LONG_PLAN = """# Plan: long

- **Priority:** P2
- **Preferred models:** mid

## Goal
Ship the long thing.

## Context read
{filler}
- `scripts/foo.py` — the entry point

## Constraints
- keep it small

## Steps
| # | Task | Touches | Verify by |
|---|------|---------|-----------|
| 1 | edit foo | `scripts/foo.py` | pytest |
| 2 | edit bar | `scripts/bar.py` | pytest |

## Done when
- ACCEPTANCE-MARKER holds
"""


def _long_plan(filler_lines: int = 400) -> str:
    return _LONG_PLAN.format(filler="\n".join(f"- filler line {i} " + "x" * 40
                                              for i in range(filler_lines)))


def test_plan_core_keeps_done_when_past_the_old_8000_cut():
    import anchor_ops

    text = _long_plan()
    assert len(text) > 8000 and text.index("ACCEPTANCE-MARKER") > 8000
    core = anchor_ops.plan_core(text)
    assert "ACCEPTANCE-MARKER" in core
    assert "Ship the long thing." in core and "keep it small" in core
    assert "filler line 5 " not in core and len(core) < 5000
    assert core.rstrip().endswith("ACCEPTANCE-MARKER holds")


def test_plan_core_falls_back_to_head_without_goal_or_done_when():
    import anchor_ops

    text = "# Plan: odd\n\njust prose " * 2000
    assert anchor_ops.plan_core(text) == text[:8000]


def test_plan_core_caps_an_oversized_done_when_but_keeps_its_start():
    import anchor_ops

    text = "## Goal\ng\n\n## Done when\n" + "\n".join(f"- ac {i}" for i in range(2000))
    core = anchor_ops.plan_core(text)
    assert "- ac 0" in core and len(core) <= anchor_ops.CRITIC_PLAN_DONE_CAP + 200


def test_plan_excerpt_matches_only_slice_files():
    import anchor_ops

    text = _long_plan(5)
    got = anchor_ops.plan_excerpt(text, ["scripts/foo.py"])
    assert "edit foo" in got and "the entry point" in got
    assert "edit bar" not in got
    assert anchor_ops.plan_excerpt(text, []) == ""
    assert anchor_ops.plan_excerpt(text, ["docs/unrelated.md"]) == ""


def test_diff_paths_reads_both_sides_once():
    import anchor_ops

    chunk = "diff --git a/x/a.py b/x/a.py\n+1\ndiff --git a/old.py b/new.py\n"
    assert anchor_ops.diff_paths(chunk) == ["x/a.py", "new.py", "old.py"]
    assert anchor_ops.diff_paths("@@ hard-sliced tail") == []


def test_collapse_noise_diff_keeps_lockfile_header_but_drops_hunks():
    import anchor_ops

    diff = (
        "diff --git a/scripts/a.py b/scripts/a.py\n+real change\n"
        "diff --git a/package-lock.json b/package-lock.json\n" + "+x\n" * 500
    )
    got = anchor_ops.collapse_noise_diff(diff)
    assert "+real change" in got
    assert "diff --git a/package-lock.json" in got and "+x\n+x" not in got
    assert "lockfile hunks omitted" in got
    assert anchor_ops.collapse_noise_diff("") == ""


def test_critic_slice_prompt_carries_done_when_beyond_old_cut(
    project, monkeypatch, tmp_path
):
    path = write(project, "review-needed", "r1")
    path.write_text(_long_plan(), encoding="utf-8")
    ep = _StubEndpoint("## Verdict\nACCEPT")
    reg = _stub_registry(monkeypatch, tmp_path, ep)
    code, _doc = cli(
        ["review", "r1", "--root", str(project), "--json", "--delegate",
         "--critic-passes", "1", "--registry", str(reg)],
        interactive=True, answers=["skip"],
    )
    assert code == 0 and ep.users
    assert "ACCEPTANCE-MARKER" in ep.users[0]
    assert len(ep.users[0]) < 8000  # no 8000-char plan head; diff is empty here


def test_plan_core_does_not_split_done_when_at_a_heading_inside_a_fence():
    import anchor_ops

    for fence in ("```", "~~~"):
        text = (f"## Goal\ng\n\n## Done when\n- one\n{fence}\n## Verdict\nACCEPT\n{fence}\n"
                f"- two-after-fence\n\n## Notes\nn\n")
        core = anchor_ops.plan_core(text)
        assert "two-after-fence" in core and "## Notes" not in core


def test_plan_core_falls_back_to_head_when_goal_exists_but_done_when_does_not():
    import anchor_ops

    text = "## Goal\ng\n\n## Acceptance criteria\n- AC-MARKER\n" + "pad\n" * 3000
    assert anchor_ops.plan_core(text) == text[:8000]
    assert "AC-MARKER" in anchor_ops.plan_core(text)


def test_plan_core_marks_every_cut_and_leaves_short_sections_unmarked():
    import anchor_ops

    long_goal = "## Goal\n" + "g" * 4000
    text = f"{long_goal}\n\n## Constraints\n" + "c" * 4000 + "\n\n## Done when\n- ok"
    core = anchor_ops.plan_core(text)
    assert core.count(anchor_ops.CRITIC_PLAN_CUT.strip()) == 2
    assert core.rstrip().endswith("- ok")
    assert anchor_ops.CRITIC_PLAN_CUT.strip() not in anchor_ops.plan_core(
        "## Goal\ng\n\n## Done when\n- ok")


def test_plan_sections_handle_crlf_plans():
    import anchor_ops

    text = "## Goal\r\ng\r\n\r\n## Done when\r\n- crlf-ac\r\n"
    assert "crlf-ac" in anchor_ops.plan_core(text)


def test_plan_excerpt_matches_on_path_boundaries_and_directories():
    import anchor_ops

    text = ("## Steps\n| 1 | edit | `x/metadata.py` | t |\n| 2 | edit | `scripts/a.py` | t |\n"
            "| 3 | sweep | `tests/` | t |\n")
    got = anchor_ops.plan_excerpt(text, ["scripts/a.py"])
    assert "scripts/a.py" in got and "metadata.py" not in got
    assert "`tests/`" not in got
    assert "`tests/`" in anchor_ops.plan_excerpt(text, ["tests/test_a.py"])


def test_diff_paths_reads_git_quoted_paths():
    import anchor_ops

    chunk = 'diff --git "a/docs/caf\\303\\251.md" "b/docs/caf\\303\\251.md"\n+1\n'
    assert anchor_ops.diff_paths(chunk) == ["docs/caf\\303\\251.md"]


def test_each_slice_gets_its_own_excerpt_and_a_smaller_plan_block_than_the_old_head():
    import anchor_ops

    text = _long_plan()
    core = anchor_ops.plan_core(text)
    one = anchor_ops.plan_block_for_slice(core, text, "diff --git a/scripts/foo.py b/scripts/foo.py\n")
    two = anchor_ops.plan_block_for_slice(core, text, "diff --git a/scripts/bar.py b/scripts/bar.py\n")
    assert "edit foo" in one and "edit bar" not in one
    assert "edit bar" in two and "edit foo" not in two
    assert "ACCEPTANCE-MARKER" in one and "ACCEPTANCE-MARKER" in two
    assert len(one) < len(text[:8000]) and len(two) < len(text[:8000])


def test_collapsed_lockfile_still_names_its_path_in_the_critic_diff():
    import anchor_ops

    diff = "diff --git a/package-lock.json b/package-lock.json\n" + "+x\n" * 50
    got = anchor_ops.collapse_noise_diff(diff)
    assert anchor_ops.diff_paths(got) == ["package-lock.json"]


def test_plan_sections_track_fence_length_and_kind():
    import anchor_ops

    four = "## Goal\ng\n\n````\n## Fake\n```\n## Fake2\n````\n## Done when\n- ok\n"
    assert list(anchor_ops._plan_sections(four)[1]) == ["goal", "done when"]
    mixed = "## Goal\ng\n\n```\n~~~\n## Fake\n~~~\n```\n## Done when\n- ok\n"
    assert list(anchor_ops._plan_sections(mixed)[1]) == ["goal", "done when"]
    closer_with_text = "## Goal\ng\n```\n## Fake\n``` not-a-closer\n## Fake2\n```\n## Done when\n- ok\n"
    assert list(anchor_ops._plan_sections(closer_with_text)[1]) == ["goal", "done when"]
    indented = "## Goal\ng\n\n    ```\n## Done when\n- ok\n"
    assert "done when" in anchor_ops._plan_sections(indented)[1]


def test_unterminated_fence_cannot_hide_done_when():
    import anchor_ops

    text = "## Goal\ng\n\n## Context read\n```\nnever closed\n\n## Done when\n- UNCLOSED-AC\n"
    assert "done when" in anchor_ops._plan_sections(text)[1]
    assert "UNCLOSED-AC" in anchor_ops.plan_core(text + "pad\n" * 3000)


def test_plan_core_accepts_done_when_aliases():
    import anchor_ops

    for head in ("Done-when", "Definition of done", "Done when (all)"):
        text = f"## Goal\ng\n\n## {head}\n- ALIAS-AC\n" + "pad\n" * 3000
        core = anchor_ops.plan_core(text)
        assert "ALIAS-AC" in core and core != text[:8000]


def test_diff_paths_strip_carriage_returns():
    import anchor_ops

    chunk = "diff --git a/a.py b/a.py\r\n+x\r\n"
    assert anchor_ops.diff_paths(chunk) == ["a.py"]
    crlf = "diff --git a/package-lock.json b/package-lock.json\r\n" + "+x\r\n" * 5
    assert "lockfile hunks omitted" in anchor_ops.collapse_noise_diff(crlf)


def test_plan_excerpt_basename_under_another_directory_does_not_match():
    import anchor_ops

    text = "## Steps\n| 1 | edit | `docs/__init__.py` | t |\n| 2 | edit | `__init__.py` | t |\n"
    got = anchor_ops.plan_excerpt(text, ["scripts/__init__.py"])
    assert "docs/__init__.py" not in got and "`__init__.py`" in got


def test_plan_excerpt_with_hundreds_of_paths_is_fast():
    import time

    import anchor_ops

    paths = [f"pkg{i}/mod{i}.py" for i in range(500)]
    lines = "\n".join(f"| {i} | edit | `other/file{i}.py` | t |" for i in range(3000))
    text = f"## Steps\n{lines}\n| x | edit | `pkg7/mod7.py` | t |\n"
    t0 = time.monotonic()
    got = anchor_ops.plan_excerpt(text, paths)
    assert time.monotonic() - t0 < 5
    assert "pkg7/mod7.py" in got and "other/file1.py" not in got


def test_watch_logs_start_each_poll_and_stop_on_stderr(project, capsys):
    code, doc = cli(
        ["watch", "--no-run", "--json", "--interval", "1", "--watch-cycles", "2",
         "--root", str(project)],
    )

    err = capsys.readouterr().err
    lines = [line for line in err.splitlines() if line.startswith("[watch] ")]
    assert code == 1 and doc["result"]["ticks"] == 2
    assert lines[0].startswith(f"[watch] start root={project.resolve()} mode=loop interval=1s")
    assert "flags=no-run" in lines[0]
    assert "[watch] tick 1: polling" in err and "[watch] tick 2 (heartbeat): polling" in err
    assert "[watch] pull skipped" in err and "[watch] critic idle" in err
    assert "[watch] waiting for a plan change or the 1s heartbeat" in err
    assert lines[-1] == "[watch] stop ticks=2"
    assert sum("start root=" in line for line in lines) == 1


def test_watch_once_logs_and_quiet_silences(project, capsys):
    argv = ["watch", "--once", "--no-run", "--json", "--root", str(project)]

    cli(argv)
    loud = capsys.readouterr().err
    cli([*argv, "--quiet"])

    assert "[watch] start" in loud and "mode=once" in loud and "[watch] tick 1" in loud
    assert "[watch]" not in capsys.readouterr().err


def test_watch_logs_work_and_critic_before_and_after_they_run(project, monkeypatch, capsys):
    import anchor_ops as ops

    write(project, "review-needed", "done-one")

    def claim(_params, _answers, _ctx):
        res = ops.Result("work", "claim")
        res.exit_code = ops.EXIT_NOTHING
        return res

    before: list[str] = []

    def critic(_rp, _ctx, _ref, _pkg, _root, res):
        before.append(capsys.readouterr().err)
        res.data["critic"] = {"verdict": "ACCEPT", "text": "## Verdict\nACCEPT\n"}

    monkeypatch.setattr(ops, "op_work_claim", claim)
    monkeypatch.setattr(ops, "_critic", critic)

    cli(["watch", "--once", "--json", "--root", str(project)])

    err = capsys.readouterr().err
    assert "[watch] work: claiming" in before[0] and "[watch] critic done-one starting" in before[0]
    assert "[watch] work idle (nothing claimed)" in before[0]
    assert "[watch] critic done-one ACCEPT: skip" in err


def test_watch_logs_an_error_and_stop_when_a_tick_fails(project, monkeypatch, capsys):
    import anchor_ops as ops

    def boom(_root):
        raise ops.CliError("pull broke")

    monkeypatch.setattr(ops, "git_ff_pull", boom)

    code, _ = cli(["watch", "--no-run", "--json", "--root", str(project)])

    err = capsys.readouterr().err
    assert code != 0
    assert "[watch] error: pull broke" in err and "[watch] stop ticks=0" in err


def _mapped_draft(project, block):
    write(project, "drafts", "d1")
    path = project / ".plans" / "drafts" / "d1.md"
    path.write_text(
        path.read_text(encoding="utf-8") + "\n## Steps\n1. do it\n\n## Change map\n" + block,
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    ("block", "reason"),
    [
        ("```yaml\nversion: 2\n```\n", "version must be 1"),
        ("```yaml\nversion: 1\nchanges:\n  - id: C1\n    path: gone.py\n"
         "    action: modify\n    why: x\n    steps: [1]\n```\n", "gone.py does not exist"),
    ],
    ids=["invalid", "missing-target"],
)
def test_draft_promote_refuses_a_bad_change_map(project, block, reason):
    path = _mapped_draft(project, block)

    code, doc = cli(["draft", "--promote", "d1", "--root", str(project)])

    assert code != 0 and reason in doc["error"]
    assert path.exists()


@pytest.mark.parametrize("block", ["prose only\n", "```yaml\nversion: 1\nchanges:\n```\n"])
def test_draft_promote_accepts_no_map_and_a_valid_one(project, block):
    _mapped_draft(project, block)

    code, doc = cli(["draft", "--promote", "d1", "--root", str(project)])

    assert code == 0, doc


def test_draft_promote_moves_a_plan_that_is_not_utf8(project):
    write(project, "drafts", "d1")
    path = project / ".plans" / "drafts" / "d1.md"
    path.write_bytes(path.read_bytes() + b"\nlatin-1: \xe9\n")

    code, doc = cli(["draft", "--promote", "d1", "--to", "features", "--root", str(project)])

    assert code == 0, doc


def _watch_release_repo(repo):
    for lane in ("features", "review-needed", "completed"):
        (repo / ".plans" / lane).mkdir(parents=True)
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n- thing\n", encoding="utf-8",
    )
    _git(repo, "add", "CHANGELOG.md")
    _git(repo, "commit", "-m", "changelog")
    _git(repo, "tag", "-a", "v0.1.0", "-m", "v0.1.0", "HEAD~1")


def _watch_release(repo, *flags):
    return cli(
        ["watch", "--once", "--no-run", "--release", *flags, "--json", "--root", str(repo)],
    )


def _tags(repo):
    return _git(repo, "tag").split()


def test_watch_release_reports_an_untagged_release_until_it_is_tagged(git_repo):
    _watch_release_repo(git_repo)
    _git(git_repo, "config", "tag.gpgSign", "true")
    _git(git_repo, "config", "gpg.program", "false")
    _watch_release(git_repo)
    _git(git_repo, "config", "tag.gpgSign", "false")

    for _ in range(2):
        code, doc = _watch_release(git_repo)
        assert code == 2
        assert "tag v0.1.1 is missing" in doc["result"]["release"]["error"]
    assert _tags(git_repo) == ["v0.1.0"]

    _git(git_repo, "tag", "-a", "v0.1.1", "-m", "Release v0.1.1")
    _, doc = _watch_release(git_repo)
    assert doc["result"]["release"]["skipped"] == "head-already-tagged"


def test_watch_release_retries_a_failed_push(git_repo, tmp_path, capsys):
    _watch_release_repo(git_repo)
    origin = tmp_path / "origin.git"
    _git(git_repo, "remote", "add", "origin", str(origin))
    code, _ = _watch_release(git_repo, "--push")
    assert code == 2

    code, doc = _watch_release(git_repo, "--push")
    assert code == 2 and "v0.1.1 is not pushed" in doc["result"]["release"]["error"]

    _git(git_repo, "init", "--bare", str(origin))
    _, doc = _watch_release(git_repo, "--push")
    assert doc["result"]["release"]["pushed"][1] == "v0.1.1"
    assert "[watch] release pushed tag=v0.1.1 (retry)" in capsys.readouterr().err
    assert _tags(origin) == ["v0.1.1"]

    _, doc = _watch_release(git_repo, "--push")
    assert doc["result"]["release"]["skipped"] == "head-already-tagged"
    assert _tags(git_repo) == ["v0.1.0", "v0.1.1"]


def test_watch_logs_why_the_critic_did_not_run(project, monkeypatch, capsys):
    import anchor_ops as ops

    write(project, "review-needed", "done-one")

    def critic(_rp, _ctx, _ref, _pkg, _root, res):
        res.notes.append("critic not delegated: connection refused")

    monkeypatch.setattr(ops, "_critic", critic)

    _, doc = cli(["watch", "--once", "--no-run", "--json", "--root", str(project)])

    assert "connection refused" in doc["result"]["review"]["reason"]
    assert (
        "[watch] critic done-one no verdict: skip (critic not delegated: connection refused)"
        in capsys.readouterr().err
    )


@pytest.mark.parametrize(
    ("payload", "why"),
    [
        ({"error": "boom\nfatal: two"}, "boom\nfatal: two"),
        ({"error": None, "pending": [{"detail": "finish with /review x"}]}, "finish with /review x"),
        ({}, ""),
    ],
)
def test_watch_why_prefers_the_error_then_what_is_pending(payload, why):
    import anchor_ops as ops

    assert ops._watch_why(payload) == why


def test_watch_status_is_one_bounded_line(capsys):
    import anchor_ops as ops

    ctx = ops.Ctx(mode=anchor_cli.detect_mode(True), agent_id="t")
    ops._watch_status(ctx, ops.WatchParams(root="."), "a\nfatal: b\n" + "c" * 900)

    [line] = capsys.readouterr().err.splitlines()
    assert line.startswith("[watch] a fatal: b ccc") and line.endswith("…") and len(line) < 620


def test_watch_once_logs_the_error(project, monkeypatch, capsys):
    import anchor_ops as ops

    def boom(_root):
        raise ops.CliError("pull broke")

    monkeypatch.setattr(ops, "git_ff_pull", boom)

    code, _ = cli(["watch", "--once", "--no-run", "--json", "--root", str(project)])

    assert code != 0 and "[watch] error: pull broke" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["SIGINT", "SIGTERM"])
def test_watch_signal_during_the_wait_stops_at_once(project, name):
    import signal
    import time

    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve().parents[1] / "scripts" / "anchor.py"),
         "watch", "--no-run", "--json", "--interval", "60", "--root", str(project)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        seen = ""
        deadline = time.monotonic() + 30
        while "waiting for" not in seen and time.monotonic() < deadline:
            seen += proc.stderr.readline()
        time.sleep(0.5)
        started = time.monotonic()
        proc.send_signal(getattr(signal, name))
        out, err = proc.communicate(timeout=20)
    finally:
        proc.kill()

    assert time.monotonic() - started < 10
    assert f"[watch] stop ticks=1 ({name})" in err and "tick 2" not in err
    assert json.loads(out)["result"]["ticks"] == 1


def test_release_leaves_untracked_files_alone(git_repo):
    _watch_release_repo(git_repo)
    (git_repo / "notes.txt").write_text("mine\n", encoding="utf-8")

    _, doc = _watch_release(git_repo)

    assert doc["result"]["release"]["tag"] == "v0.1.1"
    assert _git(git_repo, "show", "--name-only", "--format=", "HEAD") == "CHANGELOG.md"
    assert "?? notes.txt" in _git(git_repo, "status", "--porcelain")


def test_release_refuses_uncommitted_tracked_changes(git_repo):
    _watch_release_repo(git_repo)
    (git_repo / "README").write_text("edited\n", encoding="utf-8")

    code, doc = _watch_release(git_repo)

    assert code == 3 and doc["result"]["release"]["pending"][0]["step"] == "dirty-tree"
    assert _tags(git_repo) == ["v0.1.0"]


@pytest.mark.parametrize("failure", ["tests", "commit"])
def test_release_stops_and_restores_on_a_failed_gate(git_repo, failure):
    _watch_release_repo(git_repo)
    (git_repo / "tests").mkdir()
    ok = failure == "commit"
    (git_repo / "tests" / "test_x.py").write_text(
        f"def test_x():\n    assert {ok}\n", encoding="utf-8",
    )
    _git(git_repo, "add", "tests")
    _git(git_repo, "commit", "-m", "tests")
    if failure == "commit":
        hook = git_repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
    head = _git(git_repo, "rev-parse", "HEAD")

    code, doc = _watch_release(git_repo)

    assert code == 2 and f"release {failure}" in doc["result"]["release"]["error"]
    assert _git(git_repo, "rev-parse", "HEAD") == head
    assert _tags(git_repo) == ["v0.1.0"]
    assert _git(git_repo, "status", "--porcelain", "--untracked-files=no") == ""


def test_watch_release_off_base_skips_and_the_loop_goes_on(git_repo):
    _watch_release_repo(git_repo)
    _git(git_repo, "branch", "dev")
    _git(git_repo, "commit", "--allow-empty", "-m", "ahead of dev")

    code, doc = cli(
        ["watch", "--no-run", "--release", "--json", "--interval", "1",
         "--watch-cycles", "2", "--root", str(git_repo)],
    )

    assert doc["result"]["ticks"] == 2 and code == 1
    assert doc["result"]["release"]["skipped"] == "head-not-release-base"


def test_watch_release_error_is_recorded_not_raised(git_repo, monkeypatch):
    import anchor_ops as ops

    _watch_release_repo(git_repo)

    def boom(*_args):
        raise ops.CliError("tag refused")

    monkeypatch.setattr(ops, "op_release_ship", boom)

    code, doc = _watch_release(git_repo)

    assert code == 2 and doc["result"]["release"]["error"] == "tag refused"


def _released_with_origin(repo, tmp_path):
    _watch_release_repo(repo)
    origin = tmp_path / "origin.git"
    _git(repo, "init", "--bare", str(origin))
    _git(repo, "remote", "add", "origin", str(origin))
    return origin


def test_partly_rejected_release_push_publishes_nothing(git_repo, tmp_path):
    origin = _released_with_origin(git_repo, tmp_path)
    hook = origin / "hooks" / "update"
    hook.write_text('#!/bin/sh\ncase "$1" in refs/heads/*) exit 1;; esac\n', encoding="utf-8")
    hook.chmod(0o755)

    for _ in range(2):
        code, doc = _watch_release(git_repo, "--push")
        assert code == 2 and doc["result"]["release"]["error"]

    assert _tags(origin) == []


def test_release_tag_without_its_branch_on_origin_is_not_done(git_repo, tmp_path):
    origin = _released_with_origin(git_repo, tmp_path)
    _git(git_repo, "push", "origin", "main")
    _watch_release(git_repo)
    _git(git_repo, "push", "origin", "v0.1.1")

    _, doc = _watch_release(git_repo, "--push")

    assert doc["result"]["release"]["pushed"] == ["main", "v0.1.1"]
    assert _git(origin, "rev-parse", "main") == _git(git_repo, "rev-parse", "HEAD")


def test_release_recovery_never_publishes_later_commits(git_repo, tmp_path):
    origin = _released_with_origin(git_repo, tmp_path)
    _watch_release(git_repo)
    _git(git_repo, "checkout", "-q", "--detach")
    _git(git_repo, "branch", "-f", "main", _git(
        git_repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "later",
    ))

    code, doc = _watch_release(git_repo, "--push")

    assert code == 2 and "not the release base main" in doc["result"]["release"]["error"]
    assert _tags(origin) == []
    assert _git(origin, "for-each-ref") == ""


def _critic_stub(monkeypatch, verdict):
    import anchor_ops as ops

    runs: list[str] = []

    def critic(_rp, _ctx, ref, _pkg, _root, res):
        runs.append(ref.slug)
        res.data["critic"] = {"verdict": verdict, "text": f"## Verdict\n{verdict}\n"}

    monkeypatch.setattr(ops, "_critic", critic)
    return runs


def test_watch_reviews_a_plan_once_until_it_changes(git_repo, monkeypatch):
    write(git_repo, "review-needed", "done-one")
    _git(git_repo, "add", ".plans")
    _git(git_repo, "commit", "-m", "plan")
    _git(git_repo, "branch", "feature/done-one")
    runs = _critic_stub(monkeypatch, "ACCEPT")
    tick = ["watch", "--once", "--no-run", "--json", "--root", str(git_repo)]

    first, _ = cli(tick)
    second, doc = cli(tick)

    assert (first, second, len(runs)) == (0, 1, 1)
    assert doc["result"]["review"]["cached"] is True
    assert doc["result"]["review"]["verdict"] == "ACCEPT"
    assert _git(git_repo, "status", "--porcelain") == ""

    moved = _git(git_repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "more")
    _git(git_repo, "branch", "-f", "feature/done-one", moved)
    cli(tick)
    plan = git_repo / ".plans" / "review-needed" / "done-one.md"
    plan.write_text(plan.read_text(encoding="utf-8") + "\nmore\n", encoding="utf-8")
    cli(tick)
    cli([*tick, "--critic-passes", "3"])

    assert len(runs) == 4


def test_watch_reviews_again_after_no_verdict(project, monkeypatch):
    write(project, "review-needed", "done-one")
    runs = _critic_stub(monkeypatch, None)
    tick = ["watch", "--once", "--no-run", "--json", "--root", str(project)]

    cli(tick)
    cli(tick)

    assert len(runs) == 2


def test_watch_land_says_why_it_cannot_fast_forward(git_repo, monkeypatch):
    write(git_repo, "review-needed", "done-one")
    _git(git_repo, "add", ".plans")
    _git(git_repo, "commit", "-m", "plan")
    _git(git_repo, "branch", "dev")
    _git(git_repo, "branch", "feature/done-one")
    for branch in ("feature/done-one", "dev"):
        tip = _git(git_repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", branch)
        _git(git_repo, "branch", "-f", branch, tip)
    runs = _critic_stub(monkeypatch, "ACCEPT")
    argv = ["watch", "--once", "--no-run", "--land", "--json", "--root", str(git_repo)]

    for _ in range(2):
        _, doc = cli(argv)
        review = doc["result"]["review"]
        assert "not a fast-forward" in review["notes"][-1]
        assert review["pending"][0]["step"] == "merge-commit"

    assert len(runs) == 1


@pytest.mark.parametrize("exit_code", [-2, 130])
def test_watch_interrupted_work_is_not_ok(project, monkeypatch, exit_code):
    import anchor_ops as ops

    def claim(_params, _answers, _ctx):
        res = ops.Result("work", "claim")
        res.data.update(plan="in-progress/x.md", orchestrate_exit=exit_code)
        res.exit_code = ops.EXIT_ERROR
        res.error = f"orchestrate.py exited {exit_code}"
        return res

    monkeypatch.setattr(ops, "op_work_claim", claim)

    code, doc = cli(["watch", "--once", "--json", "--root", str(project)])

    assert code == 2 and doc["ok"] is False and str(exit_code) in doc["error"]


def test_orchestrate_output_can_be_kept_off_stdout(tmp_path, monkeypatch):
    seen = {}

    def call(cmd, stdout=None):
        seen["stdout"] = stdout
        return 0

    monkeypatch.setattr(work_once.subprocess, "call", call)
    work_once.run_orchestrate(tmp_path / "p.md", [], stdout=2)

    assert seen["stdout"] == 2


def test_watch_work_with_json_keeps_child_output_off_stdout(project, monkeypatch):
    seen = {}

    def orch(_plan, _extra, **kw):
        seen.update(kw)
        return 1

    monkeypatch.setattr(work_once, "run_orchestrate", orch)
    write(project, "features", "one")

    cli(["watch", "--once", "--json", "--root", str(project)])

    assert seen == {"stdout": 2}


def test_watch_status_hides_credentials(capsys):
    import anchor_ops as ops

    ctx = ops.Ctx(mode=anchor_cli.detect_mode(True), agent_id="t")
    ops._watch_status(
        ctx, ops.WatchParams(root="."),
        "error: https://bob:hunter2@h/v1 url: /v1/chat?api_key=abc123&x=1 (token=kept)",
    )

    err = capsys.readouterr().err
    assert "hunter2" not in err and "abc123" not in err
    assert "https://***@h/v1" in err and "api_key=***&x=1" in err


def test_watch_signal_before_the_first_wait_stops_at_once(project, monkeypatch):
    import signal
    import time

    import plan_watch

    opened = plan_watch.open_watch

    def open_then_signal(*args, **kwargs):
        watch = opened(*args, **kwargs)
        signal.raise_signal(signal.SIGTERM)
        return watch

    monkeypatch.setattr(plan_watch, "open_watch", open_then_signal)
    previous = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)
    started = time.monotonic()
    try:
        _, doc = cli(["watch", "--no-run", "--json", "--interval", "30", "--root", str(project)])
        held = signal.getsignal(signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, previous[0])
        signal.signal(signal.SIGINT, previous[1])

    assert time.monotonic() - started < 10 and doc["result"]["ticks"] == 1
    assert held is signal.SIG_IGN


def test_watch_bad_root_leaves_signal_handlers(tmp_path):
    import signal

    before = signal.getsignal(signal.SIGTERM)

    code, _ = cli(["watch", "--json", "--root", str(tmp_path / "nowhere")])

    assert code == 2 and signal.getsignal(signal.SIGTERM) is before


def _feature_with_target(repo):
    write(repo, "review-needed", "done-one")
    _git(repo, "add", ".plans")
    _git(repo, "commit", "-m", "plan")


def _child(repo, parent, name):
    return _git(repo, "commit-tree", f"{parent}^{{tree}}", "-p", parent, "-m", name)


def test_watch_reviews_again_when_the_target_is_rewound(git_repo, monkeypatch):
    _feature_with_target(git_repo)
    older = _git(git_repo, "rev-parse", "HEAD")
    extra = _child(git_repo, older, "on dev")
    _git(git_repo, "branch", "dev", extra)
    _git(git_repo, "branch", "feature/done-one", _child(git_repo, extra, "work"))
    runs = _critic_stub(monkeypatch, "ACCEPT")
    tick = ["watch", "--once", "--no-run", "--json", "--root", str(git_repo)]

    cli(tick)
    _git(git_repo, "branch", "-f", "dev", _child(git_repo, extra, "dev moves on"))
    cli(tick)
    assert len(runs) == 1
    _git(git_repo, "branch", "-f", "dev", older)
    cli(tick)
    assert len(runs) == 2


def test_watch_reviews_again_once_a_target_exists(git_repo, monkeypatch):
    _feature_with_target(git_repo)
    base = _git(git_repo, "rev-parse", "HEAD")
    _git(git_repo, "branch", "feature/done-one", _child(git_repo, base, "work"))
    runs = _critic_stub(monkeypatch, "ACCEPT")
    tick = ["watch", "--once", "--no-run", "--json", "--root", str(git_repo)]

    cli(tick)
    cli(tick)
    assert len(runs) == 1
    _git(git_repo, "branch", "dev", base)
    cli(tick)
    assert len(runs) == 2


@pytest.mark.parametrize(
    "state", ['{"done-one": "x"}', '{"done-one": [1]}', "KEY-ONLY", "BAD-CRITIC"],
)
def test_watch_ignores_a_corrupt_review_record(git_repo, monkeypatch, state):
    _feature_with_target(git_repo)
    runs = _critic_stub(monkeypatch, "ACCEPT")
    tick = ["watch", "--once", "--no-run", "--json", "--root", str(git_repo)]
    cli(tick)
    path = git_repo / ".git" / "anchor-watch-reviews.json"
    entry = json.loads(path.read_text())["done-one"]
    if state == "KEY-ONLY":
        state = json.dumps({"done-one": {"key": entry["key"]}})
    elif state == "BAD-CRITIC":
        state = json.dumps({"done-one": {"key": entry["key"], "critic": "ACCEPT"}})
    path.write_text(state)

    code, _ = cli(tick)

    assert code == 0 and len(runs) == 2


def _release_with_test(repo, body):
    _watch_release_repo(repo)
    (repo / "tests").mkdir()
    (repo / "tests" / "test_x.py").write_text(body, encoding="utf-8")
    _git(repo, "add", "tests")
    _git(repo, "commit", "-m", "tests")


@pytest.mark.parametrize("change", ["commit", "checkout"])
def test_release_stops_when_head_moves_during_the_tests(git_repo, change):
    args = {
        "commit": ["commit", "--allow-empty", "-m", "untested"],
        "checkout": ["checkout", "-q", "-b", "feature/x"],
    }[change]
    _release_with_test(
        git_repo,
        f"import subprocess\n\ndef test_x():\n    subprocess.run(['git', *{args!r}], check=True)\n",
    )

    code, doc = _watch_release(git_repo)

    assert code == 2 and "changed while the tests ran" in doc["result"]["release"]["error"]
    assert _tags(git_repo) == ["v0.1.0"]
    assert _git(git_repo, "status", "--porcelain", "--untracked-files=no") == ""


@pytest.mark.parametrize("error", [KeyboardInterrupt, UnicodeError])
def test_release_restores_files_however_the_tests_end(git_repo, monkeypatch, error):
    import commit_prep

    _release_with_test(git_repo, "def test_x():\n    pass\n")

    def boom(_root):
        raise error()

    monkeypatch.setattr(commit_prep, "run_tests", boom)
    try:
        _watch_release(git_repo)
    except KeyboardInterrupt:
        pass

    assert _tags(git_repo) == ["v0.1.0"]
    assert _git(git_repo, "status", "--porcelain", "--untracked-files=no") == ""


def test_release_with_no_python_tests_says_so_and_tags(git_repo):
    _watch_release_repo(git_repo)
    (git_repo / "tests").mkdir()
    (git_repo / "tests" / "a.test.js").write_text("x\n", encoding="utf-8")
    _git(git_repo, "add", "tests")
    _git(git_repo, "commit", "-m", "js tests")

    _, doc = _watch_release(git_repo)

    assert doc["result"]["release"]["tag"] == "v0.1.1"
    assert "release tests skipped" in " ".join(doc["result"]["release"]["notes"])


def test_release_leaves_an_untracked_changelog_alone(git_repo):
    _watch_release_repo(git_repo)
    _git(git_repo, "rm", "--cached", "-q", "CHANGELOG.md")
    _git(git_repo, "commit", "-m", "untrack")
    text = (git_repo / "CHANGELOG.md").read_text(encoding="utf-8")

    _watch_release(git_repo)

    assert (git_repo / "CHANGELOG.md").read_text(encoding="utf-8") == text


def test_rejected_release_push_is_still_reported_after_head_moves(git_repo, tmp_path):
    origin = _released_with_origin(git_repo, tmp_path)
    hook = origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    _watch_release(git_repo, "--push")
    _git(git_repo, "commit", "--allow-empty", "-m", "plans: p to completed")
    hook.unlink()

    code, doc = _watch_release(git_repo, "--push")

    assert code == 2 and "v0.1.1 is not pushed" in doc["result"]["release"]["error"]
    assert _git(origin, "for-each-ref") == ""
    _git(git_repo, "push", "-q", "--atomic", "origin", "v0.1.1^{commit}:refs/heads/main", "v0.1.1")
    _, doc = _watch_release(git_repo, "--push")
    assert doc["result"]["release"]["skipped"] == "unreleased-empty"


def test_release_push_refuses_a_tag_behind_the_base(git_repo, tmp_path):
    origin = _released_with_origin(git_repo, tmp_path)
    _watch_release(git_repo)
    _git(git_repo, "commit", "--allow-empty", "-m", "later")

    code, doc = cli(
        ["release", "--push", "--tag", "v0.1.1", "--no-delegate", "--non-interactive",
         "--json", "--root", str(git_repo)],
    )

    assert code != 0 and _tags(origin) == [], doc


def test_watch_release_outside_git_is_recorded(project):
    (project / "CHANGELOG.md").write_text("## [Unreleased]\n\n- x\n", encoding="utf-8")

    code, doc = _watch_release(project)

    assert code == 2 and doc["result"]["release"]["error"]


@pytest.mark.parametrize("ignored", [False, True])
def test_watch_release_skips_an_untracked_changelog(git_repo, ignored):
    _watch_release_repo(git_repo)
    _git(git_repo, "rm", "--cached", "-q", "CHANGELOG.md")
    if ignored:
        (git_repo / ".gitignore").write_text("CHANGELOG.md\n", encoding="utf-8")
        _git(git_repo, "add", ".gitignore")
    _git(git_repo, "commit", "-m", "untrack")

    for n in range(2):
        _git(git_repo, "commit", "--allow-empty", "-m", f"more {n}")
        _, doc = _watch_release(git_repo)
        assert doc["result"]["release"]["skipped"] == "changelog-untracked"

    assert _tags(git_repo) == ["v0.1.0"]


def test_release_published_from_another_base_is_not_reported(git_repo, tmp_path):
    _released_with_origin(git_repo, tmp_path)
    _watch_release(git_repo, "--push")
    _git(git_repo, "checkout", "-q", "-b", "dev", "HEAD~1")
    _git(git_repo, "commit", "--allow-empty", "-m", "dev work")
    _git(git_repo, "push", "-q", "origin", "dev")

    _, doc = _watch_release(git_repo, "--push")

    assert "pushed" not in str(doc["result"]["release"].get("error"))


@pytest.mark.parametrize("published", [True, False])
def test_moved_head_report_while_origin_is_unreachable(git_repo, tmp_path, published):
    origin = _released_with_origin(git_repo, tmp_path)
    _watch_release(git_repo, *(["--push"] if published else []))
    _git(git_repo, "commit", "--allow-empty", "-m", "later")
    origin.rename(tmp_path / "gone")

    _, doc = _watch_release(git_repo, "--push")
    release = doc["result"]["release"]

    if published:
        assert release["skipped"] == "unreleased-empty"
    else:
        assert "v0.1.1 is not pushed" in release["error"]



# ---- effort passed to the fleet --------------------------------------------


@pytest.mark.parametrize("role", ["critic", "planner"])
def test_delegate_asks_the_fleet_for_high_effort(tmp_path, monkeypatch, role):
    import anchor_client

    asked = []

    class Endpoint:
        name = "stub"

        def chat(self, messages, **kwargs):
            return "reply"

    class StubFleet:
        endpoints = [Endpoint()]

        def __init__(self, *a, **kw):
            pass

        def pick(self, role, effort=None):
            asked.append((role, effort))
            return self.endpoints[0]

    monkeypatch.setattr(anchor_client, "Fleet", StubFleet)
    registry = tmp_path / "reg.yaml"
    registry.write_text("endpoints: []\n")
    anchor_cli.delegate(
        anchor_cli.Mode(True, "test"), endpoint="auto", role=role,
        registry=str(registry), user="u", overlay_root=tmp_path,
    )
    assert asked == [(role, "high")]


DUPLICATE_NOTE = "twice in features/ and review-needed/: keep one"


def test_duplicate_slug_is_noted_by_both_lists(project):
    write(project, "features", "twice")
    write(project, "review-needed", "twice")
    for argv in (["plans"], ["work", "--list"]):
        _, doc = cli([*argv, "--root", str(project)])
        assert DUPLICATE_NOTE in doc["notes"]


def test_work_refuses_named_duplicate_slug(project):
    write(project, "features", "twice")
    write(project, "review-needed", "twice")
    code, doc = cli(["work", "twice", "--no-run", "--root", str(project), "--agent-id", "a1"])
    assert code == 2 and DUPLICATE_NOTE in doc["error"]
    assert (project / ".plans" / "features" / "twice.md").is_file()


def test_bare_work_skips_duplicate_slug(project):
    write(project, "bugs", "twice", priority="P1")
    write(project, "review-needed", "twice")
    write(project, "features", "single", priority="P3")
    code, doc = cli(["work", "--no-run", "--root", str(project), "--agent-id", "a1"])
    assert code == 0 and doc["result"]["plan"] == "in-progress/single.md"
    assert (project / ".plans" / "bugs" / "twice.md").is_file()


# --- a step-driver run that used its budget ------------------------------------

_SPENT_PAYLOAD = {
    "budget": {"spent": False, "stopped_at": 2, "reason": "step 2 failed on every endpoint",
               "step_attempts": 6, "time_budget_s": 3600},
    "results": [
        {"task": "write a | `a.txt` | x | mid", "status": "ok", "attempts": 1,
         "endpoints": ["ep-a"], "step_attempts": 1},
        {"task": "write b | `b.txt` | `python check_b.py` | mid", "status": "failed-verify",
         "attempts": 2, "endpoints": ["ep-a", "ep-b"], "step_attempts": 4,
         "verify": {"status": "failed", "cell": "`python check_b.py`",
                    "log": "$ python check_b.py\nexit 1\nTraceback (most recent call last):\n"
                           "  File \"check_b.py\", line 1\nValueError: b.txt is wrong\n"}},
        {"task": "write c | `c.txt` | x | mid", "status": "not-run", "attempts": 0},
    ],
}


def _spent_run(code: int, payload: dict):
    def fake(_dest, extra, **_):
        p = Path(extra[extra.index("--out") + 1])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload))
        return code
    return fake


def test_work_run_that_spent_its_budget_parks_flagged_and_files_one_bug(project, monkeypatch):
    import work_once

    monkeypatch.setattr(work_once, "run_orchestrate", _spent_run(5, _SPENT_PAYLOAD))
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 0
    parked = project / ".plans" / "review-needed" / "f1.md"
    assert parked.is_file()
    body = parked.read_text(encoding="utf-8")
    assert "## Run report" in body
    assert "failed-verify" in body and "ValueError: b.txt is wrong" in body
    assert "not-run" in body
    assert doc["result"]["flagged"] is True
    bug = project / ".plans" / "bugs" / "work-incomplete-f1.local.md"
    assert bug.is_file()
    text = bug.read_text(encoding="utf-8")
    assert "review-needed/f1.md" in text
    assert "Traceback (most recent call last)" in text
    assert not (project / ".plans" / "bugs" / "cli-fail-work-f1.local.md").exists()


def test_work_run_that_spent_its_budget_with_no_work_stays_in_progress(
    project, monkeypatch, tmp_path,
):
    import subprocess

    import work_once

    wt = tmp_path / "wt"
    wt.mkdir()
    subprocess.run(["git", "init", "-q", str(wt)], check=True)
    subprocess.run(
        ["git", "-C", str(wt), "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-q", "--allow-empty", "-m", "base"], check=True,
    )
    payload = {**_SPENT_PAYLOAD, "results": [
        {**_SPENT_PAYLOAD["results"][1], "status": "failed-noop"},
    ]}
    monkeypatch.setattr(work_once, "run_orchestrate", _spent_run(2, payload))
    monkeypatch.setattr(
        work_once, "orchestrate_worktree_args", lambda *a, **k: ["--worktree", str(wt)],
    )
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 2
    assert (project / ".plans" / "in-progress" / "f1.md").is_file()
    assert doc["result"]["work_produced"] is False
    assert (project / ".plans" / "bugs" / "work-incomplete-f1.local.md").is_file()
    assert not (project / ".plans" / "bugs" / "cli-fail-work-f1.local.md").exists()


def test_watch_land_leaves_a_flagged_plan_for_a_person(repo_project, monkeypatch):
    import anchor_ops as ops

    plan = repo_project / ".plans" / "review-needed" / "r1.md"
    plan.write_text(plan.read_text(encoding="utf-8") + "\n## Run report\nstep 2 failed-verify\n")

    def fake_critic(params, ctx, ref, pkg, root, res):
        res.data["critic"] = {
            "endpoint": "x", "verdict": "ACCEPT",
            "text": "## Verdict\nACCEPT\n", "chunks": 1, "passes": ["ACCEPT"],
        }

    monkeypatch.setattr(ops, "_critic", fake_critic)
    head = _git(repo_project, "rev-parse", "dev")
    code, doc = cli(
        ["watch", "--once", "--no-run", "--land", "--json", "--root", str(repo_project)],
    )
    assert code == 0, doc
    assert doc["result"]["review"]["decision"] == "skip"
    assert "flagged by anchor work" in doc["result"]["review"]["notes"][0]
    assert _git(repo_project, "rev-parse", "dev") == head
    assert plan.is_file()


def test_work_run_with_no_worktree_and_nothing_applied_stays_in_progress(project, monkeypatch):
    import work_once

    payload = {**_SPENT_PAYLOAD, "results": [
        {**_SPENT_PAYLOAD["results"][1], "status": "failed-noop"},
    ]}
    monkeypatch.setattr(work_once, "run_orchestrate", _spent_run(2, payload))
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 2
    assert (project / ".plans" / "in-progress" / "f1.md").is_file()
    assert doc["result"]["work_produced"] is False
    assert "## Run report" not in (project / ".plans" / "in-progress" / "f1.md").read_text()


_ZERO_OK_PAYLOAD = {**_SPENT_PAYLOAD, "results": [
    {**_SPENT_PAYLOAD["results"][1], "task": "write gen | `gen.py` | `python gen.py` | mid"},
    {**_SPENT_PAYLOAD["results"][2], "task": "write readme | `README.md` | x | mid"},
    {**_SPENT_PAYLOAD["results"][2], "task": "write tests | `t.py` | x | mid"},
]}


def _repo(path: Path) -> Path:
    import subprocess

    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / "kept.txt").write_text("base\n")
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-q", "-m", "base"], check=True,
    )
    return path


def _editing_run(wt: Path, code: int, payload: dict):
    """A run that edits the worktree (as failed attempts do) and reports *payload*."""
    def fake(dest, extra, **kw):
        (wt / "gen.py").write_text("raise SystemExit(1)\n")
        (wt / "kept.txt").write_text("broken\n")
        return _spent_run(code, payload)(dest, extra, **kw)
    return fake


def test_a_run_with_no_passing_step_commits_nothing_and_stays_in_progress(
    project, monkeypatch, tmp_path,
):
    """The 2026-12-06 consumer run: step 1 failed its check, steps 2-3 never ran."""
    import work_once

    wt = _repo(tmp_path / "wt")
    head = _git(wt, "rev-parse", "HEAD")
    monkeypatch.setattr(work_once, "run_orchestrate", _editing_run(wt, 5, _ZERO_OK_PAYLOAD))
    monkeypatch.setattr(
        work_once, "orchestrate_worktree_args", lambda *a, **k: ["--worktree", str(wt)],
    )
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 2
    assert doc["ok"] is False
    assert doc["error"].startswith("no step passed its check (3 failed or not run)")
    plan = project / ".plans" / "in-progress" / "f1.md"
    assert plan.is_file()
    assert not (project / ".plans" / "review-needed" / "f1.md").exists()
    assert "## Run report" not in plan.read_text(encoding="utf-8")
    assert doc["result"].get("flagged") is False
    # Nothing committed, the worktree is clean, and the edits are kept as a patch.
    assert _git(wt, "rev-parse", "HEAD") == head
    assert _git(wt, "status", "--porcelain", "--untracked-files=no") == ""
    assert not (wt / "gen.py").exists()
    assert (wt / "kept.txt").read_text() == "base\n"
    patch = Path(doc["result"]["set_aside"])
    assert patch == wt / "var" / "work-runs" / "f1.patch"
    body = patch.read_text(encoding="utf-8")
    assert "gen.py" in body and "+broken" in body and "work-runs" not in body
    assert doc["result"]["work_produced"] is True
    assert "anchor work f1 --fresh-steps" in doc["pending"][0]["detail"]
    assert (project / ".plans" / "bugs" / "work-incomplete-f1.local.md").is_file()
    assert not (project / ".plans" / "bugs" / "cli-fail-work-f1.local.md").exists()


def test_a_failed_run_on_a_dirty_worktree_leaves_the_edits_alone(
    project, monkeypatch, tmp_path,
):
    import work_once

    wt = _repo(tmp_path / "wt")
    (wt / "mine.txt").write_text("operator's own file\n")
    monkeypatch.setattr(work_once, "run_orchestrate", _editing_run(wt, 5, _ZERO_OK_PAYLOAD))
    monkeypatch.setattr(
        work_once, "orchestrate_worktree_args", lambda *a, **k: ["--worktree", str(wt)],
    )
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 2
    assert (wt / "mine.txt").is_file() and (wt / "gen.py").is_file()
    assert "set_aside" not in doc["result"]
    assert any("had changes before the run" in n for n in doc["notes"])
    assert (project / ".plans" / "in-progress" / "f1.md").is_file()


def test_one_passing_step_still_parks_flagged(project, monkeypatch, tmp_path):
    import subprocess

    import commit_prep
    import work_once

    wt = _repo(tmp_path / "wt")

    def commit_partial(worktree, slug, plan_path, *, no_commit=False):
        subprocess.run(["git", "-C", str(worktree), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(worktree), "-c", "user.email=t@t", "-c",
                        "user.name=t", "commit", "-q", "-m", "Partial run: f1"], check=True)
        return "partial work committed"

    monkeypatch.setattr(commit_prep, "after_partial_run", commit_partial)
    monkeypatch.setattr(work_once, "run_orchestrate", _editing_run(wt, 5, _SPENT_PAYLOAD))
    monkeypatch.setattr(
        work_once, "orchestrate_worktree_args", lambda *a, **k: ["--worktree", str(wt)],
    )
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json", "--no-finish"],
        interactive=True,
    )
    assert code == 0, (doc["error"], doc["notes"])
    assert _git(wt, "log", "-1", "--format=%s") == "Partial run: f1"
    assert doc["result"]["flagged"] is True
    assert "set_aside" not in doc["result"]


def test_worth_keeping_counts_passing_steps_not_tree_changes():
    import work_report

    def run(*statuses):
        return {"results": [{"status": s} for s in statuses]}

    assert work_report.worth_keeping(run("ok", "failed-verify", "not-run"))
    assert work_report.worth_keeping(run("unverified", "unverified"))
    assert work_report.worth_keeping(run({"status": "ok"}["status"]))
    assert not work_report.worth_keeping(run("failed-verify", "not-run", "not-run"))
    assert not work_report.worth_keeping(run("unverified", "failed-verify"))
    assert not work_report.worth_keeping(run())
    assert [i for i, _ in work_report.verified(run("failed", "ok", "unverified"))] == [2]


def test_a_clean_run_drops_a_stale_run_report(project, monkeypatch):
    import work_once

    monkeypatch.setattr(work_once, "run_orchestrate", lambda *a, **k: 0)
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    path = write(project, "features", "f1")
    path.write_text(path.read_text(encoding="utf-8") + "\n## Run report\nold failure\n")
    code, _ = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 0
    text = (project / ".plans" / "review-needed" / "f1.md").read_text(encoding="utf-8")
    assert "## Run report" not in text and "old failure" not in text


def test_a_second_spent_run_appends_run_2_to_the_bug(project):
    from incident_plan import file_run_report

    plans = project / ".plans"
    first = file_run_report(plans, plan_rel="review-needed/f1.md", report="## Run report\none\n")
    file_run_report(plans, plan_rel="review-needed/f1.md", report="## Run report\ntwo\n")
    body = Path(first["path"]).read_text(encoding="utf-8")
    assert "## Run 2 —" in body and "## Run 3" not in body


def test_a_spent_run_that_kept_nothing_names_fresh_steps(project, monkeypatch, tmp_path):
    import subprocess

    import work_once

    wt = tmp_path / "wt2"
    wt.mkdir()
    subprocess.run(["git", "init", "-q", str(wt)], check=True)
    subprocess.run(
        ["git", "-C", str(wt), "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-q", "--allow-empty", "-m", "base"], check=True,
    )
    payload = {**_SPENT_PAYLOAD, "results": [
        {**_SPENT_PAYLOAD["results"][1], "status": "no-endpoint"},
    ]}
    seen: list[list[str]] = []

    def fake(_dest, extra, **_):
        seen.append(list(extra))
        return _spent_run(2, payload)(_dest, extra)

    monkeypatch.setattr(work_once, "run_orchestrate", fake)
    monkeypatch.setattr(
        work_once, "orchestrate_worktree_args", lambda *a, **k: ["--worktree", str(wt)],
    )
    write(project, "features", "f1")
    code, doc = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 2
    assert "anchor work f1 --fresh-steps" in doc["pending"][0]["detail"]
    code, _ = cli(
        ["work", "f1", "--root", str(project), "--agent-id", "a1", "--run", "--fresh-steps",
         "--json"],
        interactive=True,
    )
    assert "--fresh-steps" in seen[-1]


def test_a_flagged_park_without_a_worktree_clears_the_record_in_cwd(
    project, monkeypatch, tmp_path,
):
    import step_ledger
    import work_once

    monkeypatch.chdir(tmp_path)
    record = step_ledger.ledger_path(tmp_path, "f1")
    record.parent.mkdir(parents=True)
    record.write_text('{"head": null, "steps": {}}')
    monkeypatch.setattr(work_once, "run_orchestrate", _spent_run(5, _SPENT_PAYLOAD))
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    write(project, "features", "f1")
    code, _ = cli(
        ["work", "--root", str(project), "--agent-id", "a1", "--run", "--json"],
        interactive=True,
    )
    assert code == 0
    assert not record.exists()


def test_work_finish_clears_the_step_record(project, monkeypatch):
    import anchor_ops as ops
    import plan_finish_gate
    import plan_lease

    write(project, "in-progress", "f1")
    plan_lease.claim(project / ".plans", "in-progress/f1.md", "a1",
                     origin_rel="features/f1.md")
    monkeypatch.setattr(
        plan_finish_gate, "check_finish",
        lambda *a, **k: type("E", (), {"ok": True, "reason": ""})(),
    )
    cleared: list[tuple] = []
    monkeypatch.setattr(ops.step_ledger, "clear", lambda root, slug: cleared.append((root, slug)))
    code, _ = cli(["work", "--root", str(project), "--agent-id", "a1", "--finish", "f1",
                   "--json"])
    assert code == 0
    assert cleared and cleared[0][1] == "f1"
