# Plan: Sufficient ChatGPT + popular open-model support

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work.
     Human promotes to features/ when scoped for implementation. -->

- **Value:** high
- **Priority:** P2
- **Slug:** chatgpt-and-open-models-support
- **Preferred models:** mid, reasoner
- **Depends on:** none
- **Release:** platform-expansion

## Goal

Operators using **ChatGPT** (product chat UI and OpenAI-compatible API paths)
and a **small set of popular open models** get the same *usable* Anchor support
bar as Claude Code / Grok Build: current platform notes, skill/command coverage
appropriate to the harness, fitness + quirks wiring, catalog/serve on-ramps, and
docs that match shipped code — without inventing a full OpenAI-native agent
product or bloating the local catalog.

## Context read

- **ChatGPT / generic chat:** `platforms/chat/CHAT.md` (preamble, hard rules,
  human-relay `/draft` `/work` `/config` `/commit-prep`, GPT-5.6 notes reviewed
  2026-07-08); docs mirror `docs/docs/platforms/chat.md`
- **Claude/Grok skill surface (parity target):**
  `platforms/claude-code/CLAUDE.md` sections for `/draft` `/work` `/review`
  `/fleet-watch` `/install-anchor` `/anchor` `/local-models` `/commit-prep`
  `/config` — chat has **no** dedicated human-relay sections for `/review`,
  `/fleet-watch`, `/install-anchor`, `/anchor`, or `/local-models` (only a
  “remind human to `/review`” line under `/work`)
- **Open models (current catalog):** `platforms/local-models/{README,qwen3,
  gemma3,mistral-small,deepseek-r1-distill,llama33}.md`; scaffold keys in
  `scripts/anchor.py` `LOCAL_MODEL_FILES`; memory/serve catalog in
  `scripts/fit_device.py` `CATALOG`; quirks applied only via
  `scripts/anchor_client.py` + `scripts/endpoints.yaml`
- **NVIDIA Build (hosted, 2026-10-28 LHF):** example id is
  `nvidia/nemotron-3.5-lightning-30b-a3b` (`platforms/nvidia-build/BUILD.md`).
  `nvidia/llama-3.3-nemotron-super-49b-v1` is **410** on
  `integrate.api.nvidia.com`. Self-hosted NIM image names stay Super-49B.
  Keys: `anchor_client.load_dotenv()` + `request_api_key()`
  (`ANCHOR_API_KEY`, `NVIDIA_API_KEY`, `NGC_API_KEY`). Catalog ids churn —
  this plan must not paste a year-old hosted id as live.
- **Fitness:** `anchor/model-fitness.md` rows for GPT-5.6 Sol/Terra/Luna,
  ChatGPT product, Nemotron, and the five local families
- **Priority tokens:** `config.sh` / `anchor.py` accept `openai`, `chatgpt`,
  `local:<model>` — but fleet `endpoints.yaml` samples are **H100/space only**
  (no commented OpenAI API or laptop-local open-model examples)
- **Related drafts (soft only):**
  - `july-2026-model-wave-compliance` — GPT/Grok quirk keys
    (`reasoning_effort`, `over_eager`); complementary wiring, not a hard gate
  - `per-prompt-bidirectional-model-fit` — formal fit protocol; do not block
  - `platform-identity-headers` — headers only
  - `quick-install-docs` — copy/rename; soft
- Inventoried `.plans/**` (2026-07-22): **no** open plan owns “ChatGPT + open
  model support sufficiency / platform parity.” Wave-compliance is model-wave
  quirks only.

## Dependencies (how to fill)

| Plan | Relation |
|------|----------|
| `july-2026-model-wave-compliance` | Soft — if it lands first, reuse its quirk keys for GPT API examples; if not, this plan may add **commented** endpoint examples that only use *existing* quirk keys, and note wave plan for `reasoning_effort` / `over_eager` |
| `per-prompt-bidirectional-model-fit` | Soft — wording only |
| `work-ready-lanes-only-reliable-lease` (bugs/) | Soft — when updating chat `/work`, align with **ready-lanes-only** doctrine if that bug has shipped; else match **current** `/work` skill truth at execute time |

**Depends on:** `none`.

## Depends on (detail)

- none — gap-close on existing platforms/catalog/docs. Coordinate with the wave
  draft when touching GPT sampling quirks so the two do not fight over
  `anchor_client.py` keys.

## “Sufficient support” bar (definition of done for this plan)

A path is **sufficient** when all of the following hold for that surface:

| # | Criterion |
|---|-----------|
| S1 | **Discoverable** — scaffold platform key (or documented paste path) + docs overview/platform page |
| S2 | **Doctrine current** — platform notes match shipped lane/skill contracts (not stale resume-in-progress or pre-`review-needed` wording) |
| S3 | **Skills appropriate to harness** — tool-using platforms: full skills; **chat:** complete human-relay dictation for every dual-use skill operators actually use (`/draft` `/work` `/review` `/commit-prep` `/config`, plus short pointers for `/fleet-watch` `/install-anchor` `/anchor` `/local-models`) |
| S4 | **Fit** — `model-fitness.md` row(s) with review date; weak/excel columns usable for fit check |
| S5 | **Quirks** — any known template/sampling failure mode is in `anchor_client` + documented in platform file / endpoints header (never in callers) |
| S6 | **On-ramp** — open models: `fit_device` catalog entry + serve pointers; ChatGPT API: at least one **commented** OpenAI-compatible `endpoints.yaml` example; product ChatGPT: paste preamble path clear |
| S7 | **Tests/docs** — unit coverage for any code change; `check_docs_sync` green; CHANGELOG when shipping |

**In scope “few popular open models”** (do not expand beyond this set in v1 unless
a listed model is EOL and must be replaced):

1. **Qwen3** (incl. 30B-A3B / 32B executor story)
2. **Gemma 3** (12B/27B)
3. **Mistral Small 3.x**
4. **DeepSeek-R1 distills** (critic/reasoner role only)
5. **Llama 3.3 70B**

These are already the scaffolded `local:*` set. This plan **hardens** them to
the bar above; it does **not** require adding Phi/GLM/Kimi/etc. (see Deferred).

**ChatGPT surfaces in scope:**

| Surface | Meaning |
|---------|---------|
| **Product chat** | ChatGPT web/app (and siblings) via `platforms/chat` human-relay |
| **API fleet** | OpenAI-compatible `/v1/chat/completions` for GPT-5.x (Sol/Terra/Luna guidance already in fitness) registered like any other endpoint |

Out of scope for v1: building a first-class **Codex CLI / OpenAI agent harness**
platform twin of Claude Code/Grok Build (see Deferred / open questions).

## Constraints

- **OpenAI-compatible only** for fleet client code — no vendor SDKs in callers.
- Model quirks only in `scripts/anchor_client.py` + `endpoints.yaml` headers /
  stanzas — never special-case in orchestrate/work callers.
- Docs mirror repo files; `python scripts/check_docs_sync.py` must stay green.
- Docs/CHANGELOG describe **shipped** state only (mythos-core rule 12) — no
  plan-backlog roadmap language.
- Do **not** weaken tests to go green; do not invent CVE/benchmark claims —
  keep `(unverified)` on vendor numbers.
- Chat platform must remain honest about **no tools**: never pretend ChatGPT
  product chat can `git mv` without the human.
- Prefer **parity edits** over new subsystems; optional tiny helpers only if
  prose cannot carry the on-ramp.
- Python 3.10+.

## Conventions

