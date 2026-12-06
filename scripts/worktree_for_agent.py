#!/usr/bin/env python3
"""Per-agent git worktrees so parallel workers do not share one HEAD.

Leases under ``.plans/.leases/`` coordinate *which plan* an agent owns.
Worktrees coordinate *where that agent edits code* — one checkout (and thus one
branch tip) per ``agent_id``.

Layout (default)::

  <project>/var/worktrees/<safe-agent-id>/   # git worktree path (var/ gitignored)
  <project>/var/worktrees/registry.json      # local map agent_id → path/branch

Integration branch::

  prefer existing ``dev``, else ``develop``;
  if neither exists, create ``dev`` from ``main`` (else ``master``).

Usage::

  python scripts/worktree_for_agent.py ensure --project . --agent-id mid-1
  python scripts/worktree_for_agent.py ensure --project . --agent-id mid-1 \\
      --slug fix-login
  python scripts/worktree_for_agent.py list --project .
  python scripts/worktree_for_agent.py path --project . --agent-id mid-1
  python scripts/worktree_for_agent.py remove --project . --agent-id mid-1

Several processes (watchers in different terminals) may share one repository:
:func:`repo_lock` is the per-repository lock, shared by every worktree, that
serializes their git changes (branch and worktree creation, lane commits, pulls,
merges, promotion, release). It is an OS file lock, so the kernel frees it when
its holder dies, and it is never held during a model call.

Exit codes: 0 ok, 1 nothing / missing, 2 usage or hard error.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

INTEGRATION_CANDIDATES = ("dev", "develop")
TRUNK_CANDIDATES = ("main", "master")
DEFAULT_REL_ROOT = Path("var") / "worktrees"
REGISTRY_NAME = "registry.json"
LOCKS_DIRNAME = "anchor-locks"
REPO_LOCK_NAME = "repo.lock"
REPO_LOCK_TIMEOUT_ENV = "ANCHOR_REPO_LOCK_TIMEOUT"
DEFAULT_REPO_LOCK_TIMEOUT = 60.0
_LOCK_POLL_S = 0.05


class WorktreeError(Exception):
    """User-facing failure (missing git, no trunk, etc.)."""


class DirtyWorktreeError(WorktreeError):
    """Switching feature branches would carry uncommitted files onto the next slug."""


class RepoBusy(WorktreeError):
    """Another process held the repository lock for the whole bounded wait."""


# --- OS file locks ------------------------------------------------------------


def _try_os_lock(fd: int) -> bool:
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _os_unlock(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(fd, fcntl.LOCK_UN)


class FileLock:
    """An exclusive OS lock on ``path``; the kernel frees it when the holder dies.

    The file is never deleted (deleting a lock file races other openers), so a
    file left by a dead process is simply free. The holder writes its pid into
    the file for messages only; the lock itself, never the pid, decides.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._fd: int | None = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def acquire(self, timeout: float = 0.0) -> bool:
        """Take the lock, waiting at most ``timeout`` seconds. False when busy."""
        if self._fd is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        deadline = time.monotonic() + max(0.0, timeout)
        while not _try_os_lock(fd):
            if time.monotonic() >= deadline:
                os.close(fd)
                return False
            time.sleep(_LOCK_POLL_S)
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        self._fd = fd
        return True

    def release(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            _os_unlock(fd)
        finally:
            os.close(fd)

    def holder_pid(self) -> int | None:
        """The pid the last holder wrote (diagnostics only; may be stale)."""
        try:
            return int(self.path.read_text(encoding="ascii").strip() or "0") or None
        except (OSError, ValueError):
            return None

    def is_held_elsewhere(self) -> bool:
        """True when a live process (or this one, via another handle) holds it."""
        if self._fd is not None or not self.path.is_file():
            return self._fd is not None
        try:
            fd = os.open(self.path, os.O_RDWR)
        except OSError:
            return False
        try:
            if not _try_os_lock(fd):
                return True
            _os_unlock(fd)
            return False
        finally:
            os.close(fd)


def git_common_dir(project: Path) -> Path | None:
    """The git dir every worktree of ``project`` shares, or None outside git."""
    try:
        r = _run(["git", "rev-parse", "--git-common-dir"], cwd=Path(project), check=False)
    except OSError:
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    return (Path(project) / r.stdout.strip()).resolve()


def locks_dir(project: Path) -> Path | None:
    """Anchor's per-repository lock directory (inside the shared git dir)."""
    common = git_common_dir(project)
    return common / LOCKS_DIRNAME if common is not None else None


def repo_lock_timeout() -> float:
    raw = os.environ.get(REPO_LOCK_TIMEOUT_ENV, "").strip()
    try:
        return max(0.0, float(raw)) if raw else DEFAULT_REPO_LOCK_TIMEOUT
    except ValueError:
        return DEFAULT_REPO_LOCK_TIMEOUT


_held_repo_locks: dict[Path, int] = {}


@contextlib.contextmanager
def repo_lock(project: Path, *, timeout: float | None = None) -> Iterator[None]:
    """Hold the per-repository git lock (shared across worktrees) for the block.

    Re-entrant within one process. Waits at most ``timeout`` seconds (default
    ``$ANCHOR_REPO_LOCK_TIMEOUT`` or 60), then raises :class:`RepoBusy`. Outside
    a git repository there is nothing to serialize and the block just runs.
    Never touches git's own lock files (``index.lock`` and friends).
    """
    where = locks_dir(Path(project))
    if where is None:
        yield
        return
    path = where / REPO_LOCK_NAME
    if _held_repo_locks.get(path):
        _held_repo_locks[path] += 1
        try:
            yield
        finally:
            _held_repo_locks[path] -= 1
        return
    lock = FileLock(path)
    wait = repo_lock_timeout() if timeout is None else timeout
    if not lock.acquire(wait):
        pid = lock.holder_pid()
        raise RepoBusy(
            f"repository busy: another anchor process{f' (pid {pid})' if pid else ''} "
            f"held {path} for {wait:g}s; retry later"
        )
    _held_repo_locks[path] = 1
    try:
        yield
    finally:
        _held_repo_locks.pop(path, None)
        lock.release()


@dataclass
class WorktreeRecord:
    agent_id: str
    path: str
    branch: str
    integration: str
    project: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> WorktreeRecord:
        return cls(
            agent_id=str(data["agent_id"]),
            path=str(data["path"]),
            branch=str(data["branch"]),
            integration=str(data.get("integration") or ""),
            project=str(data.get("project") or ""),
        )


def _run(
    args: list[str],
    *,
    cwd: Path | None = None,
    check: bool = True,
    capture: bool = True,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=capture,
        check=check,
    )


def safe_agent_id(agent_id: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "-", (agent_id or "").strip())
    s = s.strip(".-") or "agent"
    return s[:80]


def resolve_project(project: str | Path | None = None) -> Path:
    if project:
        root = Path(project).expanduser().resolve()
        if not root.is_dir():
            raise WorktreeError(f"project is not a directory: {root}")
        return root
    try:
        r = _run(["git", "rev-parse", "--show-toplevel"])
    except (OSError, subprocess.CalledProcessError) as exc:
        raise WorktreeError(
            "not inside a git repo; pass --project /path/to/repo"
        ) from exc
    return Path(r.stdout.strip()).resolve()


def assert_git_repo(project: Path) -> None:
    try:
        _run(["git", "rev-parse", "--git-dir"], cwd=project)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise WorktreeError(f"not a git repository: {project}") from exc


def _local_branches(project: Path) -> set[str]:
    r = _run(["git", "branch", "--format=%(refname:short)"], cwd=project)
    return {ln.strip() for ln in r.stdout.splitlines() if ln.strip()}


def _remote_branches(project: Path, remote: str = "origin") -> set[str]:
    try:
        r = _run(
            ["git", "branch", "-r", "--format=%(refname:short)"],
            cwd=project,
            check=False,
        )
    except OSError:
        return set()
    out: set[str] = set()
    prefix = f"{remote}/"
    for ln in r.stdout.splitlines():
        name = ln.strip()
        if name.startswith(prefix) and "->" not in name:
            out.add(name[len(prefix) :])
    return out


def _ref_exists(project: Path, ref: str) -> bool:
    r = _run(
        ["git", "rev-parse", "--verify", "--quiet", ref],
        cwd=project,
        check=False,
    )
    return r.returncode == 0


def ensure_integration_branch(
    project: Path,
    *,
    push: bool = False,
) -> tuple[str, bool]:
    """Return (branch_name, created). Prefer dev/develop; else create dev from trunk."""
    assert_git_repo(project)
    with repo_lock(project):
        return _ensure_integration_branch(project, push=push)


def _ensure_integration_branch(project: Path, *, push: bool) -> tuple[str, bool]:
    local = _local_branches(project)
    remote = _remote_branches(project)

    for name in INTEGRATION_CANDIDATES:
        if name in local or _ref_exists(project, name):
            return name, False
        if name in remote:
            _run(
                ["git", "branch", "--track", name, f"origin/{name}"],
                cwd=project,
                check=False,
            )
            if name in _local_branches(project) or _ref_exists(project, name):
                return name, False
            # fallback: create local from origin without --track issues
            _run(["git", "branch", name, f"origin/{name}"], cwd=project)
            return name, False

    trunk: str | None = None
    for name in TRUNK_CANDIDATES:
        if name in local or _ref_exists(project, name):
            trunk = name
            break
        if name in remote:
            trunk = f"origin/{name}"
            break
    if not trunk:
        raise WorktreeError(
            "no integration branch (dev/develop) and no trunk (main/master); "
            "cannot create dev — stop and ask a human"
        )

    # Create local dev from trunk
    if _ref_exists(project, "dev"):
        return "dev", False
    _run(["git", "branch", "dev", trunk], cwd=project)
    created = True
    if push:
        r = _run(
            ["git", "push", "-u", "origin", "dev"],
            cwd=project,
            check=False,
        )
        if r.returncode != 0:
            # Non-fatal: local dev still usable
            pass
    return "dev", created


def worktrees_root(project: Path) -> Path:
    return (project / DEFAULT_REL_ROOT).resolve()


def _ensure_var_gitignored(project: Path) -> None:
    """Append ``var/`` to root .gitignore if missing (scaffold/config also do this)."""
    gi = project / ".gitignore"
    if gi.is_file():
        text = gi.read_text(encoding="utf-8")
        for raw in text.splitlines():
            line = raw.strip()
            if line in {"var/", "/var/", "var", "/var", "var/**", "/var/**", "**/var/"}:
                return
        if text and not text.endswith("\n"):
            text += "\n"
        if text and not text.endswith("\n\n"):
            text += "\n"
        text += "# Anchor local state (worktrees, caches) — never commit\nvar/\n"
        gi.write_text(text, encoding="utf-8")
    else:
        gi.write_text(
            "# Anchor local state (worktrees, caches) — never commit\nvar/\n",
            encoding="utf-8",
        )


def registry_path(project: Path) -> Path:
    return worktrees_root(project) / REGISTRY_NAME


def load_registry(project: Path) -> dict[str, WorktreeRecord]:
    path = registry_path(project)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    agents = data.get("agents") if isinstance(data, dict) else None
    if not isinstance(agents, dict):
        return {}
    out: dict[str, WorktreeRecord] = {}
    for k, v in agents.items():
        if isinstance(v, dict):
            try:
                out[str(k)] = WorktreeRecord.from_dict(v)
            except (KeyError, TypeError, ValueError):
                continue
    return out


def save_registry(project: Path, records: dict[str, WorktreeRecord]) -> None:
    root = worktrees_root(project)
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "project": str(project),
        "agents": {k: v.to_dict() for k, v in sorted(records.items())},
    }
    registry_path(project).write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )


