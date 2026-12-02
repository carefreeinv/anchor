# Plan: Support Google Gemini (gemini-4-neon) as a CLI endpoint

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work.
     Human promotes to features/ when scoped for implementation. -->

- **Value:** high
- **Priority:** P1
- **Slug:** gemini-endpoint-support
- **Preferred models:** mid, reasoner
- **Assignee:** ai
- **Depends on:** none

## Likely touch points
- `scripts/anchor_client.py: request_api_key(), API_KEY_ENV, Endpoint.chat(), endpoint_from_mapping(), Fleet.lookup()` — the one global key and the Authorization header
- `scripts/nvidia_build_probe.py` — the pattern to mirror (`BUILD_BASE_URL`, `probe_build()`, `choose_build_model()`, `ANCHOR_BUILD_MODEL`)
- `scripts/gemini_probe.py` (new) and `tests/test_gemini_probe.py` (new)
- `scripts/endpoints.yaml` — header comment for the new registry key
- `tests/test_anchor_client.py` — header and lookup tests
- `anchor/model-fitness.md` and `docs/docs/model-fitness.md` — the Gemini row currently says "2.5-class"
- `CHANGELOG.md`

## Progress
- [ ] Step 1: Check gemini-4-neon and the compat API against Google's live catalog
- [ ] Step 2: Give each endpoint its own API key variable
- [ ] Step 3: Add the Gemini backend resolver (`gemini_probe.py`)
- [ ] Step 4: Make `gemini` a selectable hosted endpoint
- [ ] Step 5: Fitness row, docs and CHANGELOG
- [ ] Done when holds

## Goal
The `anchor` CLI can call Google's hosted Gemini models, starting with `gemini-4-neon`, using its own API key that is never mixed with the NVIDIA key.

## Context read
- `scripts/anchor_client.py`: **one global key for every endpoint.** `API_KEY_ENV = ("ANCHOR_API_KEY", "NVIDIA_API_KEY", "NGC_API_KEY")` and `Endpoint.chat()` always sends `request_api_key()` as `Authorization: Bearer …`. Pointing an endpoint at Google today would send the NVIDIA key to Google. Per-endpoint keys come first (Step 2).
- `Fleet.pick()` falls back only to NVIDIA Build (`_nvidia_build_fallback()`); `Endpoint.chat()` already sends `reasoning_effort` from the `reasoning_effort` quirk or the endpoint's `effort` field.
- `scripts/nvidia_build_probe.py` is the template for a hosted backend: base URL constant, key lookup, live model list, `ANCHOR_BUILD_MODEL` override that is ignored when not in the live catalog.
- `anchor_client.load_dotenv()` loads every key of `.env`, so a `GEMINI_API_KEY` there needs no new loader.
- `config.sh` (repo root) already accepts `gemini` and `gemini:<model>` as model-priority tokens, but nothing in the CLI can call Gemini. `anchor/model-fitness.md` has one Gemini row, "Gemini (2.5-class)".
- Operator named the model `gemini-4-neon`. It appears nowhere in this repo and I could not confirm it from here, so Step 1 checks it against the live model list before anything else relies on it. Treat the id, the compat base URL (`https://generativelanguage.googleapis.com/v1beta/openai/`) and `reasoning_effort` support as **(unverified)** until Step 1 records them.
- Inventoried `.plans/**`: no open plan covers a Gemini endpoint. Soft overlap only: `chatgpt-and-open-models-support`, `cloud-hosted-free-dev-models`, `vendor-free-model-auto-check`.

## Dependencies (how to fill)
Inventory done; nothing must land first. `model-priority-by-effort-level` is a sibling: it lets operators order models such as `gemini:gemini-4-neon`, and its resolver finds the endpoint this plan adds.

