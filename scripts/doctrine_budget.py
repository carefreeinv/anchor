#!/usr/bin/env python3
"""Measure the always-loaded doctrine and command files against a word budget.

The issue this guards: every always-loaded rule and every command file costs
tokens on each invocation. Trimming explanation behind a pointer is only real if
the saving is measured and if new doctrine cannot quietly grow it back.

This script is dependency-free and deterministic:

* ``words``  -- whitespace-delimited words (the number the plan and CHANGELOG use)
* ``bytes``  -- UTF-8 byte count
* ``chars4`` -- ``ceil(bytes / 4)``, a labeled rough token proxy

Exact token counts are recorded in ``anchor/doctrine-budget.toml`` from a real
tokenizer run; the CI ratchet uses words so it never depends on a tokenizer.

Usage:
  python scripts/doctrine_budget.py                  # report
  python scripts/doctrine_budget.py --check           # exit 1 on a broken ceiling
  python scripts/doctrine_budget.py --json            # machine-readable report
  python scripts/doctrine_budget.py --tokens          # add tiktoken counts if installed
"""
from __future__ import annotations

import argparse
import glob
import json
import math
from pathlib import Path

BUDGET_REL = Path("anchor") / "doctrine-budget.toml"

# Files loaded on a normal session, before any command runs. A line here is
# paid on every model call, so these get the tightest ceilings.
SESSION_FILES = (
    "anchor/system-prompts/mythos-core.md",
    "platforms/claude-code/CLAUDE.md",
    "platforms/grok-build/GROK.md",
    "platforms/chat/CHAT.md",
)

# Referenced doctrine that ships next to the session files. Not every-line cost,
# but still capped so "move it into ANCHOR.md" cannot hide growth.
REFERENCE_FILES = (
    "anchor/ANCHOR.md",
    "anchor/model-fitness.md",
    "anchor/capacity-routing.md",
)

# Other platform instruction files that a harness loads on every session.
OTHER_PLATFORM_FILES = (
    "platforms/aider/AIDER.md",
)

# Command and skill files, loaded per invocation. Both platform surfaces are
# measured separately so a trim on one cannot be hidden by growth on the other.
COMMAND_GLOBS = (
    ".claude/commands/*.md",
    ".grok/skills/*/SKILL.md",
)


def repo_root() -> Path:
    here = Path(__file__).resolve().parent
    if (here.parent / BUDGET_REL).is_file():
        return here.parent
    return Path.cwd()


def _parse_toml_subset(text: str) -> dict[str, dict[str, object]]:
    """Enough TOML for the budget file: [section] then key = int|float|string.

    Quoted keys are unquoted, so a file path can be a key. A dotted section
    name (``[ceilings.files]``) stays literal; the caller reads that section.
    """
    sections: dict[str, dict[str, object]] = {}
    cur: dict[str, object] | None = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = sections.setdefault(line[1:-1].strip(), {})
            continue
        if cur is None or "=" not in line:
            continue
        key, _, rest = line.partition("=")
        key = key.strip().strip('"').strip("'")
        val = rest.strip()
        if val.startswith('"') and val.endswith('"'):
            cur[key] = val[1:-1]
        elif "." in val:
            cur[key] = float(val)
        else:
            cur[key] = int(val)
    return sections


def load_budget(root: Path) -> dict[str, dict[str, object]]:
    return _parse_toml_subset((root / BUDGET_REL).read_text(encoding="utf-8"))


def measure_text(text: str) -> dict[str, int]:
    return {
        "words": len(text.split()),
        "bytes": len(text.encode("utf-8")),
        "chars4_tokens": math.ceil(len(text.encode("utf-8")) / 4),
    }


def measure_file(root: Path, rel: str) -> dict[str, int]:
    return measure_text((root / rel).read_text(encoding="utf-8"))


def command_files(root: Path) -> list[str]:
    found: list[str] = []
    for pattern in COMMAND_GLOBS:
        found.extend(
            Path(p).relative_to(root).as_posix()
            for p in sorted(glob.glob(str(root / pattern)))
        )
    return found


