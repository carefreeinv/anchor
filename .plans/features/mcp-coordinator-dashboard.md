# Plan: Local MCP coordinator dashboard webserver

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work.
     Human promotes to features/ when scoped for implementation. -->

- **Value:** medium
- **Priority:** P3
- **Slug:** mcp-coordinator-dashboard
- **Preferred models:** mid, Grok 4.5, Claude Sonnet 5
- **Depends on:** `project-orchestrator-mcp` (`.plans/drafts/project-orchestrator-mcp.local.md` → promote/ship first)
- **Release:** fleet-infra

## Goal

Add a **simple local webserver** to Anchor that discovers **running local MCP coordinator servers** (the per-project limited orchestrator MCP), **polls only their exposed monitoring surfaces**, and renders a **snazzy dashboard** of task/plan completion stats.

**Hard rule:** the dashboard must **not** read `.plans/`, leases, or other project files directly for progress. If no coordinator is registered / reachable, the UI shows **empty / offline**—not a filesystem fallback.

## Dependencies

| Prerequisite | Why |
|--------------|-----|
| **`project-orchestrator-mcp`** | Defines the coordinator process, plan lifecycle tools, and **must** expose a pollable stats/progress API the dashboard consumes |
| Coordinator **running** for a project | Dashboard only visualizes what active servers report |

**Do not implement or promote this plan until** the project-orchestrator MCP has:

1. Shipped (or is ready in the same stack) with a documented **progress/stats** contract  
2. A discovery/registration story so the dashboard can find local instances  

Cross-link: update that plan’s Done when / Phase to include stats exposure (see Related).

## Context read

- `.plans/drafts/project-orchestrator-mcp.local.md` — **blocking** dependency; limited orchestrator MCP
- `mcp/model-fleet/`, `mcp/anchor-prompts/` — **not** plan coordinators (no dashboard dependency)
- `scripts/fleet_watch.py` — may start workers that *use* coordinators; dashboard still only talks to coordinators
- Docs Docusaurus site — **separate** product surface

## Why this exists

Operators with multiple project MCP coordinators need a glass pane of **what those servers report**—claims, completions, errors—without the dashboard inventing a second progress model by scanning disk.

| Anti-pattern (forbidden) | Required |
|--------------------------|----------|
| Dashboard `ls` / read `.plans/` for counts | Poll coordinator `stats` / progress API only |
| Infer status when MCP is down | Show coordinator offline / none registered |
| Dual sources of truth (FS vs MCP) | Single source: exposed coordinator interfaces |

## Constraints

- **Depends on project-orchestrator-mcp** — blocked until that plan’s stats + registry surface exists
- **Monitor-only via MCP coordinators:** no direct `.plans/` / lease / audit-file reads in the dashboard process
- **Local-first / loopback default** (`127.0.0.1`); no public bind without explicit flag
- **Read-only UI** toward coordinators (call stats tools/HTTP only; no claim/complete/promote from dashboard in v1)
- **Python 3.10+**; light server (stdlib or minimal framework); snazzy static SPA assets without mandatory Node build
- Empty state when zero coordinators are active is a **success case**, not a bug
- Tests: mock coordinator stats endpoints; never require a real `.plans/` tree for dashboard unit tests

## Conventions

Dashboard under `scripts/dashboard_server.py` (or `dashboard/`). Discovery config under `~/.config/anchor/` as defined by the coordinator registry. SOLID modules; no deep inheritance.

---

## Data path (only)

```mermaid
flowchart LR
  coord1["project-orchestrator MCP<br/>project A"]
  coord2["project-orchestrator MCP<br/>project B"]
  reg["local registry<br/>written by coordinators on start"]
  dash["dashboard :8787"]
  ui["browser"]

  coord1 -->|"register + expose stats"| reg
  coord2 -->|"register + expose stats"| reg
  dash -->|"discover"| reg
  dash -->|"poll stats only"| coord1
  dash -->|"poll stats only"| coord2
  ui --> dash
```

If the registry is empty or every stats endpoint is down → dashboard cards show **No active coordinators** / **Unreachable**.

### What the coordinator must expose (contract; owned by dependency plan)

Minimum for this dashboard (implement on the MCP side, not re-derived here):

1. **Registration drop** on start/stop, e.g. `~/.config/anchor/coordinators/<id>.json`:  
   `{ "project", "agent_id", "stats_url" | "mcp_transport", "pid", "started_at" }`
2. **Pollable progress surface** (pick one in the MCP plan; dashboard consumes whatever is documented):
   - **Preferred:** loopback HTTP `GET /stats` (or SSE) returning the stats schema below  
   - **Alternative:** MCP tool `coordinator_stats` only if dashboard uses a **local MCP client** to each registered server—not browser-direct stdio  
3. Stats payload sufficient for UI cards (lane counts, open claims, recent completions, error/escalation counters)—**computed by the coordinator**, which already owns plan paths
4. **`stale_warnings[]`** from the coordinator (age + Preferred models + cause such as
   `tier_gap` / missing small·mid·frontier capacity / expired lease / unmet deps)—dashboard
   **renders** these; it does **not** re-derive staleness from disk

Dashboard must not “help” by computing the same numbers from disk if the coordinator omits fields—show partial/unknown.

---

## Paths (revised)

### Path A — Registry + poll coordinator stats URLs **(recommended)**

Dashboard discovers coordinators from registry; HTTP-polls each `stats_url`.

