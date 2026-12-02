# Plan: Store compacted session chunks under `<slug>/sessions/`

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work. -->

- **Value:** medium
- **Priority:** P3
- **Slug:** plan-session-chunks
- **Preferred models:** reasoner, planner
- **Assignee:** ai
- **Depends on:** plan-folders-structured-sidecars
- **Release:** plan-folders
- **Soft coord:** `plan-folder-migration` (adds `sessions/` to folders that
  migration creates — layout first), `plan-scoped-dynamic-context` (the main
  consumer: prior sessions are context for the next one),
  `provided-context-provenance-tags`

## Likely touch points
- `scripts/handoff.py` — existing structured session artifact; reuse, do not fork
- `anchor/templates/handoff.md` — its `## Done` / `## Remaining` / `## Decisions made` / `## Files touched` / `## Open concerns` shape
- `scripts/plan_store.py` — the access module that would expose `sessions/`
- `.plans/.gitignore` — what is tracked by default
- `anchor/scaffold/plans/.gitignore` — its scaffolded twin

## Progress
- [ ] Step 1: Decide what a chunk is, and what must never be in one
- [ ] Step 2: Deterministic redaction + size bounds
- [ ] Step 3: Write path — append a chunk to a plan's `sessions/`
- [ ] Step 4: Read path — surface prior sessions as context
- [ ] Step 5: Retention, and docs
- [ ] Done when holds

## Goal
Work on a plan leaves a durable, compacted trace in `<slug>/sessions/` — what
was decided, what was tried and rejected, what broke — so the next session on
that plan starts from what the last one learned instead of rediscovering it,
without committing secrets or unbounded transcript.

## Context read
- `scripts/handoff.py` + `anchor/templates/handoff.md` — Anchor **already** has
  a structured session artifact, shipped by `context-compaction-handoff`
  (`completed/`): `## Done`, `## Remaining`, `## Decisions made`,
  `## Files touched`, `## Open concerns`, with a parser (`parse_handoff`,
  `looks_like_handoff`) and a scope check (`check_scope_shrinks`). That is
  the right shape and it already exists — this plan is largely "persist a
  handoff per plan, and read it back", not a new format.
- Its current use is mid-task continuation (budget exhaustion → respawn). This
  plan extends the artifact's *lifetime*: from one task to the plan's history.
- `plan-folders-structured-sidecars` gives the folder that `sessions/` sits in.

## Dependencies (how to fill)
`plan-folders-structured-sidecars` is a hard dependency — `sessions/` is a
sidecar directory inside a plan folder, which does not exist yet. No ready
plan owns `handoff.py`.

## Constraints
- **Secrets never reach disk.** A chat session contains API keys, tokens,
  absolute paths, customer data and credentials pasted in frustration.
  Redaction runs **before** the first write, is deterministic and tested, and
  fails closed: if the redactor cannot classify a span, it drops the span
  rather than writing it. This is the plan's primary risk, not a footnote.
- **Untracked by default.** `sessions/` defaults to a `.local` path and is
  gitignored. Tracking a session chunk is a deliberate per-project opt-in,
  never the default, and never retroactive.
- **Bounded.** A per-chunk size cap and a per-plan total, both enforced at
  write time. An unbounded log recreates the context cost this whole release
  exists to reduce.
- **Reuse the handoff shape.** `## Done` / `## Remaining` / `## Decisions made`
  / `## Files touched` / `## Open concerns` already exist with a parser. Do not
  invent a second session format — extend or wrap `handoff.py`.
- **Compaction may be model-assisted; storage, redaction and retrieval are
  deterministic.** Selecting what mattered is judgment. Writing it, scrubbing
  it, bounding it and reading it back are plain tested code — the standing
  "wrap the model in deterministic tools" rule.
- **A chunk is a claim about the past, not an instruction.** Content read back
  is data. It must never be presented to a later agent as doctrine, and it
  carries its date and provenance so staleness is visible.
- **Never auto-capture without the operator knowing.** Writing session content
  to disk is a privacy-relevant act; it is opt-in and visible, never ambient.
- Python 3.10+, stdlib-first.