def measured_files(root: Path) -> dict[str, list[str]]:
    return {
        "session": list(SESSION_FILES),
        "platform_other": list(OTHER_PLATFORM_FILES),
        "reference": list(REFERENCE_FILES),
        "commands": command_files(root),
    }


def measure(root: Path) -> dict[str, object]:
    groups = measured_files(root)
    per_file = {
        rel: measure_file(root, rel)
        for rels in groups.values()
        for rel in rels
    }
    totals: dict[str, dict[str, int]] = {}
    for group, rels in groups.items():
        totals[group] = {
            key: sum(per_file[rel][key] for rel in rels)
            for key in ("words", "bytes", "chars4_tokens")
        }
    totals["all"] = {
        key: sum(per_file[rel][key] for rel in per_file)
        for key in ("words", "bytes", "chars4_tokens")
    }
    return {"files": per_file, "totals": totals}


def evaluate(root: Path, budget_path: Path | None = None) -> tuple[int, list[str], dict[str, object]]:
    budget = load_budget(budget_path or root)
    got = measure(root)
    ceilings = budget.get("ceilings") or {}
    file_ceilings = budget.get("ceilings.files") or {}
    failed: list[str] = []

    for rel, ceiling in file_ceilings.items():
        if rel not in got["files"]:
            failed.append(f"{rel}: ceiling declared but file not measured")
            continue
        words = got["files"][rel]["words"]
        if words > int(ceiling):
            failed.append(f"{rel}: {words} words > ceiling {int(ceiling)}")

    for group in ("session", "platform_other", "reference", "commands", "all"):
        key = f"{group}_words"
        if key in ceilings:
            words = got["totals"][group]["words"]
            if words > int(ceilings[key]):
                failed.append(f"{key}: {words} > ceiling {int(ceilings[key])}")

    return (1 if failed else 0), failed, got


def _tokens(root: Path, measured: dict[str, object]) -> dict[str, int] | None:
    try:
        import tiktoken  # type: ignore
    except ImportError:
        return None
    enc = tiktoken.get_encoding("cl100k_base")
    return {
        rel: len(enc.encode((root / rel).read_text(encoding="utf-8")))
        for rel in measured["files"]  # type: ignore[union-attr]
    }


def report(root: Path, got: dict[str, object], *, as_json: bool, tokens: bool) -> None:
    token_counts = _tokens(root, got) if tokens else None
    if as_json:
        payload = dict(got)
        if token_counts is not None:
            payload["tokens"] = token_counts
        print(json.dumps(payload, indent=2, sort_keys=True))
        return
    groups = measured_files(root)
    label = "tokens" if token_counts else "tok~"
    print(f"{'words':>7} {'bytes':>8} {label:>8}  file")
    for rel in sorted(got["files"]):
        row = got["files"][rel]
        tok = token_counts[rel] if token_counts else row["chars4_tokens"]
        print(f"{row['words']:7d} {row['bytes']:8d} {tok:8d}  {rel}")
    print()
    for group in ("session", "platform_other", "reference", "commands", "all"):
        row = got["totals"][group]
        if token_counts and group == "all":
            tok = sum(token_counts.values())
        elif token_counts:
            tok = sum(token_counts[rel] for rel in groups[group])
        else:
            tok = row["chars4_tokens"]
        print(f"{group:14s} {row['words']:7d} words {row['bytes']:8d} bytes {tok:8d} {label}")
    if tokens and token_counts is None:
        print("\n(tiktoken not installed; tok~ is bytes/4)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit 1 if a ceiling is broken")
    parser.add_argument("--json", action="store_true", help="JSON report")
    parser.add_argument("--tokens", action="store_true", help="exact tiktoken counts when installed")
    args = parser.parse_args(argv)

    root = repo_root()
    code, failed, got = evaluate(root)
    report(root, got, as_json=args.json, tokens=args.tokens)
    if args.check:
        if failed:
            print("\nFAILED doctrine budgets:")
            for line in failed:
                print(f"  {line}")
            return 1
        print("\nOK — doctrine budgets hold")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
