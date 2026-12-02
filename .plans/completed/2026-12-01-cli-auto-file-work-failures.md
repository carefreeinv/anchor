# Plan: `cli-auto-file-work-failures` — failed CLI work/review files a bug plan (retroactive record)

- **Value:** medium
- **Priority:** P2
- **Slug:** cli-auto-file-work-failures
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `cli-critic-not-delegated-auto-incident` (blocked/; extends this module for the
  `critic not delegated` outcome — return it to `bugs/` once this lands),
  `plans-duplicate-slug-across-lanes` (bugs/; incident slugs must stay unique across all lanes),
  `multi-watcher-safety` (bugs/; `anchor watch` ticks can fail concurrently — the append-to-existing-incident
  path must not corrupt a plan two watchers touch at once)

## Retroactive record (2026-12-01)
This plan was written **after** the implementation, because the work was done on a branch with no plan
in any lane (and `cli-critic-not-delegated-auto-incident` names this slug as a dependency). The commit was
rebased in a separate worktree; the original tip `f49c973` is preserved in the reflog. Rebased tip:
`3fce0ca` on `feature/cli-auto-file-work-failures`, 1 ahead and 0 behind `dev` (`ee05134`).

## Refresh
This is **landing existing work, not new design.** The implementation exists as one commit,
`f49c973` "File a bugs/*.local.md when CLI work/review cannot complete", on the unmerged branch
`feature/cli-auto-file-work-failures` (+609/−4 across 12 files, with `tests/test_incident_plan.py`).
It is 1 commit ahead of and 67 behind `dev` (checked 2026-12-01), and its plan record was never
filed, so nothing in any lane owns it. Meanwhile `.claude/commands/{work,review,draft,release}.md`
and the matching `.grok/skills/*/SKILL.md` already tell agents to file an incident with
`scripts/incident_plan.py` "when that module exists" and to honor `ANCHOR_NO_INCIDENT_PLANS=1`
— so `dev` currently documents a module it does not have.

## Goal
`anchor work`, `anchor review`, `anchor draft`, `anchor watch` and `work_once.py` write a private
`.plans/bugs/cli-fail-<verb>-<slug>.local.md` (in-flight plan path, argv, error, traceback when one
exists) when they cannot complete. Idle or usage outcomes (empty queue, missing slug, holder mismatch)
do not file; a repeat failure appends an `## Incident` section instead of a second plan;
`ANCHOR_NO_INCIDENT_PLANS=1` disables it; the original exit code never changes. It is on `dev` and
the skills' references to it are true.

## Context read
- `git show feature/cli-auto-file-work-failures:scripts/incident_plan.py` — 306 lines, stdlib + `plan_store`;
  `PREFIX = "cli-fail"`, `_SKIP_ERROR_RE` for idle/usage messages, `_FILE_VERBS`, `_FILE_ACTIONS`.
- Branch diff also touches `scripts/anchor_cli.py` (+38), `scripts/anchor_ops.py` (+14),
  `scripts/work_once.py` (+53), `scripts/anchor.py`, `pyproject.toml`, `tests/test_anchor_cli.py`,
  `CHANGELOG.md`, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, and a blog post
  `docs/blog/2026-11-23-cli-auto-file-work-failures.md`.
- Completed `skills-cli-fail-file-bug-and-fallback` is the skill-side half (the agent instruction);
  this plan is the CLI-side half it points at.
- `anchor_ops.py`, `anchor_cli.py` and `work_once.py` have changed heavily on `dev` since the branch point
  (watch loop, change-map offer, effort priority), so a clean rebase is not a given.
- Opened-and-read on 2026-12-01: the branch commit message and `incident_plan.py` head only. The tests and
  the `work_once.py` hunks have **not** been read — treat their behavior as unverified until Step 1.

## Constraints
- Land the existing behavior; do not redesign it. Any behavior the rebase forces to change is recorded in
  `## Result
Rebased `f49c973` → `3fce0ca` onto `dev` in a separate worktree (main checkout untouched). Full suite 1882 passed,
5 skipped; ruff clean; docs sync OK. No behavior was redesigned; the one judgment call is filing on a partial run
(see Step 2).

## How to verify
- `git rev-list --count dev..feature/cli-auto-file-work-failures` → 1; `git rev-list --count feature/cli-auto-file-work-failures..dev` → 0
- `python3 -m pytest tests/test_incident_plan.py tests/test_anchor_cli.py tests/test_work_once.py -q`
- `python3 scripts/check_docs_sync.py`; `ruff check .`

## Review notes (fresh-context critic, 2026-12-01 — first pass: REVISE)
- **Fixed, confirmed against `git diff dev`:** my conflict resolution had overwritten `dev`'s newer `--run` paragraph in
  `anchor/cli.md` and `docs/docs/tooling/plan-verbs.md` (partial-run, auto-resume, `--no-resume`, dirty-worktree
  sentences). Both files now differ from `dev` only by the new incident paragraph and the re-stamp.
- **Fixed (design call, recorded):** a partial run (`PARTIAL_RUN_EXIT`) no longer files a bug plan — it is resumable.
  No new test covers this; add one with Step 3.
- **Not fixed, low:** `_plan_rel(...)` is evaluated outside `_file_run_incident`'s try (an `OSError` from `resolve()`
  could escape); appends are not atomic across concurrent watchers; the skip regex is narrow and `did you mean` is
  generic (possible false negatives); `anchor_cli.py` now converts an uncaught `Exception` into an exit-2 envelope
  instead of propagating the traceback.
- Second fresh-context critic pass after the fixes: **ACCEPT** (no finding above LOW).
- Human survey: **Approve** + **Promote to main (local only)**, 2026-12-01. Fast-forwarded `dev` then `main` to `3fce0ca`; nothing pushed.

## Deferred / concerns
- Steps 3–4 (extra cases; live failing-run smoke). A failing `--run` against an unreachable executor hung rather than
  failing fast — worth knowing, separate from this plan.
- Concurrent watchers appending to one incident plan (`multi-watcher-safety`) is untested.
- Blog post date 2026-11-23 predates the ship date.
- `/commit-prep` was not run as a skill after the amend.
