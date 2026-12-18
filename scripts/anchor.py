#!/usr/bin/env python3
"""anchor — scaffold a project with Anchor doctrine for one or more model platforms.

Asks which platform(s) a project should be optimized for (Claude Code, Grok Build,
NVIDIA NIM/Nemotron, local models, generic chat UIs), then copies the relevant
doctrine + platform files from this repo into the target project. Refuses to
overwrite: any destination file that already exists is reported as a conflict
and NOTHING is written, so the user can resolve it and re-run.

Usage:
  python scripts/anchor.py init                                 # scaffold current directory
  python scripts/anchor.py init <project-dir>                   # interactive survey
  python scripts/anchor.py init <project-dir> --platform claude,grok  # non-interactive
  python scripts/anchor.py init <project-dir> --platform local:qwen3,local:gemma3 --fleet
  python scripts/anchor.py init <project-dir> --framework rust  # skip framework detection/prompt
  python scripts/anchor.py init --list                          # show platform keys
  python scripts/anchor.py --check                              # drift summary (no writes)
  python scripts/anchor.py --diff                               # status + unified diffs (no writes)
  python scripts/anchor.py --upgrade                            # bring project up to current scaffold
  python scripts/anchor.py --upgrade --yes                      # non-interactive safe upgrade
  python scripts/anchor.py --upgrade --yes --force              # also take locally modified files
  python scripts/anchor.py --set-orchestrator claude:opus
  python scripts/anchor.py --set-review-batch off   # /review batch-by-default: on | off
  python scripts/anchor.py --show-review-batch
  python scripts/anchor.py init --yes                           # scaffold without confirmation prompt
  python scripts/anchor.py <project-dir>                        # still works (compat)
  python scripts/anchor.py                                      # never writes; names `anchor init`

A directory named ``init`` is ``anchor init ./init`` or ``anchor ./init``.
Bare ``anchor init`` always scaffolds the current working directory.

If no --platform is given and ../config.sh has saved defaults (~/.config/anchor/defaults
by default, override with $ANCHOR_CONFIG_DIR), those defaults are used automatically.

Before writing a *new* scaffold, when no overwrite conflicts exist, the CLI prints draft
findings and asks you to confirm. Pass --yes to skip (required for non-interactive writes).
--dry-run previews only.

Also detects the target project's language/framework from marker files (composer.json,
package.json, Cargo.toml, go.mod, ...) and writes its idiomatic-composition guidance to
.anchor/conventions.md. When package.json coexists with a backend marker, the non-node
language wins. If detection fails (blank/ambiguous project) and stdin is a tty, it
asks — proposing the saved config.sh language default, if any.

**Preferred orchestrator** (who should plan / coordinate long-horizon work for this
project) is set via `./config.sh --orchestrator …`, scaffold `--orchestrator …`,
`anchor init <dir> --set-orchestrator …`, or by editing the bold line in
.anchor/conventions.md. Lesser models are instructed to recommend that orchestrator
instead of attempting orchestration themselves.

Every scaffold also writes .anchor-manifest.json recording which anchor commit,
platforms, and file hashes were used. Later, **--check** / **--diff** / **--upgrade**
(alias **--update**) compare that project to the current Anchor source: refresh
upstream content, restore missing managed files, migrate legacy layout
(``anchor/`` → ``.anchor/``), and optionally add newly introduced scaffold files
for the project's recorded platforms. Locally modified files are kept unless
``--force``. Nothing is overwritten without ``--upgrade`` (and confirmation / ``--yes``).

Plan workflow (no model needed for the deterministic parts; see anchor/cli.md):
  anchor plans                      # every plan, by lane
  anchor work --list | anchor work [<slug>] | anchor work --finish <slug>
  anchor review --list | anchor review <slug>
  anchor draft <slug> | anchor draft --promote <slug> --to features
A project directory named plans/work/review/draft is scaffolded as ./work etc.

Typical shell alias so it can be run as `anchor project/bar`:
  alias anchor="python3 /path/to/Anchor/scripts/anchor.py"
(or symlink bin/anchor, included alongside this script, onto your PATH)
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULTS_FILE = Path(os.environ.get("ANCHOR_CONFIG_DIR", Path.home() / ".config" / "anchor")) / "defaults"
MANIFEST_NAME = ".anchor-manifest.json"
# Generated project conventions (framework idiom + preferred orchestrator).
CONVENTIONS_REL = ".anchor/conventions.md"
CONVENTIONS_LEGACY_REL = "ANCHOR-CONVENTIONS.md"

# Doctrine every platform needs. Source paths live under this repo's `anchor/`
# package; scaffold *destination* is the project's `.anchor/` tree
# (alongside optional `.anchor/mcp.yaml`). Source layout is unchanged.
CORE_FILES: list[str] = [
    "anchor/ANCHOR.md",
    "anchor/model-fitness.md",
    "anchor/capacity-routing.md",
    "anchor/system-prompts/mythos-core.md",
    "anchor/templates/plan.md",
    "anchor/templates/task-spec.md",
    "anchor/templates/handoff.md",
    "anchor/templates/review.md",
    "anchor/templates/verification.md",
]


def doctrine_dest(src_rel: str) -> str:
    """Map source ``anchor/<path>`` → scaffold dest ``.anchor/<path>``."""
    if not src_rel.startswith("anchor/"):
        raise ValueError(f"doctrine source must be under anchor/: {src_rel!r}")
    return ".anchor/" + src_rel[len("anchor/") :]


def fleet_dest(src_rel: str) -> str:
    """Map fleet source paths → project ``.anchor/scripts|mcp/…`` (never project root)."""
    rel = src_rel.replace("\\", "/")
    if rel.startswith("./"):
        rel = rel[2:]
    if rel.startswith("scripts/"):
        return ".anchor/" + rel
    if rel.startswith("mcp/"):
        return ".anchor/" + rel
    raise ValueError(f"fleet source must be under scripts/ or mcp/: {src_rel!r}")


def conventions_path(project_dir: Path, *, for_write: bool = False) -> Path:
    """Path to project conventions file.

    Prefer ``.anchor/conventions.md``. When reading, fall back to legacy root
    ``ANCHOR-CONVENTIONS.md``. When writing, always use the preferred path
    unless only the legacy file exists and ``for_write`` is False for open.
    """
    preferred = project_dir / CONVENTIONS_REL
    legacy = project_dir / CONVENTIONS_LEGACY_REL
    if for_write:
        return preferred
    if preferred.is_file():
        return preferred
    if legacy.is_file():
        return legacy
    return preferred


# Fleet/orchestration tooling — optional, only relevant once you're actually running
# more than one model against the project. Scaffolded under `.anchor/` so they do
# not collide with a project's own scripts/ or mcp/ trees.
FLEET_FILES: list[str] = [
    "scripts/anchor_client.py",
    "scripts/nvidia_build_probe.py",
    "scripts/fleet_metrics.py",
    "scripts/orchestrate.py",
    "scripts/apply_executor_diff.py",
    "scripts/handoff.py",
    "scripts/work_once.py",
    "scripts/step_ledger.py",
    "scripts/work_report.py",
    "scripts/commit_prep.py",
    "scripts/changelog_layout.py",
    "scripts/plan_select.py",
    "scripts/plan_parse.py",
    "scripts/plan_changes.py",
    "scripts/plan_store.py",
    "scripts/anchor_ops.py",
    "scripts/branch_protection.py",
    "scripts/plan_lease.py",
    "scripts/plan_finish_gate.py",
    "scripts/lease_branch.py",
    "scripts/plan_board.py",
    "scripts/plan_fit.py",
    "scripts/release_progress.py",
    "scripts/pending_merges.py",
    "scripts/merge_feature.py",
    "scripts/scope_gate.py",
    "scripts/roles.py",
    "scripts/worktree_for_agent.py",
    "scripts/batch_dispatch.py",
    "scripts/fleet_watch.py",
    "scripts/plan_watch.py",
    "scripts/inference_load.py",
    "scripts/incident_plan.py",
    "scripts/mqtt_load_publish.py",
    "scripts/prompt_tuner.py",
    "scripts/router.py",
    "scripts/benchmark.py",
    "scripts/fit_device.py",
    "scripts/aider_repo_map_preflight.py",
    "scripts/write_aider_env.py",
    "scripts/local_models_autowire.py",
    "scripts/endpoints.yaml",
    "scripts/requirements.txt",
    "mcp/anchor-prompts/server.py",
    "mcp/anchor-prompts/pyproject.toml",
    "mcp/anchor-prompts/README.md",
    "mcp/model-fleet/server.py",
    "mcp/model-fleet/pyproject.toml",
    "mcp/model-fleet/README.md",
    "mcp/project-orchestrator/server.py",
    "mcp/project-orchestrator/coordinator.py",
    "mcp/project-orchestrator/pyproject.toml",
    "mcp/project-orchestrator/README.md",

]

LOCAL_MODEL_FILES: dict[str, str] = {
    "qwen3": "platforms/local-models/qwen3.md",
    "gemma3": "platforms/local-models/gemma3.md",
    "mistral-small": "platforms/local-models/mistral-small.md",
    "deepseek-r1-distill": "platforms/local-models/deepseek-r1-distill.md",
    "llama33": "platforms/local-models/llama33.md",
}

# platform key -> (label, [(src rel path, dest rel path), ...])
# Single-file platform instructions are dropped at the project root, matching the
# "place at repo root" convention documented in each platforms/*/*.md file.
# Always scaffolded into projects as a *git-tracked* `.plans/` tree.
# Sources live under anchor/scaffold/plans/ (this Anchor repo gitignores its own
# working `.plans/` entirely — local backlog for developing Anchor). Project
# projects must NOT gitignore the whole tree; only `*.local.md` plans are
# ignored (via the scaffolded `.plans/.gitignore`).
PLANS_TREE_FILES: list[tuple[str, str]] = [
    ("anchor/scaffold/plans/README.md", ".plans/README.md"),
    ("anchor/scaffold/plans/.gitignore", ".plans/.gitignore"),
    ("anchor/scaffold/plans/bugs/.gitkeep", ".plans/bugs/.gitkeep"),
    ("anchor/scaffold/plans/features/.gitkeep", ".plans/features/.gitkeep"),
    ("anchor/scaffold/plans/in-progress/.gitkeep", ".plans/in-progress/.gitkeep"),
    ("anchor/scaffold/plans/ambiguous/.gitkeep", ".plans/ambiguous/.gitkeep"),
    ("anchor/scaffold/plans/blocked/.gitkeep", ".plans/blocked/.gitkeep"),
    ("anchor/scaffold/plans/review-needed/.gitkeep", ".plans/review-needed/.gitkeep"),
    ("anchor/scaffold/plans/drafts/.gitkeep", ".plans/drafts/.gitkeep"),
    ("anchor/scaffold/plans/completed/.gitkeep", ".plans/completed/.gitkeep"),
]

PLATFORMS: dict[str, dict] = {
    "claude": {
        "label": "Claude Code",
        "files": [
            ("platforms/claude-code/CLAUDE.md", "CLAUDE.md"),
            # NB: /config is deliberately NOT scaffolded (neither here nor for grok).
            # It sets the *operator's* Anchor defaults (~/.config/anchor/defaults) and
            # runs ./config.sh from the Anchor checkout — it has nothing to act on
            # inside a scaffolded project.
            (".claude/commands/work.md", ".claude/commands/work.md"),
            (".claude/commands/draft.md", ".claude/commands/draft.md"),
            (".claude/commands/review.md", ".claude/commands/review.md"),
            (".claude/commands/audit.md", ".claude/commands/audit.md"),
            (".claude/commands/deploy.md", ".claude/commands/deploy.md"),
            (".claude/commands/optimize.md", ".claude/commands/optimize.md"),
            (".claude/commands/commit-prep.md", ".claude/commands/commit-prep.md"),
            (".claude/commands/tag.md", ".claude/commands/tag.md"),
            (".claude/commands/push.md", ".claude/commands/push.md"),
            (".claude/commands/release.md", ".claude/commands/release.md"),
            (".claude/commands/fleet-watch.md", ".claude/commands/fleet-watch.md"),
            (".claude/commands/install-anchor.md", ".claude/commands/install-anchor.md"),
            # Dual-use: same base paths as Anchor checkout (like work/draft/install-anchor)
            (".claude/commands/local-models.md", ".claude/commands/local-models.md"),
            # Scaffolded-only: CWD-default /anchor (Anchor base /anchor is path-required)
            ("platforms/claude-code/commands/anchor.md", ".claude/commands/anchor.md"),
        ],
    },
    "grok": {
        "label": "Grok Build",
        "files": [
            ("platforms/grok-build/GROK.md", "GROK.md"),
            (".grok/skills/work/SKILL.md", ".grok/skills/work/SKILL.md"),
            (".grok/skills/draft/SKILL.md", ".grok/skills/draft/SKILL.md"),
            (".grok/skills/review/SKILL.md", ".grok/skills/review/SKILL.md"),
            (".grok/skills/audit/SKILL.md", ".grok/skills/audit/SKILL.md"),
            (".grok/skills/deploy/SKILL.md", ".grok/skills/deploy/SKILL.md"),
            (".grok/skills/optimize/SKILL.md", ".grok/skills/optimize/SKILL.md"),
            (".grok/skills/commit-prep/SKILL.md", ".grok/skills/commit-prep/SKILL.md"),
            (".grok/skills/tag/SKILL.md", ".grok/skills/tag/SKILL.md"),
            (".grok/skills/push/SKILL.md", ".grok/skills/push/SKILL.md"),
            (".grok/skills/release/SKILL.md", ".grok/skills/release/SKILL.md"),
            (".grok/skills/fleet-watch/SKILL.md", ".grok/skills/fleet-watch/SKILL.md"),
            (".grok/skills/install-anchor/SKILL.md", ".grok/skills/install-anchor/SKILL.md"),
            # Dual-use: same base paths as Anchor checkout (like work/draft/install-anchor)
            (".grok/skills/local-models/SKILL.md", ".grok/skills/local-models/SKILL.md"),
            # Scaffolded-only: CWD-default /anchor (Anchor base /anchor is path-required)
            ("platforms/grok-build/skills/anchor/SKILL.md", ".grok/skills/anchor/SKILL.md"),
        ],
    },
    "nemotron": {
        "label": "NVIDIA NIM / Nemotron",
        "files": [("platforms/nvidia-nim/NEMOTRON.md", "NEMOTRON.md")],
    },
    "aider": {
        "label": "Aider (drone harness — queen-bee plans, Aider runs /work)",
        "files": [
            ("platforms/aider/AIDER.md", "AIDER.md"),
            ("platforms/aider/skills-index.md", "platforms/aider/skills-index.md"),
            ("platforms/aider/work-drone.md", "platforms/aider/work-drone.md"),
            ("platforms/aider/.aider.conf.yml.example", ".aider.conf.yml.example"),
            (
                "platforms/aider/.aider.conf.swarm.yml.example",
                "platforms/aider/.aider.conf.swarm.yml.example",
            ),
            (
                "platforms/aider/.aider.model.settings.yml.example",
                "platforms/aider/.aider.model.settings.yml.example",
            ),
        ],
    },
    "local": {
        "label": "Local models (Qwen3, Gemma 3, Mistral Small, DeepSeek-R1 distill, Llama 3.3)",
        "files": [("platforms/local-models/README.md", "platforms/local-models/README.md")],
        # extra files chosen per submodel, appended at resolve time
    },
    "chat": {
        "label": "Generic chat UI (ChatGPT-style, no tool execution)",
        "files": [("platforms/chat/CHAT.md", "CHAT.md")],
    },
}

# Marker file (relative to project root) -> language/framework key.
# When several markers match, detect_framework de-prioritizes "node" if another
# language is present (package.json is often frontend/test tooling beside PHP,
# Python, Ruby, etc.).
FRAMEWORK_MARKERS: dict[str, str] = {
    "package.json": "node",
    "Cargo.toml": "rust",
    "go.mod": "go",
    "Gemfile": "ruby",
    "pyproject.toml": "python",
    "requirements.txt": "python",
    "setup.py": "python",
    "pom.xml": "java",
    "build.gradle": "java",
    "build.gradle.kts": "java",
    "composer.json": "php",
}

# language/framework key -> idiomatic composition mechanism to prefer over deep
# inheritance (see .anchor/ANCHOR.md in scaffolded projects, "Code quality defaults").
FRAMEWORK_IDIOM: dict[str, str] = {
    "node": "interfaces (TypeScript) or small duck-typed composable objects (JS) — avoid deep class hierarchies",
    "python": "Protocols (PEP 544) / narrow ABCs, composition over inheritance",
    "rust": "traits",
    "go": "small single-method interfaces defined at the point of use",
    "java": "interfaces (default methods over inheritance chains)",
    "ruby": "modules (mixins)",
    "dotnet": "interfaces",
    "php": "interfaces/traits",
}
DEFAULT_IDIOM = ("that language's standard composition mechanism "
                 "(interfaces/protocols/traits) — never a deep inheritance tree")


def resolve_selection(keys: list[str]) -> list[tuple[str, str]]:
    """Turn platform keys (e.g. ["claude", "local:qwen3"]) into (src, dest) pairs."""
    pairs: list[tuple[str, str]] = []
    seen_platforms: set[str] = set()
    for raw in keys:
        raw = raw.strip()
        if not raw:
            continue
        base, _, sub = raw.partition(":")
        base = base.strip().lower()
        sub = sub.strip().lower()
        if base not in PLATFORMS:
            raise SystemExit(
                f"Unknown platform '{base}'. Valid: {', '.join(sorted(PLATFORMS))}. "
                f"Run with --list to see details."
            )
        if base not in seen_platforms:
            pairs.extend(PLATFORMS[base]["files"])
            seen_platforms.add(base)
        if base == "local":
            if not sub:
                raise SystemExit(
                    "local platform requires a model, e.g. local:qwen3. "
                    f"Valid models: {', '.join(sorted(LOCAL_MODEL_FILES))}"
                )
            if sub not in LOCAL_MODEL_FILES:
                raise SystemExit(
                    f"Unknown local model '{sub}'. Valid: {', '.join(sorted(LOCAL_MODEL_FILES))}"
                )
            src = LOCAL_MODEL_FILES[sub]
            pairs.append((src, src))  # keep platforms/local-models/<file>.md layout
    return pairs


def _read_defaults_file() -> dict[str, str]:
    """Parse ~/.config/anchor/defaults (or $ANCHOR_CONFIG_DIR/defaults) into key/value pairs."""
    if not DEFAULTS_FILE.exists():
        return {}
    values: dict[str, str] = {}
    for line in DEFAULTS_FILE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        values[key.strip()] = val.strip()
    return values


def load_defaults() -> tuple[list[str], bool] | None:
    """Read platform/fleet defaults saved by config.sh, if any. None if unset."""
    values = _read_defaults_file()
    platform_keys = [k for k in values.get("PLATFORMS", "").split(",") if k.strip()]
    if not platform_keys:
        return None
    want_fleet = values.get("FLEET", "0") in {"1", "true", "yes"}
    return platform_keys, want_fleet


def load_saved_language() -> str | None:
    """Read the default language/framework saved by config.sh, if any. None if unset."""
    return _read_defaults_file().get("LANGUAGE", "").strip().lower() or None


def load_model_priority(effort: str | None = None) -> list[str]:
    """Read the ordered model-priority preference saved by config.sh (highest first).

    Tokens are provider or provider:model (e.g. nim, grok, openai:gpt-5, claude:sonnet).
    With *effort*, that level's own list, else the flat list (``none``/``minimal``
    count as ``low``; an unknown word gets the flat list). Empty list if unset.
    Recorded in each scaffold's manifest so the project carries the user's
    preferred escalation order.
    """
    import plan_select

    return plan_select.priority_for_effort(_read_defaults_file(), effort)


def load_effort_priorities() -> dict[str, list[str]]:
    """The per-effort lists saved by config.sh; levels without their own are omitted."""
    import plan_select

    return plan_select.effort_priority_lists(_read_defaults_file())


def format_model_priority(effort: str | None = None) -> str:
    """Text for ``anchor --show-model-priority``."""
    import plan_select

    own = load_effort_priorities()

    def line(level: str | None, label: str) -> str:
        tokens = load_model_priority(level)
        note = "" if level in own else " (flat list)"
        return f"{label}: {', '.join(tokens) or '(none saved)'}{note}"

    if effort is None:
        rows = [f"flat: {', '.join(load_model_priority()) or '(none saved)'}"]
        rows += [line(lv, lv) for lv in plan_select.PRIORITY_EFFORT_LEVELS]
        return "\n".join(rows)
    level = plan_select.priority_level(effort)
    if level is None:
        valid = ", ".join(plan_select.EFFORT_LEVELS)
        raise SystemExit(f"Unknown effort {effort!r}. Valid: {valid}.")
    return line(level, level)


def load_orchestrator() -> str | None:
    """Read the preferred orchestrator token saved by config.sh, if any.

    Token form matches model-priority entries (e.g. claude:opus, grok, nim).
    """
    raw = _read_defaults_file().get("ORCHESTRATOR", "").strip().lower()
    return raw or None


def resolve_orchestrator(
    explicit: str | None,
    model_priority: list[str] | None,
    saved: str | None = None,
) -> str | None:
    """Prefer explicit CLI → saved config → last model_priority token (frontier end)."""
    if explicit and explicit.strip():
        return explicit.strip().lower()
    if saved and saved.strip():
        return saved.strip().lower()
    if model_priority:
        # Convention is cheapest-first; last entry is the usual orchestrator pick.
        return model_priority[-1]
    return None


# Matches the bold preferred-orchestrator line in ANCHOR-CONVENTIONS.md
_ORCH_LINE_RE = re.compile(
    r"^(\*\*Preferred orchestrator:\*\*\s*)(`?)([^`\n]+)\2\s*$",
    re.MULTILINE,
)


def parse_orchestrator_from_conventions(text: str) -> str | None:
    """Extract preferred orchestrator token from ANCHOR-CONVENTIONS.md body."""
    m = _ORCH_LINE_RE.search(text)
    if not m:
        return None
    token = m.group(3).strip()
    if not token or token.startswith("_(") or token.lower() in {"unset", "(unset)"}:
        return None
    return token.strip("`").lower()


def set_orchestrator_in_conventions(text: str, orchestrator: str) -> str:
    """Replace or insert the Preferred orchestrator line; keep the rest intact."""
    orch = orchestrator.strip()
    new_line = f"**Preferred orchestrator:** `{orch}`"
    if _ORCH_LINE_RE.search(text):
        return _ORCH_LINE_RE.sub(new_line, text, count=1)
    # Insert after title or at top of Model routing / Preferred section
    if "## Preferred orchestrator" in text:
        return text.replace(
            "## Preferred orchestrator",
            f"## Preferred orchestrator\n\n{new_line}",
            1,
        )
    if "## Model routing" in text:
        return text.replace(
            "## Model routing (fit check)",
            f"## Preferred orchestrator\n\n{new_line}\n\n## Model routing (fit check)",
            1,
        )
    return text.rstrip() + f"\n\n## Preferred orchestrator\n\n{new_line}\n"


REVIEW_BATCH_VALUES = ("on", "off")

# Matches the bold review-batch line in .anchor/conventions.md
_REVIEW_BATCH_LINE_RE = re.compile(
    r"^(\*\*Review batch:\*\*\s*)(`?)([^`\n]+)\2\s*$",
    re.MULTILINE,
)


def _normalize_review_batch(raw: str | None) -> str | None:
    """Return ``on``/``off`` for a recognised value, else None (unset or junk)."""
    val = (raw or "").strip().strip("`").lower()
    return val if val in REVIEW_BATCH_VALUES else None


def load_review_batch() -> str | None:
    """Read the machine-level ``REVIEW_BATCH`` (on/off) saved by config.sh, if any."""
    return _normalize_review_batch(_read_defaults_file().get("REVIEW_BATCH"))


def parse_review_batch_from_conventions(text: str) -> str | None:
    """Extract the project ``**Review batch:**`` value (on/off) from conventions, if set."""
    m = _REVIEW_BATCH_LINE_RE.search(text)
    return _normalize_review_batch(m.group(3)) if m else None


def resolve_review_batch(
    explicit: str | None = None,
    project: str | None = None,
    saved: str | None = None,
) -> tuple[bool, str]:
    """Should bare ``/review`` batch by default? → ``(enabled, source)``.

    Precedence, highest first: explicit CLI flag → project convention → machine
    default → built-in default (**on** for the trial). Unrecognised values are
    ignored (fall through) rather than guessed at.
    """
    for label, raw in (
        ("flag", explicit),
        ("project convention", project),
        ("machine default", saved),
    ):
        val = _normalize_review_batch(raw)
        if val is not None:
            return val == "on", label
    return True, "built-in default"


def set_review_batch_in_conventions(text: str, value: str) -> str:
    """Replace or insert the ``**Review batch:**`` line; keep the rest intact."""
    val = _normalize_review_batch(value)
    if val is None:
        raise ValueError(f"review batch must be one of {REVIEW_BATCH_VALUES}, got {value!r}")
    new_line = f"**Review batch:** `{val}`"
    if _REVIEW_BATCH_LINE_RE.search(text):
        return _REVIEW_BATCH_LINE_RE.sub(new_line, text, count=1)
    return text.rstrip() + f"\n\n## Review batch\n\n{new_line}\n"


def set_project_review_batch(project_dir: Path, value: str) -> None:
    """Write the project ``Review batch`` convention (+ manifest hash); no re-scaffold."""
    val = _normalize_review_batch(value)
    if val is None:
        raise SystemExit(f"--set-review-batch takes one of {', '.join(REVIEW_BATCH_VALUES)}.")
    read_path = conventions_path(project_dir, for_write=False)
    if not read_path.is_file():
        raise SystemExit(
            f"No {CONVENTIONS_REL} in {project_dir} — scaffold the project with `anchor` first."
        )
    conv_path = conventions_path(project_dir, for_write=True)
    new_text = set_review_batch_in_conventions(read_path.read_text(encoding="utf-8"), val)
    conv_path.parent.mkdir(parents=True, exist_ok=True)
    conv_path.write_text(new_text, encoding="utf-8")
    legacy = project_dir / CONVENTIONS_LEGACY_REL
    if legacy.is_file() and legacy.resolve() != conv_path.resolve():
        legacy.unlink()
        print(f"  migrated {CONVENTIONS_LEGACY_REL} → {CONVENTIONS_REL}")

    manifest_path = find_manifest_path(project_dir) or (project_dir / MANIFEST_NAME)
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = {}
        files = manifest.get("files") or {}
        files.pop(CONVENTIONS_LEGACY_REL, None)
        files[CONVENTIONS_REL] = {"src": None, "hash": _sha256(conv_path)}
        manifest["files"] = files
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"Review batch for '{project_dir}' → `{val}`")
    print(f"  wrote {conv_path.relative_to(project_dir)}"
          + (f" and updated {manifest_path.name}" if manifest_path.is_file() else ""))


def show_project_review_batch(project_dir: Path, explicit: str | None = None) -> None:
    """Print the effective review-batch setting and where it came from."""
    read_path = conventions_path(project_dir, for_write=False)
    project = (
        parse_review_batch_from_conventions(read_path.read_text(encoding="utf-8"))
        if read_path.is_file() else None
    )
    enabled, source = resolve_review_batch(explicit, project, load_review_batch())
    print(f"review batch: {'on' if enabled else 'off'} (source: {source})")


def resolve_project_dir(project_dir: str | None) -> Path:
    """Resolve the scaffold target: explicit path, or the current working directory."""
    if project_dir:
        return Path(project_dir).resolve()
    cwd = Path.cwd()
    print(f"No project directory given; using current directory '{cwd}'.")
    return cwd


def format_scaffold_findings(
    project_dir: Path,
    platform_keys: list[str],
    want_fleet: bool,
    framework: str | None,
    model_priority: list[str] | None,
    preferred_orch: str | None,
    plan: list[tuple[Path, Path]],
    conventions: tuple[Path, str] | None,
    effort_priority: dict[str, list[str]] | None = None,
) -> str:
    """Human-readable draft findings + recommended action (no writes)."""
    framework_line = framework if framework else f"(none — no {CONVENTIONS_REL} language section)"
    orch_line = preferred_orch if preferred_orch else "(unset — frontier session may act as temporary coordinator)"
    priority_line = (
        " > ".join(model_priority) if model_priority else "(none saved)"
    )
    file_lines = [f"  {dest.relative_to(project_dir)}" for _, dest in plan]
    if conventions is not None:
        file_lines.append(f"  {conventions[0].relative_to(project_dir)} (generated)")
    file_lines.append(f"  {MANIFEST_NAME} (generated — compare later with --check)")
    total = len(plan) + (1 if conventions is not None else 0) + 1

    lines = [
        "",
        "## Draft findings",
        "",
        f"Target:              {project_dir}",
        f"Framework:           {framework_line}",
        f"Platforms:           {', '.join(platform_keys)}",
        f"Fleet tooling:       {'yes' if want_fleet else 'no'}",
        f"Preferred orchestrator: {orch_line}",
        f"Model priority:      {priority_line}",
        *(f"  {level} effort:".ljust(21) + " > ".join(tokens)
          for level, tokens in (effort_priority or {}).items()),
        "Overwrite conflicts: none",
        "",
        "## Recommended action",
        "",
        "Scaffold Anchor doctrine into the target project (copy platform files,",
        f"generate {CONVENTIONS_REL} + .anchor-manifest.json, ensure var/).",
        "Nothing will be overwritten — destinations above do not exist yet.",
        "",
        f"Would write {total} file(s):",
        *file_lines,
        f"  {VAR_DIR_NAME}/ (+ {VAR_DIR_NAME}/worktrees/, root .gitignore → "
        f"{VAR_GITIGNORE_ENTRY}) (ensure)",
        "",
    ]
    return "\n".join(lines)


def confirm_scaffold_write(*, yes: bool) -> bool:
    """Return True if the user confirmed writing. --yes skips the prompt.

    Non-interactive terminals refuse without --yes so automation does not
    silently scaffold.
    """
    if yes:
        print("Proceeding without prompt (--yes).")
        return True
    if not sys.stdin.isatty():
        raise SystemExit(
            "Refusing to write without confirmation in a non-interactive terminal. "
            "Re-run with --yes to proceed, or --dry-run to preview only."
        )
    raw = input("Proceed with this plan? [y/N]: ").strip().lower()
    return raw in {"y", "yes"}


def detect_framework(project_dir: Path) -> str | None:
    """Guess the project's language/framework from marker files. None if blank or ambiguous.

    Collects every matching marker. A lone hit wins. When package.json coexists with
    a backend marker (composer.json, Cargo.toml, …), prefer the non-node language —
    root package.json is commonly Playwright/asset tooling, not the primary stack.
    Pass --framework to override.
    """
    if not project_dir.exists() or not any(project_dir.iterdir()):
        return None
    hits: list[str] = []
    for marker, key in FRAMEWORK_MARKERS.items():
        if (project_dir / marker).exists() and key not in hits:
            hits.append(key)
    if next(project_dir.glob("*.csproj"), None) is not None and "dotnet" not in hits:
        hits.append("dotnet")
    if not hits:
        return None
    if len(hits) == 1:
        return hits[0]
    # Polyglot root: treat node as secondary when another language is present.
    non_node = [h for h in hits if h != "node"]
    if non_node:
        return non_node[0]
    return hits[0]


def resolve_framework(project_dir: Path, cli_framework: str | None, saved_language: str | None) -> str | None:
    """Detect the project's framework, falling back to --framework, a prompt, or the saved default."""
    if cli_framework:
        return cli_framework.strip().lower()

    detected = detect_framework(project_dir)
    if detected:
        print(f"Detected project framework: {detected}")
        return detected

    if sys.stdin.isatty():
        suggestion = f" [{saved_language}]" if saved_language else ""
        raw = input(
            "\nCouldn't detect this project's language/framework (e.g. node, python, "
            f"rust, go, java, ruby, dotnet, php).{suggestion}\n"
            "Enter one, or leave blank to skip: "
        ).strip().lower()
        return raw or saved_language

    if saved_language:
        print(f"No framework detected and no interactive terminal; using saved default '{saved_language}'.")
        return saved_language

    print("No framework detected, no --framework given, and no saved default language "
          f"— skipping {CONVENTIONS_REL} (run ./config.sh to set a default, or pass --framework).")
    return None