def worktree_path_for(project: Path, agent_id: str) -> Path:
    return worktrees_root(project) / safe_agent_id(agent_id)


def list_git_worktrees(project: Path) -> list[dict[str, str]]:
    """Parse ``git worktree list --porcelain``."""
    r = _run(["git", "worktree", "list", "--porcelain"], cwd=project)
    entries: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    for line in r.stdout.splitlines():
        if not line.strip():
            if cur:
                entries.append(cur)
                cur = {}
            continue
        if line.startswith("worktree "):
            if cur:
                entries.append(cur)
            cur = {"path": line[len("worktree ") :].strip()}
        elif line.startswith("HEAD "):
            cur["head"] = line[len("HEAD ") :].strip()
        elif line.startswith("branch "):
            ref = line[len("branch ") :].strip()
            cur["branch"] = ref.removeprefix("refs/heads/")
        elif line == "detached":
            cur["branch"] = "(detached)"
        elif line.startswith("bare"):
            cur["bare"] = "1"
    if cur:
        entries.append(cur)
    return entries


def _worktree_registered(project: Path, path: Path) -> bool:
    path = path.resolve()
    for e in list_git_worktrees(project):
        try:
            if Path(e.get("path", "")).resolve() == path:
                return True
        except OSError:
            continue
    return False


