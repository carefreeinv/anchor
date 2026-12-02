# Plan: Simplify the mythos-core rules (rule 11 first)

- **Value:** medium
- **Priority:** P1
- **Slug:** simplify-doctrine-rules
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Release:** doctrine-quality

## Progress
- [ ] Step 1: Clause ledger for rules 9–17
- [ ] Step 2: Rewrite rule 11 to gate + tokens
- [ ] Step 3: Backfill ledger gaps into `model-fitness.md`
- [ ] Step 4: Trim rules 9, 10, 12, 14, 15, 16, 17 against their reference files
- [ ] Step 5: Reconcile platform + docs mirrors
- [ ] Step 6: Behavioral read-back on a small/local model
- [ ] Step 7: `/commit-prep`
- [ ] Done when holds

## Goal

`anchor/system-prompts/mythos-core.md` states each rule as its **gate, its token,
and its stop condition**, with the elaboration living in the reference file the
rule already names — cutting rule 11 from 403 words to ≤120 and the whole
prompt from 2,109 to ≤1,450 words, with **no** change to any behavioral contract.

## Context read

- `anchor/system-prompts/mythos-core.md` — the 17 rules; measured word counts below
- `anchor/model-fitness.md` — the fit-check reference rule 11 points at; already
  carries §"Temporary coordinator", the closed profile-tag table, and
  §"What does *not* trigger the fit check" in full
- `platforms/claude-code/CLAUDE.md:29` — an existing ~150-word condensation of
  rule 11 that has been shipping; evidence the short form is sufficient
- `platforms/grok-build/GROK.md:79-84`, `platforms/chat/CHAT.md:194-197` — shorter mirrors still
- `scripts/orchestrate.py:77,386` — parses `SUGGEST-ESCALATE:` / `SUGGEST-REROUTE:`
  as a bare first line **or** after rule 13's six-line preflight
- `scripts/anchor.py:83` — `model-fitness.md` is in `CORE_FILES`, so it is always
  scaffolded next to `mythos-core.md` (`tests/test_anchor.py:54-55`)
- `CHANGELOG.md:23,61` — rule 11's current length is scar tissue: the dual-axis
  addition, then the "lesser models declined work they were suited for" fix
- Completed and already merged into the baseline below: `per-prompt-bidirectional-model-fit`
  (rule 10, the downward-fit protocol), `respectful-pushback-and-product-guidance`
  (rule 16), and the market-research suggestion (rule 17). Do not re-plan them.

### Measured baseline (words per rule, `mythos-core.md`, re-measured 2026-12-01)

| Rule | Words | | Rule | Words |
|---|---|---|---|---|
| 1 | 40 | | 10 | 130 |
| 2 | 75 | | **11** | **403** |
| 3 | 35 | | 12 | 113 |
| 4 | 34 | | 13 | 101 |
| 5 | 38 | | 14 | 232 |
| 6 | 72 | | 15 | 184 |
| 7 | 55 | | 16 | 148 |
| 8 | 77 | | 17 | 206 |
| 9 | 76 | | **total** | **2,019** (file: 2,109) |

Rule 11 is 20% of the rules and 1.7× the next-longest rule (14 is 232). Rules 1–8
— the original doctrine — average 53 words and need no work. The bloat is entirely
in rules added later (9–17), and most of it restates a file that ships in the same
directory. Rules 16 and 17 are new since this plan was drafted and are in scope.
Re-measure before Step 2; the file moves often.

## Dependencies (detail)

- None. `per-prompt-bidirectional-model-fit` (which rewrites rules 10 and 11) is
  completed and merged, so the rewrite-conflict risk this plan once carried is gone;
  simplify the merged text as it stands.

## Constraints

- **No behavioral change.** Every normative clause removed from a rule must
  already exist — or be added by this plan — in a file that `scripts/anchor.py`
  scaffolds into consumer projects. Deleting a clause outright is out of scope.
- **Tokens are byte-stable:** `SUGGEST-ESCALATE:`, `SUGGEST-REROUTE:`,
  `TEMPORARY-COORDINATOR:`, and rule 13's fixed six lines are parsed by
  `orchestrate.py` and asserted in `tests/test_orchestrate.py` — unchanged.
- **Anti-under-rating stays inline.** The one sentence that a stronger model
  existing / an unfamiliar multi-file task / one hard step are *not* grounds to
  escalate must remain **in the rule**, not only by reference. It fixed a real
  regression on models least likely to go read the reference file.
- Rule count and numbering stay 1–17 (blog posts, CHANGELOG, platform files, and
  `docs/` all cite rules by number).
- Markdown prose only; no product code.

## Conventions