def lesser_model_block(orch: str | None = None) -> str:
    """The "If you are a lesser … model" section of ``.anchor/conventions.md``.

    One owner: both the scaffold path (``plan_conventions``) and the trivial
    ``--set-orchestrator`` path render this. They drifted once — the short
    version dropped the "you may still claim work that fits you" half and left
    lesser models with escalate-only guidance, which stalls the backlog.

    Both halves are load-bearing. Escalation is scoped to orchestration-class
    and weak-column work; everything else the model is *expected* to claim.
    """
    target = (
        f"`SUGGEST-ESCALATE: {orch} — <one-line reason>`"
        if orch
        else "`SUGGEST-ESCALATE: <preferred orchestrator or frontier tier> — <one-line reason>`"
    )
    return (
        "### If you are a lesser / executor / local / small model\n\n"
        "When the user asks you to act as the project **orchestrator** (long-horizon "
        "planning across services, multi-hour autonomy, fleet coordination, dependency "
        "analysis across plans, promotion of drafts, or any task in your weak column "
        "in `.anchor/model-fitness.md`):\n\n"
        "1. Do **not** silently attempt it.\n"
        "2. Recommend the **Preferred orchestrator** above when set; otherwise recommend "
        "a frontier/near-frontier session as temporary coordinator (or the top of the "
        "model-priority list).\n"
        f"3. Your ENTIRE first line must be {target}, then stop.\n"
        "4. You may still execute well-scoped task specs and ready `/work` plans whose "
        "**Preferred models** match your tier **and** whose **Depends on** are met.\n\n"
        "**This cuts both ways — do not under-claim.** The escalation duty above covers "
        "orchestration-class work and your documented weak column. It is **not** a reason "
        "to decline scoped work you can do. Specifically:\n\n"
        "- Only the **tiers** in a plan's **Preferred models** set the floor. Stronger "
        "product *names* in that list are extra good-fit hits, not a raised bar.\n"
        "- A plan with no **Preferred models** line, or one naming only models you are "
        "not, is **unknown** fit — eligible, not off-limits.\n"
        "- Difficulty discovered *after* claiming is a per-step route/escalate decision, "
        "not grounds to refuse the claim.\n\n"
        "Refusing work that fits you stalls the backlog exactly as badly as attempting "
        "work that doesn't. \"A better model could do this\" is not a fit verdict.\n\n"
    )


