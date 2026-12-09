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

## Measured timeouts
| Date (UTC) | Endpoint / model | Request | Result |
|---|---|---|---|
| 2026-12-06 | `nemotron-build` / `nvidia/nemotron-3.5-super-vl-120b-a12b`, thinking on, not streamed | Consumer `roof-target-generator` step 1 (write a ~600-line Python file); operator config `min_completion_tokens: 32768`, `max_context: 131072` | `Read timed out. (read timeout=600)` from `integrate.api.nvidia.com` on attempt 1; the run fell back to `nvidia-build` |

Same endpoint and step with the default 8,192-token cap (earlier run, same day): two empty replies, `finish_reason='length'` (see `executor-reply-cap-8192-truncates`). So on this endpoint a small reply budget gives empty answers and a large one times out without streaming. Prompt size was not logged (step 1 of this plan), so size cannot yet be ruled in or out. This supports doing step 6 (streaming) early.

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

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: scripts/anchor_client.py
    symbol: Endpoint.chat
    action: modify
    why: "log size, duration and outcome of every call; refuse or shrink an over-limit request before sending; stream when the endpoint asks"
    steps: [1, 4, 6]
  - id: C2
    path: scripts/anchor_client.py
    symbol: _post_with_retry
    action: modify
    why: "pass stream=True through for streamed requests"
    steps: [6]
  - id: C3
    path: scripts/anchor_client.py
    symbol: Fleet._nvidia_build_fallback
    action: modify
    why: "declare max_context and streaming for the built-in nvidia-build endpoint"
    steps: [3, 6]
  - id: C4
    path: scripts/anchor_client.py
    action: modify
    why: "new request-limit helper: the declared max_context, else a conservative default for remote endpoints"
    steps: [3]
  - id: C5
    path: scripts/orchestrate.py
    symbol: check_budget
    action: modify
    why: "check against a non-null limit and reserve the completion"
    steps: [3, 4]
  - id: C6
    path: scripts/orchestrate.py
    symbol: budget_pressure
    action: modify
    why: "use the same limit as check_budget instead of returning None"
    steps: [3, 4]
  - id: C7
    path: scripts/orchestrate.py
    symbol: execute_task
    action: modify
    why: "trim retry history, then context files, then plan text before refusing; record call stats in the transcript"
    steps: [1, 4, 5]
  - id: C8
    path: scripts/orchestrate.py
    symbol: archive_transcript
    action: modify
    why: "write prompt size, elapsed time and outcome into each attempt's header"
    steps: [1]
  - id: C9
    path: scripts/orchestrate.py
    symbol: fit_files_block_to_budget
    action: modify
    why: "reserve the completion when fitting the files block"
    steps: [4]
  - id: C10
    path: scripts/anchor_cli.py
    symbol: delegate
    action: modify
    why: "report an over-limit critic or planner request as failed-budget, not a model failure"
    steps: [4]
  - id: C11
    path: tests/conftest.py
    action: modify
    why: "keep the request log out of the repo during tests"
    steps: [1]
  - id: C12
    path: tests/test_remote_context_firewall.py
    action: add
    why: "tests for logging, default limit, hard gate, trim order, condensed plan and streaming"
    steps: [1, 3, 4, 5, 6]
  - id: C13
    path: CHANGELOG.md
    action: modify
    why: "record the firewall"
    steps: [7]
