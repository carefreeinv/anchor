#!/usr/bin/env python3
"""Is this branch protected? One answer for every promote, release and push path.

A branch is protected when any of these says so:

- **config** — ``branches.protected`` in ``ANCHOR.yml`` at the project root::

      branches:
        protected: [main, release]

- **host** — the GitHub rules for the branch (read with ``gh``) restrict
  updates, force pushes, linear history or require a pull request, or the
  branch reports ``protected: true``.
- **default** — ``origin`` is a GitHub remote but its rules could not be read
  (``gh`` missing, not logged in, offline): ``main`` and ``master`` count as
  protected, and the answer says host rules were not checked. "Could not check"
  never means "not protected".

``origin`` is a GitHub remote when its URL names ``github.com`` (or
``www.github.com``), or, for any other host such as an SSH alias or a GitHub
Enterprise server, when ``gh repo view`` resolves it. Only definite answers are
cached: a lookup that failed is tried again on the next call.

A repository with no GitHub ``origin`` and no config entry is unprotected, so
local-only projects behave exactly as before.

Read-only: nothing here changes branch protection or rulesets.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

CONFIG_NAME = "ANCHOR.yml"
DEFAULT_PROTECTED = ("main", "master")
# GitHub ruleset rule types that stop a direct local promotion from being pushed.
BLOCKING_RULES = frozenset({"update", "non_fast_forward", "pull_request", "required_linear_history"})

_GITHUB_URL = re.compile(
    r"^(?:https?://(?:[^@/]+@)?(?:www\.)?github\.com/|(?:ssh://)?git@(?:www\.)?github\.com[:/])"
    r"(?P<owner>[^/]+)/(?P<repo>[^/]+?)(?:\.git)?/?$"
)
# A remote on some host (``scheme://host/owner/repo``, or scp-like
# ``[user@]host:owner/repo`` with the user optional, as an SSH alias whose
# ``~/.ssh/config`` sets ``User``), as opposed to a local path: only those are
# worth asking ``gh`` about. The path is captured to check gh's answer against.
_HOSTED_URL = re.compile(
    r"^(?:[a-z][a-z0-9+.-]*://[^/]+/|(?:[^/:@\s]+@)?[a-z0-9][a-z0-9.-]+:/?)"
    r"(?P<path>[^/\s]+/[^/\s]+?)(?:\.git)?/?$",
    re.I,
)
GITHUB_HOST = "github.com"
HOST_TIMEOUT = 20  # seconds per gh call on promote and release paths
REPO_VIEW_TIMEOUT = 5  # seconds for the gh repo view fallback, on every path
_TIMED_OUT = object()  # _gh_json: gh did not answer within the timeout
_HOST_CACHE: dict[tuple[str, str, str], bool] = {}
_REMOTE_CACHE: dict[str, tuple[str, str, str]] = {}


class ConfigError(ValueError):
    """``ANCHOR.yml`` exists but its ``branches.protected`` cannot be read."""


@dataclass(frozen=True)
class Protection:
    branch: str
    protected: bool
    source: str  # "config" | "host" | "default" | "none"
    host_checked: bool

    @property
    def note(self) -> str:
        if self.host_checked:
            return f"{self.branch}: {'protected' if self.protected else 'not protected'} ({self.source})"
        why = "protected" if self.protected else "not protected"
        return f"{self.branch}: {why} ({self.source}; host rules were not checked)"


def _parse_list(text: str) -> list[str]:
    return [p.strip().strip("'\"") for p in text.split(",") if p.strip().strip("'\"")]


def configured_protected(root: Path | str) -> list[str]:
    """``branches.protected`` from ``ANCHOR.yml``; ``[]`` when the file or key is absent.

    A bounded reader (no YAML dependency): the ``branches:`` mapping with a
    ``protected:`` flow list (``[a, b]``) or block list (``- a``).
    """
    path = Path(root) / CONFIG_NAME
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    in_branches = False
    child_indent: int | None = None
    for i, raw in enumerate(lines):
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not raw[:1].isspace():
            key, _, inline = line.partition(":")
            if key == "branches" and inline.strip() not in ("", "{}", "null", "~"):
                raise ConfigError(
                    f"{path}: write branches: as an indented mapping, not {inline.strip()!r}"
                )
            in_branches = line.strip() == "branches:"
            child_indent = None
            continue
        if not in_branches:
            continue
        indent_here = len(raw) - len(raw.lstrip())
        if child_indent is None:
            child_indent = indent_here
        if indent_here != child_indent:
            continue  # a key nested under another child of branches:
        m = re.fullmatch(r"\s+protected:\s*(.*)", line)
        if not m:
            continue
        value = m.group(1).strip()
        if value.startswith("[") and value.endswith("]"):
            return _parse_list(value[1:-1])
        if value:
            raise ConfigError(f"{path}: branches.protected must be a list, got {value!r}")
        items: list[str] = []
        indent = len(raw) - len(raw.lstrip())
        for nxt in lines[i + 1:]:
            body = nxt.split("#", 1)[0].rstrip()
            if not body.strip():
                continue
            if len(body) - len(body.lstrip()) <= indent and not body.lstrip().startswith("-"):
                break
            item = re.fullmatch(r"\s*-\s*(.+)", body)
            if not item:
                break
            items.append(item.group(1).strip().strip("'\""))
        return items
    return []


def _origin_url(root: Path | str) -> str | None:
    p = subprocess.run(
        ["git", "-C", str(root), "remote", "get-url", "origin"],
        capture_output=True, text=True, check=False,
    )
    return p.stdout.strip() if p.returncode == 0 else None


def github_remote(root: Path | str, *, timeout: float = HOST_TIMEOUT) -> tuple[str, str, str] | None:
    """``(host, owner, repo)`` when ``origin`` is a GitHub remote, else ``None``.

    A ``github.com`` URL is read directly. Any other hosted URL (an SSH alias
    such as ``git@gh-work:o/r``, a GitHub Enterprise server) is resolved with
    ``gh repo view`` (at most ``REPO_VIEW_TIMEOUT`` seconds), and accepted only
    when the repository it names is the one in the URL's path: gh may prefer an
    ``upstream`` remote. That answer is cached per URL, a failure is not.
    """
    url = _origin_url(root)
    if not url:
        return None
    m = _GITHUB_URL.match(url)
    if m:
        return GITHUB_HOST, m.group("owner"), m.group("repo")
    if url in _REMOTE_CACHE:
        return _REMOTE_CACHE[url]
    hosted = _HOSTED_URL.match(url)
    if not hosted:
        return None
    found = _gh_repo_view(root, min(timeout, REPO_VIEW_TIMEOUT))
    if found and f"{found[1]}/{found[2]}".lower() != hosted.group("path").lower():
        found = None  # gh answered for another remote (an upstream, say)
    if found:
        _REMOTE_CACHE[url] = found
    return found


def github_repo(root: Path | str) -> tuple[str, str] | None:
    """``(owner, repo)`` when ``origin`` is a GitHub remote, else ``None``."""
    found = github_remote(root)
    return (found[1], found[2]) if found else None


def _gh_repo_view(root: Path | str, timeout: float) -> tuple[str, str, str] | None:
    gh = shutil.which("gh")
    if not gh:
        return None
    try:
        p = subprocess.run(
            [gh, "repo", "view", "--json", "nameWithOwner,url"],
            cwd=str(root), capture_output=True, text=True, check=False, timeout=timeout,
        )
        data = json.loads(p.stdout) if p.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    owner, _, repo = str(data.get("nameWithOwner") or "").partition("/")
    host = re.sub(r"^https?://", "", str(data.get("url") or "")).split("/", 1)[0]
    return (host, owner, repo) if owner and repo and host else None


def _gh_json(path: str, *, timeout: float = HOST_TIMEOUT, hostname: str = GITHUB_HOST) -> object | None:
    """``gh api <path>`` as JSON; ``None`` on failure, ``_TIMED_OUT`` on a timeout."""
    gh = shutil.which("gh")
    if not gh:
        return None
    argv = [gh, "api", path]
    if hostname != GITHUB_HOST:
        argv[2:2] = ["--hostname", hostname]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        return _TIMED_OUT
    except OSError:
        return None
    if p.returncode != 0:
        return None
    try:
        return json.loads(p.stdout)
    except ValueError:
        return None


def host_protected(
    owner: str, repo: str, branch: str, *,
    hostname: str = GITHUB_HOST, timeout: float = HOST_TIMEOUT,
) -> bool | None:
    """GitHub's answer for *branch*, or ``None`` when it could not be read.

    Protected is definite when either the rulesets or classic protection says
    so; not protected only when both were read. Anything less is ``None``,
    which is never cached, so a long-running watcher that started offline reads
    the host once ``gh`` works again.
    """
    key = (hostname, f"{owner}/{repo}", branch)
    if key in _HOST_CACHE:
        return _HOST_CACHE[key]
    kw = {"timeout": timeout, "hostname": hostname}
    rules = _gh_json(f"repos/{owner}/{repo}/rules/branches/{branch}", **kw)
    if rules is _TIMED_OUT:
        return None  # a second call would wait as long again
    if isinstance(rules, list) and any(
        isinstance(r, dict) and r.get("type") in BLOCKING_RULES for r in rules
    ):
        answer = True
    else:
        info = _gh_json(f"repos/{owner}/{repo}/branches/{branch}", **kw)
        if not (isinstance(info, dict) and isinstance(info.get("protected"), bool)):
            return None  # classic protection unread: could not check
        if info["protected"]:
            answer = True
        elif isinstance(rules, list):
            answer = False
        else:
            return None  # rulesets unread: they might still block
    _HOST_CACHE[key] = answer
    return answer


def is_protected(
    root: Path | str, branch: str, *, host: bool = True, timeout: float = HOST_TIMEOUT,
) -> Protection:
    """Whether *branch* in the project at *root* is protected, and why.

    *timeout* bounds each ``gh`` call; ``host=False`` skips the host entirely
    (the answer then says host rules were not checked).
    """
    if branch in configured_protected(root):
        return Protection(branch, True, "config", host_checked=False)
    remote = github_remote(root, timeout=timeout) if host else None
    if remote is None:
        return Protection(branch, False, "none", host_checked=host)
    hostname, owner, repo = remote
    answer = host_protected(owner, repo, branch, hostname=hostname, timeout=timeout)
    if answer is not None:
        return Protection(branch, answer, "host", host_checked=True)
    return Protection(branch, branch in DEFAULT_PROTECTED, "default", host_checked=False)


def pull_request_command(integration: str, mainline: str) -> str:
    return f"gh pr create --base {mainline} --head {integration}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("branch", nargs="+")
    ap.add_argument("--root", default=".")
    ap.add_argument("--no-host", action="store_true", help="skip the GitHub lookup")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        found = [is_protected(args.root, b, host=not args.no_host) for b in args.branch]
    except ConfigError as exc:
        print(f"branch_protection: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([{**p.__dict__, "note": p.note} for p in found]))
    else:
        for p in found:
            print(p.note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
