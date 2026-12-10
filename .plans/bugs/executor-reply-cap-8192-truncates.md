# Plan: Executor replies are capped at 8,192 tokens, and a cut-off reply is reported as a format error

- **Priority:** P1
- **Slug:** executor-reply-cap-8192-truncates
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `remote-context-firewall` (prompt plus reply must fit `max_context`)

## Goal
An executor reply has room to finish the step it was given, and when a reply is cut off by the token limit the CLI says so and retries with room, instead of calling it a format error.

## Context read
Consumer run, 2026-12-06, `anchor work roof-target-generator --endpoint nemotron-build --fresh-steps`, Anchor `main` at `944eb93`:
- `scripts/orchestrate.py: execute_task()` calls `ep.chat(..., max_tokens=8192)` for every executor step. The critic and planner calls are also 8192.
- `nemotron-build` (`nvidia/nemotron-3.5-super-vl-120b-a12b`, thinking on): two empty replies, `finish_reason='length'`; the reasoning used the whole budget. The executor logged "empty reply, not retrying blindly".
- Fallback `nvidia-build`: two replies that stop at the end of a ~600-line Python file, before the required `## Result` footer. History records `FORMAT: output missing one or more required footer sections`; step 1 escalated and later steps never ran.
- Earlier runs on the same plan show similar FORMAT and explore-only failures on whole-file steps; some were probably the same cut-off.
- `Endpoint.chat` already supports `min_completion_tokens` (floor) and `max_context` (ceiling) quirks; neither the built-in `nvidia-build` nor the operator's `nemotron-build` row set them. The operator has since set `min_completion_tokens: 32768` and `max_context: 131072` on `nemotron-build` locally as a workaround.

## Constraints
- Detect truncation from `finish_reason == "length"` (or the provider's equivalent) and report it as its own status, never as FORMAT.
- On truncation, retry once with a larger budget within `max_context`, or ask for a diff rather than a whole file; do not resend the same request.
- Thinking-on calls reserve room for the answer, not just the reasoning.
- Built-in NVIDIA endpoints get sensible defaults; cite where any number comes from.

## Likely touch points
- `scripts/orchestrate.py: execute_task()` (executor call), the critic and planner calls
- `scripts/anchor_client.py: Endpoint.chat(), _nvidia_build_fallback()`
- `scripts/endpoints.yaml`

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Failing tests: stub endpoint returns `finish_reason='length'` with partial text, and with empty content | `tests/` | tests fail: status is FORMAT / empty | mid |
| 2 | Return finish reason from `chat`; add a `truncated` status | `anchor_client.py`, `orchestrate.py` | step 1 tests pass | mid |
| 3 | Size the executor budget per endpoint (quirks, then a default well above 8192 for thinking models); one retry with more room on truncation | `orchestrate.py`, `anchor_client.py` | test: retry uses a larger `max_tokens` | mid |
| 4 | Defaults for `nvidia-build` and the `nemotron-build` row | `anchor_client.py`, `endpoints.yaml` | quirks present | small |
| 5 | CHANGELOG | `CHANGELOG.md` | entry present | small |

## Done when
- A cut-off reply is reported as truncated, and retried with more room once.
- `pytest` passes.

## Progress
- [x] Step 1: tests — cut-off whole-file reply, cut-off twice, empty `finish_reason='length'`, `max_context` cap, `min_completion_tokens` floor.
- [x] Step 2: `Endpoint.last_finish_reason`; `failed-truncated` status (`TRUNCATED:` history, never FORMAT; cut-off replies never applied).
- [x] Step 3: `EXECUTOR_MAX_TOKENS = 16384`, raised by `min_completion_tokens`, capped by `max_context`; one retry per endpoint with twice the room and a request for unified diffs.
- [x] Step 4: built-in `nvidia-build` gets `min_completion_tokens: 16384` (cited in code). The `nemotron-build` row lives in the operator's `~/.config/anchor/endpoints.local.yaml`, not in this repo; the operator already set 32768 / 131072 there.
- [x] Step 5: CHANGELOG; ANCHOR.md + doctrine mirror.
- Committed `0ccdde7` on `feature/executor-reply-cap-8192-truncates`. Critic and planner calls inside orchestrate still ask for 8192 (the nvidia-build floor covers that endpoint).

## Handoff
handed to /review 2026-12-06

## Review notes
Needs Work — /review 2026-12-06 (fresh-context critic: REVISE; operator chose Needs Work).

- **Required:** when the first budget already equals the endpoint's `max_context` ceiling, `more_room(ep, n) == n` and the retry resends the identical request, breaking the Constraint "do not resend the same request". When there is no more room, fail the step as `failed-truncated` at once; add a test for an endpoint with `max_context: 16384`.
- Consider: `executor_max_tokens` / `more_room` cap at the whole `max_context`, not `max_context` minus prompt tokens (mirrors the existing clamp in `Endpoint.chat`), so a small-context local endpoint can be asked for no room for the prompt.
- Minor: truncation of an empty reply is detected by matching `'length'` in the `EmptyAssistantText` message; carry `finish_reason` on the exception (or set `last_finish_reason` before raising) instead.
- Nit: three blank lines before `git_head` in `scripts/orchestrate.py`.
