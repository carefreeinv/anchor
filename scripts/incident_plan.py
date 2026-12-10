#!/usr/bin/env python3
"""File a ``.plans/bugs/*.local.md`` when CLI work/review cannot complete.

Used by ``anchor work`` / ``review`` (and ``work_once.py``) so an operator who
hits a crash, a failed ``--run``, or an empty-finish gate gets a ready bug
plan in *that* project with the backtrace and the path of the plan that was
in flight. Never raises; never changes the original exit code.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import plan_store

PREFIX = "cli-fail"
ENV_DISABLE = "ANCHOR_NO_INCIDENT_PLANS"
EXIT_ERROR = 2

# Usage / idle — not "trouble completing work".
_SKIP_ERROR_RE = re.compile(
    r"no plan .+ in "
    r"|nothing in review-needed"
    r"|nothing claimed"
    r"|registry not found"
    r"|already used"
    r"|no active lease"
    r"|only its lease holder"
    r"|cannot renew lease"
    r"|ambiguous slug"
    r"|no \.plans/ tree"
    r"|models nick needs"
    r"|did you mean",
    re.IGNORECASE,
)

_FILE_VERBS = frozenset({"work", "review", "draft", "watch"})
_FILE_ACTIONS = frozenset({
    "claim", "finish", "review", "create", "promote", "tick", "loop",
})
_APPEND_LANES = frozenset({
    "bugs", "features", "drafts", "blocked", "ambiguous",
})
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def kebab(text: str) -> str:
    s = _SLUG_RE.sub("-", (text or "").lower()).strip("-")
    return (s[:72] or "cli-fail")


def source_slug(plan_rel: str | None) -> str | None:
    """Slug of the plan that was in flight, or None."""
    if not plan_rel:
        return None
    name = Path(str(plan_rel)).name
    return plan_store.slug_of_name(name) or None


def incident_slug(verb: str, plan_rel: str | None, action: str) -> str:
    src = source_slug(plan_rel) or action or "unknown"
    if src.startswith(PREFIX):
        return src
    return kebab(f"{PREFIX}-{verb}-{src}")


def should_file(
    *,
    verb: str,
    action: str,
    exit_code: int,
    error: str | None,
    traceback_text: str | None = None,
    plan_rel: str | None = None,
    env: dict[str, str] | None = None,
) -> bool:
    """True when this failure should become a bug plan."""
    env = os.environ if env is None else env
    if env.get(ENV_DISABLE, "") not in ("", "0"):
        return False
    src = source_slug(plan_rel)
    if src and src.startswith(PREFIX):
        return False
    if traceback_text:
        return verb in _FILE_VERBS or not verb
    if exit_code != EXIT_ERROR:
        return False
    if verb not in _FILE_VERBS or action not in _FILE_ACTIONS:
        return False
    if _SKIP_ERROR_RE.search(error or ""):
        return False
    if action == "claim" and not plan_rel and not traceback_text:
        return False
    return True


def _utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def _fence(text: str) -> str:
    body = (text or "").rstrip() or "(none)"
    # Nested fences in a traceback are rare; keep a 4-backtick wrapper.
    return "````text\n" + body + "\n````"


def _render_body(
    *,
    slug: str,
    verb: str,
    action: str,
    plan_rel: str | None,
    plan_path: str | None,
    error: str | None,
    traceback_text: str | None,
    argv: list[str] | None,
    extra: str | None,
) -> str:
    working = plan_rel or "(no plan claimed yet)"
    abs_path = plan_path or "(unknown)"
    cmd = " ".join(argv) if argv else f"anchor {verb}"
    title = f"CLI {verb}.{action} failed while working {working}"
    return f"""# Plan: {title}

- **Priority:** P1
- **Slug:** {slug}
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Likely touch points
- `{working}` — plan that was in flight
- `scripts/anchor_ops.py` — verb handler
- `scripts/anchor_cli.py` — CLI adapter
- `scripts/work_once.py` — claim / orchestrate

## Progress
- [ ] Step 1: Reproduce the CLI failure
- [ ] Step 2: Fix the failure
- [ ] Step 3: Re-run the original plan
- [ ] Done when holds

