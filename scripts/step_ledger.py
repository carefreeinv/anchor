#!/usr/bin/env python3
"""Per-step record and time budget of one plan's ``anchor work`` runs.

``orchestrate.py --plan-file`` writes one entry per Steps row after the row
finishes: its status, attempts, the endpoints it tried and its last check. A
later run on the same worktree skips a row that already applied and whose check
still passes, and starts at the first unfinished row. The file lives under the
worktree's ``var/`` (never committed) and is removed when the plan is parked
for review, so a plan sent back with notes starts clean.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

LEDGER_DIR = Path("var") / "work-runs"
# Statuses whose work is in the tree and need not be redone.
DONE_STATUSES = frozenset({"ok", "unverified"})


TIME_BUDGET_ENV = "ANCHOR_WORK_TIME_BUDGET"
DEFAULT_TIME_BUDGET_MINUTES = 60.0


def time_budget_minutes(env: dict[str, str] | None = None) -> float:
    """Minutes one ``anchor work`` run may take: ``$ANCHOR_WORK_TIME_BUDGET`` or 60."""
    raw = (os.environ if env is None else env).get(TIME_BUDGET_ENV, "").strip()
    try:
        return float(raw) if raw else DEFAULT_TIME_BUDGET_MINUTES
    except ValueError:
        return DEFAULT_TIME_BUDGET_MINUTES


def run_deadline(deadline: float | None, minutes: float | None) -> float:
    """Epoch seconds a run stops by: an explicit deadline, else now + the budget."""
    if deadline is not None:
        return deadline
    return time.time() + 60.0 * (minutes if minutes is not None else time_budget_minutes())


def budget_spent(deadline: float | None) -> bool:
    return deadline is not None and time.time() >= deadline


def ledger_path(root: Path | str, slug: str) -> Path:
    return Path(root) / LEDGER_DIR / f"{slug}.json"


def step_key(task: str, check: str | None) -> str:
    """Identity of a Steps row: its text and its check, not its position alone."""
    return hashlib.sha1(f"{task}\0{check or ''}".encode()).hexdigest()[:16]


class StepLedger:
    """Steps recorded at one commit. A record made at a different HEAD (the branch
    was reset, recreated or moved on by hand) says nothing about this tree."""

    def __init__(self, path: Path, steps: dict[str, dict] | None = None,
                 head: str | None = None):
        self.path = path
        self.steps: dict[str, dict] = steps or {}
        self.head = head

    @classmethod
    def load(cls, path: Path, *, head: str | None) -> StepLedger:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls(path, head=head)
        if not isinstance(data, dict) or data.get("head") != head:
            return cls(path, head=head)
        steps = data.get("steps")
        return cls(path, steps if isinstance(steps, dict) else {}, head=head)

    def chats(self, step: int, task: str, check: str | None) -> dict[str, int]:
        """Chats per endpoint this row already had at this commit (rule 6 carries over)."""
        entry = self.steps.get(str(step))
        if not entry or entry.get("key") != step_key(task, check):
            return {}
        raw = (entry.get("result") or {}).get("chats") or {}
        return {str(k): int(v) for k, v in raw.items() if isinstance(v, int)}

    def done(self, step: int, task: str, check: str | None) -> dict | None:
        """The recorded result when this row already applied, else None."""
        entry = self.steps.get(str(step))
        if not entry or entry.get("key") != step_key(task, check):
            return None
        result = entry.get("result")
        if not isinstance(result, dict) or result.get("status") not in DONE_STATUSES:
            return None
        return result

    def record(self, step: int, task: str, check: str | None, result: dict) -> None:
        self.steps[str(step)] = {"key": step_key(task, check), "result": result}
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"head": self.head, "steps": self.steps}, indent=2),
                       encoding="utf-8")
        tmp.replace(self.path)


def mark_head(root: Path | str | None, slug: str, head: str | None) -> None:
    """Re-stamp the record after the CLI committed the run's own work, so the next
    run on that commit still resumes from it. Never raises."""
    if root is None or not head:
        return
    path = ledger_path(root, slug)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return
        data["head"] = head
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        return


def clear(root: Path | str | None, slug: str) -> None:
    """Forget a plan's steps (it was parked for review). Never raises."""
    if root is None:
        return
    try:
        ledger_path(root, slug).unlink(missing_ok=True)
    except OSError:
        return
