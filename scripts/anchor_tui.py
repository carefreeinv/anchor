"""Bare ``anchor`` on a TTY: a lean stdlib REPL over the plan-workflow verbs.

v1 is a one-screen menu, not a curses app. Every action runs the same
``anchor_cli`` verb a one-shot ``anchor <verb>`` runs — the TUI is a shell
over the existing workflow, never a second one. Headless empty argv never
enters here: ``anchor.py`` keeps the exit-2 refuse path when stdin or stdout
is not a terminal, and ``ANCHOR_TUI=0`` / ``anchor --no-tui`` disable it.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

import plan_store

# Numbered menu: (verb argv tail, label). ``work`` defaults to --no-run in the
# TUI; ``--run`` is an explicit separate menu item.
ACTIONS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("plans",), "list plans in every lane"),
    (("draft",), "draft a new plan from a one-line brief"),
    (("draft", "--promote"), "promote a draft to a ready lane"),
    (("work", "--no-run"), "work the next ready plan (claim only)"),
    (("work",), "work the next ready plan (--run, executes with a model)"),
    (("review",), "review the top review-needed plan"),
    (("release", "--dry-run"), "release report (dry-run; tags only on confirm)"),
)

QUIT_WORDS = frozenset({"q", "quit", "exit"})


def tui_enabled(env: dict[str, str] | None = None) -> bool:
    """``ANCHOR_TUI=0`` opts out; otherwise a TTY pair is what enables the TUI."""
    env = os.environ if env is None else env
    return env.get("ANCHOR_TUI", "") != "0"


def streams_are_tty(stdin: TextIO | None = None, stdout: TextIO | None = None) -> bool:
    try:
        return bool((stdin or sys.stdin).isatty()) and bool((stdout or sys.stdout).isatty())
    except (AttributeError, ValueError, OSError):
        return False


def _header(root: Path, out: TextIO) -> None:
    plans = plan_store.plans_root_for(root)
    lanes = plan_store.lane_names(plans)
    counts = ", ".join(f"{lane}: {plan_store.count(plans, lane)}" for lane in lanes) or "no lanes"
    print(f"\nanchor — {root}  ({counts})", file=out)
    for i, (_argv, label) in enumerate(ACTIONS, 1):
        print(f"  {i}) {label}", file=out)
    print("  q) quit", file=out)


def _ask(read: Callable[[str], str], prompt: str) -> str | None:
    try:
        return read(prompt).strip()
    except EOFError:
        return None


def _menu_loop(
    root: Path,
    *,
    read: Callable[[str], str],
    out: TextIO,
    stdin: TextIO | None,
    env: dict[str, str] | None,
) -> int:
    import anchor_cli

    while True:
        _header(root, out)
        choice = _ask(read, "choose: ")
        if choice is None or choice.lower() in QUIT_WORDS:
            return 0
        action = None
        if choice.isdigit() and 1 <= int(choice) <= len(ACTIONS):
            action = ACTIONS[int(choice) - 1]
        else:
            for argv, label in ACTIONS:
                if choice.lower() == argv[0]:
                    action = (argv, label)
                    break
        if action is None:
            print(f"  unknown choice: {choice!r}", file=out)
            continue
        argv = list(action[0])
        if argv[0] == "draft" and argv[1:] != ["--promote"]:
            brief = _ask(read, "one-line brief: ")
            if not brief:
                continue
            argv.append(brief)
        elif argv[0] == "draft" and argv[1:] == ["--promote"]:
            slug = _ask(read, "draft slug: ")
            if not slug:
                continue
            argv.append(slug)
        try:
            code = anchor_cli.main(argv, stdin=stdin, stdout=out, env=env, read=read)
        except SystemExit as exc:  # argparse help/error inside a verb
            code = exc.code if isinstance(exc.code, int) else 2
        print(f"(exit {code})", file=out)


def run_tui(
    *,
    cwd: Path | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    env: dict[str, str] | None = None,
    read: Callable[[str], str] | None = None,
    scaffold: Callable[[], int] | None = None,
) -> int:
    """Open the plan shell. Returns 0 on quit/EOF; never hangs when headless —
    ``anchor.py`` only calls this when both streams are a TTY."""
    read = input if read is None else read
    cwd = cwd if cwd is not None else Path.cwd()
    out = stdout if stdout is not None else sys.stdout
    root = plan_store.discover_project_root(cwd)
    if root is None:
        print(f"{cwd} is not an Anchor project (no .plans/ found).", file=out)
        answer = _ask(read, "Scaffold this directory as an Anchor project? [yes/no]: ")
        if answer is None or answer.lower() not in ("yes", "y"):
            print("not scaffolding; nothing to do.", file=out)
            return 0
        if scaffold is None:
            print("no scaffold entry available; run `anchor init` instead.", file=sys.stderr)
            return 2
        code = scaffold()
        if code != 0:
            return code
        root = plan_store.discover_project_root(cwd)
        if root is None:
            print("scaffold did not create .plans/; not starting the TUI.", file=sys.stderr)
            return 2
    return _menu_loop(root, read=read, out=out, stdin=stdin, env=env)
