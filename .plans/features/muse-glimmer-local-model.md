# Plan: Add Meta's Muse Glimmer to the local-models catalog + fit-check

- **Value:** medium
- **Priority:** P2
- **Slug:** muse-glimmer-local-model
- **Preferred models:** mid
- **Depends on:** none
- **Release:** local-inference-optimizations

## Refresh 2026-12-01
- Adds one entry to `scripts/fit_device.py:CATALOG`, which stays the single local-family list (see `model-catalog-research`). Overlaps in spirit with `july-2026-model-wave-compliance`; keep that plan's wave table as the fitness-row owner and this plan to the CATALOG entry + doctrine file.

## Progress
- [x] Step 0: Verify Muse Glimmer against its own primary source (done 2026-08-28 — see Verified research)
- [ ] Step 1: Add catalog entry + quirks to `scripts/fit_device.py`
- [ ] Step 2: Author `platforms/local-models/muse-glimmer.md`
- [ ] Step 3: Scaffold registration (`LOCAL_MODEL_FILES`)
- [ ] Step 4: Tests + docs + CHANGELOG when shipping
- [ ] Step 5: Document the verified-research discipline so future catalog additions (not just this one) don't skip it
- [ ] Done when holds

## Goal

`scripts/fit_device.py`'s local-model catalog and `/local-models`' recommendation flow include **Meta's Muse Glimmer** (a real, currently-released open-weight agentic model — see Verified research below) alongside the existing Qwen3/Gemma3/Mistral/DeepSeek-R1-distill/Llama 3.3 entries, so an operator running `/local-models --probe` on a machine that can fit it gets it recommended, with accurate memory-fit math and correct chat-template/quirk handling — not a hand-waved "yes it'll probably run."

**Generalizes to:** the request was "suggest new cutting-edge open models... if it will run on their computer" — read broadly, not just "add this one model." This plan's Step 5 makes the **process** for adding a future model explicit and disciplined (always verify against the model's own current documentation immediately before writing catalog entries, never from training-data recall), rather than building a live auto-discovery feature. See Constraints and Open design note 1 for why an automated "go find new models" capability is explicitly **not** what this plan builds.

## Verified research (2026-08-28)

Fetched directly from the user-provided primary source: [research.meta.ai/blog/introducing-muse-glimmer-open-agentic-model](https://research.meta.ai/blog/introducing-muse-glimmer-open-agentic-model).

- **Identity:** 30-billion-parameter model from Meta Superintelligence Labs, "optimized for always-on local agent workflows." Released 2026-08-10 (18 days before this draft).
- **License:** open-weight, Apache 2.0 — permissive, no gate beyond attribution/standard Apache terms.
- **Distribution:** downloadable on Hugging Face; deployable via Ollama, LM Studio, Unsloth, llama.cpp, MLX, ExecuTorch, vLLM, and SGLang — i.e. every backend `fit_device.py` already targets (metal/llama.cpp, mlx, cuda/vLLM) is covered.
- **Capabilities:** end-to-end agentic task completion, reliable function/tool invocation, multi-step reasoning chains, error recovery, multimodal input (text + images), 100+ languages, and a **"controllable effort"** dial trading quality for speed — this last one is the piece most worth comparing against Anchor's existing `reasoning_effort`/thinking-toggle quirk handling (Grok's effort map, Qwen3's think-toggle) once Step 1 investigates its actual API shape.
- **Memory footprint:** 55+ GB at full precision; Meta's own ~4-bit quantization brings it to "under 20 GB," fitting consumer 24-32 GB VRAM GPUs (their examples: RTX-5090, MacBook M4/M5-Max) — directly comparable to the existing `qwen3-30b-a3b`/`gemma3-27b` catalog rows by raw parameter count, though Muse Glimmer is dense (not MoE), so its actual weight-memory math differs from `qwen3-30b-a3b`'s "30B in memory, ~3B active" case — **do not reuse that row's numbers**, compute fresh with `fit_device.py`'s own `estimate_memory_gb()`.
- **Performance:** speculative decoding via a "DFlash" lightweight drafter — 3.1x speedup on RTX-5090, 1.8x on M5-Max, 1.5x on M4-Max vs. standard token-by-token generation. This is a serving-optimization detail (which backend/launch flags to recommend), not a fit-math input — note it in the doctrine file's "Serving" section, don't fold it into `estimate_memory_gb`.
- **What's still unverified, deliberately left for Step 1, not guessed here:** the exact Hugging Face repo path(s) for GGUF/MLX/vLLM-ready weights (the blog confirms HF hosting and multi-backend support but this fetch didn't capture literal repo slugs), and the exact API/parameter shape of "controllable effort" (a request field? a model-card-documented prompt convention? a discrete set of named levels?). Do not invent either — resolve against Muse Glimmer's actual HF model card and any linked API docs before writing `fit_device.py`'s `Model(...)` entry or `quirks_for()` branch.

