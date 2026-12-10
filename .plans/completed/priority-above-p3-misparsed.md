# Plan: `Priority: P16` parses as `P1`, so the CLI picks the wrong plan

- **Priority:** P1
- **Slug:** priority-above-p3-misparsed
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Goal
The `anchor` CLI orders plans by the priority written in the plan, and never silently reads one priority as another.

## Context read
Observed 2026-12-03 at `793b5f7`, in a consumer project that uses `P1`–`P100`.

- `scripts/plan_select.py: parse_priority()` matches `P?([123])` as a prefix. Results from this checkout: `P5`→`P2`, `P8`→`P2`, `P16`→`P1`, `P17`→`P1`, `P30`→`P3`, `P47`→`P2`.
- The consumer had extended its own `.anchor/scripts/plan_select.py` to `P1`–`P100`. The installed `anchor` command orders by this checkout's parser, so the two pickers disagree.
- Effect: bare `anchor work` claimed a `P16` plan while a ready, good-fit `P5` plan existed. The project's own `plan_select.py --next` named the `P5` plan.
- A 3-way merge of this checkout's `plan_select.py` with the consumer's `P1`–`P100` change applied without conflicts.

## Constraints
- Decide the contract first: support `P1`–`P100` (recommended; a consumer already depends on it), or keep `P1`–`P3` and report any other value as invalid. Silent prefix matching is wrong either way.
- Also consider whether the CLI should warn when a project's `.anchor/scripts` differ from its own.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add failing tests for `P5`, `P16`, `P100`, `P101`, `P2.`, `p1` | `tests/` | tests fail on `P5` and `P16` | mid |
| 2 | Parse the whole number and sort by it, or reject out-of-range values visibly | `scripts/plan_select.py` | step 1 tests pass | mid |
| 3 | Update priority wording | `anchor/templates/plan.md`, `anchor/ANCHOR.md`, `anchor/scaffold/plans/README.md`, `CHANGELOG.md` | docs match behavior | small |

## Done when
- No input is read as a different priority than written.
- `pytest` passes.

## Progress
- [x] Step 1: tests for `P5`, `P16`, `P100`, `P101`, `P0`, `P2.`, `P2.5`, `p1`, `47`, `banana` (`c25477f`).
- [x] Step 2: contract `P1`–`P100`, read whole, ranked numerically (`priority_rank`); out-of-range gets `P2` plus a stderr warning naming the plan. `anchor_ops` review picker uses the same rank.
- [x] Step 3: wording in the template, ANCHOR.md (+ doctrine mirror), scaffold and repo `.plans/README.md`, both `/work` skills, CHAT/AIDER, fleet-workers; CHANGELOG.
- Not done (Constraints, "consider"): warning when a project's `.anchor/scripts` differ from the CLI's own. Left for a separate plan.

## Handoff
handed to /review 2026-12-06