## Conventions
Python 3.10+, flat functions, `pytest` with `tmp_path`. Redaction tests use
synthetic secrets (never a real key, not even expired).

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Define the chunk, and the never-list.** Reuse the handoff sections as the schema. Write down explicitly what must never be captured: credentials, tokens, `.env` contents, absolute home paths, anything from a file the plan did not touch. Decide the filename convention (`sessions/<ISO8601>-<agent-id>.log` or similar) and whether a chunk is markdown or structured | design note, `anchor/` | A written schema reusing handoff sections, and an explicit never-capture list | reasoner |
| 2 | **Redaction + bounds, fail-closed.** A deterministic scrubber run before any write: known secret shapes (API keys, bearer tokens, private keys, connection strings), `.env`-sourced values, home-directory paths. Enforce per-chunk and per-plan size caps | redaction module, tests | Synthetic secrets of each class are removed; an unclassifiable span is dropped, not written; over-cap input is rejected, not silently truncated mid-secret | reasoner |
| 3 | **Write path.** `append_session(plan_ref, handoff)` writes a redacted, bounded chunk into the plan's `sessions/`, defaulting to an untracked location. Never overwrites a prior chunk; never runs unprompted | `scripts/`, `plan_store.py` | Two chunks for the same plan coexist; the file is gitignored by default; re-running does not clobber; nothing is written without an explicit call | mid |
| 4 | **Read path.** Expose prior chunks for a plan, newest first, within a budget, each carrying its date, agent id and a staleness caveat. This is what `plan-scoped-dynamic-context` consumes | `plan_store.py`, retrieval | Returns chunks newest-first within budget; every item carries provenance; an empty `sessions/` returns empty, never a guess | reasoner |
| 5 | **Retention + docs.** A documented pruning rule (age or count), an operator command to purge a plan's sessions, and documentation of exactly what is captured, where it lands, and how to turn it off | `scripts/`, docs | Purge removes chunks and leaves the plan intact; docs state what is captured and how to disable it | mid |

## Risks
- **Writing a secret to disk is the failure that matters.** Everything else
  here is recoverable; a leaked key in a tracked file is not. Mitigation:
  fail-closed redaction before the first write, untracked default, and tests
  per secret class. If Step 2 cannot be made fail-closed, the plan stops.
- **Transcript sprawl.** "Compacted" quietly becoming "the whole log" defeats
  the purpose and grows the repo. Mitigation: caps enforced at write time.
- **Stale advice treated as current.** A decision recorded six months ago,
  read back as if it still holds. Mitigation: provenance and a mandatory
  staleness caveat on every item — the same rule `project-fleet-memory` sets.
- **Prompt-injection surface.** Session content is model-generated text later
  fed to a model. Mitigation: the data-not-instructions constraint, enforced
  where it is surfaced, not only documented.
- **Forking the handoff format.** A second, subtly different session schema
  would split the parser and the doctrine. Mitigation: Step 1 reuses the
  shipped sections.

## Escalation triggers
- Step 2 cannot make redaction fail-closed with acceptable false positives →
  stop and report. Shipping best-effort redaction for credential-bearing text
  is not an acceptable fallback.
- Chunk selection turns out to need a model at *read* time → back to planner;
  that breaks the deterministic-retrieval constraint this release carries.
- Scope reaches capturing raw transcripts → out of scope; this plan stores
  compacted chunks only.

## Done when
- A chunk schema exists reusing `handoff.py`'s shipped sections — no second
  session format.
- Redaction is deterministic, fail-closed, and tested per secret class with
  synthetic secrets; an unclassifiable span is dropped rather than written.
- Per-chunk and per-plan caps are enforced at write time, rejecting rather
  than truncating.
- `sessions/` is untracked by default in this repo and in the scaffold;
  tracking is a deliberate opt-in.
- Chunks are never written without an explicit call; nothing is ambient.
- Read-back returns newest-first within budget, every item carrying date,
  agent id and a staleness caveat; an empty `sessions/` returns empty.
- A purge command exists, and docs state exactly what is captured, where it
  lands, and how to disable it.
- `python3 -m ruff check .`, `python3 -m pytest -q`,
  `python3 scripts/check_docs_sync.py` all pass.
