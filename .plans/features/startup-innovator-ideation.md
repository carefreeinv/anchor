# Plan: Startup-innovator ideation doctrine (six-ingredient idea screen)

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work. -->

- **Value:** medium
- **Priority:** P3
- **Slug:** startup-innovator-ideation
- **Preferred models:** mid, reasoner
- **Assignee:** ai
- **Depends on:** respectful-pushback-and-product-guidance

## Likely touch points
- `anchor/ANCHOR.md` — doctrine home; new "Ideation" section (names the six ingredients, links to the template)
- `anchor/system-prompts/mythos-core.md` — append a new rule (never renumber)
- `anchor/templates/` — new `idea-screen.md` template
- `platforms/claude-code/CLAUDE.md` — reusable standing behavior for scaffolded projects
- `.claude/commands/optimize.md` — "propose up to 10 ranked candidates" step is the main existing ideation surface (cut-to-great ranking)
- `.claude/commands/draft.md` — optional idea-screen hook when a draft is product ideation
- `docs/` — mirror pages for every changed doctrine file
- Not yet read, so unverified: whether `.grok/skills/*` and `platforms/grok-build/skills/*` mirror `optimize`/`draft` (find during Step 1)

## Progress
- [ ] Step 1: Inventory ideation surfaces
- [ ] Step 2: Write the idea-screen template
- [ ] Step 3: Add the doctrine section + mythos-core rule
- [ ] Step 4: Apply "cut to great" ranking in `/optimize`
- [ ] Step 5: Wire the screen into platform CLAUDE.md and `/draft`
- [ ] Step 6: Mirror to docs and run drift checks
- [ ] Done when holds

## Goal

When an Anchor agent helps ideate (product ideas, feature candidates, `/optimize` proposals), it screens ideas the way startup innovators do: it is willing to cut good features in favor of the few great ones users actually demand, and it tests every product idea against six ingredients before heavy build-out.

## Context read

- `anchor/ANCHOR.md` (section list only), `anchor/templates/plan.md`
- `.claude/commands/optimize.md` (candidate ranking, cap of 10, checkbox pick)
- `.plans/drafts/respectful-pushback-and-product-guidance.local.md` (Goal, Constraints) — its market-research nudge is the nearest existing machinery
- `.plans/drafts/anchor-market-skill.local.md` (Goal only) — marketing scan, soft overlap
- Not read: `mythos-core.md` rule text, `platforms/claude-code/CLAUDE.md`, `/draft` internals — Step 1 reads them

## Dependencies (how to fill)

Inventoried drafts 2026-10-10 (Goals only for most).

- `respectful-pushback-and-product-guidance` — **blocks.** It adds the "looks like product development" trigger and a market-research nudge, and it appends mythos-core rules. This plan extends that trigger instead of defining a second one, and the rule-number append order matters.
- `anchor-market-skill` — soft overlap (marketing scan vs. idea screen). Do not depend. Cross-link only if both ship.
- `simplify-doctrine-rules`, `anchor-doctrine-brevity-audit` — soft overlap on mythos-core size. Keep the new rule terse.

## Depends on (detail)
- `respectful-pushback-and-product-guidance` — owns the product-development trigger and the mythos-core rule append; build on it.

## Constraints

- **The six ingredients are the content.** They must appear in the template and doctrine in this form:
  1. **Problem worth solving** — a real, painful, frequent problem; name who has it and what they do today.
  2. **Right to play** — does *this* person or team have an earned insight or route to market that nobody else has? If not, say so plainly.
  3. **Plan A, loosely held** — commit and push hard on one plan; define up front which market signal would change it. Not hedging, not endless pivoting.
  4. **Audience you can afford to reach** — name a segment reachable with the actual budget and channels.
  5. **Solution you can build or deliver yourself** — no dependence on resources or people the operator doesn't have.
  6. **Physical products only above ~$100 average sale price** — below that, flag margin, shipping, returns and support as likely fatal. Applies only to physical goods; software and services are exempt.
