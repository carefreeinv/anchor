# Plan: Several watchers can safely share one repo

- **Priority:** P1
- **Slug:** multi-watcher-safety
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `cli-git-operation-policy` (features/; same git call sites —
  **this plan owns the per-repo git lock helper (Step 3); that plan consumes it and
  must not add a second one**; bugs-before-features ordering already runs this first),
  `watch-release-leftovers` (drafts/, P3; same `_commit_release` / `_review_key` area —
  take it after this lands)

## Likely touch points
- `scripts/anchor_cli.py: _default_agent_id()` — every terminal gets `anchor-<user>`
- `scripts/anchor_ops.py: _record_lane_commit(), git_ff_pull(), ff_mainline(), op_work_claim(), _watch_cycle(), _watch_review(), pick_review_slug(), op_watch_loop()`
- `scripts/worktree_for_agent.py: ensure_worktree(), ensure_integration_branch()`
- `scripts/plan_lease.py: claim(), claim_and_move(), renew()`
- `scripts/work_once.py: run_orchestrate_with_resume()`
- `tests/test_anchor_cli.py`, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md`

## Progress
- [x] Step 1: Multi-watcher test harness
- [x] Step 2: One identity per running watcher
- [x] Step 3: Per-repo lock around shared git changes
- [x] Step 4: Review claims
- [x] Step 5: Every queued plan gets reviewed
- [x] Step 6: Lease renewal and stuck-plan handling
- [x] Step 7: Docs and CHANGELOG
- [x] Done when holds

## Refresh 2026-12-01
`watch-land-release-repeat-review` (the review record Step 5 reuses) is completed, so
there is no unmet dependency. All function names in Likely touch points still exist
in `scripts/` (`claim()` also exists in `plan_store.py` and `lease_branch.py` — Step 4
must use the one the watcher path actually calls). This is defect work (stranded plans,
crashed watchers), so it belongs in `bugs/`.

## Goal
An operator can run `anchor watch` in several terminals on one repo: each plan is
worked and reviewed by one watcher at a time, code lands on its own branch, and a
collision or crash neither ends the other watchers nor strands a plan.

## Context read
Observed 2026-11-26 on `dev` at `8366a31`: two watchers, two ready plans, a slow
local fake model, one run per setup (timing dependent). Script (session scratch,
may be gone): `scratchpad/multi/run.sh`.

| Agent ids | `.plans/` | Result |
|---|---|---|
| distinct | untracked | both plans built; same plan reviewed by both at once |
| distinct | tracked | one watcher exited 2 (`plans-only commit failed ... Unable to create ...`), its plan left in `in-progress/` |
| default | untracked | `git branch agent/anchor-dl dev` exit 128; plan left in `in-progress/` |
| default | tracked | one shared worktree: `feature/p2` got both plans' files, `feature/p1` none, and the critic still accepted `p1` |

- Both watchers kept re-reviewing `p1`; `p2` was reviewed once. `pick_review_slug`
  always returns the top queued plan.
- Claim exclusivity held: 150 rounds of 8 processes with distinct ids and 300
  rounds of 2 sharing an id each had exactly one winner on a single plan.
- `claim()` lets the same agent id release and retake an active lease.
- Leases last 24h. `renew` is reached from explicit heartbeat commands; none found
  in the run path.
- Not tested: three or more watchers, concurrent land, promote or release,
  watchers on different machines, real models.

## Constraints
- Default start (`anchor watch`, no flags) must be safe in several terminals.
- An explicit `--agent-id` keeps working; resuming your own plan after a restart
  must stay possible.
- Hold the git lock only around git changes, never during a model call.
- Never break a lock or lease held by a live process. Never reclaim a plan without
  the existing explicit recover rules.
- Never delete `.git/index.lock` or another git lock file.
- Stdlib only; works with tracked and untracked `.plans/`.
- Keep the remote lease branch behavior.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Test harness: start N watcher processes on a scratch repo with a fake model; cover the four setups above. Failing tests first | `tests/` | The new tests fail on current code | mid |
| 2 | Give each watcher process its own id by default, shown in the start line; refuse to start when a live local process already uses the id; handle a stale record from a dead process | `scripts/anchor_cli.py`, `scripts/anchor_ops.py`, tests | Two default watchers get different ids and worktrees; a duplicate explicit id is refused | reasoner |
| 3 | One per-repo lock (shared across worktrees) around pull, lane move plus commit, branch and worktree creation, merge, promote, tag and push; bounded wait; a collision is logged and retried next tick, not fatal | `scripts/anchor_ops.py`, `scripts/worktree_for_agent.py`, tests | Parallel lane commits all succeed; an external `index.lock` ends no loop and strands no plan | reasoner |
| 4 | Claim a plan before reviewing it, apply the verdict only while holding the claim, free it on exit or failure | `scripts/anchor_ops.py`, `scripts/plan_lease.py`, tests | Two watchers, one queued plan: one critic run | reasoner |
| 5 | Pick the highest-priority plan that is unclaimed and not yet reviewed at its current head (reuses the review record from `watch-land-release-repeat-review`) | `scripts/anchor_ops.py: pick_review_slug()`, tests | Two queued plans are both reviewed | mid |
| 6 | Renew the work lease while a run is active; after a failed run, log the stuck plan and the recover command, and return it to ready only if no work was produced | `scripts/anchor_ops.py`, `scripts/work_once.py`, `scripts/plan_lease.py`, tests | A short TTL does not expire mid-run; a failed setup leaves no silently stuck plan | reasoner |
| 7 | Document running several watchers, ids and recovery; CHANGELOG | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py`; docs build | mid |

