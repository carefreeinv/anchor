# Plan: Install and operate Anchor with local models only (no agent harness)

- **Value:** high
- **Priority:** P2
- **Slug:** local-only-install-path
- **Preferred models:** reasoner, mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Release:** local-inference-optimizations

## Refresh 2026-12-01
- Epic that sits on top of `anchor-local-models-cli` → `local-models-config` → `local-models-ensure`, plus `quick-install-docs` and (if Windows is in scope) `native-windows-support`. Start with its step that audits scaffolded files for hosted-only commands; defer the rest until those land.

## Progress
- [ ] Step 1: Freeze the supported local-only surface (audit)
- [ ] Step 2: `anchor --local-only` preset
- [ ] Step 3: Scaffold a runnable lifecycle entrypoint for `local` platforms
- [ ] Step 4: Doctrine — escalation when there is no bigger model
- [ ] Step 5: CLI equivalent for **commit-prep only** (`plan_draft.py` superseded by `anchor draft` / `--promote`)
- [ ] Step 6: Document the no-harness `/review` path (CLI `anchor review` exists; still write the local-only page)
- [ ] Step 7: `check_agentless.py` + CI job
- [ ] Step 8: Docs + quick-start branch
- [ ] Done when holds

## Goal

An operator who will **never** use Claude Code, Grok Build, or any hosted model can install Anchor, scaffold a project, and run the full plan lifecycle — draft → ready → claim → execute → verify → land — using only the CLI, the fleet scripts, and self-hosted models, with no scaffolded file instructing them to run a command their install does not have.

## Why this exists

This repo's stated purpose is helping **less-powerful models** behave like Mythos-class ones. The local-only operator is therefore the flagship user. **2026-10-28 LHF** (`docs/cli-verbs-quick-start` worktree): README, `docs/docs/quick-start.md`, and `anchor/cli.md` now name `anchor plans | work | review | draft` as the terminal `.plans/` loop (`anchor --help` stays the scaffolder). The numbered quick start still leads with `/config` in a coding agent; `--local-only` scaffold, `commit_prep.py`, and the agentless CI check are still this plan.

The underlying machinery is already CLI-native (`anchor`, `config.sh`, `work_once.py`, `plan_select.py`, `plan_board.py`, `orchestrate.py`, `scope_gate.py`, `merge_feature.py`, `pending_merges.py`). Nothing about Anchor *requires* a cloud account. The gap is that we never wrote down — or tested — the path that avoids one, and a few lifecycle steps have no non-agent embodiment at all.

## Context read

- `README.md` "Quick start" — step 2 offers `./config.sh` **or** `/config` in Claude Code / Grok Build; steps 3–4 name `/anchor`, `/work`, `/fleet-watch`
- `scripts/anchor.py` — `PLATFORMS`: `claude` and `grok` write command/skill trees; `local` writes `platforms/local-models/README.md` plus per-submodel briefs and **no** lifecycle entrypoint; `CORE_FILES` and `PLANS_TREE_FILES` are unconditional
- `config.sh` / `/config` — saves platform, fleet, model priority, preferred orchestrator (examples are cloud tokens, e.g. `claude:opus`)
- CLI-native lifecycle today: `work_once.py` (claim/execute), `plan_select.py`, `plan_fit.py`, `plan_board.py`, `plan_lease.py`, `orchestrate.py`, `scope_gate.py`, `merge_feature.py`, `pending_merges.py`, `fleet_watch.py`
- Skill-only lifecycle today: `/draft`, `/review`, `/commit-prep`, `/local-models`, `/install-anchor`, `/optimize`, `/audit`, `/deploy`
- `anchor/system-prompts/mythos-core.md` rule 11 (fit check → `SUGGEST-ESCALATE`) and `/work`'s cheaper-capacity probe — both assume a **larger** tier exists somewhere
- `platforms/local-models/` briefs; `scripts/fit_device.py`; `hardware/*/README.md`
- Adjacent plans (see Dependencies) — all about **model provisioning**, none about the operator surface

## Dependencies (inventory)

Inventoried all lanes 2026-08-18. **Depends on: none** — nothing here blocks on another plan, and this plan does not duplicate the local-model chain:

| Plan | Lane | Relation |
|------|------|----------|
| `anchor-local-models-cli` | features | **Soft.** Answers "what can this box run?" from the CLI. This plan *consumes* that answer if it ships first, and points at `/local-models` + `fit_device.py` otherwise. Merge-order only |
| `local-models-config` → `local-models-ensure` | features | **Soft.** Declare + provision local weights. Orthogonal: provisioning a model vs operating Anchor without an agent |
| `local-models-nudge` | features | **Soft.** Nudges cloud users toward local; the inverse audience |
| `native-windows-support` | features | **Soft.** Both touch `bin/anchor` / `config.sh` / `install-anchor` wording. Merge-order only |
| `quick-install-docs` | drafts | **Overlaps deliberately.** That draft rewrites Quick start to ≤5 steps; this one adds a *branch* to it. If both are promoted, land `quick-install-docs` first and add the branch here |

## Constraints

- **Additive only.** The agent-first path stays exactly as it is; this adds a second supported path, never replaces or deprecates the first.
- **No new runtime dependency** for the local-only path beyond what the fleet scripts already need (Python 3.10+, PyYAML optional, `requests`).
- **OpenAI-compatible endpoints only** — unchanged.
- Anything that genuinely requires human judgment (`/review` sign-off, merge authorization) stays human. A local-only path must not become an excuse to let a 4B model self-approve merges — the whole doctrine says the opposite.
- Docs describe **shipped** state; nothing here may cite `.plans/` contents.
- No claim that a local-only install is *equivalent* in capability. It is self-sufficient, not identical — say so plainly.

## Conventions

Python (stdlib-first, same style as `plan_select` / `work_once`); shell for `config.sh` additions. New scripts follow the existing `--json` / exit-code conventions (`0` did something · `1` nothing to do · `2` usage/hard error).

## The actual gap

| Lifecycle step | CLI today | Local-only status |
|---|---|---|
| Register the CLI | `bin/anchor` symlink, `pip install -e .` | **OK** (`/install-anchor` is convenience only) |
| Choose defaults | `./config.sh` | **OK** — but examples are cloud tokens |
| Scaffold | `anchor <dir> --platform local:qwen3 --fleet` | **OK** — but the project gets no lifecycle entrypoint |
| Probe host fitness | `fit_device.py` | **OK** (CLI-native today) |
| Create a draft plan | `anchor draft <slug>` | **SHIPPED** (LHF docs + verbs on `main`; still no `--local-only` scaffold) |
| Promote draft → ready | `anchor draft --promote <slug>` | **SHIPPED** |
| See the backlog | `plan_board.py`, `plan_fit.py` | **OK** |
| Claim + execute | `work_once.py`, `orchestrate.py` | **OK** |
| Scope gate | `scope_gate.py` | **OK** |
| Pre-commit gate | — | **MISSING** (`/commit-prep` only) |
| Human sign-off | `anchor review <slug>` (TTY Approve / Needs Work) | **SHIPPED CLI**; local-only docs still need the no-harness procedure (step 6) |
| Land on integration | `merge_feature.py --dry-run` then real | **OK** |
| See what is unmerged | `pending_merges.py` | **OK** |

Four gaps, one of which (`/review`) should stay a human procedure rather than become code.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Freeze the supported surface: for every lifecycle step, decide CLI-native / new CLI / documented manual procedure / explicitly unsupported. The table above is the starting draft — reconcile it against the tree at execution time, since the CLI surface moves | design decision recorded in `## Result` | table matches `ls scripts/*.py` and `ls .claude/commands/` at execution | reasoner |
| 2 | `anchor --local-only [--model <key>]` preset: implies `--platform local:<model> --fleet`, writes a model-priority chain containing **only** local tokens, sets the preferred orchestrator to a local model, and **refuses** to emit `.claude/` or `.grok/` trees. Same flag in `config.sh` / `/config` | `scripts/anchor.py`, `config.sh` | scaffold a temp project: no `.claude/`/`.grok/` dirs; `.anchor/conventions.md` names a local orchestrator; `--check` reconciles clean | mid |
| 3 | Scaffold a lifecycle entrypoint for `local` platforms — a root `LOCAL-ONLY.md` stating the whole loop in CLI terms (draft → promote → board → claim → execute → gate → land), generated so it names only commands that install actually has | `scripts/anchor.py`, `platforms/local-models/` | every command in the generated file resolves in a temp scaffold (step 7 automates this) | mid |
| 4 | **Doctrine: escalation with no bigger model.** mythos-core rule 11 and `/work`'s capacity probe both assume a larger tier exists. Add the terminal case: when no larger tier is *configured*, the executor must park to `blocked/` with a written reason and an explicit human ask — never silently proceed at a tier it already judged insufficient. Mirror into `anchor/ANCHOR.md` and the docs | `anchor/system-prompts/mythos-core.md`, `anchor/ANCHOR.md`, `docs/docs/doctrine.md` | grep for the new rule text; `check_docs_sync.py` exits 0 | reasoner |
| 5 | CLI equivalent for **commit-prep** only (`scripts/commit_prep.py`: tests, CHANGELOG check, handoff line — **prep only**, never commits). Do **not** add `plan_draft.py` — `anchor draft` / `anchor draft --promote` already exist. | new script + tests | promote already via CLI; prep end-to-end in a temp project with no agent | mid |
| 6 | Document the no-harness review path using **`anchor review`** (TTY) plus `merge_feature.py --dry-run` when needed. Explicitly state that no local model may stand in for the human sign-off | `docs/docs/…`, `platforms/local-models/README.md` | a human can follow it start to finish on a scratch repo | mid |
| 7 | `scripts/check_agentless.py`: scaffold a local-only project into a temp dir and assert self-sufficiency — every `python …`/`anchor …` command appearing in its scaffolded files exists in that install, and no scaffolded file tells the operator to run a slash-command that install does not provide. Wire into CI | new script + test + `.github/workflows/ci.yml` | passes on a real local-only scaffold; fails on a fixture that references `/work` with no `.claude/` tree | mid |
| 8 | Docs: a "no cloud account" branch in Quick start + a `docs/docs/local-only.md` page describing the shipped path; CHANGELOG | `README.md`, `docs/`, `CHANGELOG.md` | docs build; sync checker green; shipped behavior only | small |

