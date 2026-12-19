# Plan: anchor review --needs-work/--defer writes notes, then fails the move and strands the plan

- **Value:** medium
- **Priority:** P2
- **Slug:** review-needs-work-notes-before-move
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Refresh 2026-12-01
- Coordinate with `review-auto-needs-work-on-revise` (features/): that plan reuses this fix's notes-then-move path for automatic REVISE. Land this first.

## Goal
A Needs Work or Defer decision either moves the plan with its notes, or changes nothing and names the blocking file.

## Incident
- Date: found 2026-11-27 in a downstream project (`business-cozycarefreecastle/website`)
- That project had `astro-pages-replace-drupal.local.md` in **both** `features/` (00:31, no review notes) and `review-needed/` (02:03, with `## Review notes` from a 2026-10-25 Needs Work). How the `features/` copy got there was not determined; see `plans-duplicate-slug-across-lanes`
- Reproduced in a scratch repo: one plan copied into `features/` and `review-needed/`, then
  `anchor review x --needs-work --to features --notes "fix it" --non-interactive`
  → exit 2, `"error": "destination already exists: features/x.local.md"`, and `review-needed/x.local.md` **already has `## Review notes`**
- Cause (verified by reading): `scripts/anchor_ops.py` needs-work branch (~line 1246) calls `_append_section(ref, "Review notes", notes)` and then `plan_store.move(...)`. `move` refuses an occupied destination only after the notes are written. The defer branch right below does the same with `## Blocked`
- Effect: the plan looks reviewed but stays in `review-needed/`. A retry appends a second notes section. The next `/review` sees notes for a decision that never landed

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | In the needs-work and defer branches, check `plan_store.destination_taken(plans, ref.rel, lane)` **before** `_append_section`. If it is taken, raise with both paths named, e.g. `features/x.local.md already exists; compare it with review-needed/x.local.md and remove one, then re-run`. Do not write anything | `scripts/anchor_ops.py` | New tests below | mid |
| 2 | If `move` still fails after the check (OS error, race), remove the section that was just appended, or append it to a temp copy and rename. Either way, a failed decision leaves the source file byte-identical | `scripts/anchor_ops.py` | Test with `plan_store.move` patched to raise | mid |
| 3 | Tests: occupied destination for needs-work and for defer → exit 2, error names both rels, source bytes unchanged, destination unchanged | `tests/test_anchor_cli.py` | `pytest -q tests/test_anchor_cli.py` | mid |
| 4 | CHANGELOG line | `CHANGELOG.md` | `pytest -q` | small |

## Done when
- `anchor review <slug> --needs-work` against an occupied ready lane exits 2, names both files, and leaves both files byte-identical
- Same for `--defer` against an occupied `blocked/`
- `pytest -q` passes

## Progress
- [x] Step 1: `anchor_ops._annotate_and_move()` checks `plan_store.destination_taken` before writing; the error names both rels and says nothing was changed
- [x] Step 2: a `PlanMoveError` after the append restores the plan's original bytes
- [x] Step 3: tests for occupied `features/` (needs-work), occupied `blocked/` (defer) and a patched failing `move` — all three fail against the old code
- [x] Step 4: CHANGELOG `[Unreleased] ### Fixed`
- [x] Done when holds — full gate green (1993 passed, ruff clean, docs in sync), commit `b9a24f5` on `feature/review-needs-work-notes-before-move`

## Handoff
handed to /review 2026-12-06
