#!/usr/bin/env python3
"""Where a project keeps its unreleased notes, and how a release folds them.

Two layouts are handled here:

- **single** - bullets under ``## [Unreleased]`` in ``CHANGELOG.md``.
- **fragments** - one file per change in ``changelog.d/``, named
  ``<slug>.<type>.md`` (``<slug>.<type>.2.md`` for a second note of that type),
  so parallel branches never edit the same lines. A release folds them into a
  dated ``CHANGELOG.md`` section and deletes them. The README that ``--migrate``
  writes there marks the directory as Anchor's.

Any other ``changelog.d/``, and a project that uses Towncrier, scriv or Changie,
belongs to someone else: nothing here folds, writes or migrates its files.

Usage:
  python scripts/changelog_layout.py --root .             # report the layout
  python scripts/changelog_layout.py --root . --migrate   # single -> fragments
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

CHANGELOG = "CHANGELOG.md"
FRAGMENT_DIR = "changelog.d"
# Keep a Changelog headings, in the order a release section lists them.
TYPES = ("added", "changed", "deprecated", "removed", "fixed", "security")

SINGLE, FRAGMENTS, NONE = "single", "fragments", "none"
ANCHOR = "anchor"

_FRAGMENT_RE = re.compile(rf"^(?P<slug>.+?)\.(?P<type>{'|'.join(TYPES)})(?:\.\d+)?\.md$")
_UNRELEASED_RE = re.compile(r"^## \[Unreleased\][ \t]*\r?$", re.M)
# A release heading. Some projects write `## Added` under Unreleased, so not any `## `.
_RELEASE_RE = re.compile(r"^## (?:\[|v?\d)", re.M)
_HEADING_RE = re.compile(r"^## ", re.M)
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_SLUG_MAX = 80  # keeps a fragment's filename within filesystem limits
_GROUP_RE = re.compile(r"^### +(.+?)\s*$")
_BULLET_RE = re.compile(r"^[-*] ")
_MARKER = "<!-- anchor: changelog fragments -->"

README = f"""{_MARKER}
# Changelog fragments

One file per user-visible change, so parallel branches never edit the same lines.

- Name: `<slug>.<type>.md`, where `<slug>` is the plan or branch name and
  `<type>` is one of {", ".join(f"`{t}`" for t in TYPES)}.
  A second note of the same type is `<slug>.<type>.2.md`.
- Content: the Markdown note, with or without a leading `- `.
- A release moves every fragment into a dated section of `{CHANGELOG}` and
  deletes the files. Keep this README: it marks the layout.
