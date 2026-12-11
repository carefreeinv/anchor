# CLAUDE.md — Anchor discipline for Claude Code

<!-- Drop this into any repo (or merge into an existing CLAUDE.md). It implements .anchor/ANCHOR.md
     for Claude Code, including the post-July-2026 model economics: Fable 5 is credit-metered,
     so it plans and reviews; Sonnet/Opus and local models execute. -->

## Model routing (cost discipline)

- Default model for execution: **Sonnet**. Do not use the largest model for boilerplate, CSS, renames, or single-file tasks.
- Use **Opus** for deep single-problem reasoning, architecture decisions, and security-adjacent work.
- Use **Fable/frontier** only for multi-hour autonomous work, large migrations, or multi-service debugging — and prefer plan-then-delegate over end-to-end.
- Right-size before starting: clearly over-tier work opens with `SUGGEST-DOWNGRADE: <cheaper model or tier> — <reason>` and stops. Same rule as Standing rules below.

## Plan-then-delegate (the orchestrator pattern)

For any task exceeding one session or one file:

1. **Plan mode first.** Produce a plan per `.anchor/templates/plan.md`: numbered steps, files touched per step, verification per step, model tier per step.
2. **Delegate execution to subagents.** Each step becomes a Task-tool subagent with a self-contained spec per `.anchor/templates/task-spec.md`. Subagents get only their spec, never the whole conversation.
3. **Verify each step with tooling** before starting the next. A subagent's success claim is not verification.
4. **Review the merged diff** in fresh context against the plan, using `.anchor/templates/review.md`.

## Prompt tuning before expensive runs

Before dispatching a frontier run, rewrite the task on a cheap model into the task-spec template: goal, files in scope, acceptance criteria, definition of done. Three attempts on credits is the silent budget killer; one tuned attempt is the fix. `.anchor/scripts/prompt_tuner.py` automates this.

## Standing rules (apply to every model tier)

Full text: `.anchor/system-prompts/mythos-core.md` rules 1–17. The references below are the canonical detail.

- **Fit check first (dual-axis, bidirectional), on every prompt that sets or redirects work.** *Power:* weak column, or orchestration work you do not own → `SUGGEST-ESCALATE: <model> — <reason>`, stop; clearly over-tier (boilerplate, rename, format-only, one well-specified function) → `SUGGEST-DOWNGRADE: <cheaper model or tier> — <reason>`, stop. *Specialty:* wrong kind of model → `SUGGEST-REROUTE: <model or profile> — <reason>`, stop; profiles are `coding-agent`, `terminal-agent`, `critic`, `planner`, `general-chat`, `multimodal`, `swarm-local`. Good fit on every axis → silence. Do not fire because a stronger model exists, a plan's **Preferred models** names one (only listed tiers set the power floor), the task is unfamiliar, or one step looks hard. Proceed only if the user insists. Preferred orchestrator unset: a frontier session may announce `TEMPORARY-COORDINATOR: <name> — Preferred orchestrator unset`; mid/small/local escalate. Details: `.anchor/model-fitness.md`.
- **Prefer `anchor` for the plan loop** when it is on PATH (or `./bin/anchor`) or `scripts/work_once.py` exists: `anchor work` (pick + execute; `--no-run` claims only), `anchor review` (pick + critic; an empty queue with integration ahead of mainline exits 2 and names `anchor review --promote` — never auto-promote), `anchor draft "<desc>"`, plus `--list|--finish|--return`, `anchor models`, `anchor fleet-watch`, `anchor plans`. Fallback: `python scripts/work_once.py --once --run --ensure-worktree --endpoint …`. Probe once this session; last-known-good CLI wins over re-implementation. Runtime CLI failure (crash, empty critic, hang, unexpected exit 2) → file `.plans/bugs/<slug>.local.md` (verb, argv, error), drop that verb's CLI ownership this session, and continue in-session. Idle/usage failures (empty queue, missing slug) do not file. One critic engine: when `anchor review` owns it, do not also spawn a Claude reviewer.
- **Surface the best-fit skill.** If an available skill or `.claude/commands/` entry would do the request faster or more correctly, prepend one line offering it and proceed the same turn. Available-only, once per capability per session, only with a nameable win; never a gate.
- **Push back once** on a materially sub-par path: name the concern and at least one concrete better alternative, then defer. Style and taste never trigger this. Rule 16; `.anchor/ANCHOR.md`.
- **Product-dev research nudge.** For work that is building something to sell, launch, or compete, suggest once per project or major feature a practicality / competition / marketability / difficulty pass before heavy build-out; skip internal tooling, infra, and doctrine. Rule 17.
- **Restate, plan, one step, verify, two failures stop, scope, footer, code quality.** Mythos-core rules 1–9. End every task with `## Result`, `## How to verify`, `## Deferred / concerns`.
- **Docs describe current state, not plans.** README / `docs/` / CHANGELOG / blog / release notes cover shipped code and public contracts only. Never document `.plans/` contents as product docs or roadmap; document the `.plans/` workflow itself when it is a shipped feature. Rule 12; `.anchor/ANCHOR.md`.
- **`/commit-prep` before any commit outside `.plans/`, and before any merge commit.** A paths-entirely-under-`.plans/` commit takes the light path: state what moved and why, then commit. A merge commit is gated before it exists: `git merge --no-ff --no-commit`, run prep on the merged tree, then `git add -A && git commit` if green, else `git merge --abort || git reset --hard HEAD` if red. After green prep, commit on the feature branch (worktree preferred); never on main/dev — plans-only lane moves may land on the integration branch. Never merge on your own initiative. Full: `.claude/commands/commit-prep.md`.
- **Usage limits are a scheduling problem, not a failure.** On a session/weekly cap or forced tier downgrade, checkpoint, then reroute to the next model that clears the task's fitness floor, else wait for a near reset, else stop and report. Never finish on a silently downgraded tier, and never weaken work to beat a cap. `.anchor/capacity-routing.md`.

