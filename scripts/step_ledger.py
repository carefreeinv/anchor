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
    def __init__(self, path: Path, steps: dict[str, dict] | None = None):
        self.path = path
        self.steps: dict[str, dict] = steps or {}

    @classmethod
    def load(cls, path: Path) -> StepLedger:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls(path)
        steps = data.get("steps") if isinstance(data, dict) else None
        return cls(path, steps if isinstance(steps, dict) else {})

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
        tmp.write_text(json.dumps({"steps": self.steps}, indent=2), encoding="utf-8")
        tmp.replace(self.path)


def clear(root: Path | str | None, slug: str) -> None:
    """Forget a plan's steps (it was parked for review). Never raises."""
    if root is None:
        return
    try:
        ledger_path(root, slug).unlink(missing_ok=True)
    except OSError:
        return