def plan_conventions(
    project_dir: Path,
    framework: str | None,
    model_priority: list[str] | None = None,
    orchestrator: str | None = None,
    effort_priority: dict[str, list[str]] | None = None,
) -> tuple[Path, str] | None:
    """Build the (dest, content) pair for generated ``.anchor/conventions.md``.

    None only when there is nothing to say (no framework, priority, or orchestrator).
    """
    orch = (orchestrator or "").strip().lower() or None
    if not framework and not model_priority and not orch and not effort_priority:
        return None
    parts = ["# Anchor conventions for this project\n"]
    if framework:
        idiom = FRAMEWORK_IDIOM.get(framework, DEFAULT_IDIOM)
        parts.append(f"""
Detected/declared language or framework: **{framework}**

- Follow SOLID principles by default (see `.anchor/ANCHOR.md`, "Code quality defaults").
- Prefer {framework}'s idiomatic composition mechanism over deep inheritance: {idiom}.
- Actively avoid spaghetti control flow and dead code; treat shortcuts as tracked
  technical debt (name them in `## Deferred / concerns`), not silent debt.
- Wrong guess? Edit this file — it's just a note for whichever model works on this project next.
""")

    parts.append("\n## Preferred orchestrator\n\n")
    if orch:
        parts.append(f"**Preferred orchestrator:** `{orch}`\n\n")
    else:
        parts.append(
            "**Preferred orchestrator:** _(unset — run "
            "`anchor <project-dir> --set-orchestrator <provider:model>` "
            "or edit this line)_\n\n"
        )
    parts.append(
        "This is who should **plan multi-step work, coordinate fleets, make architecture "
        "calls, review large merges, and evaluate plan **Depends on** against existing "
        "`.plans/**` for this project.\n\n"
        "### Temporary coordinator (when Preferred orchestrator is unset)\n\n"
        "If the Preferred orchestrator line is **unset** / empty and **no** project "
        "MCP coordinator is registered for this tree:\n\n"
        "1. If **you** are a **frontier or near-frontier** model (e.g. Fable-class, "
        "Opus-class, GPT-5.x Sol/Terra-class, a Grok session used as a strong "
        "session lead — see `.anchor/model-fitness.md`), you **may take a temporary "
        "coordinator role** for this session only.\n"
        "2. While temporary coordinator: inventory `.plans/**`, propose/fill "
        "**Depends on**, draft or refine plans under `drafts/`, refuse to start "
        "work with unmet deps, and say clearly: "
        "`TEMPORARY-COORDINATOR: <your model name> — Preferred orchestrator unset`.\n"
        "3. Still recommend the operator set a durable Preferred orchestrator "
        "(`anchor --set-orchestrator …`) so the next session is not ambiguous.\n"
        "4. If you are **mid / small / local / executor-tier**, do **not** self-appoint; "
        "escalate (below) or ask the human to pick a stronger session.\n\n"
        + lesser_model_block(orch)
        + "Change the durable orchestrator any time: edit the bold line, or run "
        "`anchor <project-dir> --set-orchestrator <token>`.\n"
    )

    parts.append("""
## Model routing (fit check)

Before starting any task, check your own row in `.anchor/model-fitness.md` on
**two axes** — power, then specialty. Power is **bidirectional**: if the task
lands in your weak column (too hard), your ENTIRE first line must be
`SUGGEST-ESCALATE: <better-suited model> — <one-line reason>`, then stop —
prefer the **Preferred orchestrator** above when the work is orchestration-class.
If the task is clearly over-tier for this session instead (too easy —
boilerplate, formatting, a rename, a single well-specified function), your
ENTIRE first line must be `SUGGEST-DOWNGRADE: <cheaper model or tier> —
<one-line reason>`, then stop and wait. If power is fine but you are the wrong
*kind* of model for the work (e.g. a pure chat session handed multi-file
software execution), `SUGGEST-REROUTE: <target model or profile> —
<one-line reason>`, then stop. Good fit on every axis → silence. The operator
may insist you proceed on any of these — then stay strictly in scope and mark
shaky output `(unverified)`.
""")
    if model_priority:
        parts.append("The operator's model priority for this project, highest first "
                     "(saved by `config.sh` at scaffold time):\n\n")
        parts.extend(f"{i}. `{tok}`\n" for i, tok in enumerate(model_priority, 1))
        parts.append("\nSuggest the nearest better-fitting model from this list; skip tiers only "
                     "when the fitness table says every intermediate one is also a poor fit. "
                     "For orchestration-class work, jump to the Preferred orchestrator.\n")
    else:
        parts.append("No saved model priority — set one with `./config.sh --model-priority ...` "
                     "and re-scaffold, or edit this section by hand.\n")
    if effort_priority:
        parts.append("\n## Model priority by effort level\n\n"
                     "The operator's own order for work at these reasoning-effort levels; "
                     "a level not listed here uses the flat list.\n\n")
        parts.extend(f"- **{level}:** " + ", ".join(f"`{t}`" for t in tokens) + "\n"
                     for level, tokens in effort_priority.items())
    content = "".join(parts)
    return conventions_path(project_dir, for_write=True), content


