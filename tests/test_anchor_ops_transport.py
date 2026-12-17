"""A non-CLI adapter drives every registered operation; operator steps stop."""
from __future__ import annotations

from pathlib import Path

import anchor_ops as ops
import pytest
from test_anchor_cli import write


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    for lane in ("bugs", "features", "in-progress", "review-needed", "drafts",
                 "completed", "ambiguous", "blocked"):
        (root / ".plans" / lane).mkdir(parents=True)
    write(root, "features", "f1")
    write(root, "review-needed", "r1")
    write(root, "drafts", "d1")
    return root


def _ctx() -> ops.Ctx:
    return ops.Ctx(mode=ops.Mode(False, "transport-test"), agent_id="t1")


def _params(name: str, root: Path):
    r = str(root)
    return {
        "plans.list": ops.PlansListParams(root=r),
        "plans.board": ops.PlansBoardParams(root=r, as_json=True),
        "work.list": ops.WorkListParams(root=r, tier="mid"),
        "work.claim": ops.WorkClaimParams(root=r, slug="f1", no_fit_check=True),
        "work.heartbeat": ops.WorkSlugParams(root=r, slug="missing"),
        "work.finish": ops.WorkSlugParams(root=r, slug="missing"),
        "work.return": ops.WorkSlugParams(root=r, slug="missing"),
        "work.complete": ops.WorkSlugParams(root=r, slug="missing"),
        "review.list": ops.ReviewListParams(root=r),
        "review.review": ops.ReviewParams(root=r, slug="r1"),
        "review.promote": ops.ReviewPromoteParams(root=r),
        "draft.list": ops.DraftListParams(root=r),
        "draft.create": ops.DraftCreateParams(root=r, slug="fresh"),
        "draft.promote": ops.DraftPromoteParams(root=r, slug="d1"),
        "fleet-watch.status": ops.FleetWatchParams(root=r),
        "fleet-watch.list": ops.FleetWatchParams(root=r, tier="mid", agent_id="t1"),
        "fleet-watch.once": ops.FleetWatchParams(root=r, tier="mid", agent_id="t1"),
        "fleet-watch.emit": ops.FleetWatchParams(
            root=r, workers=("tier=mid,agent=t1,interval=5m",), emit="systemd",
        ),
        "fleet-watch.write": ops.FleetWatchParams(
            root=r, workers=("tier=mid,agent=t1,interval=5m",),
            write_dir=str(root / "units"),
        ),
        "fleet-watch.install": ops.FleetWatchParams(
            root=r, workers=("tier=mid,agent=t1,interval=5m",), yes=True,
        ),
        "models.list": ops.ModelsListParams(root=r),
        "models.nick": ops.ModelsNickParams(
            root=r, alias="lightning", endpoint="missing",
            overlay=str(root / "overlay.yaml"),
        ),
        "release.report": ops.ReleaseParams(root=r, dry_run=True, skip_review=True),
        "release.ship": ops.ReleaseParams(root=r, yes=True, skip_review=True),
        "watch.tick": ops.WatchParams(root=r, once=True, no_run=True),
        "watch.loop": ops.WatchParams(root=r, no_run=True, watch_cycles=1),
    }[name]


def test_never_answers_adapter_covers_every_operation(project):
    answers = ops.NeverAnswers()
    ctx = _ctx()
    seen = []
    for op in ops.operations():
        try:
            res = ops.run(op.name, _params(op.name, project), answers, ctx)
        except ops.Passthrough as p:
            seen.append((op.name, "passthrough", p.code))
            continue
        except ops.CliError as exc:
            seen.append((op.name, "error", str(exc)))
            continue
        except ops.NeedsOperator as exc:
            seen.append((op.name, "needs_operator", exc.step))
            continue
        pending = [p["needs"] for p in res.pending]
        seen.append((op.name, res.exit_code, pending))
        if op.requires == ops.NEEDS_OPERATOR and op.mutates:
            if res.exit_code == ops.EXIT_NOTHING:
                continue
            assert res.exit_code == ops.EXIT_NEEDS_OPERATOR, op.name
            assert ops.NEEDS_OPERATOR in pending, op.name
    names = {op.name for op in ops.operations()}
    assert {row[0] for row in seen} == names


