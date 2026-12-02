# Plan: `/work <description>` — create a P1 plan from a prompt and work it now if nothing outranks it

- **Value:** high
- **Priority:** P1
- **Slug:** work-new-plan-from-prompt
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `work-ask-promote-unpromoted-draft` (drafts/, P2; the named-slug miss that
  exists only under `drafts/` — its draft-slug lookup runs **before** this plan's
  description trigger, so a slug that is a draft asks to promote instead of being read
  as a description; both edit `work.md` Step 2), `plan-folders-structured-sidecars` (plans become directories + `index.yaml`;
  this plan routes all placement through one helper so that layout change lands in one
  place), `auto-review-after-work` / `work-vuln-preflight`
  (also edit `.claude/commands/work.md` — merge-order overlap only, no semantic dependency),
  `aider-work-slash-command-shim` (bug; the Aider shim must pass free text through)

## Likely touch points
- `.claude/commands/work.md` — Usage table, Lanes/"Agent move rule", Priority section, Step 2 "Parse arguments" (also the scaffold source: `scripts/anchor.py` `PLATFORMS["claude"]["files"]` copies it verbatim)
- `scripts/plan_select.py: select_one()`, `plan_sort_key()`, `inventory_ready()`, `parse_*` helpers — reused to decide "outranked", not reimplemented
- `scripts/plan_new.py` — **new** helper: validate + atomically place a plan into a ready lane as P1
- `tests/test_plan_select.py` — style reference; new `tests/test_plan_new.py`
- `scripts/work_once.py`, coordinator MCP under `mcp/` — must **refuse** free text (unattended)
- `docs/docs/skills/work.md`, `docs/docs/tooling/scripts.md` — docs mirror (Docusaurus pages mirror repo files)
- `.plans/README.md` and `anchor/scaffold/plans/README.md` — lane-move contract (if it enumerates agent moves)
- `platforms/claude-code/CLAUDE.md`, root `CLAUDE.md` `/work` blurb — one-line usage mention
- Grok `/work` skill (locate under `.grok/skills/` or `platforms/grok-build/`) — parity; not located yet, verify before editing

## Refresh 2026-12-01
- **Surface decision: interactive-harness `/work <description>` only.** Authoring a plan
  needs the session's model; `anchor work` takes a slug and `anchor draft` already
  scaffolds from `--goal`. `anchor work <free text>` must therefore **refuse** with a
  pointer (to `/work` in a harness, or `anchor draft --goal ... --promote`). This is the
  Step 4 refusal, extended from `work_once.py` to the `anchor work` verb in
  `scripts/anchor_cli.py` / `op_work_claim`.
- **Reuse, don't duplicate:** lane inference already exists as `infer_ready_lane` in
  `scripts/anchor_ops.py` (used by `op_draft_promote`); `plan_new.py` calls it instead of
  owning bug/feature wording rules. Placement still never goes through `drafts/`.
- Tracked plans are now allowed here: `.local.md` stays the sticky default and `--shared`
  writes `<slug>.md`, as `/draft --shared` does.
- `no-empty-work-to-review-needed` is completed (removed from soft coord);
  `aider-work-slash-command-shim` is still in `blocked/` — keep the Aider "not supported"
  note path in Step 7.
- `work.md` has changed substantially (CLI-first table, change-map offer); re-locate every
  section named under Likely touch points before editing.

## Progress
- [ ] Step 1: `plan_new.py` — validate + place plan as P1 in a ready lane
- [ ] Step 2: `plan_new.py --outranked` — reuse the bare-pick to decide work-now vs queue
- [ ] Step 3: `/work` argument parsing + authoring flow in `work.md`
- [ ] Step 4: Agent-move-rule carve-out + unattended refusal
- [ ] Step 5: Tests
- [ ] Step 6: Docs mirror + README/CLAUDE.md blurbs + scaffold check
- [ ] Step 7: Grok/other-platform parity
- [ ] Done when holds

## Goal
Typing `/work a new plan that does foo bar baz` drafts a full plan from that text, files it as a **P1** ready plan, and immediately works it — unless the normal bare-pick would choose a different (higher-priority) plan first, in which case the new plan is just queued and the operator is told what outranked it.

