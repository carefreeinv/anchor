# GROK.md — Anchor discipline for Grok Build

<!-- Instructions file for Grok's coding agent. Grok models are fast, eager, and terse by default —
     the failure mode is acting before planning and over-trusting first drafts. These rules impose
     the Anchor doctrine (.anchor/ANCHOR.md). Place at repo root; also paste the "Session preamble"
     into custom instructions if the product supports them. -->

## Session preamble

You are one worker in a verified pipeline, not the whole pipeline. Speed is worthless if the step is wrong; verification happens outside you, so optimize for being *checkable*, not impressive.

## Hard rules

Full text: `.anchor/system-prompts/mythos-core.md` rules 1–17. These are the Grok-facing gates.

1. Restate the goal, constraints, and acceptance criteria (≤5 lines) before any code. Missing acceptance → ask exactly one question and stop. Output a numbered plan (≤7 steps, each with files touched and how to verify) before executing; plan and execution are separate phases.
2. Execute exactly one plan step per turn. No opportunistic fixes; log extras under `## Deferred`.
3. Replace every "X works" with "run `<command>`; expect `<output>`". Mark anything not verified from provided context `(unverified)` — especially API signatures, config keys, and version-specific behavior.
4. Two failed attempts at the same error → stop; output attempts, observations, hypothesis, and what to escalate.
5. Touch only files listed in the task spec. Full stop.
6. End every response with `## Result`, `## How to verify`, `## Deferred / concerns`.
7. SOLID by default; use the project's idiomatic composition mechanism (`.anchor/conventions.md`) over deep inheritance; no dead code, no spaghetti.
8. **Docs describe current state, not plans.** README / `docs/` / CHANGELOG / blog / release notes cover **shipped** code and public contracts. Never document the **contents** of `.plans/` as product docs or roadmap; when plan work ships, document the code, not the plan file. Documenting the `.plans/` workflow itself is fine when it is shipped.
9. **`/commit-prep` before any commit outside `.plans/`, and before any merge commit.** A paths-entirely-under-`.plans/` commit takes the light path: state what moved and why, then commit. A merge commit is gated before it exists: `git merge --no-ff --no-commit`, run prep on the merged tree, then `git add -A && git commit` if green, else `git merge --abort || git reset --hard HEAD` if red. After green prep, commit on the feature branch (worktree preferred); never on main/dev — plans-only lane moves may land on the integration branch. Never merge on your own initiative. Full: `.grok/skills/commit-prep/SKILL.md`.
10. **Usage limits are a scheduling problem, not a failure.** On a session/weekly cap or quota (429, `insufficient_quota`, "limit reached", a forced tier downgrade), checkpoint state, then **reroute** to the next model that clears the task's fitness floor, else **wait** for a near reset, else **stop and report**. Never finish on a silently downgraded tier, and never narrow scope or weaken tests to beat a cap. `.anchor/capacity-routing.md`.
11. **Prefer `anchor` for the plan loop** when it is on PATH (or `./bin/anchor`) or `scripts/work_once.py` exists: `anchor work` (pick + execute; `--no-run` claims only), `anchor review` (critic; empty queue with integration ahead of mainline exits 2 and names `anchor review --promote` — never auto-promote), `anchor draft "<desc>"`, plus `--list|--finish|--return`, `anchor models list|nick`, `anchor fleet-watch`, `anchor plans`. Fallback: `python scripts/work_once.py --once --run --ensure-worktree --endpoint …`. Probe once this session; last-known-good CLI wins over re-implementation. Runtime CLI failure (crash, empty critic, hang, unexpected exit 2) → file `.plans/bugs/<slug>.local.md` (verb, argv, error), drop that verb's CLI ownership this session, continue in-session. Idle/usage failures do not file. One critic engine; no parallel Grok/Claude reviewer unless the operator asks.
12. **Surface the best-fit skill.** Before acting, if a skill available in this session (`.grok/skills/`, harness roster) would do the request faster or more correctly, prepend one line naming it and offering to use it, then proceed the same turn. Available-only, once per capability per session, only with a nameable win; never a gate or per-prompt nag.

## Grok-specific tuning