## Goal
The CLI can complete `{verb}.{action}` on `{working}` without this error.

## Context read
Auto-filed by the Anchor CLI when work/review could not complete.

## Working plan
- **rel:** `{working}`
- **path:** `{abs_path}`
- **verb/action:** `{verb}.{action}`
- **command:** `{cmd}`
- **filed at:** {_utcnow()}

## Error
{_fence(error or "(no error string)")}

## Backtrace
{_fence(traceback_text or "(no Python traceback — see Error)")}

## Extra
{_fence(extra or "")}

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Reproduce the command against this `.plans/` | `{working}` | same CLI invocation fails the same way | mid |
| 2 | Fix the CLI, git/worktree, or plan | `scripts/anchor_ops.py` | command exits 0 or idle | mid |
| 3 | Re-run `anchor {verb}` on `{working}` | `{working}` | plan progresses or parks for review | mid |

## Risks
- Filing another incident while working this plan is suppressed (slug prefix `{PREFIX}-`).
- Duplicate failures append a new `## Incident` section instead of a second file.

## Done when
- The original CLI failure is gone or has a documented skip.
- This plan names the working plan path that failed.
- A later `anchor {verb}` on that plan does not recreate this incident.
"""


def _append_incident(path: Path, **kwargs: Any) -> None:
    n = path.read_text(encoding="utf-8", errors="replace").count("## Incident ") + 1
    block = f"""

## Incident {n} — {_utcnow()}

- **Working plan:** `{kwargs.get("plan_rel") or "(none)"}`
- **path:** `{kwargs.get("plan_path") or "(unknown)"}`
- **verb/action:** `{kwargs.get("verb")}.{kwargs.get("action")}`
- **command:** `{" ".join(kwargs.get("argv") or ())}`

### Error
{_fence(kwargs.get("error") or "")}

### Backtrace
{_fence(kwargs.get("traceback_text") or "")}

### Extra
{_fence(kwargs.get("extra") or "")}
"""
    with path.open("a", encoding="utf-8") as fh:
        fh.write(block)


def file_incident(
    plans_root: Path,
    *,
    verb: str,
    action: str,
    plan_rel: str | None = None,
    plan_path: str | None = None,
    error: str | None = None,
    traceback_text: str | None = None,
    argv: list[str] | None = None,
    extra: str | None = None,
) -> dict[str, str] | None:
    """Write or append a private bug plan. Returns ``{rel, path, slug}`` or None."""
    try:
        slug = incident_slug(verb, plan_rel, action)
        hits = plan_store.find_slug(plans_root, slug, dated=False)
        if hits:
            ref = hits[0]
            if ref.lane == "in-progress":
                return None
            if ref.lane in _APPEND_LANES:
                _append_incident(
                    ref.path,
                    verb=verb, action=action, plan_rel=plan_rel,
                    plan_path=plan_path, error=error,
                    traceback_text=traceback_text, argv=argv,
                    extra=extra,
                )
                return {"rel": ref.rel, "path": str(ref.path), "slug": ref.slug}
            slug = kebab(f"{slug}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}")
        body = _render_body(
            slug=slug, verb=verb, action=action, plan_rel=plan_rel,
            plan_path=plan_path, error=error, traceback_text=traceback_text,
            argv=argv, extra=extra,
        )
        ref = plan_store.create(plans_root, "bugs", slug, body, local=True)
        return {"rel": ref.rel, "path": str(ref.path), "slug": ref.slug}
    except Exception:  # noqa: BLE001 — never mask the original CLI failure
        return None


RUN_REPORT_PREFIX = "work-incomplete"


def _run_report_body(slug: str, plan_rel: str, report: str, traces: str) -> str:
    return f"""# Plan: Finish the steps `anchor work` could not complete in {plan_rel}

- **Priority:** P2
- **Slug:** {slug}
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Goal
Every step of `{plan_rel}` passes its own check, or its plan is changed so it can.

## Context read
Filed by `anchor work` after its retries and time budget ran out with steps still
failing. The work so far is committed on the plan's feature branch and the plan
was parked for review with the same report. Read the failing step's check output
below: the fault may be in the work, in the step's `Verify by`, or in the
environment the check runs in.

