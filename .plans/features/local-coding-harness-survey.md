# Plan: Survey the operator once, configure one local coding harness

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work.
     Promote via /draft --promote when scoped. -->

- **Value:** high
- **Priority:** P2
- **Slug:** local-coding-harness-survey
- **Preferred models:** reasoner, mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Release:** local-inference-optimizations
- **Soft coord:** `aider-wsl-ollama-api-base-env` (WSL bare-`aider` needs gitignored
  `.env` / `OLLAMA_API_BASE` — harness step 6 must not assume localhost),
  `aider-repo-map-stale-git-index` (preflight `git ls-files -d` before Aider
  repo-map), `aider-platform-and-scaffold` + `aider-anchor-skills-bridge` +
  `local-drone-work-and-daemon` (lightweight Aider brief + **/work** drone bridge
  + unattended work_once/fleet_watch; `/draft` stays queen-bee/cloud),
  `local-models-confirmed-stack-autowire`, `wsl-ollama-reachable-base-url`

## Progress
- [ ] Step 1: Verify each harness's real config surface from its own docs
- [ ] Step 2: Build the breadth probe (what can this host actually serve)
- [ ] Step 3: Implement the recommendation rule and its gate
- [ ] Step 4: The survey itself — one question set, one outcome
- [ ] Step 5: Platform briefs so a harness behaves like an Anchor agent
- [ ] Step 6: Write the config on confirmation, machine-local only
- [ ] Step 7: Tests for the gate, especially the Qwen-only case
- [ ] Step 8: Docs + CHANGELOG
- [ ] Done when holds

## Goal

An operator running local models is surveyed **once** about how they want to code,
and Anchor configures exactly **one** coding harness for that machine — defaulting
to a model-agnostic harness, and proposing a model-associated one only when the
host genuinely cannot serve anything else.

## Why this exists

Anchor ships briefs for five platforms — `chat`, `claude-code`, `grok-build`,
`local-models`, `nvidia-nim`. None of them is a harness an operator running local
weights actually types into. Aider, OpenCode, Qwen Code, Cline and Continue have
no brief, no docs page, and no scaffold entry; Cursor and Cline appear in the repo
only as passing examples in `anchor/capacity-routing.md`.

Nine plans already cover the **model** side — which runner, which weights, which
endpoint, which tier (`local-models-{config,ensure,nudge}`,
`anchor-local-models-cli`, `configure-ollama-plan-worker`,
`open-models-language-stack-review`, `local-models-project-stack-specialists`,
`chatgpt-and-open-models-support`). Not one covers the harness.

The gap is stated outright in `local-only-install-path`, whose title is *"no agent
harness"* and whose **Out of scope** lists *"An interactive TUI harness for local
models (a separate product question)"*. That plan hands the never-hosted operator
the CLI and the fleet scripts, names the missing piece, and stops. This is that
piece.

## The design rule this plan exists to hold

**One harness per machine, and model-agnostic unless the host forces otherwise.**

An operator picks a harness once and lives in it; Anchor should not install three
and let them drift. And because Anchor deliberately supports a *diverse* set of
local models, the default recommendation must be a harness that does not bind the
operator to one model family. A model-associated harness (Qwen Code) may be
proposed **only** when the host can genuinely serve nothing else — at which point
the lock-in costs the operator nothing they had.

### The trap: do not compute that gate from Anchor's own catalog

`scripts/fit_device.py`'s `CATALOG` is **Qwen-only at the small end**. Verified
2026-08-21 — every 4B, 8B, 14B and 30B-A3B row is Qwen3; the only non-Qwen entries
are Mistral-Small-24B, Llama-3.3-70B, and DeepSeek-R1-**Distill-Qwen**-32B, which
is itself a Qwen distill.

So a naive gate reading "can this host run a non-Qwen model?" from that catalog
answers **no** for any machine under roughly 24B-class memory — which is most
laptops and Mac Minis. It would recommend Qwen Code to nearly every modest host,
and it would do so because of a gap in Anchor's curated list, not because of
anything true about the machine. Llama 3.2 3B, Gemma 3 4B, Phi-4, DeepSeek-Coder
6.7B and others all exist at those sizes. Anchor even ships **family briefs** for
five families (`platforms/local-models/{qwen3,gemma3,llama33,mistral-small,
deepseek-r1-distill}.md`) — broader than `fit_device.py`'s size-tier catalog.

That accident would produce exactly the vendor lock-in this plan is meant to
avoid, arrived at by omission. **The gate must be computed from what the host can
actually serve**, not from what Anchor happens to have catalogued.

## Context read

