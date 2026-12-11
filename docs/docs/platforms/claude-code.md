---
sidebar_position: 1
sidebar_label: Claude Code
---

<!-- synced-from: platforms/claude-code/CLAUDE.md @ d36e6be490caadcbc56264a70e0980c1ce7467cd -->

# Claude Code

Install: copy `platforms/claude-code/CLAUDE.md` into your repo root (or merge into an existing CLAUDE.md), and connect both MCP servers:

```bash
claude mcp add anchor-prompts -- python /abs/path/mcp/anchor-prompts/server.py
claude mcp add model-fleet   -- python /abs/path/mcp/model-fleet/server.py
```

## What it changes

**Model routing.** Sonnet is the execution default; Opus takes deep reasoning and security-adjacent work (skip the classifier tax); the frontier model is reserved for multi-hour autonomy — and even then, prefer plan-then-delegate.

**Plan-then-delegate.** Anything beyond one session/one file: plan mode first (plan template), each step becomes a subagent with a self-contained task spec, tooling verifies each step, fresh-context review at the end. Subagents never see the whole conversation — just their spec.

```mermaid
flowchart TB
  plan["Plan mode<br/>plan template"]
  s1["Subagent: task-spec 1"]
  s2["Subagent: task-spec 2"]
  sn["Subagent: task-spec N"]
  v["Tooling verifies each step"]
  rev["Fresh-context review"]

  plan --> s1
  plan --> s2
  plan --> sn
  s1 --> v
  s2 --> v
  sn --> v
  v --> rev
```

**Fleet offload.** With `model-fleet` connected, mechanical steps go to your own hardware (`delegate` tool) before spending plan-limit tokens. The frontier agent stays the judge, your fleet becomes the hands.

**Standing rules** apply to every tier and come from `.anchor/system-prompts/mythos-core.md` rules 1–17:

- **Fit check first, dual-axis and bidirectional.** Weak column or orchestration work you do not own → `SUGGEST-ESCALATE:`; clearly over-tier → `SUGGEST-DOWNGRADE:`; wrong specialty → `SUGGEST-REROUTE:`; good on every axis → silence. A stronger model existing, a plan naming one, or one hard-looking step is not a reason to hand work back. Details: [model fitness](/model-fitness).
- **Prefer `anchor` for the plan loop** when it is available: `anchor work` (pick + execute; `--no-run` claims), `anchor review` (critic; an empty queue with integration ahead of mainline names `anchor review --promote`), `anchor draft`. `work_once.py` is the fallback. Probe once per session; a runtime CLI failure files a bug plan and falls back in-session. One critic engine.
- **Surface the best-fit skill** once, **push back once** on a materially sub-par path, and **suggest a product-research pass** once for sell/launch/compete work.
- **Verify, don't claim; one step at a time; two failures then stop; scope is sacred; end with `## Result` / `## How to verify` / `## Deferred / concerns`.**
- **Docs describe current state, not plans.** Never document `.plans/` contents as product docs or roadmap.
- **`/commit-prep` before any commit outside `.plans/`, and before any merge commit.** Plans-only commits take the light path.
- **Capacity limits are a scheduling problem, not a failure:** checkpoint, reroute to the next model that clears the task's fitness floor, wait for a near reset, or stop and report. See [capacity routing](/capacity-routing).

## Tracked plans

Scaffold installs [**`/draft`**](/skills/draft), [**`/work`**](/skills/work), [**`/review`**](/skills/review), [**`/audit`**](/skills/audit), [**`/deploy`**](/skills/deploy), [**`/optimize`**](/skills/optimize), [**`/fleet-watch`**](/skills/fleet-watch), [**`/install-anchor`**](/skills/install-anchor), [**`/anchor`**](/skills/anchor), [**`/local-models`**](/skills/local-models), and the release trio [**`/tag`**](/skills/tag), [**`/push`**](/skills/push), [**`/release`**](/skills/release).

`/work` honors **Preferred models** and **Depends on**, claims into `in-progress/`, and has two finish workflows: human-assisted → `review-needed/` (human `/review` Approve merges feature→`dev`, then → `completed/`), or autonomous/cloud → critic **ACCEPT** then `completed/` on `feature/<slug>` + PR. `/work` merges only on the operator's in-session culmination answer, scoped, `dev` only; `main` moves only through `/review`'s promotion survey. Set the Preferred orchestrator with `anchor --set-orchestrator`.

## /commit-prep

**Required before any commit that touches a path outside `.plans/`, and before any merge commit.** A commit whose paths are *entirely* under `.plans/` — a lane move, review notes, a `## Handoff` line — takes the **light path**: state what moved and why, then commit; no CHANGELOG, no blog, no test run. Agents run `/commit-prep` (discover this project’s tests/CI; CHANGELOG; blog-if-warranted — no Docusaurus required). **Prep only** — does not commit. After a green prep, [**`/work`**](/skills/work) / standing rules cover feature-branch commit (worktree preferred; merge to `dev` only via `/work`'s culmination answer + scoped gate; never to `main`).

## Suggested automation

PostToolUse hook running the linter; pre-commit running the current step's definition-of-done; git worktrees for parallel subagent tasks.
