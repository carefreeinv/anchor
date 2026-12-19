#!/usr/bin/env python3
"""The orchestrator pattern as a runnable loop: plan → execute (fresh context per task) →
verify (tooling, not trust) → critic review. Frontier judgment twice, cheap tokens between.

Usage:
  python orchestrate.py --goal "Add CSV export to the report page" --verify "pytest -q"
  python orchestrate.py --plan-file .plans/features/foo.md --hold-on-fail  # detached/Space-1
  python orchestrate.py --plan-file .plans/bugs/fix-login.md --verify "pytest -q"

The plan is produced by the 'planner' role (point it at a frontier model, Nemotron
thinking-on, or a committed ready plan via --plan-file under .plans/bugs|features).
Paths under .plans/drafts/ or .plans/completed/ are rejected.

Roles are harness-enforced capability sets (scripts/roles.py), not prompt framing:
writes made during the planner phase may only touch .plans/**, executor writes may
never touch .plans/** or the task spec, and the critic phase may write nothing.
Role transitions are logged as explicit orchestrator events; a role violation is a
hard error — the run still emits its outputs (plan/review text and the run JSON),
then exits 4.

A task that outgrows one context window degrades into a planned continuation
rather than a truncated answer: near its declared ceiling the executor is told to
emit a structured handoff (`anchor/templates/handoff.md`, parsed by
`scripts/handoff.py`), and the orchestrator respawns a *fresh* context seeded with
it — up to `--max-respawns` (default 2), after which the task is reported back to
the planner as a decomposition error rather than respawned again.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import time
import warnings
from pathlib import Path

import plan_changes
import plan_store
import requests
from anchor_client import (
    EmptyAssistantText,
    Endpoint,
    Fleet,
    RequestOverBudget,
    endpoint_timeout,
    estimate_tokens,
    format_call,
    has_required_footer,
    load_prompt,
    reply_reserve,
    request_limit,
)
from apply_executor_diff import (
    EDIT_FORMAT,
    ApplyError,
    NoApplyableHunks,
    apply_reply,
    is_explore_only_reply,
    reply_has_applyable,
    save_rejected_patch,
)
from commit_prep import (
    PARTIAL_COMMIT_PREFIX,
    PARTIAL_RUN_EXIT,
    UNVERIFIED_RUN_EXIT,
)
from fleet_metrics import (
    DEFAULT_FOOTER_MAX_LINES,
    FIT_TIER_LADDER,
    FOOTER_TRUNCATION_MARKER,
    extract_footer,
    load_outcomes,
    normalize_fit_tier,
    record_task_outcome,
    render_human_report,
    result_is_placeholder,
    should_stop,
    task_id_for,
)
from handoff import (
    Handoff,
    HandoffError,
    accumulate,
    build_continuation,
    looks_like_handoff,
    parse_handoff,
)
from plan_parse import step_verify_cells, steps_section, verify_commands
from roles import CRITIC, EXECUTOR, PLANNER, RoleCapabilities, check_role_writes
from router import fleet_summary_block
from scope_gate import (
    ScopeConfig,
    ScopeError,
    enforce_config,
    parse_scope,
    worktree_changes,
    worktree_fingerprint,
)
from step_ledger import (
    DEFAULT_TIME_BUDGET_MINUTES,
    TIME_BUDGET_ENV,
    StepLedger,
    budget_spent,
    ledger_path,
    run_deadline,
)

MAX_ATTEMPTS = 2  # Anchor stop condition: two failures → escalate/hold, never a third.
ROLE_VIOLATION_EXIT = 4
FAILED_NOOP_EXIT = 2
HARD_STOP_STATUSES = frozenset({"failed-scope", "failed-role"})
# The step's edit landed, whether or not its check could be run.
APPLIED_STATUSES = frozenset({"ok", "unverified"})

# Fraction of an endpoint's declared ceiling at which the executor is told to hand
# off rather than start work it cannot finish. Below 100% because a handoff must
# itself fit in the window that writes it.
HANDOFF_THRESHOLD = 0.8
# A task needing a fourth window is decomposed wrong, not merely large.
MAX_RESPAWNS = 2

# Reply budget an executor chat asks for (Endpoint.chat may raise or cut it).
EXECUTOR_MAX_TOKENS = 8192
# A plan longer than this is sent condensed (headings, Goal, this step's row).
PLAN_CONTEXT_MAX_CHARS = 24_000

# Fit-gate tokens (mythos-core rule 11). A rule-13 preflight block may precede them.
FIT_GATE_SCAN_LINES = 12
_FIT_GATE_PREFIXES = ("SUGGEST-ESCALATE", "SUGGEST-DOWNGRADE", "SUGGEST-REROUTE")


def fit_gate_line(out: str) -> str | None:
    """Return the first power/specialty fit-gate line, or None.

    Honors a bare first line *and* a token after mythos-core rule 13's six-item
    preflight. Only the first ``FIT_GATE_SCAN_LINES`` non-empty lines are
    inspected so later prose quoting the tokens cannot trip the gate.
    """
    seen = 0
    for raw in out.splitlines():
        line = raw.strip()
        if not line:
            continue
        seen += 1
        upper = line.upper()
        if any(upper.startswith(p) for p in _FIT_GATE_PREFIXES):
            return line
        if seen >= FIT_GATE_SCAN_LINES:
            break
    return None


def budget_pressure(text: str, target: Endpoint, *, reserve: int = 0) -> float | None:
    """Fraction of the prompt's room on ``target`` that ``text`` already consumes.

    The room is ``anchor_client.request_limit`` (the declared ``max_context``,
    else a conservative default for a remote endpoint) less the *reserve* held
    back for the reply, so a prompt can reach the handoff threshold before the
    gate refuses it. ``None`` only for a local endpoint that declares no limit —
    pressure against an unknown ceiling is not a number, and inventing one would
    trigger handoffs it never needed.
    """
    limit = request_limit(target)
    if limit is None:
        return None
    room = limit - reserve if limit > reserve else limit
    return estimate_tokens(text) / room


def handoff_directive(pressure: float) -> str:
    """Instruction appended when a dispatch is close to its ceiling.

    The trigger is the orchestrator's token accounting, not the model's own sense
    of how much room it has left — mythos-core tells the executor to hand off near
    its budget, and this is the harness making that measurable rather than felt.
    """
    return (
        f"\n\nBUDGET NOTICE: this prompt already uses ~{pressure:.0%} of your serving "
        "context ceiling. If you cannot finish this task AND its verification within "
        "what remains, do NOT truncate, guess, or stop silently — emit a structured "
        "handoff instead, following anchor/templates/handoff.md exactly: "
        "## Done / ## Remaining / ## Decisions made / ## Files touched / ## Open concerns. "
        "Every ## Remaining item needs its own 'Verify by:' line, and its scope may only "
        "shrink. A handoff is a successful outcome here; a partial answer is not."
    )


def check_budget(text: str, target: Endpoint, *, reserve: int = 0) -> tuple[bool, str]:
    """Refuse dispatch when `text` plus *reserve* reply tokens exceed `target`'s limit.

    The limit is ``anchor_client.request_limit`` (a remote endpoint always has
    one); only a local endpoint that declares no ``max_context`` passes
    unchecked. A violation left after the caller's trims is a decomposition
    error, not a retryable failure: reject, never silently truncate.
    """
    limit = request_limit(target)
    if limit is None:
        return True, ""
    tokens = estimate_tokens(text)
    if tokens + reserve > limit:
        reply = f" + {reserve} reply" if reserve else ""
        return False, (
            f"BUDGET: task text (~{tokens} tokens{reply}) exceeds {target.name}'s request "
            f"limit ({limit} tokens) — decomposed wrong, send back to the planner rather "
            "than truncate."
        )
    return True, ""


def prompt_fits(system: str, prompt: str, ep: Endpoint, *, reserve: int = 0) -> bool:
    """Would *prompt* pass the dispatch gate, handoff directive included?"""
    pressure = budget_pressure(system + prompt, ep, reserve=reserve)
    directive = (handoff_directive(pressure)
                 if pressure is not None and pressure >= HANDOFF_THRESHOLD else "")
    ok, _ = check_budget(system + prompt + directive, ep, reserve=reserve)
    return ok


def condense_plan(plan: str, step: int) -> str:
    """The plan cut to its header, headings, Goal and step *step*'s row or item.

    Sent instead of the whole plan when it is long or the request is over its
    limit; the task text itself always travels separately.
    """
    keep: list[str] = []
    section: str | None = None  # None: the header above the first ``##``
    in_step = False  # inside this step's ``### Step N`` subsection
    step_row = re.compile(rf"^\|\s*{step}\s*\|")
    step_item = re.compile(rf"^{step}[.)]\s")
    step_heading = re.compile(rf"^###\s+(?:step\s+)?{step}\b", re.IGNORECASE)
    for line in plan.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            keep.append(line)
            if stripped.startswith("## "):
                section = stripped[3:].strip().lower()
                in_step = False
            elif stripped.startswith("### "):
                in_step = section == "steps" and bool(step_heading.match(stripped))
            continue
        if section is None or section == "goal" or in_step:
            keep.append(line)
        elif section == "steps" and (
            step_row.match(stripped) or step_item.match(stripped)
            or (stripped.startswith("|") and not re.match(r"^\|\s*\d", stripped))
        ):
            keep.append(line)
    keep.append(f"(plan condensed to fit the request: other sections and steps "
                f"omitted; this is step {step})")
    return "\n".join(keep)

# Never execute drafts/completed/ambiguous/blocked via --plan-file.
_BLOCKED_PLAN_LANES = frozenset({"drafts", "completed", "ambiguous", "blocked"})


def assert_plan_file_allowed(path: Path) -> None:
    """Refuse --plan-file under non-executable .plans/ lanes.

    Paths under bugs/, features/, or in-progress/ are allowed (in-progress is for
    the claiming agent; other workers should not pick foreign in-progress plans).
    """
    parts = path.resolve().parts
    if ".plans" not in parts:
        return
    i = parts.index(".plans")
    if i + 1 < len(parts) and parts[i + 1] in _BLOCKED_PLAN_LANES:
        lane = parts[i + 1]
        raise SystemExit(
            f"--plan-file refuses .plans/{lane}/ (not an executable lane). "
            f"Pick under bugs/, features/, or your own in-progress/ "
            f"(ambiguous/blocked are parked; promote drafts via /draft --promote <slug> only). "
            f"Got: {path}"
        )


def run_cmd(cmd: str) -> tuple[bool, str]:
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=1800)
    out = (p.stdout + p.stderr)[-4000:]
    return p.returncode == 0, out


VERIFY_TIMEOUT_SECONDS = 600
VERIFY_OUTPUT_CHARS = 1500
_SKIP_DIRS = frozenset({".git", "var", "node_modules", ".venv"})


def _find_script(tree: Path, name: str) -> Path | None:
    """``name`` in the worktree, or the only file with that bare name.

    Never a file outside ``tree``: an absolute path or a ``..`` that escapes it
    returns None, so plan text cannot point a check at an arbitrary script.
    The interpreters a cell may name (``python``, ``npm``, …) still run whatever
    the plan asks — plan text is trusted input, like the plan's own Steps.
    """
    tree = tree.resolve()
    direct = (tree / name).resolve()
    if not direct.is_relative_to(tree):
        return None
    if direct.is_file():
        return direct
    if "/" in name:
        return None
    hits = [
        p for p in tree.rglob(name)
        if p.is_file() and not _SKIP_DIRS & set(p.relative_to(tree).parts[:-1])
    ]
    return hits[0] if len(hits) == 1 else None


MIN_CALL_TIMEOUT_SECONDS = 30


def git_head(root: Path | str) -> str | None:
    """HEAD of *root*, or None outside a git checkout."""
    try:
        p = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() or None if p.returncode == 0 else None


def call_timeout(ep, deadline: float) -> int:
    """This endpoint's chat timeout, cut to the run's remaining time budget."""
    left = deadline - time.time()
    return int(max(MIN_CALL_TIMEOUT_SECONDS, min(endpoint_timeout(ep), left)))


def run_step_check(cell: str, tree: Path | str | None) -> dict:
    """Run one step's "Verify by" cell in the worktree.

    ``status`` is ``passed``, ``failed`` or ``unverified``; ``log`` says what ran.
    """
    commands, why = verify_commands(cell)
    if tree is None:
        commands, why = [], "no worktree to run it in"
    if not commands:
        return {"status": "unverified", "cell": cell, "log": why}
    root = Path(tree).resolve()
    log: list[str] = []
    for argv in commands:
        shown = " ".join(argv)
        head, rest = argv[0], argv[1:]
        if head.endswith((".py", ".sh")):
            script = _find_script(root, head)
            if script is None:
                log.append(f"$ {shown}\nscript not found (or ambiguous) in the worktree")
                return {"status": "failed", "cell": cell, "log": "\n".join(log)}
            runner = sys.executable if head.endswith(".py") else "bash"
            run = [runner, str(script), *rest]
        elif head in ("python", "python3"):
            run = [sys.executable, *rest]
        elif shutil.which(head) is None:
            return {"status": "unverified", "cell": cell, "log": f"{head} is not installed"}
        else:
            run = argv
        try:
            p = subprocess.run(
                run, cwd=root, capture_output=True, text=True, errors="replace",
                timeout=VERIFY_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            log.append(f"$ {shown}\ntimed out after {VERIFY_TIMEOUT_SECONDS}s")
            return {"status": "failed", "cell": cell, "log": "\n".join(log)}
        except OSError as exc:
            log.append(f"$ {shown}\ncould not start: {exc}")
            return {"status": "failed", "cell": cell, "log": "\n".join(log)}
        tail = (p.stdout + p.stderr)[-VERIFY_OUTPUT_CHARS:]
        log.append(f"$ {shown}\nexit {p.returncode}\n{tail}")
        if p.returncode != 0:
            return {"status": "failed", "cell": cell, "log": "\n".join(log)}
    return {"status": "passed", "cell": cell, "log": "\n".join(log)}


# --- harness-enforced stop condition (mythos-core rule 6, mirrored harness-side) --
# should_stop() reads the persistent outcome ledger rather than an in-memory attempt
# counter, so the backstop survives across separate orchestrate.py invocations —
# exactly the case a flailing model's own attempt-counting can't cover.


def endpoint_model_name(ep) -> str:
    """Same identity should_stop's (task, model) counting keys on — matches how
    _ledger_outcome already names an endpoint when writing a row."""
    return getattr(ep, "model", None) or getattr(ep, "name", "unknown")


def endpoint_fit_tier(ep) -> str:
    return normalize_fit_tier(getattr(ep, "tier", None) or "mid")


def available_fit_tiers(fleet) -> tuple[str, ...]:
    """This fleet's configured tiers, ascending. Falls back to the full ladder when
    ``fleet`` can't be introspected (e.g. a test double with no ``.endpoints``) —
    a conservative default that never claims exhaustion it can't actually see.
    """
    endpoints = getattr(fleet, "endpoints", None)
    if not endpoints:
        return FIT_TIER_LADDER
    present = {endpoint_fit_tier(ep) for ep in endpoints}
    return tuple(t for t in FIT_TIER_LADDER if t in present)


def pick_escalation_endpoint(fleet, fit_tier: str):
    """First *reachable* endpoint at ``fit_tier``, or None if the fleet has none /
    can't be introspected. An endpoint that fails the fleet's health probe is
    skipped, so escalation never sends a chat to a dead host. Bypasses the executor role's tier-preference list on purpose —
    escalation targets a specific rung, not "whatever the role prefers".
    """
    endpoints = getattr(fleet, "endpoints", None)
    if not endpoints:
        return None
    healthy = getattr(fleet, "_is_healthy", None)
    for ep in endpoints:
        if endpoint_fit_tier(ep) != fit_tier:
            continue
        if healthy is None or healthy(ep):
            return ep
        print(f"[fleet] escalation skips {ep.name} ({fit_tier}) — unreachable",
              file=sys.stderr)
    return None


def write_human_report(root: Path, *, task_id: str, task_slug: str | None, report: str) -> Path:
    """Persist a top-tier-exhaustion report to disk — "the orchestrator generates
    it even if the model never did" means a file a human can actually open, not
    just a string in an in-memory result dict."""
    out_dir = Path(root) / "var" / "human-reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    short = task_id.split(":")[-1]
    name = f"{task_slug}-{short}" if task_slug else short
    path = out_dir / f"{name}.md"
    path.write_text(report, encoding="utf-8", errors="backslashreplace")
    return path


def escalation_directive(decision) -> str:
    """Text appended to an escalated spec — both failures' evidence, per the plan's
    "attaching both failures' evidence to the escalated spec" constraint."""
    lines = "\n".join(
        f"- attempt at tier '{rec.tier}' (model `{rec.model}`): "
        f"verify_exit={rec.actual_verify_exit!r}, scope_verdict={rec.scope_verdict!r}"
        for rec in decision.evidence
    )
    return (
        f"\n\nESCALATION: {decision.reason}\n"
        "Prior failed attempts (from the outcome ledger):\n"
        f"{lines}\n"
        "You are being dispatched at a higher tier because the lower tier failed "
        "this task twice. Do not repeat the same approach without addressing why "
        "it failed."
    )


# --- executor -> orchestrator footer contract (mythos-core rule 8) -----------
# Only the structured footer crosses back to the coordinator's context; the
# full raw transcript is archived to disk for post-mortem instead of being
# discarded or (worse) relayed whole into the next context.

TRANSCRIPT_DIR_REL = Path("var") / "task-transcripts"


def archive_transcript(root: Path, *, task_id: str, attempt: int, ep_name: str,
                       out: str, call: str = "", note: str = "") -> Path:
    """Append this attempt's raw output to the task's transcript log.

    One file per task (by hash), appended across attempts/respawns so a
    post-mortem sees the full history rather than only the last try. *call* is
    the request's size/duration/outcome line (``anchor_client.format_call``),
    *note* what was trimmed to fit; both go in the attempt header, so a timeout
    can be tied to the size of the request that hit it.
    """
    out_dir = Path(root) / TRANSCRIPT_DIR_REL
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{task_id.split(':')[-1]}.log"
    extra = "".join(f" | {part}" for part in (call, note) if part)
    header = (
        f"--- attempt {attempt} | endpoint={ep_name} | "
        f"{time.strftime('%Y-%m-%dT%H:%M:%S')}{extra} ---\n"
    )
    # A model reply can hold an unpaired surrogate, which strict UTF-8 refuses.
    with path.open("a", encoding="utf-8", errors="backslashreplace") as fh:
        fh.write(header)
        fh.write(out or "")
        fh.write("\n\n")
    return path


def relay_text(out: str, *, max_lines: int = DEFAULT_FOOTER_MAX_LINES) -> str:
    """What the coordinator is allowed to see: the extracted footer when the
    output has all three required sections, else the raw output capped at the
    same line budget — never the unbounded rambling either way.
    """
    extraction = extract_footer(out, max_lines=max_lines)
    if extraction.ok:
        return extraction.footer_text
    lines = (out or "").splitlines()
    if len(lines) > max_lines:
        return "\n".join(lines[:max_lines]) + f"\n{FOOTER_TRUNCATION_MARKER}\n"
    return out or ""


def log_event(events: list[dict], event: str, **details) -> dict:
    """Role transitions and violations are explicit, logged orchestrator events."""
    rec = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, **details}
    events.append(rec)
    tail = " ".join(f"{k}={v}" for k, v in details.items())
    print(f"[event] {event}{f' {tail}' if tail else ''}", file=sys.stderr)
    return rec


def snapshot_changes(root: Path | str) -> set[str] | None:
    """Worktree change set for phase attribution; None when not a git worktree."""
    try:
        return set(worktree_changes(root))
    except ScopeError:
        return None


def enforce_role_phase(caps: RoleCapabilities, root: Path | str,
                       before: set[str] | None, events: list[dict],
                       extra_deny: tuple[str, ...] = ()):
    """Check writes made during one phase against the role's capability map.

    Only paths that changed since ``before`` are attributed to the phase, so
    pre-existing worktree state is never blamed on a role. A violation is a
    hard error: logged as an event and printed; the caller decides run flow
    (the run continues to its outputs, then exits nonzero).
    """
    if before is None:
        return None
    after = snapshot_changes(root)
    if after is None:
        return None
    verdict = check_role_writes(caps, sorted(after - before), extra_deny=extra_deny)
    if not verdict.ok:
        log_event(events, "role-violation", role=caps.role,
                  offending=",".join(verdict.offending))
        print(f"HARD ERROR:\n{verdict.message}", file=sys.stderr)
    return verdict


def make_plan(goal: str, context: str, fleet: Fleet) -> str:
    ep = fleet.pick("planner")
    print(f"[plan] {ep.name}", file=sys.stderr)
    # Planner picks 'Route to' targets, so it needs fleet awareness — but only the
    # generated summary, never the raw registry (secrets/URLs stay in tooling).
    summary = fleet_summary_block(fleet)
    if summary:
        context = f"{context}\n\n{summary}" if context else summary
    return ep.chat(
        [{"role": "system", "content": load_prompt("anchor/system-prompts/mythos-core.md")
          + "\nYour ONLY output is a plan following the template. Do not implement."},
         {"role": "user", "content": f"TEMPLATE:\n{load_prompt('anchor/templates/plan.md')}\n\n"
                                      "Leave out the `## Change map` section unless the "
                                      "context shows the file contents: never guess.\n\n"
                                      f"GOAL: {goal}\n\nCONTEXT:\n{context}"}],
        thinking=True, max_tokens=8192)


def split_tasks(plan: str) -> list[str]:
    """Extract task rows from the plan's Steps table; fall back to numbered lines.

    Only the ``## Steps`` section is read when the plan has one
    (``plan_parse.steps_section``), so a ``## Run report`` or any other numbered
    table never becomes a task.

    Raises ValueError (rather than returning an empty list) so the caller's error
    message can say exactly what was expected and show what the planner actually
    produced — the planner is a model, and drifting off the expected plan.md
    format is a real, silent failure mode worth surfacing clearly.
    """
    body = steps_section(plan)
    rows = re.findall(r"^\|\s*\d+\s*\|(.+)$", body, re.MULTILINE)
    if rows:
        return [r.strip(" |") for r in rows]
    numbered = re.findall(r"^\s*\d+\.\s+(.+)$", body, re.MULTILINE)
    if numbered:
        return numbered
    if not plan.strip():
        raise ValueError("Plan text is empty — nothing to execute.")
    preview = plan.strip()[:300]
    raise ValueError(
        "No tasks found in plan: expected a Steps table (rows like '| 1 | ... |') "
        f"or a numbered list ('1. ...'). Got {len(plan)} chars starting with:\n{preview}"
    )


_PLANS_LANES = (
    "bugs", "features", "in-progress", "completed", "review-needed",
    "drafts", "ambiguous", "blocked",
)
_PLANS_DENIED_RE = re.compile(
    r"`[^`\n]*\.plans/[^`\n]+`"
    r"|(?:^|[\s(])(?:\./)?\.plans/(?:"
    + "|".join(_PLANS_LANES)
    + r")(?:/[\w.\-]+)*"
    r"|(?:^|[\s(])(?:\./)?\.plans/[\w./\-]+\.local\.md",
    re.IGNORECASE | re.MULTILINE,
)


def task_touches_denied_plans(task: str) -> bool:
    """True when the task names a `.plans/` path the executor cannot write.

    Path-shaped only: a lane under `.plans/`, a `.local.md`, or a backtick
    path containing `.plans/`. The bare word "plans" and `.plans/README`
    without a lane do not match.
    """
    return _PLANS_DENIED_RE.search(task) is not None


FILES_INJECT_HEADER = (
    "FILES (read-only, emit a patch against these):"
)
CONTEXT_INJECT_HEADER = (
    "CONTEXT FILES (read-only, named by the plan; do not edit, do not ask to read them):"
)
PER_FILE_INJECT_CHARS = 24_000
_LIKELY_TOUCH_HEADING_RE = re.compile(r"(?im)^##\s+Likely touch points\s*$")
_NEXT_HEADING_RE = re.compile(r"(?m)^##\s")
_TOUCHES_HEADER_RE = re.compile(r"(?im)^\s*touches:\s*(.+)$")
_PATH_TOKEN_RE = re.compile(r"^\.?[\w./+-]+(?:\.[\w.+-]+)*$")
_INJECT_DENY_BASENAMES = frozenset({
    ".env",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "credentials.json",
    "credentials.yaml",
    "secrets.yaml",
    "secrets.json",
})
_INJECT_DENY_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx")


def parse_task_touches(task: str) -> list[str]:
    """Paths named in this task's Touches cell or a ``Touches:`` line.

    Table rows from ``split_tasks`` look like
    ``Add the endpoint | api.py | pytest -q | executor`` (Touches is column 2).
    Comma and whitespace split the cell; backtick paths are kept intact so
    ``scripts/foo.py`` is one path. Duplicate paths keep first-seen order.
    """
    return _dedupe_paths(_paths_from_touches_segment(_touches_segment(task)))


def parse_plan_context_paths(plan: str, exclude: list[str] | None = None) -> list[str]:
    """Backtick paths under the plan's ``## Likely touch points``, minus ``exclude``.

    These are files the plan names for reading (patterns to copy, documents to
    parse). The executor has no tools, so a path that is not inlined is a path it
    cannot see; it answers "let me read the files" and produces no patch. Only
    path-shaped tokens count, so prose such as ``pattern: x`` is not injected.
    """
    m = _LIKELY_TOUCH_HEADING_RE.search(plan or "")
    if not m:
        return []
    body = plan[m.end():]
    nxt = _NEXT_HEADING_RE.search(body)
    if nxt:
        body = body[:nxt.start()]
    skip = {_norm_rel(e) for e in (exclude or [])}
    tokens = [t.strip().split(":")[0].strip() for t in re.findall(r"`([^`\n]+)`", body)]
    paths = [t for t in tokens if "/" in t or "." in Path(t).name]
    return [p for p in _dedupe_paths(paths) if _looks_like_path(p) and p not in skip]


def parse_plan_context_symbols(plan: str) -> dict[str, list[str]]:
    """``{path: [symbol, ...]}`` from ``path: symbol()`` entries under Likely touch points."""
    m = _LIKELY_TOUCH_HEADING_RE.search(plan or "")
    if not m:
        return {}
    body = plan[m.end():]
    nxt = _NEXT_HEADING_RE.search(body)
    if nxt:
        body = body[:nxt.start()]
    out: dict[str, list[str]] = {}
    for raw in re.findall(r"`([^`\n]+:[^`\n]+)`", body):
        path, _, syms = raw.partition(":")
        nested = 1
        while nested:  # drop `(args)`, whose commas would read as more symbols
            syms, nested = re.subn(r"\([^()]*\)", "", syms)
        for sym in syms.split(","):  # `path: first(), second()`
            sym = sym.strip()
            if sym and re.fullmatch(r"[\w.]+", sym):
                out.setdefault(_norm_rel(path.strip()), []).append(sym)
    return out


CONTEXT_EXCERPT_CHARS = 3_000
TOUCHES_EXCERPT_CHARS = 8_000
TOUCHES_READ_CHARS = 2_000_000
CONTEXT_WINDOW_LINES = 4
_STOP_TITLECASE = frozenset({"Assert", "Helper", "Test", "Write", "Add", "Make", "Run"})


def _task_terms(task: str, symbols: list[str]) -> list[str]:
    """Backticked tokens, Title-case words, and named symbols from the task text."""
    terms = [t.strip() for t in re.findall(r"`([^`\n]+)`", task)]
    terms += [w for w in re.findall(r"\b[A-Z][a-z]{4,}\b", task) if w not in _STOP_TITLECASE]
    terms += symbols
    seen: set[str] = set()
    out: list[str] = []
    for t in terms:
        if len(t) >= 3 and "/" not in t.strip("/") and t not in seen:
            seen.add(t)
            out.append(t)
    return out


_PY_TOKEN_RE = re.compile(
    r""" \"\"\" | ''' | "(?:\\.|[^"\\])*" | '(?:\\.|[^'\\])*' | \# """, re.VERBOSE,
)


