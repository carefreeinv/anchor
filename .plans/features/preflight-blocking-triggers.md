# Plan: Blocking preflight triggers with explicit SKIP conditions

- **Value:** medium
- **Priority:** P2
- **Slug:** preflight-blocking-triggers
- **Preferred models:** small, mid
- **Depends on:** token-budget-preflight-checklist
- **Release:** doctrine-quality

## Refresh 2026-12-01
- Edits rule 13 (the preflight checklist). `simplify-doctrine-rules` keeps rule 13's six lines byte-identical; if this lands first, update that plan's byte-identical check; if second, rebase on the trimmed prompt.
- Doctrine-quality additions must fit `simplify-doctrine-rules`' budget (whole `mythos-core.md` ≤1,450 words): add trigger-style text by replacing prose, not appending.

## Goal

Anchor's soft "check X if present" duties (ANCHOR-CONVENTIONS.md, model-fitness, project `.plans/README.md`) become blocking preflight items written trigger-style — "read X BEFORE Y" with a precise trigger *and* a precise SKIP condition — slotted into the rule-13 checklist so a small model either performs the check or states the exact skip reason.

## Context read

- `anchor/system-prompts/mythos-core.md` rules 9/11 ("check the project's ANCHOR-CONVENTIONS.md if present", "consult anchor/model-fitness.md … if present") — the soft phrasings being hardened
- `.plans/drafts/token-budget-preflight-checklist.md` — rule 13 checklist this plan extends
- Structural pattern source: Fable-class skill trigger blocks (explicit TRIGGER / SKIP-only-when wording, "don't skip because it looks like a one-liner")

## Dependencies (how to fill)

Inventoried all lanes 2026-07-09. Hard dependency: rule 13's checklist must exist to host these items. → `token-budget-preflight-checklist`

## Depends on (detail)
- `token-budget-preflight-checklist` — this plan rewrites/extends rule-13 items; editing them before they exist is a merge trap

## Constraints

- Each hardened duty gets the two-part form: **TRIGGER** (when you must do it, phrased "BEFORE <action>") and **SKIP only when** (a checkable condition, e.g. "file absent at repo root" — not "seems unnecessary").
- Checklist stays ≤6 items total — fold, don't append: the conventions check and fit check become trigger-style rewrites of existing items, not new ones.
- Skipping requires stating the skip condition in the preflight block output ("conventions: SKIP — no ANCHOR-CONVENTIONS.md at root"), so skips are auditable.
- No renumbering of mythos-core rules; edits confined to rule 13's item text plus ≤1-line touches to rules 9/11 pointing at rule 13.
- Docs mirror repo files.

## Conventions

Markdown doctrine only; no code changes expected. SOLID n/a; wording discipline applies.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Rewrite rule-13 items in TRIGGER/SKIP form (conventions, fit, budget, scope, acceptance criteria, right-size) | `anchor/system-prompts/mythos-core.md` | Item count ≤6; every item has both clauses; rules 1–12 numbers unchanged | mid |
| 2 | Rules 9/11: replace "if present" phrasing with pointer to the rule-13 item | `anchor/system-prompts/mythos-core.md` | Diff ≤ 2 lines per rule | small |
| 3 | ANCHOR.md forced-structure bullet: one sentence on trigger/skip form | `anchor/ANCHOR.md` | Prose review | small |
| 4 | Docs mirror | `docs/docs/doctrine.md` + pages quoting mythos-core | docs build exits 0 | small |

## Risks

- Checklist wording bloat defeats the gate → hard cap: each item ≤ 1 line including both clauses; reviewed against the cap.
- Overlapping edits with the parent plan if executed concurrently → dependency ordering prevents it; executor re-reads rule 13 as landed, not as drafted.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step overqualified for its tier → downgrade

## Done when

- Every rule-13 item carries an explicit TRIGGER and SKIP-only-when clause within the 6-item/1-line caps; skips must be stated in output.
- Rules 9/11 point at rule 13 instead of "if present"; mirrored docs updated; docs build exits 0.