## Risks
- A lock that outlives a crashed process would stall every watcher. Use an OS
  lock that the kernel frees, and test a killed holder.
- Returning a failed plan to ready can make watchers retry it forever. Bound it.
- OS locks and process checks differ on Windows and shared filesystems.

## Escalation triggers
- Safety needs a change to the lease file format or the remote lease branch.
- A correct fix needs separate clones per watcher instead of worktrees.

## Done when
- Three default-flag watchers on one repo, tracked and untracked `.plans/`,
  finish all ready plans: each feature branch holds only its own plan's changes,
  no watcher exits from a collision, and no plan is left in `in-progress/`.
- No plan is reviewed by two watchers at once, and every queued plan is reviewed.
- Concurrent land, promote and release attempts yield one result each; the others
  report a skip.
- A killed watcher leaves a lock the others can take and a plan with a logged
  recovery path.
- `ruff check .`, `python3 -m pytest -q`, `python3 scripts/check_docs_sync.py` pass.

## Work notes (2026-12-04, /work parallel batch — Opus executor, verified by orchestrator)

`feature/multi-watcher-safety` @ `96adb9a` (8 files, +1152/−89).

- Step 1: `tests/test_multi_watcher.py` (23 tests) — real watcher subprocesses with a fake model across tracked/untracked × setups, plus unit tests; 22/23 fail on pre-fix code.
- Step 2: each watcher takes the first free id of `anchor-$USER`, `anchor-$USER-2`, … via a kernel-freed `FileLock` (`agent=` on the start line); duplicate explicit id refused.
- Step 3: `worktree_for_agent.repo_lock()` — re-entrant per-repo lock at `<git-common-dir>/anchor-locks/repo.lock`, bounded wait (`ANCHOR_REPO_LOCK_TIMEOUT`, default 60s) → `RepoBusy`; wraps pull, lane commits, ensure worktree/integration, land, promote, release. Lane-commit failures are notes, not exits.
- Step 4: review claim = local lease on the `review-needed/` path, renewed by `plan_lease.heartbeat`; verdict applied only while held.
- Step 5: `pick_review_slug(skip=, later=)` skips foreign-claimed plans, sorts already-reviewed-at-head last.
- Step 6: work-lease heartbeat during runs (`WorkClaimParams.lease_ttl`); failed no-work run returns to ready (max 2), else recover command logged.
- Step 7: "Several watchers" paragraph in `anchor/cli.md` + `docs/docs/tooling/plan-verbs.md`; CHANGELOG.
- Gates: pytest 1910 passed / 5 skipped; ruff clean; docs-sync 12 in sync. Real-subprocess test passed 3× consecutively.

**Concerns for the reviewer:** human `anchor review` does not take the review claim (can still race a watcher); Windows (`msvcrt`) and network-FS locking untested; stranded-plan logging is same-machine only; return counts persist in `anchor-locks/watch-returns.json`; the released 0.5.0 CHANGELOG note ("multiple watchers unsupported") left as history. `cli-git-operation-policy` should reuse `repo_lock`.


## Review notes (2026-12-04 — /review Approve, merge NOT landed)

Critic verdict **ACCEPT** (no blockers); human survey **Approve + file draft**. The merge was
aborted on a **red `/commit-prep`**, so the plan stays here unmerged.

- `tests/test_multi_watcher.py::test_a_foreign_index_lock_ends_no_loop_and_strands_no_plan`
  fails in the **full suite** (`python3 -m pytest -q`: 1 failed) both on the `dev`-merged tree and on
  the unmerged branch @ `96adb9a` (a fresh detached checkout: 1 failed, 1909 passed — the executor's
  "1910 passed" did not reproduce). It passes alone (3/3) and with `tests/test_multi_watcher.py`
  alone; pairing it with `test_anchor_ops*`, `test_watch*`, `test_worktree*`, `test_plan_lease*`
  does not reproduce it. Failing assertion (line ~321): `review-needed/p1.md` absent after
  `watch --watch-cycles 1` with a foreign `index.lock`. Likely order-dependent shared state
  (module-level lock/identity state, env, or cwd) set by an earlier test file — bisect the 37
  files sorted before it.
- Merging also needs `dev` merged in first: `CHANGELOG.md` conflicts (both sides add under
  Unreleased/Fixed — keep all bullets).
- Edge-case findings (non-blocking) are filed as draft `multi-watcher-followups`.

Next: fix the order-dependent failure on this branch, merge `dev` in, re-run the full suite, then `/review multi-watcher-safety` again.

## Work notes (2026-12-05 — order-dependent failure fixed)

- Cause: `test_a_foreign_index_lock_ends_no_loop_and_strands_no_plan` reached the real endpoint
  registry through `watch`'s critic. Alone, the hosted endpoint returned 401 (no key), so the plan
  stayed in `review-needed/`. In the full suite an earlier test calls `anchor.main()`, which loads
  `.env` into the process; the key is then set, a real model answers REVISE, and the plan moves
  to `bugs/`. Not a product bug; the test was not hermetic.
- Fix (`09d122f`): the test stubs `ops._critic` with the not-delegated notes. A plugin that makes
  `anchor_cli.delegate` raise proves the test no longer reaches it.
- `dev` merged into the branch (`4a9c3f9`): kept both CHANGELOG Fixed bullets, re-stamped the
  plan-verbs mirror. Merged tree: ruff clean, docs-sync OK, `pytest tests` 1937 passed, 5 skipped.
  `dev` fast-forwards to the branch.

## Handoff
handed to /review 2026-12-05
