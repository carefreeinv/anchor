# Plan: Ask to promote when `/work` names an unpromoted draft

- **Value:** medium
- **Priority:** P2
- **Slug:** work-ask-promote-unpromoted-draft
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `work-new-plan-from-prompt` (free-text `/work` creates a
  ready P1; this plan is the named-slug miss that already lives in
  `drafts/`). `promote-skill` (guided scan of every draft; different
  trigger). `draft-cli-planner-context-roundtrip` (planner NEED_CONTEXT on
  create; this plan does not change `anchor draft` create).

## Refresh 2026-12-01
- **Promotion goes through one helper.** `anchor draft --promote` (`op_draft_promote` / `infer_ready_lane` in `scripts/anchor_ops.py`) is the only promote implementation; `promote-skill`, `auto-track-on-promote` and `work-ask-promote-unpromoted-draft` all call it. The `.local.md`→`.md` conversion toggle lives inside that helper so the other two inherit it. Tracked plans are now allowed in this repo, so no repo-specific exception is needed.

## Likely touch points
- `scripts/plan_select.py` — `resolve_target()`, `assert_executable_path()`
- `scripts/work_once.py` — named `--slug`/`--path` claim; `test_refuse_draft_path`
- `scripts/anchor_ops.py` — `op_work_claim`, existing `op_draft_promote` /
  `infer_ready_lane`
- `scripts/anchor_cli.py` — `work` named slug
- `.grok/skills/work/SKILL.md`, `.claude/commands/work.md` — “names a draft”
- `docs/docs/skills/work.md`, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`
- `tests/test_work_once.py`, `tests/test_anchor_cli.py`
- `CHANGELOG.md`

## Progress
- [ ] Step 1: Detect named target that exists only under drafts/
- [ ] Step 2: Interactive ask; yes → existing promote helper then claim
- [ ] Step 3: Headless pending exit 3; unattended still refuses
- [ ] Step 4: Dual /work skills + docs + CHANGELOG
- [ ] Done when holds

## Goal
When the operator names a plan that still lives in `.plans/drafts/`, `/work`
and `anchor work <slug>` ask once whether to promote it (then work it) instead
of only refusing. Promotion still requires an explicit yes; unattended
workers never promote.

## Context read
- `.grok/skills/work/SKILL.md` § Lanes: “If the user names a draft: refuse
  execution; offer **edit-only**. Do **not** promote it.” Parse step: path
  under `drafts/` → refuse execute. Out of scope: promoting from `/work`.
- `scripts/plan_select.py` `resolve_target()` looks up named slugs in
  in-progress (own) then `READY_LANES` only. A drafts-only slug returns
  `None` (not found), not a typed “this is a draft.” `assert_executable_path`
  raises on `.plans/drafts/` for `--path`.
- `tests/test_work_once.py::test_refuse_draft_path` expects exit 2 for
  `--path` under `drafts/`.
- `scripts/anchor_ops.py` already has `op_draft_promote` + `infer_ready_lane`;
  `/draft --promote` is the only legal move `drafts/` → `bugs|features/`.
- Bare `/work` / `work_once` pick never scans `drafts/` (correct; keep).
- Inventoried `.plans/**` 2026-11-23. No duplicate of this miss-path.
  Overlap only: `work-new-plan-from-prompt` (whitespace description → new
  ready plan, never `drafts/`); `promote-skill` (rank every draft).

## Constraints
- **Never auto-promote.** Ask once on a **named** drafts miss. No yes →
  leave the file in `drafts/`, offer edit-only / `/draft --load <slug>`.
- **Bare pick unchanged.** Empty `/work` and fleet pullers still ignore
  `drafts/`.
- **Reuse promote.** On yes, call the same helper as `anchor draft --promote`
  (`infer_ready_lane`; `--to` if the operator names a lane; sticky
  `.local.md`; refuse if the ready basename exists). Then claim + execute
  as today’s named `/work`. Do not reimplement lane inference.
- **Interactive only.** TTY / harness survey. Headless JSON: exit 3
  `pending: promote-draft` naming `anchor draft --promote <slug>` (and
  optional `--to`). Do not invent a silent `--yes`.
- **Unattended refuse.** `work_once.py --watch`, fleet-watch, coordinator
  MCP keep today’s refuse (exit 2 / error) on a drafts path. They must not
  stall on a survey and must not promote.
- Thin Goal/Done when: warn once (same pre-promote sanity as `/draft
  --promote`); still promote if the operator confirmed.
- Docs describe shipped CLI; do not cite this plan file.

## Conventions
Python 3.10+; CLI verbs through `anchor_ops` then `anchor_cli`. Dual skill
copies stay in sync. Changelog `[Unreleased]` `### Added` or `### Changed`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Named slug/path: if the only match is `drafts/<slug>.md` or `*.local.md`, return a typed miss (draft found) instead of `None` / generic not-found. Ready or own in-progress still wins. | `scripts/plan_select.py` | Unit: slug only in drafts → draft-miss; same slug in features → ready record | mid |
| 2 | Interactive `anchor work <slug>` / `/work <slug>` on that miss: ask Promote then work / Edit only / Cancel. Promote → `op_draft_promote` then existing claim. Print the inferred lane. | `scripts/anchor_ops.py`, `scripts/work_once.py`, skills | TTY answers promote → file leaves drafts/, appears in-progress with a lease | mid |
| 3 | Headless named work of a draft: exit 3 pending `promote-draft` (no move). `work_once --path drafts/…` without a TTY stays exit 2 (keep `test_refuse_draft_path` for unattended). Optional `--promote-then-work` only if it still requires a decision flag, never a default. | `scripts/anchor_cli.py`, tests | `--json --non-interactive` named draft → exit 3, file still in drafts/; watch/MCP still 2 | mid |
| 4 | Dual `/work` skills: named draft asks once; yes is `/draft --promote` then continue this `/work`. Docs + CHANGELOG. Bare pick and “never promote without a yes” stay. | `.grok/skills/work/SKILL.md`, `.claude/commands/work.md`, `docs/docs/skills/work.md`, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | Grep both work skills for the ask; `check_docs_sync.py` green | mid |

## Risks
- Operators who meant edit-only get a promote prompt → default the ask to
  **Edit only** / Cancel, not Promote; Promote is an explicit choice.
- Headless scripts that treated drafts as exit 2 “not found” will see exit 3
  on **named** `anchor work <slug>` — document it; `--path` unattended stays 2.
- Promoting a thin draft then executing it is the operator’s call; warn, do
  not block after yes.

## Escalation triggers
- Ambiguous slug in both drafts/ and a ready lane → today’s disambiguation;
  do not ask promote.
- Desire to auto-promote every named draft with no survey → stop; that
  violates the promote-only-on-yes rule.

## Done when
- Named `/work <slug>` / `anchor work <slug>` on a drafts-only plan asks
  once (interactive) or pending-exits (headless) instead of a silent miss
- Yes runs the existing promote helper, then claims; the file is gone from
  `drafts/`
- No / cancel leaves the draft unmoved
- Bare pick, fleet, and MCP never promote and never survey
- Dual work skills state the ask; docs-sync and targeted work/draft tests green
