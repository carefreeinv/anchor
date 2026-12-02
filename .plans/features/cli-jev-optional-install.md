# Plan: Optional Jev CLI install for typed judgments

- **Value:** medium
- **Priority:** P2
- **Slug:** cli-jev-optional-install
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Release:** cli-follow-on

## Likely touch points
- `scripts/install-deps.sh` (new) — host-side optional tools (`jev`)
- `scripts/anchor_cli.py` — optional `deps` / `jev` status verb if that stays thin
- `scripts/anchor_ops.py` — status probe only (`shutil.which("jev")`, key present)
- `README.md`, `docs/docs/tooling/cli.md` — operator install + auth
- `tests/` — dry-run / missing-uv / missing-key fixtures
- `scripts/requirements.txt` — must **not** add jev as a Python dep

## Progress
- [ ] Step 1: Pick the Jev CLI and pin the install command
- [ ] Step 2: Write `scripts/install-deps.sh` (dry-run + install)
- [ ] Step 3: Optional `anchor deps` status (no silent install)
- [ ] Step 4: Docs + CHANGELOG
- [ ] Done when holds

## Goal
An operator can install the **Jev** typed-judgment CLI (`noul` / `choice` / `score`) as an **optional, recommended** host tool via a repo script. Jev is **never required** to run Anchor. Docs and the installer **encourage considering it** because typed judgments (`noul` / `choice` / `score`) replace chat completions for small closed decisions and cut token spend. No required Python dependency.

## Context read
- TypeSafe **Jev** (System One): three primitives only — **noul** (P(true) ∈ [0,1]), **choice** (closed option set + confidence), **score** (ordered 2–10 levels, probability-weighted float). Unofficial CLIs: [`tumf/jev-cli`](https://github.com/tumf/jev-cli) (`uv tool install jev-cli`, command `jev`), [`y0usaf/typesafe-cli`](https://github.com/y0usaf/typesafe-cli), [`mattn/go-jev`](https://github.com/mattn/go-jev). Auth: `TYPESAFE_API_KEY` and/or `jev auth set`.
- This host (2026-11-03): `jev: command not found`. Repo grep: no product use of Jev.
- `cli-lightweight-decision-budget` — harness **default path = zero generated tokens**, no inference runtime in `requirements.txt`. Jev is a **network typed-decision API**, so it must stay **opt-in** and **out of the required dep budget**.
- Existing install surfaces: `/install-anchor` (PATH symlink for `bin/anchor` only), `pip install -e .`, `scripts/requirements.txt` (stdlib-first Python). No general `install-deps` script today.
- Companion drafts: `cli-jev-typed-judgments` (calls `jev`); `cli-harness-free-work-review` (model-driven `anchor work --run` / `anchor review --delegate` — Jev is not that path).

## Depends on (detail)
- none — install can land before any caller. Soft coord: `cli-lightweight-decision-budget` (do not add Jev to the measured required-dep count); `cli-jev-typed-judgments` (consumes this).

## Constraints
- Jev is **optional and unenforced.** Missing `jev` or missing `TYPESAFE_API_KEY` is a clean skip/status, never a hard fail of `anchor work --list` / `--help`, CI, or `/work`.
- **Encourage, do not require.** README, CLI docs, and `install-deps.sh` / `anchor deps` copy should say Jev is worth considering for cheaper typed decisions vs chat tokens. One short “consider Jev” blurb is enough; no nag loop, no install gate, no default auto-install.
- Do **not** add `jev-cli` to `scripts/requirements.txt` or `pyproject.toml` required deps.
- Do **not** vendor TypeSafe weights or an inference runtime into the Python process (keeps “the CLI itself contains no model”).
- Prefer **one** CLI binary on PATH named `jev`. Pin **tumf/jev-cli** unless execution-time probe shows it is unmaintained; record the pin (version or `uv tool install jev-cli==…`) in the script comments.
- Install is **explicit** (`./scripts/install-deps.sh` or `anchor deps --install` after confirm). No postinstall hook, no silent `uv tool install` from ordinary verbs.
- Network only when the operator asked to install or when a later plan opts into a judgment.
- Python 3.10+, POSIX first (same as `bin/anchor`); Windows: document manual `uv tool install` rather than blocking this plan on native-windows-support.

## Conventions
Python 3.10+ stdlib for any thin status probe; POSIX `sh` for the installer so it does not need the venv. Confirm-before-write like `/install-anchor`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Confirm the binary: `uv tool install jev-cli` → `jev` on PATH; document `TYPESAFE_API_KEY` / `jev auth set`; note unofficial status | notes in script header | `command -v jev` after a dry-run recipe on a machine with uv | mid |
| 2 | Add `scripts/install-deps.sh`: header copy that Jev is optional and worth considering for cheaper typed decisions; `--dry-run` prints commands; default install checks `uv`, installs jev-cli into user tools, prints next-step auth if key missing; idempotent if `jev` already present | `scripts/install-deps.sh` | dry-run writes nothing; second run is no-op; missing uv exits non-zero with install hint | mid |
| 3 | Optional thin `anchor deps` (status only by default): json `{jev: present|missing, key: set|missing}`. Human text **encourages considering Jev** when missing. `--install` delegates to the script after `answers.confirm` | `scripts/anchor_cli.py`, `scripts/anchor_ops.py`, tests | `anchor deps --json` never calls the network; `--install` without confirm does not write | mid |
| 4 | Operator docs: Jev is **optional**; **consider it** to spend typed judgments instead of chat tokens on small closed decisions; install command + env var; CHANGELOG. Do not describe unpromoted judgment plans as shipped product | `README.md`, `docs/docs/tooling/cli.md`, `CHANGELOG.md` | Docs say optional + token-spend reason; `check_docs_sync.py` 0 | small |

## Risks
- Unofficial CLI churn (tumf vs y0usaf vs mattn) → pin one; wrap behind `shutil.which("jev")` so a later swap is one script.
- Operators confuse Jev with the harness “zero tokens” contract → docs: default verbs still generate zero tokens; Jev is an explicit optional judgment backend.
- `uv` not installed → script says how to get uv; do not bundle uv.
- API key in shell history → prefer env / `jev auth set`; never echo the key.

## Escalation triggers
- tumf/jev-cli install path broken at execution time → try y0usaf/typesafe-cli if its binary is also `jev`; otherwise stop and ask.
- TypeSafe requires a paid key with no free path → keep install optional; do not block the rest of the CLI.

## Done when
- `scripts/install-deps.sh --dry-run` prints the jev install command and writes nothing.
- Running the script with `uv` present leaves `jev` on PATH (or reports it already is).
- `anchor --help` / `anchor work --list` succeed with jev absent.
- Required Python dependency count does not include jev.
- Docs name the optional install and `TYPESAFE_API_KEY`, and **encourage considering Jev** as a way to cut chat-token spend on typed decisions.
- Nothing in CI, tests, or default verbs fails because Jev is absent.
- `python3 -m pytest -q` for new tests green.
