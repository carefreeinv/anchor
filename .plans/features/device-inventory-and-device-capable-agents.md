# Plan: Device inventory and a `physical` role that compatible agents can claim

- **Value:** high
- **Priority:** P2
- **Slug:** device-inventory-and-device-capable-agents
- **Preferred models:** reasoner, coding-agent
- **Depends on:** none

## Likely touch points

- `scripts/plan_select.py: AGENT_ASSIGNEE_TOKENS, is_agent_assignable(), PlanRecord` — new `physical` assignee
- `scripts/plan_fit.py`, `scripts/work_once.py`, `scripts/plan_board.py`, `scripts/anchor_ops.py` — callers of the assignee check (confirm in Step 1)
- `scripts/device_inventory.py` — new: inventory store (local SQLite + remote server client)
- `anchor/physical-agents.md` + docs mirror — new: the physical-agent spec and safety guide
- `anchor/templates/plan.md` — document `Assignee: physical`
- `anchor/cli.md` + `docs/docs/tooling/plan-verbs.md` — `anchor devices`
- `CHANGELOG.md`

## Progress

- [ ] Step 1: Trace assignee/claim paths; fix the role term and the inventory server protocol
- [ ] Step 2: Write the physical-agent spec (contract + safety requirements)
- [ ] Step 3: Inventory store: schema + local SQLite backend, tag definitions enforced
- [ ] Step 4: Remote inventory server + client, same API
- [ ] Step 5: `anchor devices` CLI
- [ ] Step 6: `Assignee: physical` — skipped by ordinary agents, claimable by physical agents
- [ ] Step 7: Docs, plan template, CHANGELOG
- [ ] Done when holds

## Goal

Operators who own automatable hardware (e.g. robot arm `arm-1` on `bench-7`) can keep an
**inventory** of it in a database, local or on a separate server. Every device capability is a
**tag** that refers to a **tag definition**. A plan that needs physical work is assigned to the
**`physical` role**, not to a person, a device or a particular agent. Any agent built to
Anchor's **physical-agent spec** may claim such a plan once it has decided for itself, from the
plan and the inventory, that it is qualified. Ordinary software agents never claim it. Anchor
ships the spec and its safety requirements. Building the robotics agent is out of scope.

## Decisions (operator, 2026-12-05)

1. **Inventory storage:** a database that runs locally or on a separate server. Same schema and
   API either way. Default backend: SQLite, file per machine. Remote: a small server speaking the
   same API. Protocol and auth are fixed in Step 1.
2. **Capabilities are tags.** Each tag on a device must name an existing **tag definition**
   (name + description, optionally a device kind). An undefined tag is refused.
3. **Role, not agent:** physical plans use `- **Assignee:** physical`, not a named agent like
   `agent-5`. Agents that can control hardware decide for themselves whether they can work the
   plan. (`physical` is the working term; Step 1 may pick a better single word before code lands.)
4. **No matching in Anchor.** Plans don't name devices or required capabilities in a
   machine-checked header, and Anchor doesn't score fit for physical plans. Humans or agents
   judge their own qualification. Plans describe the work in prose, as today.
5. **Agent definition = spec.** Anchor publishes a spec (a document plus the CLI/JSON contract).
   Engineers build agents that comply with it. Anchor ships no agent and no bio registry.
6. **Unattended runs are allowed.** Robotics execution lives outside Anchor. The spec is strongly
   opinionated about the safety systems a compliant agent **must** have.

## Context read

- `scripts/plan_select.py` (read 2026-12-05): `Assignee:` has two meanings today. Absent or an AI
  token (`AGENT_ASSIGNEE_TOKENS`) means any agent may claim; anything else is a named person, and
  `is_agent_assignable()` returns False. Pickers and `plan_board.py` use that check. `physical`
  would currently parse as a *person*, which is the safe default: no agent claims it.
- Fit (`classify_fit`, `Worker(name, tier)`) is tier + model name only. Physical plans bypass it
  (Decision 4).
- No SQLite or inventory code exists in `scripts/` today. `endpoints.yaml` has no device notion,
  and that stays (Decision 5).
- Related backlog: `features/human-task-service-providers.md` (another kind of executor that is
  not an ordinary agent; share the role-assignee mechanism if both ship) and
  `features/ai-pcb-product-lifecycle-support.md` (an assembly consumer).

## Depends on (detail)

- none. Coordinate the role-token mechanism with `human-task-service-providers`.

## Constraints

- **Ordinary agents never claim a `physical` plan,** with or without `--no-fit-check`. Only a
  worker that declares the physical role per the spec may claim it. Humans still can.
- Plans without `Assignee: physical` behave exactly as today. `Assignee: human`/a name keeps its
  meaning.