def set_project_orchestrator(project_dir: Path, orchestrator: str) -> None:
    """Write preferred orchestrator into ``.anchor/conventions.md`` (+ manifest if present).

    Trivial path for an existing project — does not re-scaffold doctrine files.
    Always refreshes ``var/`` + root ``.gitignore`` ignore rule. Migrates legacy
    root ``ANCHOR-CONVENTIONS.md`` to ``.anchor/conventions.md`` when writing.
    """
    orch = orchestrator.strip().lower()
    if not orch:
        raise SystemExit("--set-orchestrator requires a non-empty token "
                         "(e.g. claude:opus, grok, nim).")

    var_info = ensure_project_var(project_dir)
    print(f"var/: ensured ({var_info['gitignore']} .gitignore rule for var/)")

    legacy = project_dir / CONVENTIONS_LEGACY_REL
    conv_path = conventions_path(project_dir, for_write=True)
    read_path = conventions_path(project_dir, for_write=False)
    if read_path.is_file():
        text = read_path.read_text(encoding="utf-8")
        new_text = set_orchestrator_in_conventions(text, orch)
        if "If you are a lesser" not in new_text:
            block = (
                "\nThis is who should **plan multi-step work, coordinate fleets, make "
                "architecture calls, and review large merges** for this project.\n\n"
                + lesser_model_block(orch)
            )
            new_text = new_text.replace(
                f"**Preferred orchestrator:** `{orch}`",
                f"**Preferred orchestrator:** `{orch}`\n{block}",
                1,
            )
        conv_path.parent.mkdir(parents=True, exist_ok=True)
        conv_path.write_text(new_text, encoding="utf-8")
        if legacy.is_file() and legacy.resolve() != conv_path.resolve():
            legacy.unlink()
            print(f"  migrated {CONVENTIONS_LEGACY_REL} → {CONVENTIONS_REL}")
    else:
        result = plan_conventions(project_dir, None, None, orch)
        assert result is not None
        conv_path.parent.mkdir(parents=True, exist_ok=True)
        conv_path.write_text(result[1], encoding="utf-8")

    manifest_path = find_manifest_path(project_dir) or (project_dir / MANIFEST_NAME)
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = {}
        manifest["preferred_orchestrator"] = orch
        files = manifest.get("files") or {}
        # Drop legacy key; record preferred path
        files.pop(CONVENTIONS_LEGACY_REL, None)
        files[CONVENTIONS_REL] = {
            "src": None,
            "hash": _sha256(conv_path),
        }
        manifest["files"] = files
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"Preferred orchestrator for '{project_dir}' → `{orch}`")
    print(f"  wrote {conv_path.relative_to(project_dir)}"
          + (f" and updated {manifest_path.name}" if manifest_path.is_file() else ""))
    print(f"Lesser models reading {CONVENTIONS_REL} will recommend this orchestrator "
          "for planning/fleet/architecture work.")


def print_platform_list() -> None:
    print("Available platforms (use with --platform, comma-separated):\n")
    for key, info in PLATFORMS.items():
        print(f"  {key:10s} {info['label']}")
        if key == "local":
            for mkey in LOCAL_MODEL_FILES:
                print(f"    local:{mkey}")
    print("\nAdd --fleet to also copy orchestrator/fleet tooling "
          "(.anchor/scripts/, .anchor/mcp/).")


def offered_platforms(present: list[str] | tuple[str, ...] = ()) -> list[str]:
    """Platform keys a picker offers, leaving out those in ``present``.

    ``local`` stays on offer while any local model is not in ``present``.
    """
    have = {k.strip().lower() for k in present}
    offered: list[str] = []
    for key in PLATFORMS:
        if key == "local":
            if any(f"local:{m}" not in have for m in LOCAL_MODEL_FILES):
                offered.append(key)
        elif key not in have:
            offered.append(key)
    return offered


def pick_platforms(present: list[str] | tuple[str, ...] = (), *,
                   allow_none: bool = False) -> list[str]:
    """Ask for platform numbers (and local models), leaving out ``present``.

    An empty reply aborts unless ``allow_none``, which returns ``[]`` instead.
    """
    have = {k.strip().lower() for k in present}
    order = offered_platforms(present)
    for i, key in enumerate(order, 1):
        print(f"  {i}. {PLATFORMS[key]['label']}")
    raw = input("\nEnter numbers, comma-separated (e.g. 1,3): ").strip()
    if not raw:
        if allow_none:
            return []
        raise SystemExit("No selection made. Aborting.")
    chosen: list[str] = []
    for tok in raw.split(","):
        tok = tok.strip()
        if not tok.isdigit() or not (1 <= int(tok) <= len(order)):
            raise SystemExit(f"Invalid selection '{tok}'.")
        chosen.append(order[int(tok) - 1])

    keys: list[str] = []
    for key in chosen:
        if key == "local":
            models = [m for m in LOCAL_MODEL_FILES if f"local:{m}" not in have]
            print(f"\nWhich local model(s)? {', '.join(models)}")
            sub_raw = input("Enter names, comma-separated: ").strip()
            subs = [s.strip().lower() for s in sub_raw.split(",") if s.strip()]
            if not subs:
                raise SystemExit("No local model selected. Aborting.")
            for s in subs:
                if s not in models:
                    raise SystemExit(f"Unknown local model '{s}'.")
                keys.append(f"local:{s}")
        else:
            keys.append(key)
    return keys


def survey() -> tuple[list[str], bool]:
    """Interactive prompt. Returns (platform keys, want_fleet)."""
    print("Which platform(s) should this project be optimized for?\n")
    keys = pick_platforms()

    fleet_raw = input(
        "\nAlso include fleet/orchestration tooling (.anchor/scripts/, .anchor/mcp/)? [y/N]: "
    ).strip().lower()
    want_fleet = fleet_raw in {"y", "yes"}
    return keys, want_fleet


def plan_copy(project_dir: Path, platform_keys: list[str], want_fleet: bool) -> list[tuple[Path, Path]]:
    """Build the full (src, dest) copy plan: core doctrine + .plans tree + platforms + fleet."""
    rel_pairs: list[tuple[str, str]] = [(f, doctrine_dest(f)) for f in CORE_FILES]
    rel_pairs.extend(PLANS_TREE_FILES)
    rel_pairs.extend(resolve_selection(platform_keys))
    if want_fleet:
        rel_pairs.extend((f, fleet_dest(f)) for f in FLEET_FILES)

    # de-dupe while preserving order (e.g. core files can't collide with platform files here,
    # but --platform could list the same platform twice)
    seen: set[str] = set()
    plan: list[tuple[Path, Path]] = []
    for src_rel, dest_rel in rel_pairs:
        if dest_rel in seen:
            continue
        seen.add(dest_rel)
        plan.append((REPO_ROOT / src_rel, project_dir / dest_rel))
    return plan


def check_conflicts(plan: list[tuple[Path, Path]]) -> list[Path]:
    return [dest for _, dest in plan if dest.exists()]


