# Plan: `skills-index.md` denies Aider has a slash-command runtime; `AIDER.md` says it does

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work.
     Promote via /draft --promote when scoped. -->

- **Priority:** P3
- **Slug:** aider-skills-index-slash-runtime-claim
- **Preferred models:** small
- **Assignee:** ai
- **Depends on:** none
- **Release:** local-inference-optimizations
- **Soft coord:** `aider-work-slash-command-shim` (its Step 4 rewrites the same
  three passages; whichever lands second re-reads the other's text first)

## Likely touch points
- `platforms/aider/skills-index.md:4-7` — the HTML comment asserting "Aider has
  no slash-command runtime and no on-demand file-read tool"
- `platforms/aider/AIDER.md:27-31` — the corrected statement ("Aider *does*
  have its own slash-command runtime")
- `docs/docs/platforms/aider.md` — **only if** the published page repeats the
  claim (Step 3 is conditional; check before assuming). `aider-local-files-untracked`
  also edits this page, so confirm which text each plan owns before touching it.

## Progress
- [ ] Step 1: Correct the claim in `skills-index.md`
- [ ] Step 2: Re-check the second half of the same sentence
- [ ] Step 3: Mirror to docs if the published page repeats it
- [ ] Done when holds

## Goal
`platforms/aider/skills-index.md` stops telling readers Aider has no
slash-command runtime, so it agrees with `AIDER.md` and with Aider's actual
behavior.

## Context read
- `platforms/aider/skills-index.md:4-7` — "(Aider has no slash-command runtime
  and no on-demand file-read tool, so the procedure has to already be in
  context…)"
- `platforms/aider/AIDER.md:27-31` — "Aider *does* have its own slash-command
  runtime — it treats any chat message that *starts* with `/` as one of its own
  built-in commands … and replies `Invalid command: work`"
- Aider 0.86.2 source: `aider/commands.py:276-332` — a `Commands` class, a
  command table built from `cmd_*` attributes, and a dispatcher. A runtime.

## Why this is a bug, not a nit
The two files ship together (both loaded via `read:` in the same
`.aider.conf.yml`) and are scaffolded into downstream projects, so a model
reads both in one context and gets contradictory statements about its own
harness. The wrong version is also load-bearing: "Aider has no slash-command
runtime" is the stated *reason* the `/work` procedure is inlined into context,
and it is the reason a command shim was never attempted. The real constraint is
narrower — Aider's runtime exists but only dispatches commands it knows about.

## Dependencies (how to fill)
Checked all lanes. Nothing blocks a text correction.
`aider-work-slash-command-shim` touches the same paragraphs but neither plan
needs the other: this one corrects a false statement, that one changes the
recommended invocation. Soft coord only.

## Constraints
- Text only. No code, no behavior change.
- Do **not** delete the surrounding guidance — the *conclusion* (inline the
  procedure rather than fetch it on demand) stays correct; only the stated
  reason is wrong.
- Do not restate the fix as a roadmap item or reference any `.plans/` slug in
  shipped text.

## Conventions
Markdown matching the surrounding file: HTML comments for scaffolding notes,
"Verified against Aider <version>, <date>" for any behavioral claim.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Replace "Aider has no slash-command runtime" with the accurate constraint — Aider's runtime dispatches only its own built-in `cmd_*` commands and rejects unknown ones, so an Anchor skill name is not reachable as a slash command by default — keeping the inline-the-procedure conclusion intact | `platforms/aider/skills-index.md` | `grep -n "no slash-command runtime" platforms/aider/` returns nothing | small |
| 2 | Verify the rest of that sentence independently: confirm whether "no on-demand file-read tool" is still true for Aider 0.86.2 before leaving it in place; correct or date-stamp it | `platforms/aider/skills-index.md` | The retained clause carries a version + date, or is removed | small |
| 3 | If `docs/docs/platforms/aider.md` repeats either claim, mirror the correction; add a CHANGELOG line only if the published page changed | `docs/docs/platforms/aider.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py` prints OK | small |

## Risks
- **Overcorrecting into the shim's scope.** This plan must not change *which*
  invocation is recommended; a reader should still be told to type bare `work`
  until the shim ships. Mitigation: Step 1 touches the reason clause only.
- Step 2 may find the file-read claim is also stale, widening the diff →
  acceptable, but keep it to the same sentence; anything larger goes back to
  `/draft`.

## Escalation triggers
- Step 2 finds Aider 0.86.2 *does* have an on-demand file-read tool that would
  change the drone brief's design → back to planner; that is a design question,
  not a typo fix.

## Done when
- `grep -rn "no slash-command runtime" platforms/ docs/` returns nothing.
- `platforms/aider/skills-index.md` and `platforms/aider/AIDER.md` make the
  same factual claim about Aider's slash-command handling.
- The inline-the-procedure guidance is still present and still justified.
- Every retained behavioral claim in the edited sentence carries a verified
  Aider version and date.
- `python3 scripts/check_docs_sync.py` passes.

## Handoff
blocked 2026-10-28 — operator: Aider had limited success; prioritize Anchor CLI (`cli-driven-plan-platform`) instead. Unblock when Aider docs work is wanted again.
