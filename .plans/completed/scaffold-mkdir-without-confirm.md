# Plan: anchor <unknown word> creates a directory with no prompt when stdin is not a tty

- **Value:** medium
- **Priority:** P2
- **Slug:** scaffold-mkdir-without-confirm
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Goal
A scaffold run that is not confirmed (non-tty without `--yes`, or `--dry-run`) creates nothing on disk. `anchor help` and `anchor --version` print help or the version instead of being read as a project path.

## Incident
- Date: 2026-11-27, from an agent shell (non-tty) inside `business-cozycarefreecastle/website`
- `anchor help` printed `Creating '<cwd>/help'.`, created an empty `help/` directory, then printed the scaffold findings and `Would write 100 file(s)`, and wrote nothing else. The directory had to be removed by hand
- Also reproduced with `--dry-run`: `anchor init ./website-tenant --framework node --dry-run` ended with `(dry run — nothing written)` but `website-tenant/` existed afterwards
- `anchor --version` printed `this tree already has .plans/ ...; did you mean anchor work / anchor plans?`, so there is no version flag
- Cause (verified by reading): `scripts/anchor.py` `scaffold_main`, the `if not project_dir.exists()` block (~line 1867). It prompts only when `sys.stdin.isatty()`. Otherwise it calls `project_dir.mkdir(parents=True)` right away, before the `--yes` / `--dry-run` gate that guards every other write
- `main()` sends any first word that is not in `anchor_ops.VERBS` to the scaffolder, so `help`, `version`, and typos of verbs (`anchor plan`, `anchor reveiw`) all become scaffold targets

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Move the missing-directory `mkdir` under the same confirmation as the file writes. `--dry-run`, or non-tty without `--yes`, reports `would create <dir>` and creates nothing | `scripts/anchor.py` | Test: non-tty `anchor ./newdir` without `--yes` leaves no `newdir` | mid |
| 2 | In `main()`: `help` / `-h` / `--help` as the first word prints the verb parser help plus one line about `anchor <project-dir>`. Add `--version` (from `pyproject.toml` or the latest CHANGELOG heading) | `scripts/anchor.py`, `scripts/anchor_cli.py` | Tests | mid |
| 3 | A bare word that does not exist as a directory and is within edit distance 2 of a verb (`plan`, `reveiw`, `wrok`) exits 2 with `did you mean anchor <verb>?` instead of scaffolding. `./plan` or a path containing `/` still scaffolds | `scripts/anchor.py` | Tests | mid |
| 4 | Tests and CHANGELOG | `tests/test_anchor.py`, `CHANGELOG.md` | `pytest -q` | small |

## Done when
- Non-tty `anchor help`, `anchor --version`, `anchor plan`, and `anchor ./x --dry-run` create no directory
- `anchor help` exits 0 with usage. `anchor --version` exits 0 with a version
- `pytest -q` passes

## Deferred
- `scripts/check_plans.py --help` treats `--help` as the project root (`no .plans/ directory under <cwd>/--help`). Same class of problem, separate script. Fold it in only if Step 2's help handling is shared

## Progress
- [x] Step 1: `scaffold_main` creates a missing target directory only after `confirm_scaffold_write` (with the files); `--dry-run` prints `would create <dir>`. The separate TTY "Create it?" prompt is gone — the one write confirmation covers it
- [x] Step 2: `anchor help` / `-h` / `--help` print the verb parser help plus a scaffold line (exit 0); `anchor --version` / `version` / `-V` print `anchor <version>` from `pyproject.toml` (fallback: newest CHANGELOG release)
- [x] Step 3: a bare word that is not an existing path and is within edit distance 2 of a verb (or `init`/`help`/`version`) exits 2 with `did you mean anchor <verb>?`; `./plan` still scaffolds
- [x] Step 4: tests in `tests/test_anchor.py` (10 fail against the old code), CHANGELOG, `anchor/cli.md` + `docs/docs/tooling/plan-verbs.md`
- [x] Done when holds — full gate green (2002 passed, ruff clean, docs in sync), smoke-tested `bin/anchor` non-tty; commit `0f07436` on `feature/scaffold-mkdir-without-confirm`

`## Deferred` (unchanged): `check_plans.py --help` — the help handling here is not shared with that script, so it stays separate.

## Handoff
handed to /review 2026-12-06
