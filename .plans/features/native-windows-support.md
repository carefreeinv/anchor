# Plan: Native Windows operating-environment support

- **Value:** high
- **Priority:** P2
- **Slug:** native-windows-support
- **Preferred models:** reasoner, mid
- **Assignee:** ai
- **Depends on:** none
- **Release:** platform-expansion

## Progress

- [ ] Step 1: Document support matrix + bash-host precondition
- [ ] Step 2: Shared Windows/env helpers (config dir, bash discovery, python launcher)
- [ ] Step 3: Shell entrypoints (`bin/anchor`, `config.sh`) + Windows shims
- [ ] Step 4: Python path/config fixes across fleet scripts
- [ ] Step 5: `/install-anchor` + platform skill wording for native Windows
- [ ] Step 6: `fleet_watch` non-systemd scheduler path (Task Scheduler / documented cron-in-bash)
- [ ] Step 7: CI `windows-latest` job (bash host + pytest + ruff)
- [ ] Step 8: Docs mirror + CHANGELOG + smoke checklist
- [ ] Done when holds

## Goal

An operator on **native Windows** (not only WSL) can install Anchor, run the
scaffolder and core fleet scripts, and complete `/config` → `anchor <project>` →
`/work`-class workflows, with a **documented optional dependency** on a
bash-capable host app (Git for Windows / Git Bash, MSYS2, or equivalent) for the
few shell entrypoints — without requiring WSL or a pure-PowerShell rewrite of the
doctrine stack.

## Context read

- `README.md` — quick start assumes `./config.sh`, `bin/anchor` symlink, Unix PATH
- `bin/anchor` — bash wrapper → `python3 scripts/anchor.py`
- `config.sh` — bash; writes `~/.config/anchor/defaults` (`$HOME`, XDG-style)
- `scripts/anchor.py` — `DEFAULTS_FILE = Path.home() / ".config" / "anchor" / "defaults"`
  (overridable via `ANCHOR_CONFIG_DIR`); Python 3.10+, mostly `pathlib`
- `scripts/fleet_watch.py` — `--install-user` / `--emit systemd` →
  `~/.config/systemd/user` (Linux-only); `--emit cron` exists as a portable-ish path
- `scripts/fit_device.py` — already probes **WSL → Windows host** for local models;
  `platform.system() == "Windows"` is a first-class system label but not a full
  native-Windows product path
- `scripts/worktree_for_agent.py`, `work_once.py`, `merge_feature.py`, git helpers —
  `subprocess` argv lists (good); no intentional Windows matrix
- `.grok/skills/install-anchor/SKILL.md` — **Unix-first**; “Native Windows without
  WSL: report unsupported and stop”
- `.github/workflows/ci.yml` — `ubuntu-latest` only (python + shellcheck + docs-sync)
- `.plans/features/docs-skill.local.md` — explicitly defers “Windows native
  (non-WSL) beyond best-effort URL print”
- Soft thematic overlap (not hard deps): `local-models-config` / `fit_device`
  Windows-host placement; `fleet-watch` skill; `dot-anchor-layout-and-release-skills`
  (path layout, not OS)

## Dependencies (how to fill)

Inventoried 2026-08-04 across drafts/features/bugs/review-needed/completed:

- No existing plan owns **native Windows** product support (WSL-adjacent local-model
  guidance only).
- Do **not** depend on `docs-skill` (its Windows note is a deferral, not a
  prerequisite).
- Do **not** block on `work-handoff-and-scoped-merge` / scope-gate bugs — git
  subprocess patterns are already portable enough to land independently.

## Problem

Anchor’s doctrine and most Python tooling are OS-agnostic, but the **operator
surface is Unix-shaped**:

| Surface | Today | Breaks on native Windows when… |
|---------|--------|--------------------------------|
| `bin/anchor` / `config.sh` | bash + `python3` | No bash on PATH; `python3` vs `py`/`python` |
| `/install-anchor` | symlink into `~/.local/bin` | Symlinks need elevation; skill refuses non-WSL |
| Config defaults | `~/.config/anchor` | Operators expect `%APPDATA%\anchor` or documented override |
| Fleet timers | systemd user units | No systemd; Task Scheduler / manual loop undocumented |
| CI | Ubuntu only | Windows regressions land silently |
| Docs / skills | WSL called out; native Windows “unsupported” | Operators stop at the first refuse line |

WSL remains a **supported** way to run Anchor on a Windows machine; this plan adds
**native** (Win32 Python + optional bash host) as a peer path, not a replacement
for WSL.

## Design (chosen)

### Support tiers

