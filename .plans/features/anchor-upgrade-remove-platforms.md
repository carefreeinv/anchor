# Plan: `anchor --upgrade` can remove a platform or fleet tooling

- **Value:** low
- **Priority:** P3
- **Slug:** anchor-upgrade-remove-platforms
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** anchor-upgrade-add-platforms

## Likely touch points
- `scripts/anchor.py`: `upgrade_project`, `plan_copy`, `resolve_selection`, `classify_project`, `scaffold_main` (argparse + `--upgrade` branch), `PLATFORMS`, `LOCAL_MODEL_FILES`, `_upgrade_aider_gitignore`
- `tests/test_anchor.py` (upgrade tests; `_scaffold_env`, `_tty`, `_no_input` helpers)
- `docs/docs/tooling/cli.md` ("Check, diff, and upgrade" section)
- `CHANGELOG.md`

## Progress
- [ ] Step 1: removal set
- [ ] Step 2: upgrade can remove platforms and fleet tooling
- [ ] Step 3: interactive removal choice in `--upgrade`
- [ ] Step 4: `--remove-platform` / `--no-fleet` flags
- [ ] Step 5: docs + CHANGELOG
- [ ] Done when holds

## Goal
`anchor --upgrade` can take a platform (or fleet tooling) out of a project as
well as add one: it deletes the files Anchor put there for that platform, but
only files nobody has edited, and records the new platform list in the manifest.
Example: a project set up for Grok Build and Claude Code that no longer uses Grok
drops `GROK.md` and `.grok/skills/*` and keeps everything shared.

## Context read
- `PLATFORMS[key]["files"]` lists each platform's `(src, dest)` pairs; `local`
  adds one file per model through `LOCAL_MODEL_FILES` (`local:<model>` keys), so
  removing `local:qwen3` alone must drop only `platforms/local-models/qwen3.md`
  and keep the `local` README while another `local:*` key remains.
- `plan_copy(project_dir, keys, want_fleet)` = core doctrine + `.plans/` tree +
  `resolve_selection(keys)` + fleet files, de-duplicated by dest.
- `classify_project(project_dir, manifest)` gives each managed file a state:
  `unchanged`, `locally_modified`, `upstream_updated`, `missing`,
  `source_missing`.
- `upgrade_project` prints a `## Upgrade plan` (MOVE / TAKE / RESTORE / ADD /
  KEEP), confirms with `_confirm_upgrade`, writes files and the manifest's
  `files`. The add-platforms plan this depends on adds a settings question, a
  `Settings:` block and saving `platforms`/`fleet` on apply.
- `_upgrade_aider_gitignore(project_dir, manifest)` maintains `.gitignore` lines
  for Aider projects from the manifest's platforms.

## Constraints
- **Delete only what Anchor owns and nobody changed.** A file is removed only
  when it is in the manifest's `files`, its dest is produced by the removed
  platform's selection and by **no** remaining selection (core, `.plans/`, other
  platforms, fleet when kept), and its state is `unchanged` or
  `upstream_updated` (the project still matches what Anchor wrote).
- **Edited files stay.** A `locally_modified` file is listed as
  `KEEP <path> (edited; no longer managed)` and dropped from the manifest's
  `files`; it is never deleted, `--force` included.
- `missing` files are just dropped from the manifest.
- **Never remove the last platform**, core doctrine or the `.plans/` tree.
- Empty directories left behind by deleted files (`.grok/skills/review/`) are
  removed; non-empty ones never.
- Same consent rules as the add-platforms plan: asked only on a terminal for
  `--upgrade`/`--update`, never with `--yes`/`--dry-run`; empty, EOF and Ctrl-C
  change nothing; nothing is written before the apply confirmation; bare
  `anchor`'s update offer never removes anything.
