# Plan: `/promote` skill — guided sequential draft promotion

- **Value:** medium
- **Priority:** P2
- **Slug:** promote-skill
- **Preferred models:** mid
- **Depends on:** none
- **Release:** review-automation

## Refresh 2026-12-01
- **Parked (trajectory review): likely redundant.** `anchor draft --promote` (`op_draft_promote`) already promotes a draft, and `work-ask-promote-unpromoted-draft` covers the "name a draft, get asked" path. What is left — a conversational scan that ranks every draft — has little to rank now that `drafts/` is empty by policy. Un-park only if you want the guided scan as its own surface.
- **Promotion goes through one helper.** `anchor draft --promote` (`op_draft_promote` / `infer_ready_lane` in `scripts/anchor_ops.py`) is the only promote implementation; `promote-skill`, `auto-track-on-promote` and `work-ask-promote-unpromoted-draft` all call it. The `.local.md`→`.md` conversion toggle lives inside that helper so the other two inherit it. Tracked plans are now allowed in this repo, so no repo-specific exception is needed.

## Refresh 2026-12-01
- Command naming must follow `anchor-command-prefix-rename` (canonical `anchor-<verb>` plus a short alias where it does not collide). If that plan lands first, create this skill under its final name.

## Goal

A new `/promote` skill reviews everything under `.plans/drafts/`, ranks the drafts by promotion-readiness, and proposes them **one at a time** — asking any clarifying questions (lane, thin sections, unmet deps) before each promotion — so the human curates the ready lanes conversationally instead of remembering slugs for `/draft --promote`.

## Context read

- `.claude/commands/draft.md` — existing promote mechanics (lane inference table, sticky `.local`, refuse-if-target-exists, no auto-`/work`)
- `.claude/commands/work.md`, `anchor/templates/plan.md` — headers `/promote` must judge (Value, Priority, Depends on, Done when)
- `scripts/anchor.py` lines ~190–210 — scaffold pair lists where new commands/skills are registered for distribution
- `.grok/skills/` layout — every Claude command ships a Grok `SKILL.md` twin
- `.plans/README.md` — path-authoritative lane semantics

## Dependencies (how to fill)

Inventoried all lanes 2026-07-10. No plan must land first: promote mechanics already exist in `/draft`, and this skill only adds a review/propose loop on top. Soft overlap only:

- `dot-anchor-layout-and-release-skills` (drafts) — may later move scaffolded file destinations under `.anchor/`; `/promote` registers in whatever layout is current at execution time. Not blocking.
- `linear-plans-backend` (drafts) — a future backend abstraction would change *where* promote writes, not whether this skill exists. Not blocking.

## Constraints

- **Human-gated, always.** `/promote` never moves a file without an explicit per-plan confirmation. It proposes; the user disposes. No batch "promote all".
- **Single source of truth for promote mechanics.** Reuse the `/draft --promote` rules verbatim (infer bugs/ vs features/ from plan content; keep basename including `.local.md`; refuse if target exists; warn on thin Goal/Done when; never auto-`/work`). If wording must live in both files, `/promote` references `/draft`'s table rather than forking it.
- **Clarify before, not after.** If a candidate has an ambiguous lane, unmet `Depends on`, or a thin Goal/Done when, ask the clarifying question(s) *before* offering to promote it — and record the answer into the draft file when the user supplies missing substance.
- Ranking is cheap and explainable: deps met > deps unmet; higher Priority first; completeness of Goal/Done when as tiebreak. State the one-line reason each candidate is proposed.
- User can **skip** (next candidate), **stop** (end session), or **promote**; skipped drafts are left byte-identical.
- Ships everywhere the sibling skills ship: Claude command, Grok skill, `scripts/anchor.py` scaffold registration, docs mirror.
- Docs describe the shipped skill only (mythos-core rule 12) — no roadmap language.

## Conventions

Markdown skill files in the house style of `.claude/commands/draft.md` (usage table, modes, footer contract). Python 3.10+ for the one-line scaffold registration. SOLID applies.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Author `/promote` command: scan drafts, rank, sequential propose→clarify→confirm→promote loop; reuse `/draft` promote mechanics by reference | `.claude/commands/promote.md` | Dry read-through against a fixture drafts dir: ranking reasons stated, no file moved without confirmation | mid |
| 2 | Grok twin | `.grok/skills/promote/SKILL.md` | Content parity with step 1 (same rules, platform-appropriate phrasing) | small |
| 3 | Register both in scaffold distribution | `scripts/anchor.py` (pairs lists ~190–210) | `bin/anchor <tmp-project> --dry-run` lists the new files; `anchor --check` clean on a scaffolded tree | small |
| 4 | Cross-reference from `/draft` ("for guided promotion see `/promote`") without changing `/draft` behavior | `.claude/commands/draft.md`, `.grok/skills/draft/SKILL.md` | `/draft --promote <slug>` path unchanged | small |
| 5 | Docs mirror + CHANGELOG via `/commit-prep` | `docs/docs/skills/`, `CHANGELOG` | docs build exits 0 | small |

## Risks

- Skill "helpfully" promotes on weak affirmation ("sure, whatever's next") → require confirmation naming the specific slug + inferred lane before any `mv`.
- Ranking flip-flops between sessions confusing the user → deterministic sort (deps-met, Priority, mtime as final tiebreak), reasons always printed.
- Divergence between `/draft` and `/promote` promote rules over time → step 4's cross-reference declares `/draft`'s table authoritative.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step overqualified for its tier → downgrade

## Done when

- On a fixture `.plans/` with ≥3 drafts (one deps-unmet, one lane-ambiguous, one clean), `/promote` proposes candidates in the documented order, asks a clarifying question for the ambiguous one, promotes only on explicit confirmation, keeps `.local.md` basenames, and leaves skipped drafts byte-identical.
- New files distributed by `bin/anchor --dry-run`; docs build and `pytest -q` exit 0.