- **Cut to great.** Ranking prefers the few features users demand over a longer list of good ones. The screen must produce explicit "cut" decisions with a one-line reason each, not just a score.
- **Advisory, not a gate.** The agent applies the screen briefly and may surface a failed ingredient once. The operator's call is final (same posture as the push-back plan). Never block `/draft`, `/work` or `/optimize`.
- **Scope:** product, feature and idea work only. Not for bug fixes, refactors, or this repo's own doctrine work.
- **Honesty:** the agent cannot verify "right to play" or market facts. Mark them `(unverified)` or ask the operator; never invent evidence.
- Model-agnostic wording that small local models can follow. Append-only mythos-core numbering. Docs describe shipped doctrine only (rule 12).
- Touch only files listed per step.

## Conventions

Markdown and prose doctrine only; no code. Follow the existing style in `anchor/ANCHOR.md`. Docs pages mirror repo files, so every doctrine edit needs its docs twin. No composition mechanism applies (no code).

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Read mythos-core, platform CLAUDE.md, `/draft`, and the `.grok` mirrors. Record in the plan's Context read which files exist and where ideation currently happens. Confirm the dependency has landed and note its trigger wording and rule number. | this plan file | Context read lists each file actually read | mid |
| 2 | Write `anchor/templates/idea-screen.md`: one table row per ingredient (pass / weak / fail, evidence, `(unverified)` marker), a "Plan A and the signal that would change it" line, and a "Cut list" section (feature, reason). | `anchor/templates/idea-screen.md` | `test -f` the file; `grep -c` finds all six ingredient names; cut list section present | mid |
| 3 | Add an "Ideation" section to `anchor/ANCHOR.md` (six ingredients, cut-to-great principle, advisory posture) and append one terse mythos-core rule pointing at the template. Reuse the dependency's product-development trigger. | `anchor/ANCHOR.md`, `anchor/system-prompts/mythos-core.md` | `git diff` shows append-only rule change; existing rule numbers unchanged; trigger wording matches the dependency | reasoner |
| 4 | Update `/optimize` ranking so candidates are ranked by user demand and cut-to-great, and the findings package lists "considered and cut" items with reasons. Mirror to the `.grok` skill if Step 1 found one. | `.claude/commands/optimize.md` (+ mirror) | `grep` finds the cut-list wording in each; the 10-candidate cap and checkbox flow are unchanged | mid |
| 5 | Add a short standing-behavior bullet to `platforms/claude-code/CLAUDE.md`, and an optional "product ideation → apply idea-screen" note to `/draft` Create/refine. | `platforms/claude-code/CLAUDE.md`, `.claude/commands/draft.md` | `git diff` shows only additive lines; `/draft` modes and promote rules unchanged | mid |
| 6 | Mirror every changed doctrine file to its docs page. Run the repo's existing docs-sync and drift checks (locate the script in Step 1; do not guess its name). | `docs/` pages for the files above | The docs-sync check exits 0; docs mention no `.plans/` slugs | mid |
| 7 | Fresh-context review of the merged diff against this plan using `anchor/templates/review.md`. | none (read-only) | Review reports no unmet Done-when item | reasoner |

## Risks
- **Over-gating:** an agent that lectures on every idea becomes noise → advisory-only constraint, once per project or major feature, same cadence as the market-research nudge.
- **Rule-number collision with the dependency or `preflight-blocking-triggers`** → Step 1 reads the live rule list and Step 3 appends to it.
- **Duplicate trigger logic with the dependency** → reuse its wording; if the dependency changes it, this plan follows.
- **The $100 rule misapplied to software or services** → stated as physical-goods-only in the template and the doctrine.
- **Fabricated "right to play" claims** → the `(unverified)` rule and an explicit ask to the operator.
- **Doctrine bloat in mythos-core** → one rule, heavy lifting stays in the template.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed (e.g. whether this belongs in a new skill instead of doctrine) → bigger model / human
- Step looks overqualified for its assigned tier → downgrade to smaller/local model instead

## Done when
- `anchor/templates/idea-screen.md` exists and names all six ingredients plus a Cut list section.
- `anchor/ANCHOR.md` has an Ideation section; mythos-core gained exactly one appended rule, with no renumbering.
- `/optimize` (and any mirror) ranks by demand and reports cut items with reasons; the cap-10 and pick flow still work as before.
- `platforms/claude-code/CLAUDE.md` carries the advisory standing behavior.
- Docs mirror every changed file and the repo's docs-sync check passes.
- No doc, changelog or blog text references `.plans/` contents.
- Final review pass finds no unmet item.
