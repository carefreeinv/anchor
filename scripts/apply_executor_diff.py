"""Apply unified diffs from an executor chat reply into a worktree.

Stdlib only. Never shells out to ``patch``. Ambiguous, overlapping, or
role-forbidden paths fail closed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from roles import EXECUTOR, can_write

EDIT_FORMAT = (
    "EDIT FORMAT: after thinking, before the footer, include either a unified "
    "diff or a whole-file fence for every file you change.\n"
    "Unified diff:\n"
    "--- a/path/to/file\n"
    "+++ b/path/to/file\n"
    "@@ -3,3 +3,4 @@\n"
    " def greet(name):\n"
    "-    return \"hi\"\n"
    "+    greeting = f\"hi {name}\"\n"
    "+    return greeting\n"
    " \n"
    "(Example only: copy every ' ' and '-' line character for character from the "
    "FILES block, ~3 unchanged lines around each change; never invent context.)\n"
    "Whole file (preferred if you cannot emit @@ hunks):\n"
    "```path/to/file.py\n"
    "full new contents\n"
    "```\n"
    "or: File: path/to/file.py  then a ```python fence with the full body.\n"
    "New files use --- /dev/null or a fence for a path that does not exist. "
    "If a FILES block is present, those bodies are the current on-disk text — "
    "emit a unified diff or whole-file fence against them; do not ask to cat "
    "or examine the files. A fenced bash/cat/ls block is not an edit and will "
    "not be executed. "
    "Still end with ## Result / ## How to verify / ## Deferred / concerns."
)


class ApplyError(ValueError):
    """Rejected patch: parse error, overlap, path escape, or role deny."""


_CATASTROPHIC_SHRINK = 0.5
_CATASTROPHIC_LINE_FLOOR = 40
_FIRST_HEADING_RE = re.compile(r"(?m)^#{1,6}\s+(.+?)\s*$")


def _first_heading(text: str) -> str | None:
    m = _FIRST_HEADING_RE.search(text or "")
    return m.group(1).strip() if m else None


def catastrophic_replace_reason(path: str, old: str, new: str) -> str | None:
    """Why a whole-file fence must not overwrite ``path``, or None if ok.

    Existing files only. New files (caller has no ``old``) skip this.
    Conservative: <50% of current bytes, or below a ~40-line floor when the
    original is longer than that floor, or the original's first ATX heading
    disappeared.
    """
    old_b, new_b = len(old.encode("utf-8")), len(new.encode("utf-8"))
    old_n, new_n = len(old.splitlines()), len(new.splitlines())
    if old_b > 0 and new_b < _CATASTROPHIC_SHRINK * old_b:
        return (
            f"catastrophic replace of {path}: "
            f"{new_b} bytes is under 50% of {old_b}"
        )
    if old_n > _CATASTROPHIC_LINE_FLOOR and new_n < _CATASTROPHIC_LINE_FLOOR:
        return (
            f"catastrophic replace of {path}: "
            f"{new_n} lines is below the {_CATASTROPHIC_LINE_FLOOR}-line floor "
            f"(had {old_n})"
        )
    heading = _first_heading(old)
    if heading and not re.search(
        rf"(?m)^#{{1,6}}\s+{re.escape(heading)}\s*$",
        new,
    ):
        return (
            f"catastrophic replace of {path}: "
            f"first heading {heading!r} is gone"
        )
    return None


REJECTED_DIR_REL = Path("var") / "patches"
REJECTED_PER_STEP = 10


def save_rejected_patch(
    root: Path, slug: str, step: int, attempt: int, reply: str, error: str
) -> Path:
    """Keep a rejected reply and its error for later replay. Returns the ``.patch``.

    Files are ``var/patches/<slug>/s<step>-a<attempt>.{patch,err}`` (``-2``, ``-3``
    … when a later run reuses an attempt number). The newest
    ``REJECTED_PER_STEP`` pairs per step are kept. The directory ignores itself,
    so a project that tracks ``var/`` cannot commit them by accident.
    """
    base = Path(root) / REJECTED_DIR_REL
    out_dir = base / (re.sub(r"[^\w.-]+", "-", slug).strip(".-") or "goal")
    out_dir.mkdir(parents=True, exist_ok=True)
    ignore = base / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    stem = f"s{step}-a{attempt}"
    # One past the highest suffix in use, so a pruned name is never reused.
    taken = [
        int(m.group(1) or 1)
        for p in out_dir.glob(f"{stem}*.patch")
        if (m := re.fullmatch(rf"{stem}(?:-(\d+))?\.patch", p.name))
    ]
    suffix = f"-{max(taken) + 1}" if taken else ""
    patch = out_dir / f"{stem}{suffix}.patch"
    patch.write_text(reply, encoding="utf-8")
    patch.with_suffix(".err").write_text(error + "\n", encoding="utf-8")
    older = sorted(
        (p for p in out_dir.glob(f"s{step}-a*.patch") if p != patch),
        key=lambda p: (p.stat().st_mtime_ns, p.name),
    )
    for old in older[: max(len(older) - (REJECTED_PER_STEP - 1), 0)]:
        old.unlink()
        old.with_suffix(".err").unlink(missing_ok=True)
    return patch


class NoApplyableHunks(ApplyError):
    """Reply contained no unified-diff hunks."""


@dataclass
class Hunk:
    old_start: int  # 1-based
    old_count: int
    new_start: int
    new_count: int
    lines: list[str]  # including leading ' '/'+'/'-'/'\\'


@dataclass
class FilePatch:
    path: str  # relative posix path
    is_new: bool
    is_delete: bool
    hunks: list[Hunk] = field(default_factory=list)
    whole_body: str | None = None  # set → replace/create entire file


_HUNK_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@",
)
_FENCE_RE = re.compile(r"^```(?:diff|patch|udiff)?\s*$", re.I)


def _strip_fences(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    in_fence = False
    for line in lines:
        if _FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            continue
        out.append(line)
    return "\n".join(out)


def _norm_path(raw: str) -> str:
    s = raw.strip()
    if s.startswith("a/") or s.startswith("b/"):
        s = s[2:]
    s = s.replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s.lstrip("/")


def extract_patches(text: str) -> list[FilePatch]:
    """Parse ``---``/``+++`` unified diffs. A second patch for the same path
    appends hunks (``_apply_hunks`` keeps a non-overlapping prefix).
    """
    body = _strip_fences(text)
    lines = body.splitlines()
    patches: list[FilePatch] = []
    by_path: dict[str, FilePatch] = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.startswith("--- "):
            i += 1
            continue
        old_raw = line[4:].split("\t", 1)[0].strip()
        if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
            i += 1
            continue
        new_raw = lines[i + 1][4:].split("\t", 1)[0].strip()
        i += 2
        is_new = old_raw in ("/dev/null", "a/dev/null")
        is_delete = new_raw in ("/dev/null", "b/dev/null")
        path = _norm_path(new_raw if not is_delete else old_raw)
        if not path or path == "dev/null":
            raise ApplyError("unified diff has empty path")
        hunks: list[Hunk] = []
        while i < len(lines) and lines[i].startswith("@@ "):
            m = _HUNK_RE.match(lines[i])
            if not m:
                raise ApplyError(f"malformed hunk header: {lines[i]!r}")
            old_start = int(m.group(1))
            old_count = int(m.group(2) if m.group(2) is not None else "1")
            new_start = int(m.group(3))
            new_count = int(m.group(4) if m.group(4) is not None else "1")
            i += 1
            hlines: list[str] = []
            while i < len(lines):
                hl = lines[i]
                if hl.startswith("--- ") or hl.startswith("@@ "):
                    break
                if hl.startswith("\\"):  # "\ No newline at end of file"
                    hlines.append(hl)
                    i += 1
                    continue
                if hl.startswith((" ", "+", "-")):
                    hlines.append(hl)
                    i += 1
                    continue
                break
            hunks.append(
                Hunk(old_start, old_count, new_start, new_count, hlines)
            )
        if not hunks and not is_new and not is_delete:
            raise ApplyError(f"no hunks for {path}")
        if path in by_path:
            prev = by_path[path]
            prev.hunks.extend(hunks)
            prev.is_new = prev.is_new or is_new
            prev.is_delete = prev.is_delete or is_delete
        else:
            fp = FilePatch(path, is_new, is_delete, hunks)
            by_path[path] = fp
            patches.append(fp)
    return patches


_FENCE_OPEN_RE = re.compile(r"^```([^\s`]+)?\s*$")
_FILE_HEADER_RE = re.compile(
    r"^(?:#{1,6}\s*)?(?:File|FILE|path|Path)\s*:\s+(\S+)\s*$",
)
_PATHISH = re.compile(r"^[\w./+-]+\.[\w.+-]+$")
_LANG_TAGS = frozenset(
    {
        "python", "py", "diff", "patch", "udiff", "text", "txt", "md",
        "markdown", "json", "yaml", "yml", "toml", "bash", "sh", "js",
        "ts", "tsx", "rs", "go", "c", "cpp", "java", "html", "css",
        "ini", "cfg", "xml", "sql", "rb", "php", "swift", "kt",
    }
)


def extract_file_blocks(text: str) -> list[FilePatch]:
    """Parse fenced whole-file bodies. Overlapping paths are an error."""
    patches, _residual = _extract_file_blocks(text)
    return patches


def _extract_file_blocks(text: str) -> tuple[list[FilePatch], str]:
    """Return (patches, residual text with those fences removed).

    Residual is what ``extract_patches`` may scan: a fenced ``notes.md`` whose
    body quotes ``--- a/other`` must not become a second patch.
    """
    lines = text.splitlines()
    keep = [True] * len(lines)
    by_path: dict[str, FilePatch] = {}
    pending_header: str | None = None
    pending_header_i: int | None = None
    i = 0
    while i < len(lines):
        hdr = _FILE_HEADER_RE.match(lines[i].strip())
        if hdr:
            pending_header = _norm_path(hdr.group(1).strip("`"))
            pending_header_i = i
            i += 1
            continue
        m = _FENCE_OPEN_RE.match(lines[i].strip())
        if not m:
            if lines[i].strip() == "" and pending_header:
                i += 1
                continue
            pending_header = None
            pending_header_i = None
            i += 1
            continue
        tag = (m.group(1) or "").strip()
        path: str | None = None
        header_i = pending_header_i
        if pending_header:
            path = pending_header
        elif tag and tag.lower() not in _LANG_TAGS:
            path = _norm_path(tag)
        pending_header = None
        pending_header_i = None
        fence_open = i
        i += 1
        body_lines: list[str] = []
        closed = False
        while i < len(lines):
            if lines[i].strip() == "```":
                closed = True
                i += 1
                break
            body_lines.append(lines[i])
            i += 1
        if not closed:
            continue
        body = "\n".join(body_lines)
        if not body.strip() or _is_path_only_body(body):
            # Empty fence, or a body that is only an existing-repo path
            # (```python / mcp/foo.py ```) — not a whole-file edit.
            for j in range(
                header_i if header_i is not None else fence_open, i
            ):
                keep[j] = False
            continue
        if path is None:
            continue
        if not path or path == "dev/null":
            raise ApplyError("file block has empty path")
        if path in by_path:
            raise ApplyError(f"overlapping patches for {path}")
        if not body.endswith("\n"):
            body += "\n"
        by_path[path] = FilePatch(
            path, is_new=False, is_delete=False, hunks=[], whole_body=body
        )
        start_mask = header_i if header_i is not None else fence_open
        for j in range(start_mask, i):
            keep[j] = False
    residual = "\n".join(ln for k, ln in zip(keep, lines) if k)
    return list(by_path.values()), residual


def _resolve(worktree: Path, rel: str) -> Path:
    if rel.startswith("/") or rel.startswith("..") or "/../" in f"/{rel}/":
        raise ApplyError(f"path escapes worktree: {rel}")
    wt = worktree.resolve()
    dest = (wt / rel).resolve()
    try:
        dest.relative_to(wt)
    except ValueError as exc:
        raise ApplyError(f"path escapes worktree: {rel}") from exc
    return dest


def _locate_hunk(body: list[str], expected: list[str], hint: int, path: str) -> int:
    """Where ``expected`` sits in ``body``: the claimed line if it matches, else by content.

    Line numbers from a model are unreliable (and meaningless against an excerpt it
    was shown without them), so a block that is not at the claimed offset is searched
    for. A search hit must be unambiguous: an exact match first, then one that ignores
    surrounding whitespace; two equally good places is a refusal, not a guess.
    """
    n = len(expected)
    if 0 <= hint and hint + n <= len(body) and body[hint:hint + n] == expected:
        return hint
    def strip(xs: list[str]) -> list[str]:
        return [x.strip() for x in xs]
    want_norm = strip(expected)
    for want, view in ((expected, lambda i: body[i:i + n]),
                       (want_norm, lambda i: strip(body[i:i + n]))):
        if not any(x.strip() for x in want):
            break
        hits = [i for i in range(len(body) - n + 1) if view(i) == want]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise ApplyError(f"hunk context is ambiguous in {path}: {len(hits)} matches")
    actual = body[hint:hint + n] if hint >= 0 else []
    raise ApplyError(
        f"hunk context mismatch in {path}: expected {expected!r} got {actual!r}"
    )


def _apply_hunks(
    original: list[str], hunks: list[Hunk], path: str, *, new_file: bool = False
) -> list[str]:
    """Apply hunks; ``original`` is lines *without* trailing ``\\n`` stripped —
    each element includes its newline if present except we use splitlines(True).
    """
    # Work on newline-preserving lines.
    lines = list(original)
    # Convert to no-nl list for indexing, remember whether file ended with nl.
    ended_nl = (not lines and new_file) or (bool(lines) and lines[-1].endswith("\n"))
    body = [ln[:-1] if ln.endswith("\n") else ln for ln in lines]

    kept: list[Hunk] = []
    ranges: list[tuple[int, int]] = []
    for h in hunks:
        old_end = h.old_start + max(h.old_count, 0)
        if any(not (old_end <= s or h.old_start >= e) for s, e in ranges):
            continue
        ranges.append((h.old_start, old_end))
        kept.append(h)
    if not kept and hunks:
        raise ApplyError(f"overlapping hunks in {path}")
    resolved: list[tuple[int, int, list[str], list[str], Hunk]] = []
    for h in kept:
        expected: list[str] = []
        replacement: list[str] = []
        for hl in h.lines:
            if hl.startswith("\\"):
                continue
            tag, rest = hl[0], hl[1:]
            if tag == " ":
                expected.append(rest)
                replacement.append(rest)
            elif tag == "-":
                expected.append(rest)
            elif tag == "+":
                replacement.append(rest)
            else:
                raise ApplyError(f"bad hunk line in {path}: {hl!r}")
        if h.old_count == 0:
            if h.old_start < 0 or h.old_start > len(body):
                raise ApplyError(f"hunk offset out of range in {path}")
            resolved.append((h.old_start, 0, [], replacement, h))
            continue
        at = _locate_hunk(body, expected, max(h.old_start - 1, 0), path)
        resolved.append((at, len(expected), expected, replacement, h))
    spans = sorted((at, at + n) for at, n, *_ in resolved if n)
    for (_, a_end), (b_start, _) in zip(spans, spans[1:]):
        if b_start < a_end:
            raise ApplyError(f"overlapping hunks in {path}")
    for at, n, _expected, replacement, _h in sorted(resolved, key=lambda r: r[0], reverse=True):
        body[at : at + n] = replacement

    if not body:
        return []
    out = [ln + "\n" for ln in body]
    if not ended_nl and out:
        out[-1] = out[-1].rstrip("\n")
    return out


def _is_path_only_body(body: str) -> bool:
    """True when the fence body is a single nested repo path and nothing else.

    A one-line create whose contents are not a path still applies. Nested
    ``mcp/.../server.py``-shaped bodies are explore replies, not file contents.
    """
    lines = [ln.strip().strip("`") for ln in body.splitlines() if ln.strip()]
    if len(lines) != 1:
        return False
    return bool(_PATHISH.match(lines[0]) and "/" in lines[0])


_PREFLIGHT_RE = re.compile(r"(?im)^(?:-\s*)?Goal restated\?")
_FENCED_SHELL_RE = re.compile(r"(?im)^```(?:bash|sh|shell|zsh)\s*$")
_SHELL_VERB_RE = re.compile(r"(?im)^\s*(?:sudo\s+)?(?:cat|ls|find|head|sed|awk|wc)\s+\S")
_LET_ME_RE = re.compile(
    r"(?i)\blet me\s+(?:cat|ls|examine|read|look(?:\s+at)?|open)\b"
)


def is_explore_only_reply(text: str) -> bool:
    """Preflight / fake-shell transcript with no applyable hunk.

    Used to skip a second FORMAT retry: the retry tonight was the same
    checklist. A real missing-footer prose reply is not explore-only.
    """
    if reply_has_applyable(text):
        return False
    has_preflight = bool(_PREFLIGHT_RE.search(text or ""))
    has_fake_shell = bool(
        _FENCED_SHELL_RE.search(text or "") and _SHELL_VERB_RE.search(text or "")
    )
    has_let_me = bool(_LET_ME_RE.search(text or ""))
    return bool(has_preflight or has_fake_shell or has_let_me)


def reply_has_applyable(text: str) -> bool:
    """True when ``text`` contains a whole-file fence or a unified-diff patch.

    Overlapping or malformed patches still count as applyable so
    ``apply_reply`` can record APPLY instead of crashing the probe.
    """
    blocks, residual = _extract_file_blocks(text)
    if blocks:
        return True
    try:
        return bool(extract_patches(residual))
    except ApplyError:
        return True


def apply_reply(
    text: str,
    worktree: Path,
    *,
    extra_deny: tuple[str, ...] = (),
) -> list[str]:
    """Write patches from ``text`` under ``worktree``. Returns relative paths."""
    blocks, residual = _extract_file_blocks(text)
    patches = extract_patches(residual)
    if patches and blocks:
        patch_paths = {p.path for p in patches}
        blocks = [b for b in blocks if b.path not in patch_paths]
        patches = list(patches) + list(blocks)
    elif not patches:
        patches = blocks
    if not patches:
        raise NoApplyableHunks("no applyable hunks in executor reply")
    written: list[str] = []
    for p in patches:
        rel = p.path.replace("\\", "/")
        if rel == ".plans" or rel.startswith(".plans/"):
            raise ApplyError(f"executor may not write {p.path}")
        if not can_write(EXECUTOR, p.path, extra_deny=extra_deny):
            raise ApplyError(f"executor may not write {p.path}")
        dest = _resolve(worktree, p.path)
        if p.whole_body is not None:
            if "\0" in p.whole_body:
                raise ApplyError(f"binary body refused for {p.path}")
            if dest.is_file():
                old = dest.read_text(encoding="utf-8")
                reason = catastrophic_replace_reason(p.path, old, p.whole_body)
                if reason:
                    raise ApplyError(reason)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(p.whole_body, encoding="utf-8")
            written.append(p.path)
            continue
        if p.is_delete:
            if dest.exists():
                dest.unlink()
            written.append(p.path)
            continue
        if p.is_new:
            if dest.exists():
                raise ApplyError(f"refusing to overwrite existing {p.path}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            new_lines = _apply_hunks([], p.hunks, p.path, new_file=True)
            dest.write_text("".join(new_lines), encoding="utf-8")
            written.append(p.path)
            continue
        if not dest.is_file():
            raise ApplyError(f"missing file {p.path}")
        original = dest.read_text(encoding="utf-8").splitlines(keepends=True)
        dest.write_text("".join(_apply_hunks(original, p.hunks, p.path)), encoding="utf-8")
        written.append(p.path)
    return written