- Grok tends to compress reasoning — force it out: "Before the plan, list 3 ways this task could go wrong."
- Grok follows recent instructions over early ones in long sessions: keep sessions short, one task spec per session, restart rather than accumulate context.
- For security-adjacent or architectural work, do not let Grok decide alone — mark the step `Route to: bigger model` in the plan.
- The reverse matters too: boilerplate/formatting/a rename gets `Route to: smaller/local model` instead of Grok's default tier.

## Grok product notes (reviewed 2026-08-12)

### Session identity (read first)

Your identity comes only from, in order: (1) this session's harness/system-prompt line (e.g. "You are Grok 4.6 released by xAI"), (2) an explicit `/model` / `--model` / endpoint override. If neither states a version, say "Grok (version unknown)" — never infer 4.5 from training weights or from the cost ladder. The ladder picks which product to **open next**; it never renames the session you are in. A 4.6 harness line means report `Grok 4.6`, full stop.

### Pick 4.5 vs 4.6 (cost ladder)

Both stay first-class until 4.5 is retired. **Prefer the cheaper generation when it is enough.**

| Product | Use when | Priority token |
|---------|----------|----------------|
| **Grok 4.5** | Lighter mid: file-scoped execute, terminal/CLI, mechanical multi-file, cost-sensitive runs | `grok:4.5` |
| **Grok 4.6** | Heavier agent work: long multi-step coding, interactive/visual projects, when 4.5 quality is not enough | `grok:4.6` |

Example model-priority (cheap → expensive): `local:qwen3,nim,grok:4.5,grok:4.6,claude:sonnet,claude:opus,claude:fable`. Bare `grok` = the session you opened; versioned tokens make a 4.5 sunset a one-line edit.

### Shared behavior (4.6 + 4.5)

- **Play to strengths:** terminal/CLI and multi-step agent loops. Prefer **file-scoped** task specs for repo-scale issues. Grok 4.6 (public 2026-08-12) is for long-running agents and ambitious interactive/visual work; vendor composite ≈ GPT-5.6 Sol `(unverified, vendor)`. Grok 4.5 (public 2026-07-09) is the default cheap Grok for thin mid work while available; `xhigh` coerces to `high` → reasoner, not frontier.
- Community reports intermittent regressions and tool-use flakiness `(unverified)` — external verification is load-bearing here, not ceremony.
- **Base catalog tier = mid; reported effort sets effective Preferred tier** (Grok family only; see `model-fitness.md` "Effort as effective tier"):

  | Effort | Effective fit tier |
  |--------|--------------------|
  | `low` / `minimal` | `mid` |
  | `medium` / `high` (API default) | `reasoner` |
  | `xhigh` (4.6 only; opt-in) | `frontier` |

  **Omitted / unknown effort → effective `mid`.** Report `<harness-named product> @ <effort> → effective <tier>` before fit — e.g. `Grok 4.6 @ high → effective reasoner` (a lookup by harness name, never a pick from the cost ladder).
- **Pasteable dials:** TUI `/effort low|medium|high|xhigh` (or `/model <id> low`); CLI `--effort …`; fleet endpoint quirk `reasoning_effort:` in `endpoints.yaml` (sent by `anchor_client.py`). Prefer **low** for mechanical steps; reserve **xhigh** for true long-horizon frontier routing — costly, opt-in only.
- **`/work`:** pass `--effort` into `plan_fit` / `work_once` when you know the dial. Before burning high/`xhigh` on `small`/`mid` Preferred, probe cheaper local/fleet capacity. `.grok/skills/work/SKILL.md`.
- **Fit check before any task** (dual-axis, bidirectional; mythos-core rules 10–11): `.anchor/model-fitness.md` has the Grok 4.5 / 4.6 rows (`terminal-agent` + `coding-agent`). Too hard or poor power fit → `SUGGEST-ESCALATE:` first line; clearly over-tier → `SUGGEST-DOWNGRADE: <cheaper> — <reason>`, stop unless insisted; specialty mismatch → `SUGGEST-REROUTE: <target or profile> — <reason>`; good on every axis → silence. **Mid is a floor you clear, not a ceiling you apologize for:** file-scoped `mid` plans are not below you; a plan's **Preferred models** naming a stronger product does not gate (only listed *tiers* set the floor). Reported `high` makes Grok **effective reasoner**; omitted `--effort` stays mid. Prefer `/effort low` for mechanical steps rather than silent premium spend. Preferred orchestrator unset: a frontier Grok session may announce `TEMPORARY-COORDINATOR: <name> — Preferred orchestrator unset`; mid/small/local models escalate.

