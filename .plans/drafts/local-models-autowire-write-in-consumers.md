# Plan: `local_models_autowire.py --write` crashes in scaffolded projects

- **Priority:** P2
- **Slug:** local-models-autowire-write-in-consumers
- **Preferred models:** mid, coding-agent
- **Depends on:** none

## Likely touch points

- `scripts/anchor.py: conventions_path()`, `ensure_var_gitignored()` — helpers to move out (anchor.py is not shipped to consumers)
- `scripts/local_models_autowire.py: _ensure_project_var_gitignored()`, `write_conventions_note()` — lazy `import anchor as anchor_cli` (lines ~155, ~191)
- `scripts/anchor.py: FLEET_FILES` — ship the new shared module
- `tests/test_anchor.py: test_shipped_scripts_import_only_shipped_scripts` — remove the `local_models_autowire -> anchor` exception

## Goal

In a scaffolded project, `python3 .anchor/scripts/local_models_autowire.py --project <dir> --write`
(the step `.claude/commands/local-models.md` tells agents to run) works instead of
raising `ModuleNotFoundError: No module named 'anchor'`.

## Context read

- Found during `/review` of `fleet-scaffold-missing-fleet-metrics` (2026-12-04): its new
  import-closure test carries an explicit exception for `local_models_autowire -> anchor`,
  under that plan's escalation trigger ("needs helpers moved to a shared module → back to planner").
- Reproduced by the reviewing critic in a fresh `--fleet` scaffold: `_ensure_project_var_gitignored()` raises.
- `scripts/worktree_for_agent.py` also references one of these helpers — check before moving.

## Constraints

- `anchor.py` stays unshipped; behaviour of `anchor` CLI callers unchanged (re-export or update imports).
- Python 3.10+, no new third-party deps.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Drop the test exception so it fails | `tests/test_anchor.py` | test fails naming `local_models_autowire: {anchor}` | mid |
| 2 | Move `conventions_path` + `ensure_var_gitignored` into a small shipped module; update `anchor.py`, `local_models_autowire.py`, any other caller | `scripts/*.py` | `pytest -q` green | mid |
| 3 | Add the module to `FLEET_FILES` | `scripts/anchor.py` | import-closure test green | mid |
| 4 | Fresh `--fleet` scaffold: run `local_models_autowire.py --project . --write` | — | exit 0, conventions note + `var/` gitignore written | mid |
| 5 | CHANGELOG (Fixed) | `CHANGELOG.md` | — | mid |

## Escalation triggers

- The helpers pull in further unshipped `anchor.py` internals → stop and re-plan the module boundary.

## Done when

- [ ] Import-closure test has no `local_models_autowire -> anchor` exception and passes
- [ ] `--write` exits 0 in a fresh `--fleet` scaffold
- [ ] Full suite, ruff, docs-sync green; CHANGELOG records the fix
