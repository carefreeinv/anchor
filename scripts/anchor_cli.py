#!/usr/bin/env python3
"""``anchor plans | work | review | draft | fleet-watch | models | release | watch`` — CLI adapter over ``anchor_ops``.

Parser, mode detection, interactive prompting, text rendering, exit-code
mapping. Workflow lives in ``anchor_ops``; this file does not list lanes,
claim plans, or run the merge gate.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import shlex
import sys
import threading
import traceback as traceback_mod
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, TextIO

import plan_lease
import plan_store
from anchor_ops import (
    EXIT_ERROR,
    EXIT_NEEDS_OPERATOR,
    EXIT_NOTHING,
    EXIT_OK,
    READY_LANES,
    SCHEMA_VERSION,
    VERBS,
    CliError,
    Ctx,
    DraftCreateParams,
    DraftListParams,
    DraftPromoteParams,
    ExecutorCheck,
    FleetWatchParams,
    Mode,
    ModelsListParams,
    ModelsNickParams,
    NeedsOperator,
    NotDelegated,
    Passthrough,
    PlansBoardParams,
    PlansListParams,
    ReleaseParams,
    Result,
    ReviewListParams,
    ReviewParams,
    ReviewPromoteParams,
    WatchParams,
    WorkClaimParams,
    WorkListParams,
    WorkSlugParams,
    critic_verdict,
    detect_mode,
    kebab_slug,
    pick_review_slug,
    plans_root,
    run,
)

# Re-exports for tests and ``anchor.py``.
__all__ = [
    "EXIT_ERROR", "EXIT_NEEDS_OPERATOR", "EXIT_NOTHING", "EXIT_OK",
    "Mode", "NeedsOperator", "Prompter", "Result", "SCHEMA_VERSION", "VERBS",
    "critic_verdict", "detect_mode", "is_verb_invocation", "main",
    "rewrite_watch_argv", "scaffold_collision_hint",
]

# Scaffolder-only flags. A verb plus one of these is almost always
# `anchor ./work --platform …`, not a workflow invocation.
_SCAFFOLD_ONLY_FLAGS = frozenset({
    "--platform", "--fleet", "--framework", "--orchestrator",
    "--set-orchestrator", "--set-review-batch", "--show-review-batch",
    "--upgrade", "--update", "--check", "--diff", "--dry-run",
    "--force", "--yes", "-y",
})


def rewrite_watch_argv(argv: list[str]) -> list[str]:
    """``anchor --watch …`` is the ``watch`` verb, not a scaffolder flag."""
    if not argv:
        return argv
    first = argv[0]
    if first == "--watch":
        return ["watch", *argv[1:]]
    if first.startswith("--watch="):
        val = first.split("=", 1)[1]
        extra = [val] if val else []
        return ["watch", *extra, *argv[1:]]
    return argv


def is_verb_invocation(argv: list[str]) -> bool:
    """True when ``argv`` names a verb. A project dir called ``work`` is ``./work``."""
    argv = rewrite_watch_argv(argv)
    return bool(argv) and argv[0] in VERBS


def scaffold_collision_hint(argv: list[str], *, cwd: Path | None = None) -> str | None:
    """One-line hint when a verb parse failed but the operator meant to scaffold."""
    if not argv or argv[0] not in VERBS:
        return None
    verb = argv[0]
    flags = [a.split("=", 1)[0] for a in argv[1:] if a.startswith("-")]
    meant_scaffold = any(f in _SCAFFOLD_ONLY_FLAGS for f in flags)
    if not meant_scaffold:
        root = cwd if cwd is not None else Path.cwd()
        if not (root / verb).is_dir():
            return None
    return f"did you mean `anchor ./{verb} …` to scaffold the directory?"


# --- prompting (the CLI's Answers adapter) -------------------------------------


@dataclass
class Prompter:
    """The only way a verb may ask anything. Headless, it cannot ask at all."""

    mode: Mode
    read: Callable[[str], str] = input

    def choose(self, step: str, question: str, choices: tuple[str, ...]) -> str:
        detail = f"{question} ({' | '.join(choices)})"
        if not self.mode.interactive:
            raise NeedsOperator(step, detail)
        while True:
            try:
                raw = self.read(f"{detail}: ").strip().lower()
            except EOFError as exc:
                raise NeedsOperator(step, detail) from exc
            if raw in choices:
                return raw
            print(f"  answer one of: {', '.join(choices)}", file=sys.stderr)

    def text(self, step: str, question: str) -> str:
        if not self.mode.interactive:
            raise NeedsOperator(step, question)
        try:
            raw = self.read(f"{question}: ").strip()
        except EOFError as exc:
            raise NeedsOperator(step, question) from exc
        if not raw:
            raise NeedsOperator(step, f"{question} (an empty answer is not an answer)")
        return raw


def _default_agent_id() -> str:
    try:
        user = getpass.getuser()
    except (KeyError, OSError):
        user = "user"
    return f"anchor-{user}"


# --- rendering -----------------------------------------------------------------


def _render_text(res: Result, out: TextIO) -> None:
    rows = res.data.get("plans")
    if not isinstance(rows, list):
        rows = res.data.get("endpoints")
    if isinstance(rows, list):
        if not rows:
            print("(none)", file=out)
        cols = res.data.get("columns") or (list(rows[0]) if rows else [])
        if rows:
            print("\t".join(cols), file=out)
            for row in rows:
                print("\t".join(_cell(row.get(c)) for c in cols), file=out)
    text = res.data.get("text")
    skip = {"plans", "endpoints", "columns"}
    if isinstance(text, str) and text:
        print(text, end="" if text.endswith("\n") else "\n", file=out)
        skip |= {"text", "units", "cron"}
    for key, value in res.data.items():
        if key in skip:
            continue
        if key == "next" and isinstance(value, dict):
            # `anchor work --next`: the one plan a bare run would claim.
            line = value.get("command") or "nothing a bare run would claim"
            if value.get("cannot_delegate"):
                line += f" (cannot delegate: {value['cannot_delegate']})"
            print(f"next: {line}", file=out)
            continue
        if isinstance(value, list):
            print(f"{key}:", file=out)
            for item in value:
                print(f"  {item}", file=out)
        else:
            print(f"{key}: {_cell(value)}", file=out)
    for note in res.notes:
        print(note, file=out)
    for p in res.pending:
        detail = p.get("detail") or ""
        if detail.startswith("Run `"):
            print(detail, file=out)
        else:
            print(f"→ needs {p['needs']}: {p['step']} — {detail}", file=out)
    if res.error:
        print(f"error: {res.error}", file=sys.stderr)


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        return ",".join(str(v) for v in value) or "-"
    return str(value)


# --- delegation (injected into Ctx; critic/planner also run headless) ----------


CRITIC_WALL_SECONDS = 900.0


def critic_wall_seconds() -> float:
    """Wall-clock cap for one critic chat; ``ANCHOR_CRITIC_WALL_SECONDS`` overrides."""
    raw = os.environ.get("ANCHOR_CRITIC_WALL_SECONDS", "")
    try:
        val = float(raw)
    except ValueError:
        return CRITIC_WALL_SECONDS
    return val if val > 0 else CRITIC_WALL_SECONDS


def _chat_bounded(ep, msgs, *, wall: float, **kw) -> str:
    """``ep.chat`` that fails closed after ``wall`` seconds instead of hanging.

    The HTTP layer retries each request, so a stalled endpoint can hold a
    review for tens of minutes. The worker is a daemon thread: on timeout it is
    abandoned (it cannot be killed) and the critic is reported not delegated.
    """
    box: dict[str, object] = {}

    def run() -> None:
        try:
            box["text"] = ep.chat(msgs, **kw)
        except BaseException as exc:  # noqa: BLE001 — re-raised on the caller's thread
            box["exc"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(wall)
    if t.is_alive():
        raise NotDelegated(f"{ep.name}: no reply within {wall:g}s (critic wait bound)")
    if "exc" in box:
        raise box["exc"]  # type: ignore[misc]
    return str(box.get("text") or "")


# Reasoning effort asked of the fleet for judgment steps (per-effort priority lists).
JUDGMENT_EFFORT = {"critic": "high", "planner": "high"}


def executor_blocker(
    *,
    registry: str | None,
    endpoint: str | None,
    effort: str | None,
    overlay_root: str | Path | None,
) -> ExecutorCheck:
    """What ``anchor work --run`` can reach right now, checked before any claim.

    Loads the fleet as ``orchestrate.py`` does and asks for healthy executors
    (connect probes of a few seconds each, NVIDIA Build fallback included). No
    executor → ``blocker`` says why; else ``fit_tier`` is the best of them, so a
    fleet of small models is never handed a mid plan.
    """
    try:
        import anchor_client
    except ImportError as exc:
        return ExecutorCheck(blocker=f"running a model needs the {exc.name!r} package")
    from plan_select import FIT_RANK, REGISTRY_TIER_TO_FIT

    reg = Path(registry) if registry else anchor_client.DEFAULT_REGISTRY
    if not reg.is_file():
        return ExecutorCheck(blocker=f"no endpoint registry at {reg}")
    bound = Path(overlay_root) if overlay_root is not None else (
        plan_store.discover_project_root(Path.cwd()) or Path.cwd())
    try:
        fleet = anchor_client.Fleet(reg, overlay_root=bound)
    except Exception as exc:
        return ExecutorCheck(blocker=f"cannot load {reg}: {exc}")
    if endpoint:
        try:
            fleet.lookup(endpoint)
        except LookupError:
            return ExecutorCheck(blocker=f"no endpoint named {endpoint!r} in {reg}")
    found = fleet.executor_candidates(effort)
    if not found:
        return ExecutorCheck(
            blocker=f"no reachable executor endpoint in {reg}, and no NVIDIA Build fallback")
    tiers = [REGISTRY_TIER_TO_FIT.get(ep.tier) for ep in found]
    best = max((t for t in tiers if t), key=FIT_RANK.__getitem__, default=None)
    return ExecutorCheck(fit_tier=best)


def delegate(
    mode: Mode,
    *,
    endpoint: str,
    role: str,
    registry: str | None,
    user: str,
    overlay_root: str | Path | None = None,
) -> tuple[str, str]:
    """Send one judgment step to a configured endpoint. Returns ``(endpoint, text)``."""
    if not mode.interactive and role not in ("critic", "planner"):
        raise NotDelegated("non-interactive run: the calling agent does this step itself")
    try:
        import anchor_client
    except ImportError as exc:
        raise NotDelegated(f"delegation needs the {exc.name!r} package") from exc
    from anchor_ops import MYTHOS_CORE

    reg = Path(registry) if registry else anchor_client.DEFAULT_REGISTRY
    if not reg.is_file():
        raise NotDelegated(f"no endpoint registry at {reg}")
    if overlay_root is not None:
        bound = Path(overlay_root)
    else:
        bound = plan_store.discover_project_root(Path.cwd()) or Path.cwd()
    try:
        fleet = anchor_client.Fleet(reg, overlay_root=bound)
    except Exception as exc:
        raise NotDelegated(f"cannot load {reg}: {exc}") from exc
    if not fleet.endpoints:
        raise NotDelegated(f"no endpoints configured in {reg}")
    if endpoint == "auto":
        try:
            effort = JUDGMENT_EFFORT.get(role)
            ep = fleet.pick(role) if effort is None else fleet.pick(role, effort=effort)
        except LookupError as exc:
            raise NotDelegated(str(exc)) from exc
    else:
        try:
            ep = fleet.lookup(endpoint)
        except LookupError:
            raise NotDelegated(f"no endpoint named {endpoint!r} in {reg}")
    # Critic uses a short system prompt (no mythos-core) and thinking-on.
    # Planner still loads doctrine. Empty Lightning bodies retry thinking-off.
    thinking = True
    if role == "critic":
        system = (
            "You are a code critic. Do not implement. Follow the review "
            "template in the user message. End with ## Verdict, then a line "
            "that is exactly ACCEPT, REVISE, or ESCALATE and nothing else. "
            "Put all other commentary under ## Notes."
        )
    else:
        try:
            system = anchor_client.load_prompt(MYTHOS_CORE)
        except OSError as exc:
            raise NotDelegated(f"doctrine {MYTHOS_CORE} not found: {exc}") from exc
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    try:
        if role == "critic":
            try:
                text = _chat_bounded(
                    ep, msgs, wall=critic_wall_seconds(), thinking=thinking, max_tokens=8192,
                )
            except anchor_client.EmptyAssistantText:
                text = ""  # reasoning spent the budget; ask once more with thinking off
            if not (text or "").strip():
                text = _chat_bounded(
                    ep, msgs, wall=critic_wall_seconds(), thinking=False, max_tokens=8192,
                )
        else:
            text = ep.chat(msgs, thinking=thinking, max_tokens=8192)
    except NotDelegated:
        raise
    except anchor_client.RequestOverBudget as exc:
        # Never sent: the prompt is too big for this endpoint, not a model failure.
        raise NotDelegated(str(exc)) from exc
    except Exception as exc:
        empty = isinstance(exc, anchor_client.EmptyAssistantText)
        raise NotDelegated(f"{ep.name}: {exc}", empty=empty) from exc
    if role == "critic" and not (text or "").strip():
        raise NotDelegated(f"{ep.name}: empty critic reply", empty=True)
    return ep.name, text


# --- parser --------------------------------------------------------------------


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--root", default=".", help="project root containing .plans/ (default: cwd)")
    p.add_argument("--json", action="store_true", help="machine-readable output (schema_version 1)")
    p.add_argument("--non-interactive", action="store_true",
                   help="never prompt; JSON output; stop with exit 3 where an answer is needed")


def _delegation(p: argparse.ArgumentParser, role: str, *, opt_out: bool = False) -> None:
    extra = "; alias of the default critic" if opt_out else ""
    p.add_argument("--delegate", nargs="?", const="auto", metavar="ENDPOINT",
                   help=f"send the judgment step to ENDPOINT from the registry "
                        f"(bare flag: first endpoint for the '{role}' role; "
                        f"critic/planner also run headless)"
                        f"{extra}")
    if opt_out:
        p.add_argument("--no-delegate", action="store_true",
                       help="skip the critic chat (package + operator decision only)")
    p.add_argument("--registry", help="endpoints.yaml (default: scripts/endpoints.yaml)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="anchor",
        description="Anchor's plan workflow. Scaffolding is `anchor <project-dir> [flags]`.",
        epilog="exit codes: 0 done · 1 nothing to do · 2 usage/hard error · "
               "3 an operator answer (or harness step) is required",
    )
    sub = ap.add_subparsers(
        dest="verb", required=True, metavar="{plans,work,review,draft,fleet-watch,models,release,watch}",
    )

    p = sub.add_parser("plans", help="list plans in every lane")
    _common(p)
    p.add_argument("--lane", action="append", help="only this lane (repeatable)")
    p.add_argument("--board", action="store_true", help="hand off to plan_board (one frame)")

    p = sub.add_parser("work", help="list, claim, heartbeat, finish ready plans")
    _common(p)
    p.add_argument("slug", nargs="?", help="claim this plan (default: highest-priority fit)")
    p.add_argument("--list", action="store_true", help="ready plans with your fit; claim nothing")
    p.add_argument("--next", action="store_true", dest="preview_next",
                   help="the plan a bare `anchor work` with these flags would claim, and the "
                        "command; claims nothing (probes the fleet like a run)")
    p.add_argument("--agent-id", help="lease identity (default: anchor-$USER)")
    p.add_argument("--tier", help="your fit tier: small|mid|reasoner|frontier")
    p.add_argument("--model", help="your model name, for Preferred-models matching")
    p.add_argument("--effort",
                   help="current reasoning effort. Grok map (low->mid, medium/high->reasoner, "
                        "xhigh->frontier) applies only when --model (or the endpoint's model) "
                        "is a Grok name, e.g. --model 'Grok 4.6'; without a Grok --model "
                        "effort is ignored for fit and --tier is used")
    p.add_argument("--endpoint", help="take model+tier from this registry endpoint")
    p.add_argument("--registry", help="endpoints.yaml for --endpoint")
    p.add_argument("--no-fit-check", action="store_true", help="ignore Preferred models")
    p.add_argument("--run", action="store_true",
                   help="execute after claim (default); kept as an explicit alias")
    p.add_argument("--no-run", action="store_true",
                   help="claim only; do not start orchestrate.py")
    p.add_argument("--no-finish", action="store_true",
                   help="with --run, leave the plan in in-progress/ even when "
                        "orchestrate exits 0")
    p.add_argument("--no-commit", action="store_true",
                   help="with --run, skip commit-prep + feature-branch commit")
    p.add_argument("--no-resume", action="store_true",
                   help="do not retry orchestrate after FORMAT/NOOP or remote "
                        "give-up (also ANCHOR_WORK_RESUME=0)")
    p.add_argument("--fresh-steps", action="store_true",
                   help="with --run, forget the steps an earlier run recorded at this "
                        "commit and give every step and endpoint fresh attempts")
    p.add_argument("--heartbeat", metavar="SLUG", help="extend your lease on SLUG")
    p.add_argument("--finish", metavar="SLUG", help="your in-progress SLUG → review-needed/")
    p.add_argument("--return", dest="return_ready", metavar="SLUG",
                   help="release your in-progress SLUG back to its ready lane")

    p = sub.add_parser("review", help="list review-needed plans; decide one")
    _common(p)
    p.add_argument("slug", nargs="?", help="review this plan (default: highest-priority in review-needed/)")
    p.add_argument("--list", action="store_true", help="list review-needed plans")
    p.add_argument(
        "--promote", action="store_true",
        help="promote integration → mainline when the review queue is empty",
    )
    g = p.add_mutually_exclusive_group()
    g.add_argument("--approve", action="store_true",
                   help="survey Approve: FF-merge feature → integration and archive")
    g.add_argument("--needs-work", action="store_true",
                   help="return the plan to bugs/ or features/")
    g.add_argument("--skip", action="store_true", dest="review_skip",
                   help="leave the plan in review-needed/")
    g.add_argument("--defer", action="store_true",
                   help="move the plan to blocked/")
    p.add_argument("--force-approve", action="store_true",
                   help="with --approve: merge even if the critic is REVISE/UNKNOWN/ESCALATE")
    p.add_argument("--critic-passes", type=int, default=2, metavar="N",
                   help="independent critic chats to merge (default 2; 1 skips confirmation)")
    p.add_argument("--notes", help="with --needs-work or --defer: required notes")
    p.add_argument("--to", choices=("bugs", "features"),
                   help="with --needs-work: ready lane (default: bugs)")
    _delegation(p, "critic", opt_out=True)

    p = sub.add_parser("draft", help="list drafts; scaffold or promote one")
    _common(p)
    p.add_argument("words", nargs="*", help="brief (spaces ok) or existing slug; kebab slug is derived")
    p.add_argument("--list", action="store_true", help="list drafts")
    p.add_argument("--title", help="plan title (default: the slug)")
    p.add_argument("--goal", help="one-paragraph Goal to seed the draft")
    p.add_argument("--local", action="store_true", default=True, help="private *.local.md (default)")
    p.add_argument("--shared", action="store_true", help="tracked drafts/<slug>.md instead of .local.md")
    p.add_argument("--promote", metavar="SLUG", help="move drafts/SLUG to a ready lane")
    p.add_argument("--to", choices=READY_LANES, help="with --promote: the ready lane")
    _delegation(p, "planner", opt_out=True)

    p = sub.add_parser("fleet-watch", help="inspect or emit per-project plan daemons")
    _common(p)
    p.add_argument("--project", help="project root (alias of --root)")
    p.add_argument("--status", action="store_true", help="inspect .plans/ and installed timers")
    p.add_argument("--list", action="store_true", help="work_once --list for this project")
    p.add_argument("--once", action="store_true", help="work_once --once (one pull)")
    p.add_argument("--triage", action="store_true", help="mechanical take/skip/reject")
    p.add_argument("--emit", choices=("systemd", "cron", "both"),
                   help="print unit files / crontab lines (does not install)")
    p.add_argument("--install-user", action="store_true",
                   help="write systemd user units (interactive operator only)")
    p.add_argument("--yes", action="store_true",
                   help="with --install-user, skip the confirm (still requires a TTY)")
    p.add_argument("--worker", action="append", default=[], metavar="SPEC",
                   help="tier=mid,agent=id,interval=5m[,watch=0][,loop=watch] (repeatable)")
    p.add_argument("--tier", help="for --list/--once/--triage")
    p.add_argument("--agent-id", help="for --list/--once/--triage")
    p.add_argument("--endpoint", help="registry endpoint for --list/--once")
    p.add_argument("--model", help="model name for --list/--once")
    p.add_argument("--registry", help="endpoints.yaml for --endpoint")
    p.add_argument("--run", action="store_true",
                   help="with --once, execute (omit to pass --no-run to work_once)")
    p.add_argument("--load-watcher", action="store_true",
                   help="also emit the inference_load --watch unit")
    p.add_argument(
        "--write-dir",
        help="write emitted units into this directory (interactive operator only)",
    )
    p.add_argument("--python", help="interpreter for ExecStart")

    p = sub.add_parser("models", help="list configured endpoints; assign nicknames")
    _common(p)
    p.add_argument("action", nargs="?", choices=("list", "nick"), default="list")
    p.add_argument("alias", nargs="?", help="with nick: the short name")
    p.add_argument("--endpoint", help="canonical registry name to nickname")
    p.add_argument("--machine", help="operator machine label (flippy, rack, …)")
    p.add_argument("--effort", help="default reasoning effort for this nickname")
    p.add_argument("--overlay", help="write nicknames here (default: ~/.config/anchor/endpoints.local.yaml)")
    p.add_argument("--registry", help="shared endpoints.yaml to resolve --endpoint")
    p.add_argument("--list", action="store_true", help="same as `models list`")

    p = sub.add_parser(
        "release",
        help="unmerged-work report, plan-diff, tag; never merges",
    )
    _common(p)
    p.add_argument("--dry-run", action="store_true",
                   help="print the report and suggested tag; do not write git")
    p.add_argument("--yes", action="store_true",
                   help="TTY: fold CHANGELOG, bump pyproject, annotated tag (no push)")
    p.add_argument("--push", action="store_true",
                   help="TTY: git push the release base and tag (never --force)")
    p.add_argument("--base", help="release base branch (default: dev, else main)")
    p.add_argument("--since", type=float, default=30.0, metavar="DAYS",
                   help="recency window in days (default 30)")
    p.add_argument("--all-pending", action="store_true",
                   help="list every branch ahead of its merge target")
    p.add_argument("--skip-review", action="store_true",
                   help="skip the plan-diff critic (warns)")
    p.add_argument("--force-omit-finished", action="store_true",
                   help="tag even if completed/review-needed work is still off-base")
    p.add_argument("--force-tag", action="store_true",
                   help="tag even if plan-diff is HOLD")
    p.add_argument("--bump", choices=("patch", "minor", "major"),
                   help="semver bump when --tag is omitted")
    p.add_argument("--tag", help="exact tag name (must match the repo scheme)")
    _delegation(p, "critic", opt_out=True)

    p = sub.add_parser(
        "watch",
        help="pull, work one, critic one; opt-in --land/--promote/--release",
        epilog="critic only; pass --land to FF-merge ACCEPT. "
               "`anchor --watch` is this verb. Default interval 600s.",
    )
    _common(p)
    p.add_argument("--interval", type=int, default=600, metavar="SEC",
                   help="heartbeat seconds (default 600)")
    p.add_argument("--once", action="store_true",
                   help="one tick then exit (no loop)")
    p.add_argument("--quiet", action="store_true",
                   help="no [watch] status lines (stderr; stdout in an interactive "
                   "terminal without --json)")
    p.add_argument("--endpoint", help="registry endpoint for work/critic")
    p.add_argument("--registry", help="endpoints.yaml (default: scripts/endpoints.yaml)")
    p.add_argument("--agent-id",
                   help="lease identity (default: anchor-$USER, or anchor-$USER-N "
                   "while another watcher runs as it)")
    p.add_argument("--land", action="store_true",
                   help="FF-merge critic ACCEPT to local integration")
    p.add_argument("--promote", action="store_true",
                   help="empty review-needed/ + ahead: FF integration → mainline")
    p.add_argument("--release", action="store_true",
                   help="standing auth for release.ship (existing gates still apply)")
    p.add_argument("--push", action="store_true",
                   help="with --release: push the tag (never --force)")
    p.add_argument("--no-run", action="store_true",
                   help="skip work; pull + critic only")
    p.add_argument("--watch-cycles", type=int, metavar="N",
                   help="stop after N loop ticks (tests)")
    p.add_argument("--delegate", nargs="?", const="auto", metavar="ENDPOINT",
                   help="critic endpoint (default: --endpoint or auto)")
    p.add_argument("--critic-passes", type=int, default=2, metavar="N",
                   help="independent critic chats (default 2)")
    return ap


def _cli_action(args: argparse.Namespace) -> str:
    """Sub-action for the JSON envelope, including the CliError path."""
    verb = args.verb
    if verb == "work":
        if getattr(args, "list", False):
            return "list"
        if getattr(args, "preview_next", False):
            return "next"
        if getattr(args, "heartbeat", None):
            return "heartbeat"
        if getattr(args, "finish", None):
            return "finish"
        if getattr(args, "return_ready", None):
            return "return"
        return "claim"
    if verb == "review":
        if getattr(args, "promote", False):
            return "promote"
        if getattr(args, "list", False):
            return "list"
        return "review"
    if getattr(args, "list", False):
        return "list"
    if verb == "plans" and getattr(args, "board", False):
        return "board"
    if verb == "models":
        if getattr(args, "list", False) or args.action == "list":
            return "list"
        return args.action or "list"
    if verb == "release":
        if getattr(args, "yes", False) or getattr(args, "push", False):
            return "ship"
        return "report"
    if verb == "watch":
        return "tick" if getattr(args, "once", False) else "loop"
    return verb


def _maybe_file_incident(
    args: argparse.Namespace,
    res: Result,
    argv: list[str],
    traceback_text: str | None,
) -> None:
    """File a bugs/*.local.md when work/review could not complete. Never raises."""
    try:
        from incident_plan import attach_to_result

        root = getattr(args, "root", None) or getattr(args, "project", None)
        rel = (res.data or {}).get("plan")
        if not rel:
            slug = (
                getattr(args, "finish", None)
                or getattr(args, "return_ready", None)
                or getattr(args, "slug", None)
            )
            if slug:
                rel = str(slug)
        attach_to_result(
            res, root, argv=["anchor", *argv],
            traceback_text=traceback_text, plan_rel=rel,
        )
    except Exception:  # noqa: BLE001
        return


def _bind_project_root(args: argparse.Namespace) -> None:
    """Walk up from ``--root`` (default cwd) to the nearest ``.plans/`` tree."""
    raw = getattr(args, "root", None)
    if raw is None:
        raw = getattr(args, "project", None)
    if raw is None:
        return
    found = plan_store.discover_project_root(Path(raw))
    if found is not None:
        args.root = str(found)
        if hasattr(args, "project"):
            args.project = str(found)


def _dispatch(args: argparse.Namespace, answers: Prompter, ctx: Ctx) -> Result:
    _bind_project_root(args)
    verb = args.verb
    if verb == "plans":
        if args.board:
            return run(
                "plans.board",
                PlansBoardParams(root=args.root, as_json=args.json or not ctx.mode.interactive),
                answers, ctx,
            )
        lanes = tuple(args.lane) if args.lane else None
        return run("plans.list", PlansListParams(root=args.root, lanes=lanes), answers, ctx)
    if verb == "work":
        worker = dict(tier=args.tier, model=args.model, effort=args.effort,
                      endpoint=args.endpoint, registry=args.registry)
        if args.list:
            return run("work.list", WorkListParams(root=args.root, **worker), answers, ctx)
        if args.preview_next:
            if args.slug:
                raise CliError(
                    f"--next previews the bare pick and takes no plan; for a named plan "
                    f"run `anchor work {shlex.quote(args.slug)}`"
                )
            return run("work.next", WorkListParams(
                root=args.root, no_fit_check=args.no_fit_check, run=not args.no_run,
                agent_id=args.agent_id, **worker), answers, ctx)
        if args.heartbeat:
            return run("work.heartbeat", WorkSlugParams(root=args.root, slug=args.heartbeat), answers, ctx)
        if args.finish:
            return run("work.finish", WorkSlugParams(root=args.root, slug=args.finish), answers, ctx)
        if args.return_ready:
            return run("work.return", WorkSlugParams(root=args.root, slug=args.return_ready), answers, ctx)
        return run("work.claim", WorkClaimParams(
            root=args.root, slug=args.slug, no_fit_check=args.no_fit_check,
            run=not args.no_run, no_finish=args.no_finish,
            no_commit=getattr(args, "no_commit", False),
            no_resume=getattr(args, "no_resume", False),
            fresh_steps=getattr(args, "fresh_steps", False), **worker,
        ), answers, ctx)
    if verb == "models":
        if args.list or args.action == "list" or not args.alias:
            if args.action == "nick" and not args.alias:
                raise CliError("models nick needs an alias")
            return run(
                "models.list",
                ModelsListParams(root=args.root, registry=args.registry),
                answers, ctx,
            )
        if not args.endpoint:
            raise CliError("models nick needs --endpoint <canonical-name>")
        return run(
            "models.nick",
            ModelsNickParams(
                root=args.root,
                alias=args.alias,
                endpoint=args.endpoint,
                machine=args.machine,
                effort=args.effort,
                overlay=args.overlay,
                registry=args.registry,
            ),
            answers, ctx,
        )
    if verb == "review":
        if args.promote:
            return run(
                "review.promote", ReviewPromoteParams(root=args.root), answers, ctx,
            )
        if args.list:
            return run("review.list", ReviewListParams(root=args.root), answers, ctx)
        no_delegate = bool(getattr(args, "no_delegate", False))
        delegate = None if no_delegate else (args.delegate or "auto")
        slug = args.slug
        if not slug:
            slug = pick_review_slug(plans_root(args.root))
            if not slug:
                return run(
                    "review.list",
                    ReviewListParams(root=args.root, suggest_promote=True),
                    answers, ctx,
                )
        decision = None
        if args.approve:
            decision = "approve"
        elif args.needs_work:
            decision = "needs-work"
        elif getattr(args, "review_skip", False):
            decision = "skip"
        elif args.defer:
            decision = "defer"
        return run("review.review", ReviewParams(
            root=args.root, slug=slug, delegate=delegate,
            registry=args.registry, no_delegate=no_delegate,
            decision=decision,
            force_approve=bool(args.force_approve),
            critic_passes=max(1, int(getattr(args, "critic_passes", 2) or 2)),
            notes=args.notes,
            to=args.to or ("bugs" if args.needs_work else None),
        ), answers, ctx)
    if verb == "fleet-watch":
        root = args.project or args.root
        fw = FleetWatchParams(
            root=root,
            workers=tuple(args.worker or ()),
            emit=args.emit,
            yes=args.yes,
            triage=args.triage,
            run=args.run,
            tier=args.tier,
            agent_id=args.agent_id,
            endpoint=args.endpoint,
            model=args.model,
            registry=args.registry,
            python=args.python,
            write_dir=args.write_dir,
            load_watcher=args.load_watcher,
        )
        if args.install_user:
            return run("fleet-watch.install", fw, answers, ctx)
        if args.write_dir:
            wr = run("fleet-watch.write", fw, answers, ctx)
            if wr.exit_code != EXIT_OK or not args.emit:
                return wr
        if args.emit:
            return run("fleet-watch.emit", fw, answers, ctx)
        if args.once or args.triage:
            return run("fleet-watch.once", fw, answers, ctx)
        if args.list:
            return run("fleet-watch.list", fw, answers, ctx)
        return run("fleet-watch.status", fw, answers, ctx)
    if verb == "release":
        no_delegate = bool(getattr(args, "no_delegate", False))
        delegate = None if no_delegate else getattr(args, "delegate", None)
        rp = ReleaseParams(
            root=args.root,
            dry_run=bool(args.dry_run),
            yes=bool(args.yes),
            push=bool(args.push),
            base=args.base,
            since=None if args.all_pending else args.since,
            all_pending=bool(args.all_pending),
            skip_review=bool(args.skip_review),
            force_omit_finished=bool(args.force_omit_finished),
            force_tag=bool(args.force_tag),
            bump=args.bump,
            tag=args.tag,
            delegate=delegate,
            registry=getattr(args, "registry", None),
            no_delegate=no_delegate,
        )
        if args.yes or args.push:
            return run("release.ship", rp, answers, ctx)
        return run("release.report", rp, answers, ctx)
    if verb == "watch":
        wp = WatchParams(
            root=args.root,
            interval=max(1, int(args.interval or 600)),
            once=bool(args.once),
            quiet=bool(args.quiet),
            hold_signals=True,
            endpoint=args.endpoint,
            registry=args.registry,
            agent_id=args.agent_id,
            land=bool(args.land),
            promote=bool(args.promote),
            release=bool(args.release),
            push=bool(args.push),
            no_run=bool(args.no_run),
            watch_cycles=args.watch_cycles,
            delegate=args.delegate,
            critic_passes=max(1, int(getattr(args, "critic_passes", 2) or 2)),
        )
        if args.once:
            return run("watch.tick", wp, answers, ctx)
        return run("watch.loop", wp, answers, ctx)
    if args.promote:
        return run("draft.promote", DraftPromoteParams(root=args.root, slug=args.promote, to=args.to), answers, ctx)
    words = _brief_after_delegate(args, tuple(getattr(args, "words", ()) or ()))
    # With no brief, --title (else --goal) names the draft: the skeleton form
    # `anchor draft --no-delegate --title … --goal …` creates, it does not list.
    named = args.title or args.goal
    if args.list or (not words and not named and not getattr(args, "slug", None)):
        return run("draft.list", DraftListParams(root=args.root), answers, ctx)
    brief = " ".join(words)
    slug = kebab_slug(brief or named)
    goal = args.goal or (brief if " " in brief or len(words) > 1 else args.goal)
    no_delegate = bool(getattr(args, "no_delegate", False))
    delegate = None if no_delegate else (args.delegate or "auto")
    local = not bool(getattr(args, "shared", False))
    return run("draft.create", DraftCreateParams(
        root=args.root, slug=slug, title=args.title, goal=goal,
        local=local, delegate=delegate, registry=args.registry,
    ), answers, ctx)


def _endpoint_known(name: str, registry: str | None, root: str) -> bool:
    """True when ``name`` resolves in the registry, or the registry cannot say.

    An unreadable registry keeps the old reading (``name`` is an endpoint) so
    the real error surfaces at delegate time instead of being swallowed here.
    """
    try:
        import anchor_client

        reg = Path(registry) if registry else anchor_client.DEFAULT_REGISTRY
        bound = plan_store.discover_project_root(Path(root)) or Path(root)
        fleet = anchor_client.Fleet(reg, overlay_root=bound, probe_health=False)
    except Exception:  # noqa: BLE001 — unreadable registry: leave it to delegate()
        return True
    try:
        fleet.lookup(name)
    except LookupError:
        return False
    return True


def _brief_after_delegate(args: argparse.Namespace, words: tuple[str, ...]) -> tuple[str, ...]:
    """``--delegate`` takes an optional ENDPOINT, so it can swallow the brief.

    ``anchor draft --delegate "a short brief"`` parses the brief as the endpoint
    and leaves no words. A value with whitespace, or one that names no registry
    endpoint, is the brief's first word(s): put it back and use the default
    planner. A single unknown word is announced on stderr, since it may be a
    mistyped endpoint. With ``--no-delegate`` no endpoint is used, so the value
    is always the brief and the registry is not consulted. Bare ``--delegate``,
    ``--delegate <known endpoint> "brief"`` and ``--list`` keep their meaning.
    """
    value = getattr(args, "delegate", None)
    if value in (None, "auto") or getattr(args, "list", False):
        return words
    if getattr(args, "no_delegate", False) or any(c.isspace() for c in value):
        args.delegate = "auto"
        return (value, *words)
    if _endpoint_known(value, getattr(args, "registry", None), args.root):
        return words
    print(
        f"anchor draft: --delegate {value!r} names no registry endpoint; "
        "treating it as part of the brief (default planner)",
        file=sys.stderr,
    )
    args.delegate = "auto"
    return (value, *words)


def main(
    argv: list[str],
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    env: dict[str, str] | None = None,
    read: Callable[[str], str] = input,
) -> int:
    argv = rewrite_watch_argv(list(argv))
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        if exc.code == 2:
            hint = scaffold_collision_hint(argv)
            if hint:
                print(hint, file=sys.stderr)
        raise
    mode = detect_mode(args.non_interactive, stdin=stdin, stdout=stdout, env=env)
    out = stdout or sys.stdout
    as_json = args.json or not mode.interactive
    action = _cli_action(args)
    agent_id = getattr(args, "agent_id", None) or _default_agent_id()
    ctx = Ctx(mode=mode, agent_id=agent_id)
    ctx.delegate = lambda endpoint, role, registry, user: delegate(
        mode, endpoint=endpoint, role=role, registry=registry, user=user,
        overlay_root=getattr(args, "root", None),
    )
    ctx.check_executor = lambda p: executor_blocker(
        registry=p.registry, endpoint=p.endpoint, effort=p.effort,
        overlay_root=getattr(args, "root", None),
    )
    from work_once import run_orchestrate

    # With JSON output, stdout carries the result only: send the child's to stderr.
    ctx.run_orchestrate = partial(run_orchestrate, stdout=2) if as_json else run_orchestrate
    if mode.interactive and not as_json:
        # Same stream as Prompter.choose / input() so the critic (or skip
        # reason) is visible above "Decision for …", not only on stderr.
        ctx.display = lambda msg: print(msg, file=out, flush=True)
    crash_tb: str | None = None
    try:
        res = _dispatch(args, Prompter(mode, read), ctx)
    except Passthrough as p:
        return p.code
    except NeedsOperator as exc:
        res = Result(args.verb, action, exit_code=EXIT_NEEDS_OPERATOR)
        res.need(exc.step, "operator", exc.detail)
    except (CliError, plan_store.PlanMoveError, plan_lease.ClaimError, FileExistsError) as exc:
        res = Result(args.verb, action, exit_code=EXIT_ERROR, error=str(exc))
    except Exception as exc:  # noqa: BLE001 — file a bug plan, then the usual envelope
        crash_tb = traceback_mod.format_exc()
        res = Result(
            args.verb, action, exit_code=EXIT_ERROR,
            error=f"{type(exc).__name__}: {exc}",
        )
        res.data["traceback"] = crash_tb
    _maybe_file_incident(args, res, argv, crash_tb)
    if as_json:
        print(json.dumps(res.to_json(mode), indent=2, default=str), file=out)
    else:
        _render_text(res, out)
    return res.exit_code
