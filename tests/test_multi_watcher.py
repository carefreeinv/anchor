"""Several `anchor watch` processes on one repository.

Real watcher processes run against a scratch repo with a fake model (an
orchestrate stand-in that writes one file per plan and a critic stub), in the
four setups that once failed: default or distinct agent ids, tracked or
untracked `.plans/`. The rest pins the pieces: one id per running watcher, the
per-repo git lock, review claims, a fair review pick, lease renewal and the
handling of failed or crashed runs.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import anchor_ops as ops
import plan_lease
import plan_store
import pytest
import work_once
import worktree_for_agent as wfa
from test_anchor_cli import cli, write

SCRIPTS = Path(ops.__file__).resolve().parent
LANES = ("bugs", "features", "in-progress", "review-needed", "drafts",
         "completed", "ambiguous", "blocked")


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True,
    ).stdout.strip()


def _scratch_repo(tmp_path: Path, *, tracked: bool) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "T")
    ignore = "var/\n" + ("" if tracked else ".plans/\n")
    (root / ".gitignore").write_text(ignore, encoding="utf-8")
    (root / "README").write_text("hi\n", encoding="utf-8")
    for lane in LANES:
        (root / ".plans" / lane).mkdir(parents=True)
        (root / ".plans" / lane / ".gitkeep").write_text("", encoding="utf-8")
    (root / ".plans" / ".gitignore").write_text(".leases/\n**/*.local.md\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    _git(root, "branch", "-M", "main")
    _git(root, "branch", "dev")
    return root


def _commit_plans(root: Path, tracked: bool) -> None:
    if tracked:
        _git(root, "add", ".plans")
        _git(root, "commit", "-q", "-m", "plans")


WATCHER = textwrap.dedent('''
    import os, sys, time
    from pathlib import Path
    sys.path.insert(0, {scripts!r})
    import anchor_cli, anchor_ops, work_once

    def orchestrate(plan_path, extra, stdout=None):
        wt = Path(extra[extra.index("--worktree") + 1])
        slug = Path(plan_path).stem
        (wt / f"{{slug}}.txt").write_text(slug + "\\n", encoding="utf-8")
        time.sleep(float(os.environ.get("FAKE_MODEL_S", "0.3")))
        return 0

    def critic(_rp, _ctx, ref, _pkg, _root, res):
        with open(os.environ["CRITIC_LOG"], "a", encoding="utf-8") as fh:
            fh.write(ref.slug + "\\n")
        time.sleep(float(os.environ.get("FAKE_MODEL_S", "0.3")))
        res.data["critic"] = {{"verdict": "ACCEPT", "text": "## Verdict\\nACCEPT\\n"}}

    work_once.run_orchestrate = orchestrate
    anchor_ops._critic = critic
    # Fake executors: never probe the machine's real fleet (its best tier varies).
    anchor_cli.executor_blocker = lambda *a, **k: anchor_cli.ExecutorCheck()
    sys.exit(anchor_cli.main(sys.argv[1:]))
''')


def _start_watchers(root: Path, tmp_path: Path, n: int, *, ids: bool, cycles: int):
    script = tmp_path / "watcher.py"
    script.write_text(WATCHER.format(scripts=str(SCRIPTS)), encoding="utf-8")
    env = {
        **os.environ, "CRITIC_LOG": str(tmp_path / "critic.log"),
        "ANCHOR_LEASE_BRANCH": "0", "ANCHOR_NO_REASONING_LOG": "1",
        "ANCHOR_NONINTERACTIVE": "1",
    }
    procs = []
    for i in range(n):
        argv = [sys.executable, str(script), "watch", "--json", "--interval", "1",
                "--watch-cycles", str(cycles), "--root", str(root)]
        if ids:
            argv += ["--agent-id", f"w{i + 1}"]
        procs.append(subprocess.Popen(
            argv, env=env, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True,
        ))
    out = []
    for p in procs:
        stdout, stderr = p.communicate(timeout=240)
        out.append((p.returncode, stdout, stderr))
    return out


@pytest.mark.parametrize("tracked", [False, True], ids=["untracked", "tracked"])
@pytest.mark.parametrize("ids", [False, True], ids=["default-ids", "distinct-ids"])
def test_three_watchers_finish_every_plan_on_its_own_branch(tmp_path, tracked, ids):
    root = _scratch_repo(tmp_path, tracked=tracked)
    slugs = ["p1", "p2", "p3"]
    for slug in slugs:
        write(root, "features", slug)
    _commit_plans(root, tracked)

    results = _start_watchers(root, tmp_path, 3, ids=ids, cycles=3)

    for code, stdout, stderr in results:
        assert code in (0, 1), stderr[-2000:]
        assert json.loads(stdout)["ok"] in (True, False)
        assert "Traceback" not in stderr
    starts = [line for _, _, err in results for line in err.splitlines() if "start root=" in line]
    agents = {line.rsplit("agent=", 1)[1] for line in starts}
    assert len(agents) == 3, starts
    plans = root / ".plans"
    for lane in ("features", "bugs", "in-progress"):
        assert [r.rel for r in plan_store.list_lane(plans, lane)] == [], lane
    for slug in slugs:
        assert (plans / "review-needed" / f"{slug}.md").is_file()
        changed = _git(root, "diff", "--name-only", f"dev...feature/{slug}").splitlines()
        assert changed == [f"{slug}.txt"], (slug, changed)
    reviewed = (tmp_path / "critic.log").read_text(encoding="utf-8").split()
    assert sorted(set(reviewed)) == slugs
    assert len(reviewed) == len(set(reviewed)), f"a plan was reviewed twice: {reviewed}"
    if tracked:
        assert _git(root, "status", "--porcelain", "--", ".plans") == ""


# --- one identity per running watcher -------------------------------------------------


HOLDER = textwrap.dedent('''
    import sys, time
    sys.path.insert(0, {scripts!r})
    from worktree_for_agent import FileLock
    lock = FileLock(sys.argv[1])
    assert lock.acquire(5)
    print("held", flush=True)
    time.sleep(120)
''')


def _hold_in_child(tmp_path: Path, path: Path) -> subprocess.Popen:
    script = tmp_path / "holder.py"
    script.write_text(HOLDER.format(scripts=str(SCRIPTS)), encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(script), str(path)], stdout=subprocess.PIPE, text=True,
    )
    assert proc.stdout.readline().strip() == "held"
    return proc


def _kill(proc: subprocess.Popen) -> None:
    proc.send_signal(signal.SIGKILL)
    proc.wait(timeout=10)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    for lane in LANES:
        (root / ".plans" / lane).mkdir(parents=True)
    return root


def _ctx(agent_id: str = "anchor-me") -> ops.Ctx:
    return ops.Ctx(mode=ops.Mode(False, "test"), agent_id=agent_id)


def test_two_default_watchers_get_different_ids(project):
    params = ops.WatchParams(root=str(project))
    first, _, lock1 = ops._hold_watch_identity(params, _ctx())
    second, ctx2, lock2 = ops._hold_watch_identity(params, _ctx())
    try:
        assert (first.agent_id, second.agent_id) == ("anchor-me", "anchor-me-2")
        assert ctx2.agent_id == "anchor-me-2"
    finally:
        lock1.release()
        lock2.release()
    again, _, lock = ops._hold_watch_identity(params, _ctx())
    lock.release()
    assert again.agent_id == "anchor-me"


def test_two_default_watchers_get_different_worktrees(tmp_path):
    root = _scratch_repo(tmp_path, tracked=False)
    params = ops.WatchParams(root=str(root))
    a, _, lock1 = ops._hold_watch_identity(params, _ctx())
    b, _, lock2 = ops._hold_watch_identity(params, _ctx())
    try:
        wa = wfa.ensure_worktree(root, a.agent_id, slug="p1")
        wb = wfa.ensure_worktree(root, b.agent_id, slug="p2")
    finally:
        lock1.release()
        lock2.release()
    assert wa.path != wb.path
    assert (wa.branch, wb.branch) == ("feature/p1", "feature/p2")


def test_a_duplicate_explicit_id_is_refused(project, tmp_path):
    holder = _hold_in_child(tmp_path, ops._watcher_lock(project, "w1").path)
    try:
        code, doc = cli(["watch", "--once", "--no-run", "--agent-id", "w1",
                         "--root", str(project)])
    finally:
        _kill(holder)
    assert code == 2
    assert "'w1' is in use by a running watcher" in doc["error"]
    assert f"pid {holder.pid}" in doc["error"]


def test_a_dead_watchers_id_is_free_again(project, tmp_path):
    lock_path = ops._watcher_lock(project, "anchor-me").path
    _kill(_hold_in_child(tmp_path, lock_path))
    assert lock_path.is_file()

    params, _, lock = ops._hold_watch_identity(ops.WatchParams(root=str(project)), _ctx())
    lock.release()

    assert params.agent_id == "anchor-me"


def test_the_start_line_names_the_agent_id(project, capsys):
    cli(["watch", "--once", "--no-run", "--agent-id", "w7", "--root", str(project)])
    assert "agent=w7" in capsys.readouterr().err


# --- the per-repository git lock ------------------------------------------------------


def test_repo_lock_is_shared_by_worktrees_and_reentrant(tmp_path):
    root = _scratch_repo(tmp_path, tracked=False)
    rec = wfa.ensure_worktree(root, "a1", slug="p1")
    assert wfa.locks_dir(Path(rec.path)) == wfa.locks_dir(root)
    with wfa.repo_lock(root), wfa.repo_lock(Path(rec.path)):
        pass


def test_a_killed_lock_holder_frees_the_repo_lock(tmp_path):
    root = _scratch_repo(tmp_path, tracked=False)
    holder = _hold_in_child(tmp_path, wfa.locks_dir(root) / wfa.REPO_LOCK_NAME)
    try:
        with pytest.raises(wfa.RepoBusy, match=f"pid {holder.pid}"), wfa.repo_lock(root, timeout=0.2):
            pass
    finally:
        _kill(holder)
    with wfa.repo_lock(root, timeout=0.2):
        pass


LANE_MOVER = textwrap.dedent('''
    import json, sys
    sys.path.insert(0, {scripts!r})
    import anchor_ops, plan_store
    root, slug = sys.argv[1], sys.argv[2]
    plans = plan_store.plans_root_for(__import__("pathlib").Path(root))
    plan_store.move(plans, f"features/{{slug}}.md", "in-progress")
    print(json.dumps(anchor_ops.commit_lane_move(root, slug, "in-progress", "test")))
''')


def test_parallel_lane_commits_all_succeed(tmp_path):
    root = _scratch_repo(tmp_path, tracked=True)
    slugs = [f"p{i}" for i in range(8)]
    for slug in slugs:
        write(root, "features", slug)
    _commit_plans(root, True)
    script = tmp_path / "mover.py"
    script.write_text(LANE_MOVER.format(scripts=str(SCRIPTS)), encoding="utf-8")

    procs = [subprocess.Popen([sys.executable, str(script), str(root), s],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for s in slugs]
    outs = [p.communicate(timeout=120) for p in procs]

    for p, (stdout, stderr) in zip(procs, outs):
        assert p.returncode == 0, stderr
        assert json.loads(stdout)["outcome"] in ("committed", "untracked"), stdout
    assert _git(root, "status", "--porcelain", "--", ".plans") == ""
    tracked = _git(root, "ls-files", ".plans/in-progress").splitlines()
    expected = [f".plans/in-progress/{s}.md" for s in slugs] + [".plans/in-progress/.gitkeep"]
    assert sorted(tracked) == sorted(expected)


def _critic_not_delegated(monkeypatch) -> None:
    """The critic is unavailable: same notes ``ops._critic`` writes on NotDelegated.

    Without this, ``watch`` would try the real endpoint registry. Whether that
    reaches a model depends on the network and on API keys an earlier test may
    have loaded from ``.env`` into the process, which made the verdict, and the
    plan's lane, depend on test order.
    """

    def critic(_rp, _ctx, _ref, _pkg, _root, res):
        res.notes.append("critic not delegated: stubbed in test")
        res.need("critic", ops.NEEDS_MODEL, "AI critic pass (stubbed in test)")

    monkeypatch.setattr(ops, "_critic", critic)


def test_a_foreign_index_lock_ends_no_loop_and_strands_no_plan(tmp_path, monkeypatch):
    root = _scratch_repo(tmp_path, tracked=True)
    write(root, "features", "p1")
    _commit_plans(root, True)
    index_lock = root / ".git" / "index.lock"
    index_lock.write_text("", encoding="utf-8")
    monkeypatch.setattr(work_once, "run_orchestrate",
                        lambda _plan, extra, **_kw: 0)
    _critic_not_delegated(monkeypatch)

    code, doc = cli(["watch", "--once", "--no-run", "--json", "--root", str(root)])
    assert code in (0, 1), doc
    code, doc = cli(["watch", "--watch-cycles", "1", "--json", "--root", str(root)])

    assert code in (0, 1), doc
    assert index_lock.is_file(), "a git lock file was deleted"
    notes = " ".join(doc["result"]["work"]["notes"])
    assert "lane move not committed: failed" in notes
    assert (root / ".plans" / "review-needed" / "p1.md").is_file()
    assert not (root / ".plans" / "in-progress" / "p1.md").exists()


def test_a_busy_repo_lock_skips_promote_and_release(tmp_path, monkeypatch):
    root = _scratch_repo(tmp_path, tracked=False)
    tip = _git(root, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "ahead")
    _git(root, "branch", "-f", "dev", tip)
    monkeypatch.setenv(wfa.REPO_LOCK_TIMEOUT_ENV, "0.2")
    holder = _hold_in_child(tmp_path, wfa.locks_dir(root) / wfa.REPO_LOCK_NAME)
    try:
        code, doc = cli(["watch", "--once", "--no-run", "--promote", "--release",
                         "--json", "--root", str(root)])
    finally:
        _kill(holder)

    assert code in (0, 1), doc
    assert doc["result"]["promote"]["skipped"] == "busy"
    assert doc["result"]["release"]["skipped"] == "busy"
    assert doc["result"]["pull"]["skipped"] in ("busy", "no-upstream")
    assert _git(root, "rev-parse", "main") != tip


def test_concurrent_promotes_yield_one_result(tmp_path):
    root = _scratch_repo(tmp_path, tracked=False)
    tip = _git(root, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "ahead")
    _git(root, "branch", "-f", "dev", tip)
    _git(root, "checkout", "-q", "dev")
    argv = ["watch", "--once", "--no-run", "--promote", "--json", "--root", str(root)]

    _, first = cli(argv)
    _, second = cli(argv)

    assert first["result"]["promote"]["ok"] is True
    assert second["result"]["promote"] == {"ok": False, "skipped": "not-ahead"}
    assert _git(root, "rev-parse", "main") == tip


def test_a_second_land_of_an_archived_plan_is_a_skip(tmp_path):
    root = _scratch_repo(tmp_path, tracked=False)
    path = write(root, "review-needed", "r1")
    plans = root / ".plans"
    ref = plan_store.get(plans, "review-needed/r1.md")
    pkg = ops._review_package(root, "r1")
    path.rename(plans / "completed" / "r1.md")

    res = ops._approve(ops.Result("review", "review"), root, plans, ref, pkg)

    assert res.exit_code == ops.EXIT_NOTHING
    assert "already left review-needed/" in res.notes[-1]


# --- review claims and a fair pick ---------------------------------------------------


def _critic_runs(monkeypatch, verdict="ACCEPT", during=None):
    runs: list[str] = []

    def critic(_rp, _ctx, ref, _pkg, _root, res):
        runs.append(ref.slug)
        if during:
            during()
        res.data["critic"] = {"verdict": verdict, "text": f"## Verdict\n{verdict}\n"}

    monkeypatch.setattr(ops, "_critic", critic)
    return runs


def test_two_watchers_one_queued_plan_one_critic_run(project, monkeypatch):
    write(project, "review-needed", "r1")
    tick = ["watch", "--once", "--no-run", "--json", "--root", str(project)]
    inner: list[dict] = []
    runs = _critic_runs(monkeypatch, during=lambda: inner.append(cli(tick)[1]))

    _, outer = cli(tick)

    assert runs == ["r1"]
    assert inner[0]["result"]["review"] == {
        "idle": True, "reason": "every queued plan is claimed by another watcher",
    }
    assert outer["result"]["review"]["verdict"] == "ACCEPT"
    assert plan_lease.active_lease(project / ".plans", "review-needed/r1.md") is None


def test_every_queued_plan_is_reviewed(project, monkeypatch):
    write(project, "review-needed", "r1", priority="P1")
    write(project, "review-needed", "r2", priority="P2")
    runs = _critic_runs(monkeypatch)
    root = Path(project)
    monkeypatch.setattr(ops, "_review_key", lambda _r, _p, plan, _rp: {"plan": plan})
    tick = ["watch", "--once", "--no-run", "--json", "--root", str(root)]

    cli(tick)
    cli(tick)
    _, doc = cli(tick)

    assert runs == ["r1", "r2"]
    assert doc["result"]["review"]["cached"] is True


def test_a_verdict_is_not_applied_after_the_claim_is_lost(project, monkeypatch):
    write(project, "review-needed", "r1")
    plans = project / ".plans"

    def steal():
        plan_lease.release(plans, "review-needed/r1.md", force=True, shared=False)
        plan_lease.claim(plans, "review-needed/r1.md", "other", ttl_seconds=600)

    _critic_runs(monkeypatch, verdict="REVISE", during=steal)
    monkeypatch.setattr(ops, "_watch_actionable", lambda _t: True)

    _, doc = cli(["watch", "--once", "--no-run", "--json", "--root", str(project)])

    assert "claim lost" in doc["result"]["review"]["skipped"]
    assert (plans / "review-needed" / "r1.md").is_file()
    assert plan_lease.active_lease(plans, "review-needed/r1.md").agent_id == "other"


# --- lease renewal and failed runs ---------------------------------------------------


def test_a_short_ttl_does_not_expire_mid_run(project, monkeypatch):
    write(project, "features", "f1")
    plans = project / ".plans"
    seen: list[str | None] = []

    def slow_run(_plan, _extra):
        time.sleep(3.5)
        lease = plan_lease.active_lease(plans, "in-progress/f1.md")
        seen.append(lease.agent_id if lease else None)
        return 0

    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    ctx = _ctx("a1")
    ctx.run_orchestrate = slow_run
    res = ops.run("work.claim", ops.WorkClaimParams(
        root=str(project), run=True, no_fit_check=True, no_resume=True, lease_ttl=2,
    ), ops.NeverAnswers(), ctx)

    assert res.exit_code == ops.EXIT_OK, res
    assert seen == ["a1"]


def test_a_failed_setup_returns_the_plan_then_stops_retrying(project, monkeypatch, capsys):
    write(project, "features", "f1")

    def boom(*_a, **_k):
        raise wfa.RepoBusy("repository busy")

    monkeypatch.setattr(work_once, "orchestrate_worktree_args", boom)
    tick = ["watch", "--once", "--json", "--root", str(project)]

    for _ in range(ops.WATCH_RETURN_CAP):
        _, doc = cli(tick)
        assert doc["result"]["work"]["stuck"] == {"returned_to": "features/f1.md"}
    _, doc = cli(tick)

    stuck = doc["result"]["work"]["stuck"]
    assert stuck["plan"] == "in-progress/f1.md"
    assert "anchor work f1 --agent-id" in stuck["recover"]
    assert "stuck in in-progress/f1.md: resume with `anchor work f1" in capsys.readouterr().err


def test_a_failed_run_with_work_stays_and_logs_the_recover_command(project, monkeypatch, capsys):
    write(project, "features", "f1")
    monkeypatch.setattr(work_once, "orchestrate_worktree_args", lambda *a, **k: [])
    monkeypatch.setattr(work_once, "run_orchestrate", lambda _p, _e, **_k: 2)

    _, doc = cli(["watch", "--once", "--json", "--agent-id", "w1", "--root", str(project)])

    assert doc["result"]["work"]["stuck"]["recover"] == "resume with `anchor work f1 --agent-id w1`"
    assert (project / ".plans" / "in-progress" / "f1.md").is_file()
    assert "stuck in in-progress/f1.md" in capsys.readouterr().err


def test_a_killed_watchers_plan_is_logged_with_its_recovery(project, tmp_path, capsys):
    plans = project / ".plans"
    write(project, "features", "f1")
    plan_lease.claim_and_move(plans, "features/f1.md", "w-dead")
    _kill(_hold_in_child(tmp_path, ops._watcher_lock(project, "w-dead").path))

    _, doc = cli(["watch", "--once", "--no-run", "--json", "--root", str(project)])

    assert doc["result"]["stranded"] == [{
        "plan": "in-progress/f1.md", "agent_id": "w-dead",
        "recover": "resume with `anchor work f1 --agent-id w-dead`",
    }]
    assert "stranded in-progress/f1.md: its watcher w-dead is not running" in capsys.readouterr().err