## Working plan
- **rel:** `{plan_rel}`
- **filed at:** {_utcnow()}

{report}
## Backtrace
{_fence(traces or "(no Python traceback in the run's output)")}

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Reproduce the failing step's check in the worktree | `{plan_rel}` | the same check fails the same way | mid |
| 2 | Fix the work, the check or the environment | `{plan_rel}` | the step's check passes | mid |

## Done when
- Every step listed as not done above passes its check, or the plan says why not.
"""


def file_run_report(
    plans_root: Path,
    *,
    plan_rel: str,
    report: str,
    traces: str = "",
    env: dict[str, str] | None = None,
) -> dict[str, str] | None:
    """Write or append the ``work-incomplete-<slug>`` bug for a run that spent its
    budget. Returns ``{rel, path, slug}`` or None. Never raises."""
    env = os.environ if env is None else env
    if env.get(ENV_DISABLE, "") not in ("", "0"):
        return None
    try:
        src = source_slug(plan_rel) or "unknown"
        slug = kebab(f"{RUN_REPORT_PREFIX}-{src}")
        hits = plan_store.find_slug(plans_root, slug, dated=False)
        if hits and hits[0].lane in _APPEND_LANES:
            ref = hits[0]
            body = ref.path.read_text(encoding="utf-8", errors="replace")
            n = len(re.findall(r"^## Run \d+ —", body, flags=re.M)) + 2
            block = (f"\n\n## Run {n} — {_utcnow()}\n\n- **Working plan:** `{plan_rel}`\n\n"
                     + report.replace("## Run report", "### Run report", 1)
                     + f"\n### Backtrace\n{_fence(traces or '(none)')}\n")
            with ref.path.open("a", encoding="utf-8") as fh:
                fh.write(block)
            return {"rel": ref.rel, "path": str(ref.path), "slug": ref.slug}
        if hits:
            slug = kebab(f"{slug}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}")
        ref = plan_store.create(
            plans_root, "bugs", slug, _run_report_body(slug, plan_rel, report, traces), local=True,
        )
        return {"rel": ref.rel, "path": str(ref.path), "slug": ref.slug}
    except Exception:  # noqa: BLE001 — never mask the run's own outcome
        return None


def attach_to_result(
    res: Any,
    root: Path | str | None,
    *,
    argv: list[str] | None = None,
    traceback_text: str | None = None,
    plan_rel: str | None = None,
    extra: str | None = None,
    env: dict[str, str] | None = None,
) -> None:
    """Maybe file an incident and record it on ``res`` (``Result``-shaped)."""
    data = getattr(res, "data", None)
    if not isinstance(data, dict):
        res.data = {}
        data = res.data
    if data.get("incident_plan"):
        return
    verb = getattr(res, "verb", "") or ""
    action = getattr(res, "action", "") or ""
    error = getattr(res, "error", None)
    rel = plan_rel or data.get("plan")
    path = data.get("path")
    if not should_file(
        verb=verb, action=action,
        exit_code=int(getattr(res, "exit_code", 0) or 0),
        error=error, traceback_text=traceback_text, plan_rel=rel, env=env,
    ):
        return
    plans = None
    if root:
        try:
            start = Path(root)
            found = plan_store.discover_project_root(start) or start
            candidate = found / plan_store.PLANS_DIRNAME
            if plan_store.looks_like_plans_tree(candidate):
                plans = candidate
        except Exception:  # noqa: BLE001
            plans = None
    if plans is None:
        return
    if rel and "/" not in str(rel):
        hits = plan_store.find_slug(plans, str(rel), dated=False)
        if hits:
            rel = hits[0].rel
            path = path or str(hits[0].path)
    info = file_incident(
        plans, verb=verb, action=action, plan_rel=rel, plan_path=path,
        error=error, traceback_text=traceback_text, argv=argv, extra=extra,
    )
    if not info:
        return
    data["incident_plan"] = info["rel"]
    data["incident_path"] = info["path"]
    notes = getattr(res, "notes", None)
    if isinstance(notes, list):
        notes.append(f"filed {info['rel']} with the failure backtrace")
