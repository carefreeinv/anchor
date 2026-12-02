# Plan: Review open models for Python / PHP / JS (and related stacks)

- **Value:** medium
- **Priority:** P2
- **Slug:** open-models-language-stack-review
- **Preferred models:** mid, reasoner
- **Depends on:** none
- **Release:** local-inference-optimizations
- **Soft coord:** `chatgpt-and-open-models-support` (features/) — platform/catalog support bar; this plan is a **fitness + routing review** of which open models excel at common web/app languages

## Refresh 2026-12-01
- Feeds `local-models-project-stack-specialists`. Edits `model-fitness.md` rows like `july-2026-model-wave-compliance` and `chatgpt-and-open-models-support`; keep one owner per row and rebase rather than rewriting each other's rows.

## Progress
- [ ] Step 1: Inventory current catalog + fitness rows
- [ ] Step 2: Define evaluation rubric (Python/PHP/JS + related)
- [ ] Step 3: Gather evidence (benchmarks, observed, vendor)
- [ ] Step 4: Update model-fitness + local-models notes
- [ ] Step 5: Routing / Preferred guidance for language-heavy plans
- [ ] Step 6: Optional fit_device / catalog tags
- [ ] Step 7: Docs mirror + CHANGELOG when shipping
- [ ] Done when holds

## Goal

Operators and agents can see **which open (and local-servable) models are strong or weak for Python, PHP, JavaScript/TypeScript, and closely related stacks** (HTML/CSS, SQL, shell), with Anchor fitness rows and routing notes updated so language-heavy plans prefer the right **specialty + tier**, not only “biggest open model.”

## Context read

- `anchor/model-fitness.md` — excels/weak columns exist but are **not language-stack structured** (Python vs PHP vs JS); open/local rows are family-level (Qwen3, Gemma 3, Mistral Small, R1 distills, Llama 3.3).
- `platforms/local-models/*.md` — serve quirks, not language benchmark tables.
- `scripts/fit_device.py` `CATALOG` — size/tier/memory; no language affinity tags.
- `scripts/fitness_report.py` / `var/fleet-metrics/outcomes.jsonl` — observed claim rates (language-agnostic today).
- Features: `chatgpt-and-open-models-support` (usable support bar for ChatGPT + popular open models) — **does not** own a multi-language coding review.
- Drafts: `specialty-axis-model-fit` — specialty axis (coding-agent vs general); this plan **feeds** that axis with stack evidence.
- Host note: local `qwen3:4b` / `qwen3:8b` swarm — good for light glue; language-stack review must not over-claim laptop locals for production PHP/JS apps.

## Dependencies

Inventoried `.plans/**`. No hard blocker.

| Plan | Relationship |
|------|----------------|
| `chatgpt-and-open-models-support` | Soft — platform parity; this plan is **review content**, not ChatGPT harness work. |
| `specialty-axis-model-fit` (drafts/) | Soft — may consume language→profile notes; not required to ship first. |
| `july-2026-model-wave-compliance` | Soft — frontier wave; open/local language focus is separate. |
| `claimed-vs-actual-scoring` / fleet metrics | Soft — future observed language tags optional. |

**Depends on: none.**

## Constraints

- **Open / local-first scope:** prioritize models operators can run or call as open weights / open-friendly APIs (Qwen, Gemma, Mistral, Llama, DeepSeek distills, codespecialist opens if catalog-worthy). Proprietary frontier rows only as **comparison priors**, not the deliverable.
- **Languages in scope (v1):** Python, PHP, JavaScript, TypeScript. **Related (secondary):** SQL, Bash/shell, HTML/CSS. Out of scope v1: mobile Kotlin/Swift deep dive, Rust/C++ systems unless one row is free.
- Mark vendor benchmarks `(unverified, vendor)` until `benchmark.py` / fleet outcomes say otherwise (Anchor convention).
- Prefer **more parameters @ Q4** over tiny FP16 for coding when local (existing personal-devices doctrine).
- Do **not** bloat `fit_device.py` with every code model on Hugging Face — add only models that clear a usefulness bar (docs + serve path + fitness row).
- Docs describe **shipped** fitness/routing after the review lands — not the plan file as roadmap.
- No silent multi-GB weight downloads in `/work` without operator confirm.

