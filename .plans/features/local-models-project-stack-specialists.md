# Plan: Project-stack specialists in `/local-models`

- **Value:** high
- **Priority:** P2
- **Slug:** local-models-project-stack-specialists
- **Preferred models:** mid, reasoner
- **Depends on:** open-models-language-stack-review
- **Release:** local-inference-optimizations
- **Soft coord:**
  - `open-models-language-stack-review` (drafts/) — evidence for which opens excel at Python/PHP/JS/…
  - `specialty-axis-model-fit` (review-needed/ or completed after merge) — specialty profiles (`coding-agent`, …)
  - `local-models-config` / `local-models-ensure` / `anchor-local-models-cli` (features/) — future desired-state / CLI; this plan extends **recommendation + configure-offer** in the skill path, not full ensure

## Refresh 2026-12-01
- Now depends on `open-models-language-stack-review`: that plan produces the per-language model strengths this plan maps stacks onto (`stack_model_map.yaml`); do not duplicate the research here. `muse-glimmer-local-model` adds one entry to the same catalog.

## Progress
- [ ] Step 1: Spec project-stack detection + report sections
- [ ] Step 2: Catalog tags / stack→model mapping (data)
- [ ] Step 3: fit_device or helper: project-aware ranking
- [ ] Step 4: `/local-models` skill — project context path
- [ ] Step 5: Prefer/configure offer (machine-local only)
- [ ] Step 6: Multi-machine + tier ceilings unchanged
- [ ] Step 7: Tests + docs + CHANGELOG
- [ ] Done when holds

## Goal

When **`/local-models` runs inside a scaffolded project other than the Anchor source tree**, recommendations go beyond “what fits this host’s RAM/GPU”: they **detect the project’s languages/frameworks/stack**, **suggest local models that are good specialists for that stack** (and host capacity), **prefer** those in the report ranking, and **offer to configure** machine-local endpoints / priority notes accordingly — without treating host capacity or stack preference as fleet-wide law.

## Context read

- `.grok/skills/local-models/SKILL.md` (and Claude twin) — already distinguishes **Anchor checkout** vs **scaffolded project**; probe is host-only; follow-ups differ. Recommendations today are **hardware-fit + lean catalog**, not project-stack-aware.
- `scripts/fit_device.py` — `CATALOG` is size/tier/memory/backend; no language or framework affinity.
- `scripts/anchor.py` `detect_framework` / `FRAMEWORK_MARKERS` / `LANGUAGE` in `~/.config/anchor/defaults` — already guesses project language from markers (`composer.json`, `package.json`, `Cargo.toml`, `go.mod`, `pyproject.toml`, …) for scaffolding conventions.
- `anchor/model-fitness.md` — excels/weak; specialty profiles after dual-axis work; **not** wired into `/local-models` ranking.
- Drafts: `open-models-language-stack-review` — would supply H/M/L stack scores for open/local families; **feeds** this plan’s mapping table.
- Features: `local-models-nudge`, `local-models-config`, `local-models-ensure` — nudge/ensure pipelines; this plan is **skill + ranking + configure-offer**, not full desired-state daemon.
- Multi-machine hard rule in skill must stay: host fit ≠ project law; machine-local overlays; “local when reachable.”

## Dependencies

| Plan | Relationship |
|------|----------------|
| `open-models-language-stack-review` | **Soft.** Better mapping data. Can ship v1 with conservative defaults from model-fitness + local-models family pages; refine when review lands. |
| `specialty-axis-model-fit` | **Soft.** Prefer recommending `coding-agent`-shaped locals for software projects; report may cite specialty tags. |
| `local-models-config` / `ensure` / `anchor-local-models-cli` | Soft — may later consume the same stack map; do not block. |
| `chatgpt-and-open-models-support` | Orthogonal (platform support bar). |

**Depends on: none.**

## Constraints

- **Host capacity remains a hard filter.** Never recommend a specialist that does not fit the probe budget (RAM/VRAM/backend). Stack affinity **re-ranks among fits**, does not override fit.
- **Tier ceilings unchanged.** Swarm 4B/8B stay thin glue; never default a laptop local as orchestrator/reasoner for large apps.
- **Multi-machine hard rule** from `/local-models` skill stays inviolable: no committing this host’s localhost as fleet law; gitignored overlays preferred.
- **Project context only when not Anchor source.** In Anchor checkout, keep today’s operator/fleet follow-ups; optional “this monorepo is Anchor itself” note, not PHP/JS specialist pitch unless the operator forces `--project .` or similar.
- **Detection is heuristic, not truth.** Prefer markers + optional conventions `LANGUAGE` / package manifests; on ambiguous multi-stack monorepos, list top stacks and ask once or rank multi-affinity models.
- **Configure only with consent.** Same as today: never silent `ollama pull` / endpoint writes without yes/no follow-up.
- **User MODEL_PRIORITY remains primary** among fit options (skill §5b).
- OpenAI-compatible locals only; no vendor SDKs.
- Docs describe shipped behavior after land; no plan-backlog-as-roadmap.
- Label weak stack evidence `(unverified)` until language-stack review / fleet data improve.

## Conventions

Markdown skill + Python 3.10+ helpers. Prefer reusing `detect_framework` logic (import/share or thin reimplementation under `scripts/` to avoid circular scaffold deps). SOLID: detect stack ≠ rank models ≠ write config.

## Proposed behavior (lock in Step 1)

### Detection inputs (project root)