def _strip_py_line(line: str, quote: str = "") -> tuple[str, str]:
    """``line`` without strings and comments, plus the triple quote still open after it."""
    code, pos = "", 0
    while True:
        if quote:
            at = line.find(quote, pos)
            if at < 0:
                return code, quote
            pos, quote = at + len(quote), ""
        m = _PY_TOKEN_RE.search(line, pos)
        if not m:
            return code + line[pos:], ""
        code += line[pos:m.start()]
        if m.group() == "#":
            return code, ""
        code += '""'
        pos = m.end()
        if m.group() in ('"""', "'''"):
            quote = m.group()


def _scanned_span(lines: list[str], start: int, indent: int) -> tuple[int, int]:
    """``(signature_end, end)`` of the definition at ``start``, for text ``ast`` rejects."""
    sig_end, depth, quote, one_line = start, 0, "", False
    found = False
    while sig_end < len(lines) and not found:
        code, quote = _strip_py_line(lines[sig_end], quote)
        sig_end += 1
        for i, char in enumerate(code):
            depth += (char in "([{") - (char in ")]}")
            if char == ":" and depth <= 0:
                found, one_line = True, bool(code[i + 1:].strip())
                break
    end = sig_end
    if one_line:
        return sig_end, end
    for j in range(sig_end, len(lines)):
        in_string = bool(quote)
        code, quote = _strip_py_line(lines[j], quote)
        deeper = len(lines[j]) - len(lines[j].lstrip()) > indent
        if in_string or (lines[j].strip() and deeper):
            end = j + 1
        elif code.strip():
            break
    return sig_end, end