def _worktree_path_for_branch(project: Path, branch: str) -> Path | None:
    """Path of the worktree that currently has ``branch`` checked out, if any."""
    want = branch.strip()
    if not want:
        return None
    for e in list_git_worktrees(project):
        if e.get("branch") == want and e.get("path"):
            try:
                return Path(e["path"]).resolve()
            except OSError:
                continue
    return None


def _dirty_paths(path: Path) -> list[str]:
    """Porcelain status lines (tracked changes and untracked files) under ``path``."""
    r = _run(["git", "status", "--porcelain"], cwd=path, check=False)
    return [ln for ln in (r.stdout or "").splitlines() if ln.strip()]


def _current_branch(path: Path) -> str:
    r = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=path, check=False)
    return (r.stdout or "").strip()


def feature_branch_name(slug: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._/-]+", "-", slug.strip())
    s = s.strip("/-") or "work"
    if s.startswith("feature/") or s.startswith("feat/"):
        return s
    return f"feature/{s}"


def agent_base_branch(agent_id: str) -> str:
    """Long-lived branch for this agent's worktree (not the feature branch)."""
    return f"agent/{safe_agent_id(agent_id)}"


def ensure_worktree(
    project: Path,
    agent_id: str,
    *,
    slug: str | None = None,
    push_integration: bool = False,
) -> WorktreeRecord:
    """Create or reuse a worktree for agent_id; optional feature branch for slug.

    Runs under :func:`repo_lock`, so parallel agents never race on branch or
    worktree creation; a lock held past the wait raises :class:`RepoBusy`.
    """
    project = project.resolve()
    assert_git_repo(project)
    if not agent_id or not str(agent_id).strip():
        raise WorktreeError("--agent-id is required")
    with repo_lock(project):
        return _ensure_worktree(
            project, agent_id, slug=slug, push_integration=push_integration,
        )


