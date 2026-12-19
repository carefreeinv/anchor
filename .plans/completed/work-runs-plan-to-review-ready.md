# Plan: `anchor work` keeps working a plan, one step at a time, until it is ready for review

- **Priority:** P1
- **Slug:** work-runs-plan-to-review-ready
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** work-step-verify-by-never-run

## Likely touch points
- `scripts/orchestrate.py`: `execute_task()`, `execute_with_continuations()`, `executor_try_order()`, `main()` (the executor-pass loop and exit codes)
- `scripts/work_once.py`: `run_orchestrate_with_resume()`, `classify_orchestrate_run()`, `RESUME_CAP`
- `scripts/anchor_ops.py`: the `work.claim` branch that handles `code != 0`, `_file_work_incident()`
- `scripts/anchor_client.py`: `_post_with_retry()`, `Endpoint.chat()` timeout, `endpoint_reachable()`
- `scripts/commit_prep.py`: `after_partial_run()`, `PARTIAL_RUN_EXIT`
- `scripts/incident_plan.py`: `file_incident()`
- `.claude/commands/work.md` and its mirrors, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`
- `tests/test_orchestrate.py`, `tests/test_work_once.py`, `tests/test_anchor_cli.py`

## Progress
- [x] Step 1: Failing tests for the roof-target run
- [x] Step 2: Step ledger: each step's state is saved and resumed
- [x] Step 3: Step driver: per-step attempts across endpoints, with feedback
- [x] Step 4: Run time budget and fail-fast calls
- [x] Step 5: Outcome: park flagged work for review, file one bug report
- [x] Step 6: Docs, skill text and CHANGELOG
- [x] Done when holds

Done in session on Opus 5.5, 2026-12-05, commit 98776be on feature/work-runs-plan-to-review-ready.
Gates: 1968 passed, 5 skipped; ruff clean; docs sync OK. Choices to review:
- Default `--step-attempts` is 6 (three endpoints), not 4: 4 reached only two endpoints.
- Red commit-prep is not committed (the plan's constraint said commit it with the partial
  prefix): committing red would break the commit-prep rule. The plan stays in in-progress,
  the error names the worktree, and the bug is still filed.
- A run whose open steps are all `unverified` also parks flagged, but files no bug (nothing
  failed). This replaces the just-landed "exit 3, stay in-progress" unverified path.
- `refused-fit` on one endpoint now moves to the next endpoint instead of ending the run.
- A run the step driver finished is not auto-resumed (it already retried); the outer resume
  remains only for runs with no driver report, within the shared deadline.
- Also touched, outside the change map: `pyproject.toml` and `scripts/anchor.py` (ship
  `step_ledger`/`work_report`), `.claude/commands/review.md` and `.grok/skills/review/SKILL.md`
  (lead with a Run report), `docs/blog/2026-12-05-anchor-work-step-by-step.md`.
- `plan_finish_gate.py` cannot check this layout (plan in the main checkout, commits in the
  worktree); evidence is commit 98776be.

## Goal
Running `anchor work <slug>` in a consumer project keeps working the plan, one step at a time with retries, until every step's check passes or the run's budget is used up. It then parks the work for review. Failed steps are flagged in the plan and in one bug report. The command stops ending in a mid-plan "CLI failure".

## Context read
Consumer project `drone-module-cargo-receptacle`, `anchor work roof-target-generator`, 2026-12-04 and 2026-12-06. Both runs ended `orchestrate.py exited 5; plan stays in in-progress/` and auto-filed `cli-fail-work-roof-target-generator.local.md` with no traceback. Exit 5 is `PARTIAL_RUN_EXIT`, an ordinary partial run.

What the code does today (read on `main`, 2026-12-05):
- `orchestrate.execute_task()` gives each step `MAX_ATTEMPTS = 2` chats on one endpoint. An explore-only reply ends the step at once (`break`).
- `orchestrate.main()` fails over to the next endpoint **only when 0 steps are ok** across the whole pass. One good step means the failed steps never see another endpoint.
- Steps run in sequence, but a failed step does not stop later steps. Later steps that build on it then run against a broken tree.
- `work_once.run_orchestrate_with_resume()` re-runs the **whole** orchestrate run up to `RESUME_CAP = 5` times, and only for the `remote-give-up` class. It does not start from the failing step.
- `anchor_client._post_with_retry()` retries a read timeout twice with the default 600 s `timeout`. One stuck endpoint can take about 30 minutes for a single attempt.
- `anchor_ops` `work.claim` files an incident plan for **any** non-zero orchestrate exit, including 5.
- The per-step "Verify by" check is added by `work-step-verify-by-never-run` (commit `c0f08fd` on `feature/work-step-verify-by-never-run`, not yet on `dev`). This plan builds on its per-step check results and `unverified` status.

Operator decisions (2026-12-05):
1. When the budget is used up and a step still fails its check, the plan **is parked in `review-needed/`, flagged**: the failed or unverified steps and their last check output are listed in the plan. The CLI also files **a bug** carrying the run report and any relevant backtraces.
2. The budget is **wall-clock plus attempts per step**: several attempts per step, rotating endpoints and feeding back the last check output, under a configurable cap for the whole run. Calls use short timeouts and a reachability check, so a dead endpoint fails fast.
3. Working one step (one acceptance item) per remote chat is acceptable and preferred.

## Constraints
- Mythos-core rule 6 still holds **per model**: never a third attempt to the same endpoint on the same step. Extra attempts come from rotating endpoints in `executor_try_order()`, and `should_stop()` keeps its ledger check.
- A scope or role violation (`failed-scope`, `failed-role`) and `refused-fit` are still hard stops. They do not retry, do not park in review, and stay in-progress with an incident, as today.
- A run that changed nothing (no commit on the feature branch) never parks in `review-needed/`: an empty claim stays in-progress. The bug is still filed.
- Commits still go through `commit_prep` on `feature/<slug>`. Flagged work that fails commit-prep is committed with the existing partial prefix and the red gate is recorded in the report. It is never committed on `dev`/`main`.
- Defaults are configurable: per-step attempts (`--step-attempts`, `ANCHOR_WORK_STEP_ATTEMPTS`, default 4) and run budget (`--time-budget`, `ANCHOR_WORK_TIME_BUDGET`, default 60 minutes).
- Model quirks such as per-endpoint timeouts stay in `anchor_client.py` quirks handling, never in callers.
- Unattended runs (`work_once.py`, fleet) use the same step driver. Their finish policy (autonomous critic loop, no `review-needed/`) is unchanged by this plan.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Failing tests from the roof-target run. Step 1 fails its check on endpoint A twice and passes on endpoint B while step 2 is already ok: today it ends exit 5 with no failover, and it must end ok. A step that never passes within budget must end parked and flagged, with one bug filed and no `cli-fail-*` incident. | `tests/test_orchestrate.py`, `tests/test_anchor_cli.py` | `pytest -q -p no:cacheprovider tests/test_orchestrate.py tests/test_anchor_cli.py` shows the new tests failing for the stated reason | reasoner |
| 2 | Step ledger: save each step's status, attempts, endpoints tried and last check output in the run directory. A resume skips steps already verified and starts at the first unfinished one. Replace the whole-run re-run in `run_orchestrate_with_resume()` with resuming from that ledger. | `scripts/orchestrate.py`, `scripts/work_once.py`, `tests/test_work_once.py` | `pytest -q -p no:cacheprovider tests/test_work_once.py tests/test_orchestrate.py` | reasoner |
| 3 | Step driver: work one step at a time. Each step may use up to `--step-attempts` attempts: two per endpoint, then the next endpoint in `executor_try_order()`. Every retry gets the last check output, apply error or explore-only note. An explore-only reply moves to the next attempt with `NO_TOOLS_RETRY_NOTE` instead of ending the step. A step that still fails stops the run before later steps, because later steps depend on it. | `scripts/orchestrate.py`, `tests/test_orchestrate.py` | step 1's failover test passes | reasoner |
| 4 | Time budget and fail-fast calls: check the run's remaining budget before every attempt. Probe endpoint reachability before dispatch and skip dead endpoints. On a read timeout, move to the next endpoint instead of retrying the same one; keep short retries for connection errors and 5xx. Cap each call's timeout at the remaining budget. | `scripts/orchestrate.py`, `scripts/anchor_client.py`, `tests/test_orchestrate.py`, `tests/test_anchor_client.py` | `pytest -q -p no:cacheprovider tests/test_orchestrate.py tests/test_anchor_client.py` | mid |
| 5 | Outcome. All steps verified: unchanged (commit, park in `review-needed/`). Budget used up with commits on the branch: commit the work, append a `## Run report` to the plan (each step's status, attempts, endpoints, last check output, capped), park it in `review-needed/`, and file one bug with the report and any tracebacks from the run transcripts. Nothing committed, or a hard stop: stay in-progress and file the bug. Ordinary partial exits no longer file `cli-fail-*` incidents. | `scripts/anchor_ops.py`, `scripts/commit_prep.py`, `scripts/incident_plan.py`, `tests/test_anchor_cli.py` | step 1's park-and-flag test passes; full `pytest -q -p no:cacheprovider tests` | reasoner |
| 6 | Docs, skill text, CHANGELOG: describe the step driver, the budget flags and the flagged review outcome. Update `/work` and `/review` text so a flagged CLI park is a legitimate `review-needed/` entry that `/review` shows first. | `.claude/commands/work.md`, `.claude/commands/review.md`, platform mirrors, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py` and `ruff check .` | mid |

## Risks
- More attempts cost more tokens. The per-step cap and the run budget bound it, and both are reported.
- Stopping at the first failed step leaves later steps undone. That is intended: the report says which steps never ran.
- Parking imperfect work in `review-needed/` loosens "Done when holds". The `## Run report` flag and the bug keep it visible, and `/review` must show it before the survey.

