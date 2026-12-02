# Plan: Auto-file an incident plan when `anchor review` exits 3 with the critic not delegated

- **Value:** medium
- **Priority:** P2
- **Slug:** cli-critic-not-delegated-auto-incident
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** cli-auto-file-work-failures
- **Soft coord:** split out of `cli-critic-empty-length-then-hang` (step 3), which landed the empty-slice retry and the per-chat wall bound but not this.

## Refresh 2026-12-01
- **Unblocked 2026-12-01.** `scripts/incident_plan.py` landed on `dev` and `main` with `cli-auto-file-work-failures`. Returned to `bugs/`.

## Goal
When the critic ends `critic not delegated` (exit 3 / `res.need("critic", NEEDS_MODEL, …)`), file a `.plans/bugs/` incident via `scripts/incident_plan.py`, honoring `ANCHOR_NO_INCIDENT_PLANS=1` and the `cli-fail-*` skip rule, so a hung or empty critic is tracked without the operator doing it by hand.

## Likely touch points
- `scripts/anchor_ops.py: _critic()` — the `except NotDelegated` branch
- `scripts/incident_plan.py` (from `cli-auto-file-work-failures`)
- `tests/test_anchor_cli.py`
- `CHANGELOG.md`

## Steps
| # | Task | Touches | Verify by |
|---|------|---------|-----------|
| 1 | Call the incident filer from the `NotDelegated` branch of `_critic` (verb, argv, slug, error, date); skip on env opt-out or when already a `cli-fail-*` plan | `scripts/anchor_ops.py` | targeted pytest |
| 2 | Tests: not-delegated files one incident; opt-out files none; repeat does not duplicate | `tests/test_anchor_cli.py` | `python3 -m pytest tests/test_anchor_cli.py -q -k critic` |
| 3 | CHANGELOG entry | `CHANGELOG.md` | read it |

## Done when
- [ ] A critic-not-delegated review writes one `.plans/bugs/` incident, and none when opted out
- [ ] Full suite passes

## Progress
- [ ] Step 1: Wire the incident filer into `_critic`
- [ ] Step 2: Tests
- [ ] Step 3: CHANGELOG
- [ ] Done when holds
