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
