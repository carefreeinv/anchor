---
audience: advanced
sidebar_position: 3
---

<!-- synced-from: mcp/model-fleet/README.md @ ced0b798cb6d8c9ef596f0d589062b8458b3887d -->
<!-- synced-from: mcp/anchor-prompts/README.md @ 8bc9f0807b37234758877f8331fa90ccde11e32c -->
<!-- synced-from: mcp/project-orchestrator/README.md @ c215e8face2be1508b0f4b55135e98f62a22a7ee -->

# MCP servers

Three stdio servers ship in `mcp/`, installable into Claude Code, Grok Build (if MCP-capable), or any MCP client:

- **anchor-prompts** — makes a lesser model *behave* (doctrine, templates, preflight)
- **model-fleet** — makes a frontier model *delegate* to OpenAI-compatible endpoints
- **project-orchestrator** — binds to **one project** and exposes a **limited** `.plans/` surface (list/claim/complete, deps suggest, stale warnings)

```mermaid
flowchart LR
  agent["Coding agent"]
  ap["anchor-prompts<br/>doctrine · templates · preflight"]
  mf["model-fleet<br/>delegate · health"]
  po["project-orchestrator<br/>.plans list · claim · complete"]
  hw["Local / NIM endpoints"]
  plans["Project .plans/"]

  agent <--> ap
  agent <--> mf
  agent <--> po
  mf --> hw
  po --> plans
```

