# Plan: Same plan slug in two lanes is listed and offered for work without a warning

- **Value:** high
- **Priority:** P1
- **Slug:** plans-duplicate-slug-across-lanes
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Goal
`anchor plans`, `anchor work --list`, and `check_plans.py` flag a slug that is in more than one lane. `anchor work` refuses to claim it until one copy is removed.

## Incident
- Date: found 2026-11-27 in `business-cozycarefreecastle/website`
- `.plans/features/astro-pages-replace-drupal.local.md` (pre-review, 00:31) and `.plans/review-needed/astro-pages-replace-drupal.local.md` (with Needs Work notes, 02:03) both existed
- `anchor plans --json` listed both with `"notes": []`
- `anchor work --list --tier reasoner` offered `features/astro-pages-replace-drupal.local.md` as ready (`deps: met`). A bare `anchor work` from a mid-tier worker would have claimed the stale copy and redone the work **without the review notes**
- `check_plans.py` reports only missing sections, nothing about the duplicate
- Origin of the stale copy: not determined. The plan was executed by a Grok agent (`var/worktrees/grok-4.7`, branch `feature/astro-pages-replace-drupal`). `plan_store.move` is an atomic rename, so the copy probably came from a skill-side `cp` or from a worktree sync of the untracked `.local.md`. Step 1 finds out

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Find what can leave a plan in its old lane on a claim, a finish, or a Grok/Claude `/work` skill path (`platforms/*/commands/work.md`, `.grok/skills/work/`, `plan_lease._move_file`, worktree setup copying `.plans/`). Record the finding under `## Progress`. Fix it if it is in code. If it is in skill prose that says copy, change it to a move | named in Progress | Finding written down | reasoner |
| 2 | `plan_store`: one helper returning slugs found in more than one lane (`scan` over all lanes, group by name without lane) | `scripts/plan_store.py` | Unit test | mid |
| 3 | `anchor plans` and `anchor work --list` add a note per duplicate (`slug in features/ and review-needed/: keep one`). `anchor work` (bare pick and named) skips or refuses a duplicated slug with that message. `check_plans.py` fails on it | `scripts/anchor_ops.py`, `scripts/check_plans.py` | Tests below | mid |
| 4 | Tests and CHANGELOG | `tests/test_plan_store.py`, `tests/test_anchor_cli.py`, `tests/test_check_plans.py`, `CHANGELOG.md` | `pytest -q` | mid |

## Done when
- A fixture with one slug in `features/` and `review-needed/` produces a note in `anchor plans --json`, a refusal from `anchor work <slug>`, a skip from bare `anchor work`, and a FAIL line from `check_plans.py`
- Step 1's finding is recorded, with the fix or a follow-up plan named
- `pytest -q` passes

## Progress
- [x] Step 1
- [x] Step 2
- [x] Step 3
- [x] Step 4
- [x] Done when holds

Step 1 finding (2026-12-03, Sonnet 5.5; routed to reasoner, done on mid): claim, park,
return and finish all go through `plan_store.move`, an atomic rename, and
`commit_lane_move` stages all of `.plans/`. A search of the `/work` skill files found no
instruction to copy a plan. The origin of the incident's stale copy is **not
determined**. `plan_store.create` can create a cross-lane duplicate (different content);
that and `plan_select.py --next` are in the follow-up
`duplicate-slug-other-create-and-claim-paths`.

Execution: `anchor work` crashed (no route to `h100-executor`); done in session.

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: scripts/plan_store.py
    symbol: duplicate_slugs
    action: add
    why: "Return slugs found in more than one lane, grouped by name"
    steps: [2]
  - id: C2
    path: scripts/anchor_ops.py
    symbol: op_plans_list
    action: modify
    why: "Add one note per duplicated slug"
    steps: [3]
  - id: C3
    path: scripts/anchor_ops.py
    symbol: op_work_list
    action: modify
    why: "Add one note per duplicated slug"
    steps: [3]
  - id: C4
    path: scripts/anchor_ops.py
    symbol: op_work_claim
    action: modify
    why: "Surface the duplicate message when a named claim is refused"
    steps: [3]
  - id: C5
    path: scripts/work_once.py
    symbol: pick_claim_one
    action: modify
    why: "Refuse a duplicated slug on a named claim and skip it on a bare pick"
    steps: [3]
  - id: C6
    path: scripts/check_plans.py
    symbol: check_plans
    action: modify
    why: "Report each duplicated slug as a failure"
    steps: [3]
  - id: C7
    path: tests/test_plan_store.py
    action: modify
    why: "Cover the duplicate-slug helper"
    steps: [4]
  - id: C8
    path: tests/test_anchor_cli.py
    action: modify
    why: "Cover list notes, named refusal and bare-pick skip"
    steps: [4]
  - id: C9
    path: tests/test_check_plans.py
    action: modify
    why: "Cover the FAIL line for a duplicated slug"
    steps: [4]
  - id: C10
    path: CHANGELOG.md
    action: modify
    why: "Record the fix"
    steps: [4]
```

## Handoff
handed to /review 2026-12-03
