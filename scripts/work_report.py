#!/usr/bin/env python3
"""Turn an ``orchestrate.py`` run payload into the plan's ``## Run report``.

When ``anchor work`` spends its budget with steps still failing, the plan is
parked for review with this report appended, and the same report (plus any
Python tracebacks the run captured) goes into a ``work-incomplete-*`` bug.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

DONE_STATUSES = frozenset({"ok", "unverified"})
LOG_CHARS = 1500
TRACEBACK_CHARS = 6000
_TRACEBACK_RE = re.compile(
    r"Traceback \(most recent call last\):\n(?:[ \t].*\n|\n)*?[^\s].*(?:\n|$)",
)


def _title(task: str) -> str:
    return (task or "").split("|", 1)[0].strip() or "(untitled step)"


def _last_failure(result: dict) -> str:
    verify = result.get("verify") or {}
    if verify.get("log"):
        return str(verify["log"])
    history = result.get("history") or []
    if history:
        return str(history[-1])
    return str(result.get("message") or "")


def _fence(text: str) -> str:
    body = (text or "").rstrip()[-LOG_CHARS:] or "(no output)"
    return "````text\n" + body + "\n````"


def not_done(payload: dict) -> list[tuple[int, dict]]:
    return [
        (i, r) for i, r in enumerate(payload.get("results") or [], 1)
        if r.get("status") not in DONE_STATUSES
    ]


def unverified(payload: dict) -> list[tuple[int, dict]]:
    return [
        (i, r) for i, r in enumerate(payload.get("results") or [], 1)
        if r.get("status") == "unverified"
    ]


def render_run_report(payload: dict, *, exit_code: int) -> str:
    """Markdown ``## Run report`` section: every step's outcome, failures in full."""
    budget = payload.get("budget") or {}
    results = payload.get("results") or []
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    why = budget.get("reason") or "steps are not all done"
    spent = " The run's time budget was spent." if budget.get("spent") else ""
    lines = [
        "## Run report",
        "",
        f"`anchor work` stopped {stamp} (orchestrate exit {exit_code}): {why}.{spent} "
        f"Each step may use {budget.get('step_attempts', '?')} attempts across endpoints. "
        "Steps not marked ok are **not done**: check them during review.",
        "",
        "| Step | Task | Status | Attempts | Endpoints |",
        "|------|------|--------|----------|-----------|",
    ]
    for i, r in enumerate(results, 1):
        endpoints = ", ".join(r.get("endpoints") or []) or "-"
        status = r.get("status", "?") + (" (earlier run)" if r.get("resumed") else "")
        attempts = r.get("step_attempts", r.get("attempts", 0))
        lines.append(f"| {i} | {_title(r.get('task', ''))} | {status} | {attempts} | {endpoints} |")
    for i, r in not_done(payload):
        if r.get("status") == "not-run":
            continue
        lines += ["", f"### Step {i}: {r.get('status')}", ""]
        verify = r.get("verify") or {}
        if verify.get("cell"):
            lines += [f"Verify by: {verify['cell']}", ""]
        lines.append(_fence(_last_failure(r)))
    return "\n".join(lines) + "\n"


def tracebacks(payload: dict) -> str:
    """Every distinct Python traceback in the run's check output and failure history."""
    seen: list[str] = []
    for r in payload.get("results") or []:
        texts = [str((r.get("verify") or {}).get("log") or "")]
        texts += [str(h) for h in r.get("history") or []]
        for text in texts:
            for match in _TRACEBACK_RE.findall(text if text.endswith("\n") else text + "\n"):
                block = match.strip()
                if block and block not in seen:
                    seen.append(block)
    return "\n\n".join(seen)[-TRACEBACK_CHARS:]


def append_to_plan(plan_path: Path, report: str) -> None:
    text = plan_path.read_text(encoding="utf-8")
    sep = "" if text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    plan_path.write_text(text + sep + report, encoding="utf-8")