```

## Progress
- [x] Step 1: per-call log (`var/fleet-metrics/requests.jsonl`) and transcript headers carry prompt chars, estimated tokens, endpoint, elapsed, outcome — `tests/test_remote_context_firewall.py`
- [ ] Step 2: measure — **not done.** Consumer transcripts never recorded prompt size, and replaying them means paid requests to `integrate.api.nvidia.com`; no replay was run. Step 1's log now records size vs outcome on every call, so the table above can be filled from real runs.
- [x] Step 3: remote endpoints without `max_context` get 32,768 tokens (conservative, no model card checked); `nvidia-build` declares it
- [x] Step 4: hard gate in `Endpoint.chat` over prompt + reply; `anchor work` trims retry history → context files → plan outside the step; failed-budget is distinct
- [x] Step 5: plan over 24,000 chars (or over the limit) sent as header, headings, Goal and the step's row
- [x] Step 6: `stream: true` quirk; `nvidia-build` streams. Done on the 2026-12-06 measured timeout above (large reply budget, not streamed), not on a step 2 replay
- [x] Step 7: CHANGELOG, blog post, docs (`scripts.md`, `cli.md`/`plan-verbs.md`, `ANCHOR.md`)
- [x] Done when holds (pytest 2071 passed; `Endpoint.chat` is the only chat sender)

## Handoff
handed to /review 2026-12-06
handed to /review 2026-12-07 (after Needs Work fixes)
handed to /review 2026-12-07 (round-2 fixes e86431c)

## Review notes
/review 2026-12-06 — **Needs Work** (fresh-context critic: REVISE; branch `feature/remote-context-firewall` @ `1994916`, not merged). Fix on the same branch:
- [x] **M1 (major):** context-file trims are never logged. `assemble_executor_prompt`'s `fitted_files()` drops files via `fit_files_block_to_budget` without adding to `trimmed`, so the `[budget] trimmed …` stderr line and the transcript `trimmed:` note miss the second rung of the trim order. Have `fit_files_block_to_budget` report the files it dropped and add `context files: a, b` to `trimmed`. The blog post (`docs/blog/2026-12-06-remote-request-limit.md`, "names what was trimmed") and the CHANGELOG ("any trims") must be true afterwards.
- [x] **m1:** `CHARS_PER_TOKEN = 4` is commented "runs deliberately high" — it under-estimates code/JSON (~3–3.5 chars/token), so a declared real `max_context` can still be exceeded server-side. Fix the comment, or estimate with 3 chars/token.
- [x] **m2:** the empty-reply retry in `Endpoint.chat` can resend an identical request once the reply was cut to the room left, and the cut can go below `min_completion_tokens`. Skip the retry when `bump` would be cut back to the current `max_tokens`; decide whether a cut below the floor should refuse instead.
- [x] **m3:** one log line per `chat()`, not per HTTP call (think-400 re-POST and `_post_with_retry` retries share a record); a 200 with a malformed body (`body["choices"][0]` KeyError) is never logged.
- [x] **m4:** an unsent (`RequestOverBudget`) request still counts against the step's chats (`chats[ep.name]` incremented before `chat()`).
- [x] **m5:** at the 32,768 default with an 8,192 reserve the handoff directive (80%) can never fire on undeclared remote endpoints; `condense_plan` keeps `### Step N` headings but drops their bodies (2 plans use that shape).
- [x] Nits (optional, partly): request `stream_options.include_usage`; surface an SSE `data: {"error": …}` chunk instead of ending `empty`; close the first response after a think-400 on a stream; the stream deadline is only checked when a line arrives.
- Step 2 (measurement) stays open as a follow-up; it does not block Done when.
- Fixed on `feature/remote-context-firewall` @ `cca4a4b` (2026-12-06): file trims named in `trimmed`; 3 chars/token; reply cut below `min_completion_tokens` refused and identical empty-retry skipped; per-HTTP-attempt statuses in the log, malformed body logged as `error`; unsent request no longer uses an attempt; handoff pressure measured against the prompt's room; `### Step N` bodies kept; SSE error chunk raised; first response closed after a think-400. **Not done:** `stream_options.include_usage` (servers may reject the field) and a deadline check between reads (bounded by the per-read timeout instead). Full gate green: 2081 passed.

/review 2026-12-07 (round 2) — **Needs Work** (fresh-context critic: REVISE; M1 and m1–m5 confirmed fixed; branch @ `cca4a4b`, not merged). Fix on the same branch:
- [x] **R2-1 (major):** `scripts/orchestrate.py` critic handler (~`:2554`) and planner handler (~`:2353`) catch only `(RequestException, EmptyAssistantText)`; `RequestOverBudget` (a `RuntimeError`) escapes as a traceback — after all executor work for the critic, so the run JSON is never written. Add it to both except tuples, and test that a run whose critic hits `RequestOverBudget` still writes its report (and the planner exits cleanly). Then the CHANGELOG's "critic, planner … `failed-budget`" claim is true for `anchor work` too.
- [x] **R2-2 (minor):** `Endpoint.chat` refuses every request when `min_completion_tokens` ≥ the request limit (e.g. `min_completion_tokens: 32768` and no `max_context` → the 32,768 default), with a message that doesn't name the cause. Name the misconfiguration in the error (or clamp the floor) and add one docs line.
- [x] **R2-3 (minor):** `docs/docs/tooling/scripts.md` (~`:215`) still says the budget notice fires at `HANDOFF_THRESHOLD` (80%) of `max_context`; it is now 80% of the prompt's room (limit minus the reply reserve), with the default limit when none is declared.
- [ ] Nits (optional, not done in round-2 fixes `e86431c`): close a streamed response before a 5xx retry in `_post_with_retry`; `prompt_tuner.py` still estimates at 4 chars/token.
