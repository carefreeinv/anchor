# Plan: Standardized identity headers in platform files

- **Value:** low
- **Priority:** P3
- **Slug:** platform-identity-headers
- **Preferred models:** small
- **Depends on:** none
- **Release:** model-catalog-compliance

## Refresh 2026-12-01
- Land after `july-2026-model-wave-compliance` (same `model-catalog-compliance` release group) so the headers cover the new per-model files in one pass.

## Goal

Every per-model file under `platforms/` opens with a standardized identity header — model name, knowledge cutoff, context window, tier, quirks pointer — so executors state their own capabilities from the file instead of guessing (small models routinely misreport their identity, cutoff, and context size).

## Context read

- `platforms/local-models/*.md`, `platforms/nvidia-nim/NEMOTRON.md`, `platforms/grok-build/GROK.md` (current openings vary; executor reads all before defining the header)
- `anchor/ANCHOR.md` system-prompts section ("per-model adaptations … live alongside it and in `platforms/`")
- Structural pattern source: Fable-class prompts state model identity, cutoff, and budget explicitly so the model never hallucinates them

## Dependencies (how to fill)

Inventoried all lanes 2026-07-09. Soft relation to `token-budget-preflight-checklist` (context-window numbers should match `scripts/endpoints.yaml` where registered — consistency noted, not ordering). → `none`

## Constraints

- Fixed header block (table or definition list) at the top of each platform file: **Model** / **Tier** (small|mid|reasoner|frontier per ANCHOR.md routing) / **Context window** / **Knowledge cutoff** / **Quirks** (pointer into `anchor_client.py` quirks handling — quirks themselves stay there, never duplicated into prose).
- Unknown values written `unknown` explicitly — never omitted, never guessed.
- Where an endpoint is registered in `scripts/endpoints.yaml`, context figures must agree with it (grep-checkable).
- Header is documentation for humans *and* paste-ready preamble for the model's own system prompt variant.
- Docs mirror repo files (platform pages under `docs/docs/platforms/`).

## Conventions

Markdown only; consistent field order across all files. SOLID n/a.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Define header format + example in the platforms README | `platforms/local-models/README.md` (or `platforms/README.md` if broader) | Format documented once, referenced everywhere | small |
| 2 | Apply header to every platform model file | `platforms/local-models/*.md`, `platforms/nvidia-nim/NEMOTRON.md`, `platforms/grok-build/GROK.md`, `platforms/chat/*`, `platforms/claude-code/*` where model-specific | grep: every model file's first 15 lines contain all five fields | small |
| 3 | Cross-check context figures against `scripts/endpoints.yaml` | header values | Script or manual table in PR description; mismatches fixed or marked `unknown` | small |
| 4 | Docs mirror | `docs/docs/platforms/*.md` | docs build exits 0 | small |

## Risks

- Numbers rot as vendors update models → each header carries `(as of YYYY-MM)` on cutoff/context values; staleness is visible rather than silent.
- Over-applying to non-model files (platform CLAUDE.md scaffolds) → header only where the file describes a specific model.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step overqualified for its tier → downgrade

## Done when

- Every model-specific platform file opens with the five-field header; values agree with `endpoints.yaml` or read `unknown`; format documented once; mirrored docs build green.
