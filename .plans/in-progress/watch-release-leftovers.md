# Plan: Small leftovers in watch, release and status logging

- **Priority:** P3
- **Slug:** watch-release-leftovers
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `multi-watcher-safety` (bugs/; same `anchor_ops.py` watch and release
  code — land that first, then rebase this)

## Refresh 2026-12-01
- Moved to `bugs/`: every item is a defect in shipped `watch` / `release` behavior. Lands after `multi-watcher-safety` (same code).

## Likely touch points
- `scripts/anchor_ops.py` — `_commit_release`, `_restore_release_files`, `_unpushed_release`, `_fold_changelog`, `_review_key`, log redaction
- `tests/test_anchor_cli.py`

## Progress
- [ ] Step 1: Changelog edge cases
- [ ] Step 2: Failed or interrupted releases leave the tree clean
- [ ] Step 3: Push reporting, review key and redaction gaps
- [ ] Done when holds

## Goal
`anchor watch` and `anchor release` handle the minor cases found in review on
2026-11-26.

## Context read
Critic findings on `eb5e71b`, left open by operator approval:
- A changelog that already lists untagged version sections releases once per
  commit until the next version is absent; a rejected push of a tag without a
  Release commit is never reported.
- A symlinked `CHANGELOG.md` stays folded after a failed release.
- A test that edits `CHANGELOG.md` leaves it folded; SIGTERM during a release can
  leave version files edited; tests see untracked files.
- `pytest.ini` with no tests blocks releases (pytest exit 5).
- Offline, HEAD at a pushed release commit is reported as not pushed; a branch
  pushed without its tag counts as published while offline.
- Edits to the default registry or a local overlay do not force a re-review.
- Userinfo containing a slash and schemeless `user:token@host` are not redacted.
- A remote without atomic push rejects release pushes.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Release only when the changelog was actually folded; handle symlinks | `scripts/anchor_ops.py`, tests | A test per case | mid |
| 2 | Restore or report edited version files on every failure path, including SIGTERM | `scripts/anchor_ops.py`, tests | A test per case | mid |
| 3 | Fix offline reports, registry key and redaction; document the atomic-push requirement | `scripts/anchor_ops.py`, tests, docs | Tests; `python3 scripts/check_docs_sync.py` | mid |

## Done when
- Each listed case is fixed with a test or documented as a limit.
- `ruff check .` and `python3 -m pytest -q` pass.
