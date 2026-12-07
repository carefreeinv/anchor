#!/usr/bin/env python3
"""Regenerate or verify the generated operations-catalog block in
``docs/docs/tooling/mcp-servers.md`` — the CLI/MCP parity contract table.

The block between the ``BEGIN/END generated ops catalog`` markers is derived
solely from ``anchor_ops.operations_catalog()``; hand edits fail ``--check``.

Usage:
  python scripts/gen_ops_tables.py           # rewrite the block (--write)
  python scripts/gen_ops_tables.py --check   # exit 0 when in sync, 1 otherwise
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PAGE = REPO_ROOT / "docs" / "docs" / "tooling" / "mcp-servers.md"
SCRIPTS = REPO_ROOT / "scripts"

BEGIN = "<!-- BEGIN generated ops catalog — scripts/gen_ops_tables.py --write -->"
END = "<!-- END generated ops catalog -->"

INTRO = (
    "The table below is generated from `anchor_ops.REGISTRY` "
    "(`scripts/gen_ops_tables.py --write`; `--check` runs in tests and CI). "
    "`anchor ops --json` prints the same catalog as JSON, and the "
    "project-orchestrator MCP server serves it as the `anchor://operations` "
    "resource — `tests/test_cli_mcp_parity.py` fails if the transports disagree. "
    "Structure only: no plan contents, no paths, no secrets."
)


def _ops():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import anchor_ops

    return anchor_ops


def generate_block() -> str:
    catalog = _ops().operations_catalog()
    lines = [
        BEGIN, "", "## Operations catalog (CLI/MCP parity)", "", INTRO, "",
        "| Operation | Mutates | Requires | MCP disposition |",
        "|-----------|---------|----------|-----------------|",
    ]
    for op in catalog["operations"]:
        disp = op["mcp"]["disposition"]
        detail = op["mcp"]["detail"]
        cell = f"{disp}: {detail}" if disp != "exposed" or op["name"] == "ops.catalog" else f"exposed as `{detail}`"
        lines.append(
            f"| `{op['name']}` | {'yes' if op['mutates'] else 'no'} "
            f"| {op['requires'] or '—'} | {cell} |"
        )
    lines += ["", "Exit codes: " + " · ".join(
        f"`{code}` {meaning}" for code, meaning in catalog["exit_codes"].items()), "", END, ""]
    return "\n".join(lines)


_BLOCK_RE = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", re.DOTALL)


def check() -> int:
    text = PAGE.read_text(encoding="utf-8")
    m = _BLOCK_RE.search(text)
    if not m or m.group(0) != generate_block():
        try:
            where = str(PAGE.relative_to(REPO_ROOT))
        except ValueError:
            where = str(PAGE)
        print(f"stale ops catalog block in {where}", file=sys.stderr)
        print("run: python scripts/gen_ops_tables.py   (then review the diff)", file=sys.stderr)
        return 1
    print("OK — ops catalog table in sync.")
    return 0


def write() -> None:
    text = PAGE.read_text(encoding="utf-8")
    m = _BLOCK_RE.search(text)
    if not m:
        if not text.endswith("\n"):
            text += "\n"
        text = text.rstrip("\n") + "\n\n" + generate_block()
    else:
        text = text[: m.start()] + generate_block() + text[m.end():]
    PAGE.write_text(text, encoding="utf-8")
    print(f"rewrote {PAGE.relative_to(REPO_ROOT)} ops catalog")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 when the block is stale")
    args = ap.parse_args()
    return check() if args.check else (write() or 0)


if __name__ == "__main__":
    raise SystemExit(main())