Markdown platform files follow existing section idioms (session preamble / hard
rules / skill sections / model notes). `fit_device.Model` + `LOCAL_MODEL_FILES`
stay the single registration points for open models. SOLID if any Python lands.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Gap matrix** (checked into the PR as a short table in the Result footer of the change, not a permanent product doc): for ChatGPT product, GPT API, and each of the 5 open models, mark S1–S7 pass/fail against current tree | (working notes only; optional `var/` not committed) | Matrix exists in commit message or PR body; every fail maps to a later step | mid |
| 2 | **Chat platform skill parity:** add human-relay sections for `/review` (full survey+merge dictate, one plan), plus concise `/fleet-watch`, `/install-anchor`, `/anchor`, `/local-models` pointers; refresh `/work` to match **current** ready-lane + lease doctrine at execute time; bump ChatGPT notes review date | `platforms/chat/CHAT.md` | Section list covers same dual-use skills as CLAUDE.md where chat can participate; no “agent runs shell” language; `/work` does not contradict `.grok/skills/work/SKILL.md` | reasoner |
| 3 | **ChatGPT API on-ramp:** add commented example endpoint(s) for GPT-5.6 Terra (and optional Luna/Sol) in `scripts/endpoints.yaml` header or a clearly labeled commented block — base_url placeholder, model ids, tier mapping (Terra→executor/mid, Sol→reasoner/frontier judgment, Luna→swarm/executor-light); document operator env for `OPENAI_API_KEY` without committing secrets | `scripts/endpoints.yaml`, brief note in `platforms/chat/CHAT.md` or `docs/docs/tooling/` if a fleet page already documents registry | `yaml` still loads; examples are comments or disabled; no real keys | mid |
| 4 | **Open-model sufficiency pass:** for each of qwen3, gemma3, mistral-small, deepseek-r1-distill, llama33 — ensure adaptation file states role fit, sampling/quirks, failure mode, official quick start; `fit_device` quirks_for matches file; README table accurate; thicken any file that is too thin to run from (llama33 is the thinnest — bring to same depth as qwen3/gemma3 on setup + guardrails) | `platforms/local-models/*.md`, `scripts/fit_device.py` if drift | `pytest tests/test_fit_device.py -q` green; manual checklist: each model file has Role fit + Guardrails + Registry mapping (or explicit “defaults OK”) | mid |
| 5 | **Fitness + naming sweep:** ensure ChatGPT product + GPT-5.6 family + five open models still accurate; fix any stale “GPT Terra” / pre-5.6 names still present; review date bump on `model-fitness.md` when rows change | `anchor/model-fitness.md`, greps under `anchor/` `platforms/` `docs/` | `grep` clean of known stale tokens; fitness table usable for fit check | mid |
| 6 | **Scaffold / config smoke:** `local:<keys>` and `chat` still resolve; config priority examples mention `openai:` / `chatgpt` consistently with chat platform | `scripts/anchor.py`, `config.sh` only if broken | `python -c` / existing `tests/test_anchor.py` green; dry-run scaffold with `chat` and `local:qwen3` lists expected files | small |
| 7 | **Docs mirrors + CHANGELOG** via `/commit-prep` | `docs/docs/platforms/chat.md`, `docs/docs/platforms/local-models.md`, `docs/docs/model-fitness.md` as needed, `CHANGELOG` | `python scripts/check_docs_sync.py` exits 0; docs build green if docs touched | small |
| 8 | Full `pytest -q` | `tests/` | exit 0 | mid |

## Risks

| Risk | Mitigation |
|------|------------|
| Scope creep into “add every open model” | Hard cap: five named families only; Deferred for candidates |
| Fight with `july-2026-model-wave-compliance` on quirk keys | Step 3 uses existing keys only unless wave already merged; coordinate client changes |
| Chat `/work` rewritten against obsolete doctrine | Step 2 must read live `/work` skill + any shipped ready-lanes-only bug at execute time |
| Commented API examples rot when OpenAI renames models | Point at fitness table + “verify model id with vendor”; keep examples minimal |
| Thickening llama33 invites copy-paste wrong sampling | Prefer official HF guidance + existing client defaults; cite sources |

## Escalation triggers

- Ambiguous requirement (e.g. “must we ship Codex CLI platform?”) → human
- Task fails verification twice → bigger model
- Architectural decision (new platform key `openai` vs keep `chat` only) → human
- Boilerplate docs sync → downgrade to small

## Done when

- Gap matrix (S1–S7) shows **pass** for ChatGPT product, GPT API on-ramp, and all
  five open models — or residual fails are listed in Deferred with owner, not
  silent.
- `platforms/chat/CHAT.md` includes human-relay **`/review`** and pointers for
  fleet/install/anchor/local-models; `/work` matches current lane doctrine.
- Open-model adaptation files + `fit_device` catalog are consistent; tests green.
- Operators can copy a **commented** OpenAI-compatible GPT endpoint example into
  a real registry without reading source code archaeology.
- Docs sync + `pytest -q` green; CHANGELOG records shipped support improvements.

## Deferred / concerns

- **Dedicated OpenAI/Codex agent platform** (tool-using CLI twin of Claude/Grok):
  only if product demand warrants; not required for “sufficient ChatGPT” via
  chat + API fleet.
- **Additional open models** (Phi-4, DeepSeek-V3/R1 full, Qwen3-Coder-only SKU,
  Llama 4 if/when stable): separate draft after this bar is green.
- **Live `benchmark.py` runs** against GPT API or local open models to replace
  `(unverified)` — spend/key gated; operator decision.
- Wave-plan `reasoning_effort` / `over_eager` enforcement — owned by
  `july-2026-model-wave-compliance`; this plan must not half-implement conflicting
  keys.

## Open questions (for promote / first execute)

1. Should scaffold gain an explicit **`openai` platform key** that installs the
   same `CHAT.md` (alias), or is **`chat`** enough with better docs?
2. Prefer **Terra-only** commented endpoint example vs Sol/Terra/Luna trio?
3. Is thickening the five open models enough, or must v1 add **one** coding
   specialist (e.g. Qwen3-Coder) to the catalog?