- Every deletion is listed in the plan before the confirmation as
  `DELETE <path>`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | A pure function that, given the manifest and the platform keys / fleet flag after the change, returns the dests to delete, to keep-and-unmanage, and to drop from the manifest, using `plan_copy` for the before and after selections and `classify_project` for states. Tests: removing `grok` from `grok,claude` deletes only Grok dests; shared dests stay; removing `local:qwen3` with `local:gemma3` remaining keeps the local README; removing fleet deletes only fleet dests; an edited file is kept-and-unmanaged; the last platform cannot be removed. | `scripts/anchor.py`, `tests/test_anchor.py` | `python3 -m pytest -q tests/test_anchor.py -k remov` | mid |
| 2 | `upgrade_project` gains `remove_platforms` and `remove_fleet`; validate keys (must be present in the manifest); print `REMOVE platform <key>` / `DISABLE fleet tooling` in the `Settings:` block and `DELETE` / `KEEP … (edited; no longer managed)` lines; on apply delete, prune empty directories, update `files`, `platforms`, `fleet`, and rerun `_upgrade_aider_gitignore`. Tests: apply removes the files and records the list; `--dry-run` and a declined confirm write nothing; removing and adding in one run works. | `scripts/anchor.py`, `tests/test_anchor.py` | `python3 -m pytest -q tests/test_anchor.py -k "upgrade and remov"` | mid |
| 3 | Extend the add-platforms settings question to `Add or remove a platform, or change fleet tooling? [y/N]`: after the add pick, list present platforms to remove (numbers, empty for none) and offer turning fleet off when on. Removal choices need a second `Delete the listed files? [y/N]` only if any file would be deleted. Tests: TTY remove path, decline paths, Ctrl-C 130, never prompted without a TTY / with `--yes` / `--dry-run` / from bare `anchor`. | `scripts/anchor.py`, `tests/test_anchor.py` | `python3 -m pytest -q tests/test_anchor.py -k "upgrade or bare_anchor"` | mid |
| 4 | Flags with `--upgrade`/`--update`: `--remove-platform KEYS` and `--no-fleet`; usage error without `--upgrade`, or when the same key is both added and removed. Tests for each. | `scripts/anchor.py`, `tests/test_anchor.py` | `python3 -m pytest -q tests/test_anchor.py -k "remove_platform or no_fleet"` | mid |
| 5 | Docs: removal in the "Check, diff, and upgrade" section of `docs/docs/tooling/cli.md` (flags, what is and is not deleted). CHANGELOG `[Unreleased]` entry. | `docs/docs/tooling/cli.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py && (cd docs && npm run build)` | small |

## Risks
- Deleting files is the one irreversible thing `--upgrade` would do. The
  safeguards are the state check, the listing before confirmation and the second
  question; tests must cover each refusal.
- A dest shared by two platforms only through a future `PLATFORMS` change would
  be deleted if the "no remaining selection produces it" check is skipped; step 1
  computes it from `plan_copy`, never from a hand-kept list.

## Done when
- [ ] `anchor --upgrade --remove-platform grok --yes` in a `grok,claude` project
      deletes the unedited Grok files only and records `claude` alone.
- [ ] Edited files are kept and unmanaged, never deleted; shared files stay; the
      last platform cannot be removed.
- [ ] On a terminal, the settings question offers removal and lists every
      deletion before asking; every decline path writes nothing.
- [ ] Bare `anchor`'s update offer never removes anything.
- [ ] Full gate green; docs and CHANGELOG describe the shipped behavior.

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: scripts/anchor.py
    symbol: upgrade_project
    action: modify
    why: "removal set in the plan, deletes on apply, settings question offers removal"
    steps: [1, 2, 3]
  - id: C2
    path: scripts/anchor.py
    symbol: scaffold_main
    action: modify
    why: "--remove-platform and --no-fleet with --upgrade/--update"
    steps: [4]
  - id: C3
    path: tests/test_anchor.py
    action: modify
    why: "removal set, apply/decline/dry-run, TTY branches, flags"
    steps: [1, 2, 3, 4]
  - id: C4
    path: docs/docs/tooling/cli.md
    action: modify
    why: "document removal"
    steps: [5]
  - id: C5
    path: CHANGELOG.md
    action: modify
    why: "Unreleased entry"
    steps: [5]
```
