# Plan: Indexed per-project fleet memory

- **Value:** low
- **Priority:** P3
- **Slug:** project-fleet-memory
- **Preferred models:** reasoner, mid
- **Depends on:** none
- **Release:** fleet-infra

## Coordination
<!-- Operator decision 2026-09-23. -->
**Shared retrieval, separate stores.** `plan-scoped-dynamic-context` needs the
same index-first / fetch-body-on-demand lookup this plan designs. The two
record stores stay separate — project facts are durable and human-authored,
plan context is computed from store relations — but the lookup is implemented
**once** and both call it. Whichever lands first owns the module; the other
calls it rather than forking.

## Refresh 2026-12-01
- One context-loading mechanism: `plan-scoped-dynamic-context` (features/) and this plan both load index-only context on demand. Define the shared index format once and have this plan reuse it; do not build a second loader.

## Goal

Anchor projects get a per-project memory store — one fact per file plus a one-line-per-fact index — that fleet agents load index-only each task and fetch bodies on demand, so cheap executors accumulate project knowledge (codebase quirks, flaky tests, endpoint oddities) at near-zero context cost, with a mandatory staleness caveat on recall.

## Context read

- `anchor/ANCHOR.md` — "one task per context / exactly the context it needs" (the constraint that makes index-plus-lazy-load the only viable shape at small context sizes)
- `anchor/templates/task-spec.md` `## Provided context` (where the index gets injected)
- `anchor/scaffold/` layout (memory dir must be scaffoldable)
- Structural pattern source: Fable-class memory system — one fact per file with a summary line, an index loaded each session, bodies on demand, and the rule that recall reflects "what was true when written — verify before recommending"

## Dependencies (how to fill)

Inventoried all lanes 2026-07-09. Soft consumers: tuner injection overlaps `deferred-fleet-catalogs`/`task-spec-environment-block` code paths (merge order only); `context-compaction-handoff` decisions could later feed memories (future, not blocking). → `none`

## Constraints

- Layout: `.anchor-memory/` at project root — `INDEX.md` (one line per fact: `- [title](file.md) — hook`) + one fact per file with minimal frontmatter (name, one-line description, type: quirk|convention|infra|flaky-test, date).
- **Structural mechanism only** — store *project* facts (build quirks, flaky tests, endpoint oddities), never user profiling; no policy content ported from the pattern source.
- Write path is deliberate: facts recorded via a helper (`scripts/memory.py add`) or by the critic/coordinator role — executors propose facts in `## Deferred / concerns`; they don't write memory directly (keeps small-model noise out).
- Recall: tuner injects `INDEX.md` (hard cap ~40 lines; over cap → oldest-type-first pruning warning) into specs; bodies fetched only when the index line matches the task. Every injected index carries the fixed caveat line: *"memories reflect what was true when written — verify against the current tree before relying on one."*
- Dedup-before-add and delete-when-wrong are part of the helper's contract.
- Git-tracked by default (shared team memory); `.local.md` suffix ignored for private facts — mirror the `.plans/` convention.
- Docs mirror repo files.

## Conventions

Python 3.10+; helper as thin CLI over pure index/frontmatter functions; SOLID applies.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Layout spec + scaffold: `.anchor-memory/` with INDEX.md, README stub, `.gitignore` for `*.local.md` | `anchor/scaffold/`, `scripts/anchor.py` scaffolding | Scaffolded fixture project contains the tree | mid |
| 2 | `scripts/memory.py` — add (dedup check), remove, reindex; pure core functions | new script | Unit tests: add/dup/remove/reindex round-trips; index line format stable | mid |
| 3 | Tuner injects capped INDEX.md + caveat line into specs when the dir exists | `scripts/prompt_tuner.py` | Integration test: fixture memory → spec contains index + caveat; 41-line index → cap warning | mid |
| 4 | Doctrine: ANCHOR.md section (write path, recall rules, staleness caveat); mythos-core ≤2-line addition — treat recalled facts as `(unverified)` until checked (no renumbering) | `anchor/ANCHOR.md`, `anchor/system-prompts/mythos-core.md` | Rule numbers unchanged; prose review | reasoner |
| 5 | Docs mirror + full test pass | `docs/docs/`, `tests/` | docs build + `pytest -q` exit 0 | small |

## Risks

- Memory bloat/rot → index cap + dedup contract + delete-when-wrong; critic role owns pruning during review passes.
- Stale facts steering executors wrong → mandatory caveat line + mythos-core `(unverified)` treatment; facts carry dates.
- Executors writing junk memories → write path restricted to helper + critic/coordinator roles by doctrine (and by `planner-executor-role-split` path rules once landed).

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step overqualified for its tier → downgrade

## Done when

- Scaffolded projects contain `.anchor-memory/`; helper round-trips facts with dedup; tuner injects capped index + caveat (test-proven); doctrine and mirrored docs updated; `pytest -q` and docs build exit 0.
