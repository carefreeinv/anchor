# Plan: Rows of a plan's `## Run report` table are parsed as extra steps

- **Priority:** P1
- **Slug:** run-report-rows-parsed-as-steps
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Goal
Only the rows of the plan's `## Steps` table become tasks. A `## Run report` (or any other numbered table) never adds steps.

## Context read
Consumer run, 2026-12-07, `anchor work drv8876-ramp-bench-code --fresh-steps` on a 2-step plan that an earlier run had parked with a Run report:
- `work_report.set_run_report()` writes a table whose rows start `| 1 | …` and `| 2 | …`.
- The plan has to be moved back to a ready lane by hand, because `--return` only works on `in-progress/`. On the next run, orchestrate reported `0/4 tasks ok; statuses: failed-noop, not-run, not-run, not-run`: the Steps rows plus the Run report rows.
- `scripts/plan_parse.py: step_verify_cells()` and `orchestrate.split_tasks` both match any `^\|\s*\d+\s*\|` row in the file, so the Verify by list and the task list both grow.
- Workaround used: delete the `## Run report` section by hand before rerunning.

## Constraints
- Tasks come from the table under `## Steps` only, fence-aware, as now.
- `step_verify_cells` and `split_tasks` must still produce lists that line up.
- A plan without a `## Steps` heading keeps today's behaviour, or fails with a clear message. Choose one and test it.
- Rerunning a plan that has a Run report must not need hand edits. Either the report is ignored by the parser, or a rerun replaces it before parsing.

## Likely touch points
- `scripts/orchestrate.py: split_tasks()`
- `scripts/plan_parse.py: step_verify_cells()`
- `scripts/work_report.py: set_run_report()`
- `tests/`

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Limit task and Verify-by parsing to the `## Steps` section | `scripts/orchestrate.py`, `scripts/plan_parse.py` | `pytest tests -k "split_tasks or verify_cells"` | mid |
| 2 | Test: a 2-step plan with a 2-row Run report parses as 2 tasks with 2 aligned Verify by cells | `tests/` | `pytest tests` | mid |
| 3 | CHANGELOG | `CHANGELOG.md` | `pytest tests` | small |

## Done when
- The 2026-12-07 scenario parses as 2 tasks.
- `pytest` passes.

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: scripts/plan_parse.py
    symbol: step_verify_cells
    action: modify
    why: "read rows only from the ## Steps section (new fence-aware steps_section helper beside it)"
    steps: [1]
  - id: C2
    path: scripts/orchestrate.py
    symbol: split_tasks
    action: modify
    why: "take task rows from steps_section(plan), so a Run report never adds tasks"
    steps: [1]
  - id: C3
    path: tests/test_plan_parse.py
    action: modify
    why: "Run report / other numbered tables ignored; no-Steps-heading keeps today's behaviour"
    steps: [2]
  - id: C4
    path: tests/test_orchestrate.py
    action: modify
    why: "2-step plan + 2-row Run report → 2 tasks aligned with 2 Verify by cells"
    steps: [2]
  - id: C5
    path: CHANGELOG.md
    action: modify
    why: "Fixed entry"
    steps: [3]
```

## Handoff

review — fix committed as ad04c1f on feature/run-report-rows-parsed-as-steps (gate green, 2149 passed); operator chose Review it now — 2026-12-08

## Review notes (2026-12-08, critic REVISE — operator returned to bugs/)

- **R1 (medium, fix):** `_STEPS_HEADING_RE` (`^##[ \t]+Steps\b.*$`) also matches `## Steps to reproduce`; when that heading precedes `## Steps`, `split_tasks` returns the repro list and `step_verify_cells` returns `[]`. Regression vs dev. Restrict the heading to `## Steps` with an optional parenthetical; add a test.
- **R2 (low, keep):** with no `## Steps` heading the whole plan is read, so Run report rows still count. Kept as the chosen fallback (CHANGELOG states it).
- **Deferred (outside the change map):** `plan_finish_gate.py` `_TOUCHES_CELL_RE` and `anchor_ops.py` first-`| 1 |` lane inference scan the whole plan; harmless today.
- R1 fixed in c714dbd: heading matches only `## Steps` (+ optional parenthetical); tests added; gate green (2151 passed) — 2026-12-08