| Tier | Definition | Bar for this plan |
|------|------------|-------------------|
| **A — Core native** | Python 3.10+ on Windows; Git for Windows (or other bash) available for shell scripts | **In scope** — must work |
| **B — WSL** | Existing path; Anchor inside Linux guest | **Keep working**; do not regress |
| **C — Pure PowerShell-only** | No bash at all | **Out of scope** — clear refuse + “install Git for Windows or use WSL” |

### Conditional bash host (allowed dependency)

Document and detect, in order:

1. `bash` on `PATH` (Git Bash often installs as `C:\Program Files\Git\bin\bash.exe`)
2. Well-known Git for Windows locations if not on PATH
3. MSYS2 `usr\bin\bash.exe` if present

If none found when a **shell entrypoint** is required: print install links
([Git for Windows](https://git-scm.com/download/win) primary; MSYS2 optional) and
exit non-zero. **Python-only** entry (`python scripts/anchor.py …`,
`python -m` / console script from `pip install -e .`) must still work without bash.

### Config directory

- Honor `ANCHOR_CONFIG_DIR` on all platforms (already).
- Default on Windows: `%APPDATA%\anchor` (i.e. `Path(os.environ["APPDATA"]) / "anchor"`)
  when `APPDATA` is set; else fall back to `Path.home() / ".config" / "anchor"`.
- `config.sh` under bash: map to the same directory (via a small shared rule
  documented in both places, or have bash call a one-liner Python printer for the
  path to avoid drift).

### CLI registration on Windows

Prefer **no-admin** install:

1. `pip install -e .` / `pipx` → `anchor.exe` console script (already defined in
   `pyproject.toml`) — primary native path.
2. Optional: `bin/anchor.cmd` (or `anchor.ps1`) that invokes `py -3` / `python`
   on `scripts\anchor.py` for checkout-local use without pip.
3. `/install-anchor`: detect Windows; offer (a) pip/pipx instructions, (b) copy/link
   of `.cmd` shim into a user PATH dir (`%USERPROFILE%\bin` or similar), never claim
   Unix symlink semantics work without Developer Mode / elevation.

### Fleet watch

- **Do not** fake systemd on Windows.
- On `platform.system() == "Windows"`: `--install-user` refuses with a clear message;
  `--emit` supports **`task-scheduler`** XML or documented PowerShell
  `Register-ScheduledTask` snippet, **and** keep `--emit cron` for Git Bash users
  who run cron-like tools.
- `--once` / `--list` / `--status` remain the primary Windows-friendly loops
  (operator or external scheduler).

### Paths and subprocesses

- Keep argv-list `subprocess` (no `shell=True` for git/python).
- Normalize comparisons with `Path.resolve()`; avoid hard-coded `/tmp` in product
  code (CI install-check already uses `/tmp` on Ubuntu only).
- Line endings: keep `.gitattributes` policy if missing for `*.sh` / `*.py` so
  shell scripts stay LF under Git for Windows (`core.autocrlf` safe).

## Constraints

- Python 3.10+, stdlib-first in `scripts/`; ruff clean
- **No** requirement to rewrite all bash into PowerShell
- **No** requirement that systemd features work on Windows
- Conditional bash dependency is **explicit** in README, install skill, and refuse
  messages — never a silent assumption
- Do not break Linux/macOS/WSL defaults or CI on Ubuntu
- Docs describe **shipped** support only after code lands (no plan-as-roadmap in
  public docs)
- Security: never `shell=True` with unsanitized paths; quote carefully in `.cmd` shims

## Conventions

Pathlib + small pure helpers; platform branches isolated in one module (e.g.
`scripts/anchor_platform.py` or functions on `anchor.py`) so callers do not scatter
`sys.platform` checks. SOLID: detection pure, I/O thin.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write the support matrix (tiers A/B/C), bash-host detection order, and operator install recipe as an internal checklist the later steps implement; add `docs/docs/…` page only when behavior ships (step 8) | plan record; optional draft snippet under `docs/` deferred to step 8 | Matrix reviewed; no public “coming soon” without code | small |
| 2 | Add shared helpers: `default_config_dir()`, `find_bash()`, `python_executable()` (`python3` → `py -3` → `python`); unit tests with monkeypatched `PATH` / env | new `scripts/anchor_platform.py` (or equivalent), `tests/test_anchor_platform.py` | tests for Linux defaults unchanged; Windows APPDATA; bash found/missing | mid |
| 3 | Wire `anchor.py` + `config.sh` to shared config dir; add `bin/anchor.cmd` (and keep `bin/anchor` bash); ensure `bin/anchor` still works under Git Bash | `scripts/anchor.py`, `config.sh`, `bin/anchor`, `bin/anchor.cmd` | Under Git Bash: `./config.sh --show`, `./bin/anchor --list`; under cmd: `bin\anchor.cmd --list` | mid |
| 4 | Audit fleet scripts for Unix-only assumptions (`/tmp`, hardcoded `python3`, chmod-only flows); fix with helpers; leave intentional Linux-only features behind clear `platform` guards | `scripts/*.py` as needed | `pytest -q` on Linux; no new bare `/tmp` in library code | reasoner |
| 5 | Update `/install-anchor` (Claude + Grok) for native Windows: pip/pipx primary, `.cmd` shim secondary, refuse pure PowerShell-only with bash install link | `.claude/commands` / `.grok/skills/install-anchor`, platforms if needed | Skill text has a Windows section; “unsupported” only for tier C | mid |
| 6 | `fleet_watch`: Windows detection on `--install-user`; emit Task Scheduler or documented scheduled-task recipe; preserve cron emit | `scripts/fleet_watch.py`, tests, fleet-watch skill one-liner | On Windows dry-run: install-user exits with message; emit produces usable artifact; Linux systemd path unchanged | mid |
| 7 | CI: add `windows-latest` job — setup Python, install deps, `ruff`, `pytest`; run shell entrypoints via `bash` from Git (runner includes Git); do not require shellcheck on Windows | `.github/workflows/ci.yml` | PR CI green on Ubuntu + Windows | mid |
| 8 | README quick-start Windows subsection; install-anchor docs; CHANGELOG; blog only if support is operator-visible enough to warrant it; `check_docs_sync` | `README.md`, `docs/docs/**`, `CHANGELOG.md` | Docs match shipped commands; Ubuntu CI docs-sync still green | small |

## Risks

- **“Works on my machine” Git Bash vs MSYS path quirks** → detect multiple well-known
  locations; document the primary (Git for Windows); test in CI’s Git bash.
- **Symlink culture vs Windows** → never make symlinks the only install path; pip
  console script is authoritative on Windows.
- **False claim of full parity** → fleet systemd, some hardware shell configs
  (`hardware/**/*.sh`) stay Unix; matrix must say so.
- **CRLF breaking `config.sh`** → `.gitattributes` for `*.sh` text eol=lf.
- **Scope creep into pure PowerShell port** → hard stop at tier C refuse message.
- **Local model server already prefers Windows host from WSL** → keep that advice;
  native Windows Anchor + host Ollama is a natural fit, not a second product.

## Escalation triggers

- Ambiguous whether Claude Code / Grok Build **agent hosts** on native Windows are
  in scope beyond PATH/CLI (those are vendor apps) → human; this plan covers
  **Anchor CLI + scripts + skills text**, not third-party IDE installers
- Task Scheduler security policy blocks user tasks in CI → document manual recipe
  only; do not fail Done when on automated scheduler registration
- Architectural desire to replace bash entirely → separate plan; do not expand this one

## Done when

- On native Windows with Python 3.10+ **and** Git Bash (or documented bash host):
  - `python scripts/anchor.py --list` (or `anchor --list` after pip install) works
  - `config.sh --show` / non-interactive config write lands defaults under the
    Windows config dir (or `ANCHOR_CONFIG_DIR`)
  - `bin/anchor` (bash) **or** `bin/anchor.cmd` scaffolds `--list` / help successfully
- Without bash: Python entry still works; shell entrypoints print a single clear
  install-bash message (not a stack trace)
- `/install-anchor` skill no longer says blanket “native Windows unsupported”; it
  describes tier A vs C
- `fleet_watch --install-user` on Windows does not write fake systemd units; emits
  or documents a Windows-appropriate schedule path
- CI runs pytest on `windows-latest` in addition to Ubuntu
- Linux/macOS/WSL behaviors and Ubuntu CI remain green
- README + CHANGELOG describe **shipped** Windows support only; no plan-file roadmap
  language in public docs

## Out of scope

- Pure PowerShell reimplementation of `config.sh` / all skills
- Windows service / systemd feature parity for multi-tier fleets
- Guaranteeing every `hardware/**` GPU serve script on Windows
- Rewriting MCP servers for named pipes (stdio MCP over current transport stays)
- Supporting Windows 7 / non–64-bit / Store-only Python without `py` launcher
  (document minimum: Windows 10+ with CPython 3.10+)

---

## Result

(mode: create — see footer after write)

## How to verify

```bash
ls -la .plans/drafts/native-windows-support.local.md
# After promote: /draft --promote native-windows-support  → features/
# Then /work native-windows-support
```

## Deferred / concerns

- Exact Task Scheduler XML vs “print Register-ScheduledTask recipe” can be decided
  at execution if CI cannot register tasks.
- Whether to vendor a minimal `scripts/config.py` that supersedes `config.sh` on all
  platforms long-term is a **follow-up** (would remove the bash dependency entirely);
  this plan deliberately keeps bash as a conditional dependency per operator ask.
- Claude Code / Grok on native Windows may still push operators toward WSL; skill
  text should not fight the vendor, only make Anchor itself honest.
