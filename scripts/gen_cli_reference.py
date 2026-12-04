#!/usr/bin/env python3
"""Regenerate or verify the ``## Command reference`` block in ``docs/docs/tooling/plan-verbs.md``.

The block between the ``BEGIN/END generated command reference`` markers is the
literal ``COLUMNS=80 anchor <verb> --help`` text for every verb — generated, never
hand-pasted, so a Python-version argparse formatting shift fails ``--check`` with
the stale verb named instead of needing a hand edit.

Usage:
  python scripts/gen_cli_reference.py           # rewrite the block (--write)
  python scripts/gen_cli_reference.py --check   # exit 0 when in sync, 1 naming stale verbs
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PAGE = REPO_ROOT / "docs" / "docs" / "tooling" / "plan-verbs.md"
SCRIPTS = REPO_ROOT / "scripts"

BEGIN = "<!-- BEGIN generated command reference — scripts/gen_cli_reference.py --write -->"
END = "<!-- END generated command reference -->"

INTRO = (
    "Generated from the parser (`COLUMNS=80 anchor <verb> --help`); "
    "`scripts/gen_cli_reference.py --check` (run in tests and CI) fails if this "
    "section and `--help` disagree."
)


def verb_help(verb: str) -> str:
    """Literal ``anchor <verb> --help`` text at COLUMNS=80."""
    env = {**os.environ, "COLUMNS": "80"}
    out = subprocess.run(
        [sys.executable, str(SCRIPTS / "anchor.py"), verb, "--help"],
        capture_output=True, text=True, check=True, env=env,
    )
    return out.stdout.rstrip("\n")


def _ops():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import anchor_ops

    return anchor_ops


def generate_block() -> str:
    """The full marked block, BEGIN … END, for the current parser."""
    anchor_ops = _ops()

    parts = [BEGIN, "", "## Command reference", "", INTRO]
    for verb in anchor_ops.VERBS:
        parts += ["", f"### `anchor {verb}`", "", "```text", verb_help(verb), "```"]
    parts += ["", END, ""]
    return "\n".join(parts)


_BLOCK_RE = re.compile(
    re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", re.DOTALL,
)


def page_parts() -> tuple[str, str, str] | None:
    """(before, block, after) for the current page, or None when unmarked."""
    text = PAGE.read_text(encoding="utf-8")
    m = _BLOCK_RE.search(text)
    if not m:
        return None
    return text[: m.start()], m.group(0), text[m.end():]


def stale_verbs() -> list[str]:
    """Verbs whose --help text differs from the page (empty when in sync)."""
    parts = page_parts()
    if parts is None:
        return ["<page has no generated-command-reference markers>"]
    _before, block, _after = parts
    stale = []
    anchor_ops = _ops()

    for verb in anchor_ops.VERBS:
        help_text = verb_help(verb)
        if f"```text\n{help_text}\n```" not in block:
            stale.append(verb)
    return stale


def write() -> None:
    parts = page_parts()
    if parts is None:
        raise SystemExit(f"{PAGE}: no generated-command-reference markers found")
    before, _block, after = parts
    PAGE.write_text(before + generate_block() + after, encoding="utf-8")
    print(f"rewrote {PAGE.relative_to(REPO_ROOT)} command reference")


def check() -> int:
    stale = stale_verbs()
    if not stale:
        print(f"OK — command reference in sync for {len(_ops().VERBS)} verbs.")
        return 0
    print(f"stale command reference for: {', '.join(stale)}", file=sys.stderr)
    print("run: python scripts/gen_cli_reference.py   (then review the diff)", file=sys.stderr)
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true",
                    help="exit 1 naming stale verbs when the page disagrees with --help")
    args = ap.parse_args()
    if args.check:
        return check()
    write()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