## Risks

| Risk | Mitigation |
|------|------------|
| Two divergent operator paths that drift | Step 7's CI check is the anti-drift mechanism; the local-only doc is **generated** from the same platform table, not hand-maintained |
| Re-implementing `/draft` and `/commit-prep` as scripts forks their contracts | Keep the scripts thin and make the skills *call* them where practical, so there is one implementation of promote-inference and one of the prep gate |
| "Local-only" read as "no human needed" | Step 6 states the opposite explicitly; step 4's doctrine change makes an under-qualified executor stop, not improvise |
| A 4B model cannot follow the full doctrine | Out of scope here — that is the fitness/routing problem the rest of the repo already addresses. This plan makes the *operator surface* reachable; it does not promise a 4B model plans well |
| Scope creep into model provisioning | Explicit non-goal; that is `local-models-config` / `-ensure` |

## Escalation triggers

- Whether `/review`'s human sign-off may ever be delegated to a local critic → **human policy decision**, do not decide in code
- If step 5's `commit_prep.py` starts growing project-type detection, stop — that is `/optimize` / `/deploy` territory
- Disagreement about whether `LOCAL-ONLY.md` belongs at project root vs `.anchor/` → follow whatever `dot-anchor-layout-and-release-skills` lands

## Done when

- [ ] `anchor --local-only --model <key>` scaffolds a project with **no** `.claude/` or `.grok/` tree, a local-only model priority, and a local preferred orchestrator
- [ ] That project contains a lifecycle entrypoint naming only commands the install provides
- [ ] `anchor draft` / `--promote` create and promote a plan (already shipped); `commit_prep.py` runs the gate and commits nothing
- [ ] An operator can go draft → promote → claim → execute → gate → land with no agent harness and no hosted model, following one documented page
- [ ] Doctrine states what an executor does when it is under-qualified and **no** larger tier is configured
- [ ] `check_agentless.py` passes on a real local-only scaffold and fails on a broken fixture; it runs in CI
- [ ] Existing agent-first behavior is byte-identical for projects that do not pass `--local-only`
- [ ] Docs describe the shipped path only; `check_docs_sync.py` green

## Out of scope

- Provisioning models (runner install, weight pulls) — `local-models-config` / `local-models-ensure`
- Making `/review`'s human judgment automatable
- An interactive TUI harness for local models (a separate product question)
- Claiming capability parity with a frontier-agent install

## Open questions

1. Should `--local-only` also refuse `chat` and `nemotron` platforms, or only the two agent harnesses? (NIM is self-hosted, so arguably local.)
2. `LOCAL-ONLY.md` at project root, or `.anchor/local-only.md` with a root pointer?
3. Should `commit_prep.py` become the single implementation that the `/commit-prep` skills call, or stay a parallel CLI-only path?

### Suggested defaults

| Q | Default |
|---|---------|
| 1 | Refuse `claude`/`grok` only; NIM and other self-hosted OpenAI-compatible endpoints are legitimate "local" |
| 2 | Root `LOCAL-ONLY.md` (an operator with no agent needs it where they will see it), pending the `.anchor/` layout plan |
| 3 | One implementation: skills call the script; the skill keeps the conversational wrapper |