1. `scripts/anchor.py`-compatible markers → primary `stack` key (`php`, `node`, `python`, `rust`, `go`, `ruby`, `java`, …)
2. Optional: `.anchor/conventions.md` / `LANGUAGE=` from operator defaults
3. Optional light signals: `composer.json` require list, `package.json` deps (React/Vue), `manage.py` / Django, Laravel paths — keep cheap (no network)
4. Output: `stacks: [primary, …secondary]` with confidence

### Ranking

Among catalog models that **pass host fit**:

```text
score = host_fit_rank + stack_affinity(model, stacks) + specialty_bonus(coding-agent if software project)
```

- Affinity table (v1 data file or catalog field): e.g. `python` → Qwen3 / DeepSeek-coder-class if in catalog / Code-oriented opens that meet usefulness bar; `php` honest unknown/low until evidence; `js/ts` → strong general coding locals first.
- Report sections add:
  1. **Project stack** (detected)
  2. **Specialist picks for this stack** (fit + affinity)
  3. **Also fits host (general)** (existing list)
  4. Install + multi-machine (unchanged)

### Prefer / configure

When user accepts follow-up in **scaffolded project**:

- Draft or direct wire (skill already offers draft): endpoint name e.g. `local-<model>-stack` tier swarm/mid per size
- Conventions portable line: “prefer local specialist when reachable for \<stack\> executor work”
- Operator defaults only if user wants host-wide (usually project-local notes)

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Spec:** Project vs Anchor detection; required report sections; consent rules; monorepo ambiguity policy | plan → skill outline | Spec greppable in skill draft notes | mid |
| 2 | **Data:** Stack→model affinity map (conservative v1); optional `strengths: [python, js]` on fit_device catalog entries or sibling YAML | `scripts/fit_device.py` and/or `scripts/stack_model_map.yaml` | Unit tests for known markers | mid |
| 3 | **Helper API:** e.g. `detect_project_stacks(root) -> list[str]` + `rank_models_for_project(fits, stacks) -> ordered list` pure functions | `scripts/` (+ share with anchor detect if cheap) | pytest offline fixtures (fake trees) | mid |
| 4 | **Skill update:** Scaffolded-project path runs stack detect + specialist ranking; Anchor checkout path unchanged unless flags; CLI args e.g. `--project PATH`, `--stack php` override | `.grok/skills/local-models/SKILL.md`, Claude command twin, docs skill page | Manual script: fake PHP tree prefers documented specialist among fits | mid |
| 5 | **Configure offer:** Extend project follow-up draft skeleton with stack specialist endpoint + portable conventions language; optional `--write-local` only after confirm | skill draft skeleton; maybe tiny writer helper | No write without confirm; multi-machine note present | mid |
| 6 | **Policy copy:** Tier ceilings + multi-machine + MODEL_PRIORITY primacy restated in specialist section | skill + model-fitness cross-link | Grep skill for hard rules intact | small |
| 7 | **Tests, docs mirror, CHANGELOG** when shipping | `tests/`, `docs/docs/skills/local-models.md`, `CHANGELOG.md` | pytest; docs sync | mid |

## Risks

- **Wrong specialist** — weak PHP evidence → over-claim → keep conservative affinity; label `(unverified)`; prefer general strong coding local over fake PHP specialist.
- **Monorepo noise** — node + PHP both present → multi-stack report, not a single wrong primary without saying so.
- **Catalog bloat** — do not add every code model on HF; usefulness bar from language-stack review / personal-devices doctrine.
- **Confusing Anchor checkout** — accidental “suggest Laravel model for Anchor monorepo” → gate on scaffolded-project detection.
- **Conflict with host-best** — 70B coding model that doesn’t fit RAM → never rank above fit filter.
- **Overlap with open-models-language-stack-review** — duplicate research → consume their table when present; don’t re-do full review here.

## Escalation triggers

- Adding new model families to default catalog → reasoner + license/size review
- Making stack affinity change claim eligibility in `plan_select` → product decision (out of scope; skill recommend only)

## Done when

- [ ] In a **scaffolded project**, `/local-models` report includes **detected stack(s)** and **specialist recommendations** among host-fit models
- [ ] In **Anchor source tree**, default behavior remains host/operator-focused (no forced foreign-stack pitch)
- [ ] Host fit + tier ceilings + multi-machine rules still bind
- [ ] Configure/prefer path is consent-gated and machine-local by default
- [ ] Tests cover stack detection fixtures + ranking among fits
- [ ] Docs + CHANGELOG updated for shipped skill behavior
- [ ] No unfinished `.plans/` contents as product roadmap

## Open design notes

1. **Affinity source of truth:** extend `fit_device.CATALOG` vs external map file vs model-fitness-only prose (skill reads markdown)? Prefer **structured map + catalog tags** for ranking; prose for operators.
2. **Code-specialist models** not in catalog today — add only after usefulness bar (open-models review).
3. **Flag set:** `--stack` override, `--no-stack` (hardware-only), `--project PATH`.
4. **Should conventions auto-write Preferred models profile tags** (`coding-agent`) when dual-axis is shipped? Optional yes with consent.

## How to verify (after implementation)

```bash
# fake project
mkdir -p /tmp/demo-php && echo '{}' > /tmp/demo-php/composer.json
cd /tmp/demo-php && # run /local-models or:
python path/to/fit_device_or_helper.py --probe --project /tmp/demo-php
# expect stack php|php-related + specialist ranking among fits
pytest -q tests/test_stack_model_rank.py  # name TBD
```
