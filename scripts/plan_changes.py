#!/usr/bin/env python3
"""The optional ``## Change map`` of a plan: which files and symbols change, and why.

A plan records it as one fenced ``yaml`` block under that heading::

    ## Change map
    ```yaml
    version: 1
    changes:
      - id: C1
        path: scripts/example.py
        symbol: Widget.render
        action: modify
        why: "Escape the title"
        steps: [1, 2]
    ```

``symbol`` is optional (a function, class or ``Class.method``; a heading in
Markdown). ``action`` is ``modify``, ``add`` or ``remove``. A plan without the
block is an ordinary plan: nothing here applies to it.

The reader is stdlib only and accepts exactly this shape. Anything else is an
error naming the plan and line. ``plan_changes.py PLAN`` checks a plan file.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

ACTIONS = ("modify", "add", "remove")
_REQUIRED = ("id", "path", "action", "why", "steps")
_KEYS = (*_REQUIRED, "symbol")
# A backtick fence's info string cannot hold a backtick: "```diff``` here" is prose.
_FENCE_RE = re.compile(r"^ {0,3}(`{3,}(?=[^`]*$)|~{3,})\s*(.*?)\s*$")
_HEADING_RE = re.compile(r"(?i)^##\s+Change map\s*$")
_ENTRY_RE = re.compile(r"^([A-Za-z_]+):(?:\s+(.*?))?\s*$")
_ID_RE = re.compile(r"C[1-9]\d*")
_PLAIN_FORBIDDEN_START = tuple("[]{}&*!|>%@`\"'#,?:-")
_DENIED_PARTS = frozenset({".plans", ".git"})


class ChangeMapError(ValueError):
    """The plan has a change map that cannot be used as written."""


@dataclass(frozen=True)
class Change:
    id: str
    path: str
    action: str
    why: str
    steps: tuple[int, ...]
    symbol: str = ""
    line: int = 0


def _outline(text: str) -> tuple[list[tuple[int, str]], list[tuple[int, str, list[str]]]]:
    """``(lines outside fences, fences)``, each with 1-based line numbers.

    A fence is ``(opening line, info string, body)``; an unclosed one runs to the end.
    """
    prose: list[tuple[int, str]] = []
    fences: list[tuple[int, str, list[str]]] = []
    marker = ""
    for number, line in enumerate(text.splitlines(), 1):
        m = _FENCE_RE.match(line)
        if marker:
            if m and m.group(1).startswith(marker) and not m.group(2):
                marker = ""
            else:
                fences[-1][2].append(line)
        elif m:
            marker = m.group(1)
            fences.append((number, m.group(2), []))
        else:
            prose.append((number, line))
    return prose, fences


def _map_block(text: str, name: str) -> tuple[int, list[str]] | None:
    """``(line of the opening fence, body)`` of the change map, or None."""
    prose, fences = _outline(text)
    ends = [n for n, line in prose if line.startswith("## ")]
    found: list[tuple[int, list[str]]] = []
    for number, line in prose:
        if not _HEADING_RE.match(line):
            continue
        stop = next((n for n in ends if n > number), float("inf"))
        found += [
            (at, body) for at, info, body in fences
            if number < at < stop and info.split(" ")[0].lower() in ("yaml", "yml")
        ]
    if len(found) > 1:
        raise ChangeMapError(
            f"{name} line {found[1][0]}: a second change map block; keep exactly one"
        )
    return found[0] if found else None


def _scalar(raw: str, fail) -> str:
    if raw.startswith('"'):
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            fail(f"bad double-quoted string: {raw}")
        return value
    if raw.startswith("'"):
        if not re.fullmatch(r"'(?:[^']|'')*'", raw):
            fail(f"bad single-quoted string: {raw}")
        return raw[1:-1].replace("''", "'")
    if raw in ("null", "Null", "NULL", "~"):
        fail(f"{raw} is not a value: leave the key out, or quote it")
    if (raw.startswith(_PLAIN_FORBIDDEN_START) or ": " in raw or " #" in raw
            or raw.endswith(":")):
        fail(f"quote this value: {raw}")
    return raw


def _int_list(raw: str, fail) -> tuple[int, ...]:
    m = re.fullmatch(r"\[\s*(\d{1,4}(?:\s*,\s*\d{1,4})*)\s*\]", raw)
    if not m:
        fail(f"steps must be a list of step numbers such as [1, 2], not {raw!r}")
    return tuple(int(n) for n in m.group(1).split(","))


def read_change_map(text: str, name: str = "plan") -> list[Change] | None:
    """The plan's changes, or None when it has no change map block."""
    block = _map_block(text or "", name)
    if block is None:
        return None
    opened, body = block
    number = opened

    def fail(why: str):
        raise ChangeMapError(f"{name} line {number}: {why}")

    version = False
    listed = False
    items: list[tuple[int, dict[str, object]]] = []
    dash = None
    for number, line in enumerate(body, opened + 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "\t" in line:
            fail("tabs are not allowed; indent with spaces")
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0 and not stripped.startswith("-"):
            m = _ENTRY_RE.match(stripped)
            if m and m.group(1) == "version" and not version:
                if m.group(2) != "1":
                    fail("version must be 1")
                version = True
            elif m and m.group(1) == "changes" and not listed and m.group(2) in (None, "[]"):
                listed = True
            else:
                fail(f"expected `version: 1` or `changes:`, not {stripped!r}")
            continue
        if not listed:
            fail("entries belong under `changes:`")
        if stripped.startswith("- "):
            if dash is not None and indent != dash:
                fail("every `- ` entry needs the same indentation")
            dash = indent
            items.append((number, {}))
            if stripped[2:3] == " ":
                fail("put exactly one space after `-`")
            stripped = stripped[2:]
        elif dash is None or indent != dash + 2:
            fail("indent keys two spaces past their `- `; nesting is not supported")
        m = _ENTRY_RE.match(stripped)
        if not m or m.group(2) is None:
            fail(f"expected `key: value`, not {stripped!r}")
        key, raw = m.group(1), m.group(2)
        entry = items[-1][1]
        if key not in _KEYS:
            fail(f"unknown key {key!r} (use {', '.join(_KEYS)})")
        if key in entry:
            fail(f"key {key!r} is repeated")
        entry[key] = _int_list(raw, fail) if key == "steps" else _scalar(raw, fail)
    number = opened
    if not version:
        fail("the block needs `version: 1`")
    if not listed:
        fail("the block needs `changes:`")
    changes: list[Change] = []
    seen: set[str] = set()
    for number, entry in items:
        missing = [k for k in _REQUIRED if not entry.get(k)]
        if missing:
            fail(f"entry is missing {', '.join(missing)}")
        change = Change(line=number, **entry)
        if not _ID_RE.fullmatch(change.id):
            fail(f"id must look like C1, not {change.id!r}")
        if change.id in seen:
            fail(f"id {change.id} is used twice")
        if change.action not in ACTIONS:
            fail(f"action must be one of {', '.join(ACTIONS)}, not {change.action!r}")
        seen.add(change.id)
        changes.append(change)
    return changes


def step_rows(text: str) -> list[tuple[int, str]]:
    """``(number, row)`` for the Steps table, or the numbered list, under ``## Steps``."""
    prose, _ = _outline(text or "")
    inside = False
    table: list[tuple[int, str]] = []
    numbered: list[tuple[int, str]] = []
    for _, line in prose:
        if line.startswith("## "):
            inside = bool(re.match(r"(?i)##\s+Steps\b", line))
        elif inside:
            if m := re.match(r"\|\s*(\d+)\s*\|(.+)$", line):
                table.append((int(m.group(1)), m.group(2).strip(" |")))
            elif m := re.match(r"\s*(\d+)\.\s+(.+)$", line):
                numbered.append((int(m.group(1)), m.group(2)))
    return table or numbered


def _check_path(root: Path, change: Change) -> Path:
    rel = change.path
    parts = Path(rel).parts
    if Path(rel).is_absolute() or ".." in parts or "\\" in rel or "\0" in rel:
        raise ValueError("must be a path relative to the repository")
    dest = (root / rel).resolve()
    resolved = dest.relative_to(root.resolve()).parts  # ValueError if outside
    if _DENIED_PARTS & {p.lower() for p in (*parts, *resolved)}:
        raise ValueError("may not name anything under .plans/ or .git/")
    return dest


def _python_names(text: str) -> set[str] | None:
    """Qualified names of definitions and assignments, or None if ``ast`` cannot parse."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    names: set[str] = set()
    stack: list[tuple[str, ast.AST]] = [("", tree)]
    while stack:
        outer, node = stack.pop()
        found: list[str] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found = [node.name]
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found = [
                n.id for t in targets for n in ast.walk(t)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
            ]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            found = [a.asname or a.name.split(".")[0] for a in node.names]
        names.update(f"{outer}.{n}" if outer else n for n in found)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            outer = f"{outer}.{node.name}" if outer else node.name
        stack += [(outer, child) for child in ast.iter_child_nodes(node)]
    return names


def markdown_headings(text: str) -> list[tuple[int, int, str]]:
    """``(0-based line, depth, title)`` of each heading outside fences."""
    found = []
    for number, line in _outline(text)[0]:
        if m := re.match(r"(#{1,6})(?:\s+(.*?))?\s*$", line):
            found.append((number - 1, len(m.group(1)), m.group(2) or ""))
    return found


def _has_symbol(rel: str, text: str, symbol: str) -> bool:
    symbol = symbol.removesuffix("()")
    if rel.endswith((".md", ".mdx")):
        want = symbol.lstrip("#").strip()
        return any(title == want for _, _, title in markdown_headings(text))
    if rel.endswith((".py", ".pyi")) and (names := _python_names(text)) is not None:
        return any(n == symbol or n.endswith(f".{symbol}") for n in names)
    last = re.escape(symbol.rsplit(".", 1)[-1])
    return bool(re.search(rf"(?<!\w){last}(?!\w)", text))


def missing_targets(root: Path, changes: list[Change]) -> list[tuple[Change, str]]:
    """``modify``/``remove`` changes whose file or symbol is not in the tree.

    A target that an earlier step's ``add`` creates is not missing.
    """
    missing: list[tuple[Change, str]] = []
    for change in changes:
        if change.action == "add" or any(
            other.action == "add" and other.path == change.path
            and (
                not change.symbol or other.symbol in ("", change.symbol)
                or change.symbol.startswith(f"{other.symbol}.")
            )
            and min(other.steps) <= min(change.steps)
            for other in changes
        ):
            continue
        try:
            dest = _check_path(root, change)
            if not dest.is_file():
                missing.append((change, f"{change.path} does not exist"))
                continue
            text = dest.read_text(encoding="utf-8")
        except (OSError, ValueError) as exc:
            missing.append((change, f"{change.path} cannot be read ({exc})"))
            continue
        if change.symbol and not _has_symbol(change.path, text, change.symbol):
            missing.append((change, f"{change.symbol} is not in {change.path}"))
    return missing


def check_change_map(
    text: str, root: Path, name: str = "plan",
) -> tuple[list[Change], list[str]]:
    """``(changes, missing targets)``; both empty for a plan without a change map.

    Raises ``ChangeMapError`` for a malformed block, a step the plan does not
    have, or a path the plan may not name. Missing targets are returned for the
    caller to refuse (promotion) or report (work start).
    """
    changes = read_change_map(text, name) or []
    numbers = {n for n, _ in step_rows(text)}
    for change in changes:
        where = f"{name} line {change.line}: {change.id}"
        unknown = [n for n in change.steps if n not in numbers]
        if unknown:
            raise ChangeMapError(f"{where} names step {unknown[0]}, which is not in ## Steps")
        try:
            _check_path(root, change)
        except (OSError, ValueError) as exc:
            raise ChangeMapError(f"{where} path {change.path!r}: {exc}") from exc
    return changes, [
        f"{name} line {c.line}: {c.id} {why}" for c, why in missing_targets(root, changes)
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check a plan's change map against the tree.")
    ap.add_argument("plan", help="plan markdown file")
    ap.add_argument("--root", default=".", help="repository the targets are in (default: cwd)")
    args = ap.parse_args(argv)
    try:
        text = Path(args.plan).read_text(encoding="utf-8")
        changes, missing = check_change_map(text, Path(args.root), Path(args.plan).name)
    except (OSError, UnicodeDecodeError, ChangeMapError) as exc:
        print(exc, file=sys.stderr)
        return 1
    for line in missing:
        print(line, file=sys.stderr)
    if missing:
        return 1
    print(f"{len(changes)} change(s) OK" if changes else "no change map")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