def _ensure_worktree(
    project: Path,
    agent_id: str,
    *,
    slug: str | None,
    push_integration: bool,
) -> WorktreeRecord:
    integration, created_int = ensure_integration_branch(
        project, push=push_integration
    )
    # Ensure var/ exists and is ignored even if project was never re-scaffolded
    worktrees_root(project).mkdir(parents=True, exist_ok=True)
    _ensure_var_gitignored(project)
    records = load_registry(project)
    if slug:
        feat_early = feature_branch_name(slug)
        holder = _worktree_path_for_branch(project, feat_early)
        if holder is not None:
            wt_root = worktrees_root(project).resolve()
            try:
                holder.relative_to(wt_root)
            except ValueError:
                raise WorktreeError(
                    f"feature branch {feat_early!r} is already checked out at "
                    f"{holder} (not under {wt_root}); free that checkout or "
                    f"continue there"
                ) from None
            rec = WorktreeRecord(
                agent_id=agent_id,
                path=str(holder),
                branch=feat_early,
                integration=integration,
                project=str(project),
            )
            records[agent_id] = rec
            save_registry(project, records)
            return rec
    path = worktree_path_for(project, agent_id)
    base_branch = agent_base_branch(agent_id)

    # Create agent base branch from integration if missing
    if not _ref_exists(project, base_branch):
        _run(["git", "branch", base_branch, integration], cwd=project)

    if path.is_dir() and _worktree_registered(project, path):
        # Already linked
        pass
    elif path.exists() and not _worktree_registered(project, path):
        raise WorktreeError(
            f"path exists but is not a registered git worktree: {path} "
            f"(remove it or choose another agent-id)"
        )
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        # If branch already checked out elsewhere, git worktree add fails —
        # use -B only when creating fresh worktree on new branch tip.
        r = _run(
            ["git", "worktree", "add", str(path), base_branch],
            cwd=project,
            check=False,
        )
        if r.returncode != 0:
            # Branch might be checked out in main tree — force new branch tip
            err = (r.stderr or r.stdout or "").strip()
            if "already used by worktree" in err or "already checked out" in err:
                # Create unique branch from integration
                alt = f"{base_branch}-wt"
                if not _ref_exists(project, alt):
                    _run(["git", "branch", alt, integration], cwd=project)
                base_branch = alt
                r2 = _run(
                    ["git", "worktree", "add", str(path), base_branch],
                    cwd=project,
                    check=False,
                )
                if r2.returncode != 0:
                    raise WorktreeError(
                        f"git worktree add failed: {(r2.stderr or r2.stdout or err).strip()}"
                    )
            else:
                raise WorktreeError(
                    f"git worktree add failed: {err or 'unknown error'}"
                )

    branch = base_branch
    if slug:
        feat = feature_branch_name(slug)
        # Create/switch feature branch inside the worktree
        if not _ref_exists(project, feat):
            _run(["git", "branch", feat, integration], cwd=project)
        previous = _current_branch(path)
        if previous != feat:
            dirty = _dirty_paths(path)
            if dirty:
                shown = "\n  ".join(dirty[:20])
                more = f"\n  ... and {len(dirty) - 20} more" if len(dirty) > 20 else ""
                raise DirtyWorktreeError(
                    f"worktree {path} is dirty on {previous!r}; refusing to "
                    f"check out {feat!r} on top of it (files left intact). "
                    f"Commit or discard them, then retry:\n  {shown}{more}"
                )
        r = _run(
            ["git", "checkout", feat],
            cwd=path,
            check=False,
        )
        if r.returncode != 0:
            err = (r.stderr or r.stdout or "").strip()
            # `feat` is guaranteed to already exist by this point (created just
            # above, or pre-existing). A plain checkout can only fail here for one
            # common real-world reason: it's already checked out in another
            # worktree. Refuse rather than fall through to `git checkout -B`,
            # which would force-reset `feat` to `integration`'s tip and silently
            # discard every commit it had — the same failure mode the sibling
            # `base_branch` fallback above deliberately avoids by creating a
            # *new* branch name instead of resetting an existing one. See
            # .plans/bugs/worktree-for-agent-branch-reset(.local).md for the
            # reproduced data-loss incident this guards against.
            if "already used by worktree" in err or "already checked out" in err:
                raise WorktreeError(
                    f"feature branch {feat!r} is already checked out in another "
                    f"worktree, so it was left untouched (not reset): {err}. "
                    f"Free that worktree, run ensure() with a different --slug, "
                    f"or check out {feat!r} there and continue manually."
                )
            # Some other, unconfirmed failure reason — keep the previous
            # create-in-worktree behavior rather than assuming it's unsafe too.
            r2 = _run(
                ["git", "checkout", "-B", feat, integration],
                cwd=path,
                check=False,
            )
            if r2.returncode != 0:
                raise WorktreeError(
                    f"could not checkout feature branch {feat!r} in worktree: "
                    f"{(r2.stderr or r2.stdout or err).strip()}"
                )
        branch = feat

    rec = WorktreeRecord(
        agent_id=agent_id,
        path=str(path.resolve()),
        branch=branch,
        integration=integration,
        project=str(project),
    )
    records[agent_id] = rec
    save_registry(project, records)
    # Stash note for callers
    rec_extra = rec
    if created_int:
        # annotate via return only; CLI prints
        pass
    return rec_extra


