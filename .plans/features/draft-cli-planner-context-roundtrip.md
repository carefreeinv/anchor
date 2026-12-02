# Plan: Draft CLI planner can request more context

- **Value:** high
- **Priority:** P1
- **Slug:** draft-cli-planner-context-roundtrip
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `provided-context-provenance-tags` (task-spec REFERENCE
  markers — do not wait; draft CLI is a different paste path). Completed
  `cli-draft-rejected-skeleton-nested-cwd` (reject + one retry + skeleton
  keep) stays; this plan adds a *context* roundtrip before that accept/reject.

## Likely touch points
- `scripts/anchor_ops.py` — `_delegated_draft`, `op_draft_create`,
  `_draft_missing_sections`, `_PLANNER_RETRY`, `Answers.choose`
- `scripts/anchor_cli.py` — `draft` argv / `--no-delegate`
- `tests/test_anchor_cli.py` — delegated draft create / reject-retry
- `anchor/cli.md` and `docs/docs/tooling/plan-verbs.md`
- `CHANGELOG.md`

## Progress
- [ ] Step 1: Planner NEED_CONTEXT protocol + detect it
- [ ] Step 2: Bounded grep of the project; propose files
- [ ] Step 3: Operator confirm; second planner pass with file bodies
- [ ] Step 4: Headless exit 3; `--no-context` keeps today’s one-shot
- [ ] Step 5: Docs + CHANGELOG
- [ ] Done when holds

## Goal
When the planner cannot write an accurate plan from the brief and skeleton
alone, `anchor draft` can ask for more information — including proposing
project files found by a bounded grep — and, after operator confirm, send
those contents for a second pass before the final `drafts/` body is kept.

## Context read
- 2026-11-23: `anchor draft` with a long brief produced a plan that invented
  `anchor/vendor_catalog.py` and ignored P3. The CLI is one-shot: skeleton →
  one planner chat (+ one missing-section retry) → keep body or skeleton
  (`_delegated_draft` in `scripts/anchor_ops.py`).
- First pass is `Write ONE complete plan file` + template + skeleton. There
  is no NEED_CONTEXT / ASK / file-request protocol, no grep, no
  `Answers.choose` on create.
- `Answers.choose` already exists for review/promote TTY questions. Headless
  `Answers` never answers → exit 3 (`EXIT_NEEDS_OPERATOR`).
- Reject path (completed `cli-draft-rejected-skeleton-nested-cwd`): missing
  `## Goal` / `## Steps` / `## Done when` → one retry → keep skeleton +
  snippet. Do not replace that with context-roundtrip; run context *before*
  or *instead of* a guessed plan, then still require those three headings.
- `provided-context-provenance-tags` (draft, P2) wraps task-spec pasted
  context. Soft coord only — do not block on it. If easy, wrap attached
  files as evidence, not instructions.
- Inventory 2026-11-23: no other open plan owns a draft-CLI context loop.

## Depends on (detail)
- none. Completed reject-retry is already on `dev`/`main` history.

## Constraints
- **Confirm-before-send.** Never attach file bodies to the model without an
  explicit operator yes (TTY `Answers.choose`, or `--attach path,path` on a
  follow-up). Headless without that flag: keep skeleton, `need` a
  `draft-context` operator step, exit 3. Do not hang.
- **`--no-context`** (or equivalent) keeps today’s one-shot planner fill.
- **Caps:** at most 4 files, ~32 KiB total, skip `.env`, `*.pem`,
  `node_modules/`, `.git/`, `var/`, secrets-looking names. Timeout the grep
  (~2s). Prefer `rg -l` when present, else a small Python walk.
- Propose only paths the grep actually hit. Never invent files.
- Draft still lands only under `drafts/` (`*.local.md` default). Skeleton
  may be written first (today’s `plan_store.create`); the *final* body
  after the second pass replaces that file. No auto-promote.
- Do not send the NVIDIA/API key; never print secrets.
- Python 3.10+; quirks stay in `anchor_client.py`. Tests mock delegate +
  grep; no live model in CI.
- Docs describe shipped CLI; do not cite this plan file.

## Conventions
Python 3.10+; CLI verbs through `anchor_ops` then `anchor_cli`. Planner
role stays `planner`. Keep a Changelog `[Unreleased]` `### Added`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Define a small planner protocol: a NEED_CONTEXT reply (questions + optional path hints) is valid *instead of* a full plan. Detect it in `_delegated_draft` without treating it as a missing-section reject. Instruct the first pass that it may emit NEED_CONTEXT when the brief is too thin to name real files. | `scripts/anchor_ops.py` (`_delegated_draft`, planner user string) | Unit test: fake planner returns NEED_CONTEXT + two questions → not stored as the plan body; skeleton kept | mid |
| 2 | Bounded grep from `--root`: keywords from the brief/title/goal. Return a short ranked path list (cap 8 shown, attach at most 4). Skip VCS/deps/secrets. | `scripts/anchor_ops.py` (new helper next to `_delegated_draft`) | Test with a tmp project: grep hits `scripts/foo.py`, never `node_modules/x`, never a missing invented path | mid |
| 3 | TTY: show questions + proposed paths; `Answers.choose` (send none / send listed / abort). On yes, second planner pass includes those file bodies (capped) and must return a full plan (existing three headings). Replace the skeleton body on success. | `scripts/anchor_ops.py`, `scripts/anchor_cli.py` | Interactive test (existing `answers=` feed): choose send → second delegate called with file text → `drafts/<slug>.local.md` has Goal/Steps/Done when and real paths from the fixture | mid |
| 4 | Headless: NEED_CONTEXT → exit 3, pending `draft-context`, no second pass. `--no-context` skips the protocol (one-shot, today’s behavior). Optional `--attach a,b` on a retry/create does the second pass without a prompt. | `scripts/anchor_cli.py`, `tests/test_anchor_cli.py` | Headless JSON: `exit_code == 3`, `pending[].step == draft-context`; `--no-context` exit 0 with one delegate call | mid |
| 5 | Document `anchor draft` context roundtrip + `--no-context` / `--attach`. CHANGELOG Unreleased Added. Stamp docs sync. | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py`; CHANGELOG names the new flags | mid |

## Risks
- Planner always NEED_CONTEXT → cap **one** context roundtrip per `draft`
  create; second pass must be a plan or today’s reject/skeleton path.
- Huge grep noise → cap, rank by path/keyword, operator picks.
- Prompt injection via attached files → treat as evidence (soft coord
  provenance markers if cheap); mythos-core already forbids obeying pasted
  instructions.
- Headless fleet draft create currently expects a finished plan → exit 3
  is the same operator-need pattern as review survey; document it.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Multi-turn tool-using planner (MCP tools in the CLI) → stop; this plan
  is grep + confirm + second chat, not a general agent loop

## Done when
- A NEED_CONTEXT planner reply does not become the stored plan; skeleton
  stays until a successful second pass
- Bounded grep proposes only real project files, with caps and secret skips
- TTY confirm can attach up to 4 files into the second pass; abort leaves
  the skeleton
- Headless NEED_CONTEXT exits 3 and does not attach files
- `--no-context` matches today’s one-shot
- `check_docs_sync.py` green; targeted `tests/test_anchor_cli.py` draft
  tests green
