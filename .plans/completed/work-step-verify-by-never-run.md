# Plan: `anchor work` marks a step done without running its "Verify by" check

- **Priority:** P1
- **Slug:** work-step-verify-by-never-run
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Goal
A plan step counts as done only when its own "Verify by" check ran and passed, or the step is explicitly reported as unverified.

## Context read
Consumer project, `anchor work roof-target-generator`, 2026-12-03, endpoint `nvidia-build`:
- Resume 2 reported steps 1 and 2 `ok`. Step 1's Verify by (`make_roof_target.py --category 7 --id TEST0001 --out /tmp/t.svg` exits 0 and prints sizes) fails: the generator exits 1 with `mode "alphanumeric" is not applicable` for every identifier, because the `|` separator is outside the QR alphanumeric set.
- Step 2's test file was rewritten to import `base45`, which is not installed and not in the plan's allowed libraries. commit-prep then failed on collection.
- `scripts/orchestrate.py: execute_task()` runs only `verify_cmd`, which comes from the global `--verify` argument. `anchor work` does not pass `--verify`, and the plan's per-step Verify by column is never parsed or run. With no command, the task returns `status: ok` (the "No verify command" branch).
- Resume 1 also tried a whole-file replace of an existing test file; the apply gate rejected it (that guard worked).

## Constraints
- Run each step's Verify by command in the worktree when it is a runnable command; when it is prose, the step result is `unverified`, never `ok`.
- A run with any `unverified` step must not finish the plan or move it toward review as done.
- Verify commands run with a time limit and their output is kept for the critic.

## Likely touch points
- `scripts/orchestrate.py: execute_task(), execute_with_continuations()`, the results summary
- `scripts/plan_parse.py` — Steps table parsing
- `scripts/anchor_ops.py` — `work.claim` finish logic

## Progress
- [x] Step 1: failing test (confirmed: the step was reported `ok`)
- [x] Step 2: parse and run each Verify by cell
- [x] Step 3: `unverified` status, counted as not done
- [x] Step 4: bounded check output in the retry prompt
- [x] Step 5: CHANGELOG (plus docs and blog)
- [x] Done when holds

Done in session on Sonnet 5.5 (mid; plan prefers reasoner), 2026-12-04. Choices to
review: only allowlisted or script commands run, without a shell; tables without a
Verify by column, numbered lists and `--goal` runs are unchanged; a cell mixing a
command and prose counts as passed when the command passes; unverified runs exit 6
(`anchor work` 3, no incident plan). The retry output cap is a plain 1500 characters,
not the `remote-context-firewall` bound. `anchor review`'s critic does not receive the
check output (only orchestrate's own critic does).

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Failing test: a plan step whose Verify by command exits 1 is reported `ok` today | `tests/` | test fails | mid |
| 2 | Parse the Verify by cell per step; extract backticked commands; run them after the step's apply | `plan_parse.py`, `orchestrate.py` | step 1 test passes | reasoner |
| 3 | Add `unverified` status for prose-only checks; count it as not done | `orchestrate.py`, `anchor_ops.py` | test | mid |
| 4 | Feed the failing check output into the retry prompt (bounded per `remote-context-firewall`) | `orchestrate.py` | test | mid |
| 5 | CHANGELOG | `CHANGELOG.md` | entry present | small |

## Done when
- The roof-target case above would be reported as step 1 failed, not ok.
- `pytest` passes.

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: scripts/plan_parse.py
    symbol: step_verify_cells
    action: add
    why: "Return each Steps row's Verify by cell, aligned with the task list"
    steps: [2]
  - id: C2
    path: scripts/plan_parse.py
    symbol: verify_commands
    action: add
    why: "Extract runnable backticked commands from a cell, else none"
    steps: [2, 3]
  - id: C3
    path: scripts/orchestrate.py
    symbol: execute_task
    action: modify
    why: "Run the step check after apply; fail, retry or report unverified"
    steps: [2, 3, 4]
  - id: C4
    path: scripts/orchestrate.py
    symbol: execute_with_continuations
    action: modify
    why: "Pass the step check through continuation windows"
    steps: [2]
  - id: C5
    path: scripts/orchestrate.py
    symbol: main
    action: modify
    why: "Hand each task its check and treat unverified as not done"
    steps: [2, 3]
  - id: C6
    path: scripts/orchestrate.py
    symbol: review
    action: modify
    why: "Give the critic the check output"
    steps: [2]
  - id: C7
    path: scripts/commit_prep.py
    symbol: after_partial_run
    action: modify
    why: "Keep unverified work as a partial commit"
    steps: [3]
  - id: C8
    path: scripts/anchor_ops.py
    symbol: op_work_claim
    action: modify
    why: "Leave an unverified run in progress without filing an incident"
    steps: [3]
  - id: C9
    path: scripts/work_once.py
    symbol: _one_claim
    action: modify
    why: "Same handling for the headless worker"
    steps: [3]
  - id: C10
    path: tests/test_orchestrate.py
    action: modify
    why: "Cover failing, passing, unverified and retry prompt"
    steps: [1, 2, 3, 4]
  - id: C11
    path: tests/test_plan_parse.py
    action: modify
    why: "Cover cell and command extraction"
    steps: [2]
  - id: C12
    path: CHANGELOG.md
    action: modify
    why: "Record the fix"
    steps: [5]
```

## Handoff
handed to /review 2026-12-05 — operator moved it from in-progress (owner sonnet55-verify never handed off; all Progress ticked, work in c0f08fd)

## Review notes
/review 2026-12-05: critic REVISE (M1 + dev conflict); operator chose "Fix M1 + merge, then Approve".
- M1 fixed in cce68ba: Verify by script paths must resolve inside the worktree (absolute and `..` refused; tests).
- dev merged in e90a147 keeping dev's heartbeat and `work_produced`; the unverified early return sets `work_produced=True`.
- Gates on the merged tree: 1954 passed, 5 skipped; ruff clean; docs sync OK. dev fast-forwarded to e90a147.
- Minors m1–m4 and nits moved to drafts/verify-by-followups.