## Context read
- `.claude/commands/work.md` — Usage, Lanes, Agent move rule, Priority (bugs → P1/P2/P3 → Value → mtime), Steps 1–6
- `scripts/plan_select.py` — `--next/--claim`, `select_one`, `plan_sort_key`, `inventory_ready` (ready lanes only; honors fit, deps, assignee)
- `anchor/templates/plan.md` — plan schema; `/draft` rules (inventory deps, `.local.md` default)
- `.plans/features/plan-folders-structured-sidecars.local.md` — header lists, layout migration risk
- `.plans/drafts/{release-priority-and-dependencies,promote-skill,auto-track-on-promote,plan-due-dates,auto-review-after-work}.local.md` — overlap check (none duplicates this)

## Design (decided here so the executor doesn't re-litigate)
1. **Trigger.** After flags are stripped, if the remaining argument is **not** a path, does **not** resolve to a ready-lane slug, and contains **whitespace** (≥2 tokens) → it is a *description*. `--new <text>` forces this reading. A **single** unresolved token stays today's "no match" error (typo guard). A first token that exactly matches a ready slug *plus* extra words → ask once (slug with stray words vs. description), then stop.
2. **Authoring.** The interactive agent drafts the body per `anchor/templates/plan.md` + `/draft` rules (dependency inventory across all lanes, Likely touch points, Progress, Done when satisfiable on a green tree). Description too thin to yield a machine-checkable **Done when** → ask **one** clarifying question and stop; create nothing.
3. **Placement.** `plan_new.py` validates (Goal, Steps, Done when present and not placeholders; slug unique across *all* lanes) and writes `.plans/<lane>/<slug>.local.md` — `.local` is sticky/private by default, `--shared` for a tracked file, matching `/draft`. Header forced to `Priority: P1`, `Value: high` (features only), `Depends on` as inventoried. **Never touches `drafts/`**: this is not a draft promotion.
4. **Lane.** `bugs/` only for defect language (fix, regression, crash, incorrect behavior); otherwise `features/`. Ambiguous → ask once. "High priority" means P1 *within* its lane — it does **not** jump the bugs-before-features rule.
5. **"Higher-priority plan exists" = the bare pick would not return the new plan.** Decided by calling the same `select_one` (this worker's tier/model/effort, fit + dep + assignee filters) after placement; if it returns another plan, the new one is queued behind it. Consequences, stated in docs: any ready bug outranks a new feature; an older P1 in the same lane wins the mtime tiebreak; a higher plan this worker can't fit does *not* block (same as bare `/work`).
6. **Work now.** If the new plan is the pick: claim via the normal atomic `plan_select.py --next --claim --agent-id <id>` path, then Steps 3–6 of `/work` unchanged (lease, worktree, `/commit-prep`, culmination question). Model-fit check still applies; poor fit → plan stays queued + `SUGGEST-*` line (no silent override).
7. **Outranked.** Report `queued as <lane>/<slug>.local.md behind <slug-of-winner> (<why: bug lane | P1 older | …>)`; stop. Do not start the winner automatically — the operator asked for *their* plan.
8. **Unattended never.** `work_once.py`, fleet watchers, and the coordinator MCP take no free text; they refuse with a clear error. Only an operator-typed interactive `/work` may create a plan.

## Dependencies (how to fill)
Inventoried all lanes; no plan must land first. Soft overlaps listed in the header.

## Constraints
- Python 3.10+, stdlib only for the new script, matching `scripts/plan_select.py` style; reuse its parsers/sort key — no second priority implementation.
- Must not weaken existing rules: bare `/work` still never scans `in-progress/`; drafts are still never executed or auto-promoted; `.local` is never dropped by an agent.
- Do not alter fleet/unattended behavior beyond the refusal.
- Docs describe shipped behavior only; do not cite `.plans/` contents in docs/CHANGELOG.
- Touch only files named in Steps.

## Conventions
Python: small single-purpose functions, composition via imported `plan_select` helpers (no subclassing). Command docs are Markdown mirrored under `docs/docs/`; update both together. SOLID; no dead code.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add `scripts/plan_new.py`: args `--slug --lane {auto,bugs,features} --body-file [--shared] --root`; validate body (Goal/Steps/Done when real), slug unique in all lanes, force `Priority: P1` (+ `Value: high` for features), write atomically to `<lane>/<slug>.local.md` (no `drafts/`); exit codes 0 ok · 2 invalid · 3 slug collision | `scripts/plan_new.py` | `python scripts/plan_new.py --help`; tmp-root smoke run places file with P1 header | mid |
| 2 | Add `--outranked` / JSON result: after placement call `plan_select.select_one` for the given worker flags (`--tier --model --effort --no-fit-check`); emit `{path, picked: bool, winner, reason}` | `scripts/plan_new.py` | tmp-root with an existing bug → `picked:false, reason:"bug lane"`; empty lanes → `picked:true` | mid |
| 3 | Update `work.md`: Usage rows (`/work <description>`, `--new`), Step 2 trigger rules (design §1), authoring flow (§2), work-now / queued outcomes (§6–7), output footer wording | `.claude/commands/work.md` | `grep -n 'plan_new.py' .claude/commands/work.md`; read-through against Design §1–§8 | mid |
| 4 | Add the Agent-move-rule row (`(none) → bugs\|features/` only via operator-typed `/work <description>`); make `work_once.py` and the coordinator MCP reject free-text args | `.claude/commands/work.md`, `scripts/work_once.py`, `mcp/` coordinator entrypoint (locate first) | `python scripts/work_once.py --once "foo bar"` exits non-zero with message; existing `tests/test_work_once.py` green | mid |
| 5 | Tests: slug derivation/collision, lane inference, P1 forcing, thin-body rejection, `.local` default vs `--shared`, outranked cases (bug beats feature; older P1 beats new; unfit higher plan doesn't block; assignee-human higher plan doesn't block; unmet-deps higher plan doesn't block) | `tests/test_plan_new.py` | `python -m pytest tests/test_plan_new.py tests/test_plan_select.py tests/test_work_once.py -q` | mid |
| 6 | Docs mirror + blurbs: skill page, scripts reference, `.plans/README.md` + scaffold README (if they enumerate moves), `/work` one-liner in `platforms/claude-code/CLAUDE.md` and root `CLAUDE.md`; confirm the scaffold manifest still copies updated `work.md` | `docs/docs/skills/work.md`, `docs/docs/tooling/scripts.md`, `.plans/README.md`, `anchor/scaffold/plans/README.md`, `platforms/claude-code/CLAUDE.md`, `CLAUDE.md` | `python scripts/anchor.py --help` not needed; run repo docs/mirror check if one exists (`ls scripts/ \| grep -i docs`), else `grep -rn 'work <description>' docs/docs` hits every mirrored page | small, mid |
| 7 | Parity: locate Grok `/work` skill and Aider shim; add the same trigger/flow or record an explicit "not supported on <platform>" note in its docs | Grok work skill (locate), `platforms/aider/` docs as needed | `grep -rn 'plan_new' platforms .grok 2>/dev/null` lists each supported platform | mid |

## Risks
- **Mis-trigger:** a typo'd multi-word slug turns into a new plan → single-token typo guard + `--new` explicit form + the plan is private `.local.md` and easily deleted; the agent states the created path before working it.
- **Thin one-line prompts yield low-quality plans** executed immediately → thin-body validation + one clarifying question; Preferred models never set below the real difficulty to dodge the fit check.
- **P1 inflation** (everything typed ad hoc is P1) → by design the operator typed it; ordering within lane still lets older P1s win ties; docs say so.
- **Layout churn** from `plan-folders-structured-sidecars` → single placement helper; update only `plan_new.py` there.
- **Merge conflicts** in `work.md` with three other drafts → keep edits to labeled sections; rebase before step 3.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed (e.g. wanting the new plan to jump the bugs lane) → bigger model / human
- Step looks overqualified for its assigned tier → downgrade to smaller/local model

## Done when
- `python -m pytest tests/test_plan_new.py tests/test_plan_select.py tests/test_work_once.py -q` passes.
- `plan_new.py` places a validated plan as `Priority: P1` in `bugs/` or `features/`, never `drafts/`, never overwriting an existing slug in any lane.
- `plan_new.py --outranked` returns `picked:false` whenever the bare pick for the same worker flags would choose another plan, and `picked:true` otherwise (covered by tests).
- `.claude/commands/work.md` documents the trigger, `--new`, authoring flow, both outcomes, and the agent-move carve-out; `work_once.py`/coordinator refuse free text.
- Docs pages mirror the command change; no `.plans/` contents are cited in docs/CHANGELOG.
- Every platform with a `/work` entrypoint either supports the flow or documents that it doesn't.
