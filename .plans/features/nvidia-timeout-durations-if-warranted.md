# Plan: Raise NVIDIA-related timeouts only where evidence says they are too short

- **Value:** low
- **Priority:** P3
- **Slug:** nvidia-timeout-durations-if-warranted
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none
- **Release:** cli-follow-on
- **Soft coord:** `critic-pytest-timeout-is-not-revise` (TIMEOUT must not
  force REVISE; still in review-needed/bugs — complementary, not a hard
  dep), `critic-verification-run-touched-pytest` (landed: 60s pytest cap)

## Refresh 2026-12-01
Demoted to P3 / low value: it is a measurement, and most of it is already decided.
- `nvidia-chat-timeout` is completed: `Endpoint.chat` now reads a per-endpoint `timeout`
  quirk (default 600; `scripts/anchor_client.py`), so the HTTP-wait half is done and the
  "optional per-endpoint timeout quirk" touch point below is obsolete.
- `critic-pytest-timeout-is-not-revise` is completed (verdict half). What remains is the
  one duration question: `CRITIC_PYTEST_TIMEOUT = 60.0` at `scripts/anchor_ops.py:1265`
  (and `critic_docs_sync` 30s). Steps 1–2 are the whole plan; Step 3 runs only if the
  measurement says 60s is too short. Expect this to close as "left 60s; evidence ...".

## Likely touch points
- `scripts/anchor_client.py` — `Endpoint.chat` `timeout=600`, `_post_with_retry`, `HEALTH_TIMEOUT_S`
- `scripts/anchor_ops.py` — `CRITIC_PYTEST_TIMEOUT`, `critic_docs_sync` timeout
- `scripts/endpoints.yaml` — optional per-endpoint timeout quirk (only if chosen)
- `tests/test_anchor_cli.py` — critic pytest timeout tests

## Progress
- [ ] Step 1: Inventory every timeout on the NVIDIA critic/executor path
- [ ] Step 2: Decide raise / leave / not ours
- [ ] Step 3: Implement only the warranted caps
- [ ] Done when holds

## Goal
NVIDIA Build critic/executor calls stop failing (or false-REVISEing) on
**our** short caps when the model or scoped pytest would have finished —
without stretching HTTP waits that are already 600s, and without pretending
we can change NVIDIA’s edge idle timeout.

## Context read
- `Endpoint.chat(..., timeout: int = 600)` — 10 minutes already. Dual-critic
  NVIDIA **HTTP** failures this week were **401** (missing `.env`) and LAN
  connect timeout to `10.0.1.11`, not a 600s chat timeout.
- `CRITIC_PYTEST_TIMEOUT = 60.0` in `critic_pytest_touched`. Live
  `nemotron-build` critics REVISEd because pytest on `tests/test_anchor_cli.py`
  (~45–50s) plus transport files blew the **60s subprocess** cap. That is
  **our** critic package, not NVIDIA’s API.
- `critic_docs_sync` timeout 30s (separate).
- NVIDIA hosted gateway: forum reports ~60s **idle** drop on non-streaming
  `integrate.api.nvidia.com` (not a knob in this repo). Streaming already
  used in `anchor_client` for some paths — confirm before blaming our
  `timeout=`.
- `critic-pytest-timeout-is-not-revise`: last-slice should not REVISE on
  TIMEOUT; changelog rewrite still open. Raising the cap and not-REVISE
  on TIMEOUT can both be true.

## Constraints
- **Do not raise `chat()` 600s** unless a log shows a `ReadTimeout` /
  `timeout=600` on Build. Inventory first.
- Do not change NVIDIA’s servers. If the edge idle timeout is the cause,
  the fix is stream/keepalive or smaller critic chunks — document, don’t
  invent a 180s HTTP timeout as a cure.
- Keep scoped pytest (no full suite). A higher cap (e.g. 120s) is allowed
  if Step 1 shows 60s < typical `test_anchor_cli.py` + transport.
- Fail-closed on pytest **non-zero** stays.
- Docs after ship only.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Table in the plan (or Progress): knob, current value, who owns it, last failure mode (401 / LAN / pytest 60s / unused 600s). | this plan | table has `chat` 600, `CRITIC_PYTEST_TIMEOUT` 60, docs-sync 30, HEALTH 3, NVIDIA edge | mid |
| 2 | Decision: raise pytest cap iff measured `tests/test_anchor_cli.py` + `test_anchor_ops_transport.py` on this tree often exceeds 60s. Leave HTTP 600. Note edge idle as out of scope. | this plan | written decision | mid |
| 3 | If pytest cap is warranted: change `CRITIC_PYTEST_TIMEOUT`, unit that the constant is the new value, CHANGELOG. If not warranted: check Done when with “left 60s; evidence …” and no code change except maybe a comment. | `anchor_ops.py`, tests, CHANGELOG | pytest on instruct/timeout tests; no `timeout=600` change without a log | mid |

## Risks
- 120s pytest in every `anchor review` delegate call (Lightning wait). Cap
  still beats a full suite.
- Duplicate of timeout-is-not-revise if someone only wanted “don’t REVISE
  on TIMEOUT.” This plan is **duration**, that plan is **verdict**.

## Done when
- Inventory table exists and names each timeout.
- Either `CRITIC_PYTEST_TIMEOUT` is raised with a measured reason and
  tests/CHANGELOG, **or** the plan records why 60s stays.
- `Endpoint.chat` default remains 600 unless a real Build `ReadTimeout` was
  found.
- NVIDIA edge idle timeout is documented as not ours.
