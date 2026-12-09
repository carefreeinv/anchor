# Plan: Other paths can still create or claim a slug that is in two lanes

- **Priority:** P2
- **Slug:** duplicate-slug-other-create-and-claim-paths
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** plans-duplicate-slug-across-lanes

## Goal
No Anchor tool creates a second copy of a slug in another lane, and no picker claims a duplicated slug.

## Context read
- `scripts/plan_store.py: create()` refuses an existing slug only in the target lane, so a draft can be created for a slug already in `bugs/` or `review-needed/`
- `scripts/plan_select.py: _next_main()` claims through `select_one` and `claim_and_move`, neither of which checks `duplicate_slugs`

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Refuse creating a plan whose slug exists in another lane (decide whether `completed/` counts) | `scripts/plan_store.py`, `tests/test_plan_store.py` | `pytest -q` | mid |
| 2 | Skip or refuse a duplicated slug in `plan_select.py --next` and in any coordinator claim path | `scripts/plan_select.py`, `mcp/project-orchestrator/` | `pytest -q` | mid |

## Done when
- Creating a draft for a slug held in another lane fails with a message naming that lane
- `python scripts/plan_select.py --next --claim` skips a duplicated slug
- `pytest -q` passes

## Progress
- [x] Step 1: `plan_store.create()` refuses a slug held in any lane, naming the lanes. Decision: `completed/` counts (an undated copy there is already reported by `duplicate_slugs`); dated `YYYY-MM-DD-<slug>` history does not.
- [x] Step 2: `plan_select.select_one()` bare pick skips duplicated slugs (covers `plan_select.py --next [--claim]` and `work_once`); `plan_lease.claim_and_move()` refuses a ready-lane claim of a duplicated slug (backstop for every direct caller). The coordinator (`mcp/project-orchestrator`) claims through `anchor_ops` `work.claim`, which already refused duplicates — no change needed there.
- [x] Done when holds — full gate green (1995 passed, ruff clean, docs in sync), commit `51fc5dd` on `feature/duplicate-slug-other-create-and-claim-paths`

## Handoff
handed to /review 2026-12-06