## Constraints
- Never print, log or commit a key. Tests use a fake key string and assert it is absent from all output.
- The NVIDIA key must never be sent to Google and the Gemini key must never be sent to NVIDIA or a LAN endpoint. Endpoints without their own key variable keep today's global order, unchanged.
- Gemini is **not** an automatic fallback when LAN and NVIDIA Build are unreachable. It is used only when named (`--endpoint gemini`, or the operator's saved preference). Silent cloud egress of plan text is a decision for the operator.
- Do not weaken `anchor_client`'s refusal of silent empty replies.
- Quirks belong in `anchor_client.py` / the registry, never in callers.
- Docs describe shipped behavior only; do not cite `.plans/`.

## Conventions
Python 3.10+, OpenAI-compatible endpoints only, pytest. New backend modules mirror `nvidia_build_probe.py` (module-level constants, a probe function that takes an injectable HTTP getter for tests).

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | With the operator's `GEMINI_API_KEY` in the environment (ask for it if absent; never print it): GET `{base}/models` and confirm `gemini-4-neon` is listed and which exact id form is used; send one minimal chat completion; record in Progress whether `reasoning_effort` low/medium/high/xhigh is accepted, whether an empty reply occurs, and the context limit. If the id or the compat URL is wrong, stop and report | none (notes in this plan's Progress) | Progress holds the observed ids and accepted efforts, and no key | mid |
| 2 | Add an optional per-endpoint `api_key_env` (registry row key, read by `endpoint_from_mapping`): when set, `Endpoint.chat()` sends only that variable's value and sends no key if it is unset; when absent, behavior is unchanged | scripts/anchor_client.py, scripts/endpoints.yaml, tests/test_anchor_client.py | `python3 -m pytest -q tests/test_anchor_client.py` — a test with a Gemini row and an NVIDIA row shows each header carries only its own key and the Gemini row sends none when its variable is unset | reasoner |
| 3 | Add `scripts/gemini_probe.py` modeled on `nvidia_build_probe.py`: base URL constant, key from `GEMINI_API_KEY` or `GOOGLE_API_KEY`, live model list, `ANCHOR_GEMINI_MODEL` override (ignored when not in the live list, as `ANCHOR_BUILD_MODEL` is), default `gemini-4-neon` when listed, and a `--probe` that prints reachable/model/key source and never the key | scripts/gemini_probe.py, tests/test_gemini_probe.py | `python3 -m pytest -q tests/test_gemini_probe.py` (fake HTTP getter; asserts the key is absent from output) | mid |
| 4 | Make `gemini` a selectable hosted endpoint: `Fleet.lookup("gemini")` returns an `Endpoint` built from the probe (own `api_key_env`, effort mapped to what Step 1 showed Google accepts, any needed quirk) when a key is present and the registry has no row of that name; `pick()` does not fall back to it | scripts/anchor_client.py, tests/test_anchor_client.py | `python3 -m pytest -q` — tests: lookup returns the endpoint with a key, raises without one, `pick()` still raises when LAN and Build are down, and an `anchor review --delegate gemini` style call sends the Gemini header | mid |
| 5 | Update the Gemini row in the fitness table from Step 1's observations (mark anything not observed `(unverified)`), mirror it in docs, add the `GEMINI_API_KEY` / `ANCHOR_GEMINI_MODEL` / `api_key_env` usage to the right docs page, and add the CHANGELOG entry | anchor/model-fitness.md, docs/docs/model-fitness.md, CHANGELOG.md | `cd docs && npm run build`; `python3 -m pytest -q` (docs-mirror tests) | mid |

## Risks
- **`gemini-4-neon` may not exist, or may be named differently** → Step 1 is first and stops the plan if the live list disagrees; the id lives in one constant.
- **Credential leakage between providers** → Step 2 lands before any Gemini code and has a two-endpoint header test.
- **Google's compat layer differs from OpenAI** (effort values, empty replies, model id prefix) → Step 1 records the real behavior; Step 4 maps to it instead of assuming.
- **No key available to the executor** → Step 1 needs the operator's key; without it, park in `blocked/` rather than writing unverified code.
- **Cost and data egress** → Gemini is never an automatic fallback (Constraints).

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Step 1 contradicts the model id or base URL → stop and ask the operator
- Step 2 touches key handling beyond a per-endpoint variable → reasoner / human review
- Step looks overqualified for its assigned tier → downgrade to a smaller model

## Done when
- `python3 -m pytest -q` is green, including the new two-endpoint key-isolation test.
- With `GEMINI_API_KEY` set, `python3 scripts/gemini_probe.py --probe` reports reachable, the chosen model, and the key source without printing the key.
- `Fleet().lookup("gemini")` returns a working endpoint and a one-line critic call through it returns a verdict (recorded in Progress).
- The NVIDIA key is provably not sent to the Gemini endpoint (test).
- `cd docs && npm run build` succeeds, and the fitness row matches the observed model with unobserved facts marked `(unverified)`.

## Deferred (2026-12-01)
Operator deferred Gemini past the pending release and wants it soon after. Stays in
`blocked/` until the key exists. `cloud-hosted-free-dev-models` covers the docs-sourced
quota/ToS/ranking of Gemini and does **not** verify ids or the compat URL live — this
plan's Step 1 owns that.

## Blocked
Blocked 2026-11-25: Step 1 needs the operator's GEMINI_API_KEY (or GOOGLE_API_KEY), and none is in the environment or the gitignored .env. Unblock: add the key to .env (never paste it into chat), then move this plan back to features/ and run /work gemini-endpoint-support. Nothing was implemented.
