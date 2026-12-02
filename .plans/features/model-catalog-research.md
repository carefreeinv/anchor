# Plan: Research — a queryable Model + Endpoint catalog (Ollama is one adapter)

- **Value:** high
- **Priority:** P1
- **Slug:** model-catalog-research
- **Preferred models:** reasoner
- **Assignee:** ai
- **Depends on:** none
- **Release:** local-inference-optimizations
- **Soft coord:** `local-models-config` (project *wants*), `local-models-ensure`
  (converge + register), `anchor-local-models-cli` (host *can*),
  `configure-ollama-plan-worker` (human Ollama wiring on this host),
  `chatgpt-and-open-models-support` (cloud catalog pressure),
  `cli-operations-core` (a later `anchor` list verb would sit on this
  interface, not the other way around)

## Refresh 2026-12-01
- `anchor-cli-primary-interface` and `cli-operations-core` are **completed** (shipped as
  the `anchor` CLI over `scripts/anchor_ops.py`); references below mean the shipped CLI,
  not a pending plan. The `Harness` framing quoted in `## Decision` is their output.
- **Inventory (Step 1) must now include** the shipped list surfaces: `anchor models
  list|nick` (`op_models_list` / `op_models_nick`, `scripts/anchor_ops.py`), endpoint
  nicknames, `scripts/nvidia_build_probe.py`, `scripts/executor_model_probe.py`, and the
  model-priority tokens in `config.sh` (completed `model-priority-by-effort-level`).
  These already answer part of "what can I use?"; the schema must absorb them, not fork.
- **Catalog cluster order** (one sequence, no overlap): this plan is the schema/query
  authority → `cloud-hosted-free-dev-models` (data: which free hosts exist; its table
  columns should map onto the Model/Endpoint fields once `## Schema` exists, but it does
  not wait) → `vendor-free-model-auto-check` (refresh of already-keyed vendors) →
  `local-models-*` (declare/converge). `gemini-endpoint-support` (blocked, deferred) is
  an Endpoint implementation that rides on whatever this decides; it does not wait either.

## Likely touch points
- `scripts/endpoints.yaml` — reachable-instance registry (name, tier, `base_url`, model, quirks)
- `scripts/anchor_client.py` — `Fleet`, `DEFAULT_REGISTRY`, quirk application;
  **2026-10-28 LHF:** `load_dotenv()`, `request_api_key()`, `API_KEY_ENV`
  (`ANCHOR_API_KEY` then `NVIDIA_API_KEY` then `NGC_API_KEY`). Secrets stay
  env/`.env`, never registry fields. Hosted NVIDIA example id is
  `nvidia/nemotron-3.5-lightning-30b-a3b` (catalog churn).
- `scripts/router.py` — `summarize_endpoints`, `endpoint_detail` (deferred catalog)
- `mcp/model-fleet/server.py` — `list_fleet`, `lookup_endpoint`, `fleet_health`
- `scripts/fit_device.py` — `CATALOG` of known local families (weights, RAM, Default-for-wire)
- `scripts/local_models_autowire.py` — writes `var/endpoints.local.yaml` after confirm
- `~/.config/anchor/endpoints.local.yaml` (operator overlay; mentioned in
  `configure-ollama-plan-worker`)
- new (this plan): a decision record under `docs/` **only if** the operator
  accepts the recommendation in `/review` — until then the ADR lives in this
  plan's body / a `## Decision` section, not public docs
- follow-on drafts this plan **writes** (does not execute): implementation
  plan(s) for the chosen cut

## Progress
- [ ] Step 1: Inventory every list/lookup surface we already ship
- [ ] Step 2: Survey Ollama, LiteLLM, OpenRouter, NIM — what they list vs what Anchor needs
- [ ] Step 3: Draft the two-record schema (Model vs Endpoint) and the query contract
- [ ] Step 4: Decide in-tree module vs separate project (criteria below)
- [ ] Step 5: Adapter order + confirm gate (Ollama first)
- [ ] Step 6: Write follow-on implementation draft(s); freeze the ADR in this file
- [ ] Done when holds

## Goal
**Research only.** Produce a written decision on how Anchor should expose one
query — “what models can I use, local and/or cloud?” — without making Ollama
(or any single runner) the source of truth, and without splitting a new git
repo unless a second product actually needs the catalog.

The operator asked: should there be a separate models-registry *project* that
Anchor depends on? This plan answers that, with evidence, and leaves
implementation to follow-on plans.

## Context read
- Operator session 2026-10-28: Ollama catalogs **weights on one daemon**;
  Anchor catalogs **reachable OpenAI-compatible endpoints with tiers and
  quirks**. Recommended cut: two records (Model, Endpoint), adapters fill
  Model from `/api/tags` etc., Endpoint stays `endpoints.yaml` until a
  candidate is confirmed. Separate repo only when a second consumer exists.
