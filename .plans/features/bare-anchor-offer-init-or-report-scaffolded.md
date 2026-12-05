# Plan: Bare `anchor` offers to initialize the folder, or says it is already set up

- **Value:** medium
- **Priority:** P2
- **Slug:** bare-anchor-offer-init-or-report-scaffolded
- **Preferred models:** mid, coding-agent
- **Depends on:** none

## Likely touch points

- `scripts/anchor.py: main()` — dispatch for empty argv (after `is_verb_invocation`)
- `scripts/anchor.py: _refuse_empty_argv()` — today prints "nothing to do: run `anchor init`…" and exits 2
- `scripts/anchor.py: _refuse_bare_scaffold_inside_plans_tree()` — today prints "this tree already has .plans/ … did you mean `anchor work`?" and exits 2
- `scripts/anchor.py: find_manifest_path()`, `MANIFEST_CANDIDATES` — how "already scaffolded" is detected
- `scripts/anchor.py: scaffold_main()` — what `anchor init` runs; the yes-path calls it
- `tests/test_anchor.py: test_bare_anchor_inside_plans_tree_hints_work()`, `test_bare_anchor_outside_plans_tree_names_init()`
- `docs/docs/tooling/plan-verbs.md` / `anchor/cli.md` — wherever bare `anchor` is documented (confirm during Step 1)
- `CHANGELOG.md`

## Progress

- [ ] Step 1: Pin today's bare-`anchor` behavior and its docs
- [ ] Step 2: Detect project state (scaffolded / has `.plans/` only / neither)
- [ ] Step 3: Not scaffolded + TTY → ask to initialize; yes runs the `anchor init` flow
- [ ] Step 4: Already scaffolded → "already set up" message, exit 0
- [ ] Step 5: Non-TTY behavior stays script-safe
- [ ] Step 6: Docs + CHANGELOG
- [ ] Done when holds

## Goal

Running `anchor` with no arguments in a folder does something useful instead of printing a
hint and exiting 2:

- **Folder not set up for Anchor:** on a terminal, the user is asked whether to initialize
  it. Yes runs the same flow as `anchor init`. No exits cleanly with a one-line pointer to
  `anchor init`.
- **Folder already set up:** a short message says the folder is already set up for Anchor
  and names the next commands (`anchor work`, `anchor plans`, `anchor draft`), exit 0.

This is the first slice of the interactive entry point. Later, the "already set up" branch
is where `anchor` opens the TUI (feature `anchor-interactive-tui`); this plan only builds the
seam, not the TUI.

## Context read

- Today (`scripts/anchor.py` `main()` → `_refuse_bare_scaffold_inside_plans_tree()` →
  `_refuse_empty_argv()`): bare `anchor` never scaffolds. Outside a `.plans/` tree it prints
  `nothing to do: run \`anchor init\` …` (exit 2); inside one it prints
  `this tree already has .plans/ at <root>; did you mean \`anchor work\` / \`anchor plans\`?` (exit 2).
  Both reproduced 2026-12-04.
- `anchor init` → `scaffold_main([])` scaffolds cwd with the interactive survey on a TTY
  (completed plan `cli-verb-anchor-init` moved scaffolding off bare `anchor` deliberately —
  this plan must not bring back *silent* scaffolding; it asks first).
- A scaffolded project has `.anchor-manifest.json` (`find_manifest_path()`), plus `.plans/`
  found by `plan_store.discover_project_root()`.
- `features/anchor-interactive-tui.md` (P3) already describes "not a project → ask to init;
  project → TUI". This plan ships the ask-to-init half now and the "already set up" message
  as a placeholder for the TUI.

## Depends on (detail)

- none. `anchor-interactive-tui` should later build on this plan (coordination only — not a
  blocker for this one).

## Constraints

- **Never scaffold without an explicit yes.** Default answer on an empty reply: decide in
  Step 3 (recommend **no** — a stray Enter must not write files into, e.g., `$HOME`).
- **Non-TTY stays script-safe:** no prompt, no scaffold. Keep a one-line hint; exit codes per Step 5.
- Verbs are unchanged: `anchor <verb>` and `anchor init` behave exactly as today.
- Flag-only invocations (`anchor --upgrade`, `--check`, …) keep current behavior.
- Python 3.10+, no new dependencies.

## Conventions

Small pure helper for the state check (returns an enum-like value) + thin I/O in `main()`;
tests drive it via `monkeypatch` on `sys.stdin.isatty` and `input`.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Read current bare-`anchor` paths + the two existing tests; find where bare `anchor` is documented | `scripts/anchor.py`, `tests/test_anchor.py`, docs | notes in Progress | mid |
| 2 | Add a state helper: `scaffolded` (manifest present), `plans_only` (`.plans/` found, no manifest), `none` | `scripts/anchor.py` | unit tests for all three states, incl. running from a subdirectory of a project | mid |
| 3 | `none` + TTY: prompt "This folder isn't set up for Anchor. Initialize it now? [y/N]"; yes → `scaffold_main([])`; no → pointer to `anchor init`, exit 0 | `scripts/anchor.py` | tests: yes calls scaffold, no/empty does not, EOF does not | mid |
| 4 | `scaffolded` or `plans_only`: print one line "already set up for Anchor at <root>" + next commands, exit 0 (see Decisions) | `scripts/anchor.py` | tests for both states and exit codes | mid |
| 5 | Non-TTY: never prompt or scaffold; `none` keeps today's hint (exit 2); `scaffolded`/`plans_only` print the already-set-up line (exit 0) | `scripts/anchor.py` | tests with `isatty` False | mid |
| 6 | Update the two existing tests' expectations and the docs that describe bare `anchor`; CHANGELOG entry | `tests/test_anchor.py`, docs, `CHANGELOG.md` | `pytest -q`, `ruff check .`, `python3 scripts/check_docs_sync.py` | small |

## Risks

| Risk | Mitigation |
|------|------------|
| Accidental scaffold of the wrong directory (e.g. `$HOME`) | Default **No**; prompt names the absolute path being initialized |
| Scripts relied on exit 2 for bare `anchor` | Non-TTY `none` keeps exit 2; only the already-set-up case moves to 0 |
| Reintroducing what `cli-verb-anchor-init` removed | Scaffold only on explicit yes; `anchor init` remains the scriptable path |

## Escalation triggers

- Detecting "already set up" needs more than manifest + `.plans/` (e.g. per-platform files) → stop and ask.
- The prompt needs a real TUI library → out of scope; that is `anchor-interactive-tui`.

## Decisions (resolved 2026-12-05)

1. `plans_only` (has `.plans/`, no `.anchor-manifest.json`) counts as **already set up** —
   same message, exit 0. No adoption prompt.
2. The already-set-up message stays **one line** (no project summary) until the TUI lands.

## Done when

- [ ] On a TTY in a non-Anchor folder, bare `anchor` asks before initializing; yes produces the same scaffold as `anchor init`; no / empty reply / EOF writes nothing
- [ ] In a scaffolded project or a `.plans/` tree (from its root or a subdirectory), bare `anchor` says it is already set up and exits 0
- [ ] Non-TTY bare `anchor` never prompts or writes files
- [ ] `anchor <verb>`, `anchor init` and flag-only invocations are unchanged
- [ ] Full suite, ruff, docs-sync green; docs and CHANGELOG describe the shipped behavior