"""

# What the operator runs before tagging when another tool owns the fragments.
TOOL_COMMANDS = {
    "towncrier": "towncrier build --version <version>",
    "scriv": "scriv collect --version <version>",
    "changie": "changie batch <version> && changie merge",
}


class ChangelogError(Exception):
    """The changelog cannot be folded or migrated; nothing was written."""


@dataclass(frozen=True)
class Layout:
    kind: str
    tool: str | None = None

    @property
    def ours(self) -> bool:
        """True when Anchor reads, writes and folds the fragments."""
        return self.kind == FRAGMENTS and self.tool == ANCHOR


def _read(path: Path) -> str:
    """File text with its line endings kept, or an empty string when absent."""
    return path.read_bytes().decode("utf-8") if path.is_file() else ""


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def _fenced(lines: list[str]) -> list[bool]:
    """Which lines belong to a code fence, its delimiters included.

    A fence with no closing line before the next release heading is ordinary
    text, so a stray delimiter cannot hide released sections.
    """
    flags = [False] * len(lines)
    i = 0
    while i < len(lines):
        m = _FENCE_RE.match(lines[i])
        if m:
            close = re.compile(rf"^\s*{re.escape(m.group(1)[0])}{{{len(m.group(1))},}}\s*$")
            for j in range(i + 1, len(lines)):
                if close.match(lines[j]):
                    flags[i:j + 1] = [True] * (j + 1 - i)
                    i = j
                    break
                if _RELEASE_RE.match(lines[j]):
                    break
        i += 1
    return flags


def _mask(text: str) -> str:
    """``text`` with fenced lines blanked out to the same length, for searching."""
    lines = text.split("\n")
    return "\n".join("x" * len(line) if fenced else line
                     for line, fenced in zip(lines, _fenced(lines)))


def _fragment_files(root: Path) -> list[Path]:
    folder = root / FRAGMENT_DIR
    if not folder.is_dir():
        return []
    files = [p for p in folder.iterdir()
             if p.name.lower() != "readme.md" and not p.name.startswith(".")]
    return sorted(files, key=lambda p: p.name.removesuffix(".md"))  # x.md before x.2.md


def _configured_tool(root: Path) -> str | None:
    if any((root / name).is_file() for name in (".changie.yaml", ".changie.yml")):
        return "changie"
    if (root / "towncrier.toml").is_file():
        return "towncrier"
    if (root / FRAGMENT_DIR / "scriv.ini").is_file():
        return "scriv"
    for name in ("pyproject.toml", "setup.cfg", "tox.ini"):
        path = root / name
        # Only ASCII table names matter here, so any encoding will do.
        text = path.read_bytes().decode("utf-8", "replace") if path.is_file() else ""
        m = re.search(r"^\[(?:tool[.:])?(towncrier|scriv)\]", text, re.M)
        if m:
            return m.group(1)
    return None


def detect(root: Path) -> Layout:
    """The project's layout. A configured tool always wins over Anchor's own."""
    tool = _configured_tool(root)
    if tool:
        return Layout(FRAGMENTS, tool)
    folder = root / FRAGMENT_DIR
    readme = folder / "README.md"
    if readme.is_file() and _MARKER.encode() in readme.read_bytes():
        return Layout(FRAGMENTS, ANCHOR)
    if folder.is_dir() and any(folder.iterdir()):
        return Layout(FRAGMENTS, None)  # someone else's scheme: leave it alone
    return Layout(SINGLE) if (root / CHANGELOG).is_file() else Layout(NONE)


def _tracked(root: Path) -> set[str] | None:
    """Tracked names in the fragment directory, or None outside git."""
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--", FRAGMENT_DIR],
        capture_output=True, text=True, check=False,
    )
    if out.returncode != 0:
        return None
    return {Path(name).name for name in out.stdout.split("\0") if name}


def fragments(root: Path) -> list[Path]:
    """Files a release folds. In git, tracked ones only: the rest are not shipping."""
    if not detect(root).ours:
        return []
    tracked = _tracked(root)
    return [p for p in _fragment_files(root) if tracked is None or p.name in tracked]


def untracked_fragments(root: Path) -> list[Path]:
    if not detect(root).ours:
        return []
    shipping = set(fragments(root))
    return [p for p in _fragment_files(root) if p not in shipping]


def bad_fragments(root: Path) -> list[str]:
    """Fragments a fold would lose: misnamed, empty, or not a regular file."""
    return [
        p.name for p in fragments(root)
        if p.is_symlink() or not p.is_file()
        or not _FRAGMENT_RE.match(p.name) or not _read(p).strip()
    ]


def ignored(root: Path) -> bool:
    """True when git ignores new fragments (``*.d`` is a common pattern)."""
    return subprocess.run(
        ["git", "-C", str(root), "check-ignore", "--no-index",
         f"{FRAGMENT_DIR}/README.md", f"{FRAGMENT_DIR}/note.changed.md"],
        capture_output=True, check=False,
    ).returncode == 0


def _split(text: str, end_at: re.Pattern[str] = _RELEASE_RE) -> tuple[str, str, str] | None:
    """``(through the Unreleased heading, its body, the rest)``, or None without one."""
    masked = _mask(text)
    m = _UNRELEASED_RE.search(masked)
    if not m:
        return None
    following = end_at.search(masked, m.end())
    end = following.start() if following else len(text)
    return text[:m.end()], text[m.end():end], text[end:]


def has_unreleased(root: Path) -> bool:
    """True when a release has notes to fold, in either layout."""
    if fragments(root):
        return True
    parts = _split(_read(root / CHANGELOG))
    return bool(parts and re.search(r"^[-*] ", _mask(parts[1]), re.M))


def wants_minor(root: Path) -> bool:
    for path in fragments(root):
        m = _FRAGMENT_RE.match(path.name)
        if m and m.group("type") == "added":
            return True
    parts = _split(_read(root / CHANGELOG))
    return bool(parts and re.search(r"^### Added\s*$", _mask(parts[1]), re.M))


def _bullet(text: str) -> str:
    """A fragment's text as a list item."""
    lines = text.replace("\r\n", "\n").strip().split("\n")
    if _BULLET_RE.match(lines[0]):
        return "\n".join(lines)
    rest = [f"  {line}" if line.strip() else "" for line in lines[1:]]
    return "\n".join([f"- {lines[0]}", *rest])


