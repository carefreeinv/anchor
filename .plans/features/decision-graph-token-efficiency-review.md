# Plan: Review token-efficiency gains from Mermaid decision graphs + a decision-script library

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work.
     Human promotes to features/ when scoped for implementation. -->

- **Value:** medium
- **Priority:** P3
- **Slug:** decision-graph-token-efficiency-review
- **Preferred models:** reasoner, mid
- **Assignee:** ai
- **Depends on:** anchor-doctrine-brevity-audit

## Refresh 2026-12-01
- Now depends on `anchor-doctrine-brevity-audit`: reuse its Step 1 baseline instead of re-measuring, and measure *after* `simplify-doctrine-rules` and that audit have trimmed prose, so any diagram/script saving is on top of the cheap wins. Do not edit doctrine files here; this plan only reports numbers.

## Likely touch points
- `.claude/commands/work.md` / `.grok/skills/work/SKILL.md` — "Model fit" /
  "Know yourself" section — candidate pilot passage (dense conditional
  routing logic already written as prose + a table)
- `.claude/commands/review.md` / `.grok/skills/review/SKILL.md` — "Needs
  Work → bugs vs features" inference table, and the `--batch` appropriateness
  check — second candidate pilot passage
- `scripts/plan_fit.py`, `scripts/plan_select.py: classify_fit()`,
  `scripts/batch_dispatch.py: touch_points_overlap()` — existing precedent
  for the "let a script decide, model reads one line" pattern this plan
  proposes generalizing; survey these before designing anything new
- `.plans/drafts/anchor-doctrine-brevity-audit.local.md` — this plan's
  findings are an input to that plan's Step 3 (extraction-mechanism design),
  not a duplicate of its scope
- `docs/docs/` — wherever a recommendation report would live if this repo
  documents internal-tooling decisions (survey during Step 1; no page
  identified yet)

## Progress
- [ ] Step 1: Survey existing "script decides, model reads a line" precedent already in this repo
- [ ] Step 2: Test the actual premise — does a Mermaid block cost fewer tokens than equivalent prose *for the agent reading it*, not just for a human viewing a rendered diagram?
- [ ] Step 3: Pilot-convert 2 real decision-laden passages both ways (Mermaid, script) and measure real before/after token counts
- [ ] Step 4: Honest recommendation — where each technique helps, where it doesn't, and why
- [ ] Step 5: Report; no permanent doctrine rewrite in this plan
- [ ] Done when holds

## Goal
Determine, with **real measured numbers** rather than assumed savings,
whether Anchor's doctrine/skill files can meaningfully reduce per-invocation
token cost by (a) replacing verbose decision-laden prose with **Mermaid
decision-tree diagrams**, and/or (b) replacing prose reasoning with a
**library of small deterministic scripts** that compute a recommended path
forward from stated inputs and print one short answer line — the same
pattern `scripts/plan_fit.py` already uses for model-fit routing. Produce a
recommendation report backed by a real pilot conversion of 2 passages, not a
wholesale doctrine rewrite. This plan explicitly **does not** commit to
converting anything permanently — that decision, and any broad rollout,
belongs to `anchor-doctrine-brevity-audit` (or a follow-on plan) once this
plan's numbers exist to decide with.

## Why this needs a real test, not an assumption

