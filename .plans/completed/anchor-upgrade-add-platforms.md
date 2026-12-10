# Plan: `anchor --upgrade` asks whether to add platforms or fleet tooling

- **Value:** medium
- **Priority:** P2
- **Slug:** anchor-upgrade-add-platforms
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** anchor-offer-update-when-initialized

## Likely touch points
- `scripts/anchor.py`: `survey`, `upgrade_project`, `classify_new_scaffold_files`, `_confirm_upgrade`, `scaffold_main` (the `--upgrade` branch and argparse), `resolve_selection`, `plan_copy`
- `tests/test_anchor.py` (upgrade tests near `test_classify_and_upgrade_yes_takes_upstream_not_local`; `_scaffold_env`, `_tty`, `_no_input` helpers)
- `docs/docs/tooling/cli.md` ("Check, diff, and upgrade" section)
- `CHANGELOG.md`

## Progress
- [x] Step 1: shared platform picker
- [x] Step 2: upgrade can add platforms and fleet
- [x] Step 3: interactive settings question in `--upgrade`
- [x] Step 4: `--add-platform` / `--fleet` flags for `--upgrade`
- [x] Step 5: docs + CHANGELOG
- [x] Done when holds

## Goal
On a terminal, `anchor --upgrade` (alias `--update`) shows the project's current
settings (platforms, fleet tooling) and asks whether to add to them before it
builds the upgrade plan. Example: a project set up for Grok Build only can add
Claude Code support, and the upgrade then adds `CLAUDE.md` and the
`.claude/commands/` files and records `claude` in the manifest. The same change is
available without a terminal through flags. Nothing is written without the
existing "Apply upgrade plan?" confirmation or `--yes`.

## Context read
- `scripts/anchor.py` `upgrade_project(project_dir, *, yes, force, dry_run, add_new)`:
  reads the manifest, prints a banner, computes `detect_layout_moves`,
  `classify_project` and `classify_new_scaffold_files`, prints `## Upgrade plan`
  (MOVE / TAKE / RESTORE / ADD / KEEP), returns early with "Nothing to do" when
  there are no moves, content changes or new files, otherwise asks
  `_confirm_upgrade` ("Apply upgrade plan? [y/N]", refuses without a TTY unless
  `--yes`), then writes files and rewrites the manifest (`files`,
  `anchor_commit`, `generated_at`). It never changes `platforms` or `fleet`.
- `classify_new_scaffold_files(project_dir, manifest)` builds
  `plan_copy(project_dir, manifest["platforms"], manifest["fleet"])` and returns
  every dest not in the manifest's `files`. A dest that already exists on disk is
  **skipped silently** ("user-owned / pre-existing — do not claim"), so adding
  Claude to a project with its own `CLAUDE.md` would quietly not add it.
- So adding a platform is mostly: extend `platforms` (or set `fleet`) on the
  manifest copy **before** `classify_new_scaffold_files`, and save it on apply.
- `survey()` asks for platform numbers (all of `PLATFORMS`), a local model
  sub-pick for `local`, then fleet y/N. It is only used by fresh scaffolds.
- `resolve_selection(keys)` validates keys and raises `SystemExit` for unknown
  platforms or local models.
- `scaffold_main`: `--platform` and `--fleet` exist for fresh scaffolds and are
  ignored by the `--upgrade` branch, which calls
  `upgrade_project(project_dir, yes, force, dry_run, add_new=True)`.
- `offer_upgrade` (bare `anchor` / `anchor init` on a drifted project) calls
  `upgrade_project(root, yes=True)`; that path must stay a plain safe upgrade.
- Manifest keys: `platforms` (e.g. `["nemotron", "grok", "claude", "local:qwen3"]`),
  `fleet`, `framework`, `model_priority`, `model_priority_by_effort`,
  `preferred_orchestrator`, `files`.
- Docs: `docs/docs/tooling/cli.md` "Check, diff, and upgrade" lists the
  `--upgrade` invocations; it has no `synced-from` mirror.

## Constraints
- **Add only.** This plan adds platforms and turns fleet tooling on. Removing a
  platform (deleting its files) and changing framework/model priority are out of
  scope; `--set-orchestrator` already covers the orchestrator.
- **The question is asked only on a terminal**, only for `--upgrade`/`--update`,
  and never with `--yes` or `--dry-run`. `offer_upgrade` (bare `anchor`) keeps
  calling the plain safe upgrade and never asks it.
- **Default is no change.** Empty reply or end-of-input keeps the settings;
  Ctrl-C exits 130 with nothing written.
- **The settings question comes before the "Nothing to do" check**, so a project
  whose scaffold is current can still add a platform.
- **Nothing is written before the existing apply confirmation.** Declining it
  writes neither files nor the manifest's new `platforms`/`fleet`.
- **Never overwrite a file the project already has.** A new platform's dest that
  exists but is not managed is shown in the plan as
  `SKIP  <path> (exists, not managed by Anchor)` and left alone.
- Unknown platform keys fail before anything is printed or written, with the same
  message `resolve_selection` gives today.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Move the platform-number pick (and the `local` model sub-pick) out of `survey()` into a helper that takes the keys to leave out and returns the chosen keys; `survey()` calls it with nothing left out, so its prompts and results are unchanged. Tests: `survey()` output unchanged for a sample input; the helper hides already-present platforms and keeps the `local:<model>` sub-pick. | `scripts/anchor.py`, `tests/test_anchor.py` | `python3 -m pytest -q tests/test_anchor.py -k "survey or platform"` | mid |