def test_fleet_watch_install_headless_writes_nothing(project, tmp_path, monkeypatch):
    unit_dir = tmp_path / "systemd-user"
    unit_dir.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    answers = ops.NeverAnswers()
    ctx = _ctx()
    res = ops.run(
        "fleet-watch.install",
        ops.FleetWatchParams(
            root=str(project),
            workers=("tier=mid,agent=t1,interval=5m",),
            yes=True,
        ),
        answers,
        ctx,
    )
    assert res.exit_code == ops.EXIT_NEEDS_OPERATOR
    assert list(unit_dir.iterdir()) == []


def test_fleet_watch_write_dir_headless_writes_nothing(project, tmp_path):
    dest = tmp_path / "units"
    dest.mkdir()
    res = ops.run(
        "fleet-watch.write",
        ops.FleetWatchParams(
            root=str(project),
            workers=("tier=mid,agent=t1,interval=5m",),
            write_dir=str(dest),
        ),
        ops.NeverAnswers(),
        _ctx(),
    )
    assert res.exit_code == ops.EXIT_NEEDS_OPERATOR
    assert list(dest.iterdir()) == []


def test_operator_ops_do_not_merge(project):
    """review.review / draft.promote with NeverAnswers must not move the plan."""
    answers = ops.NeverAnswers()
    ctx = _ctx()
    res = ops.run(
        "review.review",
        ops.ReviewParams(root=str(project), slug="r1"),
        answers,
        ctx,
    )
    assert res.exit_code == ops.EXIT_NEEDS_OPERATOR
    assert (project / ".plans" / "review-needed" / "r1.md").is_file()
    assert not (project / ".plans" / "completed" / "r1.md").exists()
    # Value: medium fixture infers features without asking
    res = ops.run(
        "draft.promote",
        ops.DraftPromoteParams(root=str(project), slug="d1"),
        answers,
        ctx,
    )
    assert res.exit_code == 0
    assert (project / ".plans" / "features" / "d1.md").is_file()
    # ambiguous skeleton still asks
    skel = project / ".plans" / "drafts" / "amb.md"
    skel.write_text("# Plan: amb\n\n## Goal\nTODO — the outcome, in one paragraph.\n", encoding="utf-8")
    try:
        ops.run(
            "draft.promote",
            ops.DraftPromoteParams(root=str(project), slug="amb"),
            answers,
            ctx,
        )
    except ops.NeedsOperator as exc:
        assert exc.step == "promote-lane"
    else:
        raise AssertionError("ambiguous promote without --to must ask")
    assert skel.is_file()


def test_headless_runs_injected_delegate(project):
    """Headless `--delegate` runs critic/planner when the adapter injected the hook."""
    calls: list[str] = []

    def injected(endpoint, role, registry, user):
        calls.append(role)
        return endpoint, "## Verdict\nACCEPT"

    ctx = ops.Ctx(
        mode=ops.Mode(False, "transport-test"),
        agent_id="t1",
        delegate=injected,
    )
    res = ops.run(
        "review.review",
        ops.ReviewParams(root=str(project), slug="r1", delegate="auto"),
        ops.NeverAnswers(),
        ctx,
    )
    assert calls == ["critic", "critic"]
    assert ops.NEEDS_OPERATOR in [p["needs"] for p in res.pending]


def test_headless_runs_injected_orchestrate(project):
    ran = []

    def orch(_dest, _argv):
        ran.append(True)
        return 0

    ctx = ops.Ctx(
        mode=ops.Mode(False, "transport-test"),
        agent_id="t1",
        run_orchestrate=orch,
    )
    res = ops.run(
        "work.claim",
        ops.WorkClaimParams(root=str(project), slug="f1", no_fit_check=True, run=True),
        ops.NeverAnswers(),
        ctx,
    )
    assert ran == [True]
    assert res.data.get("orchestrate_exit") == 0


def test_interactive_run_forwards_endpoint(project, tmp_path, monkeypatch):
    import work_once

    monkeypatch.setattr(work_once, "_git_branch", lambda _p: "main")
    seen: list[list[str]] = []

    def orch(_dest, extra):
        seen.append(list(extra))
        return 0

    reg = tmp_path / "ep.yaml"
    reg.write_text(
        "endpoints:\n  - name: nemoclaw\n    tier: executor\n    model: qwen3:8b\n",
        encoding="utf-8",
    )
    ctx = ops.Ctx(
        mode=ops.Mode(True, "transport-test"),
        agent_id="t1",
        run_orchestrate=orch,
    )
    res = ops.run(
        "work.claim",
        ops.WorkClaimParams(
            root=str(project), slug="f1", no_fit_check=True, run=True,
            endpoint="nemoclaw", registry=str(reg),
        ),
        ops.NeverAnswers(),
        ctx,
    )
    assert res.exit_code == 0
    assert seen
    extra = seen[0]
    assert extra[:4] == ["--registry", str(reg), "--endpoint", "nemoclaw"]
    assert "--worktree" not in extra