The operator's framing (mermaid graphs "instead of very-verbose
decision-laden paragraphs") is intuitively plausible but rests on an
untested premise worth checking explicitly before any doctrine file is
rewritten: **a Mermaid code block is still plain text tokens to the model
reading it in context.** A rendered flowchart image only exists for a
*human* viewing rendered markdown (a docs site, GitHub's preview, an
artifact) — the agent executing `/work` or `/review` reads the same
character stream either way (the fenced ```mermaid source, not a picture).
So the real question isn't "is a diagram more efficient than prose" in the
abstract — it's "does Mermaid's compact node/arrow syntax encode a given
piece of branching logic in fewer tokens than the prose it replaces, for
*this specific* passage" — which can go either way depending on how verbose
the original prose was and how much of the diagram's syntax overhead
(`graph TD`, node IDs, arrow labels) eats into the savings. This plan tests
that empirically on real doctrine passages rather than assuming the answer.

The script-library angle rests on a different, better-precedented mechanism:
**moving the reasoning out of the token stream entirely.** `plan_fit.py`
already does this — instead of a model reading a routing table and reasoning
through tier/name/effort matching every invocation, it runs a script and
reads one `take:`/`skip:` line. That's a *proven* pattern in this exact
repo, not a hypothesis — this plan's job for that half is to survey how far
it's already been applied and identify where else the same move would pay
off, not to invent a new mechanism.

## Context read
- `scripts/plan_fit.py` — the existing "let the script decide" pattern:
  read-only triage, one `take:`/`skip:` line per plan, replacing what would
  otherwise be a model reasoning through `/work`'s multi-page fit-matching
  prose by hand every invocation.
- `scripts/plan_select.py: classify_fit()`, `plan_sort_key()` — mechanical
  decision functions a model is told to trust over its own judgment ("if
  your judgment disagrees with it, the script is right") — same pattern,
  applied to picking, not just fit-checking.
- `scripts/batch_dispatch.py: touch_points_overlap()` — a third instance:
  conflict-detection logic that could otherwise require a model to eyeball
  two plans' touch-point lists and reason about overlap.
- `.claude/commands/work.md`'s "Model fit" section and `.claude/commands/review.md`'s
  "Needs Work → bugs vs features" table — both are dense, branch-heavy prose
  that map fairly directly onto a decision tree; realistic pilot candidates
  for a Mermaid conversion.
- `.plans/drafts/anchor-doctrine-brevity-audit.local.md` — already-drafted,
  broader doctrine-trim plan; its Step 3 ("Design the extraction mechanism")
  is exactly the design decision this plan's findings should inform. This
  plan is **not** a duplicate of that one: the brevity audit's scope is
  auditing and trimming the *entire* doctrine surface and choosing *an*
  extraction mechanism (FAQ pages, in that plan's current framing); this
  plan is a narrower, earlier technique evaluation asking *which specific
  techniques* (diagram vs. script vs. plain FAQ pointer) actually save real
  tokens, with numbers, so that Step 3's design isn't a guess.
- `.plans/drafts/simplify-doctrine-rules.local.md` — targets mythos-core
  rule *wording* specifically (gate/token/stop-condition compression), a
  different axis (prose tightening) than this plan's (representation
  format) — soft overlap only, not a duplicate.
- No existing plan owns "measure whether Mermaid/scripts reduce doctrine
  token cost" — this is new ground.

## Dependencies
Inventoried `drafts/`, `features/`, `bugs/`, `in-progress/`, `completed/`
for token-efficiency, doctrine-brevity, or decision-tree-related work.
`anchor-doctrine-brevity-audit` and `simplify-doctrine-rules` are the
closest existing plans (see Context read) — soft-coordinate, don't
duplicate: neither currently answers this plan's specific "which technique,
with what real measured savings" question. `none`.

## Constraints

### C1 — Evaluation and pilot only; no wholesale doctrine rewrite
This plan converts at most 2 real passages as a pilot, measures them, and
reports. It does not rewrite `/work`, `/review`, or any other doctrine file
wholesale. A broader rollout (if the numbers justify one) is
`anchor-doctrine-brevity-audit`'s or a follow-on plan's job, informed by
this plan's findings — not this plan's own Done when.

### C2 — Honest, real token accounting — never assumed savings
Every efficiency claim in the final report is backed by an actual
measurement (a tokenizer if one is cheaply available in this environment;
otherwise word/character count as an explicitly-labeled proxy, never
presented as if it were a real token count) comparing the **same logic**
expressed as: (a) today's prose, (b) a Mermaid block, (c) a script's output
line — for the same real passage, not a synthetic example built to favor
one technique.

### C3 — Test the premise, don't assume it (Mermaid specifically)
Per "Why this needs a real test" above: explicitly verify whether the
rendering context matters. If this session's own harness (or the docs site)
renders the Mermaid block for a *human*, that is a real and separate benefit
(docs readability) from *agent* token cost — the report must distinguish
"cheaper for a human skimming rendered docs" from "cheaper for the model
reading raw doctrine text at invocation time," since the operator's ask was
specifically about **agent efficiency gains**, not documentation
readability. A technique that only helps human readers is still worth
naming, just not counted toward the agent-efficiency claim.

### C4 — Never silently drop a hard rule (same bar as `anchor-doctrine-brevity-audit` C1)
Any pilot conversion preserves every enforced "MUST"/"never"/hard-rule
instruction in the original passage — reversible (git-trackable), and
explicitly flagged in the report if a conversion could not preserve full
fidelity (e.g., a nuance that prose captures but a decision-tree diagram or
a short script output cannot represent without becoming just as verbose).

### C5 — Scripts follow this repo's existing pattern, not a new one
Any proposed decision-script design reuses `plan_fit.py`/`plan_select.py`'s
established shape (read-only, one-line verdict output, `--json` for tooling,
"the script is right if you disagree with it") rather than inventing a
second convention for "a script that recommends a path."

## Conventions
Markdown + a small number of throwaway/pilot Python scripts (stdlib-first,
matching `scripts/` style) for the Step 3 pilot conversions; no permanent
new script ships unless the recommendation in Step 4 says to keep one, in
which case that's flagged as a candidate for a real follow-on plan, not
merged inline here.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Survey the existing "script decides, model reads one line" pattern in this repo (`plan_fit.py`, `classify_fit`, `touch_points_overlap`) and note where else in doctrine a similar move looks plausible, without committing to any yet | (read-only survey) | Short list of 3-5 candidate passages, each with a one-line reason it looks convertible | mid |
| 2 | Design the actual measurement method for C2/C3: what counts as "the same logic" across prose/diagram/script forms, how tokens are counted (real tokenizer vs. labeled proxy), and how the human-vs-agent rendering distinction (C3) is captured in the report | design note in this plan | Method is concrete enough that Step 3's numbers are reproducible by someone else re-running it | reasoner |
| 3 | Pick 2 real passages (one clearly branch-heavy — e.g. `/work`'s Model fit table; one clearly a lookup/classification — e.g. `/review`'s Needs-Work lane-inference table) and produce, for each: today's prose (baseline), a Mermaid-diagram equivalent, and a small script equivalent; measure all three per C2's method | scratch/pilot files only (not committed doctrine changes) | Real before/after numbers exist for both passages, all three forms, using the Step 2 method | mid |
| 4 | Write the recommendation: for each technique (Mermaid, script), does it save real agent-facing tokens, on which *kind* of passage, and by roughly how much — explicit "no" is an acceptable finding if the numbers say so | this plan's `## Result` | Recommendation is falsifiable (cites the actual numbers) not just asserted | mid |
| 5 | If the pilot conversions have any lasting value (e.g., a script worth keeping), flag it as a named candidate for `anchor-doctrine-brevity-audit` Step 3 or a new follow-on plan — do not merge it into doctrine from this plan | pointer only; no doctrine file edited permanently | No `.claude/commands/*.md` / `.grok/skills/*/SKILL.md` file has an uncommitted-then-shipped permanent change from this plan | small |

## Risks
- **Mermaid conversion looks appealing but doesn't actually save agent
  tokens** (C3's core concern) → explicitly an acceptable, useful finding;
  this plan's job is to find out, not to justify a predetermined answer.
- **Measurement method is sloppy and the numbers aren't trustworthy** → C2's
  explicit method design in Step 2, done before any pilot conversion, so the
  comparison is apples-to-apples.
- **Scope creep into actually rewriting doctrine** → C1's hard bound; this
  is a report-producing plan, not an execution plan for the rewrite itself.
- **Duplicating `anchor-doctrine-brevity-audit` or `simplify-doctrine-rules`**
  → Context read's explicit scope differentiation; this plan feeds theirs,
  it doesn't replace either.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- If Step 3's pilot numbers are close/ambiguous (neither technique clearly
  wins or loses) → escalate to human judgment rather than picking a
  direction to declare a clean result
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- [ ] A concrete, reproducible measurement method exists (Step 2) before any
      pilot numbers are produced
- [ ] Real before/after token/proxy counts exist for at least 2 real
      doctrine passages, compared across prose / Mermaid / script forms
- [ ] The report explicitly separates "helps a human reading rendered docs"
      from "helps the agent reading raw context" (C3) — never conflates them
- [ ] A clear, numbers-backed recommendation exists for whether/where each
      technique is worth adopting more broadly
- [ ] No permanent doctrine file was rewritten by this plan (C1) — findings
      are handed off, not self-executed
- [ ] `## Result` names any candidate follow-on plan/step the findings
      justify

## Result
_(executor)_

## How to verify
_(executor)_

## Deferred / concerns
- **Whether to actually roll out either technique broadly** is explicitly
  out of scope here — that's `anchor-doctrine-brevity-audit`'s call (or a
  new follow-on plan), informed by this plan's numbers.
- **A script library "for any number of given factors"** (the operator's
  broader framing) is a large surface if taken literally — this plan scopes
  down to "survey the existing pattern + pilot 1 more case," not "build a
  general-purpose decision-script framework." A generalized framework, if
  the pilot suggests one is warranted, is its own follow-on plan.
- **Docs-site rendering vs. agent-context rendering** (C3) is the single
  most important thing this plan must not blur — flagged here again since
  it's the easiest way this plan's conclusion could accidentally overclaim.
