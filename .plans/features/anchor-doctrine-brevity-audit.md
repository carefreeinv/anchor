# Plan: Anchor doctrine brevity audit — trim + FAQ-style edge-case extraction

- **Value:** high
- **Priority:** P2
- **Slug:** anchor-doctrine-brevity-audit
- **Preferred models:** reasoner, mid
- **Assignee:** ai
- **Depends on:** release-priority-and-dependencies

## Refresh 2026-12-01
- Baselines in the Why-now table are stale; re-measure at Step 1 (now: `work.md` 873 lines, `review.md` 624, `deploy.md` 353, `audit.md` 262, `optimize.md` 241 — `work.md` grew ~27% since 2026-09-11).
- **Split with `simplify-doctrine-rules`:** that plan trims the `mythos-core.md` rules; this one trims the command/skill files. Same gate/token/reference method — land `simplify-doctrine-rules` first so the method is proven, then apply it here. Do not touch `mythos-core.md` in this plan.
- **One FAQ, not two:** `docs-audience-toggle` owns the docs-site FAQ page. The extracted reference files this plan creates live under `anchor/` (scaffolded) and may be linked from that FAQ; do not create a second FAQ page.
- The hard dependency on `release-priority-and-dependencies` is an explicit operator decision (see Dependencies), kept.

## Progress
- [ ] Step 1: Inventory + baseline every always/routinely-loaded doctrine file (line + rough token count)
- [ ] Step 2: Classify each file's content: core (every invocation needs it) vs. edge-case (rare situation, currently inlined anyway)
- [ ] Step 3: Design the edge-case extraction mechanism (FAQ/decision-tree pointer, not a second doctrine copy)
- [ ] Step 4: Extract + trim the two largest offenders (`/work`, `/review`) as the proof of the mechanism
- [ ] Step 5: Apply the same pass to the remaining flagged files
- [ ] Step 6: Re-measure; docs + CHANGELOG; no regression in hard-rule coverage
- [ ] Done when holds

## Goal
Anchor's stated value proposition is token/cost efficiency, but its own
doctrine files — the ones loaded on every invocation of `/work`, `/review`,
and the always-loaded `CLAUDE.md`/`ANCHOR.md`/mythos-core system prompt — have
grown large enough to work against that pitch. This plan (a) measures the
actual per-invocation token footprint across core doctrine, (b) separates
"every session needs this" from "this only matters in an edge case that's
currently inlined for everyone," and (c) moves the edge-case material behind
a lightweight FAQ/decision-tree pointer so it's fetched only when the
situation actually arises, not paid for on every routine pick-a-plan-and-go
invocation.

## Why now (this session's context)

Raised immediately after `plan-release-tracking` returned from `/review`
with a **Needs Work** verdict for exactly this reason: that one feature alone
added 48 lines across the 4 files `/work`/`/review` load on every
invocation (`.claude/commands/work.md` +13, `.claude/commands/review.md`
+11, and their Grok mirrors +13/+11) — for a feature most sessions will
never touch (an operator who hasn't created a release file gets zero value
from those lines, every single time). Baseline sizes as of 2026-09-11:

| File | Lines | Loaded |
|------|-------|--------|
| `.claude/commands/work.md` | 686 | every `/work` invocation |
| `.grok/skills/work/SKILL.md` | 653 | every `/work` invocation (Grok) |
| `.claude/commands/review.md` | 472 | every `/review` invocation |
| `.grok/skills/review/SKILL.md` | 473 | every `/review` invocation (Grok) |
| `.claude/commands/deploy.md` | 353 | every `/deploy` invocation |
| `.claude/commands/audit.md` | 262 | every `/audit` invocation |
| `.claude/commands/optimize.md` | 241 | every `/optimize` invocation |
| `anchor/model-fitness.md` | 228 | referenced by `/work`'s fit logic |
| `platforms/claude-code/CLAUDE.md` | 185 | every session in a scaffolded project |
| `anchor/ANCHOR.md` | 157 | read "first" per doctrine |
| `.claude/commands/release.md` | 148 | every `/release` invocation |
| `.claude/commands/commit-prep.md` | 140 | every `/commit-prep` invocation |
| `anchor/capacity-routing.md` | 107 | referenced when routing/capacity matters |

The operator explicitly asked for this to land **after**
`release-priority-and-dependencies` (not before) — so the brevity pass is
informed by that plan's *final* doctrine-text shape too, rather than
trimming `/work`/`/review` twice in quick succession.

## Context read
- This session's `/review` Needs Work verdict on `plan-release-tracking` —
  the concrete trigger; its `## Review notes` section has the exact line
  counts above.
- `.claude/commands/work.md`, `.grok/skills/work/SKILL.md`,
  `.claude/commands/review.md`, `.grok/skills/review/SKILL.md` — largest,
  most-invoked files; primary audit targets.
