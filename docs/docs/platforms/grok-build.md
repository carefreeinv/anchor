---
sidebar_position: 2
sidebar_label: Grok Build
---

<!-- synced-from: platforms/grok-build/GROK.md @ 1795583765125cff888bbd673becbab5db137191 -->

# Grok Build

Install: place `platforms/grok-build/GROK.md` at your repo root; paste its session preamble into custom instructions if your Grok Build environment supports them.

## Grok's failure profile

Fast, eager, terse: it acts before planning, compresses reasoning it should show, and over-trusts first drafts. In long sessions it weights recent instructions over early ones, so discipline set at session start decays.

## The countermeasures

The hard rules as a forced pipeline (Grok's default is to skip ahead):

```mermaid
flowchart LR
  r["Restate"]
  p["Plan"]
  s["One step"]
  v["Verify"]
  f["Footer"]
  r --> p --> s --> v --> f
  s -->|"two fails"| stop["Stop + escalate"]
```

The hard rules (from `.anchor/system-prompts/mythos-core.md`, adapted for Grok): **restate** goal and acceptance before code → **plan** (≤7 steps) before executing → **one step per turn** → **verify, don't claim** → mark unverified facts `(unverified)` → **two failed attempts then stop** → **scope is sacred** → **three-section footer** → **docs describe current state, not plans** → **`/commit-prep` before any commit outside `.plans/`, and before any merge commit** → **capacity limits are a scheduling problem** (checkpoint, reroute to a model that clears the fitness floor, wait, or stop; see [capacity routing](/capacity-routing)) → **prefer `anchor` for the plan loop** (`anchor work`, `anchor review`, `anchor draft`; `work_once.py` is the fallback; probe once per session; a runtime failure files a bug plan and falls back in-session; one critic engine) → **surface the best-fit skill** once.

- Force risk enumeration before the plan ("list 3 ways this could go wrong") — surfaces the reasoning Grok skips.
- **One task spec per session.** Restart instead of accumulating context; instruction decay makes long Grok sessions untrustworthy.
- Architecture and security-adjacent steps are marked `Route to: bigger model` in the plan — Grok doesn't decide these alone.

## Grok 4.6 (and 4.5) (reviewed 2026-08-12)

Prefer **Grok 4.5** for lighter/cheaper mid (file-scoped execute, terminal/CLI); **Grok 4.6** for sustained multi-step agent work. Priority tokens: `grok:4.5`, `grok:4.6`. Play to terminal/CLI and multi-step loops; decompose repo-scale issues to file-scoped specs. Base catalog tier is **mid**. A **reported** `reasoning_effort` sets **effective** Preferred tier (`low`→mid, `medium`/`high`→reasoner, `xhigh`→frontier on 4.6; 4.5 `xhigh` coerces to high → reasoner). Omitted effort stays mid. TUI: **`/effort low|medium|high|xhigh`**; CLI/headless: **`--effort low`**. Before [**`/work`**](/skills/work) burns high effort on mid plans, probe for a cheaper local/fleet executor (`scripts/endpoints.yaml`); if none are reachable, emit the effort command rather than a dead stop. Community-reported tool-use flakiness `(unverified)` makes external verification load-bearing. Dual-axis, bidirectional fit: too hard → `SUGGEST-ESCALATE:`; clear over-tier → `SUGGEST-DOWNGRADE:`; specialty mismatch → `SUGGEST-REROUTE:`. Mid is a floor Grok clears — do not skip file-scoped `mid` plans because Preferred also names a stronger product. Reported `high` *does* make Grok effective reasoner (skips mid-only Preferred).

If MCP is available, connect `anchor-prompts` and call `tune_prompt` on any vague task before starting, and `preflight_check` before executing any spec.

## Tracked plans

Scaffold installs [**`/draft`**](/skills/draft), [**`/work`**](/skills/work), [**`/review`**](/skills/review), [**`/audit`**](/skills/audit), [**`/deploy`**](/skills/deploy), [**`/optimize`**](/skills/optimize), [**`/fleet-watch`**](/skills/fleet-watch), [**`/install-anchor`**](/skills/install-anchor), [**`/anchor`**](/skills/anchor), [**`/local-models`**](/skills/local-models), and the release trio [**`/tag`**](/skills/tag), [**`/push`**](/skills/push), [**`/release`**](/skills/release).

`/work` has **two finish workflows**: human-assisted → `review-needed/` (human `/review` Approve merges feature→`dev` then → `completed/`), or autonomous/cloud → critic **ACCEPT** then `completed/` on `feature/<slug>` + PR. `/work` merges only on the operator's in-session culmination answer, scoped, `dev` only; `main` moves only through `/review`'s promotion survey. A frontier Grok session may act as temporary coordinator when the Preferred orchestrator is unset.

## /commit-prep

**Required before any commit that touches a path outside `.plans/`, and before any merge commit.** A commit whose paths are *entirely* under `.plans/` — a lane move, review notes, a `## Handoff` line — takes the **light path**: state what moved and why, then commit; no CHANGELOG, no blog, no test run. Agents run `/commit-prep` (discover this project’s tests/CI; CHANGELOG; blog-if-warranted — no Docusaurus required). **Prep only** — does not commit. After a green prep, [**`/work`**](/skills/work) / standing rules cover feature-branch commit (worktree preferred; merge to `dev` only via `/work`'s culmination answer + scoped gate; never to `main`).
