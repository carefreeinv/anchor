# Plan: Fleet scaffold omits `fleet_metrics.py`, so `orchestrate.py` cannot import

- **Priority:** P1
- **Slug:** fleet-scaffold-missing-fleet-metrics
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Likely touch points
- `scripts/anchor.py: FLEET_FILES` — hand-maintained allowlist; `scripts/fleet_metrics.py` is missing
- `tests/test_anchor.py` — `test_every_script_a_scaffolded_skill_names_is_shipped_to_consumers()` checks only scripts named in skills, not imports between shipped scripts
- `scripts/orchestrate.py` — `from fleet_metrics import (...)`, a top-level import
- `scripts/anchor_client.py: _nvidia_build_fallback()` — imports `nvidia_build_probe`, also not shipped
- `scripts/local_models_autowire.py: _ensure_project_var_gitignored()`, `write_conventions_note()` — lazy `import anchor`, which is not shipped

## Progress
- [x] Step 1: Failing test for the import closure of shipped scripts
- [x] Step 2: Ship `fleet_metrics.py`
- [x] Step 3: Resolve the other unshipped imports the test reports
- [x] Step 4: Verify on a fresh scaffold and an upgrade
- [x] Done when holds

## Goal
Every script that a `--fleet` scaffold ships can import its local dependencies in the consumer project.

## Context read
Observed 2026-12-03 at `793b5f7` (0.5.0), while upgrading a consumer project scaffolded with `--fleet`:

- In the consumer, importing `.anchor/scripts/orchestrate.py` raised `ModuleNotFoundError: No module named 'fleet_metrics'`. The copy from before the upgrade had the same top-level import and no module beside it.
- `scripts/fleet_metrics.py` exists in this checkout and is absent from `FLEET_FILES`. `7ef47b5` ("Add claimed-vs-actual fleet metrics ledger and fitness report") is the earliest commit that `git log -S'from fleet_metrics'` reports for `orchestrate.py`.
- Copying `fleet_metrics.py` verbatim into the consumer's `.anchor/scripts/` fixed the import; `orchestrate.py --help` then ran. Its imports are all standard library.
- An AST pass over the Python files in `FLEET_FILES`, looking for imports of `scripts/*.py` modules that are not shipped, reported:

| Importer | Missing module | Behavior in a consumer |
|---|---|---|
| `orchestrate.py` | `fleet_metrics` | Fails on import (this bug) |
| `anchor_client.py` | `nvidia_build_probe` | Caught `ImportError`; returns "nvidia_build_probe missing", so the NVIDIA Build fallback is unavailable |
| `local_models_autowire.py` (two functions) | `anchor` | Lazy import with no guard seen; expected to fail when those writes run (not exercised) |

## Constraints
- `anchor.py` is deliberately Anchor-only (see `anchor_only` in the existing test). Do not ship it just to satisfy the new test.
- Any allowed exception in the test is listed explicitly with its reason.
- Do not weaken the existing skill-reference test.

## Conventions
Python; follow `.anchor/conventions.md` or this repo's `CLAUDE.md`. Tests run with `pytest`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add a test: for each Python file in `FLEET_FILES`, every import of a module under `scripts/` is also shipped, or is in an explicit exception list. Include imports inside functions | `tests/test_anchor.py` | The test fails and names `fleet_metrics` | mid |
| 2 | Add `scripts/fleet_metrics.py` to `FLEET_FILES` | `scripts/anchor.py` | `fleet_metrics` drops out of the failure | small |
| 3 | For `nvidia_build_probe`: ship it, or record why the optional fallback stays Anchor-only. For `import anchor` in autowire: reproduce in a scaffolded tree, then fix or record the exception with evidence | `scripts/anchor.py`, `scripts/local_models_autowire.py`, `tests/test_anchor.py` | New test passes; each exception has a stated reason | mid |
| 4 | Scaffold a fresh temp project with `--fleet` and import `orchestrate`. Run `--upgrade` on a temp project that lacks the module, and on one that already holds an identical unmanaged copy | none (temp dirs) | Import succeeds; upgrade adds the file or adopts it into the manifest. If an identical copy is left unmanaged, report it | mid |

## Risks
- Consumers that copied `fleet_metrics.py` in by hand have a file outside their manifest; step 4 checks how upgrade treats it.
- Static import scanning misses dynamic imports; the fresh-scaffold check in step 4 covers the reported failure directly.

## Escalation triggers
- Fixing the autowire import needs part of `anchor.py` moved into a shared module → back to planner.
- Task fails verification twice → bigger model.

## Done when
- `pytest tests/test_anchor.py` passes, including the new import-closure test.
- In a fresh `--fleet` scaffold, `python3 .anchor/scripts/orchestrate.py --help` exits 0.
- `CHANGELOG.md` records the fix.

## Work notes (2026-12-04, /work parallel batch — Sonnet executor, verified by orchestrator)

`feature/fleet-scaffold-missing-fleet-metrics` @ `706f40c` (3 files, +56).

- Step 1: `test_shipped_scripts_import_only_shipped_scripts` (ast import closure incl. nested imports, explicit exception list with reasons); failed pre-fix naming `orchestrate -> fleet_metrics`, `anchor_client -> nvidia_build_probe`.
- Steps 2–3: `fleet_metrics.py` and `nvidia_build_probe.py` added to `FLEET_FILES` (stdlib + `requests`, already shipped).
- Step 3 exception: `local_models_autowire -> anchor` recorded as an explicit exception — `--write` still raises `ModuleNotFoundError: anchor` in consumers; fixing needs `ensure_var_gitignored`/`conventions_path` moved to a shared module (escalation trigger → separate plan).
- Step 4: fresh `--fleet` scaffold `orchestrate.py --help` exits 0; `--upgrade` on a project missing the file applies 1 change; an identical unmanaged copy is not adopted ("Nothing to do").
- Gates: pytest 1888 passed / 5 skipped; ruff clean; docs-sync OK; blog skipped (bug fix).

Deferred: `local_models_autowire --write` in consumers; `--upgrade` never adopts identical unmanaged copies; import-closure test does not cover `mcp/`.