- `anchor/ANCHOR.md`, `platforms/claude-code/CLAUDE.md`,
  `anchor/system-prompts/mythos-core.md` — the smaller, genuinely
  always-on-every-session files; a different kind of target (every line here
  really does cost every session, so cuts matter even more per line, but the
  files are already fairly lean — verify before assuming they need work).
- `anchor/model-fitness.md`, `anchor/capacity-routing.md` — referenced
  rather than always-inlined; check whether `/work`'s "Model fit" section
  duplicates content already in `model-fitness.md` instead of pointing at it.
- `release-priority-and-dependencies` (hard dependency) — lands its own
  doctrine additions to the same 4 core files; this audit should account for
  whatever shape that plan actually ships, not a guess made before it lands.

## Dependencies
Hard-blocked on `release-priority-and-dependencies` per explicit operator
instruction — this pass audits the *settled* doctrine surface, including
whatever that plan adds, not a moving target. No other open plan owns
doctrine-wide brevity; `simplify-doctrine-rules` (existing feature, P1, in
the `doctrine-quality` release) targets mythos-core rule text specifically —
soft-coordinate rather than duplicate: that plan's scope is rule
*correctness/simplicity*, this plan's is *token footprint + edge-case
placement* across the whole doctrine surface, including files
`simplify-doctrine-rules` doesn't touch. If the two turn out to overlap
once both are scoped in detail, merge or explicitly split before executing
either further.

## Constraints