## Context read

- `scripts/fit_device.py` — the actual mechanism this plan extends: `CATALOG: list[Model]` (~line 68, 9 entries across 5 families today), `Model.__init__` (name/params_b/family/tier/gguf/mlx/hf/thinking/note), `estimate_memory_gb()`/`max_context_for()`/`fitting_models()` (pure arithmetic, model-agnostic — reused as-is, no changes needed to the math itself), `quirks_for()` (family-specific chat-template/sampling branches — this is where a new `elif model.family == "muse-glimmer":` branch goes if Step 1's research shows it needs one), `launch_command()`/`endpoint_stanza()` (backend-specific serve commands, also model-agnostic).
- `platforms/local-models/{qwen3,gemma3,mistral-small,deepseek-r1-distill,llama33}.md` — the existing one-file-per-family doctrine pattern this plan's new file matches: sizes, official quick-start link, quirk/serving detail, role fit, system-prompt guidance.
- `scripts/anchor.py` — `LOCAL_MODEL_FILES: dict[str, str]` (~line 169) is the scaffold registry mapping a family key to its doctrine file path; a new key/entry here is what makes `anchor <project> --platform local:muse-glimmer` (or whatever key Step 1 settles on) work.
- `.claude/commands/local-models.md` / `.grok/skills/local-models/SKILL.md` — the `/local-models` skill itself: runs `fit_device.py --probe`, presents fits from the catalog with clickable install links. No skill-body changes needed — it already recommends whatever's in `CATALOG`; this plan's job is purely getting Muse Glimmer accurately *into* that catalog.
- `tests/test_fit_device.py` — existing test coverage for the catalog/fit-math this plan must extend, not replace.
- Inventory (2026-08-28): `.plans/drafts/open-models-language-stack-review.local.md` is thematically adjacent (open/local model fitness rows) but scoped to **language-stack-specific fitness notes** (Python vs. PHP vs. JS weak/strong columns) across the *existing* catalog, not to adding a new model — soft overlap only, no hard dependency either direction. `features/local-models-nudge.local.md` is about *nudging* operators toward `/local-models` when they have zero local capacity, unrelated to catalog contents. No existing plan already adds Muse Glimmer or builds a new-model-discovery mechanism.

## Dependencies (how to fill)

Inventoried all lanes 2026-08-28 (see Context read). No sibling plan must land first. → **Depends on: none**.

## Constraints

- **Verify before writing, same discipline as the browser-agent-platform plan.** Every catalog-entry field (repo paths, exact quantized size, license) must trace to Muse Glimmer's own current documentation (HF model card, Meta's blog), re-checked immediately before Step 1 writes the `Model(...)` entry — not copied from this draft's research without a fresh look, since docs for an 18-day-old model can still move.
- **This plan does not build a live model-discovery feature.** "Suggest new cutting-edge models" is satisfied here by (a) adding one real, verified model and (b) documenting the repeatable process for adding the next one (Step 5) — not by teaching `/local-models` to search the web or recall training data about "what's new," which would reintroduce exactly the confidently-invented-capability risk this session has been careful to avoid twice already (see Open design note 1).
- **Dense vs. MoE memory math matters — do not copy `qwen3-30b-a3b`'s numbers.** Muse Glimmer is a dense 30B model; `qwen3-30b-a3b` is an MoE with ~3B active parameters, and `Model.params_b`'s own docstring says "total params (MoE counts all experts for memory)" — meaning the two 30B-labeled entries will estimate very differently even at the same `params_b` value once inference-time active-parameter distinctions matter for anything beyond raw memory (they don't for `estimate_memory_gb`, which already correctly uses total params for memory regardless of MoE/dense — but do not let a future reader assume Muse Glimmer inherits `qwen3-30b-a3b`'s "fastest big model" characterization; it's a different architecture with different speed characteristics, documented via DFlash speculative decoding instead).
- **`quirks_for()` gets a new branch only if Step 1's research shows Muse Glimmer actually needs one.** Do not invent a `controllable_effort` quirk field speculatively — confirm its real API shape first (see Verified research's "still unverified" list); if it turns out to need no special handling beyond what `endpoint_stanza()` already emits, say so and add no branch, rather than manufacturing one for symmetry with the other families.
- **Backend coverage claim must be re-verified, not just repeated from the blog's marketing list.** "Deployable via Ollama, LM Studio, Unsloth, llama.cpp, MLX, ExecuTorch, vLLM, SGLang" is Meta's claim; confirm at minimum that the three backends `fit_device.py` actually targets (llama.cpp/metal, MLX, vLLM/cuda) have real, working HF repo paths before writing `gguf`/`mlx`/`hf` fields — a `Model` entry with a guessed or wrong repo slug breaks `launch_command()`'s literal CLI output for every operator who tries it.
- **Docs mirror repo files; do not restate `.plans/` backlog as product docs** (this repo's own hard rule).
- **Do not invent `Lane:`/`Status:` fields.**

## Conventions

Python 3.10+, matches `fit_device.py`'s existing style exactly (small `Model` dataclass-like entries, pure functions). Markdown doctrine for the new `platforms/local-models/muse-glimmer.md`, matching sibling files' shape.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Catalog entry.** Re-verify HF repo path(s) (GGUF/MLX/vLLM-ready weights) and the "controllable effort" API shape against Muse Glimmer's actual model card/docs (not this draft's summary). Add one `Model("muse-glimmer-30b", 30, "muse-glimmer", <tier>, <gguf>, <mlx>, <hf>, note=...)` entry to `CATALOG` with a correctly computed tier (compare fit against the existing `executor`/`executor-heavy` rows using real `estimate_memory_gb()` output, don't guess). Add a `quirks_for()` branch only if warranted (see Constraints). | `scripts/fit_device.py` | `estimate_memory_gb(30, "q4", 8192)` lands under ~20GB, matching Meta's own quantized figure (sanity check against their published number); `fitting_models()` includes it correctly ranked among existing entries | mid |
| 2 | **Doctrine file.** `platforms/local-models/muse-glimmer.md`, matching the sibling files' shape: size, official quick-start/HF links, any quirk/serving detail from Step 1, role fit (agentic/tool-use framing suggests strong `terminal-agent`/`coding-agent` specialty fit per the existing dual-axis profile-tag system — cross-reference `anchor/model-fitness.md`'s profile tags rather than inventing new fit language), system-prompt guidance if Step 1 found anything Muse-Glimmer-specific needed. | `platforms/local-models/muse-glimmer.md` | Prose review against sibling files' shape and Constraints | mid |
| 3 | **Scaffold registration.** New `"muse-glimmer": "platforms/local-models/muse-glimmer.md"` entry in `scripts/anchor.py`'s `LOCAL_MODEL_FILES`. | `scripts/anchor.py` | New model appears in `LOCAL_MODEL_FILES`-driven CLI help/prompts; a scaffold dry-run copies the file | small |
| 4 | **Tests + docs + CHANGELOG.** Extend `tests/test_fit_device.py` with the new catalog entry (memory estimate, fitting-models inclusion at realistic VRAM sizes e.g. 24GB/32GB). `docs/docs/tooling/*` mirror if `fit_device.py`'s own docs page lists the catalog by name (check for one). CHANGELOG entry only when shipping. | `tests/test_fit_device.py`, docs mirror if applicable, `CHANGELOG.md` | `pytest -q tests/test_fit_device.py` exits 0 | small |
| 5 | **Document the repeatable process, not just this one addition.** A short "Adding a new model to the catalog" note (in `fit_device.py`'s own module docstring, or a small section in the local-models platform README) stating explicitly: verify against the model's own current primary docs immediately before adding it, never from training-data recall; compute memory fit with the existing `estimate_memory_gb()` rather than trusting a vendor's quantized-size claim blindly (spot-check it); add a `quirks_for()` branch only if actually needed. This is what makes "suggest new cutting-edge models" a disciplined, repeatable **process** rather than a one-off patch or an automated feature that could hallucinate. | `scripts/fit_device.py` (docstring) or `platforms/local-models/README.md` | Prose review; a future model addition can point to this note instead of re-deriving the discipline from scratch | small |

## Risks

- **Doc/repo-path drift.** Muse Glimmer is 18 days old at draft time; HF repo paths, exact quantized sizes, or license terms could still change before Step 1 implements. Re-verify at implementation time, not from this draft alone (same discipline as the browser-agent-platform plan's equivalent risk).
- **Guessed HF repo slugs would silently break `launch_command()`'s CLI output** for every operator who copy-pastes it — the single highest-consequence mistake this plan could make. Step 1's verify-before-write Constraint exists specifically to prevent this.
- **Confusing dense-vs-MoE memory characteristics with `qwen3-30b-a3b`'s** (same nominal parameter count, very different real-world behavior) is an easy mistake for whoever implements Step 1 to make by pattern-matching on the "30B" label alone — flagged explicitly in Constraints.
- **Scope creep toward a live auto-discovery feature** is the biggest single risk to this plan's own discipline — the user's phrasing genuinely invites "make the skill find new models automatically," which this plan deliberately does not build (see Constraints, Open design note 1). A future operator/reviewer re-reading only the plan title might expect that broader feature; Step 5 and this Risk exist to keep expectations calibrated to what's actually shipped.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision (does "controllable effort" warrant a genuinely new quirk mechanism, or does it fit the existing `sampling`/`temperature`/`max_context` quirk shapes?) → bigger model / human, once Step 1's research resolves what the API actually looks like
- Step overqualified for its tier → downgrade

## Done when

- A verified (not guessed) `Model` entry for Muse Glimmer exists in `fit_device.py`'s `CATALOG`, with correct HF/GGUF/MLX repo paths and a memory estimate that matches Meta's own published quantized-size figure within reason.
- `platforms/local-models/muse-glimmer.md` exists, matches the sibling files' shape, and is scaffold-registered in `LOCAL_MODEL_FILES`.
- `pytest -q tests/test_fit_device.py` (and the full suite) exit 0; docs build exits 0 if a docs mirror was touched.
- The "how to add the next model" note from Step 5 exists and is genuinely reusable, not just a restatement of this plan's own steps.
- Diff does not document this plan's own unfinished backlog as product roadmap, and does not claim any capability for Muse Glimmer beyond what Step 1 actually re-verified.

## Open design notes (resolve during /work or refine now)

1. **Should this become a general "new model discovery" feature instead of a one-model addition?** Deliberately **not** taken up here — see Constraints. An automated version would need either live web search in a mechanical/no-LLM hot path (contradicts this codebase's repeated "no LLM/network in triage-class paths" discipline — see `daemon-markdown-plan-triage`, `result-only-return-contract`) or LLM training-data recall (the exact hallucination risk this plan's own Verified research section works hard to avoid). If an operator wants this later, it's a genuinely separate, harder plan — not a natural extension of this one.
2. **Exact catalog `tier` for Muse Glimmer** — `swarm`/`executor`/`executor-heavy`/`reasoner` in the existing taxonomy is about raw power, separate from the dual-axis specialty-profile system (`coding-agent`/`terminal-agent`/etc.) discussed in this session's other drafts. Given it's a dense 30B agentic model, `executor` (matching `gemma3-27b`/`qwen3-30b-a3b`'s tier) is the likely fit, but Step 1 should confirm against real `estimate_memory_gb()` output and the model's own benchmarked capability claims rather than assuming from size alone.
