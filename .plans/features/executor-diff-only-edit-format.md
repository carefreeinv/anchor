# Plan: Ask executors for patch hunks, not complete modified files

- **Value:** high
- **Priority:** P2
- **Slug:** executor-diff-only-edit-format
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** apply-executor-diff-via-git-apply
- **Soft coord:** `apply-refuse-catastrophic-whole-file` (completed: guard for the failure this plan makes rarer). `executor-tooless-preflight-burns-attempts` (completed).

## Likely touch points
- `scripts/apply_executor_diff.py: EDIT_FORMAT`, `apply_reply()` — prompt text; refuse whole-file replacement of an existing file when the endpoint is `diff`-mode
- `scripts/anchor_client.py` — per-endpoint quirk `edit_format: diff | whole` (quirks belong here, never in callers)
- `scripts/orchestrate.py` — history line asking for hunks on refusal; pass endpoint quirk into the prompt
- `scripts/endpoints.yaml` — set `edit_format: whole` only for endpoints that cannot emit hunks
- `tests/test_apply_executor_diff.py`, `tests/test_orchestrate*.py`
- `CHANGELOG.md`, `anchor/cli.md` / `docs/docs/tooling/plan-verbs.md`

## Progress
- [ ] Step 1: Measure token cost and failure modes of whole-file fences vs hunks on logged runs
- [ ] Step 2: `edit_format` endpoint quirk, default `diff`
- [ ] Step 3: EDIT_FORMAT asks for hunks only (whole-file fences only for new files) when quirk is `diff`
- [ ] Step 4: Whole-file fence over an existing file → retry line asking for hunks (no write)
- [ ] Step 5: Tests + CHANGELOG + docs
- [ ] Done when holds

## Goal
The CLI asks the model for unified-diff hunks (applied with git) instead of complete rewritten files, so output tokens scale with the change rather than the file and a model can no longer clobber a large file by re-emitting it from memory.

## Context read
- `EDIT_FORMAT` today offers a unified diff **or** a whole-file fence ("preferred if you cannot emit @@ hunks"), so weaker models default to whole files; `catastrophic_replace_reason()` (50% byte floor, 40-line floor, first-heading check) exists because of real data-loss incidents with whole-file fences.
- The orchestrate retry loop already turns `ApplyError` into an `APPLY:` history line, and an empty tree change into `NOOP:`.
- Model quirks live in `anchor_client.py` / the endpoint registry, never in callers (repo convention).

## Constraints
- Depends on the git-apply plan landing first: asking for hunks only pays off when the applier is robust to model-written `@@` headers.
- Default is hunks. Some small models cannot produce valid hunks; they keep `edit_format: whole` via the registry quirk — opt-out per endpoint, never a global fallback that silently re-enables whole files.
- Whole-file fences stay valid for **new** files in both modes.
- Do not weaken `catastrophic_replace_reason()`; in `diff` mode a whole-file fence over an existing file is refused outright with a message asking for hunks (not written), and counts as one failed attempt like any `APPLY:`.
- The prompt must still include the FILES block bodies (current on-disk text) so hunk context can match; keep hunks small (a few lines of context) in the instructions.
- Tests stub endpoints; no live model calls.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | From logged runs, tabulate output tokens and apply failures for fence vs diff replies; write numbers in `## Review notes` | notes only | Table in the plan | mid |
| 2 | Add `edit_format` quirk (`diff` default, `whole` opt-out) and thread it to the prompt builder | `scripts/anchor_client.py`, `scripts/orchestrate.py` | Unit: quirk parsed; default `diff` | mid |
| 3 | Split `EDIT_FORMAT` into diff-only and whole-file variants; diff-only variant forbids fences for existing paths | `scripts/apply_executor_diff.py` | Unit: prompt text per mode | mid |
| 4 | In `diff` mode, refuse a fence over an existing file with a hunks-please retry message | `scripts/apply_executor_diff.py`, `scripts/orchestrate.py` | Stub executor: fence over existing file → no write + `APPLY:` asking for hunks; then a diff reply applies | mid |
| 5 | Tests, CHANGELOG, docs mirror | `tests/`, `CHANGELOG.md`, `docs/docs/tooling/plan-verbs.md` | `pytest -q` green; `check_docs_sync.py` exit 0 | small |

## Risks
- Small models with weak hunk discipline burn attempts; the `edit_format: whole` opt-out and Step 1's data decide which endpoints need it.
- Large new files are still whole-file fences by necessity; that path keeps its guards.
- A model that emits a diff against stale context (it ignored the FILES block) fails at `git apply`; the retry message carrying git's error is the mitigation.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Step 1 data shows hunks fail more often than fences on the primary executors → stop, return to planner

## Done when
- Default executor prompt asks for unified-diff hunks; whole-file fences are accepted only for new files unless the endpoint sets `edit_format: whole`.
- A whole-file fence over an existing file in `diff` mode is refused with a hunks request and writes nothing.
- Tests, CHANGELOG, and docs describe the shipped behavior.