Until a Preferred orchestrator is set for a project, a frontier session may act as temporary coordinator (see [CLI — Preferred orchestrator](/tooling/cli#preferred-orchestrator-per-project)).

## Supported SDK versions

The servers work against **both** MCP Python SDK majors: `mcp[cli]>=1.2.0,<3`.

SDK 2.0 removed `mcp.server.fastmcp` and renamed `FastMCP` to `MCPServer`. Because
the decorator surface (`tool`, `prompt`, `resource`) and `run()` are unchanged
across the rename, each server resolves the class once at import and works either
way — so a fresh install gets 2.x and an operator pinned to 1.x is not broken.

Install with the bound, not bare:

```bash
pip install "mcp[cli]>=1.2.0,<3" requests pyyaml
```

That range is what the servers **support**, and it is what their `pyproject.toml`
files declare. Anchor's own CI pins a single major (`requirements-dev.txt`) so a new
SDK release cannot turn a blocked push red with no code change — and a separate
weekly `sdk-unpinned` job resolves the real range and imports every server against
it, so the detection is kept as a signal rather than traded away.

:::note If `mcp` seems missing
This repository has its own top-level `mcp/` **directory**. It has no
`__init__.py`, so it is only a PEP 420 namespace *portion* — an installed `mcp`
package found later on `sys.path` still wins, and running from the repo root with
the SDK installed resolves the real package normally.

It matters only when the SDK is **not** installed: from the repo root the
directory turns the honest `No module named 'mcp'` into the more confusing
`No module named 'mcp.server'`. If you see that, install the SDK — do not go
looking for a path problem.
:::

## anchor-prompts

The discipline as callable tools, so weak models fetch structure instead of having to remember it:

- `get_doctrine` / `get_system_prompt(model)` / `get_template(name)` — the doctrine, mythos-core (or per-model variant), and the four templates
- `tune_prompt(rough_task)` — cheap-model spec rewriting via the fleet
- `preflight_check(task_spec)` — **deterministic** gate: missing sections or unresolved TODOs → "do not execute." This is the check small models always skip, done in code where it can't be skipped.
- Prompt scaffolds: `plan_task(goal)`, `critique_work(spec, work)`

## model-fleet

The delegation arm of the orchestrator pattern:

- `delegate(task_spec, role, thinking)` — ship a self-contained spec to the right tier; output format-gated on return
- `delegate_parallel_review(task_spec, work)` — two independent critics must agree; disagreement → HOLD (the Space-1 verify-twice rule, available everywhere)
- `list_fleet` — capped one-line-per-endpoint summary (name, tier, context size, capability phrase) + role routing; no `base_url`/model/quirk detail
- `lookup_endpoint(name)` — full non-secret detail for one endpoint, on demand only
- `fleet_health` — reachability sweep

## project-orchestrator

**Per-project** limited plan coordinator (`mcp/project-orchestrator/`). One server process is bound to one project root (`--project` or `.anchor/mcp.yaml`). Tools only touch that tree’s `.plans/` — no promote, no plan-file writes, no MCP-initiated git push.

| Cap | Tools (v1) | Notes |
|-----|------------|--------|
| L0 | `project_info`, `plans_list`, `plan_read`, `conventions_get`, `plans_inventory_for_deps`, `plans_stale_report` | stale/tier-gap warnings are warn-only |
| L0.5 | `plans_suggest_dependencies` | heuristic token overlap; **propose only** (no LLM) |
| L1 | `plans_claim`/`work_claim`, `plans_release`/`work_return`, `plans_complete`/`work_complete`, `work_finish`, `draft_create`, `review_prepare` | complete is **move only**; `work_finish` uses the finish-gate; `review_prepare` never merges |

Toolsets are **role-scoped** (`scripts/roles.py`): start the server with `--role planner` or `--role critic` and the L1 lifecycle tools are never registered — the session cannot see them (deny by omission, not refusal). `--role executor` or no `--role` keeps the full surface. Role scoping hardens the orchestrated path only; a session without the server is bound by prompt doctrine alone.

Uses the same `plan_select` / `plan_lease` rules as [`/work`](/skills/work) and `work_once` — including auto-refusing a claim on a plan with a human **Assignee** (a person completes it; agents may still edit its body). Use a **distinct** `--agent-id` from fleet_watch timers. Full matrix and registration examples: `mcp/project-orchestrator/README.md`.

```bash
claude mcp add anchor-prompts -- python /abs/path/mcp/anchor-prompts/server.py
claude mcp add model-fleet   -- python /abs/path/mcp/model-fleet/server.py
claude mcp add myapp-orch -- python /abs/path/mcp/project-orchestrator/server.py \
  --project /abs/path/to/myapp --agent-id cursor-mid-1 --tier mid
```

<!-- BEGIN generated ops catalog — scripts/gen_ops_tables.py --write -->

## Operations catalog (CLI/MCP parity)

The table below is generated from `anchor_ops.REGISTRY` (`scripts/gen_ops_tables.py --write`; `--check` runs in tests and CI). `anchor ops --json` prints the same catalog as JSON, and the project-orchestrator MCP server serves it as the `anchor://operations` resource — `tests/test_cli_mcp_parity.py` fails if the transports disagree. Structure only: no plan contents, no paths, no secrets.

| Operation | Mutates | Requires | MCP disposition |
|-----------|---------|----------|-----------------|
| `plans.list` | no | — | exposed as `plans_list` |
| `plans.board` | no | — | not-exposed: TTY/passthrough |
| `ops.catalog` | no | — | exposed: anchor://operations resource |
| `models.list` | no | — | not-exposed: fleet server, not this one |
| `models.nick` | yes | — | not-exposed: mutates overlay |
| `work.list` | no | — | exposed as `work_list` |
| `work.heartbeat` | yes | — | exposed as `work_heartbeat, plans_heartbeat` |
| `work.finish` | yes | — | exposed as `work_finish` |
| `work.complete` | yes | — | exposed as `work_complete, plans_complete` |
| `work.return` | yes | — | exposed as `work_return, plans_release` |
| `work.claim` | yes | model | exposed as `work_claim, plans_claim` |
| `review.list` | no | — | exposed as `review_list` |
| `review.promote` | yes | operator | not-exposed: lands mainline |
| `review.review` | yes | operator | prepare-only: review_prepare |
| `draft.list` | no | — | exposed as `draft_list` |
| `draft.create` | yes | model | exposed as `draft_create` |
| `draft.promote` | yes | — | not-exposed: operator |
| `fleet-watch.status` | no | — | not-exposed: host/systemd |
| `fleet-watch.list` | no | — | not-exposed: host/systemd |
| `fleet-watch.once` | yes | harness | not-exposed: host/systemd |
| `fleet-watch.emit` | no | harness | not-exposed: host/systemd |
| `fleet-watch.write` | yes | operator | not-exposed: host/systemd |
| `fleet-watch.install` | yes | operator | not-exposed: host/systemd |
| `watch.tick` | yes | model | not-exposed: land/promote/release standing flags |
| `watch.loop` | yes | model | not-exposed: land/promote/release standing flags |
| `release.report` | no | — | not-exposed: operator |
| `release.ship` | yes | operator | not-exposed: tags; never merges |

Exit codes: `0` done · `1` nothing to do · `2` usage/hard error · `3` an operator answer (or harness step) is required

<!-- END generated ops catalog -->
