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