def apply_copy(plan: list[tuple[Path, Path]]) -> None:
    for src, dest in plan:
        if not src.exists():
            raise SystemExit(f"Source file missing from repo, aborting: {src}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)


# Local project state (worktrees, caches, agent scratch). Never committed.
VAR_DIR_NAME = "var"
VAR_GITIGNORE_ENTRY = "var/"
VAR_GITIGNORE_COMMENT = "# Anchor local state (worktrees, caches) — never commit"


def _gitignore_covers_var(text: str) -> bool:
    """True if root .gitignore already ignores the var/ tree."""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Common forms that cover var/
        if line in {
            "var/",
            "/var/",
            "var",
            "/var",
            "var/**",
            "/var/**",
            "**/var/",
        }:
            return True
    return False


def ensure_var_gitignored(project_dir: Path) -> str:
    """Ensure project root ``.gitignore`` ignores ``var/``. Returns action label.

    Labels: ``created`` | ``updated`` | ``unchanged``
    """
    gi = project_dir / ".gitignore"
    if gi.is_file():
        text = gi.read_text(encoding="utf-8")
        if _gitignore_covers_var(text):
            return "unchanged"
        if text and not text.endswith("\n"):
            text += "\n"
        if text and not text.endswith("\n\n"):
            text += "\n"
        text += f"{VAR_GITIGNORE_COMMENT}\n{VAR_GITIGNORE_ENTRY}\n"
        gi.write_text(text, encoding="utf-8")
        return "updated"
    gi.write_text(f"{VAR_GITIGNORE_COMMENT}\n{VAR_GITIGNORE_ENTRY}\n", encoding="utf-8")
    return "created"


def ensure_project_var(project_dir: Path) -> dict[str, str]:
    """Create ``var/`` (and ``var/worktrees/``) and ensure root ``.gitignore`` ignores them.

    Safe to call on every scaffold / project config; never overwrites non-gitignore
    content except appending a missing ``var/`` rule to ``.gitignore``.
    """
    project_dir = project_dir.resolve()
    var = project_dir / VAR_DIR_NAME
    var.mkdir(parents=True, exist_ok=True)
    worktrees = var / "worktrees"
    worktrees.mkdir(parents=True, exist_ok=True)
    # Placeholder so empty dirs survive tooling that skips empty folders
    keep = var / ".gitkeep"
    if not keep.exists():
        keep.write_text(
            "# Local Anchor state lives under var/ (gitignored). "
            "Worktrees: var/worktrees/<agent-id>/\n",
            encoding="utf-8",
        )
    gi_action = ensure_var_gitignored(project_dir)
    return {
        "var": str(var),
        "worktrees": str(worktrees),
        "gitignore": gi_action,
    }


def ensure_aider_local_gitignored(project_dir: Path) -> str:
    """Ensure a project scaffolded for Aider ignores Aider's machine-local
    files (`.aider.conf.yml`, `.aider.model.settings.yml`, session history and
    tag caches).

    The ignore contract itself lives in ``write_aider_env.py`` — the same
    module that writes `.env` and is scaffolded into consumers — so the list
    has exactly one definition. Imported lazily: scaffolds that do not select
    the Aider platform should not pay for (or depend on) the fleet scripts.
    """
    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import write_aider_env  # local import: see docstring

    return write_aider_env.ensure_aider_gitignored(project_dir)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _repo_commit() -> str:
    """This repo's current commit, or "unknown" if it isn't a git checkout."""
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
                                 capture_output=True, text=True, timeout=5, check=True)
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def build_manifest(project_dir: Path, plan: list[tuple[Path, Path]],
                    conventions: tuple[Path, str] | None, platform_keys: list[str],
                    want_fleet: bool, framework: str | None,
                    model_priority: list[str] | None = None,
                    preferred_orchestrator: str | None = None,
                    effort_priority: dict[str, list[str]] | None = None) -> dict:
    """Record what was scaffolded so a later --check can tell drift from local edits."""
    files: dict[str, dict] = {}
    for src, dest in plan:
        files[str(dest.relative_to(project_dir))] = {
            "src": str(src.relative_to(REPO_ROOT)),
            "hash": _sha256(src),
        }
    if conventions is not None:
        dest, content = conventions
        # No repo source file backs a generated file; --check regenerates it instead.
        files[str(dest.relative_to(project_dir))] = {"src": None, "hash": _sha256_text(content)}
    return {
        "anchor_commit": _repo_commit(),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "platforms": platform_keys,
        "fleet": want_fleet,
        "framework": framework,
        "model_priority": model_priority or [],
        "model_priority_by_effort": effort_priority or {},
        "preferred_orchestrator": preferred_orchestrator or "",
        "files": files,
    }


# ---------------------------------------------------------------------------
# Drift check / diff / upgrade (refresh an already-scaffolded project)
# ---------------------------------------------------------------------------

MANIFEST_CANDIDATES = (MANIFEST_NAME, ".anchor/manifest.json")

# Legacy scaffold dests that should move under .anchor/ (source package paths
# still begin with anchor/; doctrine_dest maps them for *new* scaffolds).
_LEGACY_DOCTRINE_PREFIX = "anchor/"

# When a managed file's recorded ``src`` was moved inside the Anchor tree,
# resolve the new path so --check/--upgrade do not report source_missing forever.
# Keys are historical manifest ``src`` values; values are current REPO_ROOT-relative paths.
_SOURCE_RELOCATIONS: dict[str, str] = {
    # /local-models promoted to dual-use base skills (was platforms-only)
    "platforms/grok-build/skills/local-models/SKILL.md": ".grok/skills/local-models/SKILL.md",
    "platforms/claude-code/commands/local-models.md": ".claude/commands/local-models.md",
}


@dataclass
class FileStatus:
    dest_rel: str
    state: str  # unchanged | locally_modified | upstream_updated | missing | source_missing | new
    src_rel: str | None
    manifest_hash: str | None
    project_text: str | None
    upstream_text: str | None
    upstream_label: str


@dataclass
class LayoutMove:
    """Rename a managed path to match current scaffold layout."""
    old_rel: str
    new_rel: str
    reason: str


def find_manifest_path(project_dir: Path) -> Path | None:
    for rel in MANIFEST_CANDIDATES:
        p = project_dir / rel
        if p.is_file():
            return p
    return None


