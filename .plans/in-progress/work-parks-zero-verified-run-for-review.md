# Plan: `anchor work` commits and parks a run for review when no step passed its check

- **Priority:** P1
- **Slug:** work-parks-zero-verified-run-for-review
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Goal
A run in which no step passed its Verify by check is not committed as finished-looking work and is not moved to `review-needed/`. The operator sees a failure, and the plan stays where it can be rerun.

## Context read
Consumer run, 2026-12-06, `anchor work roof-target-generator --agent-id anchor-dl --endpoint nemotron-build --fresh-steps`, Anchor `main` at `944eb93`:
- Step 1 (write the generator) ended `failed-verify` after 3 attempts (nemotron-build timed out at 600 s; nvidia-build twice). Steps 2 and 3 were `not-run`. Zero steps passed.
- The step 1 check failed on a real defect: rendering exits 1 with `The provided mode "alphanumeric" is not applicable … Proposal: byte`.
- The CLI still:
  - ran commit-prep, which was green only because the operator had moved the plan's broken test aside, and committed `84acdf91` "Partial run: …" on `feature/roof-target-generator` (a non-working `make_roof_target.py`, README, requirements, CHANGELOG line);
  - moved the plan to `review-needed/` (`ed745e01`, "anchor work --run (flagged)");
  - returned `exit_code: 0`, `ok: true`, with `orchestrate_exit: 2`.
- Cause: `scripts/anchor_ops.py` (around lines 883–909). After `_spent_run(payload)`, `kept` is true whenever the worktree HEAD moved, which `after_partial_run` makes happen by committing. Any committed change leads to `park("anchor work --run (flagged)")`, however many steps passed.

## Why this is wrong
- `review-needed/` means "agent says done, awaiting human sign-off". A run with zero verified steps has nothing to sign off on. It fills the review queue with work that does not run, and `/review` Approve could merge it to `dev`.
- A "Partial run" commit on the feature branch hides the failure in history. The next run starts from broken code.
- Exit 0 with `ok: true` lets harnesses and watchers report success.

## Constraints
- Decide by verified steps, not by whether the tree changed. Suggested rule (refine in step 1):
  - **≥ 1 step `ok`** and later steps failed or did not run → the current flagged park stays (the partial work has value), but only the verified steps' work is described as done.
  - **0 steps `ok`** → no "Partial run" commit and no move to `review-needed/`. Either leave the changes uncommitted in the worktree, or keep them on a separate WIP ref, and keep the plan in `in-progress/` (lease kept) or move it to `blocked/` with the Run report. Choose one and document why.
- A zero-verified run returns a non-zero exit code and `ok: false`, with a clear `error` and a `pending` next command (`--fresh-steps`, another endpoint, or `--return`).
- Unverified steps (a check that cannot be run) are not the same as failed-verify; keep them distinct in the rule.
- Commit-prep being green is not evidence that a step worked; it must not decide the lane.
- The incident file is still written.

## Likely touch points
- `scripts/anchor_ops.py`: the `_spent_run` branch, `kept` / `flagged` logic, `park()`
- `scripts/commit_prep.py: after_partial_run()`
- `scripts/work_report.py`: `not_done`, `unverified`; add a "verified count" helper if missing
- `tests/` for anchor_ops work runs
- `.claude/commands/work.md`, `.grok/skills/work/SKILL.md`: describe the outcome

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write down the lane, commit and exit-code rule for each case: all ok; some ok; zero ok with failed-verify; zero ok with only unverified | this plan | rule table added under `## Decision` | reasoner |
| 2 | Implement the rule in the spent-run branch | `scripts/anchor_ops.py`, `scripts/commit_prep.py`, `scripts/work_report.py` | `pytest tests -k "work and (partial or flagged or spent)"` | mid |
| 3 | Tests: a zero-verified run makes no commit, does not move the plan to `review-needed/`, and exits non-zero; a one-verified run still parks flagged | `tests/` | `pytest tests` | mid |
| 4 | Skill text and CHANGELOG | work skills, `CHANGELOG.md` | `pytest tests` | small |

## Risks
- Watchers that count any park as progress may loop on the same plan. Make sure a zero-verified result also stops a fleet watcher from picking the plan again straight away.

## Done when
- Rerunning the 2026-12-06 scenario (step 1 failed-verify, steps 2–3 not run) leaves no "Partial run" commit, keeps the plan out of `review-needed/`, and returns a non-zero exit with a next command.
- `pytest` passes.