def _merge(body: str, notes: dict[str, list[str]]) -> str:
    """``body`` with each type's notes added under its heading."""
    groups: list[tuple[str, list[str]]] = [("", [])]
    body_lines = body.strip("\n").split("\n")
    for line, fenced in zip(body_lines, _fenced(body_lines)):
        m = _GROUP_RE.match(line)
        if m and not fenced:
            groups.append((m.group(1), []))
        else:
            groups[-1][1].append(line)
    for kind in TYPES:
        if not notes.get(kind):
            continue
        title = kind.capitalize()
        lines = next((g[1] for g in groups if g[0] == title), None)
        if lines is None:
            lines = []
            groups.append((title, lines))
        while lines and not lines[-1].strip():
            lines.pop()
        if not lines:
            lines.append("")
        lines.extend("\n".join(notes[kind]).split("\n"))
    order = {"": -1, **{t.capitalize(): i for i, t in enumerate(TYPES)}}
    groups.sort(key=lambda g: order.get(g[0], len(TYPES)))
    out = []
    for title, lines in groups:
        block = "\n".join(([f"### {title}"] if title else []) + lines).strip("\n")
        if block:
            out.append(block)
    return "\n\n".join(out)


def fold(root: Path, version: str) -> bool:
    """Move unreleased notes into a dated ``version`` section and delete the fragments.

    Returns False, writing nothing, when there is nowhere to fold: no
    ``CHANGELOG.md``, a section for that version already, or no
    ``## [Unreleased]`` heading and no fragments. Raises ``ChangelogError`` for a
    fragment it would lose.
    """
    path = root / CHANGELOG
    if not path.is_file():
        return False
    text = _read(path)
    bare = version.lstrip("v")
    if re.search(rf"^## \[{re.escape(bare)}\]", text, re.M):
        return False
    bad = bad_fragments(root)
    if bad:
        raise ChangelogError(
            f"cannot fold {', '.join(bad)} in {FRAGMENT_DIR}/: each needs some text and "
            f"a name like <slug>.<type>.md, with type one of {', '.join(TYPES)}"
        )
    files = fragments(root)
    # Fragments join the Unreleased groups, so stop before any other `## ` heading.
    parts = _split(text, _HEADING_RE if files else _RELEASE_RE)
    if parts is None and not files:
        return False
    eol = "\r\n" if "\r\n" in text else "\n"
    heading = f"## [{bare}] - {date.today().isoformat()}"
    if not files:
        before, body, after = parts
        _write(path, f"{before.rstrip()}{eol}{eol}{heading}{body}{after}")
        return True
    if parts is None:
        first = _HEADING_RE.search(_mask(text))
        at = first.start() if first else len(text)
        before, body, after = f"{text[:at].rstrip()}{eol}{eol}## [Unreleased]", "", text[at:]
    else:
        before, body, after = parts
    notes: dict[str, list[str]] = {}
    for file in files:
        notes.setdefault(_FRAGMENT_RE.match(file.name)["type"], []).append(_bullet(_read(file)))
    section = f"\n\n{heading}\n\n{_merge(body.replace(chr(13), ''), notes)}\n"
    if after:
        section += "\n"
    _write(path, before.rstrip() + section.replace("\n", eol) + after)
    for file in files:  # last, so an interrupted fold never loses a note
        file.unlink()
    return True


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower())[:_SLUG_MAX].strip("-")


def has_fragment(root: Path, text: str) -> bool:
    """True when a fragment already says exactly this."""
    return any(p.is_file() and _read(p).strip() == text.strip() for p in _fragment_files(root))