- `platforms/` — the five shipped platform briefs; the per-platform brief is the
  mechanism that makes a harness behave like an Anchor agent rather than a chat box
- `platforms/local-models/` — five per-**model** briefs already exist
- `scripts/fit_device.py` — host RAM/VRAM → model + quantization + context, and it
  already prints an `endpoints.yaml` stanza; the capacity half of the probe
- `.claude/commands/local-models.md`, `.grok/skills/local-models/SKILL.md` — the
  skill this extends; `allowed-tools` already includes `Bash(*)`, `Read`, `Write`
- `anchor/capacity-routing.md` — where Cursor/Cline are named today, as examples
- `.plans/drafts/local-only-install-path.local.md` — declares this out of its scope
- `.plans/drafts/open-models-language-stack-review.local.md` — step 6 *optionally*
  widens `fit_device.py`'s catalog; deliberately **not** a hard dependency here

## Depends on (detail)

`none` — nothing must land first. Coordination only:

- `local-only-install-path` — fills the hole that plan names. They can proceed in
  parallel; if both land, that plan's Out-of-scope line should point here instead
  of calling it a separate product question.
- `open-models-language-stack-review` — if its optional step 6 widens the catalog,
  the breadth probe gets better data. This plan must not *require* that, precisely
  because the gate must not depend on catalog completeness (see the trap above).
- `local-models-project-stack-specialists` — stack-aware model ranking. Feeds the
  same survey later; do not entangle now.

## Constraints

- **Do not write any harness's config from memory.** These tools move fast and
  their config surfaces change. Step 1 verifies each one against its own current
  documentation, and anything unverified is marked `(unverified)` rather than
  shipped. Two review passes in this repo have already caught commands that were
  read but never run — a config file written from a model's recollection is the
  same failure with a longer feedback loop.
- **One harness gets configured per run.** The survey ends in a single choice.
  Offering to install several is out of scope and defeats the point.
- **Machine-local writes only.** Existing `/local-models` doctrine: never commit
  localhost fit as project-wide law. Harness config belongs in the operator's own
  config dir or a gitignored overlay, never as a tracked project default.
- **Nothing is written without confirmation**, and no multi-GB download or package
  install happens without an explicit yes (`local-models.md:22`).
- **A harness with no Anchor brief is not supported** — pointing a tool at an
  endpoint is not this repo's job. The brief is the deliverable; the config is the
  convenience.
- The recommendation must be **explainable in one line**: the operator should see
  why they got this harness and what would have changed the answer.
- Python 3.10+, stdlib only for any new script, per repo convention.

## Open questions

1. **What exactly makes a host "Qwen-only"?** Candidate signals, in descending
   trustworthiness: (a) the runner's installed model list (`ollama list` and
   equivalents) contains only Qwen; (b) every reachable endpoint in
   `scripts/endpoints.yaml` serves a Qwen model; (c) at this host's memory tier no
   non-Qwen model is *available to it* — which requires a source of truth that is
   not `fit_device.py`'s catalog. Leaning (a) and (b) as the gate, with (c) barred
   outright. Decide in step 3 and write the reason down.
2. **Is "only Qwen weights are currently pulled" the same as "can only run Qwen"?**
   It is not — the operator could pull Gemma tomorrow. Does the gate mean *today's
   installed set* or *what this hardware could serve*? Leaning: the gate fires only
   when the operator confirms they intend to stay Qwen-only, so the machine state
   is a **prompt**, never the decision. This keeps a transient state from producing
   a durable lock-in.
3. **Which model-agnostic harness is the default when several fit?** Aider and
   OpenCode are both model-agnostic and terminal-based. Rather than Anchor picking
   a winner, the survey should ask the one question that actually distinguishes
   them for this operator — decide what that question is in step 4, or present both
   with a one-line trade-off each.
4. **Editor-based harnesses (Cline, Continue) — in or out of v1?** They are
   model-agnostic and would serve operators who do not want a terminal, but they
   bring a second config surface (VS Code settings). Leaning: out of v1, with the
   brief structure built so adding one later is a new directory and not a redesign.
5. Should the survey run inside `/local-models`, or as its own skill? Leaning a
   new step inside `/local-models` — the operator is already there, and the host
   probe it needs has just run.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | For **each** of Aider, OpenCode and Qwen Code, read its *current* official docs and record: install command, config file path, how an OpenAI-compatible base URL + model is set, and whether it can be driven fully headless. Record the doc URL and date checked next to each. Anything not confirmed is marked `(unverified)` and does not get written by step 6 | new `platforms/<harness>/README.md` notes | each recorded field cites a source URL + date; no field written from memory | reasoner |
