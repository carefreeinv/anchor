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

- [ ] Step 1: Failing test for a nested git repo under an Anchor project
- [ ] Step 2: Stop the upward search at the current git repository's root
- [ ] Step 3: Docs + CHANGELOG
- [ ] Done when holds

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

- [ ] In a git repo nested under an Anchor project, bare `anchor` does not report the parent as set up
- [ ] Markers inside the repo (root or subdir) still report the repo; linked worktrees still bind to their primary
- [ ] Full suite, ruff, docs-sync green; docs and CHANGELOG describe the fix
