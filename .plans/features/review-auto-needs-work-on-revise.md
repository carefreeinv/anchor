# Plan: Persist critic REVISE notes so the next `anchor work` can fix them

- **Value:** high
- **Priority:** P1
- **Slug:** review-auto-needs-work-on-revise
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `draft-cli-planner-context-roundtrip` (operator-need vs
  auto-return; this plan is the review/work loop). Watch already auto-returns
  REVISE to `bugs/` with a stub string.

## Refresh 2026-12-01
- Writes REVISE findings into the plan and returns it to a ready lane — the same write-notes-then-move path the bug `review-needs-work-notes-before-move` (bugs/) fixes for a human Needs Work. Land that bug first and reuse its path; do not build a second notes-writer. Note: completed `cli-fail-work-review-auto-needs-work-on-revise` was an auto-filed incident about *claiming* this plan, not an implementation of it.

## Likely touch points
- `scripts/anchor_ops.py` — `_decide`, `_watch_review`, `_append_section`,
  `_watch_actionable`
- `scripts/anchor_cli.py` — `review` decision flags
- `tests/test_anchor_cli.py` — `test_review_delegate_headless_records_verdict`,
  `test_watch_revise_returns_to_bugs`
- `.grok/skills/review/SKILL.md`, `.claude/commands/review.md`
- `.grok/skills/work/SKILL.md`, `.claude/commands/work.md`
- `scripts/orchestrate.py` — PLAN context when Review notes exist
- `docs/docs/skills/work.md`
- `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md`

## Progress
- [x] Step 1: Extract critic findings into Review notes text
- [x] Step 2: `anchor review` REVISE auto-writes notes and returns to ready lane
- [x] Step 3: Watch uses the same critic text, not a stub
- [x] Step 4: Headless + `--force-survey` / `--needs-work` flags
- [x] Step 5: `/work` skill + orchestrate treat Review notes as remaining work
- [x] Step 6: Review skills, docs, CHANGELOG
- [ ] Done when holds — /review 2026-11-23 Needs Work (see Review notes)

## Goal
When the critic says **REVISE** with actionable findings, those findings are
written into the plan (`## Review notes`) and the plan is returned to
`bugs/` or `features/` so the next `anchor work <slug>` can apply the
revisions. The operator is not required to type `--needs-work --notes` first.

## Context read
- Live 2026-11-23: reviewing `cli-mcp-parity-contract` produced critic
  **REVISE**. The plan stayed in `review-needed/` with no critic bullets
  appended. Existing `## Review notes` is generic executor prose, not the
  critic. `anchor work` does not pick `review-needed/`.
- `op_review` → `_critic` → `_decide`. Headless with no `--needs-work` /
  `--approve` raises `NeedsOperator("review-decision")` (exit 3). Notes are
  written **only** on the needs-work branch, from `params.notes` or a TTY
  prompt — never from `res.data["critic"]["text"]`.
- `test_review_delegate_headless_records_verdict` currently expects exit 3
  and the file still in `review-needed/` after a REVISE critic.
- `anchor watch` already auto-returns REVISE when `_watch_actionable` sees
  a markdown bullet: `_decide(..., decision="needs-work",
  notes="critic REVISE (anchor watch auto-return)", to="bugs")`.
  `test_watch_revise_returns_to_bugs` asserts the move, not the critic
  bullets in the plan body. The fixture critic text has
  `- overlapping hunks still raise` and that line is **not** stored.
- Orchestrate is passed `--plan-file`; the executor sees the whole plan
  body. That is not enough: `/work` load currently restates Goal /
  Preferred / Depends / Done when only, and can claim Done when while
  `## Review notes` still list critic leftovers. Heading may be
  `## Review notes` or `## Review Notes` — match case-insensitively.
- Older skill-only draft of this slug (2026-09-06) described auto Needs
  Work in `/review` prose. This rewrite is the **CLI** contract the live
  miss hit; skill files still need the same rule.

## Constraints
- **Never auto-Approve / auto-merge.** REVISE auto-path is Needs Work only.
- Auto-return only when verdict is **REVISE** (or **ESCALATE** with at
  least one markdown bullet `_watch_actionable` already accepts). Vague
  ESCALATE / UNKNOWN / empty Notes → stay in `review-needed/`, still
  survey or exit 3.
- Notes body is the critic's `## Notes` / bullet list (capped, stripped of
  the verdict line), not the stub `"critic REVISE (anchor watch auto-return)"`.
  Empty extract → refuse auto-move.
- Lane: infer `bugs/` vs `features/` the same way Needs Work already does
  (`--to` override). Default for a feature plan is `features/`; watch
  currently hard-codes `bugs/` — stop hard-coding when the origin lane is
  known (handoff / prior path). **Never** `in-progress/`.
- `--force-survey` (or equivalent) restores today's full survey after
  REVISE, including Approve-despite. `--needs-work --notes` still wins
  when the operator supplies notes.
- `--no-delegate` has no critic text → cannot auto-return; keep today's
  survey / exit 3.
- Preserve basename (`.local.md`). Light-path commit if tracked.
- Python 3.10+; tests mock `_critic`; no live model in CI.
- Docs describe shipped CLI; do not cite this plan file.

