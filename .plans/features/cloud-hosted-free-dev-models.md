# Plan: Investigate free cloud-hosted models for Anchor (Gemini first)

- **Value:** high
- **Priority:** P1
- **Slug:** cloud-hosted-free-dev-models
- **Preferred models:** reasoner
- **Assignee:** ai
- **Depends on:** none
- **Release:** platform-expansion
- **Soft coord:** `gemini-endpoint-support` (blocked/, deferred past the pending release:
  it owns the *live* check of Gemini ids, compat URL and `reasoning_effort` with the
  operator's key; this plan owns only the docs-sourced free-tier/ToS/ranking),
  `vendor-free-model-auto-check` (refreshes vendors already keyed; this plan adds
  *new* hosts), `chatgpt-and-open-models-support` (ChatGPT/OpenAI product
  bar, not this free-cloud sweep), `model-catalog-research` (Model vs
  Endpoint records), NVIDIA Build already in `scripts/endpoints.yaml` /
  `platforms/nvidia-build/`

## Refresh 2026-12-01
- **Gemini is deferred for the release but wanted soon**, and already has an implementation
  plan (`gemini-endpoint-support`). To avoid a second Gemini plan: Step 2 stays a
  **docs-sourced research row** (quota, ToS, ranking vs NVIDIA Build, with dated
  citations) and must not live-verify ids or the compat URL. Step 4 must **not** write a
  Gemini follow-on draft; a Gemini top rank is recorded as "implement via
  `gemini-endpoint-support`".
- Table columns align with `model-catalog-research`'s Model/Endpoint fields once its
  `## Schema` exists; do not wait for it.

## Likely touch points
- `scripts/endpoints.yaml` — OpenAI-compatible fleet only
- `scripts/anchor_client.py` — `API_KEY_ENV`, `load_dotenv`, `Fleet`
- `~/.config/anchor/endpoints.local.yaml` — operator overlay (nicks)
- `platforms/nvidia-build/` — existing hosted-cloud pattern to copy or contrast
- this plan body: research table (no public docs until a follow-on ships)

## Progress
- [ ] Step 1: Bar for “dev-friendly free cloud”
- [ ] Step 2: Gemini AI Studio / Gemini API (compat URL, keys, quota, critic fit)
- [ ] Step 3: Other free hosts (Groq, OpenRouter free, Cerebras, GitHub Models, …)
- [ ] Step 4: Rank vs NVIDIA Build + LAN; write follow-on drafts
- [ ] Done when holds

## Goal
A ranked, sourced shortlist of **dev-friendly, cloud-hosted, free-or-trial**
models Anchor could use as OpenAI-compatible fleet endpoints — **Gemini
first** — so a follow-on can add overlay nicks / `API_KEY_ENV` without
guessing quota, auth, or compatibility.

## Context read
- Fleet contract: every endpoint is OpenAI-compatible
  `/v1/chat/completions` (`scripts/endpoints.yaml` header,
  `scripts/anchor_client.py`). Quirks live in `anchor_client.py`, never
  callers. Secrets: `API_KEY_ENV` is `ANCHOR_API_KEY`, `NVIDIA_API_KEY`,
  `NGC_API_KEY` only today.
- Hosted NVIDIA Build is already the cloud fallback (`nemotron-build` /
  Lightning 30B). Recent dual-critic logs: 401 without `.env` in a
  worktree (fixed: primary checkout `.env`); 429 is quota; critic quality
  is prompt-follower, not a second Grok.
- `chatgpt-and-open-models-support` (draft, P2) is ChatGPT product +
  popular **open/local** models — not Gemini/Groq free tiers.
- `model-catalog-research` (draft, P1) is catalog shape; this plan does
  not change public schema.

## Constraints
- **Research + follow-on drafts only.** Do not add Gemini (or any new
  host) to `endpoints.yaml` / public docs in this plan. Confirm-before-write
  if a later step wants a `## Decision` in this file.
- Hard filter: OpenAI-compatible chat completions (or a documented
  thin adapter we would have to own — flag as extra cost, do not invent
  it here).
- “Free” means a published no-cost or no-credit-card **developer**
  quota (AI Studio, Groq free, OpenRouter `:free`, GitHub Models, etc.),
  not stolen keys and not “free for 14 days then surprise bill.”
- Do not recommend hosts that forbid agentic/coding use in ToS if that
  is explicit.
- Docs describe shipped state; this investigation stays in `.plans/`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write the bar in this plan: OpenAI-compat URL, key env, signup (card?), RPM/TPM, context, tool/function calling, coding/critic usefulness vs Lightning 30B, ToS. | this plan | bar bullets exist | reasoner |
| 2 | **Gemini:** AI Studio vs Vertex; OpenAI-compat base URL if any; model ids (Flash / Flash-Lite / Pro); free-tier RPM; whether `_critic` / `work_once --run` can talk to it with only overlay + `GEMINI_API_KEY` (or `GOOGLE_API_KEY`). Cite Google docs. | this plan | Gemini row complete with sources | reasoner |
| 3 | Same table for other **dev-friendly** free clouds: Groq, OpenRouter free, Cerebras, Mistral AI Studio, GitHub Models, Hugging Face router, Cloudflare Workers AI, Together/Fireworks trial if still free. Drop anything that is paid-only or not OpenAI-compat. | this plan | ≥4 extra rows or explicit “skip, reason” | reasoner |
| 4 | Rank: critic vs executor vs planner. Note NVIDIA Build overlap. Write **follow-on** `.plans/drafts/` (do not promote) for the top 1–2 **non-Gemini** hosts: overlay nick + `API_KEY_ENV` + quirks. Do not implement. | `drafts/` follow-ons | ranked table + 1–2 draft paths | reasoner |

## Risks
- Free-tier quotas and model ids churn weekly; date every source.
- Google’s OpenAI-compat surface may be preview-only or region-locked.
- OpenRouter `:free` rows disappear; treat as a **router**, not a model.

## Done when
- This plan contains a dated table: host, model id, compat base URL, key
  name, free-tier limits, coding/critic fit, ToS note — Gemini filled
  first, then at least four other hosts or documented skips.
- Ranked recommendation: which (if any) to wire next besides NVIDIA Build.
- Follow-on implementation drafts exist under `drafts/` for the top pick(s);
  this plan does not change `endpoints.yaml` or public docs.