## Escalation triggers
- `work-step-verify-by-never-run` is not on `dev` when step 2 starts: stop and report. Do not re-implement per-step checks here.
- Mirrors of `.claude/commands/work.md` drift beyond what `check_docs_sync.py` covers: list them in Deferred and do not hand-edit unknown copies.

## Done when
- Replaying the roof-target failure in tests ends with the plan in `review-needed/` and flagged, or in in-progress when nothing was committed. One bug is filed with the report. No `cli-fail-*` incident is created for a partial run.
- A step that fails twice on one endpoint and passes on another ends `ok` without re-running steps that already passed.
- A dead or stalled endpoint costs at most one short probe or one capped call before the run moves on, and the whole run respects `--time-budget`.
- `pytest -q -p no:cacheprovider tests`, `ruff check .` and `python3 scripts/check_docs_sync.py` pass.

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: tests/test_orchestrate.py
    action: modify
    why: "Failing tests: per-step failover after another step passed, budget stop, transport error moves on"
    steps: [1, 3, 4]
  - id: C2
    path: tests/test_anchor_cli.py
    action: modify
    why: "Failing tests: exhausted run with commits parks flagged in review-needed and files one bug, no cli-fail incident"
    steps: [1, 5]
  - id: C3
    path: scripts/step_ledger.py
    action: add
    why: "Load and save each step's status, attempts, endpoints and last check output for resume"
    steps: [2]
  - id: C4
    path: scripts/orchestrate.py
    symbol: main
    action: modify
    why: "Replace the whole-pass failover rounds with a step driver that uses the ledger, budget and deadline"
    steps: [2, 3, 4]
  - id: C5
    path: scripts/orchestrate.py
    symbol: execute_task
    action: modify
    why: "Cap attempts and call timeout by the run budget; return failed-transport instead of crashing on a request error"
    steps: [3, 4]
  - id: C6
    path: scripts/orchestrate.py
    symbol: execute_with_continuations
    action: modify
    why: "Pass the attempt cap and deadline through to execute_task"
    steps: [3, 4]
  - id: C7
    path: scripts/work_once.py
    symbol: run_orchestrate_with_resume
    action: modify
    why: "Share one deadline across resumes, stop resuming once the run budget is spent, hand back the last run payload"
    steps: [2, 4]
  - id: C8
    path: scripts/work_once.py
    symbol: classify_orchestrate_run
    action: modify
    why: "A run that spent its budget is not a remote give-up to resume"
    steps: [2]
  - id: C9
    path: tests/test_work_once.py
    action: modify
    why: "Resume shares the deadline and stops when the budget is spent"
    steps: [2]
  - id: C10
    path: scripts/anchor_client.py
    symbol: _post_with_retry
    action: modify
    why: "A read timeout fails over at once instead of being retried on the same endpoint"
    steps: [4]
  - id: C11
    path: tests/test_anchor_client.py
    action: modify
    why: "Read timeout is not retried; connection errors and 5xx still are"
    steps: [4]
  - id: C12
    path: scripts/work_report.py
    action: add
    why: "Render the plan's Run report and collect tracebacks from a run payload"
    steps: [5]
  - id: C13
    path: scripts/anchor_ops.py
    symbol: op_work_claim
    action: modify
    why: "Park a flagged run with commits in review-needed, file one work-incomplete bug, keep hard stops as today"
    steps: [5]
  - id: C14
    path: scripts/incident_plan.py
    symbol: file_run_report
    action: add
    why: "Write or append the work-incomplete bug carrying the run report and tracebacks"
    steps: [5]
  - id: C15
    path: anchor/cli.md
    action: modify
    why: "Describe the step driver, budget flags and flagged review outcome"
    steps: [6]
  - id: C16
    path: docs/docs/tooling/plan-verbs.md
    action: modify
    why: "Mirror of anchor/cli.md"
    steps: [6]
  - id: C17
    path: CHANGELOG.md
    action: modify
    why: "Changed entry for anchor work"
    steps: [6]
