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
