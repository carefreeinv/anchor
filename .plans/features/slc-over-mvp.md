# Plan: Prefer SLC (Simple, Lovable, Complete) over MVP in scoping doctrine

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work. -->

- **Value:** medium
- **Priority:** P3
- **Slug:** slc-over-mvp
- **Preferred models:** mid, reasoner
- **Assignee:** ai
- **Depends on:** startup-innovator-ideation

## Refresh 2026-12-01
- Doctrine addition: keep net word growth in `mythos-core.md` at zero (budget is `simplify-doctrine-rules`' ≤1,450 words); put the guidance in a template/reference and a pointer in the rule. Depends on `startup-innovator-ideation` (features/).

## Likely touch points
- `anchor/ANCHOR.md` — the "Ideation" section that `startup-innovator-ideation` adds; SLC extends it (does not exist yet)
- `anchor/templates/idea-screen.md` — created by `startup-innovator-ideation`; gains a scope check (does not exist yet)
- `anchor/templates/plan.md` — Goal/Done-when guidance for product-facing plans
- `platforms/claude-code/CLAUDE.md` — reusable standing behavior for scaffolded projects
- `.claude/commands/optimize.md`, `.claude/commands/draft.md` — where scoping advice surfaces
- `docs/` — mirror pages for every changed doctrine file
- Verified by grep: the repo has no "MVP" / "minimum viable" language in `anchor/`, `platforms/` or `.claude/commands/` today. This plan adds SLC as a positive default; it is not a find-and-replace.

## Progress
- [ ] Step 1: Confirm dependency landed; read its files
- [ ] Step 2: Define SLC in the idea-screen template
- [ ] Step 3: Add SLC principle to ANCHOR.md and plan template guidance
- [ ] Step 4: Wire SLC into platform CLAUDE.md, `/draft`, `/optimize`
- [ ] Step 5: Mirror to docs and run drift checks
- [ ] Step 6: Fresh-context review
- [ ] Done when holds

## Goal

When an Anchor agent helps scope a product or feature, it aims for the smallest version that is **Simple, Lovable and Complete** (does one job end to end and is something users would be glad to have) instead of an MVP that ships a half-working sketch.

## Context read

- `.plans/features/startup-innovator-ideation.local.md` (whole plan) — owns the Ideation section and idea-screen template this plan extends
- `.plans/features/respectful-pushback-and-product-guidance.local.md` (Goal, Constraints) — owns the product-development trigger and the mythos-core rule append
- Grep of `anchor/`, `platforms/`, `.claude/commands/`, `docs/docs/`, `.plans/` for "MVP" / "minimum viable" / "thin slice": no relevant hits
- Not read yet: `anchor/ANCHOR.md` body, `anchor/templates/plan.md` Goal guidance beyond the template header. Step 1 reads them.

## Dependencies (how to fill)

Inventoried features and drafts 2026-10-10 (Goals for the overlapping ones).

- `startup-innovator-ideation` — **blocks.** It creates the Ideation section and `idea-screen.md` that SLC attaches to. Its "cut to great" principle is the same instinct (fewer, better); one shared section avoids two competing scoping rules.
- `respectful-pushback-and-product-guidance` — transitive via the above; supplies the product-development trigger. Reuse its wording; define no second trigger.
- `simplify-doctrine-rules`, `anchor-doctrine-brevity-audit` — soft overlap on doctrine size. Keep additions terse.

## Depends on (detail)
- `startup-innovator-ideation` — SLC extends the Ideation section and idea-screen template it creates.

## Constraints

- **Definition (the content):**
  - **Simple** — does one thing well; every feature earns its place (links to "cut to great").
  - **Lovable** — a user who tries it would want to keep and recommend it; polish on the one core path matters more than breadth.
  - **Complete** — it finishes the user's job end to end; no dead ends, placeholders or "coming soon" in the core path.
- **Contrast with MVP, stated fairly:** the point of an MVP (learn fast, build little) is kept. SLC changes the bar for what "little" means: small in scope, not small in quality or completeness. Do not caricature MVP.
- **Scope applies to the product being built for users**, not to Anchor's internal plans. Plan steps stay atomic and incremental, and a plan's Steps being small does not conflict with SLC.
- **Advisory, not a gate.** The agent states the SLC check once when scoping, may suggest cutting a feature or completing a missing end of the core flow, and the operator's call is final. It never blocks `/draft`, `/work` or `/optimize`.
- **No contradiction with the dependency.** Ingredient 3 there (Plan A, loosely held: push forward, let the market redirect) coexists with SLC: ship a complete small thing, then iterate on evidence. Wording must say so, not leave the two looking opposed.
- **Honesty:** whether something is "lovable" cannot be verified by the agent. Phrase it as a question to the operator or mark `(unverified)`; do not assert user delight.
- Model-agnostic wording. Append-only mythos-core numbering: add **no new rule** if the dependency's rule can carry one extra clause; otherwise append one terse rule at the then-current next number.
- Docs describe shipped doctrine only (rule 12). Touch only files named per step.

## Conventions

Markdown and prose doctrine only; no code. Match the existing register in `anchor/ANCHOR.md`. Docs pages mirror repo files, so every doctrine edit needs its docs twin. No composition mechanism applies (no code).

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Confirm `startup-innovator-ideation` and its dependency have landed (completed or merged). Read the Ideation section, `idea-screen.md`, and the mythos-core rule they added. Record trigger wording and rule number in Context read. If not landed, stop and report. | this plan file | Context read names the live section/template/rule | mid |
| 2 | Add an "SLC scope check" to `idea-screen.md`: three rows (Simple / Lovable / Complete) with pass / weak / fail, evidence, and `(unverified)` marker, plus a one-line "what would make the core path complete" prompt. | `anchor/templates/idea-screen.md` | `grep -c` finds Simple, Lovable and Complete; the existing six-ingredient and Cut list sections are unchanged | mid |
| 3 | Add an SLC paragraph to the Ideation section of `anchor/ANCHOR.md` (definition, MVP contrast, advisory posture, coexistence with Plan A). Add one clause to the dependency's mythos-core rule, or a single terse appended rule if that is not possible. Add a short Goal/Done-when hint to the plan template for product-facing plans. | `anchor/ANCHOR.md`, `anchor/system-prompts/mythos-core.md`, `anchor/templates/plan.md` | `git diff` shows no renumbering of existing rules; template change is additive and comment-only | reasoner |
| 4 | Add the advisory SLC behavior to `platforms/claude-code/CLAUDE.md`; add a one-line SLC ranking tiebreak to `/optimize` and an optional note to `/draft` product ideation. Mirror to `.grok` skills if they exist. | `platforms/claude-code/CLAUDE.md`, `.claude/commands/optimize.md`, `.claude/commands/draft.md` (+ mirrors) | `git diff` additive only; `/optimize` cap-10 and pick flow, and `/draft` modes, unchanged | mid |
| 5 | Mirror every changed doctrine file into its docs page. Run the repo's existing docs-sync and drift checks (locate the script; do not guess its name). | `docs/` pages for the files above | Docs-sync check exits 0; docs mention no `.plans/` slugs | mid |
| 6 | Fresh-context review of the merged diff against this plan using `anchor/templates/review.md`. | none (read-only) | Review reports no unmet Done-when item | reasoner |

## Risks
- **SLC becomes a scope-creep excuse** ("it isn't complete yet") → "Complete" is defined as the core path end to end, not every feature; reinforced by the Simple / cut-to-great pairing.
- **Conflict with the dependency's Plan A principle** → explicit coexistence wording (Constraints) and a review check for it.
- **Two competing scoping sections** → extend the one Ideation section; add no parallel doctrine page.
- **Rule-number collision** → prefer a clause on the existing rule; if a rule must be appended, read the live count at execution time.
- **Doctrine bloat** → three definitions and one contrast, nothing more.
- **Dependency chain not landed** → Step 1 stops and reports rather than guessing at files that do not exist.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed (e.g. whether SLC deserves its own template instead of an extension) → bigger model / human
- Step looks overqualified for its assigned tier → downgrade to smaller/local model instead

## Done when
- `anchor/templates/idea-screen.md` has a Simple / Lovable / Complete check with the six-ingredient and Cut list sections intact.
- `anchor/ANCHOR.md` Ideation section defines SLC, contrasts it fairly with MVP, and states that it coexists with Plan A.
- mythos-core carries the SLC wording either as a clause on the dependency's rule or as one appended rule, and no existing rule is renumbered.
- `platforms/claude-code/CLAUDE.md` has the advisory standing behavior; `/optimize` and `/draft` changes are additive.
- Docs mirror every changed file and the repo's docs-sync check passes.
- No doc, changelog or blog text references `.plans/` contents.
- Final review pass finds no unmet item.