def test_partial_run_keeps_work_and_stays_in_progress(project, tmp_path, monkeypatch):
    import commit_prep
    import work_once

    wt = tmp_path / "wt"
    wt.mkdir()
    kept: list[tuple] = []
    monkeypatch.setattr(
        work_once, "orchestrate_worktree_args", lambda *_a: ["--worktree", str(wt)]
    )

    def fake_partial(worktree, slug, _plan, *, no_commit=False):
        kept.append((worktree, slug, no_commit))
        return "partial work committed"

    monkeypatch.setattr(commit_prep, "after_partial_run", fake_partial)
    ctx = ops.Ctx(
        mode=ops.Mode(False, "transport-test"),
        agent_id="t1",
        run_orchestrate=lambda _d, _a: commit_prep.PARTIAL_RUN_EXIT,
    )
    res = ops.run(
        "work.claim",
        ops.WorkClaimParams(root=str(project), slug="f1", no_fit_check=True, run=True),
        ops.NeverAnswers(),
        ctx,
    )
    assert res.exit_code == ops.EXIT_ERROR
    assert kept == [(wt, "f1", False)]
    assert "partial work committed" in res.notes
    assert (project / ".plans" / "in-progress" / "f1.md").is_file()


# --- plan-scoped context handed over on claim ---------------------------------

RICH_PLAN = """# Plan: {slug}

- **Value:** medium
- **Priority:** P2
- **Preferred models:** mid
- **Depends on:** none

## Goal
Ship the scoped handover.

## Likely touch points
- `src/cli.py: run()` — entry point

## Progress
- [x] Step 1: sketch
- [ ] Step 2: wire
Paused mid Step 2; resume at the flag branch.

## Conventions
Python 3.10+, stdlib-first.

## Decisions made
- use argparse, not typer

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | wire the flag | `src/cli.py` | pytest -q | mid |

## Done when
- `pytest -q` passes
"""


def test_claim_hands_over_plan_scoped_context(tmp_path: Path):
    root = tmp_path / "proj"
    for lane in ("bugs", "features", "in-progress", "review-needed", "drafts",
                 "completed", "ambiguous", "blocked"):
        (root / ".plans" / lane).mkdir(parents=True)
    (root / ".plans" / "features" / "scoped.md").write_text(
        RICH_PLAN.format(slug="scoped"), encoding="utf-8")
    (root / ".anchor").mkdir()
    (root / ".anchor" / "conventions.md").write_text(
        "# Conventions\n\n**Preferred orchestrator:** claude:opus\n", encoding="utf-8")

    res = ops.run(
        "work.claim",
        ops.WorkClaimParams(root=str(root), slug="scoped", no_fit_check=True),
        ops.NeverAnswers(), _ctx(),
    )
    assert res.exit_code == ops.EXIT_OK
    ctx = res.data["context"]
    assert ctx["goal"] == "Ship the scoped handover."
    assert ctx["files"] == ["src/cli.py"]
    assert ctx["decisions"] == [
        "use argparse, not typer",
        "Paused mid Step 2; resume at the flag branch.",
    ]
    assert ctx["conventions"]["plan"] == "Python 3.10+, stdlib-first."
    assert ctx["conventions"]["project_file"] == ".anchor/conventions.md"
    assert "Preferred orchestrator" in ctx["conventions"]["project_excerpt"]
    assert ctx["done_when"] == ["`pytest -q` passes"]


def test_claim_context_survives_missing_conventions_and_bare_plan(tmp_path: Path):
    root = tmp_path / "proj"
    for lane in ("bugs", "features", "in-progress", "review-needed", "drafts",
                 "completed", "ambiguous", "blocked"):
        (root / ".plans" / lane).mkdir(parents=True)
    write(root, "features", "bare")

    res = ops.run(
        "work.claim",
        ops.WorkClaimParams(root=str(root), slug="bare", no_fit_check=True),
        ops.NeverAnswers(), _ctx(),
    )
    assert res.exit_code == ops.EXIT_OK
    ctx = res.data["context"]
    assert ctx["files"] == []
    assert ctx["conventions"]["project_file"] is None
    assert ctx["conventions"]["project_excerpt"] is None
