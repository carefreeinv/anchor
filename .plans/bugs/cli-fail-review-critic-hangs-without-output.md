# Plan: `anchor review` critic can run for an hour and write nothing

- **Value:** medium
- **Priority:** P2
- **Preferred models:** mid, coding-agent
- **Depends on:** none

## Goal
A stalled critic run ends on its own with a message naming the pass and chunk,
and keeps the verdicts already received.

## Incident
- Date: 2026-11-26
- Verb / argv: `anchor review apply-executor-diff-via-git-apply --root <repo> --non-interactive`
- Commit reviewed: `5ccb170`
- Result: killed by `timeout 3600` (exit 124). Stdout empty; stderr held only the
  `[fleet] using NVIDIA Build ... nemotron-3-ultra-550b-a55b` line.
- An earlier run on the same commit the same day completed (5 chunks, 2 passes).
- Cause: not determined.

## Incident (repeat)
- Date: 2026-11-27
- Verb / argv: `anchor review draft-succinct-machine-name --non-interactive` (`--root` was the cwd)
- Commit reviewed: `c24a44b`
- Result: killed by `timeout 580` (exit 124) with no stdout or stderr captured.
- Cause: not determined.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Find which request or loop has no overall deadline | `scripts/anchor.py`, `scripts/anchor_client.py` | Named in Progress | mid |
| 2 | Bound each critic request and the whole run; print progress per chunk to stderr | same | Unit test with a stalled fake endpoint | mid |
| 3 | Tests + CHANGELOG | tests, `CHANGELOG.md` | `pytest -q` | mid |

## Done when
- A stalled endpoint ends the run with a non-zero exit, the pass/chunk, and any partial verdicts.

## Progress
- [ ] Step 1
- [ ] Step 2
- [ ] Step 3
- [ ] Done when holds

## Live run notes
2026-11-26, `anchor work --endpoint nemotron-build --no-commit --no-finish`: orchestrate exit 5. Executor replies were mostly explore-only; Steps 1-2 produced nothing. The one `ok` task only added a CHANGELOG line claiming the fix, uncommitted in var/worktrees/nemotron-live: do not keep it. The executor got only excerpts from the start of each large file (it reported about 8 KB). The Steps also name scripts/anchor.py, while the critic delegation code is in scripts/anchor_cli.py (delegate): fix the Touches and add a change map before retrying.

## Progress (2026-12-06)
- [x] Step 1: no overall deadline in `anchor_ops._critic`: one call per slice per pass, each capped only by `ANCHOR_CRITIC_WALL_SECONDS` (900 s, the same as the harness kill), no output while waiting; a stall dropped finished verdicts.
- [x] Step 2: `ANCHOR_CRITIC_BUDGET_SECONDS` (default 600) for the whole review, passed to `anchor_cli.delegate(deadline=…)` through `Ctx.deadline`; `[critic] pass i/n, slice j/m` on stderr per call; `result.critic_stopped` keeps finished verdicts and partial slice notes.
- [x] Step 3: tests with a stalled fake endpoint (pass 2 stalls → pass 1 verdict kept, non-zero exit; budget cap ends a hung review in < 3 s); CHANGELOG; `anchor/cli.md` + mirror.
- Branch: the work is on **`feature/critic-wait-bounded`** (`5a9f72f`), not `feature/<slug>`: that branch is checked out in the stale `var/worktrees/nemotron-live` worktree, which still holds the uncommitted CHANGELOG line the 2026-11-26 notes say not to keep.
- Also covers the local incident `cli-fail-review-linear-plans-backend` (same 900 s silent hang).

## Handoff
handed to /review 2026-12-06

## Review notes
Needs Work — /review 2026-12-06 (fresh-context critic: REVISE; operator chose Needs Work).

- **Required:** the default critic budget (`ANCHOR_CRITIC_BUDGET_SECONDS`, 600 s) is longer than the 580 s harness kill in the 2026-11-27 incident, so that run would still die with no `critic_stopped` result. Set the default well under it (e.g. 420 s), or show by test that the stop lands before a 580 s outer timeout.
- **Required:** after a stop, the kept pass-1 verdict (e.g. ACCEPT) becomes the final verdict even when the stopped pass's `partial_notes` flagged a defect. Cap a stopped review at the more cautious verdict, or mark it unconfirmed so `anchor review` treats it like REVISE for `--force-approve`.
- Minor: a truncation retry (`CRITIC_TRUNC_RETRIES`) after the slice loop is not reflected in `critic_stopped` (reported as the last slice).
- Minor: add a test where the budget expires *between* slices (the cross-call arithmetic), and one where `deadline <= 0` before a call.
- Branch: `feature/critic-wait-bounded`; it also delivers `cli-fail-review-linear-plans-backend` (left in review-needed/), so re-review both together.