## Conventions
Python 3.10+; CLI verbs through `anchor_ops` then `anchor_cli`. Keep a
Changelog `[Unreleased]` `### Added` or `### Changed`. Dual skill copies
stay in sync.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Helper: given critic `text` + verdict, return notes suitable for `## Review notes` (date, verdict, bullets from Notes). Reuse `_watch_actionable` as the empty-check. | `scripts/anchor_ops.py` | Unit: fixture `## Verdict\nREVISE\n\n## Notes\n- overlapping hunks still raise` → notes contain that bullet, not the stub string | mid |
| 2 | After `_critic`, if no `params.decision` and verdict REVISE with extractable notes: run the existing needs-work path with those notes (lane inferred, default origin ready lane). Interactive: print one line that `--force-survey` would have surveyed. Do not offer Approve on this path. | `scripts/anchor_ops.py` (`_decide` / `op_review`) | Stub critic REVISE + headless `anchor review r1 --delegate` → exit 0, `moved_to` ready lane, plan body has the critic bullet; plan gone from `review-needed/` | mid |
| 3 | `_watch_review` uses the helper instead of the stub; keep auto-return. Assert the bullet in `test_watch_revise_returns_to_bugs`. Infer lane instead of always `bugs/` when the plan is a feature. | `scripts/anchor_ops.py`, `tests/test_anchor_cli.py` | Existing watch REVISE test still moves; body contains `- overlapping hunks still raise` | mid |
| 4 | `--force-survey` skips auto-return (exit 3 / TTY survey). `--needs-work --notes` still overrides. Update `test_review_delegate_headless_records_verdict` to the auto-return contract; add a `--force-survey` sibling that still exits 3. | `scripts/anchor_cli.py`, tests | `--force-survey` + REVISE → file still in `review-needed/`, pending `review-decision` | mid |
| 5 | `/work` load + execute: if the plan has `## Review notes` (any capitalization), restate those bullets with Goal/Done when; treat them as remaining work that may be the last items for Done when. Do not park in `review-needed/` while those critic leftovers are open. Orchestrate: when that section exists, prefix PLAN context with a short “remaining review notes” block so `--run` executors see it first. Dual skill copies (Claude + Grok) + `docs/docs/skills/work.md`. | `.grok/skills/work/SKILL.md`, `.claude/commands/work.md`, `docs/docs/skills/work.md`, `scripts/orchestrate.py` | Grep both work skills for Review notes; a fixture plan with Review notes produces an orchestrate prompt containing that block before the rest of PLAN | mid |
| 6 | `/review` skills: REVISE with findings auto-writes notes and returns to ready lane; ACCEPT still surveys. `anchor/cli.md` + `plan-verbs.md` + CHANGELOG. | `.grok/skills/review/SKILL.md`, `.claude/commands/review.md`, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py`; both review skill files name the auto-return | mid |

## Risks
- Operators who wanted Approve-despite-REVISE lose the default survey →
  `--force-survey` + existing `--force-approve`; print the flag on auto-return.
- Weak critic REVISE with no bullets → refuse auto-move (same as empty
  Needs Work notes today).
- Headless `anchor review` currently expected to exit 3 on REVISE; fleet
  scripts that wait for operator will start seeing exit 0 + a ready-lane
  move. Document it; `--force-survey` restores exit 3.
- Watch always-`bugs/` change might surprise if origin was `features/` —
  infer, don't guess `bugs/` for a Value: header feature plan.

## Escalation triggers
- Ambiguous requirement → back to planner
- Task fails verification twice → bigger model
- Desire to keep the plan in `review-needed/` with notes only (no lane
  move) → stop; `anchor work` cannot claim that lane. Notes without a
  ready-lane move do not meet the Goal.

## Done when
- Critic REVISE with actionable bullets writes those bullets into
  `## Review notes` and moves the plan to `bugs/` or `features/`
- Headless `anchor review` on that verdict does not sit at exit 3 waiting
  for `--needs-work --notes`
- Watch REVISE stores the critic bullets, not the stub string
- `--force-survey` restores today's survey; Approve/merge stays human-only
- Next `anchor work <slug>` receives the notes because they are in the
  plan file passed as `--plan-file`
- `/work` restates `## Review notes` when present and will not claim
  Done when while those critic leftovers are still open
- `check_docs_sync.py` green; targeted `tests/test_anchor_cli.py` review
  and watch tests green

## Handoff
handed to /review 2026-11-23
Needs Work 2026-11-23 — returned to features/ (Value: high). CLI critic failed (empty body, finish_reason=length). Harness critic REVISE.

## Review notes
- Merge or replace an existing `## Review notes` section instead of always appending. `review_notes_prefix` / `/work` take the first heading, so critic bullets after generic executor notes never lead. Fixture: plan already has executor notes + critic REVISE.
- `/review` skill: after CLI auto-return, stop (file has left `review-needed/`). Do not continue to Approve survey unless `--force-survey`. Align batch “survey required per item” with that branch.
- Drop `--to` from the watch row in `plan-verbs.md` (`WatchParams` has no `to`; `--to` is `anchor review` only).
- Delete unused `_watch_actionable` or have `critic_review_notes` call it as the empty-check.
- Revert unrelated `--no-run` on `test_work_once_watch_cycles_uses_existing_claim` unless a separate failure is documented.
- Name `--force-survey` in the `docs/docs/skills/review.md` Usage table (command/skill copies already do).