def remove_worktree(
    project: Path,
    agent_id: str,
    *,
    force: bool = False,
    delete_branch: bool = False,
) -> bool:
    """Remove worktree for agent_id. Returns True if something was removed."""
    project = project.resolve()
    assert_git_repo(project)
    records = load_registry(project)
    path = worktree_path_for(project, agent_id)
    rec = records.get(agent_id)
    if rec:
        path = Path(rec.path)

    removed = False
    if _worktree_registered(project, path) or path.is_dir():
        args = ["git", "worktree", "remove"]
        if force:
            args.append("--force")
        args.append(str(path))
        r = _run(args, cwd=project, check=False)
        if r.returncode != 0:
            # prune stale
            _run(["git", "worktree", "prune"], cwd=project, check=False)
            if path.is_dir():
                r2 = _run(
                    ["git", "worktree", "remove", "--force", str(path)],
                    cwd=project,
                    check=False,
                )
                if r2.returncode != 0 and path.is_dir():
                    raise WorktreeError(
                        f"could not remove worktree {path}: "
                        f"{(r2.stderr or r.stderr or '').strip()}"
                    )
        removed = True

    if delete_branch and rec and rec.branch.startswith(("feature/", "feat/", "agent/")):
        _run(
            ["git", "branch", "-D", rec.branch],
            cwd=project,
            check=False,
        )

    if agent_id in records:
        del records[agent_id]
        save_registry(project, records)
        removed = True
    return removed


def get_path(project: Path, agent_id: str) -> Path | None:
    records = load_registry(project)
    rec = records.get(agent_id)
    if rec:
        p = Path(rec.path)
        if p.is_dir():
            return p
    p = worktree_path_for(project, agent_id)
    return p if p.is_dir() and _worktree_registered(project, p) else None