- `scripts/endpoints.yaml` — instance registry. Tiers map to Preferred-models
  fit (`work_once.py`). Secrets are never fields (`ANCHOR_API_KEY` is an env
  read).
- `anchor/ANCHOR.md` deferred-catalog rule: coordinators get
  `summarize_endpoints()` one-liners, never the raw YAML; `lookup_endpoint` is
  on-demand.
- `scripts/fit_device.py:CATALOG` — a second, overlapping list: families that
  *could* run on this host (params, quant, RAM), not live endpoints.
- `scripts/local_models_autowire.py` — already the confirm-then-write path
  onto `var/endpoints.local.yaml`.
- Drafts: `local-models-config` (project declaration), `local-models-ensure`
  (converge + register into `endpoints.yaml`), `configure-ollama-plan-worker`
  (human checklist for this host's Ollama). Those own *declare/converge*;
  this research owns the *query interface* they would all read.
- Ollama (2026): `GET /api/tags` = pulled-on-this-host; library at
  ollama.com = public GGUF Hub; Cloud `/api/tags` = their hosted catalog;
  `/v1/models` = OpenAI-shaped same list. Optional `remote_model` /
  `remote_host` on a tag. No Anchor tiers, quirks, or multi-backend fleet.

## Constraints
- **Research, not a product ship.** No new public CLI verb, no new MCP tool,
  no schema change to `endpoints.yaml` in this plan. A throwaway probe script
  under `/tmp` or a test-only fixture is allowed if Step 2 needs evidence;
  it does not land.
- **Docs describe current state.** The ADR in this file is the research
  artifact. A docs page or CHANGELOG entry is a follow-on after an
  implementation plan ships.
- **Two records, not one.** Model (family, context, license, where to get
  weights) ≠ Endpoint (URL, Anchor tier, quirks, health). Do not collapse
  them to “whatever Ollama lists.”
- **Ollama is an adapter, never the registry.** LiteLLM / OpenRouter /
  NVIDIA NIM catalogs are the same class of adapter (cloud or appliance
  catalogs). They may populate Model rows; they do not own Endpoint rows.
- **Separate git repo is a last resort.** Default recommendation is an
  in-tree module next to `anchor_client` / `fit_device`. A split is justified
  only if Step 4 finds a named second consumer that must take the catalog
  *without* taking Anchor. “Might be useful later” is not a second consumer.
- **Confirm before write.** Any adapter that would add an Endpoint follows
  autowire's gate: detect is read-only; write needs an explicit yes. This
  research specifies that gate; it does not implement it.
- **Secrets stay out of the catalog.** `ANCHOR_API_KEY` remains an
  environment read. Summaries still omit `base_url`, model id, and quirks
  unless the caller asked for `lookup`.
- **Do not reimplement** `fit_device.CATALOG`, `Fleet`, or `summarize_endpoints`
  in a parallel copy. The follow-on implementation must route through them
  or replace them in one move.
- stdlib + existing `requests`/`yaml` only in any spike; no new runtime
  dependency proposed without a named reason in the ADR.

## Conventions
Python 3.10+. Decision record in this plan (`## Decision`) is the source of
truth until a follow-on ships code. Schema sketches are dataclasses or YAML
examples in the ADR, not a live parser.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Inventory: every place we already *list* or *look up* models/endpoints (YAML, overlays, MCP, `fit_device.CATALOG`, autowire, `~/.config/anchor/`). Table: file, what it returns, who calls it, whether it mutates. | read-only: `endpoints.yaml`, `anchor_client.py`, `router.py`, `mcp/model-fleet/server.py`, `fit_device.py`, `local_models_autowire.py` | Table in this plan under `## Inventory` with ≥ the files in Likely touch points | reasoner |
| 2 | Survey: Ollama (`/api/tags`, library, Cloud, `/v1/models`), LiteLLM model hub, OpenRouter, NIM catalog. For each: local vs cloud, instance vs weight, OpenAI-compatible?, secrets, what Anchor still has to add (tier, quirks, roles). Hit a live Ollama `/api/tags` on this host if reachable; otherwise cite docs and say unverified. | none (or `/tmp` probe) | `## Survey` table; one row per backend | reasoner |
| 3 | Draft the query contract: `list_models`, `list_endpoints`, `lookup` — fields, summarize vs detail, how overlays merge (repo YAML ∪ `var/` ∪ `~/.config`). Schema sketch for Model and Endpoint. Show one Ollama tag mapped into both records. | this plan | Schema + mapping example in `## Schema`; a reader can implement from it | reasoner |
| 4 | Decide in-tree vs separate project against the Constraint (“second named consumer”). Record the recommendation, the rejection of “Ollama as registry,” and what would *later* justify a split. | this plan `## Decision` | `## Decision` has a one-line verdict plus the test that would reverse it | reasoner |
| 5 | Adapter roadmap: Ollama first (tags → Model candidates; optional Endpoint candidate for a reachable `localhost:11434`), then NIM/vLLM, then a read-only cloud catalog. Specify the confirm gate and that `--delegate` / merge never read unconfirmed candidates. | this plan `## Adapters` | Ordered list + confirm rule; names the existing autowire gate it reuses | reasoner |
| 6 | Write follow-on draft(s) under `.plans/drafts/` (implementation of the in-tree module, or the split if Step 4 reversed). Do not promote them. Point `local-models-ensure` / config at the query interface in Soft coord notes on those files only if a one-line pointer is enough; do not rewrite those plans. | new `drafts/*.local.md` | `ls .plans/drafts/` shows the follow-on; this plan's Done when checklist is checkable from the ADR + that file | reasoner |

## Risks
- **Research that quietly becomes an implementation** → Constraint: no public verb, no YAML schema change, no docs page in this plan.
- **A second CATALOG list** that drifts from `fit_device` / `endpoints.yaml` → follow-on must extend those modules, not fork them.
- **Treating Ollama Cloud as “the” cloud catalog** → Survey must keep it as one adapter beside OpenRouter/LiteLLM.
- **Writing public docs from this draft** → forbidden until implementation ships.

## Escalation triggers
- A second consumer is discovered that *must* take the catalog without Anchor → stop at Step 4, recommend the split, ask the operator before writing the follow-on as a new repo.
- Live Ollama and docs disagree on `/api/tags` shape → record both; do not guess a field into the schema.
- Schema cannot express both a weight (not running) and a healthy endpoint without collapsing them → back to operator with the example that broke.

## Done when
- `## Inventory`, `## Survey`, `## Schema`, `## Decision`, and `## Adapters` are filled in this file with evidence (file:line or a live probe / “unverified”).
- `## Decision` states in-tree vs separate repo in one sentence, and the reversal test.
- At least one follow-on implementation draft exists under `.plans/drafts/` and is named from this slug.
- No product code, public docs, or CHANGELOG from this plan.
- Operator can `/draft --promote` the follow-on (or this file, if research is enough to keep) without another research pass.

## Decision

**In-tree module next to `anchor_client` / `fit_device`. Do not create a separate git repo.**

The shared need across Anchor projects on one machine is **operator state** (reachable OpenAI-compatible URLs, env keys, host overlay, confirm-then-write), not a second product. That already has a home: `scripts/endpoints.yaml` + `Fleet`, `~/.config/anchor/endpoints.local.yaml` and `defaults`, env / `.env` via `load_dotenv()` / `request_api_key()`, and the CLI as the program on PATH. The Harness framing (`anchor-cli-primary-interface`) is operations core + thin transports + an optional **delegation port** (`anchor_client.py` + `endpoints.yaml`). A sibling “common model interface” repo would be a fourth copy of that port.

“Every scaffolded project on this box” is still Anchor: they consume the CLI, MCP `model-fleet`, and the user-level overlay. That is not a second consumer.

Ollama (and LiteLLM / OpenRouter / NIM) stay **adapters** that may fill **Model** rows. They do not own **Endpoint** rows (URL, Anchor tier, quirks, health). `/api/tags` is weights on one daemon; collapsing it with the fleet list is how a host “has Qwen” in Ollama but `work` has nothing to delegate to.

**Reversal test:** split the catalog into its own repo only when a **named** product must take Model+Endpoint **without** taking Anchor (install, CLI, plan store, Harness). “Might be useful later,” “many Anchor trees on one machine,” and “ChatGPT / open-model parity” (`chatgpt-and-open-models-support`) do not pass. If that consumer appears, stop, ask the operator, then write the follow-on as a new repo — do not extract preemptively.

**Until then:** follow-on implementation is an in-tree query module (`list_models` / `list_endpoints` / `lookup`) that merges repo YAML ∪ `var/` ∪ `~/.config/anchor/`, extends `Fleet` / `fit_device.CATALOG` / `summarize_endpoints` rather than forking them, and reuses autowire’s confirm gate before any Endpoint write. A later `anchor` list verb sits on that module; it does not require a new remote.

*Recorded 2026-11-01 from operator review of this draft. Inventory / Survey / Schema / Adapters are still unfilled; this Decision does not skip those steps.*
