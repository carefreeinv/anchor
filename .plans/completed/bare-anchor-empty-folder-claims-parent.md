# Plan: Bare `anchor` in an empty folder reports the parent project instead of offering init

- **Priority:** P1
- **Slug:** bare-anchor-empty-folder-claims-parent
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Goal

Running bare `anchor` in a new, empty folder offers to set that folder up for Anchor, even
when a folder above it is an Anchor project. Today it reports the parent as "already set up",
so a user starting a new project under a parent folder cannot start it with bare `anchor`.

## Context read (2026-12-08)

- **Reported 2026-12-08:** bare `anchor` in a new empty folder under
  `/home/dl/gigs-vm/carefreeinvestments` printed that the parent was already set up.
  Reproduced:
  - Current `scripts/anchor.py` (dev): `already set up for Anchor at
    /home/dl/gigs-vm/carefreeinvestments`, followed by an update offer for the parent.
  - v0.5.0 (the `anchor` on PATH): `this tree already has .plans/ at …; did you mean
    anchor work / anchor plans?`, exit 2.
  - `anchor init` in the same folder works (it scaffolds the folder itself). Only bare
    `anchor` is wrong.
- The parent folder has `.plans/` and `.anchor-manifest.json` and is **not** a git repo.
- `anchor_project_root()` (`scripts/anchor.py`) walks every ancestor up to `$HOME` and stops
  at a git repository root. The completed plan `bare-anchor-claims-parent-project-across-repo`
  added the git-root stop and deliberately kept the full walk **outside** git ("Outside any git
  repo, keep today's walk"). This empty-folder case is the gap it left.
- `_bare_anchor()` reports `anchor_project_root(cwd)` when it finds one; otherwise it offers
  init on a terminal or calls `_refuse_empty_argv()` (exit 2, names `anchor init`).
- `_refuse_bare_scaffold_inside_plans_tree()` (flag-only argv such as `anchor --yes`) uses
  `plan_store.discover_project_root()`, which also climbs past an empty folder.
- Tests: `tests/test_anchor.py` `test_bare_anchor_*` (nearest marker, home marker, git root,
  worktree cases).

## Open decisions (operator, before Step 2)

1. **What counts as "empty".** Proposed: the folder has no entries other than hidden ones
   (names starting with `.`). A folder with any visible file or subfolder keeps today's
   behavior, finding the parent project.
2. **What the user sees.** Proposed: on a terminal, one line naming the parent
   (`inside the Anchor project at <parent>`), then the usual
   `<cwd> isn't set up for Anchor. Initialize it now? [y/N]`. Without a terminal, the same
   parent line, then `_refuse_empty_argv()`'s `anchor init` hint (exit 2, unchanged).
3. **Scope.** Proposed: bare `anchor` and the flag-only scaffold path only.
   `anchor work` / `anchor plans` / `anchor draft` keep finding the parent through
   `plan_store.discover_project_root()`; an empty folder is not a project yet.

**Decided (operator, 2026-12-08):** 1 only hidden entries count as empty; 2 name the parent,
then offer init (non-TTY: parent line + `anchor init` hint, exit 2); 3 bare `anchor` and flag-only only.

## Constraints

- Non-empty subfolders of an Anchor project keep reporting the parent exactly as today.
- Git-repo boundaries and linked-worktree binding (from the completed plan) are unchanged.
- The `$HOME` stray-marker rule is unchanged.
- Nothing is written without the existing `[y/N]` confirmation; a non-terminal run never writes.
- Do not change `plan_store.discover_project_root()` (many callers).

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Failing tests: an empty folder (no git) under a folder with a manifest, and one under a folder with `.plans/` holding a plan. Bare `anchor` on a TTY offers init and names the parent; non-TTY exits 2 naming `anchor init`; a folder with one visible file still reports the parent; a folder holding only dotfiles counts as empty; `anchor --yes` (flag-only) in the empty folder is not refused as "already has .plans/" | `tests/test_anchor.py` | the new tests fail before Step 2 | mid |
| 2 | In `_bare_anchor()` and `_refuse_bare_scaffold_inside_plans_tree()`, treat an empty current folder (decision 1) whose found root is a different folder as not set up: print the parent line, then the existing init offer or refusal | `scripts/anchor.py` | `python3 -m pytest -q tests/test_anchor.py -k bare_anchor` | mid |
| 3 | Docs (bare `anchor` paragraph in both mirrors, re-stamp) and a CHANGELOG Fixed entry | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `python3 -m pytest -q tests`, `ruff check .`, `python3 scripts/check_docs_sync.py` | small |

## Done when

- [ ] Bare `anchor` in an empty folder under an Anchor project (not a git repo) offers init on
      a terminal and names the parent; without a terminal it exits 2 naming `anchor init`.
- [ ] A non-empty subfolder still reports the parent, and every existing `test_bare_anchor_*`
      test passes unchanged.
- [ ] Full suite, ruff and docs-sync green; docs and CHANGELOG describe the fix.

## Deferred

- Whether `anchor work` / `anchor plans` should also stop at an empty folder (decision 3).
- The `anchor` on PATH links to the main checkout, which is at v0.5.0 until PR #27 merges; the
  fix reaches that CLI only after main catches up (or the link is moved with `/install-anchor`).

## Likely touch points

- `scripts/anchor.py`: `_bare_anchor`, `_refuse_bare_scaffold_inside_plans_tree`, `anchor_project_root` (read only)
- `tests/test_anchor.py`: `test_bare_anchor_*`
- `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md`

## Progress

- [x] Step 1: failing tests for the empty-folder case (8 failed before the fix)
- [x] Step 2: empty current folder is not claimed by a parent project — 29090cf
- [x] Step 3: docs and CHANGELOG — gate green (2163 passed)
- [x] Done when holds (see deviation)

Deviation from Done when ("existing tests pass unchanged"): four existing tests ran bare
`anchor` from an *empty* non-git subfolder and expected the parent; under decision 1 that
folder is now a new project, so each test's subfolder gets one visible file (intent kept).
The rule also skips folders inside a git repository, where an empty folder is a subfolder
(three more existing tests rely on that; they pass unchanged).

## Change map

```yaml
version: 1
changes:
  - id: C1
    path: tests/test_anchor.py
    action: modify
    why: "empty-folder cases for bare anchor and the flag-only scaffold path"
    steps: [1]
  - id: C2
    path: scripts/anchor.py
    symbol: _bare_anchor
    action: modify
    why: "an empty folder under a project gets the init offer, naming the parent"
    steps: [2]
  - id: C3
    path: scripts/anchor.py
    symbol: _refuse_bare_scaffold_inside_plans_tree
    action: modify
    why: "flag-only anchor in an empty folder is not refused as a verb"
    steps: [2]
  - id: C4
    path: anchor/cli.md
    action: modify
    why: "bare anchor paragraph describes the empty-folder rule"
    steps: [3]
  - id: C5
    path: docs/docs/tooling/plan-verbs.md
    action: modify
    why: "docs mirror of anchor/cli.md"
    steps: [3]
  - id: C6
    path: CHANGELOG.md
    action: modify
    why: "Fixed entry"
    steps: [3]
```

## Handoff
handed to /review 2026-12-08

## Review notes (2026-12-08)
- /review Approve. Critic ACCEPT; low: `_empty_folder_below` docstring overstates git bounding for the
  flag-only path (`anchor --yes` in a fresh `git init` folder under a non-git parent is still refused;
  predates this plan, separate plan if wanted). Nits: test blank lines, unwrapped docs sentence.
- Covers non-git parents only; an empty folder inside a git-repo Anchor project still reports the parent.
