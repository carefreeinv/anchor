# Plan: Bare `anchor` claims a parent folder's project from inside a separate git repo

- **Priority:** P1
- **Slug:** bare-anchor-claims-parent-project-across-repo
- **Preferred models:** mid, coding-agent
- **Depends on:** none

## Likely touch points

- `scripts/anchor.py: anchor_project_root()`
- `tests/test_anchor.py` — bare-anchor tests
- `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md` — bare `anchor` paragraph
- `CHANGELOG.md`

## Progress

- [x] Step 1: Failing test for a nested git repo under an Anchor project
- [x] Step 2: Stop the upward search at the current git repository's root
- [x] Step 3: Docs + CHANGELOG
- [x] Done when holds

## Goal

Bare `anchor` in a git repository that is not set up for Anchor offers to initialize it,
even when a folder above the repository is an Anchor project.

## Context read

- Reported 2026-12-05: in `~/gigs-vm/carefreeinvestments/business-workbenchbuddies/device-arm-soldering`
  (its own git repo; no `.plans/`, no manifest) bare `anchor` printed
  `already set up for Anchor at /home/dl/gigs-vm/carefreeinvestments`. That parent folder has
  `.plans/` and `.anchor-manifest.json` and is not a git repo.
- `anchor_project_root()` (shipped by `bare-anchor-offer-init-or-report-scaffolded`) walks every
  ancestor up to `$HOME`. A git repository root is a project boundary: markers above it belong to
  another project.
- Linked worktrees must keep binding to their primary checkout (`plan_store._git_primary_checkout`).

## Constraints

- Outside any git repo, keep today's walk (nearest marker below `$HOME`).
- Do not change `plan_store.discover_project_root()` (many callers); see Deferred.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Test: Anchor project folder containing a nested `git init` repo; bare `anchor` in it (and a subdir) offers init / exits 2 non-TTY | `tests/test_anchor.py` | test fails before the fix | mid |
| 2 | Bound the walk at `git rev-parse --show-toplevel`; keep linked-worktree → primary mapping without climbing past the boundary | `scripts/anchor.py` | bare-anchor tests green | mid |
| 3 | Docs paragraph (both mirrors, re-stamp) + CHANGELOG Fixed | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `pytest -q tests`, `ruff check .`, `check_docs_sync.py` | mid |

## Deferred

- `anchor work` / `anchor plans` use `plan_store.discover_project_root()`, which also climbs past a
  git root. Whether that should change is a separate decision.

## Done when

- [x] In a git repo nested under an Anchor project, bare `anchor` does not report the parent as set up
- [x] Markers inside the repo (root or subdir) still report the repo; linked worktrees still bind to their primary (tests added after review)
- [x] Full suite, ruff, docs-sync green; docs and CHANGELOG describe the fix

## Review notes (2026-12-05, /review Needs Work)

Critic verdict REVISE; operator chose Needs Work. The fix (b32090a on
`feature/bare-anchor-claims-parent-project-across-repo`) was correct in every
scenario the critic ran by hand: worktrees, submodules, no git, `$HOME` dotfiles
repo. Nothing climbed above the repo root. Keep the branch; add to it:

1. **(major) Worktree tests.** Done-when item 2 had no test, and b32090a rewrote that
   logic (`primary_plans()` in `anchor_project_root()`, `scripts/anchor.py`). In
   `tests/test_anchor.py`, add three cases, each with a primary repo that holds a tracked
   plan file:
   - (a) a linked worktree with an empty `.plans/` skeleton binds to the primary;
   - (b) a linked worktree with no `.plans/`, run from a subfolder, binds to the primary;
   - (c) a worktree nested inside the primary (`var/worktrees/x`) with its own tracked plan
     reports itself.
2. **(minor) Git-failure fallback.** When `git rev-parse --show-toplevel` fails (git
   missing, timeout, run inside `.git/`), the walk is unbounded again. Say so in the
   docstring and in the docs paragraph (`anchor/cli.md` and its mirror), or choose a
   different fallback.
3. **(minor) Private helpers.** `anchor.py` calls `plan_store._git_primary_checkout` and
   `plan_store._plans_tree_has_plan_files`. Prefer one public plan_store helper, e.g.
   `linked_worktree_primary_with_plans(start)`.
4. **(minor) Manifest-only primary.** A worktree with no `.plans/`, whose primary has only an
   untracked manifest, falls through to the init offer. Decide whether to accept this and
   document it.
5. **(nit) Line wrapping.** Re-wrap the long line the docs paragraph change left in
   `anchor/cli.md` and `plan-verbs.md`.

## Change map

```yaml
version: 1
changes:
  - id: C1
    path: tests/test_anchor.py
    symbol: test_bare_anchor_stops_at_git_repo_root
    action: modify
    why: "Add linked-worktree cases next to the repo-boundary tests (review note 1)"
    steps: [1]
  - id: C2
    path: scripts/anchor.py
    symbol: anchor_project_root
    action: modify
    why: "Use the public plan_store helper; document the git-failure fallback (notes 2-4)"
    steps: [2]
  - id: C3
    path: scripts/plan_store.py
    action: modify
    why: "Add a public helper for a linked worktree's primary checkout with plans (note 3)"
    steps: [2]
  - id: C4
    path: anchor/cli.md
    action: modify
    why: "State the git-failure fallback; re-wrap the bare-anchor paragraph (notes 2, 5)"
    steps: [3]
  - id: C5
    path: docs/docs/tooling/plan-verbs.md
    action: modify
    why: "Mirror of anchor/cli.md; re-stamp"
    steps: [3]
```

## Handoff
handed to /review 2026-12-05
