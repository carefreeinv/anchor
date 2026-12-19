# Plan: The work critic reviews summaries only, with no diff or check output

- **Priority:** P2
- **Slug:** critic-gets-no-diff
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** work-step-verify-by-never-run
- **Soft coord:** `remote-context-firewall` (diff size must fit)

## Goal
The critic in `anchor work` sees the actual changes and verification output, so its verdict can rest on evidence.

## Context read
Consumer run, 2026-12-03 (`roof-target-generator`, critic `nemotron-build`): the review said "The diff / produced artifact: NOT provided — only executor result summary", marked every checklist item NOT MET or CANNOT VERIFY, and returned REVISE. `scripts/orchestrate.py: review()` receives `results`, whose entries carry the executor's own `output` text but no diff and no check output.

## Constraints
- Send the worktree diff for the run (bounded and excerpted by the firewall), each step's check command and its output, and the file list.
- Untracked new files count as changes.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Failing test: critic input lacks a diff | `tests/` | test fails | mid |
| 2 | Collect diff (including untracked files) and per-step check output; pass to `review()` | `scripts/orchestrate.py` | test passes | mid |
| 3 | CHANGELOG | `CHANGELOG.md` | entry present | small |

## Done when
- A critic prompt for a run that changed files contains those changes and the check results.
- `pytest` passes.

## Progress
- [x] Step 1: failing tests — `tests/test_orchestrate_review_evidence.py` (critic prompt lacked a diff)
- [x] Step 2: `orchestrate.run_changes(root, base)` diffs the worktree from the run's starting commit (tracked + untracked, `var/` excluded, capped at `REVIEW_DIFF_CHARS`=24000); `review()` takes `root=`/`base=` and adds CHANGED FILES + DIFF, plus each step's check command beside its output
- [x] Step 3: CHANGELOG `[Unreleased] ### Fixed`
- [x] Done when holds — full gate green (1996 passed, ruff clean, docs in sync), commit `265fa1e` on `feature/critic-gets-no-diff`

**Soft coord — `remote-context-firewall`:** that plan is not done, so the bound here is a plain character cap, not the firewall's excerpting. When the firewall lands, route `review_evidence()` through it.

## Handoff
handed to /review 2026-12-06
