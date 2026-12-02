# Plan: Filter `anchor work --list` by type, priority and fit

- **Value:** medium
- **Priority:** P2
- **Slug:** work-list-filters
- **Preferred models:** mid
- **Depends on:** none

## Likely touch points
- `scripts/anchor_cli.py` — `work` subparser (`--list` and its neighbours), params construction
- `scripts/anchor_ops.py: WorkListParams, op_work_list()` — apply the filters after `inventory()`
- `scripts/plan_select.py: inventory()` — read only; filters stay in the op, not the picker
- `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md` — flag documentation
- `.claude/commands/work.md`, `.grok/skills/work/SKILL.md`, `docs/docs/skills/work.md` — Usage table row for `--list`
- `tests/test_anchor_cli.py`, `CHANGELOG.md`

## Progress
- [ ] Step 1: filter flags on `work --list` (CLI + op)
- [ ] Step 2: tests for each filter, combinations, empty result
- [ ] Step 3: docs, skill twins and CHANGELOG
- [ ] Done when holds

## Goal
`anchor work --list` can narrow the ready list with `--type bug|feature` (also `--type=bug`), `--priority P1|P2|P3` and `--fit good|…`, so "what bugs can I take?" is one command instead of reading all ready plans.

## Context read
- `anchor work --help` (no filter flags today); `anchor plans --lane` already filters its own listing by lane (`scripts/anchor_cli.py` `plans` subparser).
- `op_work_list` in `scripts/anchor_ops.py` builds the table (`rel`, `lane`, `priority`, `value`, `preferred`, `fit`, `deps`, `assignee`, `owner`) from `inventory()`.
- No existing plan in any lane covers filtering `work --list` (searched `.plans/` for `work --list` with type/lane/filter).

## Constraints
- List-only: bare `anchor work`, `anchor work <slug>` and the claim path are unchanged; the filters are rejected (a usage error, using the CLI's existing usage-error exit code) when combined with a claim, `--finish`, `--return` or `--heartbeat`.
- `--type` takes the singular `bug|feature` and accepts the lane names `bugs|features`; the JSON `lane` field keeps the lane name. Unknown values are a usage error that names the allowed values.
- Filters are ANDed; `--priority` and `--fit` are repeatable or comma-separated (pick one, document it); an empty result is exit 0 with an empty list and a one-line "no ready plans match" on a TTY.
- The JSON schema gains no new required keys; consider echoing the applied filters under `data.filters`.
- Match surrounding style; no new dependencies; docs describe shipped behavior only and never cite plan files.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add `--type`, `--priority`, `--fit` to the `work` subparser; thread them through `WorkListParams`; filter in `op_work_list` after `inventory()`; reject them without `--list` | scripts/anchor_cli.py, scripts/anchor_ops.py | `anchor work --list --type bug --json` lists only `bugs/` rows | mid |
| 2 | Tests: each filter alone, `--type=bug` form, lane-name alias, combination, unknown value, empty result, rejected without `--list`, claim path untouched | tests/test_anchor_cli.py | `python3 -m pytest -q tests/test_anchor_cli.py -k work_list` | mid |
| 3 | Document the flags; add them to the `/work --list` Usage row in both skill twins and the docs mirror (identical wording); CHANGELOG entry | anchor/cli.md, docs/docs/tooling/plan-verbs.md, .claude/commands/work.md, .grok/skills/work/SKILL.md, docs/docs/skills/work.md, CHANGELOG.md | `grep -n -- "--type" anchor/cli.md docs/docs/tooling/plan-verbs.md .claude/commands/work.md .grok/skills/work/SKILL.md` | mid |

## Risks
- Filtering hides plans the picker would still take → document that filters never change what a bare `/work` claims.
- `work_once.py --list` may carry its own list path → check it; if it does, share the filter helper rather than duplicating it.
- Skill twins and docs drift → keep the Usage row wording identical across the twins.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Step looks overqualified for its assigned tier → downgrade to smaller/local model

## Done when
- `anchor work --list --type bug` (and `--type=bug`, `--type feature`, `--priority P1`, `--fit good`, and combinations) return only matching ready plans, in text and `--json`.
- An unknown value or a filter without `--list` is a clear usage error; claim, finish, return and heartbeat behave exactly as before.
- Both skill twins, the docs mirror, `anchor/cli.md` and the plan-verbs page document the flags; the CHANGELOG records them.
- The full test suite is green.