| 2 | `upgrade_project` gains `add_platforms: list[str]` and `add_fleet: bool` (default empty/False). Validate with `resolve_selection` first. Apply them to the manifest copy before `classify_new_scaffold_files`; print a `Settings:` block in the plan (`ADD platform claude`, `ENABLE fleet tooling`); print `SKIP <path> (exists, not managed by Anchor)` for new-platform dests already on disk; count a settings change as something to do; save `platforms`/`fleet` in the manifest only on apply. Tests: adding `claude` to a grok-only project adds the Claude files and records `claude`; `--dry-run` writes nothing; declining the confirm writes nothing; an existing unmanaged `CLAUDE.md` is listed as SKIP and unchanged; adding a platform already present is a no-op; an unknown key exits before any output. | `scripts/anchor.py`, `tests/test_anchor.py` | `python3 -m pytest -q tests/test_anchor.py -k upgrade` | mid |
| 3 | On a TTY, without `--yes`/`--dry-run`, `upgrade_project` first prints `platforms: <list> · fleet tooling: on/off` and asks `Add a platform or fleet tooling? [y/N]`. Yes → step 1's helper with present platforms left out (skip if none remain), then `Also add fleet tooling? [y/N]` when fleet is off; the answers feed step 2. Empty/EOF → no change; Ctrl-C → 130, nothing written. Not asked when called from `offer_upgrade`. Tests: TTY yes adds the platform; TTY no/EOF leaves settings; Ctrl-C exits 130 with nothing written; non-TTY, `--yes` and `--dry-run` never prompt; bare-`anchor` offer path never asks it; a current scaffold still gets the question. | `scripts/anchor.py`, `tests/test_anchor.py` | `python3 -m pytest -q tests/test_anchor.py -k "upgrade or bare_anchor"` | mid |
| 4 | Flags: `--add-platform KEYS` (comma-separated, same keys as `--platform`) and `--fleet`, accepted with `--upgrade`/`--update` and passed to step 2; `--add-platform` without `--upgrade` is a usage error. With either flag the step-3 question is skipped (the flags are the answer). Tests: `anchor --upgrade --add-platform claude --yes` works without a TTY; `--add-platform` alone errors; `--upgrade --fleet --dry-run` lists the fleet files and writes nothing. | `scripts/anchor.py`, `tests/test_anchor.py` | `python3 -m pytest -q tests/test_anchor.py -k "add_platform or fleet"` | mid |
| 5 | Docs: add the settings question and the two flags to the "Check, diff, and upgrade" section of `docs/docs/tooling/cli.md` (examples + one paragraph). Add a CHANGELOG `[Unreleased]` entry. | `docs/docs/tooling/cli.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py && (cd docs && npm run build)` | small |

## Risks
- Adding a platform can pull in files that also exist in a hand-written form
  (`CLAUDE.md`, `GROK.md`). The SKIP line makes that visible, but the project then
  has the platform recorded without Anchor's instructions file; the plan output
  should say so in one line so the user can merge by hand.
- `local` needs a model sub-key; adding `local` without one must fail the same
  way a fresh scaffold does.
- Adding `aider` triggers `_upgrade_aider_gitignore`, which keys off the manifest's
  platforms; it must see the updated list on apply.

## Done when
- [x] On a terminal, `anchor --upgrade` in a grok-only project offers to add
      platforms; choosing Claude and confirming adds the Claude files and records
      `claude` in `.anchor-manifest.json`.
- [x] Declining either question, end-of-input, Ctrl-C, `--dry-run`, or no
      terminal without `--yes` writes nothing.
- [x] `anchor --upgrade --add-platform claude --yes` does the same without a
      terminal; `--upgrade --fleet` turns fleet tooling on.
- [x] Files that already exist and are not managed are listed as SKIP and never
      overwritten.
- [x] Bare `anchor`'s update offer is unchanged.
- [x] Full gate green (ruff, pytest, harness budget, docs sync, shellcheck, docs
      build); docs and CHANGELOG describe the shipped behavior.

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: scripts/anchor.py
    symbol: survey
    action: modify
    why: "move the platform pick into a helper that can leave present platforms out"
    steps: [1]
  - id: C2
    path: scripts/anchor.py
    symbol: upgrade_project
    action: modify
    why: "add platforms/fleet to the plan, SKIP unmanaged files, save settings on apply, ask on a TTY"
    steps: [2, 3]
  - id: C3
    path: scripts/anchor.py
    symbol: classify_new_scaffold_files
    action: modify
    why: "report new-platform dests that exist unmanaged instead of skipping them silently"
    steps: [2]
  - id: C4
    path: scripts/anchor.py
    symbol: scaffold_main
    action: modify
    why: "--add-platform and --fleet with --upgrade/--update"
    steps: [4]
  - id: C5
    path: tests/test_anchor.py
    action: modify
    why: "picker, add-platform plan/apply/decline, TTY question branches, flags"
    steps: [1, 2, 3, 4]
  - id: C6
    path: docs/docs/tooling/cli.md
    action: modify
    why: "document the settings question and the new flags"
    steps: [5]
  - id: C7
    path: CHANGELOG.md
    action: modify
    why: "Unreleased entry"
    steps: [5]
```

## Handoff
handed to /review 2026-12-07 — feature/anchor-upgrade-add-platforms at 2464673, full gate green
approved by /review 2026-12-07 — dev fast-forwarded to 2464673

## Review notes
/review 2026-12-07 — Approve (critic ACCEPT). Low findings left open:
- `_new_platform_keys` compares whole keys only: `local: qwen3` or `grok:` counts as new and can be saved twice in the manifest (no file changes).
- Inside a project, `anchor --add-platform claude` without `--upgrade` hits the `.plans/` refusal ("did you mean `anchor work`") instead of "--add-platform needs --upgrade".
- `add_new=False` branches in `upgrade_project` have no caller; called directly, a settings-only change could still add a missing `.anchor/conventions.md`.
