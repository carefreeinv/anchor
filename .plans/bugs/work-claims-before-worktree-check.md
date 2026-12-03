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