def _parsed_definitions(lines: list[str]) -> list[tuple[str, ast.AST]] | None:
    """``(qualified name, node)`` for every definition, or None if ``ast`` rejects the text."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse("\n".join(lines))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    found: list[tuple[str, ast.AST]] = []
    stack: list[tuple[str, ast.AST]] = [("", tree)]
    while stack:
        outer, node = stack.pop()
        if isinstance(node, kinds):
            outer = f"{outer}.{node.name}" if outer else node.name
            found.append((outer, node))
        stack += [(outer, child) for child in ast.iter_child_nodes(node)]
    return found


def _parsed_spans(
    lines: list[str], found: list[tuple[str, ast.AST]], symbol: str,
) -> list[tuple[int, int, int]]:
    """Spans of ``symbol`` among the parsed definitions.

    ``Class.method`` means that class's method. A dotted prefix that names no
    enclosing definition (a module, say) falls back to the last name.
    """
    last = symbol.rsplit(".", 1)[-1]
    picked = [n for q, n in found if q == symbol or q.endswith(f".{symbol}")]
    if not picked and not any(q.split(".")[-1] == symbol.split(".")[0] for q, _ in found):
        picked = [n for _, n in found if n.name == last]
    spans = []
    for node in sorted(picked, key=lambda n: n.lineno):
        start = min([node.lineno, *(d.lineno for d in node.decorator_list)]) - 1
        body = node.body[0]
        shared = lines[body.lineno - 1].encode()[:body.col_offset].strip()
        sig_end = body.lineno if shared else body.lineno - 1
        spans.append((start, sig_end, node.end_lineno))
    return spans


_MARKDOWN_RE = re.compile(r"[.]mdx?$")
_PYTHON_RE = re.compile(r"(?i)[.]py[iw]?$")
# Uses of a name kept for a target that has no definition span.
TARGET_USES = 3


def _is_python(path: str, lines: list[str]) -> bool:
    """Whether to hand a file to ``ast``: it can crash on large non-Python text."""
    if not path or _PYTHON_RE.search(path):
        return True
    first = lines[0] if lines else ""
    return "." not in Path(path).name and first.startswith("#!") and "python" in first


def _target_spans(
    lines: list[str], symbols: list[str], path: str, radius: int,
) -> list[tuple[int, int, int]]:
    """Spans for change-map targets that are not Python definitions.

    A Markdown heading takes its whole section. Any other name takes the lines
    around at most ``TARGET_USES`` whole-word uses of its last dotted part, only
    those that look like a definition when there are any.
    """
    spans: list[tuple[int, int, int]] = []
    markdown = bool(_MARKDOWN_RE.search(path))
    headings = plan_changes.markdown_headings("\n".join(lines)) if markdown else []
    for sym in symbols:
        if markdown:
            want = sym.lstrip("#").strip()
            for at, (start, depth, title) in enumerate(headings):
                if title == want:
                    end = next(
                        (i for i, d, _ in headings[at + 1:] if d <= depth), len(lines),
                    )
                    spans.append((start, start + 1, end))
            continue
        name = re.escape(sym.removesuffix("()").rsplit(".", 1)[-1])
        word = re.compile(rf"(?<!\w){name}(?!\w)")
        defines = re.compile(
            rf"\b(?:function|const|let|var|class|def|fn|func|type|interface)\s+\*?{name}(?!\w)"
            rf"|^\s*(?:(?:async|export|static|public|private)\s+)*{name}\s*(?:=(?!=)|:|\([^;]*\{{)"
        )
        uses = [i for i, line in enumerate(lines) if word.search(line)]
        chosen = [i for i in uses if defines.search(lines[i])] or uses
        spans += [
            (max(0, i - radius), i + 1, min(len(lines), i + radius + 1))
            for i in chosen[:TARGET_USES]
        ]
    return spans


def _definition_spans(
    lines: list[str], symbols: list[str], *, python: bool = True,
) -> list[tuple[int, int, int]]:
    """``(start, signature_end, end)`` line spans of Python ``def``/``class`` symbols.

    ``python=False`` (a file that is not Python) skips ``ast`` and scans the text.
    """
    spans: list[tuple[int, int, int]] = []
    found = _parsed_definitions(lines) if python and symbols else None
    for sym in symbols:
        if found is not None:
            spans += _parsed_spans(lines, found, sym)
            continue
        name = re.escape(sym.rsplit(".", 1)[-1])
        opening = re.compile(rf"^(\s*)(?:async\s+)?(?:def|class)\s+{name}\b")
        for start, line in enumerate(lines):
            m = opening.match(line)
            if not m:
                continue
            sig_end, end = _scanned_span(lines, start, len(m.group(1)))
            while start and lines[start - 1].startswith(m.group(1) + "@"):
                start -= 1
            spans.append((start, sig_end, end))
    return spans


def _term_windows(
    lines: list[str], terms: list[str], radius: int,
) -> list[tuple[int, int, int, int]]:
    """``(-terms_covered, hit, lo, hi)`` around each line that mentions a term."""
    windows = []
    for i, line in enumerate(lines):
        if any(t in line for t in terms):
            lo, hi = max(0, i - radius), min(len(lines), i + radius + 1)
            covered = sum(any(t in ln for ln in lines[lo:hi]) for t in terms)
            windows.append((-covered, i, lo, hi))
    return windows


def excerpt_context_file(
    text: str, task: str, symbols: list[str] | None = None,
    *, budget: int = CONTEXT_EXCERPT_CHARS, radius: int = CONTEXT_WINDOW_LINES,
    head_fallback: bool = False, priority: list[str] | None = None, path: str = "",
) -> str:
    """The relevant hunks of a read-only context file, not the whole file.

    A named symbol defined in the file is kept whole when it fits the budget (its
    signature at least), since a model shown part of a function invents the rest.
    A quarter of the budget is first held for lines using the task's own terms, so
    a large definition cannot hide them. ``priority`` symbols (the current step's
    change-map targets) are kept before the others; one that is not a Python
    definition keeps its Markdown section or the lines around its name. Only a
    Python ``path`` is parsed with ``ast``.
    Windows of ``radius`` lines around lines that mention a task term are ranked
    by how many distinct terms they cover and kept, best first, until ``budget``
    chars; gaps are marked. A file already within budget, or one no term matches,
    is returned whole (truncated by the caller's per-file cap) rather than guessed at.
    With ``head_fallback`` a file no term matches is cut to its first ``budget`` chars
    instead (right for "add an entry at the top" edits on a huge file).
    """
    if len(text) <= budget:
        return text
    first = list(priority or [])
    symbols = first + [s for s in symbols or [] if s not in first]
    terms = _task_terms(task, symbols)
    lines = text.splitlines()
    hits = [i for i, ln in enumerate(lines) if any(t in ln for t in terms)]
    python = _is_python(path, lines)
    ahead: list[tuple[int, int, int]] = []
    for sym in first:
        ahead += (
            _definition_spans(lines, [sym], python=python)
            or _target_spans(lines, [sym], path, radius)
        )
    spans = ahead + [
        s for s in _definition_spans(lines, symbols[len(first):], python=python)
        if s not in ahead
    ]
    if not hits and not spans:
        if not head_fallback:
            return text
        kept, used = [], 0
        for ln in lines:
            if used + len(ln) + 1 > budget:
                break
            kept.append(ln)
            used += len(ln) + 1
        if not kept:
            return text[:budget] + f"\n... [truncated {len(text) - budget} chars]\n"
        rest = len(lines) - len(kept)
        return "\n".join(kept) + f"\n... [{rest} lines omitted]\n"
    windows = _term_windows(lines, terms, radius)
    keep: set[int] = set()
    used = 0

    def take(lo: int, hi: int, limit: int) -> bool:
        nonlocal used
        fresh = [j for j in range(lo, hi) if j not in keep]
        cost = sum(len(lines[j]) + 1 for j in fresh)
        if used + cost > limit:
            return False
        keep.update(fresh)
        used += cost
        return True

    # Every signature first.
    for lo, sig_end, _ in spans:
        take(lo, sig_end, budget)
    # Then the task's own terms (not the symbol names), rarest first, in a reserve.
    names = {part for s in symbols for part in (s, s.rsplit(".", 1)[-1])}
    own = [t for t in _task_terms(task, []) if t.rstrip("()") not in names]
    count = {t: sum(t in ln for ln in lines) for t in own}
    reserve = used + budget // 4
    for _, i, lo, hi in sorted(
        _term_windows(lines, own, radius),
        key=lambda w: (min(count[t] for t in own if t in lines[w[1]]), w[0], w[1]),
    ):
        if not take(lo, hi, min(reserve, budget)):
            take(i, i + 1, min(reserve, budget))
    # Then whole definitions, smallest first.
    named = [
        (lo, hi) for group in (ahead, spans[len(ahead):])
        for lo, _, hi in sorted(group, key=lambda s: s[2] - s[0])
    ]
    # Inside a named definition, lines using a hyphenated task word ("explore-only").
    words = re.findall(r"\b[a-z]+(?:-[a-z]+)+\b", task)
    inside = [
        (max(lo, i - radius), min(hi, i + radius + 1))
        for lo, _, hi in spans for i in range(lo, hi)
        if any(w in lines[i] for w in words)
    ]
    # Budget left over goes to the start of a definition too long to keep whole.
    rest = [(j, j + 1) for lo, _, hi in spans for j in range(lo, hi)]
    for lo, hi in named + inside + [(lo, hi) for _, _, lo, hi in sorted(windows)] + rest:
        take(lo, hi, budget)
    if not keep:
        j = min(hits or [lo for lo, _, _ in spans])
        keep = {j}
    out: list[str] = []
    prev = -1
    for j in sorted(keep):
        if prev >= 0 and j != prev + 1:
            out.append(f"... [{j - prev - 1} lines omitted]")
        elif prev < 0 and j > 0:
            out.append(f"... [{j} lines omitted]")
        out.append(lines[j])
        prev = j
    if prev < len(lines) - 1:
        out.append(f"... [{len(lines) - 1 - prev} lines omitted]")
    return "\n".join(out) + "\n"


def _excerpt_touches_body(
    rel: str, text: str, task: str, symbols: list[str] | None,
    priority: list[str] | None = None,
) -> str:
    """A file the task edits: whole when small, else its relevant hunks plus a notice.

    The notice tells the executor the text is partial, so it answers with a unified
    diff against what it can see rather than a whole-file fence that would shrink the
    file (the apply gate refuses that, but only after a wasted attempt).
    """
    cut = excerpt_context_file(
        text, task, symbols, budget=TOUCHES_EXCERPT_CHARS, head_fallback=True,
        priority=priority, path=rel,
    )
    if cut == text:
        return text
    notice = (
        f"[excerpt of {rel}: {len(cut)} of {len(text)} chars; '... [N lines omitted]' marks "
        "gaps. Reply with a unified diff against the visible text only; never a "
        "whole-file fence, and never copy a gap marker into a diff]\n"
    )
    return notice + cut


def _git_dirty(root: Path) -> bool:
    p = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain"],
        capture_output=True, text=True, check=False,
    )
    return bool((p.stdout or "").strip())


def already_implemented_paths(root: Path, plan: str) -> list[str]:
    """Touches paths already in ``integration...HEAD`` when the tree is clean.

    Empty when that range holds a partial-run commit: some Steps are unfinished.
    """
    if _git_dirty(root):
        return []
    try:
        from plan_finish_gate import resolve_since

        integ = resolve_since(root, None)
    except Exception:
        return []
    if not integ:
        return []
    log = subprocess.run(
        ["git", "-C", str(root), "log", "--format=%s", f"{integ}..HEAD"],
        capture_output=True, text=True, check=False,
    )
    if any(s.startswith(PARTIAL_COMMIT_PREFIX) for s in log.stdout.splitlines()):
        return []
    p = subprocess.run(
        ["git", "-C", str(root), "diff", "--name-only", f"{integ}...HEAD"],
        capture_output=True, text=True, check=False,
    )
    if p.returncode != 0:
        return []
    changed = {ln.strip() for ln in p.stdout.splitlines() if ln.strip()}
    if not changed:
        return []
    try:
        tasks = split_tasks(plan)
    except ValueError:
        return []
    required: list[str] = []
    seen: set[str] = set()
    for t in tasks:
        for path in parse_task_touches(t):
            if path in seen:
                continue
            seen.add(path)
            required.append(path)
    if not required:
        return []
    if not all(path in changed for path in required):
        return []
    return required


def _touches_segment(task: str) -> str:
    m = _TOUCHES_HEADER_RE.search(task)
    if m:
        return m.group(1).strip()
    if "|" not in task:
        return ""
    parts = [p.strip() for p in task.split("|")]
    if len(parts) >= 2:
        return parts[1]
    return ""


def _paths_from_touches_segment(segment: str) -> list[str]:
    if not segment:
        return []
    paths: list[str] = []
    for bt in re.findall(r"`([^`]+)`", segment):
        token = bt.strip()
        if token:
            paths.append(token)
    rest = re.sub(r"`[^`]+`", " ", segment)
    for tok in re.split(r"[\s,]+", rest):
        tok = tok.strip().strip("`")
        if tok and _looks_like_path(tok):
            paths.append(tok)
    return paths


def _looks_like_path(tok: str) -> bool:
    if tok in {"-", "—", "*", "none", "n/a"}:
        return False
    return bool(_PATH_TOKEN_RE.match(tok))


def _norm_rel(path: str) -> str:
    posix = path.replace("\\", "/")
    while posix.startswith("./"):
        posix = posix[2:]
    return posix


def _dedupe_paths(paths: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for p in paths:
        key = _norm_rel(p)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def _inject_skip_reason(rel: str) -> str | None:
    posix = _norm_rel(rel)
    if posix == ".plans" or posix.startswith(".plans/"):
        return "plans-deny"
    base = Path(posix).name
    if base in _INJECT_DENY_BASENAMES or (
        base.startswith(".env.") and base != ".env.example"
    ):
        return "secret"
    if base.endswith(_INJECT_DENY_SUFFIXES):
        return "secret"
    return None


def _cap_chars(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]\n"


def step_changes(task: str, plan: str, tree: Path) -> list[plan_changes.Change]:
    """This task's change-map entries whose target is in ``tree`` (or being added).

    Empty for a plan without a usable map; ``main`` is where a bad one stops the run.
    """
    try:
        changes = plan_changes.read_change_map(plan) or []
    except plan_changes.ChangeMapError:
        return []
    # A continuation window's task text quotes the original row on its own line.
    continued = task.startswith("CONTINUATION")
    numbers = {
        n for n, row in plan_changes.step_rows(plan)
        if row == task or (continued and f"\n{row}\n" in task)
    }
    mine = [c for c in changes if numbers.intersection(c.steps)]
    gone = {c.id for c, _ in plan_changes.missing_targets(tree, changes)}
    return [c for c in mine if c.id not in gone]


def read_touches_files(
    tree: Path, paths: list[str], *, per_file_chars: int = PER_FILE_INJECT_CHARS,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Load existing Touches files under ``tree``.

    Returns (bodies, omitted) where bodies is ``(rel, text)`` and omitted
    entries are human-readable skip lines (missing, dir, secret, plans, binary).
    """
    bodies: list[tuple[str, str]] = []
    omitted: list[str] = []
    root = Path(tree)
    for raw in paths:
        rel = _norm_rel(raw)
        reason = _inject_skip_reason(rel)
        if reason:
            omitted.append(f"{rel} ({reason})")
            continue
        dest = (root / rel).resolve()
        try:
            dest.relative_to(root.resolve())
        except ValueError:
            omitted.append(f"{rel} (path-escape)")
            continue
        if not dest.exists():
            omitted.append(f"{rel} (missing)")
            continue
        if dest.is_dir():
            omitted.append(f"{rel} (directory)")
            continue
        try:
            text = dest.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            omitted.append(f"{rel} (unreadable)")
            continue
        if "\0" in text:
            omitted.append(f"{rel} (binary)")
            continue
        bodies.append((rel, _cap_chars(text, per_file_chars)))
    return bodies, omitted


def format_files_block(
    bodies: list[tuple[str, str]], omitted: list[str],
    *, header: str = FILES_INJECT_HEADER,
) -> str:
    if not bodies and not omitted:
        return ""
    chunks = [header + "\n"]
    for rel, text in bodies:
        body = text if text.endswith("\n") else text + "\n"
        chunks.append(f"--- {rel} ---\n{body}")
    for item in omitted:
        chunks.append(f"[omitted: {item}]\n")
    return "".join(chunks)


def fit_files_block_to_budget(
    *,
    system: str,
    base_prompt: str,
    bodies: list[tuple[str, str]],
    omitted: list[str],
    ep: Endpoint,
    header: str = FILES_INJECT_HEADER,
    reserve: int = 0,
    dropped: list[str] | None = None,
) -> str:
    """Shrink the FILES block until ``check_budget`` passes with *reserve* reply tokens.

    Drops the largest remaining file first. If the task + EDIT_FORMAT alone
    still fit, dispatch with every file listed as omitted rather than
    ``failed-budget``. Returns the block to append (possibly empty); each file
    dropped to fit is appended to *dropped* when given.
    """
    remaining = list(bodies)
    extra_omit = list(omitted)

    def block_for(files: list[tuple[str, str]], omit: list[str]) -> str:
        return format_files_block(files, omit, header=header)

    def fits(prompt: str) -> bool:
        return prompt_fits(system, prompt, ep, reserve=reserve)

    if fits(base_prompt):
        # Base fits: never refuse the task because Touches files are large.
        while remaining:
            block = block_for(remaining, extra_omit)
            if fits(base_prompt + "\n\n" + block):
                return "\n\n" + block
            largest_i = max(range(len(remaining)), key=lambda i: len(remaining[i][1]))
            rel, _ = remaining.pop(largest_i)
            extra_omit.append(f"{rel} (over budget)")
            if dropped is not None:
                dropped.append(rel)
        block = block_for([], extra_omit)
        return ("\n\n" + block) if block else ""

    # Base already over ceiling — caller will failed-budget as today.
    block = block_for(remaining, extra_omit)
    return ("\n\n" + block) if block else ""


FileSet = tuple[list[tuple[str, str]], list[str]]  # (bodies, omitted)


def assemble_executor_prompt(
    *,
    system: str,
    plan: str,
    task: str,
    step: int,
    ep: Endpoint,
    reserve: int,
    edit_format: bool = False,
    retry: str = "",
    escalation: str = "",
    touches: FileSet | None = None,
    context: FileSet | None = None,
) -> tuple[str, list[str]]:
    """The executor's user prompt, trimmed to fit *ep*'s request limit.

    Trim order, each step only when the request is still over: retry history,
    then files (largest first: the task's own files, then context files), then
    the plan outside step *step*. The task is never trimmed; what is still over
    is the dispatch gate's to refuse.
    A plan over ``PLAN_CONTEXT_MAX_CHARS`` is condensed up front. Returns
    ``(prompt, trimmed)``, *trimmed* naming each trim made, in order.
    """
    plan_text = plan
    trimmed: list[str] = []
    if len(plan) > PLAN_CONTEXT_MAX_CHARS:
        plan_text = condense_plan(plan, step)
        trimmed.append(f"plan text outside step {step} (plan over "
                       f"{PLAN_CONTEXT_MAX_CHARS} chars)")

    def base(with_retry: bool) -> str:
        text = f"PLAN (context only):\n{plan_text}\n\nYOUR SINGLE TASK:\n{task}"
        if edit_format:
            text += f"\n\n{EDIT_FORMAT}"
        if with_retry:
            text += retry
        return text + escalation

    def all_files(text: str) -> str:
        for files, header in ((touches, FILES_INJECT_HEADER), (context, CONTEXT_INJECT_HEADER)):
            block = format_files_block(*files, header=header) if files else ""
            if block:
                text += "\n\n" + block
        return text

    def fitted_files(text: str) -> str:
        for files, header, label in ((touches, FILES_INJECT_HEADER, "task files"),
                                     (context, CONTEXT_INJECT_HEADER, "context files")):
            if files is not None:
                dropped: list[str] = []
                text += fit_files_block_to_budget(
                    system=system, base_prompt=text, bodies=files[0], omitted=files[1],
                    ep=ep, header=header, reserve=reserve, dropped=dropped,
                )
                if dropped:
                    trimmed.append(f"{label}: {', '.join(dropped)}")
        return text

    if retry:
        text = base(True)
        if prompt_fits(system, all_files(text), ep, reserve=reserve):
            return all_files(text), trimmed
        trimmed.append("retry history")
    text = base(False)
    if plan_text == plan and not prompt_fits(system, text, ep, reserve=reserve):
        plan_text = condense_plan(plan, step)
        trimmed.append(f"plan text outside step {step}")
        text = base(False)
    return fitted_files(text), trimmed


def _ledger_outcome(
    *,
    task: str,
    out: str | None,
    ep,
    verify_exit: int | None,
    scope_verdict: str | None,
    metrics_ledger: Path | None,
    task_slug: str | None,
    sink: dict | None = None,
) -> None:
    """Append claimed-vs-actual row; never raise into the orchestrator loop.

    When ``sink`` is given the row is *held* rather than written: the caller
    finishes it later via :func:`_flush_outcome`. The orchestrated path needs
    this because a task's role verdict is only known after ``execute_task``
    returns — writing at the verify step would score a role-violating run as an
    accurate claim.
    """
    if metrics_ledger is None:
        return
    fields = dict(
        output=out,
        verify_exit=verify_exit,
        model=getattr(ep, "model", None) or getattr(ep, "name", "unknown"),
        tier=getattr(ep, "tier", None) or "unknown",
        task=task,
        ledger_path=metrics_ledger,
        scope_verdict=scope_verdict,
        endpoint=getattr(ep, "name", None),
        task_slug=task_slug,
    )
    if sink is not None:
        sink.clear()
        sink.update(fields)
        return
    try:
        record_task_outcome(**fields)
    except OSError as exc:
        print(f"[metrics] failed to write outcome ledger: {exc}", file=sys.stderr)


def _flush_outcome(sink: dict, *, role_verdict: str | None) -> None:
    """Write a held outcome row, stamped with the role verdict main() computed."""
    if not sink:
        return  # nothing recorded (no ledger, or the task never reached a record point)
    try:
        record_task_outcome(role_verdict=role_verdict, **sink)
    except OSError as exc:
        print(f"[metrics] failed to write outcome ledger: {exc}", file=sys.stderr)
    finally:
        sink.clear()


_ROUTE_TIER_RE = re.compile(r"^[\s`*]*(small|mid|reasoner|frontier)\b", re.IGNORECASE)


def task_effort(task: str, plan: str) -> str | None:
    """Reasoning effort for a Steps row, from the tier in its ``Route to`` cell.

    None (no preference) when the table has no final ``Route to`` column or the
    cell does not start with a tier name.
    """
    if not re.search(r"^\|.*\|\s*Route to\s*\|\s*$", plan, re.MULTILINE | re.IGNORECASE):
        return None
    m = _ROUTE_TIER_RE.match(task.rstrip(" |").rsplit("|", 1)[-1])
    if not m:
        return None
    from plan_select import TIER_EFFORT

    return TIER_EFFORT[m.group(1).lower()][0]


def pick_endpoint(fleet, role: str, effort: str | None):
    """``fleet.pick``, passing *effort* only when there is one."""
    return fleet.pick(role) if effort is None else fleet.pick(role, effort=effort)


def ranked_effort(fleet, effort: str | None) -> str | None:
    """*effort*, or None when no operator list ranks a usable executor for it.

    Otherwise every task shares one try order, so round-robin picks and
    ``--no-failover`` behave as if no effort had been asked for.
    """
    ranks = getattr(fleet, "ranks_effort", None)
    if effort is None or ranks is None or ranks(effort):
        return effort
    return None


def _fit_refuse_or_escalate(ep, plan: str, fleet):
    """If *ep* is underqualified for the plan Preferred, hop up or refuse.

    Returns ``(hop_endpoint_or_None, refuse_message_or_None)``.
    """
    from plan_select import Fit, Worker, classify_fit, preferred_from_plan_text

    pref = preferred_from_plan_text(plan)
    fit = classify_fit(Worker(ep.name, endpoint_fit_tier(ep)), pref)
    if fit is not Fit.UNDERQUALIFIED:
        return None, None
    current = endpoint_fit_tier(ep)
    try:
        idx = FIT_TIER_LADDER.index(current)
    except ValueError:
        idx = 0
    for higher in FIT_TIER_LADDER[idx + 1 :]:
        alt = pick_escalation_endpoint(fleet, higher)
        if alt is None:
            continue
        alt_fit = classify_fit(Worker(alt.name, endpoint_fit_tier(alt)), pref)
        if alt_fit is not Fit.UNDERQUALIFIED:
            return alt, None
    return None, (
        f"underqualified: {ep.name} ({current}) vs Preferred {pref!r} "
        f"— no mid-or-higher endpoint; --insist to override"
    )


# Added to every executor prompt when a resume follows an explore-only run: an
# identical retry would repeat the same miss.
NO_TOOLS_RETRY_NOTE = (
    "RETRY NOTE: the previous run ended with explore-only replies and no patch. "
    "You have no tools: you cannot run commands or open files. Answer with a "
    "patch built from the text in this prompt, or name the file you are missing."
)


def execute_task(task: str, plan: str, fleet: Fleet, verify_cmd: str | None,
                 hold_on_fail: bool, insist: bool = False,
                 scope: ScopeConfig | None = None,
                 metrics_ledger: Path | None = None,
                 task_slug: str | None = None,
                 outcome_sink: dict | None = None,
                 transcript_root: Path | None = None,
                 worktree: Path | None = None,
                 retry_note: str = "",
                 step: int = 1,
                 effort: str | None = None,
                 check: str | None = None,
                 max_attempts: int = MAX_ATTEMPTS,
                 deadline: float | None = None,
                 chats: dict[str, int] | None = None) -> dict:
    """Up to *max_attempts* (never more than ``MAX_ATTEMPTS``) chats on one endpoint.

    *chats* counts this step's chats per endpoint actually called (a fit hop or a
    ledger escalation may call a different one than was picked). It is updated in
    place, and an endpoint that already had ``MAX_ATTEMPTS`` chats on this step is
    never called again (mythos-core rule 6).

    *deadline* (epoch seconds) is the run's time budget: no attempt starts after
    it, and each call's timeout is cut to what is left. A request error ends the
    task as ``failed-transport`` at once — the client already retried it, so the
    caller moves to the next endpoint instead.
    """
    effort = effort or task_effort(task, plan)
    max_attempts = max(1, min(MAX_ATTEMPTS, max_attempts))
    if task_touches_denied_plans(task) and not insist:
        msg = (
            "EXECUTOR write-deny: task Touches `.plans/**`; escalate before chat"
        )
        print(f"[role] {msg}", file=sys.stderr)
        return {
            "task": task,
            "status": "escalate",
            "attempts": 1,
            "suggestion": msg,
            "message": msg,
        }
    system = load_prompt("anchor/system-prompts/mythos-core.md")
    history: list[str] = []
    last_ep = None
    last_out: str | None = None
    recorded = False
    check_failure: dict | None = None
    end_status: str | None = None  # out-of-time / failed-transport cut the loop short
    dead_endpoint: str | None = None
    attempt = 0
    tid = task_id_for(task, slug=task_slug)
    fit_tiers = available_fit_tiers(fleet)
    for attempt in range(1, max_attempts + 1):
        if deadline is not None and time.time() >= deadline:
            history.append("BUDGET: the run's time budget is spent")
            end_status = "out-of-time"
            attempt -= 1
            break
        ep = pick_endpoint(fleet, "executor", effort)
        last_ep = ep
        escalation_suffix = ""

        if not insist:
            hop, refuse = _fit_refuse_or_escalate(ep, plan, fleet)
            if refuse is not None:
                print(f"[fit] refuse {refuse}", file=sys.stderr)
                return {
                    "task": task,
                    "status": "refused-fit",
                    "attempts": 0,
                    "message": refuse,
                }
            if hop is not None:
                print(
                    f"[fit] escalate {ep.name} → {hop.name} ({endpoint_fit_tier(hop)})",
                    file=sys.stderr,
                )
                ep = hop
                last_ep = ep

        # Harness-enforced stop condition (mythos-core rule 6, mirrored harness-side):
        # a persistent ledger check, not an in-memory attempt count, so a resumed
        # invocation still refuses a third dispatch to a model that already failed
        # this task twice — the model's own attempt-counting is a backstop, not this.
        #
        # This re-checks should_stop after EVERY hop, not just once against the base
        # tier: fleet.pick("executor") always returns the same base-tier endpoint, so
        # checking only that endpoint would forget an escalated tier's own failures on
        # the next invocation and re-escalate the same one hop forever, never reaching
        # a tier that is itself exhausted. The ladder is strictly monotone
        # (target_tier is always one rung higher), so this always terminates.
        if metrics_ledger is not None:
            ledger_rows = load_outcomes(metrics_ledger)
            while True:
                decision = should_stop(tid, endpoint_model_name(ep), ledger_rows,
                                       tier=endpoint_fit_tier(ep), tier_ladder=fit_tiers)
                if decision.action == "continue":
                    break
                if decision.action == "human-report":
                    report = render_human_report(task, decision.evidence)
                    print(f"[stop] human-report: {decision.reason}", file=sys.stderr)
                    return {"task": task, "status": "human-report", "attempts": attempt,
                            "message": decision.reason, "report": report}
                escalated = pick_escalation_endpoint(fleet, decision.target_tier)
                if escalated is None:
                    print(f"[stop] escalate-tier to '{decision.target_tier}' requested but no "
                          "such endpoint is configured — reporting up instead", file=sys.stderr)
                    return {"task": task, "status": "escalate", "attempts": attempt,
                            "message": decision.reason, "target_tier": decision.target_tier}
                print(f"[stop] {decision.reason} -> {escalated.name} ({decision.target_tier})",
                      file=sys.stderr)
                ep = escalated
                last_ep = ep
                escalation_suffix = escalation_directive(decision)

        if chats is not None and chats.get(ep.name, 0) >= MAX_ATTEMPTS:
            history.append(f"STOP: {ep.name} already had {MAX_ATTEMPTS} attempts at this step")
            end_status = "escalate"  # never "hold": the next endpoint may still try
            attempt -= 1
            break

        print(f"[exec {attempt}/{max_attempts}] {ep.name}: {task[:70]}", file=sys.stderr)
        tree = worktree if worktree is not None else (scope.root if scope is not None else None)
        before_fp = worktree_fingerprint(tree) if tree is not None else None
        retry = (f"\n\n{retry_note}" if retry_note else "") + (
            f"\n\nPREVIOUS ATTEMPT FAILED. Verbatim failure output:\n{history[-1]}"
            if history else "")
        touches: FileSet | None = None
        context: FileSet | None = None
        if tree is not None:
            touched = parse_task_touches(task)
            bodies, omitted = read_touches_files(
                Path(tree), touched, per_file_chars=TOUCHES_READ_CHARS,
            )
            touch_symbols = parse_plan_context_symbols(plan)
            changes = step_changes(task, plan, Path(tree))
            planned: dict[str, list[str]] = {}
            for change in changes:
                names = planned.setdefault(_norm_rel(change.path), [])
                if change.symbol:
                    names.append(change.symbol.removesuffix("()"))
            bodies = [
                (rel, _excerpt_touches_body(
                    rel, text, task, touch_symbols.get(rel), planned.get(rel),
                ))
                for rel, text in bodies
            ]
            touches = (bodies, omitted)
            skip = {_norm_rel(t) for t in touched}
            ctx_paths = parse_plan_context_paths(plan, exclude=touched) + [
                _norm_rel(c.path) for c in changes
                if c.action != "add" and _norm_rel(c.path) not in skip
            ]
            # Read whole, so a symbol far down is still found; cap what is sent.
            ctx_bodies, ctx_omitted = read_touches_files(
                Path(tree), _dedupe_paths(ctx_paths), per_file_chars=TOUCHES_READ_CHARS,
            )
            ctx_symbols = parse_plan_context_symbols(plan)
            ctx_bodies = [
                (rel, _cap_chars(excerpt_context_file(
                    text, task, ctx_symbols.get(rel), priority=planned.get(rel), path=rel,
                ), PER_FILE_INJECT_CHARS))
                for rel, text in ctx_bodies
            ]
            context = (ctx_bodies, ctx_omitted)
        reply = reply_reserve(ep, EXECUTOR_MAX_TOKENS)
        prompt, trimmed = assemble_executor_prompt(
            system=system, plan=plan, task=task, step=step, ep=ep, reserve=reply,
            edit_format=tree is not None, retry=retry, escalation=escalation_suffix,
            touches=touches, context=context,
        )
        if trimmed:
            print(f"[budget] {ep.name}: trimmed {'; '.join(trimmed)}", file=sys.stderr)

        # Budget gate: refuse dispatch rather than truncate when the prompt already
        # exceeds this endpoint's serving ceiling — a decomposition error, not
        # something a retry fixes. The handoff directive is measured here too: it is
        # appended below, and sizing the check without it let a prompt that "fits"
        # dispatch over the ceiling this module promises never to exceed.
        pressure = budget_pressure(system + prompt, ep, reserve=reply)
        directive = (handoff_directive(pressure)
                     if pressure is not None and pressure >= HANDOFF_THRESHOLD else "")
        ok, budget_msg = check_budget(system + prompt + directive, ep, reserve=reply)
        if not ok:
            print(f"[budget] rejected: {budget_msg}", file=sys.stderr)
            return {"task": task, "status": "failed-budget", "attempts": attempt,
                    "message": budget_msg}

        # Approaching (but not over) the ceiling: instruct a handoff rather than
        # letting the executor discover mid-answer that it has no room left.
        if directive:
            print(f"[budget] {ep.name} at ~{pressure:.0%} of ceiling — handoff directive attached",
                  file=sys.stderr)
            prompt += directive

        chat_kw: dict = {}
        if deadline is not None:
            chat_kw["timeout"] = call_timeout(ep, deadline)
        if chats is not None:
            chats[ep.name] = chats.get(ep.name, 0) + 1
        meta = ("trimmed: " + ", ".join(trimmed)) if trimmed else ""
        try:
            out = ep.chat([{"role": "system", "content": system},
                           {"role": "user", "content": prompt}],
                          max_tokens=EXECUTOR_MAX_TOKENS, **chat_kw)
        except RequestOverBudget as exc:
            if chats is not None:
                chats[ep.name] -= 1  # never sent: not an attempt on this endpoint
            print(f"[budget] rejected: {exc}", file=sys.stderr)
            return {"task": task, "status": "failed-budget", "attempts": attempt,
                    "message": str(exc)}
        except requests.exceptions.RequestException as exc:
            if transcript_root is not None:
                archive_transcript(transcript_root, task_id=tid, attempt=attempt,
                                   ep_name=ep.name, out="",
                                   call=format_call(getattr(ep, "last_call", None)), note=meta)
            print(f"[exec] {ep.name}: request failed, moving on: {exc}", file=sys.stderr)
            history.append(f"TRANSPORT: {ep.name}: {str(exc)[:300]}")
            end_status = "failed-transport"
            dead_endpoint = ep.name
            break
        except EmptyAssistantText as exc:
            # HTTP 200 with no text (finish_reason=length): a failed attempt, not a
            # crash that discards every other task's result in this run.
            print(f"[exec] {ep.name}: empty reply, not retrying blindly: {exc}", file=sys.stderr)
            history.append(f"NOOP: empty reply from {ep.name} ({str(exc)[:120]})")
            continue
        last_out = out
        after_chat_fp = worktree_fingerprint(tree) if tree is not None else None

        # Full raw transcript archived for post-mortem before anything crosses
        # back to the coordinator — the coordinator itself only ever sees
        # relay_text(out) (the extracted footer, or a capped fallback) below.
        if transcript_root is not None:
            archive_transcript(transcript_root, task_id=tid, attempt=attempt,
                               ep_name=ep.name, out=out,
                               call=format_call(getattr(ep, "last_call", None)), note=meta)

        # A handoff is a planned outcome, not a malformed result — check for it
        # before the footer gate, which a handoff deliberately does not satisfy.
        # A handoff that is not dispatchable (vague Remaining, no Verify by) gets
        # exactly one corrective retry via the normal attempt loop, then escalates.
        # A handoff has no '## Result' footer by design, so output carrying both is a
        # finished result that happens to quote the template (e.g. a task whose job is
        # to edit it) — not a handoff. Without this guard such a task burns every
        # window and escalates with its verify command never run.
        if looks_like_handoff(out) and not has_required_footer(out):
            try:
                parsed = parse_handoff(out)
            except HandoffError as exc:
                print(f"[handoff] rejected: {exc}", file=sys.stderr)
                history.append(str(exc))
                continue
            print(f"[handoff] {ep.name}: {len(parsed.done)} done, "
                  f"{len(parsed.remaining)} remaining", file=sys.stderr)
            return {"task": task, "status": "handoff", "attempts": attempt,
                    "handoff": parsed, "output": relay_text(out)}

        # Fit check (mythos-core rules 10–11): dual-axis, bidirectional — power
        # too-hard (ESCALATE), power too-easy (DOWNGRADE), or specialty (REROUTE).
        # Honor a bare first line *or* a token after rule 13's preflight instead
        # of burning attempts, unless the operator ran with --insist.
        _fit_line = fit_gate_line(out)
        if _fit_line:
            suggestion = _fit_line[:300]
            _fit_upper = _fit_line.upper()
            if _fit_upper.startswith("SUGGEST-DOWNGRADE"):
                kind = "downgrade"
            elif _fit_upper.startswith("SUGGEST-REROUTE"):
                kind = "re-route"
            else:
                kind = "escalation"
            if not insist:
                print(f"[fit] {ep.name} suggests {kind}: {suggestion}", file=sys.stderr)
                status = "hold" if hold_on_fail else "escalate"
                _ledger_outcome(
                    task=task, out=relay_text(out), ep=ep, verify_exit=None,
                    scope_verdict=None, metrics_ledger=metrics_ledger, sink=outcome_sink,
                    task_slug=task_slug,
                )
                recorded = True
                return {"task": task, "status": status, "attempts": attempt,
                        "suggestion": suggestion, "history": history}
            history.append(
                f"Your previous output was a fit gate ({suggestion[:80]}…). "
                "The operator insists you proceed at this tier/profile: stay strictly "
                "in scope, mark shaky output (unverified), and do not SUGGEST-ESCALATE, "
                "SUGGEST-DOWNGRADE, or SUGGEST-REROUTE again."
            )
            continue

        applyable = reply_has_applyable(out)
        if not applyable and is_explore_only_reply(out):
            # Rule-13 / fake-shell explore: the second attempt was the same
            # checklist. Fail closed once instead of FORMAT-retry theatre.
            print(f"[apply] {ep.name}: explore-only reply, not retrying", file=sys.stderr)
            history.append(
                "NOOP: explore-only reply (preflight / fake shell, no patch); "
                "not retrying FORMAT"
            )
            break
        if not applyable:
            if not extract_footer(out).ok:
                history.append(
                    "FORMAT: output missing one or more required footer sections "
                    "('## Result' / '## How to verify' / '## Deferred / concerns')"
                )
                continue
            if result_is_placeholder(out):
                history.append(
                    "FORMAT: ## Result is empty, checkbox-only, or a stall phrase "
                    "(will produce / let me examine / TODO implement); implement the "
                    "task or fail — do not claim work that has not happened"
                )
                continue

        if tree is not None:
            try:
                apply_reply(out, Path(tree))
            except NoApplyableHunks as exc:
                if before_fp is not None and after_chat_fp == before_fp:
                    print(f"[apply] {ep.name}: {exc}", file=sys.stderr)
                    history.append(
                        f"NOOP: {exc}; include a unified diff or a whole-file fence "
                        f"for files you change"
                    )
                    continue
            except ApplyError as exc:
                print(f"[apply] {ep.name}: {exc}", file=sys.stderr)
                history.append(f"APPLY: {exc}")
                try:
                    saved = save_rejected_patch(
                        Path(tree), task_slug or "goal", step, attempt, out, str(exc),
                    )
                    print(f"[apply] rejected patch saved: {saved}", file=sys.stderr)
                except OSError as save_exc:
                    print(f"[apply] could not save rejected patch: {save_exc}", file=sys.stderr)
                continue

        after_fp = worktree_fingerprint(tree) if tree is not None else None

        if before_fp is not None and after_fp is not None and after_fp == before_fp:
            print(f"[noop] {ep.name}: worktree unchanged after chat", file=sys.stderr)
            history.append(
                "NOOP: worktree is byte-identical to before this attempt; "
                "include a unified diff or a whole-file fence, or fail — a "
                "passing verify on an unchanged tree is not success"
            )
            continue

        # Scope gate (mythos-core rule 7, machine-enforced): reject any change
        # outside the task spec's ## Files in scope BEFORE running tests. A scope
        # violation is not a retryable failure — widening scope is the planner's
        # call, so route it straight back rather than burning another attempt.
        scope_label: str | None = None
        if scope is not None:
            try:
                verdict = enforce_config(scope)
            except ScopeError as exc:
                print(f"[scope] could not check scope: {exc}", file=sys.stderr)
                status = "hold" if hold_on_fail else "escalate"
                history.append(f"SCOPE: could not determine worktree changes: {exc}")
                _ledger_outcome(
                    task=task, out=relay_text(out), ep=ep, verify_exit=None,
                    scope_verdict="error", metrics_ledger=metrics_ledger, sink=outcome_sink,
                    task_slug=task_slug,
                )
                recorded = True
                return {"task": task, "status": status, "attempts": attempt,
                        "history": history}
            if not verdict.ok:
                print(f"[scope] rejected: {', '.join(verdict.offending)}", file=sys.stderr)
                _ledger_outcome(
                    task=task, out=relay_text(out), ep=ep, verify_exit=None,
                    scope_verdict="fail", metrics_ledger=metrics_ledger, sink=outcome_sink,
                    task_slug=task_slug,
                )
                recorded = True
                return {"task": task, "status": "failed-scope", "attempts": attempt,
                        "offending": list(verdict.offending), "message": verdict.message,
                        "output": relay_text(out)}
            scope_label = "pass"

        verify_exit: int | None = None
        if verify_cmd:
            ok, log = run_cmd(verify_cmd)
            if not ok:
                history.append(log)
                # Final attempt records the failed verify; intermediate retries
                # keep trying so we do not double-count one task as many outcomes.
                if attempt >= max_attempts:
                    _ledger_outcome(
                        task=task, out=relay_text(out), ep=ep, verify_exit=1,
                        scope_verdict=scope_label, metrics_ledger=metrics_ledger, sink=outcome_sink,
                        task_slug=task_slug,
                    )
                    recorded = True
                continue
            verify_exit = 0

        status = "ok"
        checked: dict | None = None
        if check is not None:
            checked = run_step_check(check, tree)
            if checked["status"] == "failed":
                print(f"[verify] step {step} failed", file=sys.stderr)
                check_failure = checked
                history.append(f"VERIFY: this step's check failed.\n{checked['log']}")
                if attempt >= max_attempts:
                    _ledger_outcome(
                        task=task, out=relay_text(out), ep=ep, verify_exit=1,
                        scope_verdict=scope_label, metrics_ledger=metrics_ledger,
                        sink=outcome_sink, task_slug=task_slug,
                    )
                    recorded = True
                continue
            check_failure = None
            if checked["status"] == "passed":
                verify_exit = 0
            else:
                status = "unverified"
                print(f"[verify] step {step} unverified: {checked['log']}", file=sys.stderr)

        # With nothing run, record claim vs unknown actual (exit None).
        _ledger_outcome(
            task=task, out=relay_text(out), ep=ep, verify_exit=verify_exit,
            scope_verdict=scope_label, metrics_ledger=metrics_ledger, sink=outcome_sink,
            task_slug=task_slug,
        )
        recorded = True
        result = {"task": task, "status": status, "attempts": attempt, "output": relay_text(out)}
        if checked is not None:
            result["verify"] = checked
        return result

    if end_status is not None and check_failure is None:
        status = end_status
    elif check_failure is not None:
        status = "hold" if hold_on_fail else "failed-verify"
    elif any(h.startswith("NOOP:") for h in history):
        status = "failed-noop"
    elif hold_on_fail:
        status = "hold"
    else:
        status = "escalate"
    # Exhausted retries (format failures, etc.) — record once if not already.
    if not recorded and last_ep is not None:
        _ledger_outcome(
            task=task, out=relay_text(last_out), ep=last_ep, verify_exit=None,
            scope_verdict=None, metrics_ledger=metrics_ledger, sink=outcome_sink,
            task_slug=task_slug,
        )
    result = {"task": task, "status": status, "attempts": attempt, "history": history}
    if check_failure is not None:
        result["verify"] = check_failure
    if dead_endpoint is not None:
        result["dead_endpoint"] = dead_endpoint
    return result


def execute_with_continuations(task: str, plan: str, fleet: Fleet, verify_cmd: str | None,
                               hold_on_fail: bool, insist: bool = False,
                               scope: ScopeConfig | None = None,
                               metrics_ledger: Path | None = None,
                               task_slug: str | None = None,
                               outcome_sink: dict | None = None,
                               max_respawns: int = MAX_RESPAWNS,
                               events: list[dict] | None = None,
                               transcript_root: Path | None = None,
                               worktree: Path | None = None,
                               retry_note: str = "",
                               step: int = 1,
                               check: str | None = None,
                               max_attempts: int = MAX_ATTEMPTS,
                               deadline: float | None = None,
                               chats: dict[str, int] | None = None) -> dict:
    """Run one task, respawning fresh contexts from handoffs up to the cap.

    Each continuation is a *new* context seeded with the handoff — never a longer
    conversation, which is the failure this whole mechanism exists to avoid. The
    cap is the orchestrator's, not the model's: a task that hands off more times
    than ``max_respawns`` is reported as a decomposition error for the planner
    rather than respawned again.
    """
    spec = task
    in_scope = tuple(scope.in_scope) if scope is not None else ()
    history: Handoff | None = None
    windows: list[dict] = []
    # A continuation spec is not a Steps row: take the effort from the original.
    effort = task_effort(task, plan)

    def log(event: str, **details) -> None:
        if events is not None:
            log_event(events, event, **details)

    for window in range(max_respawns + 1):
        result = execute_task(
            spec, plan, fleet, verify_cmd, hold_on_fail, insist, scope,
            metrics_ledger=metrics_ledger, task_slug=task_slug,
            outcome_sink=outcome_sink, transcript_root=transcript_root,
            worktree=worktree, retry_note=retry_note, step=step, effort=effort,
            check=check, max_attempts=max_attempts, deadline=deadline, chats=chats,
        )
        if result["status"] != "handoff":
            if windows:
                result["windows"] = window + 1
                result["handoffs"] = windows
            return result

        history = accumulate(history, result["handoff"])
        windows.append({"window": window + 1,
                        "done": list(result["handoff"].done),
                        "remaining": [item.title for item in history.remaining]})
        log("handoff", window=window + 1, remaining=len(history.remaining))

        if window >= max_respawns:
            message = (
                f"HANDOFF CAP: task still incomplete after {window + 1} context windows "
                f"({max_respawns} respawns, the maximum). A task that cannot finish in "
                "this many windows is decomposed wrong — send it back to the planner to "
                "split rather than respawning a third continuation."
            )
            print(f"[handoff] {message}", file=sys.stderr)
            log("handoff-cap-reached", windows=window + 1)
            return {"task": task, "status": "hold" if hold_on_fail else "escalate",
                    "attempts": result["attempts"], "message": message,
                    "windows": window + 1, "handoffs": windows}

        try:
            spec = build_continuation(task, history, window=window + 2, in_scope=in_scope)
        except HandoffError as exc:
            # Scope widening smuggled into remaining work: the planner owns that
            # decision, so stop rather than dispatch a continuation that grew.
            print(f"[handoff] {exc}", file=sys.stderr)
            log("handoff-scope-refused", window=window + 1)
            return {"task": task, "status": "hold" if hold_on_fail else "escalate",
                    "attempts": result["attempts"], "message": str(exc),
                    "windows": window + 1, "handoffs": windows}

    raise AssertionError("unreachable: loop returns on every path")  # pragma: no cover


class PinExecutorFleet:
    """``pick('executor')`` is pinned; planner/critic/tuner stay on *inner*."""

    def __init__(self, inner: Fleet, executor: Endpoint):
        self._inner = inner
        self._executor = executor

    def pick(self, role: str, effort: str | None = None) -> Endpoint:
        if role == "executor":
            return self._executor
        return pick_endpoint(self._inner, role, effort)

    def __getattr__(self, name: str):
        return getattr(self._inner, name)


def executor_try_order(
    fleet: Fleet, *, endpoint: str | None, no_failover: bool,
    effort: str | None = None,
) -> list[Endpoint]:
    """First executor, then remaining healthy executor-role candidates.

    ``--endpoint`` is the first try, not a pin of every role. ``--no-failover``
    keeps a single try. Fake fleets without ``executor_candidates`` stay
    one-shot (``pick('executor')``). *effort* puts the operator's list for
    that level ahead of role order (after ``--endpoint``).
    """
    order: list[Endpoint] = []
    seen_names: set[str] = set()
    seen_models: set[tuple[str, str]] = set()

    def _add(ep: Endpoint) -> None:
        key = (
            (getattr(ep, "base_url", None) or "").rstrip("/"),
            getattr(ep, "model", None) or "",
        )
        if ep.name in seen_names:
            return
        if key != ("", "") and key in seen_models:
            return
        order.append(ep)
        seen_names.add(ep.name)
        if key != ("", ""):
            seen_models.add(key)

    if endpoint:
        _add(fleet.lookup(endpoint))
    if no_failover:
        return order or [pick_endpoint(fleet, "executor", effort)]
    extras = []
    if hasattr(fleet, "executor_candidates"):
        extras = list(
            fleet.executor_candidates() if effort is None
            else fleet.executor_candidates(effort=effort)
        )
    for ep in extras:
        _add(ep)
    if not order:
        _add(pick_endpoint(fleet, "executor", effort))
    return order


# The diff the critic sees is cut to this many characters (file list kept whole).
REVIEW_DIFF_CHARS = 24000
# Anchor's own run bookkeeping (ledgers, transcripts, patches) is not the run's work.
_REVIEW_EXCLUDE = ":(exclude)var"


def _git_out(root: Path | str, *args: str) -> str | None:
    try:
        p = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                           text=True, errors="replace", timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    # `diff --no-index` exits 1 when the files differ; that is its normal answer.
    return p.stdout if p.returncode in (0, 1) else None


def run_changes(root: Path | str, base: str | None) -> tuple[list[str], str]:
    """Files this run changed since *base*, and their diff (bounded).

    Tracked changes are diffed from the run's starting commit, so work a step
    committed still counts; untracked new files are diffed as additions.
    ``([], "")`` outside git or without a base.
    """
    if not base:
        return [], ""
    names = _git_out(root, "diff", "--name-only", base, "--", ".", _REVIEW_EXCLUDE)
    untracked = _git_out(root, "ls-files", "--others", "--exclude-standard",
                         "--", ".", _REVIEW_EXCLUDE)
    if names is None or untracked is None:
        return [], ""
    new = [u.strip() for u in untracked.splitlines() if u.strip()]
    files = sorted({n.strip() for n in names.splitlines() if n.strip()} | set(new))
    parts = [_git_out(root, "diff", base, "--", ".", _REVIEW_EXCLUDE) or ""]
    for rel in new:
        parts.append(_git_out(root, "diff", "--no-index", "--", "/dev/null", rel) or "")
    diff = "".join(parts)
    if len(diff) > REVIEW_DIFF_CHARS:
        diff = (diff[:REVIEW_DIFF_CHARS]
                + f"\n[diff truncated: {len(diff) - REVIEW_DIFF_CHARS} more characters; "
                  "the file list above is complete]\n")
    return files, diff


def review_evidence(root: Path | str | None, base: str | None) -> str:
    """The CHANGED FILES and DIFF sections of the critic's prompt."""
    files, diff = run_changes(root, base) if root is not None else ([], "")
    if not files:
        return ("CHANGED FILES: none (the run left no file changes in the worktree; "
                "judge the results on that basis)")
    listing = "\n".join(f"- {f}" for f in files)
    return f"CHANGED FILES:\n{listing}\n\nDIFF:\n```diff\n{diff.rstrip()}\n```"


def _result_summary(r: dict) -> str:
    text = f"### {r['task']}\nstatus={r['status']}\n{r.get('output', '')[:2000]}"
    verify = r.get("verify")
    if verify:
        cell = f" by `{verify['cell']}`" if verify.get("cell") else ""
        text += (f"\nVERIFY ({verify['status']}){cell}:\n"
                 f"{(verify.get('log') or '')[-VERIFY_OUTPUT_CHARS:]}")
    return text


def review(goal: str, plan: str, results: list[dict], fleet: Fleet, *,
           root: Path | str | None = None, base: str | None = None) -> str:
    ep = fleet.pick("critic")
    print(f"[review] {ep.name}", file=sys.stderr)
    summary = "\n\n".join(_result_summary(r) for r in results)
    evidence = review_evidence(root, base)
    return ep.chat(
        [{"role": "system", "content": load_prompt("anchor/system-prompts/mythos-core.md")
          + "\nYou are the critic. Review only; do not fix. Use the review template."},
         {"role": "user", "content": f"TEMPLATE:\n{load_prompt('anchor/templates/review.md')}\n\n"
                                      f"GOAL: {goal}\n\nPLAN:\n{plan}\n\nRESULTS:\n{summary}"
                                      f"\n\n{evidence}"}],
        thinking=True, max_tokens=8192)


STEP_ATTEMPTS_ENV = "ANCHOR_WORK_STEP_ATTEMPTS"
DEFAULT_STEP_ATTEMPTS = 6
# A step that ends with one of these stops trying other endpoints: retrying
# elsewhere cannot fix an out-of-scope edit, and hold hands it up. A human-report
# is about one endpoint's record on this task, so the next endpoint still tries.
STEP_STOP_STATUSES = HARD_STOP_STATUSES | {"hold"}


def default_step_attempts(env: dict[str, str] | None = None) -> int:
    raw = (os.environ if env is None else env).get(STEP_ATTEMPTS_ENV, "").strip()
    try:
        return max(1, int(raw)) if raw else DEFAULT_STEP_ATTEMPTS
    except ValueError:
        return DEFAULT_STEP_ATTEMPTS


def retry_note_after(result: dict, base_note: str) -> str:
    """What the next endpoint is told about this step's last failure."""
    history = result.get("history") or []
    reason = ((result.get("verify") or {}).get("log")
              or (history[-1] if history else "")
              or result.get("message") or result.get("status", ""))
    parts = [base_note] if base_note else []
    if NO_TOOLS_RETRY_NOTE not in parts and any("explore-only" in h for h in history):
        parts.append(NO_TOOLS_RETRY_NOTE)
    parts.append("ANOTHER MODEL ALREADY FAILED THIS STEP. What went wrong last time:\n"
                 + _cap_chars(str(reason), VERIFY_OUTPUT_CHARS))
    return "\n\n".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--goal", help="what to accomplish")
    ap.add_argument("--context", default="", help="file with codebase/context notes")
    ap.add_argument(
        "--plan-file",
        help="skip planning; use this plan (ready path under .plans/bugs|features preferred)",
    )
    ap.add_argument("--verify", help="shell command that must pass after each task")
    ap.add_argument("--hold-on-fail", action="store_true",
                    help="detached mode: hold failed tasks for later instead of escalating")
    ap.add_argument("--insist", action="store_true",
                    help="override workers' SUGGEST-ESCALATE / SUGGEST-DOWNGRADE / "
                         "SUGGEST-REROUTE fit checks and make them proceed")
    ap.add_argument(
        "--force-run",
        action="store_true",
        help="run executor chats even if feature/<slug> already diffs this plan's Touches",
    )
    ap.add_argument("--scope-spec",
                    help="task-spec markdown with '## Files in scope'; changes outside it "
                         "are rejected before --verify runs")
    ap.add_argument("--worktree", default=".",
                    help="worktree root for scope checks (default: cwd)")
    ap.add_argument("--out", default="orchestration_run.json")
    ap.add_argument("--registry", default=None)
    ap.add_argument(
        "--endpoint",
        default=None,
        help="first executor try (named registry row). Remaining healthy "
             "executor-role endpoints are failover unless --no-failover. "
             "Does not pin planner/critic.",
    )
    ap.add_argument(
        "--no-tools-retry",
        action="store_true",
        help="tell the executor it has no tools and must answer with a patch "
             "(anchor work adds this when resuming after an explore-only run)",
    )
    ap.add_argument(
        "--no-failover",
        action="store_true",
        help="do not try the next executor after a 0-ok pass (keep --endpoint "
             "as the only executor)",
    )
    ap.add_argument(
        "--metrics-ledger",
        default=None,
        help="JSONL path for claimed-vs-actual outcomes "
             "(default: <worktree>/var/fleet-metrics/outcomes.jsonl; "
             "pass empty string to disable)",
    )
    ap.add_argument(
        "--max-respawns", type=lambda v: max(0, int(v)), default=MAX_RESPAWNS,
        help=f"continuation windows allowed after a handoff (default: {MAX_RESPAWNS}; "
             "0 disables continuations and escalates on the first handoff)",
    )
    ap.add_argument(
        "--task-slug",
        default=None,
        help="optional slug prefix for outcome task_id (defaults from --plan-file stem)",
    )
    ap.add_argument(
        "--transcripts",
        default=None,
        help="root dir for archived per-task raw transcripts "
             "(default: <worktree>/var/task-transcripts/; pass empty string to disable)",
    )
    ap.add_argument(
        "--step-attempts", type=lambda v: max(1, int(v)), default=default_step_attempts(),
        help="chats one plan step may use across endpoints before the run stops "
             f"(two per endpoint; default: ${STEP_ATTEMPTS_ENV} or {DEFAULT_STEP_ATTEMPTS})",
    )
    ap.add_argument(
        "--time-budget", type=float, default=None,
        help="minutes the whole run may take; no attempt starts after it "
             f"(default: ${TIME_BUDGET_ENV} or {DEFAULT_TIME_BUDGET_MINUTES})",
    )
    ap.add_argument(
        "--deadline", type=float, default=None,
        help="epoch seconds the run must stop by (anchor work sets this so "
             "resumed runs share one budget); overrides --time-budget",
    )
    ap.add_argument(
        "--fresh-steps", action="store_true",
        help="ignore the steps an earlier run recorded at this commit: no step is "
             "skipped and every endpoint gets fresh attempts",
    )
    ap.add_argument(
        "--prefer-local",
        action="store_true",
        help="never fall back to NVIDIA Build even if LAN endpoints are down",
    )
    args = ap.parse_args()
    if not args.goal and not args.plan_file:
        ap.error("--goal or --plan-file required")

    fleet_kw: dict = {}
    if args.registry:
        fleet_kw["registry_path"] = args.registry
    if args.prefer_local:
        fleet_kw["prefer_local"] = True
    fleet_kw.setdefault("overlay_root", Path(args.worktree))
    fleet = Fleet(**fleet_kw)
    if args.endpoint:
        try:
            fleet.lookup(args.endpoint)
        except LookupError:
            ap.error(f"no endpoint named {args.endpoint!r} in the registry")
        if args.no_failover:
            pinned = fleet.lookup(args.endpoint)
            fleet.endpoints = [pinned]
            fleet._by_key = {pinned.name: pinned, **{a: pinned for a in pinned.aliases}}
    context = Path(args.context).read_text(encoding="utf-8") if args.context else ""
    root = Path(args.worktree)
    events: list[dict] = []
    violations: list[dict] = []

    def guard(caps, before, extra_deny=()):
        verdict = enforce_role_phase(caps, root, before, events, extra_deny)
        if verdict is not None and not verdict.ok:
            violations.append({"role": verdict.role,
                               "offending": list(verdict.offending),
                               "message": verdict.message})
        return verdict

    if args.metrics_ledger == "":
        metrics_ledger: Path | None = None
    elif args.metrics_ledger:
        metrics_ledger = Path(args.metrics_ledger)
    else:
        metrics_ledger = root / "var" / "fleet-metrics" / "outcomes.jsonl"

    if args.transcripts == "":
        transcript_root: Path | None = None
    elif args.transcripts:
        transcript_root = Path(args.transcripts)
    else:
        transcript_root = root

    task_slug = args.task_slug
    if task_slug is None and args.plan_file:
        task_slug = plan_store.slug_of_path(Path(args.plan_file))

    if args.plan_file:
        plan_path = Path(args.plan_file)
        assert_plan_file_allowed(plan_path)
        plan = plan_path.read_text(encoding="utf-8")
        log_event(events, "plan-loaded", plan_file=args.plan_file)
        try:
            _, absent = plan_changes.check_change_map(plan, root, plan_path.name)
        except plan_changes.ChangeMapError as exc:
            sys.exit(f"change map: {exc}")
        for line in absent:
            log_event(events, "change-map-missing", target=line)
    else:
        log_event(events, "role-start", role="planner")
        before = snapshot_changes(root)
        try:
            plan = make_plan(args.goal, context, fleet)
        except (requests.exceptions.RequestException, EmptyAssistantText,
                RequestOverBudget) as exc:
            sys.exit(f"planner call failed: {exc}")
        guard(PLANNER, before)
    log_event(events, "role-transition", role_from="planner", role_to="executor",
              note="plan approved; executors spawned")

    try:
        tasks = split_tasks(plan)
    except ValueError as exc:
        sys.exit(str(exc))

    landed = [] if args.force_run else already_implemented_paths(root, plan)
    if landed:
        print(
            f"[work] already has {len(landed)} plan file(s) vs integration "
            f"({', '.join(landed)}); skipping --run",
            file=sys.stderr,
        )
        results = [
            {"task": t, "status": "already-present", "attempts": 0} for t in tasks
        ]
        ok = len(results)
        verdict = (
            f"skipped --run: {len(landed)} plan path(s) already on the branch"
        )
        log_event(
            events, "role-transition", role_from="executor", role_to="critic",
            note="skipped; already implemented",
        )
        run = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "goal": args.goal, "plan": plan,
            "results": results, "review": verdict,
            "events": events, "role_violations": violations,
        }
        Path(args.out).write_text(json.dumps(run, indent=2), encoding="utf-8")
        print(f"\n{ok}/{len(results)} tasks ok → {args.out}\n\n{verdict}")
        return

    # Only a plan file's checks are run; a planner's own table is model output.
    checks = step_verify_cells(plan) if args.plan_file else []
    if len(checks) != len(tasks):
        checks = [None] * len(tasks)

    scope = None
    spec_deny: tuple[str, ...] = ()
    if args.scope_spec:
        in_scope, allowed = parse_scope(Path(args.scope_spec).read_text(encoding="utf-8"))
        scope = ScopeConfig(root=root,
                            in_scope=tuple(in_scope), allowed_generated=tuple(allowed))
        try:  # an executor may never edit its own spec
            spec_deny = (str(Path(args.scope_spec).resolve()
                             .relative_to(root.resolve())).replace("\\", "/"),)
        except ValueError:
            spec_deny = ()  # spec lives outside the worktree — unreachable anyway

    deadline = run_deadline(args.deadline, args.time_budget)
    step_attempts = args.step_attempts
    base_note = NO_TOOLS_RETRY_NOTE if args.no_tools_retry else ""
    dead: set[str] = set()  # endpoints a request error took out for this run

    def run_step(step: int, t: str, order: list[Endpoint], chats: dict[str, int]) -> dict:
        """One Steps row: endpoints in try order, two chats each, until it applies.

        *chats* holds this step's chats per endpoint, seeded from earlier runs on
        the same commit, so no endpoint ever gets a third chat at this step.
        """
        earlier = sum(chats.values())
        tried: list[str] = []
        note = base_note
        last: dict | None = None

        def used() -> int:
            return sum(chats.values()) - earlier

        for ep in order:
            if ep.name in dead or chats.get(ep.name, 0) >= MAX_ATTEMPTS:
                continue
            if used() >= step_attempts or budget_spent(deadline):
                break
            print(f"[step {step}] {ep.name} ({used()}/{step_attempts} attempts used)",
                  file=sys.stderr)
            log_event(events, "executor-try", endpoint=ep.name, index=len(tried) + 1, step=step)
            before = snapshot_changes(root)
            outcome_sink: dict = {}
            r = execute_with_continuations(
                t, plan, PinExecutorFleet(fleet, ep), args.verify, args.hold_on_fail,
                args.insist, scope,
                metrics_ledger=metrics_ledger, task_slug=task_slug,
                outcome_sink=outcome_sink, max_respawns=args.max_respawns, events=events,
                transcript_root=transcript_root, worktree=root, retry_note=note,
                step=step, check=checks[step - 1],
                max_attempts=min(step_attempts - used(), MAX_ATTEMPTS - chats.get(ep.name, 0)),
                deadline=deadline, chats=chats,
            )
            if r.get("status") == "human-report":
                report_path = write_human_report(
                    root, task_id=task_id_for(t, slug=task_slug), task_slug=task_slug,
                    report=r["report"],
                )
                r["report_path"] = str(report_path)
                log_event(events, "human-report", path=str(report_path))
            role_verdict = guard(EXECUTOR, before, spec_deny)
            if role_verdict is not None and not role_verdict.ok:
                r["status"] = "failed-role"
                r["role_offending"] = list(role_verdict.offending)
            _flush_outcome(
                outcome_sink,
                role_verdict=None if role_verdict is None else (
                    "pass" if role_verdict.ok else "fail"
                ),
            )
            tried.append(ep.name)
            last = r
            if r.get("dead_endpoint"):
                dead.add(r["dead_endpoint"])
            if r.get("status") in APPLIED_STATUSES or r.get("status") in STEP_STOP_STATUSES:
                break
            note = retry_note_after(r, base_note)
        if last is None:
            spent = budget_spent(deadline)
            last = {
                "task": t, "attempts": 0,
                "status": "out-of-time" if spent else "no-endpoint",
                "message": "the run's time budget is spent" if spent else (
                    "no executor endpoint is left to try at this step (each failed earlier "
                    f"in this run or already had {MAX_ATTEMPTS} attempts at it at this "
                    "commit; commit a fix or rerun with --fresh-steps)"
                ),
            }
        last["endpoints"] = tried
        last["step_attempts"] = used()
        last["chats"] = dict(chats)
        return last

    # One try order per effort level in the plan: the operator's per-effort list
    # can rank different endpoints first for different tasks.
    efforts = [ranked_effort(fleet, task_effort(t, plan)) for t in tasks]
    try:
        orders = {
            e: executor_try_order(
                fleet, endpoint=args.endpoint, no_failover=args.no_failover, effort=e,
            )
            for e in dict.fromkeys(efforts)
        }
    except LookupError as exc:
        ap.error(str(exc))

    ledger = None
    if args.plan_file and task_slug:
        path, head = ledger_path(root, task_slug), git_head(root)
        ledger = StepLedger(path, head=head) if args.fresh_steps else StepLedger.load(
            path, head=head)
    run_base = git_head(root)
    results: list[dict] = []
    stopped_at: int | None = None
    stop_reason = ""
    for step, t in enumerate(tasks, 1):
        check = checks[step - 1]
        if stopped_at is not None:
            results.append({"task": t, "status": "not-run", "attempts": 0,
                            "message": stop_reason})
            continue
        prior = ledger.done(step, t, check) if ledger is not None else None
        if prior is not None and (check is None
                                  or run_step_check(check, root)["status"] != "failed"):
            print(f"[step {step}] done in an earlier run; skipping", file=sys.stderr)
            log_event(events, "step-resumed", step=step)
            results.append({**prior, "resumed": True})
            continue
        chats = ledger.chats(step, t, check) if ledger is not None else {}
        r = run_step(step, t, orders[efforts[step - 1]], chats)
        results.append(r)
        if ledger is not None:
            ledger.record(step, t, check, r)
        if r["status"] not in APPLIED_STATUSES:
            stopped_at = step
            stop_reason = f"not run: step {step} ended {r['status']}"
            print(f"[step {step}] {r['status']} after {r['step_attempts']} attempt(s) on "
                  f"{', '.join(r['endpoints']) or 'no endpoint'}; later steps not run",
                  file=sys.stderr)
    budget = {
        "deadline": deadline, "step_attempts": step_attempts,
        "spent": budget_spent(deadline), "stopped_at": stopped_at, "reason": stop_reason,
    }

    ok = sum(r["status"] == "ok" for r in results)
    applied = any(r["status"] in APPLIED_STATUSES for r in results)
    if not applied:
        statuses = ", ".join(f"{r.get('status')}" for r in results) or "(no tasks)"
        verdict = f"critic skipped: 0/{len(results)} tasks ok; statuses: {statuses}"
        log_event(events, "role-transition", role_from="executor", role_to="critic",
                  note="critic skipped")
        print(f"[review] {verdict}", file=sys.stderr)
    else:
        log_event(events, "role-transition", role_from="executor", role_to="critic",
                  note="execution finished; review starts")
        before = snapshot_changes(root)
        try:
            verdict = review(args.goal or "(plan file)", plan, results, fleet,
                            root=root, base=run_base)
        except (requests.exceptions.RequestException, EmptyAssistantText,
                RequestOverBudget) as exc:
            # The executor work is done and must still be reported: a slow or
            # failing critic is not a reason to lose the run payload.
            verdict = f"critic skipped: the critic call failed ({str(exc)[:200]})"
            print(f"[review] {verdict}", file=sys.stderr)
        guard(CRITIC, before)

    run = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "goal": args.goal, "plan": plan,
           "results": results, "review": verdict, "budget": budget,
           "events": events, "role_violations": violations}
    Path(args.out).write_text(json.dumps(run, indent=2), encoding="utf-8")

    print(f"\n{ok}/{len(results)} tasks ok → {args.out}\n\n{verdict}")
    if violations:
        print(f"\n{len(violations)} role violation(s) — see {args.out}", file=sys.stderr)
        sys.exit(ROLE_VIOLATION_EXIT)
    if any(r.get("status") == "refused-fit" for r in results):
        sys.exit(2)
    not_ok = [r for r in results if r.get("status") != "ok"]
    if not_ok and all(r.get("status") == "unverified" for r in not_ok):
        steps = ", ".join(str(i) for i, r in enumerate(results, 1) if r["status"] != "ok")
        print(
            f"\nstep(s) {steps} unverified: check them by hand; "
            "the plan's Steps are not all done",
            file=sys.stderr,
        )
        sys.exit(UNVERIFIED_RUN_EXIT)
    if not_ok:
        statuses = ", ".join(str(r.get("status")) for r in not_ok)
        print(
            f"\n{len(not_ok)}/{len(results)} task(s) not ok ({statuses}); "
            "the plan's Steps are not all done",
            file=sys.stderr,
        )
        # Out-of-scope or out-of-role edits must not be committed as partial work.
        unsafe = any(r.get("status") in ("failed-scope", "failed-role") for r in not_ok)
        partial = applied and not unsafe
        sys.exit(PARTIAL_RUN_EXIT if partial else FAILED_NOOP_EXIT)


if __name__ == "__main__":
    main()