```

## Review notes
/review 2026-12-05: critic REVISE on 98776be; operator chose "Fix all, re-review".
- M1: rule 6 per (step, actual endpoint): count chats per endpoint name inside the step across hops/escalations and reruns; `human-report` rotates to the next endpoint instead of ending the step; `dead` records the endpoint that actually failed.
- M2: with no worktree, "committed" must come from whether any step applied (not `before is None`); clear the ledger at the root orchestrate used.
- M3: `anchor watch` must not auto-land a flagged park (skip land or force REVISE when `flagged`).
- n1: a ReadTimeout in `review()` (critic) or the planner must not crash the run; fall back to "critic skipped".
- m1: ledger stores HEAD sha and is ignored on mismatch; `anchor work --finish` clears it.
- m2: `--deadline` injection respects `--time-budget` in extra, handles `--deadline=N`, no IndexError.
- m3: docs/CHANGELOG: fit refusals rotate endpoints; exit 2 only if all refuse.
- m4: count attempts across handoff windows.
- m5: `--no-commit` error message names the real cause.
- n2: work-incomplete append numbering counts `## Run N —` only.
- Review fixes in ac00a13 (2026-12-05): all of M1–M3, n1, n2, m1–m5 addressed; 1980 passed, 5 skipped; ruff clean; docs sync OK. Not separately tested: `anchor work --finish` clearing the step record (one call to `step_ledger.clear` at the finish worktree).
- /review 2026-12-05 (second pass): critic REVISE on ac00a13, all ten first-pass findings confirmed fixed; one new finding (a rerun at the same commit was a dead end after a spent run kept nothing). Operator chose "Add --fresh-steps, then Approve". Fixed in 230db30 (`anchor work --fresh-steps`, dead-end hint, nits, tests for the record helpers, cwd/--finish clears, planner exit). Gates: 1990 passed, 5 skipped; ruff clean; docs sync OK. dev fast-forwarded to 230db30.