def _read_text_or_none(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


def _manifest_meta(manifest: dict) -> tuple[list[str], list[str], str | None]:
    priority = list(manifest.get("model_priority") or [])
    orch = (manifest.get("preferred_orchestrator") or "").strip() or None
    if not orch and priority:
        orch = resolve_orchestrator(None, priority, None)
    framework = manifest.get("framework")
    return priority, orch, framework


def _manifest_effort_priority(manifest: dict) -> dict[str, list[str]]:
    """Per-effort lists recorded at scaffold time; empty for older manifests."""
    return dict(manifest.get("model_priority_by_effort") or {})


def _print_scaffold_banner(project_dir: Path, manifest: dict) -> None:
    priority, orch, framework = _manifest_meta(manifest)
    print(f"Scaffolded from anchor commit {manifest.get('anchor_commit', 'unknown')} "
          f"at {manifest.get('generated_at', '?')} "
          f"(platforms={','.join(manifest.get('platforms', []))}, "
          f"fleet={manifest.get('fleet')}, framework={framework}"
          + (f", model_priority={'>'.join(priority)}" if priority else "")
          + (f", orchestrator={orch}" if orch else "") + ")")
    print(f"Anchor source: {REPO_ROOT} @ {_repo_commit()}\n")


def _notes_var_layout(project_dir: Path) -> None:
    var = project_dir / VAR_DIR_NAME
    gi = project_dir / ".gitignore"
    if not var.is_dir():
        print(f"note: {VAR_DIR_NAME}/ missing — re-run scaffold/upgrade or "
              f"`anchor {project_dir} --set-orchestrator …` / ensure_project_var")
    elif gi.is_file() and not _gitignore_covers_var(gi.read_text(encoding="utf-8")):
        print(f"note: root .gitignore does not ignore {VAR_GITIGNORE_ENTRY} — "
              f"upgrade/ensure will append the rule")


def detect_layout_moves(project_dir: Path, manifest: dict) -> list[LayoutMove]:
    """Legacy layout → current ``.anchor/…`` destinations."""
    moves: list[LayoutMove] = []
    seen_new: set[str] = set()
    files = manifest.get("files") or {}

    def _add(old_rel: str, new_rel: str, reason: str) -> None:
        if old_rel == new_rel or new_rel in seen_new:
            return
        old_path = project_dir / old_rel
        new_path = project_dir / new_rel
        if new_path.exists() and not old_path.exists():
            return
        if old_path.exists() or old_rel in files:
            moves.append(LayoutMove(old_rel=old_rel, new_rel=new_rel, reason=reason))
            seen_new.add(new_rel)

    for dest_rel in files:
        # Doctrine: anchor/… → .anchor/… (not scaffold plans)
        if dest_rel.startswith(_LEGACY_DOCTRINE_PREFIX) and not dest_rel.startswith("anchor/scaffold/"):
            try:
                _add(dest_rel, doctrine_dest(dest_rel), "doctrine dest is now under .anchor/")
            except ValueError:
                pass
        # Fleet: project-root scripts/|mcp/ → .anchor/scripts|mcp/
        if dest_rel.startswith("scripts/") or dest_rel.startswith("mcp/"):
            try:
                _add(dest_rel, fleet_dest(dest_rel), "fleet tooling dest is now under .anchor/")
            except ValueError:
                pass
        # Conventions: root ANCHOR-CONVENTIONS.md → .anchor/conventions.md
        if dest_rel == CONVENTIONS_LEGACY_REL or dest_rel.endswith("/" + CONVENTIONS_LEGACY_REL):
            _add(dest_rel, CONVENTIONS_REL, "conventions dest is now .anchor/conventions.md")

    # Filesystem-only: legacy trees present but not listed (partial installs)
    legacy_root = project_dir / "anchor"
    if legacy_root.is_dir():
        for path in sorted(legacy_root.rglob("*")):
            if not path.is_file():
                continue
            rel = str(path.relative_to(project_dir)).replace("\\", "/")
            if rel.startswith("anchor/scaffold/"):
                continue
            try:
                _add(rel, doctrine_dest(rel), "legacy anchor/ tree on disk")
            except ValueError:
                continue
    for prefix in ("scripts", "mcp"):
        legacy = project_dir / prefix
        if not legacy.is_dir():
            continue
        # Only migrate if this looks like Anchor fleet (has known files), not user's app scripts
        sample = {p.name for p in legacy.rglob("*") if p.is_file()}
        anchor_markers = {
            "anchor_client.py", "work_once.py", "fleet_watch.py", "orchestrate.py",
            "server.py", "endpoints.yaml",
        }
        if not (sample & anchor_markers) and prefix == "scripts":
            # require at least one known fleet script name
            continue
        if prefix == "mcp" and "server.py" not in sample and not any(
            (legacy / n).is_dir() for n in (
                "anchor-prompts", "model-fleet", "project-orchestrator",
            )
        ):
            continue
        for path in sorted(legacy.rglob("*")):
            if not path.is_file():
                continue
            rel = str(path.relative_to(project_dir)).replace("\\", "/")
            try:
                _add(rel, fleet_dest(rel), f"legacy {prefix}/ fleet tree on disk")
            except ValueError:
                continue
    legacy_conv = project_dir / CONVENTIONS_LEGACY_REL
    if legacy_conv.is_file() and not (project_dir / CONVENTIONS_REL).is_file():
        _add(CONVENTIONS_LEGACY_REL, CONVENTIONS_REL, "conventions dest is now .anchor/conventions.md")
    return moves


def classify_project(project_dir: Path, manifest: dict) -> list[FileStatus]:
    """Classify each manifest-tracked file against current Anchor source."""
    priority, orch, framework = _manifest_meta(manifest)
    regenerated = plan_conventions(project_dir, framework, priority, orch,
                                   _manifest_effort_priority(manifest))
    statuses: list[FileStatus] = []
    for dest_rel, info in sorted((manifest.get("files") or {}).items()):
        dest = project_dir / dest_rel
        manifest_hash = info.get("hash")
        src_rel = info.get("src")
        project_text = _read_text_or_none(dest)

        if src_rel is None:
            upstream_text = regenerated[1] if regenerated is not None else None
            upstream_label = f"(generated {CONVENTIONS_REL})"
            upstream_hash = _sha256_text(upstream_text) if upstream_text is not None else None
        else:
            resolved_src_rel = src_rel
            src = REPO_ROOT / src_rel
            if not src.is_file() and src_rel in _SOURCE_RELOCATIONS:
                resolved_src_rel = _SOURCE_RELOCATIONS[src_rel]
                src = REPO_ROOT / resolved_src_rel
            if src.is_file():
                upstream_text = _read_text_or_none(src)
                upstream_label = resolved_src_rel
                upstream_hash = _sha256(src)
                # Rewrite src so upgrade writes track the new path.
                src_rel = resolved_src_rel
            else:
                upstream_text = None
                upstream_label = src_rel
                upstream_hash = None

        if src_rel is not None and upstream_hash is None:
            state = "source_missing"
        elif not dest.exists():
            state = "missing"
        else:
            disk_hash = _sha256(dest)
            if manifest_hash and disk_hash != manifest_hash:
                state = "locally_modified"
            elif upstream_hash is not None and manifest_hash and upstream_hash != manifest_hash:
                state = "upstream_updated"
            elif upstream_hash is not None and not manifest_hash and disk_hash != upstream_hash:
                state = "upstream_updated"
            else:
                state = "unchanged"

        statuses.append(FileStatus(
            dest_rel=dest_rel,
            state=state,
            src_rel=src_rel,
            manifest_hash=manifest_hash,
            project_text=project_text if dest.exists() else None,
            upstream_text=upstream_text,
            upstream_label=upstream_label,
        ))
    return statuses


def classify_new_scaffold_files(
    project_dir: Path, manifest: dict, *, existing: list[str] | None = None,
) -> list[FileStatus]:
    """Files current plan_copy would add that are not in the manifest yet.

    A dest that already exists on disk is never claimed; when ``existing`` is
    given, its path is appended there so a caller can report it.
    """
    platforms = list(manifest.get("platforms") or [])
    if not platforms:
        return []
    want_fleet = bool(manifest.get("fleet"))
    plan = plan_copy(project_dir, platforms, want_fleet)
    priority, orch, framework = _manifest_meta(manifest)
    conventions = plan_conventions(project_dir, framework, priority, orch,
                                   _manifest_effort_priority(manifest))
    known = set(manifest.get("files") or {})
    # After layout moves, also treat new_rel as known if old_rel was known
    for m in detect_layout_moves(project_dir, manifest):
        known.add(m.new_rel)
    out: list[FileStatus] = []
    for src, dest in plan:
        rel = str(dest.relative_to(project_dir)).replace("\\", "/")
        if rel in known:
            continue
        if dest.exists():
            # user-owned / pre-existing — do not claim
            if existing is not None:
                existing.append(rel)
            continue
        text = _read_text_or_none(src)
        out.append(FileStatus(
            dest_rel=rel,
            state="new",
            src_rel=str(src.relative_to(REPO_ROOT)),
            manifest_hash=None,
            project_text=None,
            upstream_text=text,
            upstream_label=str(src.relative_to(REPO_ROOT)),
        ))
    if conventions is not None:
        rel = str(conventions[0].relative_to(project_dir)).replace("\\", "/")
        if rel not in known and not conventions[0].exists():
            out.append(FileStatus(
                dest_rel=rel,
                state="new",
                src_rel=None,
                manifest_hash=None,
                project_text=None,
                upstream_text=conventions[1],
                upstream_label=f"(generated {CONVENTIONS_REL})",
            ))
    return out


def render_unified_diff(status: FileStatus) -> str:
    old = (status.project_text or "").splitlines(keepends=True)
    new = (status.upstream_text or "").splitlines(keepends=True)
    if not old and not new:
        return ""
    diff = difflib.unified_diff(
        old,
        new,
        fromfile=f"a/{status.dest_rel}",
        tofile=f"b/{status.upstream_label}",
    )
    return "".join(diff)


def _state_label(state: str) -> str:
    return {
        "unchanged": "unchanged",
        "locally_modified": "locally modified",
        "upstream_updated": "upstream updated",
        "missing": "MISSING",
        "source_missing": "source missing in this Anchor checkout",
        "new": "new (not in manifest; current scaffold would add)",
    }.get(state, state)


def check_project(project_dir: Path) -> None:
    """Report each manifest-tracked file state. Never writes."""
    mpath = find_manifest_path(project_dir)
    if mpath is None:
        raise SystemExit(
            f"No {MANIFEST_NAME} in '{project_dir}' — nothing to check "
            "(only projects scaffolded by this anchor.py have one). "
            "Run `anchor <dir>` to scaffold, or `anchor <dir> --upgrade` after."
        )
    _notes_var_layout(project_dir)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    _print_scaffold_banner(project_dir, manifest)
    moves = detect_layout_moves(project_dir, manifest)
    if moves:
        print("Layout migrations available (apply with --upgrade):")
        for m in moves:
            print(f"  {m.old_rel}  →  {m.new_rel}  ({m.reason})")
        print()
    for st in classify_project(project_dir, manifest):
        print(f"  {st.dest_rel}: {_state_label(st.state)}")
    news = classify_new_scaffold_files(project_dir, manifest)
    if news:
        print("\nNew scaffold files (not yet in this project):")
        for st in news:
            print(f"  {st.dest_rel}: {_state_label(st.state)}")


def diff_project(project_dir: Path) -> None:
    """Print classification + unified diffs. Never writes."""
    mpath = find_manifest_path(project_dir)
    if mpath is None:
        raise SystemExit(f"No {MANIFEST_NAME} in '{project_dir}' — nothing to diff.")
    _notes_var_layout(project_dir)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    _print_scaffold_banner(project_dir, manifest)
    moves = detect_layout_moves(project_dir, manifest)
    if moves:
        print("## Layout migrations\n")
        for m in moves:
            print(f"  {m.old_rel}  →  {m.new_rel}  ({m.reason})")
        print()
    print("## Managed files\n")
    for st in classify_project(project_dir, manifest):
        print(f"=== {st.dest_rel}  [{_state_label(st.state)}]")
        if st.state in {"upstream_updated", "locally_modified", "missing"} and st.upstream_text is not None:
            body = render_unified_diff(st)
            print(body if body else "(no textual diff)\n")
        elif st.state == "source_missing":
            print(f"  (source {st.src_rel!r} missing under {REPO_ROOT})\n")
        else:
            print()
    news = classify_new_scaffold_files(project_dir, manifest)
    if news:
        print("## New scaffold files\n")
        for st in news:
            print(f"=== {st.dest_rel}  [{_state_label(st.state)}]")
            if st.upstream_text:
                preview = st.upstream_text.splitlines()
                for line in preview[:20]:
                    print(f"+ {line}")
                if len(preview) > 20:
                    print(f"... ({len(preview) - 20} more lines)")
            print()


def scaffold_drift(project_dir: Path) -> dict[str, int] | None:
    """What ``--upgrade`` would do in ``project_dir``, as counts. Never writes.

    ``None`` when there is no readable manifest: a ``.plans/``-only project has
    nothing to upgrade against. Keys: ``update`` (upstream updated or missing),
    ``new`` (scaffold files the project does not have yet), ``moves`` (layout
    migrations) and ``kept_local`` (locally modified files a safe upgrade keeps).
    """
    mpath = find_manifest_path(project_dir)
    if mpath is None:
        return None
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict):
        return None
    # A manifest this checkout cannot classify (an unknown platform, a malformed
    # ``files`` map) means "no offer", never a crash: bare ``anchor`` must still
    # print its one line and exit 0.
    try:
        statuses = classify_project(project_dir, manifest)
        return {
            "update": sum(s.state in {"upstream_updated", "missing"} for s in statuses),
            "new": len(classify_new_scaffold_files(project_dir, manifest)),
            "moves": len(detect_layout_moves(project_dir, manifest)),
            "kept_local": sum(s.state == "locally_modified" for s in statuses),
        }
    except (Exception, SystemExit):
        return None


def drift_pending(drift: dict[str, int] | None) -> bool:
    """True when a safe upgrade would change something."""
    return bool(drift) and any(drift[k] for k in ("update", "new", "moves"))


def format_drift_summary(drift: dict[str, int]) -> str:
    line = (f"scaffold update available: {drift['update']} file(s) to update, "
            f"{drift['new']} new, {drift['moves']} to move")
    if drift["kept_local"]:
        line += f"; {drift['kept_local']} locally modified file(s) would be kept"
    return line


def upgrade_hint(root: Path) -> str:
    """The command that upgrades ``root`` from where the user is now."""
    try:
        here = Path.cwd().resolve() == root.resolve()
    except OSError:
        here = False
    return "anchor --upgrade" if here else f"anchor init {shlex.quote(str(root))} --upgrade"


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def offer_upgrade(root: Path) -> bool:
    """Ask on a terminal to apply the safe upgrade to ``root``; True when it ran.

    Defaults to no: an empty reply or end-of-input writes nothing; Ctrl-C exits
    130. Yes runs ``upgrade_project(root, yes=True)``, which keeps locally
    modified files (``--force`` is never implied).
    """
    not_updated = f"not updated; run `{upgrade_hint(root)}` when ready."
    try:
        answer = input(f"Update {root} to the current scaffold now? [y/N] ")
    except EOFError:
        answer = ""
        print()
    except KeyboardInterrupt:
        print()
        print(not_updated)
        raise SystemExit(130) from None
    if answer.strip().lower() in ("y", "yes"):
        upgrade_project(root, yes=True)
        return True
    print(not_updated)
    return False


def _confirm_upgrade(*, yes: bool, dry_run: bool) -> bool:
    if dry_run:
        return False
    if yes:
        print("Proceeding without prompt (--yes).")
        return True
    if not sys.stdin.isatty():
        raise SystemExit(
            "Refusing to upgrade without confirmation in a non-interactive terminal. "
            "Re-run with --yes (safe: skips locally modified) or --diff to preview."
        )
    raw = input("Apply upgrade plan? [y/N]: ").strip().lower()
    return raw in {"y", "yes"}


def _upgrade_aider_gitignore(project_dir: Path, manifest: dict) -> None:
    """Backfill the Aider local-file ignore rules on a project scaffolded for
    Aider before those rules existed. Silent when the project never selected
    the platform, or when the rules are already there."""
    if "aider" not in (manifest.get("platforms") or []):
        return
    action = ensure_aider_local_gitignored(project_dir)
    if action != "unchanged":
        print(f"  .gitignore: Aider machine-local config + session artifacts [{action}]")


