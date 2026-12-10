# Plan: `anchor work` claims and commits a plan before finding the worktree is unusable

- **Priority:** P2
- **Slug:** work-claims-before-worktree-check
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Goal
A worktree that cannot take the next plan leaves the plan ready and files no misleading incident.

## Context read
Operator terminal run of bare `anchor work`, 2026-12-03, consumer project, checkout at `793b5f7`.

- The CLI claimed a ready plan, published the shared lease, and committed the lane move on `main`.
- It then refused: the per-agent worktree was dirty on another plan's branch (modified tracked `__pycache__` files, plus untracked source from the earlier run). The refusal is correct (`completed/worktree-reuse-dirty-across-slugs`).
- The plan stayed in `in-progress/`. `anchor_ops.py` returns "plan stays in in-progress/", while `work_once.py: _one_claim()` releases the claim on the same failure.
- A `P1` incident `bugs/cli-fail-work-<slug>.local.md` was filed for this expected precondition. It then became the next bare pick, ahead of real work.

## Constraints
- Never discard, reset or stash dirty worktree files.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Failing test: dirty agent worktree on another slug, then bare `work` | `tests/` | reproduces claim left behind | mid |
| 2 | Check the worktree before claiming; if the failure can only happen after, release the claim and lease | `scripts/anchor_ops.py`, `scripts/worktree_for_agent.py` | plan still ready, no lane commit | mid |
| 3 | Do not file an incident for a dirty-worktree refusal; print the dirty paths and next command | `scripts/anchor_ops.py`, `scripts/incident_plan.py` | no new file under `bugs/` | mid |

## Done when
- The step 1 test passes and `CHANGELOG.md` records the change.

## Progress
- [x] Step 1: repro `tests/test_anchor_cli.py::test_work_run_dirty_agent_worktree_leaves_the_plan_ready` (real git repo, agent worktree dirty on another plan's branch, bare `anchor work --run`) — fails on the old code
- [x] Step 2: with `--run`, `op_work_claim` commits the claim lane move only after `orchestrate_worktree_args` succeeds; on `WorktreeError`, `_hand_back_unusable_worktree` returns the plan to its ready lane via `plan_lease.return_to_ready` (lease, shared lease included, released). `anchor watch` opts out (`hand_back_unusable_worktree=False`) so its own capped hand-back (`WATCH_RETURN_CAP`) still stops a stuck setup from looping
- [x] Step 3: no incident for a dirty-worktree refusal — `incident_plan._SKIP_ERROR_RE` (`anchor work`) and a `DirtyWorktreeError` guard in `work_once._one_claim` (`--ensure-worktree`); dirty paths are named, never touched
- [x] Done when holds — full gate green (1992 passed, ruff clean, docs in sync), CHANGELOG + `anchor/cli.md`/mirror updated; commit `b24dba1` on `feature/work-claims-before-worktree-check`

Scope note: `scripts/work_once.py` was not in the Steps' Touches but files the same incident on the same refusal, so it got the one-line guard; `worktree_for_agent.py` needed no change.

## Handoff
handed to /review 2026-12-06

## Review notes
Needs Work — /review 2026-12-06 (fresh-context critic: REVISE; operator chose Needs Work).

- **Required:** `op_work_claim` now skips the claim's lane commit when `params.run` is set, but the `if ctx.run_orchestrate is None:` early return (no orchestrate hook — MCP/API transports) returns before the deferred `_record_lane_commit`, so the move to `in-progress/` is never committed. Commit before that return (or defer only when a hook exists), and add a test.
- Minor: any non-`WorktreeError` raised by the worktree step now leaves the claim moved and uncommitted; a try/finally (or hand-back) closes it.
- Minor: the incident skip keys on the message text `refusing to check out`; key on `res.data["worktree_dirty"]` instead.
- Nit: the lease assertion in `test_work_run_dirty_agent_worktree_leaves_the_plan_ready` is vacuous when `.leases/` is absent; assert the lease is released explicitly.
