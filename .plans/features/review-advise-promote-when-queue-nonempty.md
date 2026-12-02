# Plan: Advise `/review --promote` when dev is ahead and the queue is not empty

- **Value:** medium
- **Priority:** P3
- **Slug:** review-advise-promote-when-queue-nonempty
- **Preferred models:** mid
- **Depends on:** none

## Likely touch points
- `.claude/commands/review.md` and `.grok/skills/review/SKILL.md` — footer / start-of-run line (identical twins)
- `docs/docs/skills/review.md` — docs mirror
- `CHANGELOG.md`

## Progress
- [ ] Step 1: skill text — one-line advisory
- [ ] Step 2: docs mirror and CHANGELOG
- [ ] Done when holds

## Goal
Bare `/review` with a non-empty queue still goes straight to plan review, but says in one line when integration is ahead of mainline and that `/review --promote` reviews it.

## Context read
Bare `/review` no longer asks promotion-vs-feature; with a queue that never empties, promotion is only reachable by remembering `--promote`. The advisory restores discoverability without bringing the ask back.

## Constraints
- Advisory only: never asks, never changes mode selection, never promotes.
- Skill twins and the docs mirror stay identical in wording where they state the same rule.
- Docs describe shipped behavior; no plan citations.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add the one-line advisory (`integration (<dev>) is N commits ahead of <main>; /review --promote reviews it`) to the plan-review footer in both skill twins | .claude/commands/review.md, .grok/skills/review/SKILL.md | `diff` of the added line across twins is empty | mid |
| 2 | Mirror it in the docs page and add a CHANGELOG entry | docs/docs/skills/review.md, CHANGELOG.md | `grep -n "commits ahead" docs/docs/skills/review.md` | mid |

## Risks
- Nag fatigue → one line in the footer only, and only when ahead > 0.

## Done when
- Both skill twins and the docs page carry the advisory with the same wording, and the CHANGELOG records it.
- The full test suite is green.

## Review notes
Returned to features/ 2026-11-25: an end-to-end CLI test run (ultra model) finished only Step 1 (both skill twins, commit 4aadc0f on feature/review-advise-promote-when-queue-nonempty); Step 2 (docs mirror) failed, critic REVISE. Resume from Step 2 on that branch; do not re-do Step 1. Handed off wrongly because of cli-fail-work-finishes-plan-with-failed-tasks.