def _ask_settings(platforms: list[str], fleet: bool) -> tuple[list[str], bool]:
    """On a terminal, ask whether to add platforms or fleet tooling.

    Returns ``(platforms to add, add fleet)``. An empty reply or end-of-input
    adds nothing; Ctrl-C exits 130 before anything is written.
    """
    print(f"platforms: {', '.join(platforms) or 'none'} · "
          f"fleet tooling: {'on' if fleet else 'off'}")
    try:
        answer = input("Add a platform or fleet tooling? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            return [], False
        added: list[str] = []
        if offered_platforms(platforms):
            print("\nWhich platform(s) should be added? (empty for none)\n")
            added = pick_platforms(platforms, allow_none=True)
        add_fleet = False
        if not fleet:
            raw = input("\nAlso add fleet tooling (.anchor/scripts/, .anchor/mcp/)? [y/N] ")
            add_fleet = raw.strip().lower() in ("y", "yes")
        print()
        return added, add_fleet
    except EOFError:
        print()
        return [], False
    except KeyboardInterrupt:
        print()
        print("not updated; nothing was written.")
        raise SystemExit(130) from None


def _new_platform_keys(present: list[str], wanted: list[str] | tuple[str, ...]) -> list[str]:
    """``wanted`` minus what is already ``present``, validated, in order."""
    have = {k.strip().lower() for k in present}
    out: list[str] = []
    for raw in wanted:
        key = raw.strip().lower()
        if key and key not in have and key not in out:
            out.append(key)
    resolve_selection(out)  # unknown platform / local model → SystemExit
    return out


def upgrade_project(
    project_dir: Path,
    *,
    yes: bool = False,
    force: bool = False,
    dry_run: bool = False,
    add_new: bool = True,
    add_platforms: list[str] | tuple[str, ...] = (),
    add_fleet: bool = False,
    ask_settings: bool = False,
) -> None:
    """Bring a scaffolded project toward current Anchor scaffold patterns.

    - Layout: ``anchor/`` doctrine dests → ``.anchor/``
    - Content: take upstream for clean ``upstream_updated`` / restore ``missing``
    - Locally modified: keep unless ``force``
    - Optionally add newly introduced scaffold files for recorded platforms
    - Settings: add platforms / fleet tooling (``add_platforms``, ``add_fleet``,
      or, with ``ask_settings`` on a terminal without ``yes``/``dry_run``, by
      asking); recorded in the manifest only when the plan is applied
    - Refresh manifest hashes / anchor_commit
    """
    mpath = find_manifest_path(project_dir)
    if mpath is None:
        raise SystemExit(
            f"No {MANIFEST_NAME} in '{project_dir}' — nothing to upgrade "
            "(scaffold with `anchor <dir>` first)."
        )
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    platforms = list(manifest.get("platforms") or [])
    fleet = bool(manifest.get("fleet"))
    new_keys = _new_platform_keys(platforms, add_platforms)
    enable_fleet = add_fleet and not fleet
    _print_scaffold_banner(project_dir, manifest)
    _notes_var_layout(project_dir)

    if ask_settings and not (yes or dry_run) and _interactive():
        asked_keys, asked_fleet = _ask_settings(platforms, fleet)
        new_keys = _new_platform_keys(platforms, [*new_keys, *asked_keys])
        enable_fleet = enable_fleet or (asked_fleet and not fleet)
    settings_changed = bool(new_keys) or enable_fleet
    if settings_changed:
        before = {str(d.relative_to(project_dir)).replace("\\", "/")
                  for _s, d in plan_copy(project_dir, platforms, fleet)}
        manifest = {**manifest, "platforms": platforms + new_keys,
                    "fleet": fleet or enable_fleet}

    moves = detect_layout_moves(project_dir, manifest)
    statuses = classify_project(project_dir, manifest)
    existing: list[str] = []
    news = (classify_new_scaffold_files(project_dir, manifest, existing=existing)
            if add_new or settings_changed else [])
    if settings_changed:
        # Only the files the new settings bring are reported; a file the current
        # selection already skips is not news.
        skipped = sorted(r for r in existing if r not in before)
        if not add_new:
            news = [s for s in news if s.dest_rel not in before]
    else:
        skipped = []

    actionable_content = [
        s for s in statuses
        if s.state in {"upstream_updated", "missing"}
        or (s.state == "locally_modified" and force)
    ]
    # source_missing: never auto-delete project files
    skip_local = [s for s in statuses if s.state == "locally_modified" and not force]

    print("## Upgrade plan\n")
    if settings_changed:
        print("Settings:")
        for key in new_keys:
            print(f"  ADD     platform {key}")
        if enable_fleet:
            print("  ENABLE  fleet tooling")
    if moves:
        print("Layout:")
        for m in moves:
            print(f"  MOVE  {m.old_rel}  →  {m.new_rel}")
    if actionable_content:
        print("Content:")
        for s in actionable_content:
            action = {
                "upstream_updated": "TAKE upstream",
                "missing": "RESTORE from upstream",
                "locally_modified": "TAKE upstream (--force)",
            }.get(s.state, s.state)
            print(f"  {action:24}  {s.dest_rel}")
    if news:
        print("Add new scaffold files:")
        for s in news:
            print(f"  ADD   {s.dest_rel}")
    if skip_local:
        print("Keep (locally modified; pass --force to overwrite):")
        for s in skip_local:
            print(f"  KEEP  {s.dest_rel}")
    if skipped:
        print("Skip (exists, not managed by Anchor):")
        for rel in skipped:
            print(f"  SKIP  {rel}")
        print("  (yours is kept; move it aside and re-run to take Anchor's copy)")
    unchanged = sum(1 for s in statuses if s.state == "unchanged")
    print(f"\nUnchanged managed files: {unchanged}")

    if not moves and not actionable_content and not news and not settings_changed:
        print("\nNothing to do — project matches current scaffold for managed files.")
        # Still ensure var/ and (for Aider projects) the local-file ignore rules:
        # both are .gitignore state, not managed files, so a project can be
        # "unchanged" above and still be missing them.
        if not dry_run:
            ensure_project_var(project_dir)
            _upgrade_aider_gitignore(project_dir, manifest)
        return

    if dry_run:
        print("\n(dry run — nothing written)")
        return

    if not _confirm_upgrade(yes=yes, dry_run=False):
        raise SystemExit("Aborted — nothing written.")

    files_map: dict[str, dict] = dict(manifest.get("files") or {})
    applied: list[str] = []

    # 1) Layout moves
    for m in moves:
        old_p = project_dir / m.old_rel
        new_p = project_dir / m.new_rel
        if new_p.exists() and old_p.exists():
            print(f"  skip MOVE {m.old_rel}: both old and new exist — resolve manually")
            continue
        if old_p.exists():
            new_p.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old_p), str(new_p))
            print(f"  moved {m.old_rel} → {m.new_rel}")
            applied.append(f"move:{m.new_rel}")
        if m.old_rel in files_map:
            files_map[m.new_rel] = files_map.pop(m.old_rel)
            # keep src as-is (still anchor/… in the source tree)

    # Re-classify after moves
    manifest["files"] = files_map
    statuses = classify_project(project_dir, manifest)
    if add_new:
        news = classify_new_scaffold_files(project_dir, manifest)
    elif settings_changed:
        news = [s for s in classify_new_scaffold_files(project_dir, manifest)
                if s.dest_rel not in before]
    else:
        news = []

    def write_upstream(st: FileStatus) -> None:
        if st.upstream_text is None:
            print(f"  skip {st.dest_rel}: no upstream text")
            return
        dest = project_dir / st.dest_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(st.upstream_text, encoding="utf-8")
        files_map[st.dest_rel] = {
            "src": st.src_rel,
            "hash": _sha256_text(st.upstream_text),
        }
        applied.append(st.dest_rel)
        print(f"  wrote {st.dest_rel}")

    for st in statuses:
        if st.state == "upstream_updated":
            write_upstream(st)
        elif st.state == "missing":
            write_upstream(st)
        elif st.state == "locally_modified" and force:
            write_upstream(st)

    for st in news:
        write_upstream(st)

    ensure_project_var(project_dir)
    _upgrade_aider_gitignore(project_dir, manifest)

    manifest["files"] = files_map
    manifest["anchor_commit"] = _repo_commit()
    manifest["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    # Prefer writing to existing manifest path
    out_path = mpath
    out_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"\nUpdated manifest: {out_path.relative_to(project_dir)}")
    print(f"Applied {len(applied)} change(s). Done.")


def main(argv: list[str] | None = None) -> None:
    """``anchor <verb> …`` runs the plan workflow; ``anchor init`` scaffolds."""
    import anchor_cli

    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in _HELP_WORDS:
        _print_help()
        return
    if argv and argv[0] in _VERSION_WORDS:
        print(f"anchor {anchor_version()}")
        return
    if argv and argv[0] == "init":
        # Scaffolder selector, not an ops verb — init creates `.plans/`.
        scaffold_main(argv[1:])
        return
    argv = anchor_cli.rewrite_watch_argv(argv)
    if anchor_cli.is_verb_invocation(argv):
        try:
            import anchor_client

            anchor_client.load_dotenv()
        except ImportError:
            pass
        raise SystemExit(anchor_cli.main(argv))
    if not argv:
        _bare_anchor()
        return
    _refuse_near_verb(argv)
    _refuse_bare_scaffold_inside_plans_tree(argv)
    scaffold_main(argv)


_HELP_WORDS = ("help", "-h", "--help")
_VERSION_WORDS = ("version", "--version", "-V")
_VERSION_RE = re.compile(r'^version\s*=\s*"([^"]+)"', re.M)
_CHANGELOG_RELEASE_RE = re.compile(r"^## \[(\d[^\]]*)\]", re.M)


def anchor_version() -> str:
    """This checkout's version: ``pyproject.toml``, else the newest CHANGELOG release."""
    for rel, pattern in (("pyproject.toml", _VERSION_RE), ("CHANGELOG.md", _CHANGELOG_RELEASE_RE)):
        try:
            m = pattern.search((REPO_ROOT / rel).read_text(encoding="utf-8"))
        except OSError:
            continue
        if m:
            return m.group(1)
    return "unknown"


def _print_help() -> None:
    import anchor_cli

    anchor_cli.build_parser().print_help()
    print("\nScaffold a project: anchor <project-dir> [flags]   (anchor init --help for flags)")


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _near_verb(word: str) -> str | None:
    """The verb a bare, missing word is a likely typo of (edit distance ≤ 2)."""
    import anchor_ops

    if not word or word.startswith((".", "-", "~")) or "/" in word or os.sep in word:
        return None
    if Path(word).exists():
        return None
    best = min((*anchor_ops.VERBS, "init", "help", "version"),
               key=lambda v: _edit_distance(word.lower(), v))
    return best if _edit_distance(word.lower(), best) <= 2 else None


def _refuse_near_verb(argv: list[str]) -> None:
    """``anchor plan`` / ``anchor reveiw`` is a typo, not a project to scaffold."""
    verb = _near_verb(argv[0])
    if verb is None:
        return
    print(f"did you mean `anchor {verb}`? To scaffold a new directory named "
          f"{argv[0]!r}, run `anchor ./{argv[0]}`.", file=sys.stderr)
    raise SystemExit(2)


def _git_toplevel(path: Path) -> Path | None:
    """Root of the git working tree containing ``path``, or None outside git."""
    try:
        r = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = r.stdout.strip()
    return Path(out).resolve() if r.returncode == 0 and out else None


def anchor_project_root(start: Path) -> Path | None:
    """Nearest ancestor of ``start`` set up for Anchor: a ``.plans/`` tree or a manifest.

    Both markers are checked at every level, so the deeper one wins. Inside a
    git repository the search stops at the repository root: a marker above it
    belongs to another project. When git cannot name the root (not installed,
    timed out, run inside ``.git/``) the search is not bounded by it. A marker
    in ``$HOME`` counts only when ``start`` is ``$HOME`` itself, so a stray
    ``~/.plans/`` or manifest does not claim every folder below it. A linked
    worktree whose ``.plans/`` is empty, or missing, binds to its primary
    checkout when the primary's ``.plans/`` holds plans; a primary with only an
    untracked manifest is not found from such a worktree.
    """
    import plan_store

    try:
        cur = start.expanduser().resolve()
    except OSError:
        return None
    try:
        home = Path.home().resolve()
    except (OSError, RuntimeError):
        home = None
    below_home = home is not None and cur != home
    top = _git_toplevel(cur)
    primary = (
        plan_store.linked_worktree_primary_with_plans(top) if top is not None else None
    )
    for candidate in (cur, *cur.parents):
        if below_home and candidate == home:
            break
        if find_manifest_path(candidate) is not None:
            return candidate
        plans = candidate / plan_store.PLANS_DIRNAME
        if plan_store.looks_like_plans_tree(plans):
            if not plan_store.plans_tree_has_plan_files(plans):
                return primary or candidate
            return candidate
        if candidate == top:
            break
    return primary


def _inside_current_repo(cwd: Path, root: Path) -> bool:
    """False when ``root`` lies outside the git repository ``cwd`` is in.

    From a linked worktree, :func:`anchor_project_root` can name the primary
    checkout; bare ``anchor`` then only prints the upgrade command rather than
    offering to rewrite a checkout the user is not standing in.
    """
    top = _git_toplevel(cwd)
    if top is None:
        return True
    try:
        root.resolve().relative_to(top)
    except (OSError, ValueError):
        return False
    return True