**Pros:** Clear dependency; browser-friendly; no FS dual truth. **Cons:** Requires MCP plan to ship HTTP (or bridge) stats.

### Path B — Dashboard embeds MCP client to each registered stdio server

Call `coordinator_stats` tool over stdio.

**Pros:** No extra HTTP on MCP. **Cons:** stdio often single-client (fights IDE); process mgmt harder. Use only if HTTP stats are rejected in the MCP plan.

### Path C — Filesystem-first dashboard

**Rejected** by product decision: progress monitoring is MCP-only.

---

## Recommended phases (after dependency ships)

### Phase 0 — Gate

Confirm project-orchestrator MCP: registration + stats contract documented and implemented (or same PR stack). **Stop if missing.**

### Phase 1 — Discovery + poll client

1. Read coordinator registry  
2. Poll each stats endpoint (timeout, mark down)  
3. Aggregate multi-coordinator summary in memory  
4. Unit tests with **mock HTTP stats servers** only  

### Phase 2 — Webserver + snazzy UI

1. `GET /` SPA; `GET /api/coordinators`; `GET /api/summary`  
2. Cards: active coordinators, in-progress claims, completed (as reported), blocked/ambiguous **as reported by MCP**, offline list  
3. Auto-refresh 3–10s  
4. Empty-state design when none running  

### Phase 3 — Polish

1. Sparklines from coordinator-provided history fields if present  
2. Deep-link to project path as string only (from stats), not by scanning disk  
3. Docs + optional user-systemd unit for the dashboard process  

### Non-goals (v1)

- Reading `.plans/` or `.leases/` from the dashboard process  
- Multi-user auth / remote hosting  
- Mutating plans via UI  
- Treating `model-fleet` / `anchor-prompts` as progress sources  
- Implementing the coordinator MCP itself  

---

## Stats schema (consumed from coordinator; illustrative)

```json
{
  "project": "/abs/path",
  "coordinator_id": "…",
  "ts": "2026-07-08T12:00:00Z",
  "lanes": {
    "bugs": 2,
    "features": 5,
    "in_progress": 1,
    "ambiguous": 0,
    "blocked": 1,
    "drafts": 3,
    "completed": 12
  },
  "leases": [
    {"plan": "in-progress/foo.md", "agent_id": "mid-1", "age_s": 120, "origin": "features/foo.md"}
  ],
  "completed_recent": [{"name": "2026-07-08-bar.md", "mtime": "…"}],
  "errors_recent": []
}
```

All fields **originating from the coordinator’s own accounting**.

## Steps (when promoted — only after dependency ready)

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 0 | Gate: project-orchestrator MCP stats + registry contract exists | dependency plan / code | checklist against dependency Done when | mid |
| 1 | Registry discovery + stats poll client (mock servers) | `scripts/` dashboard package | pytest mocks; offline when empty | mid |
| 2 | HTTP dashboard server + `/api/*` | same | curl; empty state | mid |
| 3 | Snazzy UI: cards, tables, refresh, multi-coordinator | static assets | manual browser vs mocks | mid |
| 4 | Docs: depends-on note, how to run with coordinators up | `docs/`, CHANGELOG | read-through | small |
| 5 | Optional: user timer unit for dashboard process | docs | unit starts | small |

## Risks

| Risk | Mitigation |
|------|------------|
| Dependency not shipped | Do not start implementation; keep this draft blocked |
| Stdio-only MCP | MCP plan must add HTTP stats or shared registry protocol |
| Stale registry entries | Heartbeat / pid liveness check; mark dead |
| Operators expect FS view | Document empty state; no silent FS fallback |
| Scope creep | Read-only poll of coordinator stats only |

## Escalation triggers

- Coordinators refuse HTTP and force multi-stdio attach → reasoner / human  
- Cross-host discovery → security review  

## Done when

- [ ] **Dependency** project-orchestrator-mcp provides registry + pollable progress  
- [ ] Dashboard shows stats **only** from reachable coordinators  
- [ ] Zero coordinators → explicit empty/offline UI (no fabricated FS stats)  
- [ ] Multi-coordinator summary with auto-refresh  
- [ ] UI polished enough to demo  
- [ ] Tests use mocks of coordinator stats—not fixture `.plans/` trees as the progress source  
- [ ] Docs state the hard dependency and data path  

## Open questions

1. Stats transport: HTTP `/stats` vs MCP tool-only? **Prefer HTTP on loopback.**  
2. Dashboard default port: `8787`?  
3. Registry path: `~/.config/anchor/coordinators/*.json`?  
4. Should `model-fleet` ever appear? **No** for plan progress (unless it later becomes a true plan coordinator).  

## Suggested defaults

| Q | Default |
|---|---------|
| 1 | Loopback HTTP `/stats` from each coordinator |
| 2 | `127.0.0.1:8787` |
| 3 | `~/.config/anchor/coordinators/*.json` |
| 4 | Project-orchestrator only |

## Related plans

- **`project-orchestrator-mcp`** (required predecessor) — must expose progress/stats + registration for this plan to be implementable  
- Fleet workers / `/fleet-watch` — may drive work *through* coordinators; not alternate progress feeds  

## Non-goals (this draft)

- Implementing the dashboard before the MCP coordinator  
- Filesystem-based progress monitoring  
- Promoting this plan while its dependency is still draft/unfinished  
