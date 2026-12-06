# Plan: Multi-watcher follow-ups from review (return cap, returns-file lock, lane-commit visibility)

- **Priority:** P2
- **Slug:** multi-watcher-followups
- **Preferred models:** reasoner, coding-agent
- **Depends on:** multi-watcher-safety

## Likely touch points

- `scripts/anchor_ops.py: op_work_claim()` — `except WorktreeError` (~line 839) also catches `RepoBusy`
- `scripts/anchor_ops.py: _watch_settle_failed()`, `_watch_returns_write()`, `_watch_returns_clear()`, `WATCH_RETURN_CAP`
- `scripts/anchor_ops.py: _watch_work_line()` — prints `error`, not `notes`
- `scripts/worktree_for_agent.py: repo_lock()`, `_held_repo_locks`
- `tests/test_multi_watcher.py`

## Goal

Close the edge cases the `multi-watcher-safety` review found, so several watchers stay safe
under lock contention and failures are visible to the operator.

## Context read

From the 2026-12-04 `/review` critic of `multi-watcher-safety` (verdict ACCEPT, these as follow-ups):

1. **(Medium, verified)** `RepoBusy` subclasses `WorktreeError`; `op_work_claim` maps it to
   `work_produced=False`, so lock timeouts consume `WATCH_RETURN_CAP` (2) and can strand an
   innocent plan in `in-progress/`.
2. **(Medium)** `watch-returns.json` read-modify-write has no lock; concurrent watchers can lose
   each other's counts (atomic replace prevents corruption, not lost updates).
3. **(Medium)** `commit_lane_move` failures become `res.notes` only; human (non-JSON) watch output
   never shows them — durable failures (hook rejection, no git identity) are invisible.
4. **(Low)** `repo_lock` re-entrancy is per-process (`_held_repo_locks` module dict), not per-thread.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Handle `RepoBusy` separately: retry next tick / return to ready without counting | `anchor_ops.py` | new test: two `RepoBusy` timeouts do not park the plan | mid |
| 2 | Wrap returns-file read-modify-write in `repo_lock` | `anchor_ops.py` | concurrent-writer test keeps both counts | reasoner |
| 3 | Print "lane move not committed" notes on the watch status line | `anchor_ops.py` | test on human output | mid |
| 4 | Thread-local re-entrancy counter, or document the per-process limit | `worktree_for_agent.py` | unit test | mid |
| 5 | CHANGELOG (Fixed) | `CHANGELOG.md` | — | mid |

## Done when

- [ ] Lock timeouts never count toward the return cap
- [ ] Concurrent returns-file updates lose no counts
- [ ] Lane-commit failures appear in non-JSON watch output
- [ ] Re-entrancy scope is thread-safe or documented
- [ ] Full suite, ruff, docs-sync green; CHANGELOG records the fixes

## Added 2026-12-05 (from /review of multi-watcher-safety)

- **Untested path:** a critic verdict applied while a foreign `index.lock` is held moves the plan
  on disk (e.g. → `bugs/`) but the lane commit is refused (a note, by design:
  `scripts/anchor_ops.py` lane-commit helper). The next successful `git add .plans/` then sweeps
  that move in under another commit's message. Add a test for this, and either document it or
  re-try the pending lane commit on the next tick.
- **Suite hygiene:** tests that reach `watch`/`review` critics can call real endpoints once
  `anchor.main()` has loaded `.env` into the process. Add a session-wide fixture that blocks
  `anchor_cli.delegate` and restores `os.environ`.
