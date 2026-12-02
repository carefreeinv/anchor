# Plan: The CLI answers the executor's requests for plan facts and project files

- **Value:** high
- **Priority:** P1
- **Slug:** executor-cli-context-requests
- **Preferred models:** reasoner (Step 1 protocol and deny rules; security-adjacent), then mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Likely touch points
- `scripts/orchestrate.py: execute_task()` — single chat per attempt today; gains the request loop
- `scripts/orchestrate.py: read_touches_files(), _inject_skip_reason()` — existing file injection and secret/plans deny rules
- `scripts/plan_select.py: inventory(), dependency_status()` — plan list and dependency facts, already available in-process
- new module for the request handlers — pure checks separate from file reads
- `scripts/work_once.py: run_orchestrate()` — nested-run marker
- `tests/test_orchestrate.py`, `anchor/cli.md`, `CHANGELOG.md`

## Progress
- [ ] Step 1: Define the request format and deny rules
- [ ] Step 2: Send plan facts with every task
- [ ] Step 3: Answer file and plan-list requests in a bounded loop
- [ ] Step 4: Refuse nested runs and hide Anchor's own code
- [ ] Step 5: Reject unsupported success claims
- [ ] Step 6: Docs and changelog
- [ ] Done when holds

## Goal
A remote executor can get the plan facts and project files it needs from the CLI, without running any command.

## Context read
- 2026-11-26 run of `cli-fail-work-drawsvg-patent-figures` in `drone-module-cargo-receptacle`: the executor asked for `anchor work drawsvg-patent-figures`, `find`, `ls`, and the contents of the plan file and three Anchor scripts. Nothing ran. One reply claimed "Reproduced the CLI failure".
- `scripts/orchestrate.py`: `FILES` / `CONTEXT FILES` blocks, `.plans/` and secret deny rules, `execute_task()` attempt loop.
- A search of `scripts/router.py` and `scripts/anchor_client.py` found no tool-call support.

## Constraints
Operator rules, 2026-11-26:
- No recursive plan runs. The executor cannot start, claim, resume, finish or move a plan.
- The executor cannot read Anchor's scripts or other CLI internals through the CLI.
- The CLI supplies what it already knows: the loaded plan's path and the details within that plan.
- The CLI supplies the plan list itself, from the same data as `anchor work --list`.
- The CLI checks file existence itself. No `find`, `ls` or any shell.

Design rules:
- Requests are a fixed set of structured types: `exists`, `list_dir`, `read_file`, `search`, `list_plans`, `read_plan`. Anything else is refused with a reason.
- No request writes, executes or reaches the network. Changes still arrive only as patches.
- Paths resolve inside the worktree. Reuse the existing secret deny rules; refuse path and symlink escapes.
- `read_plan` is read-only and served by the CLI by slug. Patches to `.plans/**` stay denied.
- Cap requests per attempt and total bytes returned, within the endpoint's token budget.
- The loop is inside one attempt and does not change attempt or resume limits.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write the request and reply format, limits and deny rules | `anchor/cli.md` | each constraint above maps to a rule | reasoner |
| 2 | Add to each task prompt: loaded plan path and lane, dependency status, plan list, and exists/missing for every named path | `scripts/orchestrate.py` | test asserts the facts are in the prompt | mid |
| 3 | Implement the handlers and the loop | new module, `scripts/orchestrate.py`, tests | fake executor requests a file, gets it, returns a patch; escapes, secrets and unknown types are refused | mid |
| 4 | Refuse a plan run started from inside a plan run; refuse reads of the running CLI's own directory | `scripts/work_once.py`, new module, tests | nested run exits non-zero; Anchor script reads are refused | mid |
| 5 | Tell the executor that command output exists only when the CLI returned it; fail a task whose step needs a command run, naming that reason, instead of accepting a claim | `scripts/orchestrate.py`, tests | the false "Reproduced" reply is not `ok` | mid |
| 6 | Document and record | `anchor/cli.md`, `CHANGELOG.md` | `python3 -m pytest -q` | small |

## Scope decision
- Operator, 2026-11-26: "I won't use the Anchor CLI to maintain Anchor itself." The ban on reading Anchor's code needs no exception for Anchor-on-Anchor work. Execute this plan outside the Anchor CLI.

## Risks
- File contents go to a remote endpoint: deny rules must cover every request type, including `search` results.
- Text-format requests may be malformed on weaker models; refuse clearly and count against the cap.
- Steps that require running a command still cannot be completed by the executor.

## Done when
- An executor that asks for a project file receives it and can patch against it in the same attempt.
- Nested runs, Anchor-internal reads, secret reads, path escapes and unknown request types are refused, each with a test.
- No request type runs a subprocess on the executor's behalf.
- The full test suite is green.

## Deferred / related
- `allowlisted-shell` draft (named commands such as tests) stays separate.
- `work-resume-explore-only-use-full-cap` bug: resumes become more useful once this ships.
- Incident plans filed in a dependent project should not list Anchor scripts as touch points, since the executor cannot read them there; file those in the Anchor repo.