def cmd_ensure(args: argparse.Namespace) -> int:
    try:
        project = resolve_project(args.project)
        rec = ensure_worktree(
            project,
            args.agent_id,
            slug=args.slug,
            push_integration=args.push_integration,
        )
    except WorktreeError as e:
        print(f"worktree_for_agent: {e}", file=sys.stderr)
        return 2
    print(f"WORKTREE={rec.path}")
    print(f"BRANCH={rec.branch}")
    print(f"INTEGRATION={rec.integration}")
    print(f"AGENT_ID={rec.agent_id}")
    print(f"PROJECT={rec.project}")
    print(
        f"# cd into worktree: cd {rec.path}\n"
        f"# commit only after /commit-prep; push feature branch only; never auto-merge"
    )
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    try:
        project = resolve_project(args.project)
        assert_git_repo(project)
    except WorktreeError as e:
        print(f"worktree_for_agent: {e}", file=sys.stderr)
        return 2
    records = load_registry(project)
    git_wts = list_git_worktrees(project)
    if not records and len(git_wts) <= 1:
        print("(no agent worktrees registered)")
        return 1
    print(f"{'AGENT_ID':<24} {'BRANCH':<28} PATH")
    for aid, rec in sorted(records.items()):
        print(f"{aid:<24} {rec.branch:<28} {rec.path}")
    return 0


def cmd_path(args: argparse.Namespace) -> int:
    try:
        project = resolve_project(args.project)
        p = get_path(project, args.agent_id)
    except WorktreeError as e:
        print(f"worktree_for_agent: {e}", file=sys.stderr)
        return 2
    if not p:
        print(f"worktree_for_agent: no worktree for agent {args.agent_id!r}", file=sys.stderr)
        return 1
    print(p)
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    try:
        project = resolve_project(args.project)
        ok = remove_worktree(
            project,
            args.agent_id,
            force=args.force,
            delete_branch=args.delete_branch,
        )
    except WorktreeError as e:
        print(f"worktree_for_agent: {e}", file=sys.stderr)
        return 2
    if not ok:
        print(f"worktree_for_agent: nothing to remove for {args.agent_id!r}", file=sys.stderr)
        return 1
    print(f"removed worktree for agent_id={args.agent_id}")
    return 0


def cmd_ensure_integration(args: argparse.Namespace) -> int:
    try:
        project = resolve_project(args.project)
        name, created = ensure_integration_branch(
            project, push=args.push_integration
        )
    except WorktreeError as e:
        print(f"worktree_for_agent: {e}", file=sys.stderr)
        return 2
    print(f"INTEGRATION={name}")
    print(f"CREATED={'yes' if created else 'no'}")
    return 0


def _add_project_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--project",
        default=None,
        help="project / git root (default: current repo toplevel)",
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Per-agent git worktrees for parallel Anchor workers",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ens = sub.add_parser("ensure", help="create or reuse worktree for agent-id")
    _add_project_arg(p_ens)
    p_ens.add_argument("--agent-id", required=True)
    p_ens.add_argument(
        "--slug",
        default=None,
        help="optional plan slug → checkout feature/<slug> in the worktree",
    )
    p_ens.add_argument(
        "--push-integration",
        action="store_true",
        help="if creating dev, also try git push -u origin dev",
    )
    p_ens.set_defaults(func=cmd_ensure)

    p_list = sub.add_parser("list", help="list registered agent worktrees")
    _add_project_arg(p_list)
    p_list.set_defaults(func=cmd_list)

    p_path = sub.add_parser("path", help="print worktree path for agent-id")
    _add_project_arg(p_path)
    p_path.add_argument("--agent-id", required=True)
    p_path.set_defaults(func=cmd_path)

    p_rm = sub.add_parser("remove", help="remove worktree for agent-id")
    _add_project_arg(p_rm)
    p_rm.add_argument("--agent-id", required=True)
    p_rm.add_argument("--force", action="store_true")
    p_rm.add_argument(
        "--delete-branch",
        action="store_true",
        help="also delete the agent/feature branch (-D)",
    )
    p_rm.set_defaults(func=cmd_remove)

    p_int = sub.add_parser(
        "ensure-integration",
        help="ensure dev/develop exists (create dev from main/master if needed)",
    )
    _add_project_arg(p_int)
    p_int.add_argument("--push-integration", action="store_true")
    p_int.set_defaults(func=cmd_ensure_integration)

    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