def add_fragment(root: Path, slug: str, kind: str, text: str) -> Path:
    """Write one fragment under a name that is not taken yet."""
    if kind not in TYPES:
        raise ValueError(f"unknown fragment type {kind!r}")
    stem = f"{slugify(slug) or 'change'}.{kind}"
    path = root / FRAGMENT_DIR / f"{stem}.md"
    n = 2
    while path.exists():
        path = root / FRAGMENT_DIR / f"{stem}.{n}.md"
        n += 1
    path.parent.mkdir(exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8")
    return path


def _take_bullets(body: str) -> tuple[list[tuple[str, str]], str]:
    """Split an Unreleased body into ``(type, bullet)`` notes and what stays behind.

    Prose, link references and groups with other headings stay: a release still
    folds whatever is left under ``## [Unreleased]``.
    """
    notes: list[tuple[str, list[str]]] = []
    kept: list[str] = []
    kind: str | None = "changed"
    heading: str | None = None
    current: list[str] | None = None
    lines = body.split("\n")
    fences = _fenced(lines)
    for i, line in enumerate(lines):
        if fences[i] and i and fences[i - 1]:  # inside a fence: stay with its first line
            (kept if current is None else current).append(line)
            continue
        group = _GROUP_RE.match(line)
        if group:
            name = group.group(1).lower()
            kind = name if name in TYPES else None
            current, heading = None, line
            if kind is None:
                kept.append(line)
            continue
        if kind and _BULLET_RE.match(line):
            current = [line]
            notes.append((kind, current))
            continue
        # Indented and blank lines continue a bullet; so does text with no blank before it.
        if current is not None and (not line.strip() or line[0] in " \t" or current[-1].strip()):
            current.append(line)
            continue
        current = None
        if kind and heading and line.strip():
            kept += ["", heading, ""]
            heading = None
        kept.append(line)
    left = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip("\n")
    return [(k, "\n".join(lines).strip()) for k, lines in notes], left


def _note_slug(note: str) -> str:
    """A short name from a note's first words."""
    text = re.sub(r"^[-*] ", "", note.split("\n")[0])
    return "-".join(slugify(text).split("-")[:6])


def _migration_blocker(root: Path) -> str | None:
    """Why this project cannot be migrated, or None when it can."""
    path = root / CHANGELOG
    if detect(root).kind != SINGLE:
        return f"it needs a {CHANGELOG} and no fragment layout"
    if path.is_symlink() or (root / FRAGMENT_DIR).is_symlink():
        return f"{CHANGELOG} or {FRAGMENT_DIR} is a symlink"
    parts = _split(_read(path))
    if parts is None:
        return f"{CHANGELOG} has no `## [Unreleased]` heading"
    if _HEADING_RE.search(_mask(parts[1])):
        return "`## [Unreleased]` holds other `## ` headings; make its groups `### ` first"
    if ignored(root):
        return (f"git ignores {FRAGMENT_DIR}/, so its notes would never be committed; "
                f"add `!{FRAGMENT_DIR}/` to .gitignore first")
    return None


def migrate(root: Path) -> list[Path]:
    """Move each ``## [Unreleased]`` bullet to its own fragment.

    Text from the next release heading on is left byte for byte. Never commits.
    Any failure removes what was written, so it can be run again.
    """
    blocker = _migration_blocker(root)
    if blocker:
        raise ChangelogError(f"cannot migrate: {blocker}")
    path = root / CHANGELOG
    text = _read(path)
    before, body, after = _split(text)
    eol = "\r\n" if "\r\n" in text else "\n"
    notes, left = _take_bullets(body.replace("\r\n", "\n"))
    middle = "\n" + (f"\n{left}\n" if left else "") + ("\n" if after else "")
    folder = root / FRAGMENT_DIR
    done = False
    try:
        folder.mkdir(exist_ok=True)
        (folder / "README.md").write_text(README, encoding="utf-8")
        written = [add_fragment(root, _note_slug(note), kind, note) for kind, note in notes]
        _write(path, before.rstrip() + middle.replace("\n", eol) + after)
        done = True
    finally:
        if not done:
            # The folder was absent or empty before, so all of it is ours to remove.
            shutil.rmtree(folder, ignore_errors=True)
            _write(path, text)
    return written


def upgrade_offer(root: Path) -> str | None:
    """The offer ``/release`` makes to a single-file project, or None."""
    if _migration_blocker(root):
        return None
    return (
        f"{CHANGELOG} keeps unreleased notes in one block, so parallel branches conflict. "
        f"To move them to one file per change in {FRAGMENT_DIR}/: "
        f"python3 {Path(__file__).resolve()} --root {root.resolve()} --migrate"
    )


def tool_note(root: Path) -> str | None:
    """What the operator should know when the fragments are not Anchor's."""
    layout = detect(root)
    tool = layout.tool
    if layout.kind != FRAGMENTS or layout.ours:
        return None
    if tool is None:
        return (f"{FRAGMENT_DIR}/ has no Anchor README.md, so a release does not fold its files; "
                "build its notes into the changelog before tagging")
    return (f"{tool} owns this project's changelog and Anchor does not fold it; "
            f"before tagging run: {TOOL_COMMANDS[tool]}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--migrate", action="store_true",
                    help=f"move `## [Unreleased]` bullets into {FRAGMENT_DIR}/ (no commit)")
    args = ap.parse_args(argv)
    if args.migrate:
        try:
            written = migrate(args.root)
        except (ChangelogError, OSError, UnicodeError) as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"{len(written)} note(s) moved to {FRAGMENT_DIR}/; review and commit")
        return 0
    layout = detect(args.root)
    print(f"layout: {layout.kind}" + (f" ({layout.tool or 'unrecognized'})"
                                      if layout.kind == FRAGMENTS else ""))
    bad = bad_fragments(args.root)
    if bad:
        print("cannot be folded: " + ", ".join(bad), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