### C1 — Never silently drop a hard rule or safety guarantee
Every "MUST"/"never"/hard-rule-tagged instruction currently in a doctrine
file stays enforced somewhere reachable — either kept inline (it's core) or
moved to an FAQ/reference file **with a pointer left in the exact place it
used to live**, never just deleted because it looked verbose. A cut that
turns out to have silently dropped a real constraint is worse than the
bloat this plan is trying to fix.

### C2 — Core vs. edge-case is a judgment call, not a mechanical filter
"Loaded every invocation" is a fact; "actually needed every invocation" is a
judgment call about how often the situation it governs actually comes up in
practice (rare model quirks, uncommon merge-conflict shapes, multi-machine
edge cases already flagged in this repo's own history, etc.). Classify
per-section, not per-file — a 600-line file can still be 90% core content
that's just verbosely written, in which case the fix is *tightening prose*,
not extraction. Don't force every large file into the FAQ pattern if the
real problem is just wordiness.

### C3 — The extraction mechanism is a pointer, not a second doctrine copy
Whatever FAQ/decision-tree structure this plan builds (e.g. `anchor/faq/<topic>.md`
files, or a single `anchor/faq.md` with a lookup table), the **canonical**
text for any given rule lives in exactly one place. The main doctrine file
keeps a short trigger + pointer ("if you hit a conflicting merge with an
unusual X, see `anchor/faq/merge-edge-cases.md`"), not a duplicated summary
that can drift from the extracted detail. This mirrors the exact anti-pattern
already named in this repo's own conventions (`local-models-ensure`'s C7 —
"one implementation of the command matrix," not two copies that drift).

### C4 — Trim for the model actually reading it, not just line count
A 20-line paragraph that a small/less-reliable model needs stated explicitly
(so it doesn't have to infer a rule) is not automatically "bloat" just
because it's long — some of this repo's existing verbosity exists precisely
because terse doctrine caused smaller models to miss a rule in earlier
iterations (see this repo's own git history / completed plans referencing
model confusion). Prefer *tightening wording* and *removing genuinely
redundant restatement* over blindly shortening explanatory rules that exist
for a documented reason. When in doubt about whether a passage is core or
padding, check whether a completed plan or `## Deferred / concerns` note
explains why it was added — if so, that's a data point that it's earning its
keep, not proof it should stay verbatim forever, but don't cut it without
reading why it exists first.

### C5 — Measure before and after
Step 1's baseline (line count today; token count if a tokenizer is easily
available in this environment, else line count as the proxy) must be
re-measured in Step 6 so "did this actually help" is answered with numbers,
not a feeling. Report both the core-doctrine total and the two flagship
files (`/work`, `/review`) specifically, since those are cited as the
motivating example.

## Conventions
Markdown-only changes to doctrine/skill files; no code. Dual-surface parity
(Claude `.claude/commands/*.md` and Grok `.grok/skills/*/SKILL.md`) must be
kept byte-consistent for any shared paragraph, per this repo's existing
convention — an extraction that diverges between the two surfaces is worse
than not extracting.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Inventory every doctrine/skill file with a line count (token count if cheap) baseline table, expanded from the one in this plan's "Why now" section to cover every `.claude/commands/*.md`, `.grok/skills/*/SKILL.md`, and `anchor/*.md` file, noting invocation frequency (every session / every skill call / referenced-on-demand) | (read-only; a report, not a doc edit) | Table covers every file in those three trees; frequencies are stated, not assumed | mid |
| 2 | Per flagged file (start with `/work`, `/review`, `/deploy`, `/audit`, `/optimize` — the largest), classify each section as core / tighten-able prose / edge-case-extractable, citing why for anything marked edge-case (which situation, how rare) | same files (annotation pass; no edits yet) | Every section of the 5 largest files has a classification with a one-line reason | reasoner |
| 3 | Design the extraction mechanism per C3: where FAQ/reference files live, the pointer format left behind in doctrine bodies, and how a project-scaffolded copy of this mechanism reaches consumer projects (scaffold copy list, `scripts/anchor.py`) | new `anchor/faq/` (or equivalent) design note | Design states file location, pointer format, and scaffold-copy answer; reviewed against C3 before Step 4 starts | reasoner |
| 4 | Execute the extraction + tightening on `.claude/commands/work.md` + `.grok/skills/work/SKILL.md` (both surfaces, kept in lockstep) as the proof of the mechanism; re-measure against Step 1's baseline | those two files, new FAQ file(s) | Line/token count drops measurably; every extracted rule still reachable via its pointer; `pytest`/`check_docs_sync.py` (if applicable) still green | mid |
| 5 | Repeat for `.claude/commands/review.md` + `.grok/skills/review/SKILL.md`, then the next-largest flagged files from Step 2's classification, in priority order (largest / most-invoked first) | remaining flagged doctrine files | Same measurable-reduction + reachability bar per file | mid |
| 6 | Re-measure the full baseline table from Step 1; CHANGELOG entry; docs note on the new FAQ mechanism if one didn't already exist; confirm no hard rule lost its pointer (spot-check a sample against Step 2's classification notes) | `CHANGELOG.md`, docs | Before/after table in the plan `## Result`; `/commit-prep` green | small |

## Risks
- **Extraction becomes a second, drifting copy of the same rule** → C3;
  the pointer-not-duplicate discipline is the whole point, and this is the
  single most likely way this plan backfires if executed carelessly.
- **Cutting a hard rule that only mattered for weaker models** → C4; this
  repo has direct history of small models missing implicit rules — verify
  against completed-plan context before trimming anything that reads as
  "obviously verbose."
- **Two plans (`simplify-doctrine-rules`, this one) both rewrite the same
  file with different goals and conflict** → soft-coord note in Dependencies;
  check for overlap before executing either past its current scope.
- **A large diff to `/work`/`/review` doctrine text landing without human
  review of the actual before/after prose** → these are exactly the files
  this repo's own `/review` process exists to check; do not skip that step
  for this plan just because the change is "just doctrine text."
- **Perfectionism stall** — auditing every file in the tables above to the
  same depth could balloon into its own multi-week effort → Steps 4-5
  explicitly prioritize the largest/most-invoked files first and treat
  "every file, exhaustively" as optional continuation, not this plan's own
  Done when.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Whether a specific paragraph is core-for-weaker-models vs. genuine bloat is
  a judgment call this plan explicitly cannot fully mechanize (C2/C4) —
  escalate specific disputed passages to a human/bigger-model call rather
  than guessing at scale
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- [ ] Baseline + after-measurement table exists for every file in the "Why
      now" inventory (expanded to the full tree per Step 1), showing before
      vs. after line/token counts
- [ ] `/work` and `/review` (both platform surfaces) show a measurable
      reduction in always-loaded body length, with every extracted rule
      still reachable via an explicit pointer left in place
- [ ] The FAQ/reference mechanism has exactly one canonical copy of each
      extracted rule — no duplicated/drifting summaries
- [ ] No hard rule or safety guarantee is unreachable after the pass (spot
      -checked against Step 2's classification notes)
- [ ] `/commit-prep` green; CHANGELOG records the change

## Result
_(executor)_

## How to verify
_(executor)_

## Deferred / concerns
- This plan intentionally does not commit to auditing *every* file in
  Anchor's doctrine tree to completion — it prioritizes the largest/most-
  invoked offenders and treats full coverage as optional follow-on, per the
  "perfectionism stall" risk above.
- Whether the FAQ mechanism should be a flat `anchor/faq.md` lookup table or
  a directory of topic files is left to Step 3's design note — both are
  reasonable; the operator's own phrase "internal FAQ decision tree" suggests
  a small navigable structure rather than one giant file, but the concrete
  shape should be decided once the actual edge-case inventory (Step 2) is in
  hand, not guessed now.
- Possible overlap with `simplify-doctrine-rules` (existing P1 feature) is
  flagged but not resolved here — whoever picks either plan up first should
  check the other's current scope before proceeding.