| 2 | Breadth probe: report what this host can *actually serve* — installed runner models, reachable endpoints from `scripts/endpoints.yaml`, plus `fit_device.py` capacity. Output must distinguish **"served today"** from **"could fit"**, because the gate depends on the difference | new script or `/local-models` step | on a host with mixed weights it lists every family; on a Qwen-only host it says so, and says which signal it used | mid |
| 3 | The recommendation rule: model-agnostic by default; the model-associated harness is proposed **only** when the probe says the host serves nothing but Qwen **and** the operator confirms they intend to stay that way. Explicitly forbid deriving this from `fit_device.py`'s catalog, with a comment saying why | recommendation module | a simulated 8B Qwen-only host recommends the agnostic default *until* the operator confirms Qwen-only intent | reasoner |
| 4 | The survey: one question set, one outcome. Ask only what changes the answer (see open question 3). Print the chosen harness, the one-line reason, and what would have changed it | `/local-models` skill, both platform copies | a dry run prints a recommendation and writes nothing | mid |
| 5 | `platforms/<harness>/` brief per supported harness — the Anchor doctrine an agent in that harness follows: restate → plan → verify, `.plans/` lanes, `/commit-prep` before any commit outside `.plans/`, the light path. Mirror the structure of `platforms/claude-code/CLAUDE.md`. **This is the deliverable**; the config in step 6 is convenience. For **Aider**, prefer consuming / not forking `aider-platform-and-scaffold` + `aider-anchor-skills-bridge` (slash skills have no native menu — bridge required) | `platforms/aider/`, `platforms/opencode/`, `platforms/qwen-code/` | a fresh reader of one brief can run the plan lifecycle in that harness without reading another platform's brief; Aider brief points at skills bridge | reasoner |
| 6 | On confirmation only, write the harness config **machine-local** (operator config dir or gitignored overlay) pointing at the local endpoint, and register the brief. For **Aider on WSL**, that includes a gitignored repo `.env` with guest-reachable `OLLAMA_API_BASE` (see `aider-wsl-ollama-api-base-env`) — not localhost. Never a tracked project default; never a download without a yes | writer helper; scaffold manifest in `scripts/anchor.py` | `--dry-run` writes nothing; a real run writes only outside the tracked tree; re-running is idempotent; WSL Aider smoke has no Connection refused | mid |
| 7 | Tests: the gate does **not** fire on a mixed-family host; does **not** fire on a Qwen-only host without operator confirmation; **does** fire with it; and a test asserting the gate ignores `fit_device.py`'s catalog — mutate the catalog to Qwen-only and confirm the recommendation is unchanged | `tests/test_<harness_survey>.py` | `pytest -q`; the catalog-mutation test fails if the rule ever reads `CATALOG` | mid |
| 8 | Docs page per harness under `docs/docs/platforms/`, register mirrors in `check_docs_sync.py`'s `SYNC_MAP`, CHANGELOG. Update `local-only-install-path`'s Out-of-scope line to point here | `docs/docs/platforms/*`, `scripts/check_docs_sync.py`, `CHANGELOG.md` | docs build green; `check_docs_sync.py` 0 | mid |

## Done when

- [ ] A survey run on a mixed-family host recommends a **model-agnostic** harness, and says in one line why
- [ ] A survey run on a Qwen-only host still recommends the agnostic default until the operator confirms Qwen-only intent; only then is Qwen Code proposed
- [ ] The gate provably does not consult `fit_device.py`'s `CATALOG` — mutating that catalog to Qwen-only leaves every recommendation unchanged
- [ ] Exactly one harness is configured per run
- [ ] Every harness Anchor offers has a `platforms/<harness>/` brief covering the plan lifecycle and the `/commit-prep` rule
- [ ] No config, install, or download happens without confirmation; nothing is written into the tracked project tree
- [ ] Every config field written was verified against that harness's own current docs, with the source recorded; unverified fields are marked and not written
- [ ] Docs build green; `check_docs_sync.py` 0; CHANGELOG describes what shipped

## Out of scope

- Provisioning models — runner install and weight pulls belong to
  `local-models-config` / `local-models-ensure`
- Editor/IDE harnesses (Cline, Continue) in v1 — the brief structure must make
  adding one later additive, but shipping them is not this plan
- Recommending a **model** — that is `/local-models` and
  `open-models-language-stack-review`; this plan recommends a **harness**
- Supporting more than one harness per machine simultaneously
- Any hosted-agent harness (Claude Code, Grok Build already have briefs)
- Widening `fit_device.py`'s catalog — the gate is designed not to need it
