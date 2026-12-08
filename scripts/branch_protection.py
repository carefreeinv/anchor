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
    r"^(?:https?://(?:[^@/]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])"
    r"(?P<owner>[^/]+)/(?P<repo>[^/]+?)(?:\.git)?/?$"
)
_HOST_CACHE: dict[tuple[str, str], bool | None] = {}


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
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    in_branches = False
    for i, raw in enumerate(lines):
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not raw[:1].isspace():
            in_branches = line.strip() == "branches:"
            continue
        if not in_branches:
            continue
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


def github_repo(root: Path | str) -> tuple[str, str] | None:
    """``(owner, repo)`` when ``origin`` points at github.com, else ``None``."""
    p = subprocess.run(
        ["git", "-C", str(root), "remote", "get-url", "origin"],
        capture_output=True, text=True, check=False,
    )
    if p.returncode != 0:
        return None
    m = _GITHUB_URL.match(p.stdout.strip())
    return (m.group("owner"), m.group("repo")) if m else None


def _gh_json(path: str) -> object | None:
    gh = shutil.which("gh")
    if not gh:
        return None
    try:
        p = subprocess.run([gh, "api", path], capture_output=True, text=True, check=False, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    try:
        return json.loads(p.stdout)
    except ValueError:
        return None


def host_protected(owner: str, repo: str, branch: str) -> bool | None:
    """GitHub's answer for *branch*, or ``None`` when it could not be read. Cached."""
    key = (f"{owner}/{repo}", branch)
    if key in _HOST_CACHE:
        return _HOST_CACHE[key]
    answer: bool | None = None
    rules = _gh_json(f"repos/{owner}/{repo}/rules/branches/{branch}")
    if isinstance(rules, list):
        answer = any(isinstance(r, dict) and r.get("type") in BLOCKING_RULES for r in rules)
    if not answer:
        info = _gh_json(f"repos/{owner}/{repo}/branches/{branch}")
        if isinstance(info, dict) and "protected" in info:
            answer = bool(info["protected"]) or bool(answer)
    _HOST_CACHE[key] = answer
    return answer


def is_protected(root: Path | str, branch: str, *, host: bool = True) -> Protection:
    """Whether *branch* in the project at *root* is protected, and why."""
    if branch in configured_protected(root):
        return Protection(branch, True, "config", host_checked=False)
    gh_repo = github_repo(root) if host else None
    if gh_repo is None:
        return Protection(branch, False, "none", host_checked=not host)
    answer = host_protected(*gh_repo, branch)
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