- Anchor sends no motion commands and imports no robotics libraries.
- The inventory holds no secrets. Server tokens come from env/.env.
- Python 3.10+. `sqlite3` and `http.server` from the stdlib, no new dependencies.
- Docs describe shipped behavior only: the spec page documents the contract once it ships.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Trace every caller of `is_agent_assignable()` and the claim/lease path. Choose the role term. Fix the inventory API (operations, JSON shapes) and the remote protocol (HTTP+JSON, bearer token from env). Record all of it under `## Decisions` | this plan | Decisions extended; no code | reasoner |
| 2 | Write `anchor/physical-agents.md` + docs mirror: discovery (`anchor work --list --json --role physical`), self-assessment (record a short qualification note on the plan at claim), claim/lease/heartbeat/finish, inventory reads, device reservation, failure reporting; **safety requirements** (below) as MUST/SHOULD | `anchor/physical-agents.md`, `docs/docs/physical-agents.md` | docs-sync stamped; reviewed by a critic for clarity and safety completeness | reasoner |
| 3 | `scripts/device_inventory.py`: schema (locations, devices, tag definitions, device tags, reservations); SQLite backend; undefined tag refused; reservation = one holder per device | `scripts/device_inventory.py`, `tests/test_device_inventory.py` | tests: CRUD, undefined-tag refusal, duplicate ids, reservation conflict | mid |
| 4 | Remote backend: stdlib HTTP server exposing the same API, plus a client selected by config (`ANCHOR_INVENTORY_URL` or a local path). Token auth | `scripts/device_inventory.py`, server module, tests | tests: same suite passes against local and against a test server | mid |
| 5 | `anchor devices` verb: list/show/add/tag/define-tag/reserve/release, `--json` | `scripts/anchor_ops.py`, `scripts/anchor_cli.py`, tests | CLI tests | mid |
| 6 | `Assignee: physical` (Step 1 term): ordinary pickers skip it; a worker declaring the physical role (`--role physical` on `anchor work` / `work_once.py`) may list and claim it; the claim requires a qualification note | `scripts/plan_select.py`, pickers per Step 1 | tests: plain agent skips (also `--no-fit-check`); physical-role worker claims; human assignee unchanged | mid |
| 7 | Plan template header doc; `anchor/cli.md` + mirror for `anchor devices` and `--role`; CHANGELOG | `anchor/templates/plan.md`, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `pytest -q tests`, `ruff check .`, `python3 scripts/check_docs_sync.py` | mid |

### Safety requirements the spec states (Step 2 starting list)

A compliant physical agent **MUST**:
- Put a **task firewall** between the language model and the controller. The controller executes
  only skills/programs it has already been trained and validated on. Free-form motion, raw joint
  commands or code generated at run time never reach the hardware.
- Keep a **hardware e-stop** that is independent of software, and stop on loss of heartbeat.
- Enforce **workspace, speed and force limits** in the controller, not only in the planner.
- Check **human presence** (or a guarded cell) before motion when the device is not fenced.
- **Refuse when uncertain:** an unknown part, pose, tool or a failed perception check means stop
  and report, not improvise.
- Rehearse new task sequences in **simulation or dry-run** before the first live run.
- Keep an **audit log** of every command executed against the device, linked to the plan.
- Reserve the device in the inventory before moving it, and release it after.

It **SHOULD**: isolate the controller on its own network segment; deny inbound control from
anything but the agent; prefer degraded-safe states (hold, retract) over completion.

## Risks

| Risk | Mitigation |
|------|------------|
| A non-compliant agent claims a physical plan | Only workers that declare the role can claim it; the claim records the agent id and its qualification note; the spec states compliance is the agent builder's responsibility |
| Overconfident self-assessment | Spec requires refusal under uncertainty; qualification note is auditable on the plan; humans review in `/review` |
| Remote inventory unreachable mid-run | Agents must hold a reservation before motion; an unreachable store means no new claims |
| `physical` collides with someone's username | Step 1 decides the reserved term and documents it as reserved |

## Escalation triggers

- Anchor would need to send motion commands or validate controller firmware → stop; out of scope.
- The remote inventory needs multi-tenant auth or user management → stop and re-plan.

## Done when

- [ ] An operator can define tags, add `arm-1` at `bench-7` with defined tags, and list it, against a local DB and against a remote server
- [ ] An undefined tag is refused
- [ ] A plan with `Assignee: physical` is skipped by ordinary agents (also under `--no-fit-check`) and claimable by a worker declaring the physical role, with a qualification note recorded
- [ ] A device can be reserved by one holder at a time
- [ ] The physical-agent spec, including its safety requirements, is published in `anchor/` and on the docs site
- [ ] Plans without the role behave exactly as before
- [ ] Full suite, ruff, docs-sync green; CHANGELOG describes the shipped behavior

## Change map

```yaml
version: 1
changes:
  - id: C1
    path: scripts/device_inventory.py
    action: add
    why: "Inventory store: schema, SQLite backend, remote client, tag enforcement"
    steps: [3, 4]
  - id: C2
    path: anchor/physical-agents.md
    action: add
    why: "Physical-agent spec and safety requirements"
    steps: [2]
  - id: C3
    path: docs/docs/physical-agents.md
    action: add
    why: "Docs mirror of the spec"
    steps: [2]
  - id: C4
    path: scripts/plan_select.py
    symbol: AGENT_ASSIGNEE_TOKENS
    action: modify
    why: "Keep the physical role out of the any-agent set; add the role token"
    steps: [6]
  - id: C5
    path: scripts/plan_select.py
    symbol: is_agent_assignable
    action: modify
    why: "Distinguish the physical role from a named human"
    steps: [6]
  - id: C6
    path: scripts/plan_select.py
    symbol: PlanRecord
    action: modify
    why: "Record whether a plan is assigned to the physical role"
    steps: [6]
  - id: C7
    path: anchor/templates/plan.md
    action: modify
    why: "Document Assignee: physical"
    steps: [7]
  - id: C8
    path: anchor/cli.md
    action: modify
    why: "Document anchor devices and --role physical"
    steps: [7]
  - id: C9
    path: docs/docs/tooling/plan-verbs.md
    action: modify
    why: "Mirror of anchor/cli.md"
    steps: [7]
```