def _own_folder_below(cwd: Path, root: Path) -> bool:
    """True when ``cwd`` is a folder below project ``root`` and outside any git repository.

    Outside git there is no repository boundary to say where a project ends, so a
    folder under a parent project (``~/work/<parent>/<new-project>``) is taken as
    its own project: bare ``anchor`` names the parent and offers to set the folder
    up, whatever it holds. Inside a git repository a folder is just a subfolder
    (a separate repository is already bounded by :func:`anchor_project_root`).
    The project's own ``.plans/`` tree is part of it, never a project of its own.
    Verbs such as ``anchor work`` still resolve to the parent.
    """
    try:
        here, top = cwd.resolve(), root.resolve()
        if here == top or ".plans" in here.relative_to(top).parts:
            return False
        return _git_toplevel(cwd) is None
    except (OSError, ValueError):
        return False


def _bare_anchor() -> None:
    """Empty ``anchor``: report an existing setup, or offer ``anchor init`` on a TTY."""
    cwd = Path.cwd()
    root = anchor_project_root(cwd)
    if root is not None and _own_folder_below(cwd, root):
        print(f"inside the Anchor project at {root}")
        root = None
    if root is not None:
        print(
            f"already set up for Anchor at {root} — next: "
            "`anchor work`, `anchor plans`, `anchor draft`"
        )
        drift = scaffold_drift(root)
        if not drift_pending(drift):
            return
        print(format_drift_summary(drift))
        if _interactive() and _inside_current_repo(cwd, root):
            offer_upgrade(root)
        else:
            print(f"run `{upgrade_hint(root)}` to update")
        return
    if not _interactive():
        _refuse_empty_argv()
    try:
        answer = input(
            f"{cwd} isn't set up for Anchor. Initialize it now? [y/N] "
        )
    except EOFError:
        answer = ""
        print()
    except KeyboardInterrupt:
        print()
        print("not initialized; run `anchor init` when ready.")
        raise SystemExit(130) from None
    if answer.strip().lower() in ("y", "yes"):
        scaffold_main([])
        return
    print("not initialized; run `anchor init` when ready.")


_SCAFFOLD_OK_WITHOUT_PATH = (
    "--upgrade", "--update", "--check", "--diff", "--list",
    "--set-orchestrator", "--set-review-batch", "--show-review-batch",
    "--show-model-priority",
)


def _refuse_bare_scaffold_inside_plans_tree(argv: list[str]) -> None:
    """Bare ``anchor`` in a tree that already has ``.plans/`` is a verb, not a scaffold."""
    if argv and not argv[0].startswith("-"):
        return
    if any(a.split("=", 1)[0] in _SCAFFOLD_OK_WITHOUT_PATH for a in argv):
        return
    import plan_store

    found = plan_store.discover_project_root(Path.cwd())
    if found is None or _own_folder_below(Path.cwd(), found):
        return
    print(
        f"this tree already has .plans/ at {found}; "
        "did you mean `anchor work` / `anchor plans`?",
        file=sys.stderr,
    )
    raise SystemExit(2)


def _refuse_empty_argv() -> None:
    """Non-interactive empty ``anchor`` outside a project never writes; name ``anchor init``."""
    print(
        "nothing to do: run `anchor init` to scaffold this directory.",
        file=sys.stderr,
    )
    raise SystemExit(2)


def scaffold_main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project_dir", nargs="?",
                    help="target project folder (default: cwd). "
                         "A directory named init: `anchor init ./init` or `anchor ./init`")
    ap.add_argument("--platform", help="comma-separated platform keys, e.g. claude,local:qwen3 "
                                        "(skips the interactive survey)")
    ap.add_argument("--fleet", action="store_true",
                    help="also copy orchestrator/fleet tooling; with --upgrade, turn it on "
                         "for an existing project")
    ap.add_argument("--add-platform", metavar="KEYS",
                    help="with --upgrade/--update: comma-separated platform keys to add, "
                         "e.g. claude or local:qwen3 (skips the settings question)")
    ap.add_argument("--framework", help="language/framework to optimize code conventions for (e.g. node, "
                                         "python, rust); skips detection and the prompt")
    ap.add_argument("--orchestrator",
                    help="preferred orchestrator token for this project (e.g. claude:opus, grok); "
                         f"written into {CONVENTIONS_REL} — lesser models recommend this for "
                         "planning/fleet work")
    ap.add_argument("--set-orchestrator", metavar="TOKEN",
                    help=f"update only the project's preferred orchestrator ({CONVENTIONS_REL} "
                         "+ manifest); does not re-scaffold. Example: claude:opus")
    ap.add_argument("--set-review-batch", metavar="on|off",
                    help=f"update only the project's `/review` batch-by-default setting "
                         f"({CONVENTIONS_REL} + manifest); does not re-scaffold")
    ap.add_argument("--show-review-batch", action="store_true",
                    help="print the effective `/review` batch-by-default setting and its source "
                         "(project convention → machine default → built-in) and exit")
    ap.add_argument("--show-model-priority", action="store_true",
                    help="print the saved model-priority lists (config.sh) and exit")
    ap.add_argument("--effort", metavar="LEVEL",
                    help="with --show-model-priority: only this reasoning-effort level")
    ap.add_argument("--list", action="store_true", help="print available platform keys and exit")
    ap.add_argument("--dry-run", action="store_true",
                    help="preview only (scaffold findings or upgrade plan); never write")
    ap.add_argument("-y", "--yes", action="store_true",
                    help="skip confirmation prompts and write (required when stdin is not a tty)")
    ap.add_argument("--force", action="store_true",
                    help="with --upgrade/--update: overwrite locally modified managed files")
    ap.add_argument("--check", action="store_true",
                    help="report drift vs current Anchor source (no writes)")
    ap.add_argument("--diff", action="store_true",
                    help="like --check plus unified diffs (no writes)")
    ap.add_argument("--upgrade", action="store_true",
                    help="upgrade an already-scaffolded project to current scaffold patterns "
                         "(layout + content + new managed files); confirm or pass --yes")
    ap.add_argument("--update", action="store_true",
                    help="alias for --upgrade")
    args = ap.parse_args(argv)

    if args.list:
        print_platform_list()
        return

    if args.effort is not None and not args.show_model_priority:
        ap.error("--effort needs --show-model-priority")
    if args.show_model_priority:
        print(format_model_priority(args.effort))
        return

    project_dir = resolve_project_dir(args.project_dir)

    if args.set_orchestrator is not None:
        set_project_orchestrator(project_dir, args.set_orchestrator)
        return

    if args.set_review_batch is not None:
        set_project_review_batch(project_dir, args.set_review_batch)
        return

    if args.show_review_batch:
        show_project_review_batch(project_dir)
        return

    mode_count = sum(bool(x) for x in (args.check, args.diff, args.upgrade, args.update))
    if mode_count > 1:
        raise SystemExit("Use only one of --check, --diff, --upgrade/--update.")
    if args.add_platform is not None and not (args.upgrade or args.update):
        ap.error("--add-platform needs --upgrade (or --update)")

    if args.check:
        check_project(project_dir)
        return
    if args.diff:
        diff_project(project_dir)
        return
    if args.upgrade or args.update:
        add_keys = [k for k in (args.add_platform or "").split(",") if k.strip()]
        upgrade_project(
            project_dir,
            yes=args.yes,
            force=args.force,
            dry_run=args.dry_run,
            add_new=True,
            add_platforms=add_keys,
            add_fleet=args.fleet,
            ask_settings=args.add_platform is None and not args.fleet,
        )
        return

    # Already scaffolded: on a terminal, offer the safe upgrade before anything
    # else (the platform survey included); a no refuses as the conflict check would.
    if (not args.dry_run and not args.yes and _interactive()
            and find_manifest_path(project_dir) is not None):
        drift = scaffold_drift(project_dir)
        if drift_pending(drift):
            print(f"'{project_dir}' is already set up for Anchor.")
            print(format_drift_summary(drift))
            if offer_upgrade(project_dir):
                return
            raise SystemExit(1)

    # A missing directory is created with the files, under the same confirmation:
    # a dry run or an unconfirmed run leaves nothing on disk.
    create_dir = not project_dir.exists()
    if create_dir:
        print(f"'{project_dir}' does not exist; it will be created with the files below.")
    elif not project_dir.is_dir():
        raise SystemExit(f"'{project_dir}' is not a directory.")

    if args.platform:
        platform_keys = [k for k in args.platform.split(",") if k.strip()]
        want_fleet = args.fleet
    else:
        defaults = load_defaults()
        if defaults is not None:
            platform_keys, want_fleet = defaults
            want_fleet = want_fleet or args.fleet
            print(f"No --platform given; using saved defaults from {DEFAULTS_FILE} "
                  f"(platform={','.join(platform_keys)}, fleet={want_fleet}). "
                  f"Run ./config.sh to change these, or pass --platform to override.\n")
        elif not sys.stdin.isatty():
            raise SystemExit("No --platform given, no saved defaults (run ./config.sh to set some), "
                              "and no interactive terminal available. Pass --platform explicitly (see --list).")
        else:
            platform_keys, want_fleet = survey()

    framework = resolve_framework(project_dir, args.framework, load_saved_language())
    model_priority = load_model_priority()
    preferred_orch = resolve_orchestrator(
        args.orchestrator, model_priority, load_orchestrator()
    )
    effort_priority = load_effort_priorities()
    conventions = plan_conventions(project_dir, framework, model_priority, preferred_orch,
                                   effort_priority)

    plan = plan_copy(project_dir, platform_keys, want_fleet)
    manifest_path = project_dir / MANIFEST_NAME
    conflicts = check_conflicts(plan)
    if conventions is not None and conventions[0].exists():
        conflicts.append(conventions[0])
    if manifest_path.exists():
        conflicts.append(manifest_path)

    if conflicts:
        print(f"\nRefusing to overwrite {len(conflicts)} existing file(s) in "
              f"'{project_dir}':\n", file=sys.stderr)
        for c in conflicts:
            print(f"  {c}", file=sys.stderr)
        print("\nResolve these (move, rename, or remove) and re-run. Nothing was written.",
              file=sys.stderr)
        if find_manifest_path(project_dir) is not None:
            print(f"This project is already set up for Anchor: `{upgrade_hint(project_dir)}` "
                  "updates it to the current scaffold (`--check` previews).",
                  file=sys.stderr)
        raise SystemExit(1)

    print(format_scaffold_findings(
        project_dir,
        platform_keys,
        want_fleet,
        framework,
        model_priority,
        preferred_orch,
        plan,
        conventions,
        effort_priority,
    ), end="")

    if args.dry_run:
        print(f"(dry run — nothing written{'; would create ' + str(project_dir) if create_dir else ''})")
        return

    if not confirm_scaffold_write(yes=args.yes):
        raise SystemExit("Aborted — nothing written.")

    if create_dir:
        print(f"Creating '{project_dir}'.")
        project_dir.mkdir(parents=True, exist_ok=True)
    print(f"\nWriting into '{project_dir}':")
    apply_copy(plan)
    for _, dest in plan:
        print(f"  {dest.relative_to(project_dir)}")
    if conventions is not None:
        dest, content = conventions
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content)
        print(f"  {dest.relative_to(project_dir)} (generated)")
    var_info = ensure_project_var(project_dir)
    print(f"  {VAR_DIR_NAME}/ (local state; gitignored via root .gitignore "
          f"[{var_info['gitignore']}])")
    if "aider" in platform_keys:
        aider_gi = ensure_aider_local_gitignored(project_dir)
        print(f"  .gitignore: Aider machine-local config + session artifacts [{aider_gi}]")
    manifest = build_manifest(project_dir, plan, conventions, platform_keys, want_fleet,
                              framework, model_priority, preferred_orch,
                              effort_priority)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"  {MANIFEST_NAME} (generated)")
    print("\nDone.")


if __name__ == "__main__":
    main()
