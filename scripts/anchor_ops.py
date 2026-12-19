#!/usr/bin/env python3
"""Transport-neutral operations for ``anchor plans | work | review | draft``.

The CLI and (later) the MCP server are adapters over this module. Workflow
rules stay in ``plan_store`` / ``plan_select`` / ``plan_lease`` / ``work_once`` /
``merge_feature``; handlers call those modules and never re-derive them.

Adapters supply an ``Answers`` port and a ``Ctx``. Headless and MCP adapters
pass an ``Answers`` that never answers. The CLI binds ``ctx.delegate`` and
``ctx.run_orchestrate`` on every run; ``--run`` / ``--delegate`` start a model.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol, TextIO

import changelog_layout
import plan_finish_gate
import plan_lease
import plan_store
import step_ledger
import work_report
from incident_plan import file_run_report
from worktree_for_agent import FileLock, RepoBusy, locks_dir, repo_lock, safe_agent_id

SCHEMA_VERSION = 1
VERBS = ("plans", "work", "review", "draft", "fleet-watch", "models", "release", "watch")

EXIT_OK = 0
EXIT_NOTHING = 1
EXIT_ERROR = 2
EXIT_NEEDS_OPERATOR = 3
# `anchor work --run` found no model to run the plan, before claiming anything.
EXIT_CANNOT_DELEGATE = 4

NEEDS_MODEL = "model"
NEEDS_OPERATOR = "operator"
NEEDS_HARNESS = "harness"

REVIEW_CHOICES = ("approve", "needs-work", "skip", "defer")
READY_LANES = ("bugs", "features")
MYTHOS_CORE = "anchor/system-prompts/mythos-core.md"

DelegateFn = Callable[[str, str, str | None, str], tuple[str, str]]
RunOrchFn = Callable[[Path, list[str]], int]
# Probe of the executors `anchor work --run` could use. Must be quick.
ExecutorCheckFn = Callable[["WorkClaimParams"], "ExecutorCheck"]
DisplayFn = Callable[[str], None]


# --- mode ----------------------------------------------------------------------


@dataclass(frozen=True)
class Mode:
    interactive: bool
    reason: str

    @property
    def name(self) -> str:
        return "interactive" if self.interactive else "non-interactive"


def detect_mode(
    flag: bool,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    env: dict[str, str] | None = None,
) -> Mode:
    """Interactive only when nothing says otherwise and both ends are a TTY."""
    env = os.environ if env is None else env
    if flag:
        return Mode(False, "--non-interactive")
    if env.get("ANCHOR_NONINTERACTIVE", "") not in ("", "0"):
        return Mode(False, "ANCHOR_NONINTERACTIVE")
    try:
        tty_in = bool((stdin or sys.stdin).isatty())
        tty_out = bool((stdout or sys.stdout).isatty())
    except (AttributeError, ValueError, OSError):
        return Mode(False, "stdio not inspectable")
    if not tty_in:
        return Mode(False, "stdin is not a terminal")
    if not tty_out:
        return Mode(False, "stdout is not a terminal")
    return Mode(True, "terminal")


# --- errors / result / ports ---------------------------------------------------


class NeedsOperator(Exception):
    """A step needs a human answer that this run cannot get."""

    def __init__(self, step: str, detail: str) -> None:
        super().__init__(detail)
        self.step = step
        self.detail = detail


class CliError(Exception):
    """A usage or hard error: exit 2 with this message."""


class NotDelegated(Exception):
    """Delegation did not happen; the message says why (never a silent skip).

    ``empty`` marks an endpoint that answered HTTP 200 with no usable text (the
    caller may re-ask for a bare verdict); a hang or transport error is not empty.
    """

    def __init__(self, *args: object, empty: bool = False) -> None:
        super().__init__(*args)
        self.empty = empty


class Passthrough(Exception):
    """A verb handed the whole run to an existing script; carry its exit code."""

    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class Result:
    verb: str
    action: str
    exit_code: int = EXIT_OK
    data: dict[str, Any] = field(default_factory=dict)
    pending: list[dict[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    error: str | None = None

    def need(self, step: str, needs: str, detail: str) -> None:
        self.pending.append({"step": step, "needs": needs, "detail": detail})

    def to_json(self, mode: Mode) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "verb": self.verb,
            "action": self.action,
            "mode": mode.name,
            "exit_code": self.exit_code,
            "ok": self.exit_code == EXIT_OK,
            "result": self.data,
            "pending": self.pending,
            "notes": self.notes,
            "error": self.error,
        }


def next_command(argv: str, purpose: str) -> str:
    """One copy-pasteable TTY/JSON hint: ``Run `argv` to purpose.``"""
    return f"Run `{argv.strip()}` to {purpose.rstrip('.')}."


def _file_work_incident(res: Result, root: str, *, extra: str | None = None) -> None:
    """Best-effort bug plan for a failed work --run. Never raises."""
    try:
        from incident_plan import attach_to_result

        attach_to_result(res, root, extra=extra)
    except Exception:  # noqa: BLE001
        return


class Answers(Protocol):
    """The only way an operation may ask anything. Headless implementations raise."""

    def choose(self, step: str, question: str, choices: tuple[str, ...]) -> str: ...
    def text(self, step: str, question: str) -> str: ...


@dataclass
class NeverAnswers:
    """MCP / test adapter: every question is ``NeedsOperator``."""

    def choose(self, step: str, question: str, choices: tuple[str, ...]) -> str:
        raise NeedsOperator(step, f"{question} ({' | '.join(choices)})")

    def text(self, step: str, question: str) -> str:
        raise NeedsOperator(step, question)


@dataclass
class Ctx:
    mode: Mode
    agent_id: str
    delegate: DelegateFn | None = None
    run_orchestrate: RunOrchFn | None = None
    display: DisplayFn | None = None
    check_executor: ExecutorCheckFn | None = None


@dataclass(frozen=True)
class Operation:
    name: str
    verb: str
    action: str
    mutates: bool
    requires: str | None
    handler: Callable[[Any, Answers, Ctx], Result]


REGISTRY: dict[str, Operation] = {}


def _op(
    name: str, *, mutates: bool, requires: str | None,
) -> Callable[[Callable[..., Result]], Callable[..., Result]]:
    verb, _, action = name.partition(".")

    def wrap(fn: Callable[..., Result]) -> Callable[..., Result]:
        REGISTRY[name] = Operation(
            name=name, verb=verb, action=action, mutates=mutates,
            requires=requires, handler=fn,
        )
        return fn

    return wrap


def run(name: str, params: Any, answers: Answers, ctx: Ctx) -> Result:
    return REGISTRY[name].handler(params, answers, ctx)


def operations() -> list[Operation]:
    return list(REGISTRY.values())


# --- params --------------------------------------------------------------------


@dataclass(frozen=True)
class PlansListParams:
    root: str
    lanes: tuple[str, ...] | None = None


@dataclass(frozen=True)
class PlansBoardParams:
    root: str
    as_json: bool = False


@dataclass(frozen=True)
class WorkListParams:
    root: str
    tier: str | None = None
    model: str | None = None
    effort: str | None = None
    endpoint: str | None = None
    registry: str | None = None
    no_fit_check: bool = False
    run: bool = True  # work.next: preview a run (probe the fleet) or a --no-run claim
    agent_id: str | None = None  # work.next: an explicit --agent-id to repeat


@dataclass(frozen=True)
class WorkClaimParams:
    root: str
    slug: str | None = None
    no_fit_check: bool = False
    no_dep_check: bool = False
    recover: bool = False
    run: bool = False
    no_finish: bool = False
    no_commit: bool = False
    no_resume: bool = False
    fresh_steps: bool = False
    tier: str | None = None
    model: str | None = None
    effort: str | None = None
    endpoint: str | None = None
    registry: str | None = None
    lease_ttl: int = plan_lease.DEFAULT_TTL_SECONDS  # renewed while a run is active


@dataclass(frozen=True)
class WorkSlugParams:
    root: str
    slug: str


@dataclass(frozen=True)
class ModelsListParams:
    root: str
    registry: str | None = None


@dataclass(frozen=True)
class ModelsNickParams:
    root: str
    alias: str
    endpoint: str
    machine: str | None = None
    effort: str | None = None
    overlay: str | None = None
    registry: str | None = None


@dataclass(frozen=True)
class ReviewListParams:
    root: str
    suggest_promote: bool = False


@dataclass(frozen=True)
class ReviewPromoteParams:
    root: str


@dataclass(frozen=True)
class ReviewParams:
    root: str
    slug: str | None = None
    delegate: str | None = None
    registry: str | None = None
    no_delegate: bool = False
    decision: str | None = None
    force_approve: bool = False
    notes: str | None = None
    to: str | None = None
    critic_passes: int = 2


@dataclass(frozen=True)
class DraftListParams:
    root: str


@dataclass(frozen=True)
class DraftCreateParams:
    root: str
    slug: str
    title: str | None = None
    goal: str | None = None
    local: bool = True
    delegate: str | None = None
    registry: str | None = None


@dataclass(frozen=True)
class DraftPromoteParams:
    root: str
    slug: str
    to: str | None = None


@dataclass(frozen=True)
class ReleaseParams:
    root: str
    dry_run: bool = False
    yes: bool = False
    push: bool = False
    base: str | None = None
    since: float | None = 30.0
    all_pending: bool = False
    skip_review: bool = False
    force_omit_finished: bool = False
    force_tag: bool = False
    bump: str | None = None
    tag: str | None = None
    delegate: str | None = None
    registry: str | None = None
    no_delegate: bool = False
    standing_auth: bool = False


@dataclass(frozen=True)
class FleetWatchParams:
    """Inspect / emit / install per-project fleet daemons.

    Exposure: status, list, once, emit — CLI + MCP (harness). install —
    operator-only; never an MCP tool that writes systemd units. ``--yes`` is
    not an answer substitute: headless install returns needs_operator even
    with yes=True.
    """

    root: str
    workers: tuple[str, ...] = ()
    emit: str | None = None
    yes: bool = False
    triage: bool = False
    run: bool = False
    tier: str | None = None
    agent_id: str | None = None
    endpoint: str | None = None
    model: str | None = None
    registry: str | None = None
    python: str | None = None
    write_dir: str | None = None
    load_watcher: bool = False


@dataclass(frozen=True)
class WatchParams:
    """One lifecycle tick or the 10-minute pull → work → critic loop."""

    root: str
    interval: int = 600
    once: bool = False
    endpoint: str | None = None
    registry: str | None = None
    agent_id: str | None = None
    land: bool = False
    promote: bool = False
    release: bool = False
    push: bool = False
    no_run: bool = False
    watch_cycles: int | None = None
    delegate: str | None = None
    critic_passes: int = 2
    quiet: bool = False
    hold_signals: bool = False  # a process about to exit ignores repeats after a stop


# --- shared helpers ------------------------------------------------------------


def plans_root(root: str) -> Path:
    path = Path(root).expanduser().resolve()
    found = plan_store.discover_project_root(path)
    if found is None:
        raise CliError(f"no .plans/ tree under {path} (walked parents)")
    return plan_store.plans_root_for(found)


def _title(ref: plan_store.PlanRef) -> str:
    from plan_select import parse_title, strip_code_fences

    text, err = plan_store.read_text(ref)
    if err is not None or text is None:
        return ref.name
    return parse_title(strip_code_fences(text), ref.name)


def _one(plans: Path, lane: str, slug: str) -> plan_store.PlanRef:
    hits = plan_store.lookup(plans, lane, slug)
    if not hits:
        raise CliError(f"no plan {slug!r} in {lane}/")
    if len(hits) > 1:
        raise CliError(f"ambiguous slug {slug!r} in {lane}/: {', '.join(h.rel for h in hits)}")
    return hits[0]


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True, check=False,
    )


def commit_lane_move(root: str | Path, slug: str, lane: str, why: str) -> dict[str, Any]:
    """Light-path commit of a lane move. Never a bare ``git commit``.

    Only the moved plan's own paths are committed (any lane, tracked or
    ``.local.md``, with or without a date prefix), so other plans waiting in
    ``.plans/`` stay as they were.

    Outcomes: ``committed``, ``untracked``, ``refused-merge-in-progress``,
    ``refused-foreign-staged``, ``refused-protected-branch`` (a protected
    mainline is checked out), ``busy`` (another process held the repository
    lock past the wait) and ``failed`` (git refused, e.g. a foreign
    ``index.lock``). None of these raises: the move is on disk, uncommitted,
    for the caller to commit.
    """
    root = Path(root).expanduser().resolve()
    msg = f"Plans: {slug} → {lane} ({why})"
    if _git(root, "rev-parse", "--is-inside-work-tree").returncode != 0:
        return {"outcome": "untracked", "message": msg}
    try:
        with repo_lock(root):
            return _commit_plans(root, slug, msg)
    except RepoBusy as exc:
        return {"outcome": "busy", "message": msg, "error": str(exc)}


def _moved_plan_paths(root: Path, slug: str) -> list[tuple[str, str]]:
    """``(status, path)`` for each changed ``.plans/`` file that is plan *slug*."""
    out = _git(
        root, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all",
        "--", ".plans/",
    ).stdout
    name = re.compile(rf"(\d{{4}}-\d{{2}}-\d{{2}}-)?{re.escape(slug)}(\.local)?\.md")
    return [
        (entry[:2], entry[3:])
        for entry in out.split("\0")
        if entry and name.fullmatch(entry.rsplit("/", 1)[-1])
    ]


def _protected_mainline(root: Path) -> str | None:
    """Why the checked-out branch takes no commit, when it is a protected mainline."""
    import branch_protection

    branch = _git(root, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    if not branch:
        return None
    try:
        mainline = branch in branch_protection.DEFAULT_PROTECTED
        if not mainline and branch not in branch_protection.configured_protected(root):
            return None
        prot = branch_protection.is_protected(root, branch, timeout=_LIST_GH_TIMEOUT)
    except branch_protection.ConfigError as exc:
        return str(exc)
    if not prot.protected:
        return None
    return f"{prot.note}; commit the move on the integration branch"


def _commit_plans(root: Path, slug: str, msg: str) -> dict[str, Any]:
    if _git(root, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0:
        return {"outcome": "refused-merge-in-progress", "message": msg}
    staged = [
        p for p in _git(root, "diff", "--cached", "--name-only").stdout.splitlines() if p
    ]
    foreign = [p for p in staged if p != ".plans" and not p.startswith(".plans/")]
    if foreign:
        return {
            "outcome": "refused-foreign-staged",
            "message": msg,
            "paths": foreign,
        }
    moved = _moved_plan_paths(root, slug)
    if not moved:
        return {"outcome": "untracked", "message": msg}
    blocked = _protected_mainline(root)
    if blocked:
        return {"outcome": "refused-protected-branch", "message": msg, "error": blocked}
    paths = [path for _, path in moved]
    # A change already staged (``git mv``'s old path) has nothing left to add.
    unstaged = [path for status, path in moved if status[1] != " "]
    if unstaged:
        add = _git(root, "add", "-A", "--", *unstaged)
        if add.returncode != 0:
            why = (add.stderr or add.stdout).strip() or str(add.returncode)
            return {"outcome": "failed", "message": msg, "error": why}
    commit = _git(root, "commit", "-m", msg, "--", *paths)
    if commit.returncode != 0:
        why = (commit.stderr or commit.stdout).strip() or str(commit.returncode)
        return {"outcome": "failed", "message": msg, "error": f"plans-only commit failed: {why}"}
    sha = _git(root, "rev-parse", "HEAD").stdout.strip()
    return {"outcome": "committed", "message": msg, "sha": sha}


def _record_lane_commit(res: Result, root: str, slug: str, lane: str, why: str) -> None:
    out = commit_lane_move(root, slug, lane, why)
    res.data["lane_commit"] = out
    outcome = out["outcome"]
    if outcome == "committed":
        return
    if outcome == "untracked":
        res.notes.append("lane move (untracked)")
        return
    detail = f" ({out['error']})" if out.get("error") else ""
    res.notes.append(f"lane move not committed: {outcome}{detail}")


def _worker(params: WorkListParams | WorkClaimParams):
    from types import SimpleNamespace

    from work_once import resolve_worker

    try:
        return resolve_worker(SimpleNamespace(
            effort=params.effort, endpoint=params.endpoint, registry=params.registry,
            model=params.model, tier=params.tier, root=params.root,
        ))
    except SystemExit as exc:
        raise CliError(str(exc) or "registry not found") from exc


def _try_delegate(ctx: Ctx, *, endpoint: str, role: str, registry: str | None, user: str) -> tuple[str, str]:
    if ctx.delegate is None:
        raise NotDelegated("no delegate hook on this transport")
    if not ctx.mode.interactive and role not in ("critic", "planner"):
        raise NotDelegated("non-interactive run: the calling agent does this step itself")
    return ctx.delegate(endpoint, role, registry, user)


# --- plans ---------------------------------------------------------------------


@_op("plans.list", mutates=False, requires=None)
def op_plans_list(params: PlansListParams, _answers: Answers, _ctx: Ctx) -> Result:
    plans = plans_root(params.root)
    lanes = list(params.lanes) if params.lanes else plan_store.lane_names(plans)
    res = Result("plans", "list")
    res.data["columns"] = ["rel", "lane", "slug", "title"]
    res.data["plans"] = [
        {"rel": r.rel, "lane": r.lane, "slug": r.slug, "title": _title(r)}
        for r in plan_store.list_lanes(plans, lanes)
    ]
    res.data["counts"] = {lane: plan_store.count(plans, lane) for lane in lanes}
    res.notes.extend(plan_store.duplicate_notes(plans))
    return res


@_op("plans.board", mutates=False, requires=None)
def op_plans_board(params: PlansBoardParams, _answers: Answers, ctx: Ctx) -> Result:
    import plan_board

    root = Path(params.root).resolve()
    plans = root / ".plans"
    argv = ["--project", str(root), "--once"]
    if not ctx.mode.interactive or params.as_json:
        if not plans.is_dir():
            res = Result("plans", "board", exit_code=EXIT_NOTHING)
            res.error = f"no .plans/ directory under {root}"
            return res
        payload = plan_board.board_status_payload(plans, root)
        res = Result("plans", "board")
        res.data["board"] = payload
        return res
    raise Passthrough(plan_board.main(argv))


# --- models --------------------------------------------------------------------


def _models_fleet(root: str, registry: str | None):
    from anchor_client import DEFAULT_REGISTRY, Fleet

    path = Path(registry) if registry else DEFAULT_REGISTRY
    return Fleet(path, overlay_root=Path(root), probe_health=False)


@_op("models.list", mutates=False, requires=None)
def op_models_list(params: ModelsListParams, _answers: Answers, _ctx: Ctx) -> Result:
    from anchor_client import RegistryConflict

    res = Result("models", "list")
    try:
        fleet = _models_fleet(params.root, params.registry)
    except RegistryConflict as exc:
        raise CliError(str(exc)) from exc
    res.data["columns"] = ["name", "aliases", "machine", "model", "effort", "tier"]
    res.data["endpoints"] = [
        {
            "name": ep.name,
            "aliases": list(ep.aliases),
            "machine": ep.machine,
            "model": ep.model,
            "effort": ep.effort,
            "tier": ep.tier,
        }
        for ep in fleet.endpoints
    ]
    return res


@_op("models.nick", mutates=True, requires=None)
def op_models_nick(params: ModelsNickParams, _answers: Answers, _ctx: Ctx) -> Result:
    from anchor_client import (
        DEFAULT_REGISTRY,
        RegistryConflict,
        overlay_paths,
        write_endpoint_nick,
    )

    root = Path(params.root)
    overlay = Path(params.overlay) if params.overlay else (
        Path(os.environ.get("ANCHOR_CONFIG_DIR") or (Path.home() / ".config/anchor"))
        / "endpoints.local.yaml"
    )
    shared = Path(params.registry) if params.registry else DEFAULT_REGISTRY
    if overlay.resolve() == Path(shared).resolve():
        raise CliError("refusing to write nicknames into the shared registry")
    others = [p for p in overlay_paths(root) if p.resolve() != overlay.resolve()]
    res = Result("models", "nick")
    try:
        ep = write_endpoint_nick(
            overlay,
            alias=params.alias,
            endpoint=params.endpoint,
            machine=params.machine,
            effort=params.effort,
            registry_path=shared,
            overlays=others,
        )
    except RegistryConflict as exc:
        raise CliError(str(exc)) from exc
    res.data.update(
        overlay=str(overlay),
        name=ep.name,
        aliases=list(ep.aliases),
        machine=ep.machine,
        model=ep.model,
        effort=ep.effort,
    )
    res.notes.append(f"wrote {overlay}")
    return res


# --- work ----------------------------------------------------------------------


@_op("work.list", mutates=False, requires=None)
def op_work_list(params: WorkListParams, _answers: Answers, ctx: Ctx) -> Result:
    from plan_select import inventory

    plans = plans_root(params.root)
    res = Result("work", "list")
    records = inventory(plans, _worker(params), agent_id=ctx.agent_id)
    res.data["columns"] = [
        "rel", "lane", "priority", "value", "preferred", "fit", "deps", "assignee", "owner",
    ]
    res.data["plans"] = [
        {
            "rel": r.rel, "lane": r.lane, "slug": r.slug, "priority": r.priority,
            "value": r.value, "preferred": r.preferred, "fit": r.fit.value,
            "deps": "met" if r.deps_met else "UNMET:" + ",".join(r.deps_unmet),
            "deps_unmet": list(r.deps_unmet),
            "assignee": "ai" if r.agent_assignable else (r.assignee or "human"),
            "owner": r.owner,
        }
        for r in records
    ]
    res.notes.extend(plan_store.duplicate_notes(plans))
    if not records:
        res.exit_code = EXIT_NOTHING
    return res


@_op("work.next", mutates=False, requires=None)
def op_work_next(params: WorkListParams, _answers: Answers, ctx: Ctx) -> Result:
    """Preview a bare claim. Kept out of ``--list``, which never touches the network."""
    res = Result("work", "next")
    res.data["next"] = _preview_next(plans_root(params.root), params, ctx)
    if res.data["next"]["slug"] is None:
        res.exit_code = EXIT_NOTHING
    return res


def _preview_next(plans: Path, params: WorkListParams, ctx: Ctx) -> dict:
    """The plan bare ``anchor work`` (same flags) would claim now; claims nothing.

    Same executor probe, same tier derivation and the same candidate order as
    ``op_work_claim``, so the plan named here is the plan a run takes. With no
    reachable executor the run would stop (exit 4) and the caller claims with
    ``--no-run`` at its own tier: the preview says so and picks for that. A
    ``--no-run`` preview neither probes nor derives a tier, as that claim does.

    ``command`` repeats every flag that changes what the claim does or who holds
    it (``--agent-id``, ``--registry``, ``--root``), so running it verbatim
    claims this plan under the identity a later ``--finish`` uses.
    """
    import argparse

    from work_once import bare_candidates

    check = _probe_executors(params, ctx) if params.run else ExecutorCheck()
    derived = _derived_tier(params, check) if params.run else None
    if derived:
        params = replace(params, tier=derived)
    root = params.root if Path(params.root).resolve() != Path.cwd().resolve() else None
    flags = "".join(
        f" {flag} {shlex.quote(value)}" for flag, value in (
            ("--tier", None if derived else params.tier), ("--model", params.model),
            ("--effort", params.effort), ("--endpoint", params.endpoint),
            ("--registry", params.registry), ("--agent-id", params.agent_id),
            ("--root", root),
        ) if value
    ) + (" --no-fit-check" if params.no_fit_check else "")
    ns = argparse.Namespace(no_fit_check=params.no_fit_check, no_dep_check=False,
                            agent_id=params.agent_id or ctx.agent_id)
    rec = next(bare_candidates(plans, _worker(params), ns), None)
    out: dict = {"worker_tier": params.tier}
    if check.blocker:
        out["cannot_delegate"] = check.blocker
    if rec is None:
        out.update(slug=None, rel=None, command=None)
        return out
    verb = "anchor work --no-run" if check.blocker or not params.run else "anchor work"
    out.update(slug=rec.slug, rel=rec.rel, fit=rec.fit.value,
               command=f"{verb} {rec.slug}{flags}")
    return out


def _derived_tier(params: WorkListParams | WorkClaimParams, check: ExecutorCheck) -> str | None:
    """Fit tier taken from the best reachable executor, as a bare run judges fit.

    Only when the caller named no tier, endpoint or ``--no-fit-check``: with only
    small executors reachable, a mid plan is never claimed.
    """
    if check.blocker or not check.fit_tier:
        return None
    if params.tier or params.endpoint or params.no_fit_check:
        return None
    return check.fit_tier


@_op("work.heartbeat", mutates=True, requires=None)
def op_work_heartbeat(params: WorkSlugParams, _answers: Answers, ctx: Ctx) -> Result:
    plans = plans_root(params.root)
    lease = plan_lease.renew(plans, _one(plans, "in-progress", params.slug).rel, ctx.agent_id)
    res = Result("work", "heartbeat")
    res.data.update(plan=lease.plan_rel, agent_id=ctx.agent_id, expires_at=lease.expires_at)
    return res


@_op("work.finish", mutates=True, requires=None)
def op_work_finish(params: WorkSlugParams, _answers: Answers, ctx: Ctx) -> Result:
    plans = plans_root(params.root)
    rel = _one(plans, "in-progress", params.slug).rel
    lease = plan_lease.active_lease(plans, rel)
    if lease is None or lease.agent_id != ctx.agent_id:
        who = f"held by {lease.agent_id!r}" if lease else "has no active lease"
        raise plan_lease.ClaimError(
            f"{rel} {who}; only its lease holder may finish it"
        )
    plan_path = plans / rel
    git_dir = plan_finish_gate.infer_finish_git_dir(
        Path(params.root), params.slug, ctx.agent_id,
    )
    evidence = plan_finish_gate.check_finish(git_dir, plan_path)
    if not evidence.ok:
        raise plan_lease.ClaimError(
            f"empty-finish refused: {evidence.reason} "
            "(stay in-progress; operator exception in ## Handoff to override)"
        )
    dest = plan_lease.finish_to_review(plans, rel, ctx.agent_id)
    # A plan sent back after review must start its steps over, not resume them.
    step_ledger.clear(git_dir, params.slug)
    ref = plan_store.ref_for_path(plans, dest)
    res = Result("work", "finish")
    res.data.update(plan=ref.rel if ref else str(dest), agent_id=ctx.agent_id)
    finish_slug = ref.slug if ref else params.slug
    finish_title = _title(ref) if ref else finish_slug
    res.need(
        "review",
        NEEDS_OPERATOR,
        next_command(f"anchor review {finish_slug}", f"review {finish_title}"),
    )
    _record_lane_commit(
        res, params.root, ref.slug if ref else rel, "review-needed", "anchor work --finish",
    )
    return res


@_op("work.complete", mutates=True, requires=None)
def op_work_complete(params: WorkSlugParams, _answers: Answers, ctx: Ctx) -> Result:
    """Move in-progress → review-needed without the finish-gate (MCP alias)."""
    plans = plans_root(params.root)
    rel = _one(plans, "in-progress", params.slug).rel
    plan_lease._assert_owner_if_in_progress(plans, rel, ctx.agent_id)
    plan_lease.release(plans, rel, force=True)
    dest_rel, dest_path = plan_lease._move_file(plans, rel, "review-needed")
    res = Result("work", "complete")
    res.data.update(
        action="move_to_review_needed",
        plan_rel=dest_rel,
        path=str(dest_path),
        agent_id=ctx.agent_id,
    )
    res.need(
        "review",
        NEEDS_OPERATOR,
        next_command(f"anchor review {params.slug}", f"review {params.slug}"),
    )
    return res


@_op("work.return", mutates=True, requires=None)
def op_work_return(params: WorkSlugParams, _answers: Answers, ctx: Ctx) -> Result:
    plans = plans_root(params.root)
    rel = _one(plans, "in-progress", params.slug).rel
    dest = plan_lease.return_to_ready(plans, rel, agent_id=ctx.agent_id)
    ref = plan_store.ref_for_path(plans, dest)
    res = Result("work", "return")
    res.data.update(plan=ref.rel if ref else str(dest), agent_id=ctx.agent_id)
    if ref:
        _record_lane_commit(res, params.root, ref.slug, ref.lane, "anchor work --return")
    return res


@dataclass(frozen=True)
class ExecutorCheck:
    """What ``--run`` can reach before it claims: why not (``blocker``), else the
    best fit tier (``small`` … ``frontier``) among the reachable executors."""

    blocker: str | None = None
    fit_tier: str | None = None


def _probe_executors(params: WorkClaimParams, ctx: Ctx) -> ExecutorCheck:
    """Checked before any claim."""
    if params.registry and not Path(params.registry).is_file():
        return ExecutorCheck(blocker=f"registry not found: {params.registry}")
    return ctx.check_executor(params) if ctx.check_executor is not None else ExecutorCheck()


@_op("work.claim", mutates=True, requires=NEEDS_MODEL)
def op_work_claim(params: WorkClaimParams, _answers: Answers, ctx: Ctx) -> Result:
    import argparse

    from plan_select import lane_miss
    from work_once import pick_claim_one

    plans = plans_root(params.root)
    res = Result("work", "claim")
    if params.recover and params.slug:
        dupes = plan_store.duplicate_slugs(plans).get(params.slug.lower())
        if dupes:
            raise CliError(plan_store.duplicate_message(dupes))
        rec = _one(plans, "in-progress", params.slug)
        lease, dest = plan_lease.claim_and_move(
            plans, rec.rel, ctx.agent_id, recover=True,
        )
        res.data.update(
            plan=lease.plan_rel, path=str(dest), agent_id=ctx.agent_id,
        )
        return res
    ns = argparse.Namespace(
        slug=params.slug, path=None, no_fit_check=params.no_fit_check,
        no_dep_check=params.no_dep_check, recover=params.recover,
        allow_assigned=False, agent_id=ctx.agent_id,
        lease_ttl=params.lease_ttl,
    )
    derived_tier: str | None = None
    if params.run and ctx.run_orchestrate is not None:
        check = _probe_executors(params, ctx)
        why = check.blocker
        if why:
            res.exit_code = EXIT_CANNOT_DELEGATE
            res.error = f"cannot delegate: {why}; no plan was claimed"
            res.data["cannot_delegate"] = why
            res.need(
                "execute", NEEDS_HARNESS,
                "no model can run the plan: the calling agent works it itself, "
                "or fix the fleet and run `anchor work` again",
            )
            return res
        derived_tier = _derived_tier(params, check)
        if derived_tier:
            params = replace(params, tier=derived_tier)
            res.data["worker_tier"] = derived_tier
    try:
        dest = pick_claim_one(plans, _worker(params), ns)
    except ValueError as exc:
        raise CliError(str(exc)) from exc
    if dest is None:
        res.exit_code = EXIT_NOTHING
        res.notes.append("nothing claimed (see stderr for why)")
        if derived_tier:
            res.notes.append(
                f"the best executor this machine can reach is {derived_tier}; plans that "
                "need more are left for a stronger endpoint (add one to the registry, "
                "or pass --tier / --no-fit-check)"
            )
        res.notes.extend(plan_store.duplicate_notes(plans))
        miss = lane_miss(plans, params.slug) if params.slug else None
        if miss is not None:
            miss_ref, hint = miss
            res.data.update(rel=miss_ref.rel, lane=miss_ref.lane, hint=hint)
            res.notes.append(f"no matching plan to claim: {hint}")
        return res
    ref = plan_store.ref_for_path(plans, dest)
    rel = ref.rel if ref else str(dest)
    res.data.update(plan=rel, path=str(dest), agent_id=ctx.agent_id)
    if ref:
        _record_lane_commit(res, params.root, ref.slug, "in-progress", "anchor work claim")
    slug = ref.slug if ref else params.slug or rel
    title = _title(ref) if ref else slug
    detail = next_command(
        f"anchor work --finish {slug}",
        f"park {title} in review-needed",
    )
    if params.run:
        if ctx.run_orchestrate is None:
            res.notes.append("execute skipped: no orchestrate hook on this transport")
            res.need("execute", NEEDS_MODEL, detail)
            return res
        from work_once import (
            orchestrate_identity_args,
            orchestrate_worktree_args,
            plan_slug,
            resume_enabled,
            run_orchestrate_with_resume,
        )
        from worktree_for_agent import WorktreeError

        extra = orchestrate_identity_args(params)
        slug = (ref.slug if ref else None) or params.slug or plan_slug(dest)
        try:
            extra = extra + orchestrate_worktree_args(
                params.root, ctx.agent_id, slug
            )
        except WorktreeError as exc:
            res.exit_code = EXIT_ERROR
            res.error = f"{exc}; plan stays in in-progress/"
            res.data["work_produced"] = False
            res.need(
                "execute",
                NEEDS_MODEL,
                next_command(f"anchor work {slug}", f"resume {title} once the worktree problem is fixed"),
            )
            return res
        wt = None
        if "--worktree" in extra:
            i = extra.index("--worktree")
            if i + 1 < len(extra):
                wt = Path(extra[i + 1])
        if params.fresh_steps:
            extra = [*extra, "--fresh-steps"]
        before = _tree_state(wt)
        sink: dict = {}
        with plan_lease.heartbeat(plans, rel, ctx.agent_id, ttl_seconds=params.lease_ttl):
            code = run_orchestrate_with_resume(
                ctx.run_orchestrate,
                dest,
                extra,
                resume=resume_enabled(bool(params.no_resume)),
                payload_sink=sink,
            )
        res.data["orchestrate_exit"] = code
        from commit_prep import PARTIAL_RUN_EXIT, after_partial_run, after_run_success

        # orchestrate keeps its step record under the worktree it ran in: --worktree
        # when given, else the directory it was started from (this process's cwd).
        ledger_root = wt if wt is not None else Path.cwd()

        def park(how: str) -> None:
            _park_for_review(res, params, plans, rel, ctx.agent_id, slug, title, how)
            step_ledger.clear(ledger_root, slug)

        payload = sink.get("payload")
        if code != 0 and _spent_run(payload):
            # The step driver already retried every step across endpoints within
            # its budget: settle the run instead of reporting a CLI failure.
            report = work_report.render_run_report(payload, exit_code=code)
            if not work_report.worth_keeping(payload):
                return _settle_unverified_run(
                    res, params, plans, rel, slug, title, payload, report,
                    wt=wt, before=before,
                )
            res.notes.append(after_partial_run(wt, slug, dest, no_commit=params.no_commit))
            after = _tree_state(wt)
            if wt is None or before is None:
                # No git worktree to commit in: the work is what the steps applied.
                kept = work_report.applied(payload)
                res.data["work_produced"] = kept
            else:
                kept = after is not None and after[0] != before[0]
                res.data["work_produced"] = kept or after != before
            if kept:
                work_report.set_run_report(dest, report)
                res.data["flagged"] = True
                res.notes.append(
                    f"{len(work_report.not_done(payload))} step(s) not done, "
                    f"{len(work_report.unverified(payload))} unverified; "
                    "the Run report in the plan lists them"
                )
                if params.no_finish:
                    res.notes.append("--no-finish: plan stays in in-progress/")
                    res.need("review", NEEDS_OPERATOR, detail)
                else:
                    park("anchor work --run (flagged)")
            else:
                res.exit_code = EXIT_ERROR
                if not res.data["work_produced"]:
                    res.error = "no step's work could be kept; plan stays in in-progress/"
                elif params.no_commit:
                    res.error = (f"--no-commit: the run's work is left uncommitted in {wt}; "
                                 "plan stays in in-progress/")
                else:
                    res.error = ("the run's work did not pass commit-prep and is left "
                                 f"uncommitted in {wt}; plan stays in in-progress/")
                # The step record keeps each endpoint's attempts at this commit, so
                # a plain rerun would find no endpoint left: name the way out.
                res.notes.append(
                    "a plain rerun at this commit gives no endpoint another attempt at "
                    "the failed step: commit a fix first, or pass --fresh-steps"
                )
                res.need(
                    "execute",
                    NEEDS_MODEL,
                    next_command(
                        f"anchor work {slug} --fresh-steps",
                        f"retry {title} with fresh attempts for every step",
                    ),
                )
            # Unverified steps are for the reviewer, not a bug: file one only
            # when a step failed or never ran.
            info = file_run_report(
                plans, plan_rel=res.data.get("plan") or rel, report=report,
                traces=work_report.tracebacks(payload),
            ) if work_report.not_done(payload) else None
            if info:
                res.data["incident_plan"] = info["rel"]
                res.notes.append(f"filed {info['rel']} with the run report")
            return res
        if code != 0:
            res.data["work_produced"] = before is None or _tree_state(wt) != before
            if code == PARTIAL_RUN_EXIT:
                res.notes.append(
                    after_partial_run(wt, slug, dest, no_commit=params.no_commit)
                )
                after = _tree_state(wt)
                if after is not None:
                    step_ledger.mark_head(ledger_root, slug, after[0])
            res.exit_code = EXIT_ERROR
            res.error = f"orchestrate.py exited {code}; plan stays in in-progress/"
            res.need(
                "execute",
                NEEDS_MODEL,
                next_command(f"anchor work {slug}", f"resume {title}"),
            )
            _file_work_incident(
                res, params.root, extra=f"orchestrate_exit={code}",
            )
            return res
        prep = after_run_success(
            wt,
            slug,
            dest,
            no_commit=params.no_commit,
        )
        if not prep.ok:
            res.exit_code = EXIT_ERROR
            res.error = f"commit-prep red: {prep.error}; plan stays in in-progress/"
            res.need(
                "execute",
                NEEDS_MODEL,
                next_command(f"anchor work {slug}", f"resume {title}"),
            )
            _file_work_incident(res, params.root, extra="commit-prep red")
            return res
        if prep.sha:
            res.data["commit"] = prep.sha
        if params.no_finish:
            res.notes.append("--no-finish: plan stays in in-progress/")
            res.need(
                "review",
                NEEDS_OPERATOR,
                next_command(
                    f"anchor work --finish {slug}",
                    f"park {title} in review-needed",
                ),
            )
            return res
        work_report.set_run_report(dest, None)
        park("anchor work --run")
        return res
    res.need("execute", NEEDS_MODEL, detail)
    return res


# A run that ended on one of these stays in progress with a CLI incident, as
# before the step driver: retrying elsewhere cannot fix an out-of-scope edit.
_HARD_STOP_RESULTS = frozenset({"failed-scope", "failed-role", "refused-fit"})


def _settle_unverified_run(
    res: Result, params: WorkClaimParams, plans: Path, rel: str, slug: str, title: str,
    payload: dict, report: str, *, wt: Path | None, before: tuple[str, str] | None,
) -> Result:
    """No step passed its check and at least one failed or never ran.

    Nothing is committed and the plan is not parked: the edits are saved as a
    patch and the worktree goes back to its HEAD, so the next run does not start
    from code that failed its checks. The plan stays in in-progress/.
    """
    failed = len(work_report.not_done(payload))
    res.exit_code = EXIT_ERROR
    res.data["flagged"] = False
    res.error = (f"no step passed its check ({failed} failed or not run); nothing was "
                 "committed and the plan stays in in-progress/")
    if wt is None or before is None:
        # No git worktree: the steps' edits stay where they were applied.
        res.data["work_produced"] = work_report.applied(payload)
    else:
        patch, note = _set_aside_edits(wt, before, slug, no_commit=params.no_commit)
        res.data["work_produced"] = patch is not None or _tree_state(wt) != before
        if patch is not None:
            res.data["set_aside"] = str(patch)
        res.notes.append(note)
    res.notes.append(
        "a plain rerun at this commit gives no endpoint another attempt at "
        "the failed step: commit a fix first, or pass --fresh-steps"
    )
    res.need(
        "execute",
        NEEDS_MODEL,
        next_command(
            f"anchor work {slug} --fresh-steps",
            f"retry {title} with fresh attempts for every step",
        ),
    )
    info = file_run_report(
        plans, plan_rel=rel, report=report, traces=work_report.tracebacks(payload),
    )
    if info:
        res.data["incident_plan"] = info["rel"]
        res.notes.append(f"filed {info['rel']} with the run report")
    return res


def _set_aside_edits(
    wt: Path, before: tuple[str, str], slug: str, *, no_commit: bool,
) -> tuple[Path | None, str]:
    """Save a failed run's edits as a patch and reset the worktree to its HEAD.

    Only when the worktree was clean before the run and committing was allowed;
    otherwise the edits stay in place. ``var/`` (the run's own records, the patch
    itself) is never staged or cleaned.
    """
    if no_commit:
        return None, f"--no-commit: the run's edits are left uncommitted in {wt}"
    if before[1].strip():
        return None, (f"the worktree had changes before the run, so the run's edits "
                      f"are left uncommitted in {wt}")
    after = _tree_state(wt)
    if after is None or after == before:
        return None, "the run left no edits to set aside"
    keep = ":(exclude)var"
    patch = step_ledger.ledger_path(wt, slug).with_suffix(".patch")
    staged = _git(wt, "add", "-A", "--", ".", keep)
    # Bytes: a patch may hold files that are not UTF-8.
    diff = subprocess.run(
        ["git", "-C", str(wt), "diff", "--cached", "--binary", "--", ".", keep],
        capture_output=True, check=False,
    )
    if staged.returncode != 0 or diff.returncode != 0:
        _git(wt, "reset", "-q")
        return None, f"could not save the run's edits; they are left uncommitted in {wt}"
    patch.parent.mkdir(parents=True, exist_ok=True)
    patch.write_bytes(diff.stdout)
    _git(wt, "reset", "-q", "--hard", "HEAD")
    _git(wt, "clean", "-fdq", "-e", "/var/")
    return patch, (f"nothing was committed: the run's edits are saved in {patch} "
                   f"(`git apply` it to inspect) and the worktree is back at "
                   f"{after[0][:12]}")


def _spent_run(payload: dict | None) -> bool:
    """True when the step driver finished the run (retries and budget used) without
    a hard stop — its outcome is a flagged park, not a CLI failure."""
    if not isinstance(payload, dict) or "budget" not in payload:
        return False
    if payload.get("role_violations"):
        return False
    return not any(r.get("status") in _HARD_STOP_RESULTS for r in payload.get("results") or [])


def _park_for_review(
    res: Result, params: WorkClaimParams, plans: Path, rel: str, agent_id: str,
    slug: str, title: str, how: str,
) -> None:
    """Move the claimed plan to review-needed and commit the lane move."""
    try:
        parked = plan_lease.finish_to_review(plans, rel, agent_id)
    except plan_lease.ClaimError as exc:
        res.notes.append(f"auto-finish skipped: {exc}")
        return
    parked_ref = plan_store.ref_for_path(plans, parked)
    res.data["plan"] = parked_ref.rel if parked_ref else str(parked)
    parked_slug = parked_ref.slug if parked_ref else slug
    parked_title = _title(parked_ref) if parked_ref else title
    res.need(
        "review",
        NEEDS_OPERATOR,
        next_command(f"anchor review {parked_slug}", f"review {parked_title}"),
    )
    _record_lane_commit(res, params.root, parked_slug, "review-needed", how)


def _tree_state(wt: Path | None) -> tuple[str, str] | None:
    """(HEAD, status) of a worktree, to tell whether a run produced work; None if unknown."""
    if wt is None:
        return None
    head = _git(wt, "rev-parse", "HEAD")
    status = _git(wt, "status", "--porcelain")
    if head.returncode != 0 or status.returncode != 0:
        return None
    return head.stdout.strip(), status.stdout


# --- review --------------------------------------------------------------------


def _review_package(root: Path, slug: str) -> dict[str, Any]:
    import merge_feature as mf

    branch = f"feature/{slug}"
    pkg: dict[str, Any] = {"slug": slug, "branch": None, "target": None, "head": None,
                           "fast_forward": None, "already_merged": None, "changed": [],
                           "remote_only": []}
    try:
        if branch not in mf.local_branches(root):
            pkg["remote_only"] = _remote_branches(root, branch)
            return pkg
        target = mf.resolve_target(root)
        head = mf.head_sha(root, branch)
        pkg.update(branch=branch, target=target or None, head=head)
        if target:
            base = mf.merge_base(root, target, branch)
            pkg["changed"] = list(mf.changed_files(root, base, head))
            pkg["fast_forward"] = mf.is_ancestor(root, target, branch)
            pkg["already_merged"] = mf.is_ancestor(root, branch, target)
    except (mf.GitError, OSError):
        pass
    return pkg


def _remote_branches(root: Path, branch: str) -> list[str]:
    import subprocess

    p = subprocess.run(
        ["git", "-C", str(root), "for-each-ref", "--format=%(refname:short)",
         f"refs/remotes/*/{branch}"],
        capture_output=True, text=True, check=False,
    )
    return [line for line in p.stdout.splitlines() if line.strip()] if p.returncode == 0 else []


_VERDICT_META_RE = re.compile(
    r"\b(?:do\s+not|don't|does\s+not|didn't)\s+(ACCEPT|REVISE|ESCALATE)\b"
    r"|\bconstraints\s+against\s+(ACCEPT|REVISE|ESCALATE)\b"
    r"|\bagainst\s+(ACCEPT|REVISE|ESCALATE)\b"
    r"|\bnot\s+a\s+(ACCEPT|REVISE|ESCALATE)\b",
    re.IGNORECASE,
)
_VERDICT_LABELED_RE = re.compile(
    r"(?:^|\b)(?:\*{0,2}verdict\*{0,2})\W{0,12}(ACCEPT|REVISE|ESCALATE)\b",
    re.IGNORECASE,
)
_VERDICT_WORD_RE = re.compile(r"\b(ACCEPT|REVISE|ESCALATE)\b", re.IGNORECASE)


def critic_verdict(text: str) -> str:
    """ACCEPT | REVISE | ESCALATE from a critic reply.

    ``## Verdict`` headings are the current verdict. Empty headings are
    skipped so a duplicated ``## Verdict`` / ``## Verdict ACCEPT`` pair
    (Lightning) is ACCEPT. Option lists, ``~~strike~~``, and negation/meta
    mentions (``do not REVISE``, ``against REVISE``) are ignored. A word on
    the heading line wins unless a later labeled ``Verdict:`` line
    contradicts it (then most-cautious of those labels). Otherwise the most
    cautious remaining word in the last non-empty section wins. If every
    verdict heading is empty, UNKNOWN — a prior-round ``verdict: ACCEPT``
    outside those sections is not used. Without a heading, labeled
    ``Verdict:`` lines (then any remaining word) are used the same way.
    """
    rank = {"ESCALATE": 3, "REVISE": 2, "ACCEPT": 1}
    cleaned = re.sub(r"~~[^~]*~~", " ", text)
    cleaned = re.sub(
        r"\bACCEPT(?:\s*\([^)]*\))?\s*\|\s*REVISE(?:\s*\([^)]*\))?\s*\|\s*ESCALATE"
        r"(?:\s*\([^)]*\))?",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )

    def _pick(words: set[str]) -> str:
        if not words:
            return "UNKNOWN"
        return max(words, key=lambda w: rank[w])

    def _strip_meta(blob: str) -> str:
        blob = re.sub(r"`[^`]*`", " ", blob)
        return _VERDICT_META_RE.sub(" ", blob)

    def _words(blob: str) -> set[str]:
        return {w.upper() for w in _VERDICT_WORD_RE.findall(_strip_meta(blob))}

    def _labeled(blob: str) -> set[str]:
        return {m.group(1).upper() for m in _VERDICT_LABELED_RE.finditer(_strip_meta(blob))}

    def _section_verdict(heading: str, body: str) -> set[str]:
        head_words = _words(heading)
        labels = _labeled(body)
        if head_words and labels:
            return head_words | labels
        if head_words:
            return head_words
        if labels:
            return labels
        return _words(heading + "\n" + body)

    heading_re = re.compile(
        r"^##[^\n]*\bverdict\b[^\n]*",
        re.IGNORECASE | re.MULTILINE,
    )
    last_nonempty: set[str] | None = None
    had_heading = False
    matches = list(heading_re.finditer(cleaned))
    for i, m in enumerate(matches):
        had_heading = True
        end = matches[i + 1].start() if i + 1 < len(matches) else len(cleaned)
        nxt_h = re.search(r"^#{2,}\s", cleaned[m.end():end], re.MULTILINE)
        stop = m.end() + nxt_h.start() if nxt_h else end
        heading = cleaned[m.start():m.end()]
        body = cleaned[m.end():stop]
        words = _section_verdict(heading, body)
        if not words and nxt_h:
            next_line = cleaned[stop:].split("\n", 1)[0]
            lone = re.match(
                r"^#{2,}\s*(ACCEPT|REVISE|ESCALATE)\s*$",
                next_line.strip(),
                re.IGNORECASE,
            )
            if lone:
                words = {lone.group(1).upper()}
        if words:
            last_nonempty = words
    if had_heading:
        return _pick(last_nonempty or set())
    labeled = _labeled(cleaned)
    if labeled:
        return _pick(labeled)
    return _pick(_words(cleaned))


def merge_critic_verdicts(first: str, second: str) -> str:
    """More cautious of two words. UNKNOWN never upgrades to ACCEPT."""
    rank = {"ESCALATE": 3, "REVISE": 2, "ACCEPT": 1, "UNKNOWN": 0}
    a, b = (first or "UNKNOWN").upper(), (second or "UNKNOWN").upper()
    if a not in rank:
        a = "UNKNOWN"
    if b not in rank:
        b = "UNKNOWN"
    if a == "UNKNOWN" or b == "UNKNOWN":
        other = b if a == "UNKNOWN" else a
        if other == "ACCEPT" or other == "UNKNOWN":
            return "UNKNOWN"
        return other
    return a if rank[a] >= rank[b] else b


_LIST_GH_TIMEOUT = 5  # seconds per gh call on listing paths


def _promote_hint(
    root: str, *, gh_timeout: float | None = None,
) -> tuple[str, str, int] | None:
    import branch_protection
    import pending_merges

    try:
        promo = pending_merges.promotion_ahead(root)
    except pending_merges.GitError:
        return None
    if promo is None:
        return None
    integ, main, _n = promo
    # A protected mainline takes squash-merged pull requests, which leave
    # integration "ahead" by ancestry forever: identical trees mean promoted.
    if _git_c(Path(root), "diff", "--quiet", main, integ).returncode == 0:
        try:
            timeout = branch_protection.HOST_TIMEOUT if gh_timeout is None else gh_timeout
            if branch_protection.is_protected(root, main, timeout=timeout).protected:
                return None
        except branch_protection.ConfigError:
            pass  # the promote path reports a bad config
    return promo


@_op("review.list", mutates=False, requires=None)
def op_review_list(params: ReviewListParams, _answers: Answers, _ctx: Ctx) -> Result:
    import pending_merges

    plans = plans_root(params.root)
    refs = plan_store.list_lane(plans, "review-needed")
    res = Result("review", "list")
    res.data["columns"] = ["rel", "slug", "title", "held"]
    res.data["plans"] = [
        {"rel": r.rel, "slug": r.slug, "title": _title(r),
         "held": pending_merges.is_held(r.path)}
        for r in refs
    ]
    if refs:
        return res
    # Only a hint on this path: bound the gh wait (promote keeps the full timeout).
    promo = (
        _promote_hint(params.root, gh_timeout=_LIST_GH_TIMEOUT)
        if params.suggest_promote else None
    )
    if promo:
        integ, main, n = promo
        res.exit_code = EXIT_ERROR
        res.error = (
            f"nothing in review-needed/; {integ} is {n} commit(s) ahead of {main}. "
            f"Run `anchor review --promote` to promote {integ} → {main}."
        )
        res.data["promote"] = {
            "integration": integ, "mainline": main, "ahead": n,
        }
        return res
    res.exit_code = EXIT_NOTHING
    return res


def _git_c(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True, check=False,
    )


def ff_mainline(root: Path, integ: str, main: str) -> str:
    """Fast-forward ``refs/heads/<main>`` to ``<integ>``. Returns the new SHA.

    Uses ``merge --ff-only`` when HEAD is already mainline; otherwise
    ``update-ref`` so a feature worktree is not checked out.
    """
    anc = _git_c(root, "merge-base", "--is-ancestor", main, integ)
    if anc.returncode != 0:
        raise CliError(
            f"{integ} is not a fast-forward of {main}; rebase or FF {integ} first"
        )
    sha = _git_c(root, "rev-parse", integ)
    if sha.returncode != 0:
        raise CliError((sha.stderr or sha.stdout or "rev-parse failed").strip())
    head = sha.stdout.strip()
    cur = _git_c(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if cur == main:
        m = _git_c(root, "merge", "--ff-only", integ)
        if m.returncode != 0:
            raise CliError((m.stderr or m.stdout or "merge --ff-only failed").strip())
    else:
        u = _git_c(root, "update-ref", f"refs/heads/{main}", head)
        if u.returncode != 0:
            raise CliError((u.stderr or u.stdout or "update-ref failed").strip())
    return head


def _mainline_guard(root: Path, integ: str, main: str) -> dict[str, Any] | None:
    """When *main* is protected: how it was decided and the pull-request route."""
    import branch_protection

    try:
        prot = branch_protection.is_protected(root, main)
    except branch_protection.ConfigError as exc:
        raise CliError(str(exc)) from exc
    if not prot.protected:
        return None
    return {
        "branch": main,
        "source": prot.source,
        "host_checked": prot.host_checked,
        "note": prot.note,
        "pull_request": branch_protection.pull_request_command(integ, main),
    }


def _promote_via_pull_request(
    params: ReviewPromoteParams, answers: Answers, res: Result,
    integ: str, main: str, n: int, guard: dict[str, Any],
) -> Result:
    """Protected mainline: never move it locally; push integration, name the PR."""
    import branch_protection

    res.notes.append(f"{guard['note']}: promotion goes through a pull request")
    res.data["merged"] = False
    try:
        integ_prot = branch_protection.is_protected(params.root, integ)
    except branch_protection.ConfigError as exc:
        raise CliError(str(exc)) from exc
    if integ_prot.protected:
        res.data["decision"] = "skip"
        res.notes.append(
            f"{integ_prot.note}: not pushed; {main} unchanged. Push {integ} through its own "
            f"route, then open: {guard['pull_request']}"
        )
        return res
    choice = answers.choose(
        "promote-decision",
        f"{main} is protected. Push {integ} ({n} commit(s) ahead) to origin "
        f"and open a pull request into {main}?",
        ("push", "skip"),
    )
    res.data["decision"] = choice
    if choice != "push":
        res.notes.append(f"not pushed; {main} unchanged. Pull request: {guard['pull_request']}")
        return res
    pushed = _git_c(Path(params.root), "push", "origin", f"refs/heads/{integ}:refs/heads/{integ}")
    if pushed.returncode != 0:
        raise CliError(
            f"push of {integ} failed: {(pushed.stderr or pushed.stdout).strip()}; "
            f"{main} unchanged"
        )
    res.data["pushed"] = [integ]
    res.notes.append(
        f"pushed {integ}; {main} unchanged. Open the pull request: {guard['pull_request']}"
    )
    return res


@_op("review.promote", mutates=True, requires=NEEDS_OPERATOR)
def op_review_promote(params: ReviewPromoteParams, answers: Answers, _ctx: Ctx) -> Result:
    """Empty-queue promotion: FF integration → mainline after a TTY promote."""
    res = Result("review", "promote")
    promo = _promote_hint(params.root)
    if not promo:
        res.exit_code = EXIT_NOTHING
        res.error = (
            "nothing to promote: integration is not ahead of mainline "
            "(or this is not a git repo with both branches)"
        )
        return res
    integ, main, n = promo
    res.data["promote"] = {
        "integration": integ, "mainline": main, "ahead": n,
    }
    guard = _mainline_guard(Path(params.root), integ, main)
    if guard:
        res.data["protection"] = guard
        return _promote_via_pull_request(params, answers, res, integ, main, n, guard)
    choice = answers.choose(
        "promote-decision",
        f"Promote {integ} → {main} ({n} commit(s) ahead)?",
        ("promote", "skip"),
    )
    res.data["decision"] = choice
    if choice != "promote":
        res.notes.append("not promoted; branches unchanged")
        return res
    try:
        with repo_lock(Path(params.root)):
            if _promote_hint(params.root) is None:
                res.notes.append("already promoted by another process; branches unchanged")
                return res
            sha = ff_mainline(Path(params.root), integ, main)
    except RepoBusy as exc:
        raise CliError(str(exc)) from exc
    res.data["merged"] = True
    res.data["head"] = sha
    res.notes.append(f"fast-forwarded {main} to {integ} ({sha[:12]})")
    return res


def pick_review_slug(
    plans: Path,
    *,
    skip: Callable[[plan_store.PlanRef], bool] | None = None,
    later: Callable[[plan_store.PlanRef], bool] | None = None,
) -> str | None:
    """Highest-priority review-needed slug (Priority → Value → oldest mtime).

    ``skip`` drops a plan (e.g. claimed by another watcher); ``later`` sorts a
    plan after every other one (e.g. already reviewed at its current head), so
    each queued plan gets its turn.
    """
    from plan_select import parse_priority, parse_value, priority_rank

    refs = [r for r in plan_store.list_lane(plans, "review-needed") if not (skip and skip(r))]
    if not refs:
        return None
    val = {"high": 0, "medium": 1, "low": 2}

    def key(ref):
        text = ref.path.read_text(encoding="utf-8")
        return (
            bool(later and later(ref)),
            priority_rank(parse_priority(text, source=ref.rel)),
            val.get(parse_value(text), 1),
            ref.path.stat().st_mtime,
            ref.path.name,
        )

    return min(refs, key=key).slug


def kebab_slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s[:72] or "draft")


@_op("review.review", mutates=True, requires=NEEDS_OPERATOR)
def op_review(params: ReviewParams, answers: Answers, ctx: Ctx) -> Result:
    plans = plans_root(params.root)
    root = plans.parent
    slug = params.slug or pick_review_slug(plans)
    if not slug:
        raise CliError("nothing in review-needed/")
    ref = _one(plans, "review-needed", slug)
    res = Result("review", "review")
    pkg = _review_package(root, ref.slug)
    res.data.update(plan=ref.rel, title=_title(ref), **pkg)

    if params.no_delegate:
        res.need("critic", NEEDS_MODEL,
                 "AI critic pass over the plan's Done when and the branch diff")
        res.notes.append("critic not delegated: MCP prepare-only")
    else:
        _critic(params, ctx, ref, pkg, root, res)

    _present_critic(ctx, res)
    try:
        return _decide(res, answers, root, plans, ref, pkg, params)
    except NeedsOperator as exc:
        res.exit_code = EXIT_NEEDS_OPERATOR
        res.need(exc.step, NEEDS_OPERATOR, exc.detail)
        return res


def _decide(
    res: Result, answers: Answers, root: Path, plans: Path, ref, pkg,
    params: ReviewParams | None = None,
) -> Result:
    params = params or ReviewParams(root=str(root))
    if params.decision:
        choice = params.decision
    else:
        choice = answers.choose("review-decision", f"Decision for {ref.rel}", REVIEW_CHOICES)
    res.data["decision"] = choice
    res.pending = [p for p in res.pending if p["step"] != "critic"]
    if choice == "skip":
        return res
    if choice == "approve":
        verdict = (res.data.get("critic") or {}).get("verdict")
        if verdict in ("REVISE", "ESCALATE", "UNKNOWN"):
            if params.force_approve:
                sure = "yes"
            elif params.decision:
                raise NeedsOperator(
                    "approve-despite-critic",
                    f"The critic's verdict is {verdict}. Pass --force-approve to merge anyway.",
                )
            else:
                sure = answers.choose(
                    "approve-despite-critic",
                    f"The critic's verdict is {verdict}. Approve despite critic concerns?",
                    ("yes", "no"),
                )
            if sure != "yes":
                res.data["decision"] = "skip"
                res.notes.append("not approved: critic concerns stand; plan left in review-needed/")
                return res
        return _approve(res, root, plans, ref, pkg)
    if choice == "needs-work":
        lane = params.to or answers.choose("needs-work-lane", "Return it as", READY_LANES)
        notes = (params.notes or "").strip() or answers.text("needs-work-notes", "Actionable notes (required)")
        new = _annotate_and_move(plans, ref, "Review notes", notes, lane)
        res.data["moved_to"] = new.rel
        _record_lane_commit(res, str(root), ref.slug, lane, "anchor review needs-work")
        return res
    blocker = (params.notes or "").strip() or answers.text("defer-blocker", "What blocks it (required)")
    new = _annotate_and_move(plans, ref, "Blocked", blocker, "blocked")
    res.data["moved_to"] = new.rel
    _record_lane_commit(res, str(root), ref.slug, "blocked", "anchor review defer")
    return res


CRITIC_DIFF_CHUNK = 8000
CRITIC_VERIFY_CAP = 2000
CRITIC_PRIOR_CAP = 2500
CRITIC_PYTEST_TIMEOUT = 60.0
CRITIC_TRUNC_RETRIES = 2
CRITIC_TRUNC_TAIL = 1500
CRITIC_TRUNC_DONE_CAP = 1500
CRITIC_PLAN_HEAD_FALLBACK = 8000
CRITIC_PLAN_HEADER_CAP = 800
CRITIC_PLAN_GOAL_CAP = 1500
CRITIC_PLAN_CONSTRAINTS_CAP = 2000
CRITIC_PLAN_DONE_CAP = 3500
CRITIC_PLAN_EXCERPT_CAP = 1500


def diff_chunks(diff: str, limit: int = CRITIC_DIFF_CHUNK) -> list[str]:
    """Split a unified diff into bounded pieces, preferring file boundaries.

    A 60k dump plus mythos-core overflows Lightning's completion budget
    (empty body, finish_reason=length). File-sized chunks keep each critic
    call inside a 30B window; a single oversized file is hard-sliced.
    """
    if not diff:
        return [""]
    if len(diff) <= limit:
        return [diff]
    parts = re.split(r"(?m)(?=^diff --git )", diff if diff.endswith("\n") else diff + "\n")
    parts = [p for p in parts if p.strip()]
    chunks: list[str] = []
    buf = ""
    for part in parts:
        if buf and len(buf) + len(part) > limit:
            chunks.append(buf)
            buf = part
        else:
            buf += part
    if buf:
        chunks.append(buf)
    out: list[str] = []
    for chunk in chunks:
        if len(chunk) <= limit:
            out.append(chunk)
            continue
        for i in range(0, len(chunk), limit):
            out.append(chunk[i : i + limit])
    return out or [""]


def critic_changed_stat(root: Path, target: str, head: str) -> str:
    p = subprocess.run(
        ["git", "-C", str(root), "diff", "--stat", f"{target}...{head}"],
        capture_output=True, text=True, check=False,
    )
    return (p.stdout or p.stderr or "").strip() or "(empty)"


def critic_verify_cwd(root: Path, pkg: dict[str, Any]) -> Path:
    """Tree to pytest/docs-sync: ``feature/<slug>`` worktree when it exists."""
    slug = str(pkg.get("slug") or "").strip()
    if not slug:
        return Path(root)
    import plan_finish_gate

    return plan_finish_gate.infer_finish_git_dir(Path(root), slug)


def critic_docs_sync(root: Path, timeout: float = 30.0) -> str:
    script = Path(root) / "scripts" / "check_docs_sync.py"
    if not script.is_file():
        return "check_docs_sync.py: not present in this project (skipped)"
    try:
        p = subprocess.run(
            [sys.executable, str(script)],
            cwd=str(root), capture_output=True, text=True,
            timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"check_docs_sync.py: {exc}"
    body = ((p.stdout or "") + (p.stderr or "")).strip()
    if len(body) > CRITIC_VERIFY_CAP:
        body = body[:CRITIC_VERIFY_CAP] + "\n…"
    return f"check_docs_sync.py exit {p.returncode}\n{body}"


_OPS_TRANSPORT_TEST = "tests/test_anchor_ops_transport.py"


def critic_pytest_paths(
    pkg: dict[str, Any], root: Path | None = None,
) -> list[str]:
    """``tests/*.py`` paths from the review range (posix, no pycache).

    A change to ``scripts/anchor_ops.py`` also schedules the ops transport
    sweep when that test file exists on disk (new ``@_op`` names live there).
    """
    out: list[str] = []
    seen: set[str] = set()
    ops_touched = False
    for rel in pkg.get("changed") or []:
        n = str(rel).replace("\\", "/")
        if n == "scripts/anchor_ops.py":
            ops_touched = True
        if not n.startswith("tests/") or not n.endswith(".py"):
            continue
        if "/__pycache__/" in n or n in seen:
            continue
        seen.add(n)
        out.append(n)
    if ops_touched and _OPS_TRANSPORT_TEST not in seen:
        if root is not None and (Path(root) / _OPS_TRANSPORT_TEST).is_file():
            out.append(_OPS_TRANSPORT_TEST)
    return out


def critic_pytest_touched(
    root: Path, pkg: dict[str, Any], timeout: float = CRITIC_PYTEST_TIMEOUT,
) -> str:
    """Scoped pytest on tests/ files in ``pkg['changed']``.

    Timeout is reported in VERIFICATION; it is not a Done-when REVISE
    (last-slice instruct REVISEs on pytest exit non-zero only).
    """
    paths = critic_pytest_paths(pkg, root)
    if not paths:
        return "pytest skipped (no tests/ in range)"
    listed = ", ".join(paths)
    try:
        p = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=line", *paths],
            cwd=str(root), capture_output=True, text=True,
            timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired:
        return (
            f"pytest TIMEOUT after {int(timeout)}s ({listed}) — evidence "
            "only; do not REVISE solely for TIMEOUT"
        )
    except OSError as exc:
        return f"pytest: {exc}"
    body = ((p.stdout or "") + (p.stderr or "")).strip()
    if len(body) > CRITIC_VERIFY_CAP:
        body = body[:CRITIC_VERIFY_CAP] + "\n…"
    return f"pytest exit {p.returncode} ({listed})\n{body}"


# NVIDIA Build prepended onto a non-empty LAN `found` list (the false-ACCEPT
# fleet-order defect). Append-only `if not found: found.append(fb)` is fine.
_PREPEND_BUILD_RE = re.compile(
    r"found\s*=\s*\[\s*(?:fb|fallback)\s*,\s*\*\s*found\s*\]"
    r"|found\s*=\s*\[\s*(?:fb|fallback)\s*\]\s*\+\s*found"
)


_PICK_ORDER_SKIP_FILES = frozenset({
    "scripts/anchor_ops.py",
    "anchor_ops.py",
})


def _added_product_py_lines(diff: str):
    """Yield ``+`` body lines from non-test ``.py`` product files in a unified diff.

    Skips ``+++`` headers, ``tests/``, and the critic packaging module (its
    regex / prompt strings quote the prepend pattern without introducing it).
    """
    path = ""
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            m = re.search(r" b/(.+)$", line)
            path = m.group(1) if m else ""
            continue
        if line.startswith("+++ "):
            rest = line[4:].strip()
            if rest.startswith("b/"):
                path = rest[2:]
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        norm = path.lstrip("./")
        if not norm.endswith(".py"):
            continue
        if norm.startswith("tests/") or "/tests/" in norm:
            continue
        base = norm.rsplit("/", 1)[-1]
        if norm in _PICK_ORDER_SKIP_FILES or base in _PICK_ORDER_SKIP_FILES:
            continue
        yield line[1:]


def critic_pick_order_note(diff: str) -> str | None:
    """Flag invented executor order: Build prepended while LAN `found` is kept."""
    if not diff:
        return None
    if not any(_PREPEND_BUILD_RE.search(ln) for ln in _added_product_py_lines(diff)):
        return None
    return (
        "PICK-ORDER: DIFF prepends NVIDIA Build onto a non-empty `found` list "
        "(`found = [fb, *found]`). Fleet.pick uses Build only when the LAN "
        "executor list is empty (append). This is a Done-when failure — REVISE."
    )


def critic_verification_block(root: Path, pkg: dict[str, Any], diff: str) -> str:
    """Evidence the review template asks for — missing logs were a false REVISE."""
    parts: list[str] = []
    head, target = pkg.get("head"), pkg.get("target")
    if head and target:
        parts.append(
            "CHANGED FILES (full range, not this chunk):\n"
            + critic_changed_stat(Path(root), str(target), str(head))
        )
    cwd = critic_verify_cwd(Path(root), pkg)
    loc = f"verification cwd: {cwd}"
    if pkg.get("slug") and Path(cwd).resolve() == Path(root).resolve():
        loc += " (no feature worktree)"
    parts.append(loc)
    parts.append(critic_docs_sync(cwd))
    parts.append(critic_pytest_touched(cwd, pkg))
    pick = critic_pick_order_note(diff)
    if pick:
        parts.append(pick)
    return "\n\n".join(parts)


CRITIC_PICK_ORDER = (
    "Pick-order: Fleet.executor_candidates must match Fleet.pick — NVIDIA Build "
    "only when the LAN executor list is empty (append, never prepend). "
    "`found = [fb, *found]` with a non-empty LAN list is a defect; note it in "
    "this slice (last slice: REVISE)."
)


def critic_instruct(
    index: int, total: int, *, last: bool, pick_order: bool = False,
) -> str:
    base = (
        "You are the critic. Review only; do not fix. Judge whether the "
        "Done when items hold. "
    )
    if pick_order:
        base += CRITIC_PICK_ORDER + " "
    if not last:
        return (
            f"{base} This is diff chunk {index}/{total}. List defects in THIS "
            "slice only. Write 'no defects in this slice' if none. Do not emit "
            "a Verdict. Do not mark Done when as failed because other files are "
            "in later slices."
        )
    return (
        f"{base} This is the last diff chunk ({index}/{total}). Emit the full "
        "review template and one ## Verdict for the WHOLE plan, using PLAN + "
        "VERIFICATION + CHANGED FILES + earlier slice notes + this DIFF. "
        "After ## Verdict, the next non-empty line is exactly one word: "
        "ACCEPT or REVISE or ESCALATE. No other text in that section. Put "
        "rationale and TIMEOUT notes under ## Notes. Tests-or-docs-only "
        "slices, a Changed File missing from this DIFF, an earlier slice "
        "saying Partial/Pending, or verification not pasted into DIFF hunks "
        "do not fail Done when. pytest exit non-zero fails Done when. A "
        "pytest TIMEOUT is evidence, not a Done-when failure. docs-sync OK "
        "(or skipped) is not enough to ACCEPT. A PICK-ORDER note in "
        "VERIFICATION fails Done when. Fail Done when only for a concrete "
        "failure with evidence."
    )


_VERDICT_HEADING = re.compile(r"^#{2,3}\s*verdict\b", re.IGNORECASE | re.MULTILINE)


def critic_last_truncated(text: str) -> bool:
    """True for a non-empty last-slice reply that never reached a Verdict.

    Empty bodies are the thinking-off retry's job in ``delegate()``; a reply
    with a ``## Verdict`` heading was not cut off before the verdict, even when
    its word is unparsable.
    """
    if not (text or "").strip():
        return False
    return not _VERDICT_HEADING.search(text) and critic_verdict(text) == "UNKNOWN"


_PLAN_SECTION = re.compile(r"(?m)^##\s+(.+?)\s*$")
_DIFF_PATH = re.compile(r'(?m)^diff --git "?a/(.+?)"? "?b/(.+?)"?\r?$')
# CommonMark fence: up to 3 spaces of indent, then 3+ backticks or tildes.
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
CRITIC_PLAN_CUT = "\n…[truncated]"
# Most diff paths one slice's excerpt matcher considers (bounds the regex size).
CRITIC_PLAN_MAX_PATHS = 200
# Normalized headings that carry the acceptance criteria.
_DONE_HEADINGS = ("done when", "definition of done")
_LOCKFILE = re.compile(
    r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|"
    r"Gemfile\.lock|composer\.lock|uv\.lock)$"
)


def _scan_headings(lines: list[str], not_fence: set[int]) -> tuple[list[tuple[int, str]], int]:
    """Heading marks outside fences, and the line index of a fence left open (or -1).

    A fence closes only on the same character, at least as long as the opener,
    with nothing but whitespace after it. Lines in ``not_fence`` are plain text.
    """
    marks: list[tuple[int, str]] = []
    fence = ""
    opened = -1
    pos = 0
    for i, line in enumerate(lines):
        body = line.rstrip("\r\n")
        f = _FENCE.match(body) if i not in not_fence else None
        if fence:
            if f and f.group(1)[0] == fence[0] and len(f.group(1)) >= len(fence) \
                    and not f.group(2).strip():
                fence = ""
        elif f and not (f.group(1)[0] == "`" and "`" in f.group(2)):
            fence, opened = f.group(1), i
        else:
            m = _PLAN_SECTION.match(body)
            if m:
                marks.append((pos, m.group(1).strip().lower()))
        pos += len(line)
    return marks, (opened if fence else -1)


def _plan_sections(text: str) -> tuple[str, dict[str, str]]:
    """Split plan markdown into (preamble, {lowercased heading: full section}).

    A ``## `` line inside a fenced code block is content, not a heading. A fence
    still open at EOF is treated as plain text (rescanned), so it cannot swallow
    a later real heading such as Done when.
    """
    lines = text.splitlines(keepends=True)
    not_fence: set[int] = set()
    while True:
        marks, open_at = _scan_headings(lines, not_fence)
        if open_at < 0:
            break
        not_fence.add(open_at)
    if not marks:
        return text, {}
    sections: dict[str, str] = {}
    for i, (start, title) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        sections.setdefault(title, text[start:end].rstrip())
    return text[: marks[0][0]], sections


def _capped(section: str, cap: int) -> str:
    return section if len(section) <= cap else section[:cap].rstrip() + CRITIC_PLAN_CUT


def plan_core(text: str) -> str:
    """Header + Goal + Constraints + Done when, for every critic slice.

    Done when is never cut below ``CRITIC_PLAN_DONE_CAP`` and is placed last so a
    long plan cannot push the acceptance criteria out of the prompt. A plan with
    no Done-when heading falls back to its first 8000 chars, so criteria under
    another heading are not silently dropped. Every cut is marked.
    """
    pre, secs = _plan_sections(text)
    done = next((v for k, v in secs.items()
                 if " ".join(k.replace("-", " ").split()).startswith(_DONE_HEADINGS)), "")
    if not done:
        return text[:CRITIC_PLAN_HEAD_FALLBACK]
    cons = next((v for k, v in secs.items() if k.startswith("constraints")), "")
    parts = [_capped(pre.strip(), CRITIC_PLAN_HEADER_CAP),
             _capped(secs.get("goal", ""), CRITIC_PLAN_GOAL_CAP),
             _capped(cons, CRITIC_PLAN_CONSTRAINTS_CAP),
             _capped(done, CRITIC_PLAN_DONE_CAP)]
    return "\n\n".join(p for p in parts if p)


def diff_paths(chunk: str) -> list[str]:
    """Files named in a diff slice (a hard-sliced tail may name none)."""
    seen: list[str] = []
    for m in _DIFF_PATH.finditer(chunk):
        for path in (m.group(2), m.group(1)):
            if path not in seen:
                seen.append(path)
    return seen


def _path_matcher(paths: list[str]) -> re.Pattern[str]:
    """One alternation over the slice's path, basename and directory needles.

    Path needles use ``(?<![\\w.-])…(?![\\w-])``; a basename additionally must not
    follow a ``/`` (so ``docs/__init__.py`` does not name ``scripts/__init__.py``);
    a directory needs a trailing ``/``. Needles are escaped and built once.
    """
    full: set[str] = set()
    bases: set[str] = set()
    dirs: set[str] = set()
    for p in paths[:CRITIC_PLAN_MAX_PATHS]:
        full.add(p)
        bases.add(p.rsplit("/", 1)[-1])
        if "/" in p:
            dirs.add(p.rsplit("/", 1)[0])

    def alt(names: set[str]) -> str:
        return "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))

    parts = [rf"(?<![\w.-])(?:{alt(full)})(?![\w-])",
             rf"(?<![\w./-])(?:{alt(bases)})(?![\w-])"]
    if dirs:
        parts.append(rf"(?<![\w.-])(?:{alt(dirs)})/(?![\w.-])")
    return re.compile("|".join(parts))


def plan_excerpt(text: str, paths: list[str], cap: int = CRITIC_PLAN_EXCERPT_CAP) -> str:
    """Steps, touch-point and context lines that name one of the slice's files.

    A line matches a file by path or basename on a path boundary (``a.py`` does
    not match ``metadata.py``; a basename under another directory does not
    match), or names the file's directory (``scripts/``, which is deliberately
    broad: a bare ``tests/`` line reaches every tests file in the slice). At most
    ``CRITIC_PLAN_MAX_PATHS`` paths are considered. Advisory context only: it
    never replaces ``plan_core`` and may be empty.
    """
    if not paths:
        return ""
    matcher = _path_matcher(paths)
    _pre, secs = _plan_sections(text)
    out: list[str] = []
    for key, body in secs.items():
        if not key.startswith(("steps", "likely touch points", "context read")):
            continue
        for line in body.splitlines()[1:]:
            s = line.rstrip()
            if s.strip() and s not in out and matcher.search(s):
                out.append(s)
    joined = "\n".join(out)
    if len(joined) > cap:
        joined = joined[:cap].rsplit("\n", 1)[0] + CRITIC_PLAN_CUT
    return joined


def plan_block_for_slice(core: str, text: str, chunk: str) -> str:
    excerpt = plan_excerpt(text, diff_paths(chunk))
    if not excerpt:
        return core
    return f"{core}\n\nPLAN LINES THAT NAME FILES IN THIS SLICE:\n{excerpt}"


def collapse_noise_diff(diff: str) -> str:
    """Replace lockfile hunks with a one-line note; the file stays in CHANGED FILES."""
    if not diff or "diff --git" not in diff:
        return diff
    parts = re.split(r"(?m)(?=^diff --git )", diff)
    out: list[str] = []
    for part in parts:
        m = _DIFF_PATH.match(part)
        if m and _LOCKFILE.search(m.group(2)):
            n = part.count("\n")
            out.append(f"diff --git a/{m.group(1)} b/{m.group(2)}\n"
                       f"(lockfile hunks omitted from critic diff: {n} lines)\n")
        else:
            out.append(part)
    return "".join(out)


def build_truncated_verdict_user(plan_body: str, truncated: str) -> str:
    """Succinct re-request; deliberately omits the plan/diff/template envelope."""
    m = re.search(r"^##\s*(?:done[ -]when|definition of done)\b.*?(?=^##\s|\Z)", plan_body, re.S | re.M | re.I)
    done = (m.group(0) if m else "")[:CRITIC_TRUNC_DONE_CAP]
    tail = truncated.strip()[-CRITIC_TRUNC_TAIL:]
    what = "was cut off before the verdict" if tail else "was empty"
    ending = f"\n\nEND OF YOUR TRUNCATED REPLY:\n{tail}" if tail else ""
    return (
        f"Your previous critic reply {what}. Do not "
        "repeat the review. Reply with ONLY:\n\n## Verdict\n<exactly one word: "
        "ACCEPT or REVISE or ESCALATE>\n\nOptionally one line under ## Notes. "
        f"Verdict the WHOLE plan.\n\n{done}{ending}"
    )


def build_critic_user(
    *,
    instruct: str,
    template: str,
    plan_body: str,
    verification: str,
    prior: str,
    chunk: str,
) -> str:
    return (
        f"{instruct}\n\nTEMPLATE:\n{template}\n\nPLAN:\n{plan_body}\n\n"
        f"VERIFICATION:\n{verification}\n{prior}\n\nDIFF:\n{chunk}"
    )


def _retry_empty_slice(
    ctx: Ctx, params: ReviewParams, user: str, first: NotDelegated, res: Result,
    what: str,
) -> tuple[str, str]:
    """Re-ask an empty critic slice with ``user``; give up as not-delegated.

    Each ask is a full ``delegate`` call (thinking on, then off), so one slice can
    cost up to ``CRITIC_TRUNC_RETRIES`` x 2 x ``critic_wall_seconds``; slices and
    passes multiply that. A slice that stays empty after the cap re-raises the
    original error, so an empty body is never an ACCEPT.
    """
    for _ in range(CRITIC_TRUNC_RETRIES):
        try:
            name, out = _try_delegate(
                ctx, endpoint=params.delegate or "auto", role="critic",
                registry=params.registry, user=user,
            )
        except NotDelegated as exc:
            if not exc.empty:
                raise
            continue
        if (out or "").strip():
            res.notes.append(f"critic {what} was empty; recovered by retry ({first})")
            return name, out
    raise first


def _critic(params: ReviewParams, ctx: Ctx, ref, pkg, root: Path, res: Result) -> None:
    text, _err = plan_store.read_text(ref)
    diff = ""
    if pkg.get("head") and pkg.get("target"):
        p = subprocess.run(
            ["git", "-C", str(root), "diff", f"{pkg['target']}...{pkg['head']}"],
            capture_output=True, text=True, check=False,
        )
        diff = p.stdout
    try:
        import anchor_client

        template = anchor_client.load_prompt("anchor/templates/review.md")
    except (ImportError, OSError):
        template = ""
    plan_text = text or ""
    plan_body = plan_core(plan_text)
    diff = collapse_noise_diff(diff)
    verification = critic_verification_block(root, pkg, diff)
    pick_order = critic_pick_order_note(diff) is not None
    chunks = diff_chunks(diff)
    pieces: list[str] = []
    name = params.delegate or "auto"
    passes = max(1, int(getattr(params, "critic_passes", 2) or 2))
    pass_verdicts: list[str] = []
    pass_texts: list[str] = []
    try:
        for _pass in range(passes):
            pieces = []
            for i, chunk in enumerate(chunks, 1):
                last = i == len(chunks)
                prior = ""
                if pieces:
                    joined = "\n---\n".join(pieces[-3:])
                    if len(joined) > CRITIC_PRIOR_CAP:
                        joined = joined[:CRITIC_PRIOR_CAP] + "\n…"
                    prior = (
                        "\n\nEARLIER SLICE NOTES (not a verdict; defects in those "
                        "slices only):\n" + joined
                    )
                user = build_critic_user(
                    instruct=critic_instruct(
                        i, len(chunks), last=last, pick_order=pick_order,
                    ),
                    template=template,
                    plan_body=plan_block_for_slice(plan_body, plan_text, chunk),
                    verification=verification,
                    prior=prior,
                    chunk=chunk,
                )
                try:
                    name, out = _try_delegate(
                        ctx, endpoint=params.delegate or "auto", role="critic",
                        registry=params.registry, user=user,
                    )
                except NotDelegated as exc:
                    if not exc.empty:
                        raise
                    if last:
                        name, out = _retry_empty_slice(
                            ctx, params, build_truncated_verdict_user(plan_body, ""),
                            exc, res, "last slice",
                        )
                    else:
                        name, out = _retry_empty_slice(
                            ctx, params, user, exc, res, "slice",
                        )
                pieces.append(out)
            for _retry in range(CRITIC_TRUNC_RETRIES):
                if not pieces or not critic_last_truncated(pieces[-1]):
                    break
                name, again = _try_delegate(
                    ctx, endpoint=params.delegate or "auto", role="critic",
                    registry=params.registry,
                    user=build_truncated_verdict_user(plan_body, pieces[-1]),
                )
                pieces[-1] = pieces[-1].rstrip() + "\n\n" + again
            last_text = pieces[-1] if pieces else ""
            pass_verdicts.append(critic_verdict(last_text))
            if len(pieces) > 1:
                last_text = "\n\n".join(
                    [f"## Chunk {i}\n{p}" for i, p in enumerate(pieces, 1)]
                )
            pass_texts.append(last_text)
    except NotDelegated as exc:
        res.notes.append(f"critic not delegated: {exc}")
        res.need("critic", NEEDS_MODEL,
                 "AI critic pass over the plan's Done when and the branch diff")
        return
    verdict = pass_verdicts[0] if pass_verdicts else "UNKNOWN"
    for extra in pass_verdicts[1:]:
        verdict = merge_critic_verdicts(verdict, extra)
    if len(pass_verdicts) > 1 and len(set(pass_verdicts)) > 1:
        res.notes.append(
            "critic passes disagreed: " + ", ".join(pass_verdicts)
            + f" → {verdict}"
        )
    out = pass_texts[-1] if pass_texts else ""
    if len(pass_texts) > 1:
        out = "\n\n".join(
            f"## Pass {i}\n{t}" for i, t in enumerate(pass_texts, 1)
        )
    res.data["critic"] = {
        "endpoint": name,
        "verdict": verdict,
        "text": out,
        "chunks": len(chunks),
        "passes": pass_verdicts,
    }


def _present_critic(ctx: Ctx, res: Result) -> None:
    """Print critic text or skip reason before the operator survey.

    Interactive ``anchor review`` asks ``Decision for …`` on stdout. The
    critic used to land on stderr (or only in ``res.notes`` after the
    survey when ``NotDelegated`` skipped ``display``). Same stream, before
    ``answers.choose``.
    """
    if ctx.display is None:
        return
    critic = res.data.get("critic")
    if isinstance(critic, dict):
        name = critic.get("endpoint") or "auto"
        body = critic.get("text") or ""
        ctx.display(f"--- critic ({name}) ---\n{body}\n---")
        return
    skip = [n for n in res.notes if str(n).startswith("critic not delegated")]
    if skip:
        ctx.display("\n".join(skip))


def _approve(res: Result, root: Path, plans: Path, ref, pkg: dict[str, Any]) -> Result:
    if pkg.get("remote_only"):
        res.exit_code = EXIT_NEEDS_OPERATOR
        res.need(
            "local-branch", NEEDS_OPERATOR,
            f"feature/{ref.slug} exists only as {', '.join(pkg['remote_only'])}: "
            f"check it out locally (git switch feature/{ref.slug}) and re-run — "
            "approving now would archive the plan without merging it",
        )
        return res
    not_ff = (
        f"{pkg['branch']} is not a fast-forward of {pkg['target']}: a merge commit "
        f"needs /commit-prep on the merged tree — finish with /review {ref.slug}"
    )
    if pkg["branch"] and not pkg["already_merged"] and not pkg["fast_forward"]:
        res.exit_code = EXIT_NEEDS_OPERATOR
        res.need("merge-commit", NEEDS_HARNESS, not_ff)
        return res
    try:
        with repo_lock(root):
            return _merge_and_archive(res, root, plans, ref, pkg, not_ff)
    except RepoBusy as exc:
        res.exit_code = EXIT_ERROR
        res.error = f"not landed: {exc}"
        return res


def _merge_and_archive(
    res: Result, root: Path, plans: Path, ref, pkg: dict[str, Any], not_ff: str,
) -> Result:
    """Merge (when needed) and move to completed/: one step under the repo lock."""
    import merge_feature as mf

    if plan_store.get(plans, ref.rel) is None:
        res.exit_code = EXIT_NOTHING
        res.notes.append(f"{ref.rel} already left review-needed/ (another process); skipped")
        return res
    if pkg["branch"] and not pkg["already_merged"]:
        verdict, outcome = mf.run(
            root, ref.slug, tuple(pkg["changed"]),
            expect_head=pkg["head"], target=pkg["target"], title=res.data.get("title", ""),
            ff_only=True,
        )
        res.data["merge"] = {"ok": verdict.ok, "reason": verdict.reason,
                             "message": verdict.message, "outcome": outcome}
        if verdict.reason == "not-fast-forward" or outcome == mf.NOT_FAST_FORWARD:
            res.exit_code = EXIT_NEEDS_OPERATOR
            res.need("merge-commit", NEEDS_HARNESS, not_ff)
            return res
        if not verdict.ok or outcome is None:
            res.exit_code = EXIT_ERROR
            res.error = f"merge refused: {verdict.message}"
            return res
    new = plan_store.move(plans, ref.rel, "completed")
    res.data["moved_to"] = new.rel
    _record_lane_commit(res, str(root), ref.slug, "completed", "anchor review approve")
    return res


def _append_section(ref: plan_store.PlanRef, heading: str, body: str) -> None:
    text, err = plan_store.read_text(ref)
    if err is not None or text is None:
        raise CliError(f"cannot read {ref.rel}: {err}")
    ref.path.write_text(text.rstrip("\n") + f"\n\n## {heading}\n{body}\n", encoding="utf-8")


def _annotate_and_move(plans: Path, ref: plan_store.PlanRef, heading: str, body: str,
                       lane: str) -> plan_store.PlanRef:
    """Append ``## heading`` to the plan and move it to ``lane``, or change nothing.

    A decision whose move fails must not leave its notes behind: the plan would
    look decided while it stays put, and a retry would add a second section.
    """
    if plan_store.destination_taken(plans, ref.rel, lane):
        dest = f"{lane}/{ref.name}"
        raise CliError(f"{dest} already exists; compare it with {ref.rel} and remove one, "
                       "then re-run (nothing was changed)")
    original = ref.path.read_bytes()
    _append_section(ref, heading, body)
    try:
        return plan_store.move(plans, ref.rel, lane)
    except plan_store.PlanMoveError as exc:
        ref.path.write_bytes(original)
        raise CliError(f"{exc} (nothing was changed)") from exc


# --- draft ---------------------------------------------------------------------

DRAFT_SKELETON = """# Plan: {title}

- **Value:** medium
- **Priority:** P2
- **Slug:** {slug}
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none

## Goal
{goal}

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | TODO | | | |

## Done when
- TODO
"""

REQUIRED_SECTIONS = ("## Goal", "## Steps", "## Done when")
_PLANNER_RETRY = (
    "The previous reply was not a complete plan file (missing {missing}). "
    "Output ONLY the markdown plan. Include these ATX headings as their own "
    "lines: ## Goal, ## Steps, ## Done when.\n\nPREVIOUS:\n{previous}"
)
_FENCE_RE = re.compile(
    r"```(?:markdown|md)?[ \t]*\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)
_ATX_REQUIRED: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("## Goal", re.compile(r"(?m)^#{2,6}[ \t]+Goal[ \t]*$", re.IGNORECASE)),
    ("## Steps", re.compile(r"(?m)^#{2,6}[ \t]+Steps[ \t]*$", re.IGNORECASE)),
    ("## Done when", re.compile(r"(?m)^#{2,6}[ \t]+Done[ \t]+when[ \t]*$", re.IGNORECASE)),
)


def _draft_missing_sections(text: str) -> list[str]:
    """ATX headings only (not inline mentions of Goal/Steps/Done when)."""
    return [name for name, rx in _ATX_REQUIRED if not rx.search(text or "")]


def _unwrap_one_plan_fence(text: str) -> str:
    """If a single markdown fence holds the three required ATX headings, use it."""
    raw = (text or "").strip()
    match = _FENCE_RE.search(raw)
    if not match:
        return raw
    inner = match.group(1).strip()
    if not _draft_missing_sections(inner):
        return inner
    return raw


def _rejected_snippet(text: str, *, limit: int = 180) -> str:
    blob = re.sub(r"\s+", " ", (text or "").strip())
    if len(blob) <= limit:
        return blob
    return blob[: limit - 1] + "…"


@_op("draft.list", mutates=False, requires=None)
def op_draft_list(params: DraftListParams, _answers: Answers, _ctx: Ctx) -> Result:
    plans = plans_root(params.root)
    res = Result("draft", "list")
    res.data["columns"] = ["rel", "slug", "title"]
    res.data["plans"] = [
        {"rel": r.rel, "slug": r.slug, "title": _title(r)}
        for r in plan_store.list_lane(plans, "drafts")
    ]
    if not res.data["plans"]:
        res.exit_code = EXIT_NOTHING
    return res


@_op("draft.create", mutates=True, requires=NEEDS_MODEL)
def op_draft_create(params: DraftCreateParams, _answers: Answers, ctx: Ctx) -> Result:
    plans = plans_root(params.root)
    taken = plan_store.find_slug(plans, params.slug, dated=False)
    if taken:
        raise CliError(f"slug {params.slug!r} already used: {', '.join(r.rel for r in taken)}")
    goal = params.goal or "TODO — the outcome, in one paragraph."
    text = DRAFT_SKELETON.format(title=params.title or params.slug, slug=params.slug, goal=goal)
    res = Result("draft", "create")
    prose_step = "write the plan's Goal, Steps and Done when (template: anchor/templates/plan.md)"

    if params.delegate:
        text = _delegated_draft(params, ctx, text, res) or text
    else:
        res.need("plan-prose", NEEDS_MODEL, prose_step)

    ref = plan_store.create(plans, "drafts", params.slug, text, local=params.local)
    res.data.update(plan=ref.rel, path=str(ref.path))
    res.need(
        "promote",
        NEEDS_OPERATOR,
        next_command(
            f"anchor draft --promote {params.slug}",
            f"promote {params.title or params.slug}",
        ),
    )
    return res


_VALUE_RE = re.compile(
    r"^-\s*\*\*Value:\*\*\s*(high|medium|low)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_BUG_RE = re.compile(
    r"\b(fix|fixes|fixed|bug|regression|crash|broken|incorrect|"
    r"security\s+hole|restore|repair)\b",
    re.IGNORECASE,
)
_FEAT_RE = re.compile(
    r"\b(add|adds|adding|support|enable|new\s+capability|introduce)\b",
    re.IGNORECASE,
)


def infer_ready_lane(markdown: str) -> tuple[str, str] | None:
    """Return ``(bugs|features, reason)`` or None if the operator must choose.

    A ``Value:`` header means features even if the title says “fix …”.
    Bug keywords in title/Goal/first task apply only when Value is omitted.
    """
    text = markdown or ""
    value = _VALUE_RE.search(text)
    if value:
        return "features", f"Value: {value.group(1).lower()}"
    title = ""
    m = re.search(r"^#\s+(?:Plan:\s*)?(.+)$", text, re.MULTILINE)
    if m:
        title = m.group(1).strip()
    goal = ""
    gm = re.search(r"^##\s+Goal\s*\n+(.+?)(?=\n##\s|\Z)", text, re.MULTILINE | re.DOTALL)
    if gm:
        goal = gm.group(1).strip().split("\n\n", 1)[0]
    first_task = ""
    sm = re.search(r"^\|\s*1\s*\|\s*([^|]+)\|", text, re.MULTILINE)
    if sm:
        first_task = sm.group(1).strip()
    else:
        nm = re.search(r"^\s*1\.\s+(.+)$", text, re.MULTILINE)
        if nm:
            first_task = nm.group(1).strip()
    blob = f"{title}\n{goal}\n{first_task}"
    if _BUG_RE.search(blob):
        return "bugs", "Goal/title: fix"
    if _FEAT_RE.search(blob):
        return "features", "Goal: add"
    return None


def _refuse_bad_change_map(ref, root: Path) -> None:
    """Refuse to promote a plan whose change map is malformed or names missing targets."""
    import plan_changes

    try:
        _, missing = plan_changes.check_change_map(
            ref.path.read_text(encoding="utf-8", errors="replace"), root, ref.rel,
        )
    except plan_changes.ChangeMapError as exc:
        raise CliError(f"change map: {exc}") from exc
    if missing:
        raise CliError("change map targets not found:\n" + "\n".join(missing))


@_op("draft.promote", mutates=True, requires=None)
def op_draft_promote(params: DraftPromoteParams, answers: Answers, _ctx: Ctx) -> Result:
    plans = plans_root(params.root)
    ref = _one(plans, "drafts", params.slug)
    _refuse_bad_change_map(ref, plans.parent)
    if params.to:
        lane, reason = params.to, "--to"
    else:
        inferred = infer_ready_lane(ref.path.read_text(encoding="utf-8"))
        if inferred:
            lane, reason = inferred
        else:
            lane = answers.choose("promote-lane", f"Promote {ref.rel} to", READY_LANES)
            reason = "operator"
    new = plan_store.move(plans, ref.rel, lane)
    res = Result("draft", "promote")
    res.data.update(plan=new.rel, lane=lane, lane_reason=reason)
    _record_lane_commit(res, params.root, ref.slug, lane, "anchor draft --promote")
    res.need(
        "execute",
        NEEDS_MODEL,
        next_command(f"anchor work {new.slug}", f"work {_title(new)}"),
    )
    return res


def _delegated_draft(params: DraftCreateParams, ctx: Ctx, skeleton: str, res: Result) -> str | None:
    try:
        import anchor_client

        template = anchor_client.load_prompt("anchor/templates/plan.md")
    except (ImportError, OSError):
        template = ""
    user = (
        "Write ONE complete plan file following this template. Output only the "
        "markdown. You have not read this project's files, so leave out the "
        "`## Change map` section: never guess a file or symbol for it."
        f"\n\nTEMPLATE:\n{template}\n\nSTARTING POINT:\n{skeleton}"
    )
    try:
        name, out = _try_delegate(ctx, endpoint=params.delegate or "auto", role="planner",
                                  registry=params.registry, user=user)
    except NotDelegated as exc:
        res.notes.append(f"plan prose not delegated: {exc}")
        res.need("plan-prose", NEEDS_MODEL, "write the plan's Goal, Steps and Done when")
        return None
    body = _unwrap_one_plan_fence(out)
    missing = _draft_missing_sections(body)
    if missing:
        retry_user = _PLANNER_RETRY.format(
            missing=", ".join(missing),
            previous=(out or "")[:2000],
        )
        try:
            name, out = _try_delegate(
                ctx, endpoint=params.delegate or "auto", role="planner",
                registry=params.registry, user=retry_user,
            )
        except NotDelegated as exc:
            res.notes.append(f"plan prose not delegated: {exc}")
            res.need("plan-prose", NEEDS_MODEL, "write the plan's Goal, Steps and Done when")
            return None
        body = _unwrap_one_plan_fence(out)
        missing = _draft_missing_sections(body)
    if missing:
        snippet = _rejected_snippet(out)
        note = (
            f"{name} draft rejected (missing {', '.join(missing)}); kept skeleton"
        )
        if snippet:
            note += f" — {snippet}"
        res.notes.append(note)
        res.need("plan-prose", NEEDS_MODEL, "write the plan's Goal, Steps and Done when")
        return None
    res.data["delegated_to"] = name
    return body.strip() + "\n"


# --- fleet-watch ---------------------------------------------------------------


def _fw_scripts():
    import fleet_watch as fw

    return fw, Path(fw.SCRIPTS_DIR)


@_op("fleet-watch.status", mutates=False, requires=None)
def op_fleet_watch_status(params: FleetWatchParams, _answers: Answers, _ctx: Ctx) -> Result:
    import io

    fw, scripts = _fw_scripts()
    buf = io.StringIO()
    with _redirect_stdout(buf):
        code = fw.cmd_status(Path(params.root), scripts)
    res = Result("fleet-watch", "status", exit_code=code)
    res.data["output"] = buf.getvalue()
    return res


@_op("fleet-watch.list", mutates=False, requires=None)
def op_fleet_watch_list(params: FleetWatchParams, _answers: Answers, _ctx: Ctx) -> Result:
    return _fw_list_or_once(params, mode="list")


@_op("fleet-watch.once", mutates=True, requires=NEEDS_HARNESS)
def op_fleet_watch_once(params: FleetWatchParams, _answers: Answers, _ctx: Ctx) -> Result:
    return _fw_list_or_once(params, mode="triage" if params.triage else "once")


def _fw_emit_payload(params: FleetWatchParams):
    fw, scripts = _fw_scripts()
    if not params.workers:
        raise CliError("--emit / --write-dir needs at least one --worker")
    workers = [fw.parse_worker(w) for w in params.workers]
    project = Path(params.root)
    python = params.python or fw.DEFAULT_PYTHON
    files = fw.emit_systemd(
        project, scripts, workers, python=python, load_watcher=params.load_watcher,
    )
    emit = params.emit
    cron: list[str] = []
    if emit in ("cron", "both"):
        cron = fw.emit_cron_lines(
            project, scripts, workers, python=python, load_watcher=params.load_watcher,
        )
    text = fw.format_emit_text(files, cron, emit)
    return fw, files, cron, text


@_op("fleet-watch.emit", mutates=False, requires=NEEDS_HARNESS)
def op_fleet_watch_emit(params: FleetWatchParams, _answers: Answers, _ctx: Ctx) -> Result:
    _fw, files, cron, text = _fw_emit_payload(params)
    res = Result("fleet-watch", "emit")
    if params.emit in ("systemd", "both"):
        res.data["units"] = [{"name": n, "content": c} for n, c in files]
    if cron:
        res.data["cron"] = cron
    res.data["text"] = text
    return res


@_op("fleet-watch.write", mutates=True, requires=NEEDS_OPERATOR)
def op_fleet_watch_write(params: FleetWatchParams, _answers: Answers, ctx: Ctx) -> Result:
    if not ctx.mode.interactive:
        res = Result("fleet-watch", "write", exit_code=EXIT_NEEDS_OPERATOR)
        res.need(
            "write-dir",
            NEEDS_OPERATOR,
            "writing unit files to --write-dir needs an interactive operator",
        )
        return res
    if not params.write_dir:
        raise CliError("--write-dir needs a directory")
    _fw, files, _cron, _text = _fw_emit_payload(params)
    out = Path(params.write_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, content in files:
        dest = out / name
        dest.write_text(content, encoding="utf-8")
        written.append(str(dest))
    res = Result("fleet-watch", "write")
    res.data["written"] = written
    return res


@_op("fleet-watch.install", mutates=True, requires=NEEDS_OPERATOR)
def op_fleet_watch_install(params: FleetWatchParams, answers: Answers, ctx: Ctx) -> Result:
    if not ctx.mode.interactive:
        res = Result("fleet-watch", "install", exit_code=EXIT_NEEDS_OPERATOR)
        res.need(
            "install-user",
            NEEDS_OPERATOR,
            "writing systemd user units needs an interactive operator ( --yes is not a substitute )",
        )
        return res
    if not params.workers:
        raise CliError("--install-user needs at least one --worker")
    if not params.yes:
        choice = answers.choose(
            "install-user",
            "Write and enable systemd user units for this project?",
            ("yes", "no"),
        )
        if choice != "yes":
            raise CliError("install cancelled")
    fw, scripts = _fw_scripts()
    workers = [fw.parse_worker(w) for w in params.workers]
    python = params.python or fw.DEFAULT_PYTHON
    files = fw.emit_systemd(
        Path(params.root), scripts, workers, python=python,
        load_watcher=params.load_watcher,
    )
    code = fw.install_user_units(files, yes=True)
    res = Result("fleet-watch", "install", exit_code=code)
    res.data["units"] = [n for n, _ in files]
    return res


def _fw_list_or_once(params: FleetWatchParams, *, mode: str) -> Result:
    import argparse
    import io

    if not params.tier and not params.endpoint:
        raise CliError(f"--{mode} needs --tier or --endpoint")
    fw, scripts = _fw_scripts()
    ns = argparse.Namespace(
        tier=params.tier,
        agent_id=params.agent_id,
        endpoint=params.endpoint,
        model=params.model,
        registry=params.registry,
        run=params.run,
        python=params.python or fw.DEFAULT_PYTHON,
    )
    buf = io.StringIO()
    with _redirect_stdout(buf):
        code = fw.cmd_list_or_once(Path(params.root), scripts, ns, mode=mode)
    res = Result("fleet-watch", mode, exit_code=code)
    res.data["output"] = buf.getvalue()
    return res


def _redirect_stdout(buf):
    import contextlib

    return contextlib.redirect_stdout(buf)


WATCH_MAINLINE = frozenset({"main", "master", "dev", "develop"})


def git_ff_pull(root: Path) -> dict[str, Any]:
    """Fetch + ff-only merge of HEAD's upstream. Never force; skip on refuse."""
    root = Path(root)
    out: dict[str, Any] = {"ok": False, "skipped": None}
    inside = _git_c(root, "rev-parse", "--is-inside-work-tree")
    if inside.returncode != 0 or (inside.stdout or "").strip() != "true":
        out["skipped"] = "not-git"
        return out
    head = (_git_c(root, "rev-parse", "--abbrev-ref", "HEAD").stdout or "").strip()
    if head not in WATCH_MAINLINE:
        out["skipped"] = "not-mainline"
        return out
    dirty: list[str] = []
    for line in (_git_c(root, "status", "--porcelain").stdout or "").splitlines():
        status = line[:2] if len(line) >= 2 else ""
        if status == "??":
            continue
        path = line[3:] if len(line) >= 4 else line.strip()
        if path.startswith(plan_store.PLANS_DIRNAME + "/") or plan_store.layout().is_local(
            Path(path).name
        ):
            continue
        if path:
            dirty.append(path)
    if dirty:
        out["skipped"] = "dirty"
        out["paths"] = dirty
        return out
    try:
        with repo_lock(root):
            return _fetch_ff(root, out)
    except RepoBusy as exc:
        out["skipped"] = "busy"
        out["error"] = str(exc)
        return out


def _fetch_ff(root: Path, out: dict[str, Any]) -> dict[str, Any]:
    fetched = _git_c(root, "fetch")
    if fetched.returncode != 0:
        out["skipped"] = "fetch-failed"
        out["error"] = (fetched.stderr or fetched.stdout or "").strip()
        return out
    up = _git_c(root, "rev-parse", "--abbrev-ref", "@{u}")
    if up.returncode != 0:
        out["skipped"] = "no-upstream"
        return out
    upstream = (up.stdout or "").strip()
    if _git_c(root, "merge-base", "--is-ancestor", "HEAD", upstream).returncode != 0:
        out["skipped"] = "non-ff"
        return out
    merged = _git_c(root, "merge", "--ff-only", upstream)
    if merged.returncode != 0:
        out["skipped"] = "non-ff"
        out["error"] = (merged.stderr or merged.stdout or "").strip()
        return out
    out["ok"] = True
    out["upstream"] = upstream
    out["head"] = (_git_c(root, "rev-parse", "HEAD").stdout or "").strip()
    return out


def _watch_actionable(text: str) -> bool:
    body = re.sub(r"(?im)^#{1,6}\s*verdict\b.*", "", text or "")
    return bool(re.search(r"(?m)^\s*[-*]\s+\S", body))


WATCH_LINE_CAP = 600
# Endpoint errors quote URLs: drop user:password@ and key-like query values.
# Everything from the scheme to the first @ goes, so a slash in the password
# cannot hide the rest of it (over-redacting a path that holds an @ is fine).
_URL_USERINFO_RE = re.compile(r"([A-Za-z][\w+.-]*://)[^\s@]*@")
# Schemeless ``user:token@host`` (no slash allowed in the user part, so the
# ``git@host:org/repo`` form, which has no secret, is left alone).
_BARE_USERINFO_RE = re.compile(r"(?<![\w/:@.-])[\w.+-]+:[^\s@/]+@(?=[\w-]+\.[\w.-])")
_SECRET_QUERY_RE = re.compile(
    r"([?&][\w-]*(?:key|token|secret|password|pwd|sig|auth)[\w-]*=|\bBearer\s+)[^&\s'\")]+",
    re.IGNORECASE,
)


def _redact(text: str) -> str:
    text = _URL_USERINFO_RE.sub(r"\1***@", text)
    text = _BARE_USERINFO_RE.sub("***@", text)
    return _SECRET_QUERY_RE.sub(r"\1***", text)


def _watch_why(payload: dict[str, Any]) -> str:
    """The reason a step did not happen: its error, else what it is waiting for."""
    pending = "; ".join(
        str(p.get("detail") or p.get("step") or "") for p in payload.get("pending") or []
    )
    return str(payload.get("error") or pending or payload.get("reason") or "")


def _watch_status(ctx: Ctx, params: WatchParams, msg: str) -> None:
    """One live log line. stderr unless the caller displays, so stdout JSON parses."""
    if params.quiet:
        return
    # One line per event: git errors span several.
    text = _redact(" ".join(msg.split()))
    line = f"[watch] {text[:WATCH_LINE_CAP]}{'…' if len(text) > WATCH_LINE_CAP else ''}"
    if ctx.display is not None:
        ctx.display(line)
    else:
        print(line, file=sys.stderr, flush=True)


def _watch_banner(ctx: Ctx, params: WatchParams) -> None:
    on = [
        name for name, flag in (
            ("land", params.land), ("promote", params.promote),
            ("release", params.release), ("push", params.push), ("no-run", params.no_run),
        ) if flag
    ]
    mode = "once" if params.once else "loop"
    line = (
        f"start root={Path(params.root).resolve()} mode={mode} "
        f"interval={params.interval}s flags={','.join(on) or 'none'} agent={params.agent_id}"
    )
    if params.endpoint:
        line += f" endpoint={params.endpoint}"
    _watch_status(ctx, params, line)


def _watch_pull_line(pull: dict[str, Any]) -> str:
    if pull.get("ok"):
        return f"pull ok {str(pull.get('head') or '')[:7]}".rstrip()
    return f"pull skipped ({pull.get('skipped') or pull.get('error') or 'failed'})"


def _watch_work_line(work: dict[str, Any]) -> str:
    if work.get("plan"):
        line = f"work {work['plan']} exit={work.get('exit_code')}"
    elif work.get("exit_code") == EXIT_NOTHING:
        line = "work idle (nothing claimed)"
    else:
        line = f"work exit={work.get('exit_code')}"
    if work.get("error"):
        line += f" error: {work['error']}"
    stuck = work.get("stuck") or {}
    if stuck.get("returned_to"):
        line += f"; no work produced, returned to {stuck['returned_to']}"
    elif stuck.get("plan"):
        line += f"; stuck in {stuck['plan']}: {stuck['recover']}"
    return line


def _watch_review_line(review: dict[str, Any]) -> str:
    if review.get("idle"):
        return f"critic idle ({review.get('reason') or 'review-needed/ empty'})"
    if review.get("skipped"):
        return f"critic {review.get('slug')} skipped ({review['skipped']})"
    outcome = review.get("decision") or "none"
    if (review.get("merge") or {}).get("ok"):
        outcome = "landed"
    elif review.get("exit_code"):
        outcome = f"{outcome} not done (exit={review['exit_code']})"
    if review.get("moved_to"):
        outcome += f" → {review['moved_to']}"
    line = f"critic {review.get('slug')} {review.get('verdict') or 'no verdict'}: {outcome}"
    if review.get("cached"):
        line += " (unchanged since last review)"
    why = _watch_why(review)
    return f"{line} ({why})" if why else line


def _reviews_path(root: Path) -> Path:
    """Where watch remembers verdicts: inside the git dir, so never committed."""
    common = _git_c(root, "rev-parse", "--git-common-dir")
    if common.returncode == 0:
        return root / common.stdout.strip() / "anchor-watch-reviews.json"
    return plans_root(str(root)) / ".watch-reviews.json"


def _reviews_load(root: Path) -> dict[str, Any]:
    try:
        data = json.loads(_reviews_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _reviews_save(root: Path, slug: str, entry: dict[str, Any]) -> None:
    path = _reviews_path(root)
    scratch = path.with_name(f"{path.name}.{os.getpid()}")
    try:
        with repo_lock(root):  # another watcher's save must not be lost
            scratch.write_text(json.dumps({**_reviews_load(root), slug: entry}), encoding="utf-8")
            scratch.replace(path)
    except (OSError, RepoBusy):
        pass  # forgetting only costs a repeat review


WATCH_VERDICTS = ("ACCEPT", "REVISE", "ESCALATE")


def _review_key(root: Path, pkg: dict[str, Any], plan: str, rp) -> dict[str, Any] | None:
    """What a remembered verdict covers, or None when it must not be remembered.

    Target and merge base pin the reviewed diff: a newly created or rewound
    target changes them, while new commits on the target do not.
    """
    import merge_feature as mf

    base = None
    if pkg.get("branch"):
        if not pkg.get("head"):
            return None
        if pkg.get("target"):
            try:
                base = mf.merge_base(root, pkg["target"], pkg["branch"])
            except (mf.GitError, OSError):
                return None
    from anchor_client import DEFAULT_REGISTRY, overlay_paths

    # The default registry and local overlays pick the critic as much as --registry.
    registry = Path(rp.registry) if rp.registry else DEFAULT_REGISTRY
    h = hashlib.sha256()
    for path in (registry, *overlay_paths(root)):
        h.update(str(path).encode("utf-8") + b"\0")
        h.update(path.read_bytes() if path.is_file() else b"")
    digest = h.hexdigest()
    return {
        "head": pkg.get("head"), "target": pkg.get("target"), "base": base,
        "plan": hashlib.sha256(plan.encode("utf-8")).hexdigest(),
        "critic": f"{rp.delegate} x{rp.critic_passes}",
        "registry": f"{rp.registry}:{digest}",
    }


def _review_matches(seen: Any, key: dict[str, Any]) -> bool:
    if not isinstance(seen, dict) or seen.get("key") != key:
        return False
    critic = seen.get("critic")
    return isinstance(critic, dict) and critic.get("verdict") in WATCH_VERDICTS


REVIEW_LEASE_TTL = 900  # renewed while the critic runs; a dead watcher's claim lapses


def _watch_review_params(params: WatchParams, slug: str) -> ReviewParams:
    return ReviewParams(
        root=params.root,
        slug=slug,
        delegate=params.delegate or params.endpoint or "auto",
        registry=params.registry,
        critic_passes=max(1, int(params.critic_passes or 2)),
    )


def _watch_reviewed(params: WatchParams, root: Path, ref: plan_store.PlanRef) -> bool:
    """True when the review record already covers this plan at its current head."""
    text, _ = plan_store.read_text(ref)
    key = _review_key(
        root, _review_package(root, ref.slug), text or "", _watch_review_params(params, ref.slug),
    )
    return key is not None and _review_matches(_reviews_load(root).get(ref.slug), key)


def _watch_pick_review(params: WatchParams, ctx: Ctx, plans: Path, root: Path) -> str | None:
    """Highest-priority queued plan no other watcher holds; unreviewed plans first."""
    def claimed(ref: plan_store.PlanRef) -> bool:
        lease = plan_lease.active_lease(plans, ref.rel)
        return lease is not None and lease.agent_id != ctx.agent_id

    return pick_review_slug(
        plans, skip=claimed, later=lambda ref: _watch_reviewed(params, root, ref),
    )


def _watch_review(
    params: WatchParams, ctx: Ctx, answers: Answers, parked: str | None,
) -> dict[str, Any]:
    """Claim one queued plan, critic it and apply the verdict, then free the claim.

    The claim is a machine-local lease on the ``review-needed/`` path, renewed
    while the critic runs: two watchers never review the same plan at once.
    """
    plans = plans_root(params.root)
    root = Path(params.root)
    slug = parked or _watch_pick_review(params, ctx, plans, root)
    if not slug:
        if plan_store.list_lane(plans, "review-needed"):
            return {"idle": True, "reason": "every queued plan is claimed by another watcher"}
        return {"idle": True}
    ref = _one(plans, "review-needed", slug)
    try:
        plan_lease.claim(plans, ref.rel, ctx.agent_id, ttl_seconds=REVIEW_LEASE_TTL)
    except plan_lease.ClaimError as exc:
        return {"slug": slug, "idle": False, "skipped": str(exc)}
    try:
        if plan_store.get(plans, ref.rel) is None:
            return {"slug": slug, "idle": False, "skipped": "already left review-needed/"}
        with plan_lease.heartbeat(
            plans, ref.rel, ctx.agent_id, ttl_seconds=REVIEW_LEASE_TTL, shared=False,
        ):
            return _watch_review_claimed(params, ctx, answers, plans, root, ref)
    finally:
        try:
            plan_lease.release(plans, ref.rel, agent_id=ctx.agent_id, shared=False)
        except plan_lease.ClaimError:
            pass  # the claim lapsed and another watcher holds it now: leave theirs


def _holds_claim(plans: Path, rel: str, agent_id: str) -> bool:
    lease = plan_lease.active_lease(plans, rel)
    return lease is not None and lease.agent_id == agent_id


def _watch_review_claimed(
    params: WatchParams, ctx: Ctx, answers: Answers, plans: Path, root: Path, ref,
) -> dict[str, Any]:
    slug = ref.slug
    pkg = _review_package(root, ref.slug)
    rp = _watch_review_params(params, slug)
    res = Result("watch", "review")
    res.data.update(plan=ref.rel, **pkg)
    text, _ = plan_store.read_text(ref)
    key = _review_key(root, pkg, text or "", rp)
    seen = _reviews_load(root).get(ref.slug)
    cached = key is not None and _review_matches(seen, key)
    if cached:
        res.data["critic"] = seen["critic"]
    else:
        _watch_status(ctx, params, f"critic {ref.slug} starting")
        _critic(rp, ctx, ref, pkg, root, res)
    critic = res.data.get("critic") or {}
    verdict = critic.get("verdict")
    payload: dict[str, Any] = {
        "slug": slug,
        "verdict": verdict,
        "idle": False,
    }
    if cached:
        payload["cached"] = True
    elif key is not None and verdict in WATCH_VERDICTS:
        _reviews_save(root, ref.slug, {
            "key": key, "critic": {"verdict": verdict, "text": str(critic.get("text") or "")},
        })
    skipped = [n for n in res.notes if str(n).startswith("critic not delegated")]
    if skipped:
        payload["reason"] = str(skipped[0])
    if not _holds_claim(plans, ref.rel, ctx.agent_id):
        payload["skipped"] = "review claim lost during the critic; verdict not applied"
        return payload
    if verdict == "REVISE" and _watch_actionable(str(critic.get("text") or "")):
        rp = ReviewParams(
            root=params.root, slug=slug, decision="needs-work",
            notes="critic REVISE (anchor watch auto-return)", to="bugs",
            no_delegate=True,
        )
        decided = _decide(res, answers, root, plans, ref, pkg, rp)
        payload["decision"] = decided.data.get("decision")
        payload["moved_to"] = decided.data.get("moved_to")
        payload["notes"] = decided.notes
        return payload
    if verdict == "ACCEPT" and params.land and work_report.is_flagged(text or ""):
        payload["decision"] = "skip"
        payload["notes"] = [
            "flagged by anchor work (the plan has a Run report with steps not done): "
            "not landed; a person signs it off with anchor review",
        ]
        return payload
    if verdict == "ACCEPT" and params.land:
        rp = ReviewParams(
            root=params.root, slug=slug, decision="approve",
            no_delegate=True, force_approve=False,
        )
        decided = _decide(res, answers, root, plans, ref, pkg, rp)
        payload["decision"] = decided.data.get("decision")
        payload["moved_to"] = decided.data.get("moved_to")
        payload["merge"] = decided.data.get("merge")
        payload["notes"] = decided.notes
        if decided.exit_code:
            payload["exit_code"] = decided.exit_code
            payload["error"] = decided.error
            payload["pending"] = decided.pending
            payload["notes"] = [*decided.notes, f"not landed: {_watch_why(payload)}"]
        return payload
    payload["decision"] = "skip"
    payload["notes"] = [
        "critic only; pass --land to FF-merge ACCEPT",
    ]
    if verdict in ("ESCALATE", "UNKNOWN", None):
        payload["notes"].append("left in review-needed/ (not ACCEPT)")
    return payload


WATCH_ID_SLOTS = 32


def _anchor_state_dir(root: str | Path) -> Path:
    """Per-repository runtime state shared by every worktree (never committed)."""
    return locks_dir(Path(root)) or plans_root(str(root)) / ".locks"


def _watcher_lock(root: str | Path, agent_id: str) -> FileLock:
    return FileLock(_anchor_state_dir(root) / "watchers" / f"{safe_agent_id(agent_id)}.lock")


def _hold_watch_identity(params: WatchParams, ctx: Ctx) -> tuple[WatchParams, Ctx, FileLock]:
    """One agent id per running watcher, held by an OS lock for the process's life.

    No ``--agent-id``: the first free of ``<default>``, ``<default>-2``, … — a
    lone watcher keeps the plain default, so a restart resumes as itself. An
    explicit id held by a live process is refused. A dead process's lock is
    freed by the kernel, so its stale record never blocks a restart.
    """
    explicit = params.agent_id
    names = [explicit] if explicit else [
        ctx.agent_id, *(f"{ctx.agent_id}-{n}" for n in range(2, WATCH_ID_SLOTS + 1)),
    ]
    for name in names:
        lock = _watcher_lock(params.root, name)
        if lock.acquire():
            return replace(params, agent_id=name), replace(ctx, agent_id=name), lock
    if explicit:
        pid = lock.holder_pid()
        raise CliError(
            f"agent id {explicit!r} is in use by a running watcher"
            f"{f' (pid {pid})' if pid else ''}; stop it or pass another --agent-id"
        )
    raise CliError(f"all {WATCH_ID_SLOTS} default watcher ids are in use; pass --agent-id")


def _watcher_dead(root: str | Path, agent_id: str) -> bool:
    """True when ``agent_id`` belonged to a watcher on this machine that is not running."""
    lock = _watcher_lock(root, agent_id)
    return lock.path.is_file() and not lock.is_held_elsewhere()


@_op("watch.tick", mutates=True, requires=NEEDS_MODEL)
def op_watch_tick(params: WatchParams, answers: Answers, ctx: Ctx) -> Result:
    plans_root(params.root)  # refuse a bad root before announcing a start
    once, ctx, identity = _hold_watch_identity(replace(params, once=True), ctx)
    try:
        _watch_banner(ctx, once)
        try:
            return _watch_cycle(once, answers, ctx, "tick 1")
        except Exception as exc:
            _watch_status(ctx, once, f"error: {exc}")
            raise
    finally:
        identity.release()


def _watch_release(
    params: WatchParams, answers: Answers, ctx: Ctx, root: Path, res: Result,
) -> None:
    stuck = watch_release_recover(root, params.push)
    idle = None if stuck else watch_release_idle_reason(root)
    if stuck:
        res.data["release"] = stuck
        if stuck["exit_code"] != EXIT_OK:
            res.exit_code = stuck["exit_code"]
            res.error = res.error or stuck["error"]
        return
    if idle:
        res.data["release"] = {"ok": False, "skipped": idle}
        return
    try:
        refusal = _protected_base_refusal(root, _release_base(root, None))
    except CliError as exc:
        res.data["release"] = {"ok": False, "skipped": "protection-config", "error": str(exc)}
        return
    if refusal:
        res.data["release"] = {"ok": False, "skipped": "base-protected", "note": refusal}
        return
    _watch_status(ctx, params, "release starting")
    ship = op_release_ship(
        ReleaseParams(
            root=params.root, yes=True, push=params.push,
            standing_auth=True, skip_review=True,
        ),
        answers,
        ctx,
    )
    res.data["release"] = {
        "exit_code": ship.exit_code,
        "error": ship.error,
        "tag": (ship.data or {}).get("tag") or (ship.data or {}).get("suggested_tag"),
        "notes": ship.notes,
        "pending": ship.pending,
    }
    if ship.exit_code not in (EXIT_OK,):
        res.exit_code = ship.exit_code
    res.error = res.error or ship.error


def _watch_cycle(params: WatchParams, answers: Answers, ctx: Ctx, label: str) -> Result:
    root = Path(params.root)
    _watch_status(ctx, params, f"{label}: polling (git pull, ready lanes, review-needed/)")
    res = Result("watch", "tick")
    res.data["interval"] = params.interval
    res.notes.append("critic only; pass --land to FF-merge ACCEPT.")
    pull = git_ff_pull(root)
    res.data["pull"] = pull
    _watch_status(ctx, params, _watch_pull_line(pull))
    parked: str | None = None
    work_payload: dict[str, Any]
    if params.no_run:
        work_payload = {"skipped": "no-run"}
        _watch_status(ctx, params, "work skipped (--no-run)")
    else:
        _watch_status(ctx, params, "work: claiming and running the next ready plan")
        claim = WorkClaimParams(
            root=params.root,
            run=True,
            endpoint=params.endpoint,
            registry=params.registry,
        )
        try:
            work_res = op_work_claim(claim, answers, ctx)
        except WATCH_STEP_ERRORS as exc:
            work_res = Result("work", "claim", exit_code=EXIT_ERROR, error=str(exc))
        work_payload = {
            "exit_code": work_res.exit_code,
            "plan": work_res.data.get("plan"),
            "orchestrate_exit": work_res.data.get("orchestrate_exit"),
            "error": work_res.error,
            "notes": work_res.notes,
        }
        if work_res.exit_code == EXIT_ERROR:
            work_payload["stuck"] = _watch_settle_failed(params, ctx, work_res)
        elif work_res.exit_code == EXIT_OK and work_res.data.get("plan"):
            _watch_returns_clear(params.root, str(work_res.data["plan"]))
        rel = str(work_res.data.get("plan") or "")
        lane_name = rel.split("/", 1)
        if len(lane_name) == 2 and lane_name[0] == "review-needed":
            parked = plan_store.layout().slug_of(lane_name[1])
        elif work_res.exit_code == EXIT_OK and work_res.data.get("plan"):
            # still in-progress; critic uses pick_review_slug
            parked = None
    res.data["work"] = work_payload
    code = work_payload.get("orchestrate_exit")
    if isinstance(code, int) and (code < 0 or code == 130):
        res.exit_code = EXIT_ERROR
        res.error = work_payload.get("error") or f"work interrupted (orchestrate exit {code})"
    if not params.no_run:
        _watch_status(ctx, params, _watch_work_line(work_payload))
    try:
        review = _watch_review(params, ctx, answers, parked)
    except WATCH_STEP_ERRORS as exc:
        review = {"idle": False, "slug": parked, "error": str(exc), "exit_code": EXIT_ERROR}
    res.data["review"] = review
    _watch_status(ctx, params, _watch_review_line(review))
    _watch_stranded(params, ctx, res)
    if params.promote:
        try:
            with repo_lock(root):
                res.data["promote"] = _watch_promote(params, ctx, root)
        except RepoBusy as exc:
            res.data["promote"] = {"ok": False, "skipped": "busy", "error": str(exc)}
    if params.promote:
        promo_data = res.data["promote"]
        line = "promote ok"
        if not promo_data.get("ok"):
            why = f": {promo_data['error']}" if promo_data.get("error") else ""
            line = f"promote skipped ({promo_data.get('skipped')}{why})"
        _watch_status(ctx, params, line)
    if params.release:
        _watch_status(ctx, params, "release: checking the last tag and CHANGELOG")
        from pending_merges import GitError

        try:
            with repo_lock(root):
                _watch_release(params, answers, ctx, root, res)
        except RepoBusy as exc:
            res.data["release"] = {"ok": False, "skipped": "busy", "error": str(exc)}
        except (CliError, GitError) as exc:
            res.data["release"] = {"exit_code": EXIT_ERROR, "error": str(exc)}
            res.exit_code = EXIT_ERROR
            res.error = res.error or str(exc)
    if params.release:
        rel = res.data["release"]
        if rel.get("skipped"):
            line = f"release skipped ({rel['skipped']})"
        elif "pushed" in rel:
            line = f"release pushed tag={rel.get('tag')} (retry)"
        elif rel.get("exit_code") == EXIT_OK:
            line = f"release tag={rel.get('tag')}"
        else:
            line = f"release not done (exit={rel.get('exit_code')}) {_watch_why(rel)}"
        _watch_status(ctx, params, line)
    idle_work = (
        params.no_run
        or work_payload.get("skipped") == "no-run"
        or work_payload.get("exit_code") == EXIT_NOTHING
    )
    idle_review = bool(review.get("idle") or review.get("skipped")) or (
        bool(review.get("cached")) and review.get("decision") == "skip"
    )
    if idle_work and idle_review and res.exit_code == EXIT_OK:
        res.exit_code = EXIT_NOTHING
        res.notes.append("idle: no ready plan and nothing in review-needed/")
    return res


def _watch_promote(params: WatchParams, ctx: Ctx, root: Path) -> dict[str, Any]:
    """Promote integration → mainline; checked under the repo lock, so a second
    watcher sees the first one's result and skips."""
    if plan_store.list_lane(plans_root(params.root), "review-needed"):
        return {"ok": False, "skipped": "queue-not-empty"}
    promo = _promote_hint(params.root)
    if not promo:
        return {"ok": False, "skipped": "not-ahead"}
    integ, main, n = promo
    try:
        guard = _mainline_guard(root, integ, main)
    except CliError as exc:
        return {"ok": False, "skipped": "protection-config", "error": str(exc)}
    if guard:
        # Unattended: never push, never move a protected mainline.
        return {
            "ok": False, "skipped": "protected", "integration": integ,
            "mainline": main, "ahead": n, "protection": guard,
            "error": f"{guard['note']}; push {integ} and open: {guard['pull_request']}",
        }
    _watch_status(ctx, params, f"promote {integ} → {main} starting")
    try:
        sha = ff_mainline(root, integ, main)
    except CliError as exc:
        return {"ok": False, "skipped": "non-ff", "error": str(exc)}
    return {"ok": True, "integration": integ, "mainline": main, "ahead": n, "head": sha}


# A collision or a vanished plan ends this step of the tick, never the watcher.
WATCH_STEP_ERRORS = (CliError, plan_lease.ClaimError, plan_store.PlanMoveError, RepoBusy)
WATCH_RETURN_CAP = 2  # times a run that produced nothing goes back to ready


def _watch_returns_path(root: str) -> Path:
    return _anchor_state_dir(root) / "watch-returns.json"


def _watch_returns(root: str) -> dict[str, int]:
    try:
        data = json.loads(_watch_returns_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, int)} if isinstance(data, dict) else {}


def _watch_returns_write(root: str, data: dict[str, int]) -> None:
    path = _watch_returns_path(root)
    scratch = path.with_name(f"{path.name}.{os.getpid()}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        scratch.write_text(json.dumps(data), encoding="utf-8")
        scratch.replace(path)
    except OSError:
        pass  # losing a count only allows one more retry


def _watch_returns_clear(root: str, rel: str) -> None:
    slug = plan_store.layout().slug_of(rel.rsplit("/", 1)[-1])
    data = _watch_returns(root)
    if data.pop(slug, None) is not None:
        _watch_returns_write(root, data)


def _watch_settle_failed(params: WatchParams, ctx: Ctx, work_res: Result) -> dict[str, Any] | None:
    """A failed run never leaves a silently stuck plan.

    No work produced (and fewer than ``WATCH_RETURN_CAP`` returns so far): the
    plan goes back to its ready lane for the next tick. Otherwise it stays in
    ``in-progress/`` under this watcher's lease and the recover command is logged.
    """
    rel = str(work_res.data.get("plan") or "")
    plans = plans_root(params.root)
    ref = plan_store.get(plans, rel) if rel.startswith("in-progress/") else None
    if ref is None:
        return None
    if work_res.data.get("work_produced") is False:
        counts = _watch_returns(params.root)
        if counts.get(ref.slug, 0) < WATCH_RETURN_CAP:
            try:
                dest = plan_lease.return_to_ready(plans, ref.rel, agent_id=ctx.agent_id)
            except plan_lease.ClaimError:
                dest = None
            back = plan_store.ref_for_path(plans, dest) if dest else None
            if back is not None:
                _watch_returns_write(params.root, {**counts, ref.slug: counts.get(ref.slug, 0) + 1})
                commit_lane_move(params.root, back.slug, back.lane, "anchor watch: run produced no work")
                return {"returned_to": back.rel}
    return {
        "plan": ref.rel,
        "recover": f"resume with `anchor work {ref.slug} --agent-id {ctx.agent_id}`",
    }


_STRANDED_LOGGED: set[tuple[str, str, str]] = set()


def _watch_stranded(params: WatchParams, ctx: Ctx, res: Result) -> None:
    """Log (once per process) in-progress plans whose watcher is no longer running."""
    plans = plans_root(params.root)
    found = []
    for ref in plan_store.list_lane(plans, "in-progress"):
        lease = plan_lease.read_lease(plans, ref.rel)
        if lease is None or lease.agent_id == ctx.agent_id:
            continue
        if not _watcher_dead(params.root, lease.agent_id):
            continue
        entry = {
            "plan": ref.rel, "agent_id": lease.agent_id,
            "recover": f"resume with `anchor work {ref.slug} --agent-id {lease.agent_id}`",
        }
        found.append(entry)
        seen = (str(plans), ref.rel, lease.agent_id)
        if seen not in _STRANDED_LOGGED:
            _STRANDED_LOGGED.add(seen)
            _watch_status(
                ctx, params,
                f"stranded {ref.rel}: its watcher {lease.agent_id} is not running; {entry['recover']}",
            )
    if found:
        res.data["stranded"] = found


class _WatchStop(BaseException):
    """Raised by the signal handler to end a wait; never during a tick."""


@_op("watch.loop", mutates=True, requires=NEEDS_MODEL)
def op_watch_loop(params: WatchParams, answers: Answers, ctx: Ctx) -> Result:
    import signal as sig

    import plan_watch

    res = Result("watch", "loop")
    res.data["interval"] = params.interval
    stop = {"signal": "", "waiting": False}

    def _stop(signum: int, _frame: object) -> None:
        stop["signal"] = sig.Signals(signum).name
        if stop["waiting"]:
            stop["waiting"] = False
            raise _WatchStop

    plans = plans_root(params.root)
    params, ctx, identity = _hold_watch_identity(params, ctx)
    _watch_banner(ctx, params)
    prev_int = sig.signal(sig.SIGINT, _stop)
    prev_term = sig.signal(sig.SIGTERM, _stop)
    last: Result | None = None
    n = 0
    try:
        last = _watch_cycle(params, answers, ctx, "tick 1")
        n = 1
        remain = (
            None if params.watch_cycles is None
            else max(0, params.watch_cycles - n)
        )
        if not stop["signal"] and remain != 0:
            watch = plan_watch.open_watch(plans, extra_lanes=("review-needed",))
            waiting = f"waiting for a plan change or the {params.interval}s heartbeat"
            _watch_status(ctx, params, waiting)
            stop["waiting"] = True
            if stop["signal"]:
                raise _WatchStop
            # A signal during a tick lets it finish; one during the wait ends it now.
            for reason in plan_watch.run_loop(
                watch,
                heartbeat_s=float(params.interval),
                cycles=remain,
            ):
                stop["waiting"] = False
                if stop["signal"]:
                    break
                last = _watch_cycle(params, answers, ctx, f"tick {n + 1} ({reason})")
                n += 1
                if params.watch_cycles is not None and n >= params.watch_cycles:
                    break
                if stop["signal"]:
                    break
                _watch_status(ctx, params, waiting)
                stop["waiting"] = True
                if stop["signal"]:
                    break
    except _WatchStop:
        pass
    except Exception as exc:
        _watch_status(ctx, params, f"error: {exc}")
        raise
    finally:
        stop["waiting"] = False
        identity.release()
        why = f" ({stop['signal']})" if stop["signal"] else ""
        _watch_status(ctx, params, f"stop ticks={n}{why}")
        held = params.hold_signals and bool(stop["signal"])
        sig.signal(sig.SIGINT, sig.SIG_IGN if held else prev_int)
        sig.signal(sig.SIGTERM, sig.SIG_IGN if held else prev_term)
    res.data["ticks"] = n
    if last is not None:
        res.data.update(
            pull=last.data.get("pull"),
            work=last.data.get("work"),
            review=last.data.get("review"),
        )
        res.data.update({k: last.data[k] for k in ("promote", "release") if k in last.data})
        res.exit_code = last.exit_code
        res.notes.extend(last.notes)
        res.error = last.error
    return res


_SEMVER_TAG_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def _git_out(root: Path, *args: str) -> str:
    p = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True, check=False,
    )
    if p.returncode != 0:
        raise CliError((p.stderr or p.stdout or "git failed").strip())
    return p.stdout.strip()


def _release_base(root: Path, override: str | None) -> str:
    import pending_merges as pm

    if override:
        return _branch_name(root, override)
    branches = set(pm.local_branches(root))
    return _branch_name(root, (
        pm._first_existing(pm.INTEGRATION_ORDER, branches)
        or pm._first_existing(pm.MAINLINE_ORDER, branches)
        or "HEAD"
    ))


def _checked_out_branch(root: Path) -> str | None:
    p = _git_c(root, "symbolic-ref", "-q", "--short", "HEAD")
    if p.returncode != 0:
        return None  # detached HEAD
    return p.stdout.strip() or None


def _branch_name(root: Path, ref: str) -> str:
    """The local branch *ref* names, however it is spelled, else *ref* as given.

    ``HEAD``, ``heads/main`` and ``refs/heads/main`` all name ``main``, so every
    protection check sees the branch a push or commit would really touch. A tag,
    a SHA, a remote-tracking ref or a detached ``HEAD`` comes back unchanged.
    """
    full = _git_c(root, "rev-parse", "--symbolic-full-name", ref)
    name = full.stdout.strip() if full.returncode == 0 else ""
    if name.startswith("refs/heads/") and "\n" not in name:
        return name.removeprefix("refs/heads/")
    return ref


def _is_local_branch(root: Path, name: str) -> bool:
    return _git_c(root, "show-ref", "--verify", "-q", f"refs/heads/{name}").returncode == 0


def _unreleased_has_bullets(root: Path) -> bool:
    return changelog_layout.has_unreleased(root)


def _head_is_last_semver(root: Path) -> bool:
    last = _last_semver_tag(root)
    if not last:
        return False
    try:
        head = _git_out(root, "rev-parse", "HEAD")
        tagged = _git_out(root, "rev-parse", f"{last}^{{commit}}")
    except CliError:
        return False
    return head == tagged


def _changelog_untracked(root: Path) -> bool:
    if not (root / "CHANGELOG.md").is_file():
        return False
    if _git_c(root, "rev-parse", "--is-inside-work-tree").returncode != 0:
        return False
    return _git_c(root, "ls-files", "--error-unmatch", "--", "CHANGELOG.md").returncode != 0


def watch_release_idle_reason(root: Path) -> str | None:
    """Why ``watch --release`` must not ship, or None when a tag is warranted."""
    if _head_is_last_semver(root):
        return "head-already-tagged"
    if _changelog_untracked(root):
        # A release cannot fold it, so its bullets would tag again after every commit.
        return "changelog-untracked"
    if (root / "CHANGELOG.md").is_symlink():
        return "changelog-symlink"
    if not _unreleased_has_bullets(root):
        return "unreleased-empty"
    if changelog_layout.bad_fragments(root):
        return "changelog-bad-fragment"
    if not (root / "CHANGELOG.md").is_file():
        return "changelog-missing"  # fragments with nothing to fold them into
    if _changelog_has_section(root, _next_release_tag(root)):
        # Folding would fail, so the release would tag without moving its bullets.
        return "changelog-has-next-version"
    base_name = _release_base(root, None)
    if not _is_local_branch(root, base_name):
        return "base-not-a-branch"  # e.g. detached HEAD: a release would refuse
    base = _git_c(root, "rev-parse", "-q", "--verify", base_name)
    if base.returncode == 0 and base.stdout != _git_c(root, "rev-parse", "HEAD").stdout:
        return "head-not-release-base"
    return None


def _next_release_tag(root: Path) -> str:
    """The tag a bare release would suggest (same rule as the release report)."""
    last = _last_semver_tag(root)
    level = "minor" if _changelog_wants_minor(root) else "patch"
    return _bump_tag(last, level, v_prefix=(last or "v0.0.0").startswith("v"))


def _changelog_has_section(root: Path, version: str) -> bool:
    path = root / "CHANGELOG.md"
    if not path.is_file():
        return False
    bare = re.escape(version.lstrip("v"))
    return bool(re.search(rf"^## \[{bare}\]", path.read_text(encoding="utf-8"), re.M))


def _base_protection(root: Path, base: str):
    """``branch_protection.is_protected`` for a release base; a bad config is a CliError."""
    import branch_protection

    try:
        return branch_protection.is_protected(root, base)
    except branch_protection.ConfigError as exc:
        raise CliError(str(exc)) from exc


def _protected_base_refusal(root: Path, base: str) -> str | None:
    """Why a release must not run on *base*, or None when it may.

    The release commit lands on the checked-out branch, so that branch is checked
    too: with ``main`` checked out at ``dev``'s commit, releasing ``dev`` would
    otherwise commit and tag ``main``.
    """
    base = _branch_name(root, base)
    prot = _base_protection(root, base)
    current = _checked_out_branch(root)
    if not prot.protected and current and current != base:
        prot = _base_protection(root, current)
        if prot.protected:
            return (
                f"{prot.note}: the release commit would land on the checked-out "
                f"branch {current}, and a release never commits, tags or pushes a "
                f"protected branch; check out {base} and release from there"
            )
    if not prot.protected:
        return None
    import pending_merges as pm

    integ = pm._first_existing(pm.INTEGRATION_ORDER, set(pm.local_branches(root)))
    where = f"`--base {integ}`" if integ and integ != base else "an integration branch (create `dev`)"
    return (
        f"{prot.note}: a release never commits, tags or pushes a protected branch; "
        f"release from {where} and land it on {base} through a pull request"
    )


def _release_push_refs(root: Path, base: str, tag: str) -> tuple[list[str], str | None]:
    """Refs a release pushes. A protected base is never pushed: only the tag goes.

    Neither is a base that names no local branch (a tag, a SHA, a detached
    ``HEAD``): pushing it would update whatever branch the refspec resolves to.
    """
    base = _branch_name(root, base)
    if not _is_local_branch(root, base):
        return [tag], f"{base} is not a local branch: pushed tag {tag} only"
    prot = _base_protection(root, base)
    if not prot.protected:
        return [base, tag], None
    return [tag], f"{prot.note}: pushed tag {tag} only; {base} itself is never pushed"


def _explicit_refspecs(refs: list[str], tag: str) -> list[str]:
    """Full ``src:dst`` refspecs, so ``remote.origin.push`` cannot redirect a release.

    *refs* is ``_release_push_refs``'s list: branches first, the tag last. The
    split is by position, so a branch that shares the tag's name stays a branch.
    """
    *branches, _tag = refs
    return [f"refs/heads/{b}:refs/heads/{b}" for b in branches] + [f"refs/tags/{tag}:refs/tags/{tag}"]


def _unpushed_release(root: Path) -> dict[str, Any] | None:
    """Report (never push) the latest release when HEAD has moved and origin lacks it."""
    tag = _last_semver_tag(root)
    if not tag:
        return None
    subject = _git_c(root, "log", "-1", "--format=%s", f"{tag}^{{commit}}").stdout.strip()
    # Anchor annotates every release tag `Release <tag>`, Release commit or not.
    note = _git_c(root, "for-each-ref", f"refs/tags/{tag}",
                  "--format=%(contents:subject)").stdout.strip()
    if f"Release {tag}" not in (subject, note):
        return None
    base = _release_base(root, None)
    released = _git_c(root, "rev-parse", f"{tag}^{{commit}}").stdout.strip()
    try:
        protected = _base_protection(root, base).protected
    except CliError:
        protected = True  # never suggest pushing a branch whose rules cannot be read

    def holds(ref: str) -> bool:
        return _git_c(root, "merge-base", "--is-ancestor", released, ref).returncode == 0

    remote = _git_c(root, "ls-remote", "--heads", "--tags", "origin")
    why = remote.stderr.strip() or "origin does not have it"
    if remote.returncode == 0:
        refs = {name: sha for sha, name in (ln.split() for ln in remote.stdout.splitlines())}
        there = refs.get(f"refs/heads/{base}")
        heads = [sha for name, sha in refs.items() if name.startswith("refs/heads/")]
        base_ahead = bool(there) and _git_c(root, "cat-file", "-e", there).returncode != 0
        # Any branch counts: the release may have been cut with another --base.
        # A protected base is never pushed, so the tag alone is the published release.
        if f"refs/tags/{tag}" in refs and (
            protected or base_ahead or any(holds(sha) for sha in heads)
        ):
            return None
    else:
        # Offline: a successful push left a remote-tracking branch holding it.
        known = _git_c(
            root, "for-each-ref", "--contains", released, "refs/remotes/origin",
        )
        if known.stdout.strip():
            return None
    publish = (
        f"git push origin {tag}" if protected
        else f"git push --atomic origin {tag}^{{commit}}:refs/heads/{base} {tag}"
    )
    return {
        "tag": tag, "exit_code": EXIT_ERROR,
        "error": f"tag {tag} is not pushed ({why}) and HEAD has moved past it; "
                 f"publish it yourself: {publish}",
    }


def watch_release_recover(root: Path, push: bool) -> dict[str, Any] | None:
    """Finish or report a ``watch --release`` ship that stopped partway.

    None when HEAD is not a ``Release <tag>`` commit left untagged or unpushed.
    An untagged one is only reported: tagging it here would skip the release
    gates. With ``push``, a tagged one that origin lacks is pushed (never forced).
    """
    try:
        subject = _git_out(root, "log", "-1", "--format=%s")
    except CliError:
        return None
    m = re.fullmatch(r"Release (v?\d+\.\d+\.\d+)", subject)
    if not m:
        return _unpushed_release(root) if push else None
    tag = m.group(1)
    out: dict[str, Any] = {"tag": tag, "exit_code": EXIT_ERROR, "error": None}
    here = _git_c(root, "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}")
    if here.returncode != 0:
        out["error"] = (
            f"HEAD is `Release {tag}` but tag {tag} is missing; fix the cause, then "
            f"run: git tag -a {tag} -m 'Release {tag}'"
        )
        return out
    head = _git_c(root, "rev-parse", "HEAD").stdout.strip()
    if not push:
        return None
    if here.stdout.strip() != head:
        return _unpushed_release(root)
    base = _release_base(root, None)
    remote = _git_c(root, "ls-remote", "origin", f"refs/tags/{tag}", f"refs/heads/{base}")
    if remote.returncode == 0:
        refs = {name: sha for sha, name in (ln.split() for ln in remote.stdout.splitlines())}
        there = refs.get(f"refs/heads/{base}")
        if f"refs/tags/{tag}" in refs and there and _git_c(
            root, "merge-base", "--is-ancestor", head, there,
        ).returncode == 0:
            return None
        if _git_c(root, "rev-parse", "-q", "--verify", base).stdout.strip() != head:
            out["error"] = (
                f"tag {tag} is not pushed and HEAD is not the release base {base}; "
                f"publish it yourself so later commits on {base} stay unpublished"
            )
            return out
        refs_out, protected_note = _release_push_refs(root, base, tag)
        if base not in refs_out and f"refs/tags/{tag}" in refs:
            return None  # protected base: the tag is all a release publishes
        remote = _git_c(root, "push", "--atomic", "origin", *_explicit_refspecs(refs_out, tag))
        if protected_note:
            out["note"] = protected_note
    elif _git_c(root, "for-each-ref", "--contains", head, "refs/remotes/origin").stdout.strip():
        # Offline: a remote-tracking branch holds the release, so the atomic
        # push that sent it also sent the tag.
        return None
    if remote.returncode != 0:
        out["error"] = f"tag {tag} is not pushed: {remote.stderr.strip() or 'git failed'}"
        return out
    out.update(exit_code=EXIT_OK, pushed=refs_out)
    return out


def _last_semver_tag(root: Path) -> str | None:
    p = subprocess.run(
        ["git", "-C", str(root), "tag", "--sort=-v:refname"],
        capture_output=True, text=True, check=False,
    )
    if p.returncode != 0:
        return None
    for line in p.stdout.splitlines():
        if _SEMVER_TAG_RE.match(line.strip()):
            return line.strip()
    return None


def _bump_tag(last: str | None, level: str, *, v_prefix: bool) -> str:
    major = minor = patch = 0
    if last:
        m = _SEMVER_TAG_RE.match(last)
        if m:
            major, minor, patch = (int(x) for x in m.groups())
    if level == "major":
        major, minor, patch = major + 1, 0, 0
    elif level == "minor":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    body = f"{major}.{minor}.{patch}"
    return f"v{body}" if v_prefix else body


def _changelog_wants_minor(root: Path) -> bool:
    return changelog_layout.wants_minor(root)


def _fold_changelog(root: Path, version: str) -> bool:
    return changelog_layout.fold(root, version)


def _bump_pyproject(root: Path, version: str) -> bool:
    path = root / "pyproject.toml"
    if not path.is_file():
        return False
    bare = version.lstrip("v")
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(
        r'(?m)^version\s*=\s*"[^"]+"',
        f'version = "{bare}"',
        text,
        count=1,
    )
    if n != 1:
        return False
    path.write_text(new, encoding="utf-8")
    return True


def _release_report_data(params: ReleaseParams) -> dict[str, Any]:
    import pending_merges as pm

    root = Path(params.root)
    try:
        base = _release_base(root, params.base)
    except pm.GitError as exc:
        raise CliError(str(exc)) from exc
    since = None if params.all_pending else params.since
    try:
        pending = pm.find_pending(root, since_days=since)
    except pm.GitError as exc:
        raise CliError(str(exc)) from exc
    rows = []
    finished_off = []
    for item in pending:
        lane = item.plan_lane
        rows.append({
            "branch": item.branch,
            "target": item.target,
            "ahead": item.ahead,
            "plan_lane": lane,
            "plan_slug": item.plan_slug,
            "completed_plan": item.completed_plan,
        })
        if lane in ("completed", "review-needed") or item.completed_plan:
            finished_off.append(item.branch)
    last = _last_semver_tag(root)
    v_prefix = (last or "v0.0.0").startswith("v")
    level = params.bump or ("minor" if _changelog_wants_minor(root) else "patch")
    suggested = params.tag or _bump_tag(last, level, v_prefix=v_prefix)
    membership: list[str] = []
    try:
        import release_progress as rp

        rels = rp.scan_releases(plan_store.plans_root_for(root))
        for info in list(rels.values())[:8]:
            membership.append(rp.format_line(info))
    except Exception:
        pass
    return {
        "base": base,
        "last_tag": last,
        "suggested_tag": suggested,
        "bump": level,
        "pending": rows,
        "finished_off_base": finished_off,
        "membership": membership,
        "changelog_upgrade": changelog_layout.upgrade_offer(root),
        "columns": ["branch", "target", "ahead", "plan_lane", "plan_slug"],
    }


def _changelog_notes(root: Path, data: dict[str, Any], *, offer: bool) -> list[str]:
    """What a release should say about the changelog layout; changes nothing."""
    notes = [changelog_layout.tool_note(root), data["changelog_upgrade"] if offer else None]
    return [note for note in notes if note]


def _plan_diff_verdict(
    params: ReleaseParams, ctx: Ctx, data: dict[str, Any],
) -> str:
    if params.skip_review or params.no_delegate:
        return "PASS_WITH_NOTES"
    if not ctx.mode.interactive and not params.delegate:
        return "SKIPPED"
    if ctx.delegate is None:
        return "SKIPPED"
    root = Path(params.root)
    last = data.get("last_tag") or ""
    base = data["base"]
    rng = f"{last}..{base}" if last else base
    log = subprocess.run(
        ["git", "-C", str(root), "log", "--oneline", rng],
        capture_output=True, text=True, check=False,
    ).stdout
    stat = subprocess.run(
        ["git", "-C", str(root), "diff", "--stat", rng],
        capture_output=True, text=True, check=False,
    ).stdout
    blob = (log + "\n" + stat)[:8000]
    user = (
        "You are reviewing a release. Do not implement. "
        "Judge commits already on the release base since the last tag. "
        "End with ## Verdict and exactly one of PASS, PASS WITH NOTES, or HOLD.\n\n"
        f"BASE: {base}\nLAST TAG: {last or '(none)'}\n\n{blob}"
    )
    try:
        _name, out = _try_delegate(
            ctx, endpoint=params.delegate or "auto", role="critic",
            registry=params.registry, user=user,
        )
    except NotDelegated:
        return "SKIPPED"
    upper = out.upper()
    if re.search(r"\bHOLD\b", upper):
        return "HOLD"
    if "PASS WITH NOTES" in upper or "PASS_WITH_NOTES" in upper:
        return "PASS_WITH_NOTES"
    if re.search(r"\bPASS\b", upper):
        return "PASS"
    return "PASS_WITH_NOTES"


@_op("release.report", mutates=False, requires=None)
def op_release_report(params: ReleaseParams, _answers: Answers, ctx: Ctx) -> Result:
    data = _release_report_data(params)
    res = Result("release", "report")
    res.data.update(data)
    res.data["plans"] = data["pending"]
    verdict = _plan_diff_verdict(params, ctx, data)
    res.data["review"] = verdict
    if params.skip_review:
        res.notes.append("plan-diff skipped (--skip-review)")
    res.notes += _changelog_notes(
        Path(params.root), data, offer=ctx.mode.interactive or params.dry_run)
    finished = data["finished_off_base"]
    if finished:
        res.exit_code = EXIT_NEEDS_OPERATOR
        res.need(
            "finished-off-base",
            NEEDS_OPERATOR,
            "finished work is not on the release base: " + ", ".join(finished)
            + " — land it with /review or pass --force-omit-finished",
        )
        return res
    if params.dry_run:
        refusal = _protected_base_refusal(Path(params.root), data["base"])
        res.notes.append(
            f"dry-run: a real release would refuse: {refusal}" if refusal
            else f"dry-run: would suggest {data['suggested_tag']} on {data['base']}"
        )
        return res
    res.need(
        "ship",
        NEEDS_OPERATOR,
        next_command(
            f"anchor release --yes --skip-review --tag {data['suggested_tag']}",
            f"tag {data['suggested_tag']} on a TTY (never merges)",
        ),
    )
    res.exit_code = EXIT_NEEDS_OPERATOR
    return res


def _uncommitted_tracked(root: Path) -> list[str]:
    """Tracked paths outside ``.plans/`` with staged or unstaged changes."""
    status = _git_c(root, "status", "--porcelain", "--untracked-files=no", "--no-renames")
    paths = (line[3:] for line in status.stdout.splitlines() if len(line) > 3)
    return [p for p in paths if not p.startswith(plan_store.PLANS_DIRNAME + "/")]


def _has_python_tests(root: Path) -> bool:
    return (root / "pytest.ini").is_file() or any((root / "tests").rglob("*.py"))


def _release_position(root: Path) -> tuple[str, str]:
    """Checked-out branch ref (empty when detached) and HEAD commit."""
    ref = _git_c(root, "symbolic-ref", "-q", "HEAD").stdout.strip()
    return ref, _git_out(root, "rev-parse", "HEAD")


def _commit_release(root: Path, tag: str, res: Result) -> tuple[str | None, str]:
    """Fold the version into its files, test, and commit only those files.

    Returns ``(None, commit to tag)``, or why the release stopped. Any way out
    other than success restores the files.
    """
    from commit_prep import run_tests

    started = _release_position(root)
    files = []
    for name in ("CHANGELOG.md", "pyproject.toml"):
        if (root / name).is_symlink():
            # git tracks the link, not its target: a fold could not be committed or undone.
            res.notes.append(f"{name} is a symlink; left alone")
            continue
        if _git_c(root, "ls-files", "--error-unmatch", "--", name).returncode == 0:
            files.append(root / name)
        elif (root / name).is_file():
            res.notes.append(f"untracked {name} left alone")
    if (root / "CHANGELOG.md").is_symlink() and _unreleased_has_bullets(root):
        return ("CHANGELOG.md is a symlink, which a release cannot fold or restore; "
                "replace it with the file, or fold it by hand"), ""
    fragments = changelog_layout.fragments(root)
    if fragments and root / "CHANGELOG.md" not in files:
        return (f"{changelog_layout.FRAGMENT_DIR}/ has notes to release but there is no "
                "tracked CHANGELOG.md to fold them into; commit one first"), ""
    loose_notes = changelog_layout.untracked_fragments(root)
    if loose_notes:
        res.notes.append("untracked changelog fragment(s) not released: "
                         + ", ".join(p.name for p in loose_notes))
    files += fragments
    before = {path: path.read_bytes() for path in files if path.is_file()}
    written: dict[Path, bytes | None] = {}
    done = False
    stop_on_term = _raise_on_sigterm()
    try:
        if root / "CHANGELOG.md" in before:
            try:
                folded = _fold_changelog(root, tag)
            except changelog_layout.ChangelogError as exc:
                return str(exc), ""
            if not folded and _unreleased_has_bullets(root):
                return (f"CHANGELOG.md was not folded for {tag} (no `## [Unreleased]` "
                        f"heading, or a `## [{tag.lstrip('v')}]` section already exists); "
                        "move its bullets by hand or pick another --tag"), ""
        if root / "pyproject.toml" in before:
            _bump_pyproject(root, tag)
        written = {path: _bytes_or_none(path) for path in before}
        changed = [path.relative_to(root).as_posix()
                   for path in before if written[path] != before[path]]
        if _has_python_tests(root):
            loose = _untracked_outside_plans(root)
            if loose:
                res.notes.append(
                    f"tests ran with {len(loose)} untracked file(s) the release commit "
                    f"does not include: {', '.join(loose[:8])}"
                )
            try:
                ok, log = run_tests(root)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                ok, log = False, str(exc)
            if not ok and log.startswith("pytest exit 5"):
                ok = True  # pytest collected nothing: there are no tests to fail
                res.notes.append("pytest collected no tests; release tests skipped")
            if not ok:
                res.notes.append(log[-2000:])
                first = log.splitlines()[0] if log else "no output"
                return f"release tests failed: {first}", ""
        else:
            res.notes.append("no Python tests found; release tests skipped")
        if _release_position(root) != started:
            return "release stopped: HEAD or branch changed while the tests ran", ""
        if changed:
            commit = _git_c(root, "commit", "-m", f"Release {tag}", "--", *changed)
            if commit.returncode != 0:
                log = (commit.stderr or commit.stdout or "").strip()
                res.notes.append(log[-2000:])
                return f"release commit failed: {log or commit.returncode}", ""
            if _git_c(root, "rev-parse", "HEAD^").stdout.strip() != started[1]:
                done = True  # committed; leave history for the operator
                return "release stopped: another commit landed during the release", ""
        done = True
        return None, _git_out(root, "rev-parse", "HEAD")
    finally:
        stop_on_term()
        if not done:
            for name in _restore_release_files(root, before, written):
                res.notes.append(f"{name} changed during the release and was left as it is; "
                                 "check it before the next release")


def _raise_on_sigterm():
    """Turn SIGTERM into SystemExit so a release's ``finally`` restores its files.

    Returns the function that puts the previous handler back. Off the main
    thread (where handlers cannot be set) it does nothing.
    """
    import signal
    import threading

    if threading.current_thread() is not threading.main_thread():
        return lambda: None

    def stop(signum, _frame):
        raise SystemExit(128 + signum)

    try:
        previous = signal.signal(signal.SIGTERM, stop)
    except (ValueError, OSError):
        return lambda: None
    return lambda: signal.signal(signal.SIGTERM, previous)


def _untracked_outside_plans(root: Path) -> list[str]:
    out = _git_c(root, "ls-files", "--others", "--exclude-standard").stdout.splitlines()
    skip = (plan_store.PLANS_DIRNAME + "/", "var/")
    return [p for p in out if p and not p.startswith(skip)]


def _bytes_or_none(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def _restore_release_files(
    root: Path, before: dict[Path, bytes], written: dict[Path, bytes | None],
) -> list[str]:
    """Undo this release's edits only: skip files someone else has since changed.

    Returns the names left as they are because they changed after the release
    wrote them (by a test, or by hand), so the caller can say so.
    """
    left: list[str] = []
    for path, content in before.items():
        now = _bytes_or_none(path)
        name = path.relative_to(root).as_posix()
        if now == content:
            continue
        if path in written and now != written[path]:
            left.append(name)
            continue
        if _git_c(root, "diff", "--quiet", "HEAD", "--", name).returncode == 0:
            continue  # already committed by someone else
        _git_c(root, "reset", "-q", "--", name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return left


@_op("release.ship", mutates=True, requires=NEEDS_OPERATOR)
def op_release_ship(params: ReleaseParams, _answers: Answers, ctx: Ctx) -> Result:
    res = Result("release", "ship")
    if not ctx.mode.interactive and not params.standing_auth:
        res.exit_code = EXIT_NEEDS_OPERATOR
        res.need(
            "ship",
            NEEDS_OPERATOR,
            "tag and push need an interactive operator (--yes / --push are not substitutes)",
        )
        return res
    data = _release_report_data(params)
    res.data.update(data)
    res.notes += _changelog_notes(Path(params.root), data, offer=ctx.mode.interactive)
    refusal = _protected_base_refusal(Path(params.root), data["base"])
    if refusal:
        res.exit_code = EXIT_ERROR
        res.error = refusal
        return res
    if params.yes and not _is_local_branch(Path(params.root), data["base"]):
        res.exit_code = EXIT_ERROR
        res.error = (
            f"release base {data['base']} is not a local branch: a release commit needs "
            "one; check out the branch to release and pass --base <branch>"
        )
        return res
    finished = data["finished_off_base"]
    if finished and not params.force_omit_finished:
        res.exit_code = EXIT_NEEDS_OPERATOR
        res.need(
            "finished-off-base",
            NEEDS_OPERATOR,
            "finished work is not on the release base: " + ", ".join(finished),
        )
        return res
    verdict = _plan_diff_verdict(params, ctx, data)
    res.data["review"] = verdict
    if verdict == "HOLD" and not params.force_tag:
        res.exit_code = EXIT_NEEDS_OPERATOR
        res.need(
            "hold",
            NEEDS_OPERATOR,
            "plan-diff HOLD blocks the tag; pass --force-tag to override",
        )
        return res
    root = Path(params.root)
    base = data["base"]
    head = _git_out(root, "rev-parse", "HEAD")
    try:
        base_sha = _git_out(root, "rev-parse", base)
    except CliError as exc:
        raise CliError(f"unknown --base {base!r}: {exc}") from exc
    if head != base_sha:
        raise CliError(
            f"HEAD is not the release base {base} (checkout {base} or pass --base)"
        )
    tag = params.tag or data["suggested_tag"]
    if params.yes:
        dirty = _uncommitted_tracked(root)
        if dirty:
            res.exit_code = EXIT_NEEDS_OPERATOR
            res.need(
                "dirty-tree", NEEDS_OPERATOR,
                "commit or revert uncommitted changes before a release: " + ", ".join(dirty[:8]),
            )
            return res
        failure, released = _commit_release(root, tag, res)
        if failure:
            res.exit_code = EXIT_ERROR
            res.error = failure
            return res
        tagged = subprocess.run(
            ["git", "-C", str(root), "tag", "-a", tag, "-m", f"Release {tag}", released],
            capture_output=True, text=True, check=False,
        )
        if tagged.returncode != 0:
            raise CliError(tagged.stderr.strip() or f"git tag {tag} failed")
        res.data["tag"] = tag
    if params.push:
        has = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "-q", "--verify", f"refs/tags/{tag}"],
            capture_output=True, check=False,
        )
        if has.returncode != 0:
            raise CliError(f"no tag {tag} at HEAD; run --yes first")
        if _git_out(root, "rev-parse", f"{tag}^{{commit}}") != _git_out(root, "rev-parse", base):
            raise CliError(
                f"tag {tag} is not the tip of {base}; pushing would publish other commits"
            )
        refs_out, protected_note = _release_push_refs(root, base, tag)
        pushed = subprocess.run(
            ["git", "-C", str(root), "push", "--atomic", "origin", *_explicit_refspecs(refs_out, tag)],
            capture_output=True, text=True, check=False,
        )
        if pushed.returncode != 0:
            raise CliError(pushed.stderr.strip() or "git push failed")
        res.data["pushed"] = refs_out
        if protected_note:
            res.notes.append(protected_note)
    if not params.yes and not params.push:
        res.exit_code = EXIT_NEEDS_OPERATOR
        res.need("ship", NEEDS_OPERATOR, "pass --yes to tag or --push to publish")
    return res