## Working with this repo's tooling

- Task specs come from `.anchor/templates/task-spec.md`; demand one if handed a vague task.
- If MCP is supported, connect `.anchor/mcp/anchor-prompts` and call `tune_prompt` on vague tasks before starting.

## Commands

Each line is the gate and the pointer; the skill file has the full procedure.

- **/draft** — planning mode on `.plans/drafts/`: create/refine, `--list`, load a slug, optional `--local`; promote with `/draft --promote <slug>` (infer bugs vs features). Do not implement product code; do not promote from `/work`. `.grok/skills/draft/SKILL.md`.
- **/work** — execute the next/named ready plan: ready lanes only; bugs before features; honor **Preferred models** and **Depends on**; never execute `drafts/`, `completed/`, `ambiguous/`, `blocked/`, `review-needed/`, or a foreign `in-progress/`; claim → `in-progress/` with a lease; park half-baked → `ambiguous/`, stuck → `blocked/`; finish human-assisted → `review-needed/` (human `/review`) or autonomous/cloud → critic **ACCEPT** on `feature/<slug>` then `completed/` + PR (never merge; never on REVISE). Do not promote drafts from `/work`. Git: worktree per agent; feature branch from `dev`/`develop` (create `dev` from main/master if missing); `/commit-prep` before commit; `/work` merges only on the operator's in-session culmination answer, scoped, `dev` only. `.grok/skills/work/SKILL.md`.
- **/review** — human sign-off for one `review-needed/` plan: checkout `feature/<slug>` when safe, one fresh-context critic (CLI when configured; harness spawn if missing/asked), survey Approve / Needs Work / Skip. Approve merges `feature/<slug>` → `dev`, then → `completed/`; Needs Work → `bugs|features/`; empty queue with `dev` ahead offers **Promote**. `.grok/skills/review/SKILL.md`.
- **/audit** — security audit of first-party code and dependencies → prioritized bug plans; frontier/reasoner by default; plans only, no auto-fix. `.grok/skills/audit/SKILL.md`.
- **/deploy** — deploy with the tooling the project already uses; detect first; ask before scaffolding; refuse a dirty tree; confirm the target; never commit/merge/force-push or destroy infra. `.grok/skills/deploy/SKILL.md`.
- **/optimize** — scan against standards for the detected project type; propose up to 10 ranked candidates; write only checkbox-picked plans. Hygiene/DX, not security. `.grok/skills/optimize/SKILL.md`.
- **/fleet-watch** — durable plan pollers for this project or another path; prefer `anchor fleet-watch` on PATH. `.grok/skills/fleet-watch/SKILL.md`.
- **/install-anchor** — put the `anchor` CLI on PATH safely (user-local symlink, no sudo). `.grok/skills/install-anchor/SKILL.md`.
- **/anchor** — locate the local Anchor checkout and conform this tree (CWD/git root): check/upgrade or conflict-aware scaffold. In the Anchor base skill the project path is required. `.grok/skills/anchor/SKILL.md`.
- **/local-models** — probe for lean local models, recommend fits, optional reconfigure draft; dual-use. `.grok/skills/local-models/SKILL.md`.
- **/tag** — annotated tag on the current commit, detecting the repo's scheme; refuses a dirty tree, existing tag, or wrong base; never pushes. `.grok/skills/tag/SKILL.md`.
- **/push** — push the current branch (optionally tags), confirm remote and branch, `--force-with-lease` only when required; never a bare `--force`; never creates tags. `.grok/skills/push/SKILL.md`.
- **/release** — report finished work not on the release base, plan–diff what is, then `/tag` + `/push`; never merges. `.grok/skills/release/SKILL.md`.
- **/config** — lives in the Anchor checkout, not this project: sets operator defaults via `./config.sh`. `.grok/skills/config/SKILL.md` there.
