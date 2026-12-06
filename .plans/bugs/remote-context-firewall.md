# Plan: Local context firewall: no request to a remote model exceeds a known size

- **Priority:** P1
- **Slug:** remote-context-firewall
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `nvidia-timeout-durations-if-warranted` (timeout values), `plan-scoped-dynamic-context` and `executor-cli-context-requests` (what context to send)

## Goal
Every chat request Anchor sends to a remote endpoint fits a hard, per-endpoint size limit enforced locally before sending, and every request logs its size and duration, so oversized prompts are trimmed or refused instead of timing out.

## Context read
Operator, 2026-12-03: NVIDIA-hosted Nemotron models "have a habit of timing out, possibly due to overloaded context"; asked for a local context firewall.

Code at `793b5f7`:
- `scripts/orchestrate.py: check_budget()` and `budget_pressure()` are advisory when the endpoint has no `max_context`; `fit_files_block_to_budget()` then trims nothing.
- `scripts/anchor_client.py: _nvidia_build_fallback()` builds endpoint `nvidia-build` (default model `nvidia/nemotron-3.5-lightning-30b-a3b`) with quirks `think_toggle` and `temperature` only: no `max_context`, no `timeout`. So the endpoint used for this run has no size limit at all.
- `TOUCHES_READ_CHARS = 2_000_000`: whole files are read, then excerpted. Edited files are excerpted to `TOUCHES_EXCERPT_CHARS` (8,000), context files capped at 24,000 each, but the number of context files, the full plan text (sent as "PLAN (context only)" with every task) and retry history are not bounded.
- `Endpoint.chat` defaults to a 600 s timeout and does not stream; transcripts record no prompt size or elapsed time, so a timeout cannot be tied to prompt size after the fact.

Run evidence (consumer project, `roof-target-generator`, 2026-12-03): no timeout in this run; failures were explore-only replies and bad code (see `work-step-verify-by-never-run`). The timeout habit is the operator's observation, not yet measured.

External reports (unverified, forum anecdotes): hosted `integrate.api.nvidia.com` Nemotron and other models return READ TIMEOUT / 504 under load, and long non-streamed generations can sit silent for ~300 s before the stream closes. NVIDIA's NIM docs advise sizing client timeouts to expected generation time.

## Constraints
- Enforcement is local and fail-closed: an over-limit request is trimmed by rule, or not sent, with a distinct status (e.g. `failed-budget`) that is never counted as a model failure or a timeout.
- Endpoints without a declared `max_context` get a conservative default limit, not "unlimited". The built-in `nvidia-build` and `nemotron-build` endpoints declare theirs explicitly; take the number from the model card at implementation time and cite it, or use the conservative default and say so.
- Trim order is deterministic and logged: retry history, then context files, then plan text outside the task's step, never the task itself.
- Do not raise the 600 s timeout as the fix.

## Likely touch points
- `scripts/orchestrate.py: check_budget(), budget_pressure(), fit_files_block_to_budget()`, prompt assembly in `execute_task()`
- `scripts/anchor_client.py: _nvidia_build_fallback(), Endpoint.chat()`
- `scripts/anchor_cli.py: delegate()` (critic and planner requests)
- `scripts/endpoints.yaml` — `max_context` and `timeout` for NVIDIA rows

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Log prompt chars, estimated tokens, endpoint, elapsed, outcome (ok / timeout / HTTP code) for every chat call, in the task transcript and the fleet ledger | `anchor_client.py`, `orchestrate.py` | a test call writes all fields | mid |
| 2 | Measure: replay recent consumer transcripts' prompt sizes against `nvidia-build`; record size vs timeout in this plan | none | table in this plan | mid |
| 3 | Default `max_context` for endpoints that declare none; explicit values for the NVIDIA built-ins | `anchor_client.py`, `endpoints.yaml` | test: undeclared endpoint still gets a limit | mid |
| 4 | Make the budget a hard gate covering the whole request (system, plan, task, files, history, completion), with the trim order above | `orchestrate.py`, `anchor_cli.py` | test: oversize prompt is trimmed or refused, never sent | reasoner |
| 5 | Send only the current step's rows plus the plan headings, not the full plan, when over a threshold | `orchestrate.py` | test on a long plan | reasoner |
| 6 | If step 2 links timeouts to long generation rather than size, stream responses for hosted endpoints | `anchor_client.py` | test with a stub stream | mid |
| 7 | CHANGELOG | `CHANGELOG.md` | entry present | small |

## Risks
- Trimming hides context the step needed → the executor answers explore-only; step 1 logging shows what was trimmed.

## Done when
- No code path sends a remote request without a size check against a non-null limit.
- Each request's size and duration are in the transcript.
- `pytest` passes.
