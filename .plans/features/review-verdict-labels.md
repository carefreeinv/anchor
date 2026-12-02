# Plan: Verdict labels on review findings

- **Value:** low
- **Priority:** P3
- **Slug:** review-verdict-labels
- **Preferred models:** small
- **Depends on:** none
- **Release:** review-automation

## Refresh 2026-12-01
- Verified 2026-12-01: `anchor/templates/review.md` has no CONFIRMED/PLAUSIBLE labels, so this is unshipped. It is the shared critic-template change that `auto-review-after-work` and `review-prompt-promote-after-approve` read their verdicts from; land it before them or keep their parsing tolerant.

## Goal

Every finding in the critic template carries a mandatory verdict — **CONFIRMED** (reproduced/verified by the critic) vs **PLAUSIBLE** (suspected, not verified) — plus most-severe-first ordering, forcing small critics to separate what they checked from what they pattern-matched.

## Context read

- `anchor/templates/review.md` (critic pass format — executor reads fully before editing)
- `anchor/ANCHOR.md` self-review behavior ("re-read the whole result as a critic") and templates list
- Structural pattern source: Fable-class code review verdicts (CONFIRMED vs PLAUSIBLE per finding, ranked most-severe first, empty list is a legitimate result)

## Dependencies (how to fill)

Inventoried all lanes 2026-07-09. No sibling touches `review.md`. (`provided-context-provenance-tags` noted a soft wish that critics flag leaked REFERENCE markers — worth one checklist line here if that plan landed first; not a dependency.) → `none`

## Constraints

- Per finding, required fields: severity, verdict (CONFIRMED|PLAUSIBLE), one-sentence defect statement, concrete failure scenario, and — for CONFIRMED — the exact check performed (command run, spec line compared). No check named → the verdict *must* be PLAUSIBLE.
- Findings ordered most-severe first; "no findings survived verification" is an explicitly legitimate output (anti-padding).
- A verdict is about the critic's own verification, not confidence vibes — wording in the template must make that unmistakable to a small model.
- Doctrine touch limited to the ANCHOR.md templates list one-liner; no mythos-core changes.
- Docs mirror repo files.

## Conventions

Markdown template only. SOLID n/a.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Rework `review.md` finding block: required fields, verdict semantics, severity ordering, empty-result legitimacy | `anchor/templates/review.md` | Template shows one CONFIRMED and one PLAUSIBLE example finding | small |
| 2 | ANCHOR.md templates list line for review.md mentions verdicts | `anchor/ANCHOR.md` | Prose review | small |
| 3 | Docs mirror (templates/doctrine pages quoting review format) | `docs/docs/` | docs build exits 0 | small |

## Risks

- Small critics stamp everything CONFIRMED to look thorough → the "no named check → PLAUSIBLE" rule makes CONFIRMED expensive; example findings model both.
- Field bloat makes reviews slower → five fields, each one line in the examples.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step overqualified for its tier → downgrade

## Done when

- `review.md` requires verdict + check-performed per finding with both example findings present; severity ordering and empty-result legitimacy stated; ANCHOR.md line + mirrored docs updated; docs build exits 0.