Markdown doctrine files; imperative second-person rule voice, bold for the
binding term, backticks for literal tokens — as in rules 1–8. SOLID's spirit
applies to prose here: one rule owns one contract, and the reference file owns
the explanation.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Build a clause ledger: every normative sentence in rules 9–17 tagged `gate` / `token` / `elaboration`, and for each `elaboration` the file + section that already carries it (or `GAP`) | scratchpad ledger only | Ledger row count = sentence count in rules 9–17; zero untagged rows | reasoner |
| 2 | Rewrite rule 11: two axes in order, both tokens verbatim, one-line temporary-coordinator pointer, one inline anti-under-rating sentence, one pointer to `model-fitness.md` §"What does *not* trigger the fit check" | `anchor/system-prompts/mythos-core.md` | `wc -w` on rule 11 ≤120; both tokens and `TEMPORARY-COORDINATOR:` still present verbatim | reasoner |
| 3 | Backfill every `GAP` row from step 1 into `anchor/model-fitness.md` (expected small: mid/small/local may-not-self-appoint, `Preferred models` tiers-vs-names floor) | `anchor/model-fitness.md` | Each `GAP` row resolves to a file + heading; ledger has no `GAP` left | reasoner |
| 4 | Trim rules 9, 10, 12, 14, 15, 16, 17 the same way — 9 → `.anchor/conventions.md` + ANCHOR.md code-quality defaults, 10 → `model-fitness.md` (keep the `SUGGEST-DOWNGRADE:` first-line token and the no-spam sentence inline), 12 → ANCHOR.md docs-vs-plans rule, 14 → its guardrail triple, 15 → `anchor/templates/handoff.md` (which already lists the five sections), 16 and 17 → their reference homes (locate first; add as `GAP` rows if none) | `anchor/system-prompts/mythos-core.md`, `anchor/ANCHOR.md`, `anchor/templates/handoff.md` | Each trimmed rule ≤120 words; whole prompt ≤1,450 words; the anti-pattern list (the `Anti-patterns you must never exhibit` paragraph) still names every dropped prohibition | reasoner |
| 5 | Reconcile mirrors so none is longer than the doctrine it mirrors and none is the sole home of a clause | `platforms/{claude-code,grok-build,chat,local-models}/*`, `docs/docs/{doctrine,model-fitness}.md`, `docs/docs/platforms/*` | Every mirror's fit-check section ≤ its mythos-core rule in words; `grep` for each token returns unchanged spelling everywhere | mid |
| 6 | Behavioral read-back: prompt a `small`/local endpoint with the trimmed prompt on (a) a weak-column task, (b) a well-fitting multi-file plan, (c) a specialty mismatch; confirm escalate / silent-proceed / re-route respectively | `scripts/` fleet endpoints, scratchpad transcripts | (a) emits `SUGGEST-ESCALATE:`, (b) emits **no** model token, (c) emits `SUGGEST-REROUTE:` — record transcripts in `## Result` | mid |
| 7 | `/commit-prep` — full test run, CHANGELOG entry, blog only if the doctrine change is operator-visible | `CHANGELOG.md`, `docs/blog/` if warranted | `/commit-prep` green | mid |

## Risks

- **Regression to over-shy escalation** (the `CHANGELOG.md:61` bug) → the
  anti-under-rating sentence stays inline (constraint above) and step 6(b) is the
  explicit test for it; if (b) escalates, restore wording rather than ship.
- **A clause is silently lost** → step 1's ledger is the gate; nothing is deleted
  that does not resolve to a scaffolded file.
- **Weak models can't reach the reference file** (no filesystem, chat-only) →
  `model-fitness.md` is a `CORE_FILES` scaffold and platform files already inline
  the short form; keep every *gate* inline and offload only *explanation*.
- **Concurrent doctrine edits** (new rules keep landing, as 16 and 17 did) → re-run
  the baseline measurement at Step 1 and rebase before Step 2.
- **Compression rewrites meaning while sounding cleaner** → step 2 and 4 diffs
  are reviewed clause-by-clause against the ledger, not read as prose.

## Escalation triggers

- Ledger shows a clause with no reference-file home and no obvious owner → back
  to planner; it may be a real doctrine gap, not bloat.
- Step 6 shows any behavior change → stop, restore the longer wording for that
  clause, note it as load-bearing.
- Trimming would require renumbering rules → back to planner.

## Done when

- Rule 11 is ≤120 words; rules 9, 10, 12, 14, 15, 16, 17 are each ≤120 words; the
  whole of `mythos-core.md` is ≤1,450 words.
- `SUGGEST-ESCALATE:`, `SUGGEST-REROUTE:`, `SUGGEST-DOWNGRADE:`, `TEMPORARY-COORDINATOR:`
  and rule 13's six preflight lines are byte-identical to today; rules are still
  numbered 1–17.
- Every clause removed from a rule is present in a file listed in
  `scripts/anchor.py`'s `CORE_FILES` (ledger has zero `GAP` rows).
- Rule 11 still states inline that a stronger model existing, an unmatched
  `Preferred models` list, an unfamiliar/multi-file task, or one hard step are
  not grounds to escalate or re-route.
- Step 6's three probes produce escalate / silence / re-route as specified.
- `pytest` green; `/commit-prep` green; no docs page or platform file contradicts
  the trimmed rules.

## Result

<!-- filled by /work -->

## How to verify

<!-- filled by /work -->

## Deferred / concerns

- Rules 1–8 are deliberately untouched — they are already terse and are the most
  quoted text in the repo.
- The same gate/token/reference discipline would likely cut `platforms/*` standing
  rules and the `/work` skill files too; out of scope here, worth a follow-up
  draft once this one proves the method.