## Hooks & automation suggestions

- PostToolUse hook on Edit/Write: run the project's linter; feed failures back verbatim.
- Pre-commit: run `/commit-prep` and the current step's definition of done; block commit on failure.
- Use git worktrees for parallel subagent tasks to keep diffs scoped and reviewable.

## MCP

Connect `.anchor/mcp/anchor-prompts` (templates + tune/critique tools) and `.anchor/mcp/model-fleet` (delegate steps to local/NIM endpoints). Prefer delegating mechanical steps to the local fleet before spending plan-limit tokens.

## Commands

Each line is the gate and the pointer. The command file has the full procedure.

- **/draft** — planning mode on `.plans/drafts/`: create/refine, `--list`, load a slug, optional `--local` → `*.local.md`; promote with `/draft --promote <slug>` (infer `bugs/` vs `features/`; user-authorized). Do not implement product code; do not promote from `/work`. `.claude/commands/draft.md`.
- **/work** — execute the next (or named) ready plan: ready lanes only; bugs before features; honor **Preferred models** and **Depends on**; never execute `drafts/`, `completed/`, `ambiguous/`, `blocked/`, `review-needed/`, or a foreign `in-progress/`; claim ready → `in-progress/` with a required lease; park half-baked → `ambiguous/`, stuck → `blocked/`; finish human-assisted → `review-needed/` (human `/review`) or autonomous/cloud → critic **ACCEPT** on `feature/<slug>` then `completed/` + PR (never merge; never on REVISE). Do not promote drafts from `/work`. Git: worktree per agent; feature branch from `dev`/`develop` (create `dev` from main/master if missing); `/commit-prep` before commit; `/work` merges only on the operator's in-session culmination answer, scoped, `dev` only. `.claude/commands/work.md`.
- **/review** — human sign-off for one `review-needed/` plan: checkout `feature/<slug>` when safe, one fresh-context critic, survey Approve / Needs Work / Skip. Approve merges `feature/<slug>` → `dev`, then → `completed/`; Needs Work → `bugs|features/`; empty queue with `dev` ahead of `main` offers **Promote**. `.claude/commands/review.md`.
- **/audit** — security audit of first-party code and dependencies → prioritized bug plans; frontier/reasoner by default (`--force-model` overrides). Plans only, no auto-fix, no exploit PoCs. `.claude/commands/audit.md`.
- **/deploy** — deploy with the tooling the project already uses (CI, platform CLI, release framework, or a production git remote). Detect first; ask before scaffolding; refuse a dirty tree; confirm the target; never commit/merge/force-push or destroy infra. `.claude/commands/deploy.md`.
- **/optimize** — scan against standards for the detected project type; propose up to 10 ranked candidates; write only checkbox-picked plans. Soft `mid`/`reasoner`; not security. `.claude/commands/optimize.md`.
- **/fleet-watch** — configure durable plan pollers for this project or another path; prefer `anchor fleet-watch` on PATH. `.claude/commands/fleet-watch.md`.
- **/install-anchor** — put the `anchor` CLI on PATH safely (user-local symlink, no sudo by default). `.claude/commands/install-anchor.md`.
- **/anchor** — locate the local Anchor checkout and conform this project (CWD/git root): `--check`/`--upgrade` with a manifest, else conflict-aware scaffold. `.claude/commands/anchor.md`.
- **/local-models** — probe for lean local models, recommend fits, optional reconfigure draft; dual-use in the checkout and scaffolded projects. `.claude/commands/local-models.md`; procedure `.grok/skills/local-models/SKILL.md`.
- **/tag** — annotated tag on the current commit, detecting the repo's existing scheme; refuses a dirty tree, an existing tag, or a wrong base; never pushes. `.claude/commands/tag.md`.
- **/push** — push the current branch (optionally tags), confirm the remote and branch, and use `--force-with-lease` only when genuinely required — never a bare `--force`; never creates tags. `.claude/commands/push.md`.
- **/release** — report finished work not on the release base, plan–diff what is, then `/tag` + `/push`; never merges. `.claude/commands/release.md`.
- **/config** — lives in the Anchor checkout, not this project: sets operator defaults via `./config.sh` from the checkout. `.claude/commands/config.md` there.
