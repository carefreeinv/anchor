# Plan: Bring the July-2026 model wave under Anchor rules

- **Value:** medium
- **Priority:** P2
- **Slug:** july-2026-model-wave-compliance
- **Preferred models:** reasoner, frontier
- **Depends on:** none
- **Release:** model-catalog-compliance
- **Revised:** 2026-08-17 — Gemini 3.x added to scope; slug keeps its original "july-2026" name.

## Refresh 2026-12-01
- Shares `model-fitness.md` rows with `open-models-language-stack-review` and `chatgpt-and-open-models-support`; rebase rather than overwrite. Also feeds `model-catalog-research` (Model records).

## Goal

Every model in the 2026-07/08 wave is fully covered by Anchor's directives, quirks handling, fitness table, and docs — so any of them dropped into a scaffolded project plays by this repo's rules (fit check, scope gate, external verification, routing economics) with no per-caller special-casing:

- **Claude 5 family** — Fable 5 / Mythos 5
- **GPT-5.6** — Sol / Terra / Luna (public 2026-07-09)
- **Grok 4.5** (public 2026-07-09) and **4.6** (public 2026-08-12)
- **Gemini 3.x** — the line that replaced the 2.5-class row this table still carries (verified 2026-08-17 against [the Gemini API changelog](https://ai.google.dev/gemini-api/docs/changelog)):
  - `gemini-3.1-pro-preview` — current flagship Pro, **still preview**; 1M context; $2/$12 per Mtok, $0.2 cached. "3.5 Pro coming soon" — do not plan around a GA Pro.
  - `gemini-3.7-flash` — **GA 2026-08-13**; the software-engineering/agentic pick of the family; introductory pricing through 2026-12-31.
  - `gemini-3.6-flash` (GA 2026-07-21) — token-efficient, cheaper; `gemini-3.5-flash-lite` (GA 2026-07-21) — high-volume automation; `gemini-3.5-flash` (GA 2026-05-19) — powers the `gemini-flash-latest` alias.
  - Gemini **2.0** Flash / Flash-Lite were **shut down 2026-06-01**.

## Context read

- `anchor/ANCHOR.md` (routing table, quirks convention, orchestrator pattern)
- `anchor/model-fitness.md` (reviewed 2026-07-08 — already lists the wave, vendor numbers `(unverified)`)
- `anchor/system-prompts/mythos-core.md` (rules 7 scope-gate, 11 fit-check)
- `anchor/templates/plan.md` (tier table names "GPT Terra")
- `platforms/chat/CHAT.md` §"ChatGPT / GPT-5.6 notes", `platforms/grok-build/GROK.md` §"Grok 4.5 notes", `platforms/claude-code/CLAUDE.md` (post-July-2026 economics comment)
- `scripts/anchor_client.py` (quirk keys: `system_role`, `think_toggle`, `strip_think`, `system_suffix`, `temperature*`, `sampling*`, `max_context`, and — **as of the Grok effort-tier work** — `reasoning_effort`, documented at the module docstring and applied at the payload build)
- `scripts/endpoints.yaml` (header documents quirk keys; local endpoints only)
- `scripts/scope_gate.py`, `scripts/orchestrate.py`, `scripts/anchor.py:575`, `mcp/model-fleet/server.py`
- Docs mirrors: `docs/docs/model-fitness.md`, `docs/docs/platforms/{chat,grok-build}.md`, `docs/docs/tooling/fleet-workers.md`
- **Gemini surfaces:** `anchor/model-fitness.md` "Gemini (2.5-class)" hosted row · `.claude/commands/config.md` and `platforms/chat/CHAT.md` both offer `gemini` as a **model-priority provider token** (there is no `--platform gemini`, and none is needed — `platforms/` is for harnesses, and Gemini is a routing target)
- **Vendor references (fetched 2026-08-17, re-verify before step 1):** [OpenAI-compatibility page](https://ai.google.dev/gemini-api/docs/openai) · [API changelog](https://ai.google.dev/gemini-api/docs/changelog)

**State found (2026-07-08 pass, re-checked 2026-08-17):** the wave landed in `model-fitness.md` and the chat/grok platform notes on 2026-07-08.

**Since then, step 1's original premise partly shipped without this plan:** the Grok effort-tier work already added `reasoning_effort: low|medium|high|xhigh` to `anchor_client.py` (docstring + payload build, with `xhigh` documented as 4.6-only) and `model-fitness.md` now carries Grok 4.6 and the effort-as-effective-tier section. The executor must **re-read the current client before editing** and treat step 1 as *extend and generalize*, not *add*.

Remaining gaps:

- The effort dial is **Grok-shaped**: its value set and coercion assume the Grok family. Gemini accepts `minimal|low|medium|high` (plus `none` on 2.5-class only) and rejects `xhigh`; a shared vendor-neutral key that forwards a Grok value to a Gemini endpoint 400s.
- No machine enforcement of the "scope and verification gates are mandatory" caveat for GPT-5.6's documented over-eagerness.
- Naming drift: "GPT Terra" in the plan-template tier table; "Gemini (2.5-class)" in the fitness table, which now names a **shut-down** generation (2.0 Flash off 2026-06-01, line is 3.x) and gives Gemini no profile detail beyond `multimodal`/`general-chat` — so `/config` can hand an operator `gemini` in a model-priority chain that routing has nothing concrete to say about.
- No fitness note on the Fable 5 / Mythos 5 relationship (same model, Mythos without dual-use safety measures, approved orgs only).

## Dependencies (how to fill)

Inventoried all lanes 2026-07-10. No hard dependencies — this is doctrine/quirks/docs wiring that lands on current `main`.

Soft overlaps (do **not** block; noted for the executor):

- `claimed-vs-actual-scoring` (features/) — builds the reliability *ledger* for models that claim unperformed work; this plan only adds the per-model *directive* and gate wiring. Complementary, not duplicated.
- `per-prompt-bidirectional-model-fit`, `preflight-blocking-triggers` (drafts/ — not executable) — generalize fit/preflight discipline; this plan stays model-specific.

## Constraints

- Model quirks go in `scripts/anchor_client.py` quirks handling and `scripts/endpoints.yaml` quirk keys — **never in callers** (repo convention).
- OpenAI-compatible endpoints only (`/v1/chat/completions`); no vendor-specific SDKs. Gemini qualifies **only** through its compat base URL `https://generativelanguage.googleapis.com/v1beta/openai/` — never the `genai` SDK, never `generateContent`.
- Google labels that compatibility layer **beta** ("still in beta while we extend feature support"). Treat any Gemini param support as provisional: verify against the vendor page in-step, and keep the client's behavior *omit-on-unknown* rather than guess-and-400.
- Gemini forbids sending `reasoning_effort` **together with** `thinking_level`/`thinking_budget`. Whatever this plan wires must make that mutual exclusion impossible to express in a registry entry, not merely discouraged in a comment.
- Docs pages mirror repo files — every doctrine/platform edit updates its `docs/docs/` mirror in the same change; `scripts/check_docs_sync.py` must stay green.
- Docs/CHANGELOG describe shipped state only; nothing in this plan is cited as roadmap.
- Keep `(unverified)` tags on vendor benchmark numbers until a local `benchmark.py` run replaces them (see Deferred).
- Python 3.10+.

## Conventions

Python (Protocols / narrow ABCs per PEP 544 where composition is needed); Markdown doctrine files follow existing section idioms (review-date lines, quirk-key header comments in `endpoints.yaml`). SOLID applies regardless.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Generalize the shipped effort dial off the Grok family.** Read the current `reasoning_effort` handling first. Add a per-endpoint `effort_values` (allowed set) + optional `effort_map` (Anchor value → vendor value) so one vendor-neutral key serves Grok (`low\|medium\|high\|xhigh`, xhigh 4.6-only) and Gemini (`minimal\|low\|medium\|high`; `none` 2.5-class only). Unknown-for-this-endpoint value → coerce down one documented step or omit, **never** forward blindly. Add `reasoning_effort_thinking` (thinking-mode default) on the same precedence: caller-explicit > endpoint quirk > omit | `scripts/anchor_client.py`, `scripts/endpoints.yaml` header | unit tests: Grok endpoint sent `xhigh` keeps it, Gemini endpoint sent `xhigh` coerces to `high` (not a 400 payload), Gemini `minimal` passes through, caller override wins, absent quirk sends nothing | reasoner |
| 2 | **Gemini transport quirks.** Add a commented `endpoints.yaml` example for a Gemini compat endpoint (base_url `.../v1beta/openai/`, model `gemini-3.7-flash`, `effort_values` set) and make the mutual exclusion structural: if an endpoint carries both `reasoning_effort` and a thinking-config passthrough, the client raises at registry-load time with a message naming both keys — it does not silently drop one. **Verify before coding** whether the raw-HTTP equivalent of the SDK's `extra_body={"google": {"thinking_config": …}}` is a top-level `google` object (the OpenAI SDK merges `extra_body` into the request body) — the client posts raw JSON via `requests`, so do not assume the SDK's shape survives | `scripts/anchor_client.py`, `scripts/endpoints.yaml` | unit test: conflicting registry entry fails loudly at load; a valid Gemini entry builds a payload whose thinking config is in the verified position | reasoner |
| 3 | Add an `over_eager: true` endpoint quirk: `orchestrate.py` treats `scope_gate.py` as a **mandatory** pre-verify step for flagged endpoints (fail-closed if the task spec has no `## Files in scope`), and `anchor_client.py` appends a standing `system_suffix`-style guardrail ("change nothing not named in the spec; report only performed work") the way Gemma's BLOCKED rule works | `scripts/anchor_client.py`, `scripts/orchestrate.py`, `scripts/endpoints.yaml` header | unit test: flagged endpoint + out-of-scope diff → task rejected before tests; unflagged endpoint unchanged | reasoner |
| 4 | Fitness-table corrections: add a Fable 5 / Mythos 5 relationship note (same model; Mythos lacks the dual-use safety measures, approved orgs only — routing treats them as one tier); mark GPT-5.6 Sol/Terra rows as `over_eager`-flagged per step 3; bump review date | `anchor/model-fitness.md` | grep for "Mythos 5" note and new review date; row caveats reference the enforced quirk, not manual vigilance | reasoner |
| 5 | **Replace the "Gemini (2.5-class)" row with the 3.x line.** Re-verify the lineup against the vendor changelog **on the day of execution** (this table's contents age fast — 2.0 was shut down mid-wave), then write rows carrying profiles, the effort value set from step 1, and honest caveats: `gemini-3.7-flash` (GA 2026-08-13) as the family's `coding-agent`/agentic pick; `gemini-3.6-flash` / `gemini-3.5-flash-lite` as the cheap execute + high-volume tiers; `gemini-3.1-pro-preview` as `critic`/`planner`-adjacent with **preview status stated in the row** (1M context; $2/$12 per Mtok `(unverified, vendor)`; no GA Pro — "3.5 Pro coming soon"). Keep every vendor number `(unverified)`. Note the beta compat layer as the operative quirk, and that reasoning cannot be disabled on 3.x | `anchor/model-fitness.md` | `grep -n 'gemini-3' anchor/model-fitness.md` shows the rows; `grep -n '2.5-class' anchor/model-fitness.md` returns nothing; every benchmark/price figure carries `(unverified` | reasoner |
| 6 | **Routing-token coherence for `gemini`:** `/config` and `platforms/chat/CHAT.md` already accept `gemini` in a model-priority chain — make that token resolve to something concrete. Confirm the provider list documents `gemini:<model>` with a current model id (not a bare `gemini` that means "whatever"), and that no doc implies a `--platform gemini` scaffold target exists (it does not; `platforms/` is for harnesses) | `.claude/commands/config.md`, `platforms/chat/CHAT.md`, `anchor/scaffold/` copies of both | a `gemini:gemini-3.7-flash`-style token appears in the documented examples; `grep -rn 'platform.*gemini' .` shows no scaffold-target claim | mid |
| 7 | Naming/tier-table sweep: fix "GPT Terra" → "GPT-5.6 Terra" in the plan template tier table and repeat the sweep everywhere (`grep -rniE 'GPT Terra\|GPT-5\.5 \+\|grok 4\.[0-4]\|[Gg]emini 2\.[05]\|gemini-2\.0'` and similar) across `anchor/`, `platforms/`, `scripts/`, `mcp/`, `.claude/commands/`, `anchor/scaffold/` so scaffolded projects get current names | `anchor/templates/plan.md`, `docs/docs/tooling/fleet-workers.md`, any hits | sweep grep returns no stale names (dead Gemini generations included); scaffold copies match source | small |
| 8 | Platform-note audit: confirm `platforms/chat/CHAT.md` GPT-5.6 section states that Sol/Terra success claims are never accepted without the external gate (add if missing); confirm `platforms/grok-build/GROK.md` points at the `reasoning_effort` quirk (now with its Grok-specific value set) instead of prose-only advice; confirm `platforms/claude-code/CLAUDE.md` routing needs no change for the Claude 5 family (Fable plans/reviews, Sonnet/Opus execute — expected already true) | `platforms/chat/CHAT.md`, `platforms/grok-build/GROK.md`, `platforms/claude-code/CLAUDE.md` | each file greps for the directive; unchanged files noted in Result as audited-no-change | reasoner |
| 9 | Mirror every touched doctrine/platform file into `docs/docs/` and run the sync checker | `docs/docs/model-fitness.md`, `docs/docs/platforms/*.md`, `docs/docs/tooling/*.md` | `python scripts/check_docs_sync.py` exits 0 | small |
| 10 | Full-repo verification pass: tests, plus a dry `orchestrate.py --help`-level smoke that new quirk keys (incl. the Gemini example entry) parse from `endpoints.yaml` | repo-wide | `pytest -q` green; `python -c` registry-load smoke passes | mid |

## Risks

- GPT-5.6 / Grok / Gemini parameter names and **value sets** for effort control differ per vendor (`reasoning_effort` vs `reasoning.effort`; `xhigh` is Grok-only, `minimal` is Gemini-only) → verify against each vendor's OpenAI-compat docs before step 1; keep the quirk key vendor-neutral and map inside the client.
- **Gemini's compat layer is beta and moving.** Params that work today may change; `extra_body` is an SDK concept this raw-`requests` client does not inherit → step 2 verifies the wire shape before coding, and unsupported params are omitted, not guessed.
- **The Gemini lineup ages faster than this plan will sit in the backlog** — 2.0 was shut down mid-wave, 3.7 Flash GA'd four weeks after the plan was written, and 3.5 Pro keeps slipping → step 5 re-verifies against the changelog at execution time rather than trusting the model ids written here 2026-08-17. Never write a Pro row as GA on the strength of this file.
- Over-eagerness guardrail could double-fire with mythos-core rule 7 wording → keep the suffix one line and reference the gate, don't restate it.
- **Step 1's premise partly shipped already** (Grok effort-tier work landed `reasoning_effort`) → re-read `anchor_client.py` before editing; a blind "add the key" pass will duplicate or clobber working code.
- `main` moves fast in this repo (three merges this week) → rebase the sweep (step 7) last.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed (e.g., quirk-key shape disagreements) → bigger model / human
- Step looks overqualified for its assigned tier (steps 4, 6 are small-tier work) → downgrade instead

## Done when

- `grep -n 'reasoning_effort\|effort_values' scripts/anchor_client.py scripts/endpoints.yaml` shows the dial **generalized past the Grok family** and documented; unit tests for precedence and per-endpoint value coercion pass.
- A Gemini compat endpoint (`.../v1beta/openai/`) builds a valid payload from the registry alone, and a registry entry combining `reasoning_effort` with a thinking-config passthrough fails loudly at load.
- An endpoint marked `over_eager: true` cannot pass `orchestrate.py` with an out-of-scope diff (test proves fail-closed behavior).
- `anchor/model-fitness.md` carries a Fable 5 / Mythos 5 note and a review date ≥ the execution date.
- `grep -n '2.5-class' anchor/model-fitness.md` returns nothing; `grep -n 'gemini-3' anchor/model-fitness.md` shows the current rows, with the Pro row marked preview and every vendor figure `(unverified)`.
- `grep -rn 'GPT Terra' anchor/ platforms/ docs/ scripts/ mcp/` returns nothing, and the sweep grep finds no dead Gemini generation (`gemini-2.0`, "Gemini 2.5-class").
- `python scripts/check_docs_sync.py` exits 0.
- `pytest -q` green.

## Deferred / concerns

- Running `benchmark.py` against Grok / GPT-5.6 / Gemini endpoints to replace `(unverified)` vendor numbers needs API keys and spend approval — separate operator decision, not in scope. Gemini 3.7 Flash's introductory pricing expires 2026-12-31, so any economics row sourced from it needs a re-check then.
- A dedicated `platforms/` directory for a GPT-5.6-native agent CLI (if OpenAI ships one) is speculative; revisit when such a harness exists. Same for **Gemini CLI** — if it becomes a harness operators run Anchor inside, it earns a `platforms/gemini-cli/` file; a routing target does not.
- **Gemini 3.5 Pro** is unreleased as of 2026-08-17 ("coming soon" above the 3.1 Pro flagship). When it GAs, it is a fitness-row update, not a re-run of this plan.
- Non-text Gemini surfaces (Omni Flash video, multimodal ingestion beyond the existing `multimodal` profile) are out of scope — Anchor routes coding work.
- Whether `over_eager` should eventually be *derived* from the `claimed-vs-actual-scoring` ledger rather than hand-set belongs to that plan.
