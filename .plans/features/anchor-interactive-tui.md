# Plan: Bare `anchor` launches a plan-workflow TUI

- **Value:** medium
- **Priority:** P3
- **Slug:** anchor-interactive-tui
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Release:** tui (after cli-follow-on)
- **Soft coord:** `cli-harness-free-work-review` (verbs stay the engine; this
  is a TTY shell over them). Bare `anchor` today in a `.plans/` tree exits 2
  (`_refuse_bare_scaffold_inside_plans_tree`).

## Likely touch points
- `scripts/anchor.py` — `main`, `_refuse_bare_scaffold_inside_plans_tree`
- `scripts/anchor_cli.py` — `is_verb_invocation`, new `tui` / empty-argv path
- `scripts/anchor_ops.py` — existing `@_op` verbs (do not reimplement)
- `scripts/plan_store.py` — `discover_project_root`
- `tests/test_anchor_cli.py`
- `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`

## Progress
- [ ] Step 1: TTY empty argv → TUI, not scaffold-refuse
- [ ] Step 2: Uninitialized dir: prompt to init, then TUI
- [ ] Step 3: Initialized: menu for draft/work/review/promote/release
- [ ] Step 4: Tests + docs
- [ ] Done when holds

## Goal
On a **TTY**, `anchor` with **no verb** (cwd is the project) opens an
interactive, Cursor-like plan shell. If the directory is not an Anchor
project, it **asks** whether to init (scaffold `.plans/` + doctrine) and
continues on yes. If it already has `.plans/`, the TUI lists lanes and
lets the operator **draft, promote, work, review, release** by calling the
existing CLI ops — not a second workflow.

## Context read
- `bin/anchor` execs `scripts/anchor.py`. Empty argv is **not** a verb
  (`is_verb_invocation` is false), so `main` runs the **scaffolder**. In a
  tree that already has `.plans/`, `_refuse_bare_scaffold_inside_plans_tree`
  prints “did you mean `anchor work` / `anchor plans`?” and exits 2.
- Verbs already cover the loop: `draft`, `work`, `review --promote`,
  `release`. JSON + `Prompter` exist for TTY questions.
- Headless / CI: empty argv must **not** hang. Keep current non-TTY
  behavior (refuse or `--help`), never a curses app.
- `anchor /path` and `anchor --upgrade` stay scaffold. `anchor work` etc.
  stay one-shot verbs.

## Design (do not re-litigate)
**v1 is a stdlib REPL** (`input` / existing `Prompter`), not Textual/Cursor
electron. One screen: lane counts (`plans` JSON), a numbered action list,
and a prompt. Actions invoke `anchor_ops.run(...)` in-process with
`Mode(interactive=True)` — same survey flags as today (`--approve` becomes
a choose() on the critic package). Init: confirm, then existing scaffold
entry for cwd (dry-run print first). Quit: `q` / EOF.

Later (out of this plan): pane layout, live critic stream, mouse. Do not
add a PyPI TUI extra in v1.

`ANCHOR_TUI=0` or `anchor --no-tui` keeps the current refuse/scaffold path
for operators who want it.

## Constraints
- P3 — do not block cli-follow-on / 0.4.x patches.
- No new required dependency.
- Headless empty argv: no TUI, exit as today (or print one line + exit 2).
- Do not merge `main` from the TUI; release still never merges.
- Docs: `anchor/cli.md` + docs-sync `plan-verbs.md`. CHANGELOG Unreleased
  Added when this ships.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Empty argv + TTY + `.plans/` → start TUI; headless unchanged | `anchor.py`, `anchor_cli.py` | pytest: TTY mock enters tui; non-TTY still exit 2 | mid |
| 2 | No `.plans/`: prompt init; yes runs scaffold for cwd then TUI; no exits 0 | `anchor.py` scaffolder hook | pytest: answers no → 0, no files | mid |
| 3 | TUI actions: list, draft (brief), promote, work (--no-run default in TUI unless operator asks --run), review survey, release --dry-run (tag only on confirm) | `anchor_ops.py` callers only | pytest: fake ops, one action each | mid |
| 4 | `anchor/cli.md` + plan-verbs + tests | docs, CHANGELOG | `pytest tests/test_anchor_cli.py -k tui -q`; docs-sync | small |

## Risks
- Accidental `--run` from the TUI on a laptop with NVIDIA. Mitigation:
  default work action is `--no-run`; `--run` is an explicit menu item.
- Scaffold prompt in a random home directory. Mitigation: print the
  absolute cwd and require yes.

## Done when
- `anchor` on a TTY in this repo opens the menu (or a test double of it)
  instead of exit 2.
- `anchor` on a TTY in an empty tmp dir asks to init and does not
  scaffold without yes.
- `anchor work` still one-shot.
- Headless `anchor` with no args does not wait on stdin.