## Conventions

Markdown doctrine; optional small pure data tables. Python 3.10+ if any harness/tag helper. OpenAI-compatible endpoints only.

## Rubric (proposed — lock in Step 2)

For each candidate model, score **H / M / L / unknown** per language on:

1. **Edit quality** — multi-file refactors, idiomatic style, framework awareness (Django/Laravel/React/etc. as “familiar patterns,” not claimed expertise).
2. **Tool / agent use** — follows task specs, footers, scope gates under Anchor rules.
3. **Hallucination risk** — invented APIs, wrong package names (critical for PHP/JS ecosystems).
4. **Local feasibility** — sizes that fit personal-devices / swarm vs H100-only.
5. **Cost / speed** — tokens and latency for routine executor steps.

Evidence hierarchy: (1) this fleet’s `fitness_report` / benchmark tasks, (2) reputable public coding benches with date + link, (3) vendor cards `(unverified)`.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Inventory:** List every open/local model already in model-fitness + fit_device catalog + platforms/local-models. Note gaps (e.g. code-specialist opens not listed). | read-only → notes in PR | Table of “in catalog today” | small |
| 2 | **Lock rubric + short task set:** 6–12 micro tasks (Python fix, PHP Laravel-shaped edit, JS/TS React-shaped edit, SQL, shell) suitable for `benchmark.py` JSONL later. | `scripts/` sample tasks optional under `var/` or docs fixture — gitignore heavy results | Rubric + task list in model-fitness appendix or `platforms/local-models/README` | mid |
| 3 | **Evidence pass:** Fill H/M/L table for catalog models; optional 1–3 **new** open code models only if serve path + license + size are clear. Label all non-local evidence. | research notes → fitness draft | Table complete for catalog; unknowns explicit | reasoner |
| 4 | **Ship fitness prose:** Update `anchor/model-fitness.md` (and local-models family pages where a language quirk is model-specific) with stack strengths/weaknesses and “prefer X for PHP-heavy executor” style lines. | `anchor/model-fitness.md`, `platforms/local-models/*.md` | Greppable Python/PHP/JS sections or columns | mid |
| 5 | **Routing guidance:** Short note in `anchor/capacity-routing.md` or ANCHOR routing table: language-heavy Preferred models examples (`mid, coding-agent`, named opens). Cross-link specialty-axis if present. | `anchor/capacity-routing.md` and/or `anchor/ANCHOR.md` | One operator-facing paragraph | small |
| 6 | **Optional catalog tags:** If cheap, add optional `strengths: [python, js]` (or similar) metadata to fit_device catalog **or** document tags only in markdown — no half-wired schema. | `scripts/fit_device.py` optional | If code: unit test ignores unknown fields | mid |
| 7 | **Docs mirror + CHANGELOG** when behavior/docs ship. | `docs/docs/model-fitness.md`, mirrors, `CHANGELOG.md` | docs sync / build OK | small |

## Risks

- **Stale benches** — coding leaderboards churn monthly → date every claim; prefer observed fleet data.
- **PHP under-representation** — many open models train Python/JS-heavy → be honest with L/unknown rather than inventing parity.
- **Catalog bloat** — resist adding every “CodeLlama fork”; usefulness bar in Constraints.
- **Over-trusting locals** — 4B/8B swarm must stay “light glue,” not default for large Laravel/React apps.

## Escalation triggers

- Adding a new model family to scaffold/default platforms → reasoner + human license check
- Changing Preferred defaults globally for all projects → human / `/config` policy

## Done when

- [ ] Catalog open/local models have explicit Python / PHP / JS (TS) fitness notes (H/M/L/unknown)
- [ ] Operators have a short “which open model for this stack” routing blurb in doctrine
- [ ] New models (if any) meet usefulness bar and have platform or fitness coverage
- [ ] Docs mirrored; no plan-backlog-as-product-docs
- [ ] Unverified numbers labeled; no fake certainty

## How to verify

```bash
rg -n 'Python|PHP|JavaScript|TypeScript' anchor/model-fitness.md platforms/local-models/
# optional later: python scripts/benchmark.py tasks-language.jsonl --tier swarm executor
```
