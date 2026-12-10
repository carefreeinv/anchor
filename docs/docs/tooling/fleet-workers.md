---
sidebar_position: 3
sidebar_label: Fleet workers
---

# Multi-agent fleet workers

Configure several agents—with **different model capabilities**—to watch a project’s **`.plans/`** tree and pull only the plans they are fit to complete (and whose **Depends on** are met). This is the headless companion to interactive [**`/work`**](/skills/work): same selection rules — lane, then **`Priority`** (`P1` … `P100`, lower number first, default `P2`) then `Value`, then model-fit and dependencies; no central assigner; no daemon baked into `/work` itself.

**Operator shortcut:** `anchor fleet-watch --project <root> --status` inspects the tree; `--emit systemd --worker …` prints units; `--install-user` writes them after a TTY confirm. In a coding agent, [**`/fleet-watch`**](/skills/fleet-watch) is the same flow.

## What you are building

```mermaid
flowchart TB
  planners["Humans / planner agents<br/>write .plans/drafts/"]
  ready[".plans/bugs|features/*.md<br/>path = ready · Preferred models = who may run"]
  small["small worker<br/>agent-id=… · work_once"]
  mid["mid worker<br/>agent-id=… · work_once"]
  reasoner["reasoner worker<br/>agent-id=… · work_once"]
  ip[".plans/in-progress/*.md<br/>only claiming agent continues"]
  done[".plans/completed/<br/>when Done when holds"]

  planners -->|"human only: move to ready"| ready
  ready -->|"each worker watches .plans/ (inotify) and heartbeats"| small
  ready --> mid
  ready --> reasoner
  small -->|"claim: mv + lease"| ip
  mid -->|"claim: mv + lease"| ip
  reasoner -->|"claim: mv + lease"| ip
  ip -->|"git mv · others ignore foreign in-progress"| done
```

**Pull, don’t push.** Every worker decides “is there a plan *I* should take?” using its own tier and name. There is no shared job server that assigns work to models.

## Prerequisites

1. Project has a **`.plans/`** tree (scaffold creates it): `bugs/`, `features/`, `in-progress/`, `ambiguous/`, `blocked/`, `review-needed/`, `drafts/`, `completed/`.
2. Plans that should run live under **`bugs/`** or **`features/`** only (then claim → `in-progress/`). Path is authoritative—see [`.plans/README`](https://github.com/carefreeinv/anchor/blob/main/anchor/scaffold/plans/README.md) and [doctrine](/doctrine).
3. Each plan header includes **Priority**, **Preferred models**, and **Depends on** (slugs or `none`), e.g.:

   ```markdown
   - **Value:** medium
   - **Priority:** P2            # P1 … P100, lower first; default P2; orders within a lane
   - **Preferred models:** mid, Grok 4.5, Qwen3 32B
   - **Depends on:** other-slug   # or `none` after checking existing plans
   ```

4. Fleet tooling available under `.anchor/scripts/` in a fleet-scaffolded project (or `scripts/` in the Anchor repo itself): `work_once.py`, `plan_select.py`, `plan_lease.py`, optionally `orchestrate.py` + `endpoints.yaml`.
5. Unique **`--agent-id`** per concurrent worker so `in-progress/` ownership is clear; never execute a plan under `in-progress/` you did not move there.
6. Workers **skip** plans with unmet **Depends on** (dependency still open / not completed).
7. **Preferred orchestrator** for the project (who plans, coordinates, and analyzes cross-plan deps—not every swarm node):

   ```bash
   # Existing project (one command)
   anchor /path/to/project --set-orchestrator claude:opus

   # Or edit .anchor/conventions.md → **Preferred orchestrator:** `claude:opus`

   # Defaults for new scaffolds
   ./config.sh --platform claude,local:qwen3 --orchestrator claude:opus --model-priority local,claude:sonnet,claude:opus
   ```

   If **unset**, a frontier/near-frontier interactive session may act as **temporary coordinator** (`TEMPORARY-COORDINATOR: …`). Mid/small/local workers must not self-appoint—escalate. Durable MCP coordinators (when installed) are separate from these pull workers; a dashboard monitors coordinators only via their exposed stats APIs.

## Capability tiers

Workers declare a **fit tier** that matches plan Preferred-models vocabulary:

| Fit tier | Typical models / registry tiers | Takes plans preferred for… |
|---------|----------------------------------|----------------------------|
| `small` | Haiku, [Qwen3](https://qwen.readthedocs.io/en/latest/getting_started/quickstart.html) ≤8B, Nemotron on NVIDIA Build, swarm | `small` (and name matches) |
| `mid` | Sonnet-class, Grok 4.5, [Qwen3](https://qwen.readthedocs.io/en/latest/getting_started/quickstart.html) 32B, `executor` / `executor-heavy` | `mid` |
| `reasoner` | Opus-class, [R1 distill](https://huggingface.co/collections/deepseek-ai/deepseek-r1) | `reasoner` |
| `frontier` | Fable-class | `frontier` |

Registry mapping (`endpoints.yaml` → fit tier), used when you pass `--endpoint`:

| `endpoints.yaml` `tier` | Fit tier |
|-------------------------|----------|
| `swarm` | `small` |
| `executor`, `executor-heavy`, `detached` | `mid` |
| `reasoner` | `reasoner` |
| `frontier` | `frontier` |

Before claiming, a worker can triage read-only with `python plan_fit.py --endpoint <name> [--effort <current>]` — one `take:`/`skip:` line per ready plan with the reason, exit `1` when nothing fits it.

**Bare pick behavior** (same as `/work`):

- **good** / **unknown** fit → eligible (if **Depends on** met)  
- **overqualified** (e.g. frontier on `small`-only) → skip; leave for cheaper workers  
- **underqualified** (every **tier** the plan lists is above yours, e.g. small on `reasoner`) → skip; leave for stronger workers  
  - Only listed *tiers* gate. A stronger model *name* in **Preferred models** does not raise the floor, and a names-only list you miss classifies as **unknown** → eligible  
- **unmet Depends on** → skip; leave until dependency is completed  
- **human Assignee** (a name/username/email, or `human`) → skip; a person completes it (`--allow-assigned` forces a named claim)  

Override only when intentional: `--no-fit-check`, `--no-dep-check`, or a named `--slug` / `--path` (still **one** plan per pick; state mismatches).

## Configure one worker

Each worker process needs four things:

| Setting | Flag / source | Example |
|---------|---------------|---------|
| Project root | `--root` | `/home/ops/myapp` |
| Identity | `--agent-id` | `mid-h100-a` (unique per concurrent process) |
| Capability | `--tier` or `--endpoint` | `--tier mid` or `--endpoint h100-executor` |
| Model name (optional) | `--model` | improves Preferred-models **name** matching |

```bash
cd /path/to/project

# Inspect what this worker would see
python /path/to/anchor/scripts/work_once.py \
  --root . --list --tier mid --model "Qwen3-32B"

# Claim one eligible plan; print absolute path (outer agent executes)
python /path/to/anchor/scripts/work_once.py \
  --root . --once --tier mid --agent-id mid-h100-a

# Or claim and hand off to orchestrate.py
python /path/to/anchor/scripts/work_once.py \
  --root . --once --endpoint h100-executor \
  --registry /path/to/anchor/scripts/endpoints.yaml \
  --agent-id mid-h100-a --run
```

**Exit codes** (for monitors and systemd):

| Code | Meaning |
|------|---------|
| `0` | Listed OK, or claimed ≥1 plan |
| `1` | Nothing to do (empty ready lanes, no fit, or all claimed) |
| `2` | Hard error (no `.plans/`, blocked path, bad args) |

Treat **exit 1 as normal idle**, not failure—pollers should sleep and retry.

## Configure a multi-capability fleet

Give each capability its own **agent-id**, schedule, and (ideally) **worktree or clone** if workers write to the same git repo.

### 1. Register endpoints

```yaml
# scripts/endpoints.yaml (excerpt)
endpoints:
  - name: laptop-swarm
    tier: swarm
    base_url: http://127.0.0.1:8001/v1
    model: Qwen/Qwen3-8B

  - name: h100-executor
    tier: executor-heavy
    base_url: http://10.0.1.10:8000/v1
    model: Qwen/Qwen3-32B-FP8

  - name: h100-nemotron
    tier: reasoner
    base_url: http://10.0.1.11:8000/v1
    model: nvidia/llama-3.3-nemotron-super-49b-v1
```

### 2. One poller per capability

**Cron** (simple; one shot per tick):

```cron
# m h dom mon dow command
*/10 * * * *  cd /srv/myapp && python /opt/anchor/scripts/work_once.py --once --endpoint laptop-swarm   --agent-id swarm-cron    --registry /opt/anchor/scripts/endpoints.yaml >>/var/log/anchor-swarm.log 2>&1
*/5  * * * *  cd /srv/myapp && python /opt/anchor/scripts/work_once.py --once --endpoint h100-executor --agent-id mid-cron      --registry /opt/anchor/scripts/endpoints.yaml >>/var/log/anchor-mid.log 2>&1
*/15 * * * *  cd /srv/myapp && python /opt/anchor/scripts/work_once.py --once --endpoint h100-nemotron --agent-id reasoner-cron --registry /opt/anchor/scripts/endpoints.yaml >>/var/log/anchor-reasoner.log 2>&1
```

**systemd timer** (per worker unit):

```ini
# /etc/systemd/system/anchor-work-mid.service
[Unit]
Description=Anchor mid-tier plan pull (one shot)
After=network.target

[Service]
Type=oneshot
WorkingDirectory=/srv/myapp
User=anchor
ExecStart=/usr/bin/python3 /opt/anchor/scripts/work_once.py --once --tier mid --model Qwen3-32B --agent-id mid-unit
# Exit 1 = idle; do not mark the unit failed for empty backlog
SuccessExitStatus=0 1
```

```ini
# /etc/systemd/system/anchor-work-mid.timer
[Unit]
Description=Poll .plans for mid-fit work every 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Persistent=true

[Install]
WantedBy=timers.target
```

Enable with `systemctl enable --now anchor-work-mid.timer` (and parallel units for `small` / `reasoner` with different `--tier` and `--agent-id`).

**Outer coding agent** (Claude Code, Grok Build, etc.) on a machine that already has tools:

```bash
# Claim path only; agent loads the plan and runs /work steps itself
PLAN=$(python scripts/work_once.py --once --tier mid --agent-id grok-session-$$)
# exit 1 → sleep; exit 0 → $PLAN is absolute path under .plans/bugs|features
```

Interactive agents can still use **`/work`** in a human session; fleet pollers use **`work_once.py`**. Do not turn `/work` into a long-running daemon.

### 3. How “new eligible plans” appear

Workers do **not** watch `drafts/` or chat. Eligibility is entirely filesystem:

| Event | Who | Effect |
|-------|-----|--------|
| New file under `drafts/` | planner / human | **Not** executable; pollers ignore |
| Human `git mv` (or move) into `bugs/` or `features/` | human | Plan becomes ready on the next inotify poke (or heartbeat poll) |
| Header `Preferred models: small` | plan author | Only small-fit workers pick it on bare pull |
| Claim → `in-progress/` + lease | first claimer | Plan leaves ready lanes; **only that agent_id continues it** |
| Foreign `in-progress/` | other workers | **Ignore** — do not list as pickable, do not execute |
| Park → `ambiguous/` or `blocked/` | agent | Half-baked or cannot-fix; **not** auto-picked |
| Return → `bugs/`\|`features/` | agent | Release claim or unpark when ready again |
| `git mv` → `review-needed/` | owning executor, **human-assisted** finish when Done when holds | Leaves in-progress; **not** auto-picked; human **`/review`** → `completed/` or Needs Work → ready |
| `git mv` → `completed/` on `feature/<slug>` | owning executor, **autonomous** finish after critic **ACCEPT**, immediately before opening a PR | Never on **REVISE**. Never a merge. `pending_merges.py` treats this as completed awaiting merge |
| `git mv` → `completed/` after local merge | **human** via `/review` Approve, or `/work` culmination “merge to `dev` now” | Agents must not self-certify a merge |

So “monitor the project folder” means: **watch `.plans/bugs`, `.plans/features`, and `.plans/in-progress`** (inotify on Linux, long-poll heartbeat everywhere else), not the whole repository. `work_once.py --watch` is the durable loop; timers still fire a one-shot `--once` as a heartbeat. Prefer promoting drafts only when acceptance criteria and Preferred models are filled in.

Optional MQTT poke: when `ANCHOR_MQTT_URL` and `ANCHOR_MQTT_SITE` (or `ANCHOR_MQTT_PLANS_TOPIC`) are set, a local filesystem wake publishes to `anchor/v1/sites/{site}/plans/poke` so other hosts wake too. Unconfigured, the publisher is a no-op.

### 4. Isolation (git multi-writer)

Leases prevent two workers from **starting** the same plan; they do **not** give each worker its own `HEAD`. **One working tree ⇒ one branch tip.** Parallel code edits need separate checkouts.

| Pattern | When to use |
|---------|-------------|
| **Per-worker worktree (preferred)** | Parallel agents on the same repo — use `scripts/worktree_for_agent.py` |
| **One writer clone** | Single machine; all tiers share one checkout; only one process writes at a time |
| **Read-only claim + human merge** | Worker prints path; human or CI runs steps and commits |

#### `worktree_for_agent.py` (shipped)

Creates a **git worktree per `--agent-id`** under `var/worktrees/<agent-id>/` (registry: `var/worktrees/registry.json`). Ensures integration branch **`dev`** (or `develop`); if neither exists, **creates `dev` from `main` (else `master`)**.

```bash
# Create / reuse worktree; optional plan slug → feature/<slug> inside it
python scripts/worktree_for_agent.py ensure \
  --project /srv/myapp --agent-id mid-1 --slug fix-login
# → WORKTREE=…  BRANCH=feature/fix-login  INTEGRATION=dev

python scripts/worktree_for_agent.py list --project /srv/myapp
python scripts/worktree_for_agent.py path --project /srv/myapp --agent-id mid-1
python scripts/worktree_for_agent.py remove --project /srv/myapp --agent-id mid-1 --force

# After claim, claim + worktree in one shot:
python scripts/work_once.py --once --tier mid --agent-id mid-1 --ensure-worktree
```

**Rules:** edit code **only** in your worktree path; `/commit-prep` before commit; push the **feature branch** only; **never merge** — the operator-answered culmination merge in interactive `/work` does not exist for unattended workers. Their finish is the autonomous critic loop: work → critic → (REVISE → work)* → **ACCEPT**, then `in-progress/` → `completed/` **on `feature/<slug>`**, push, open a PR targeting integration. Never archive or open a PR on **REVISE**. Plan leases stay under the project’s `.plans/` (shared); the worktree is for the *code* tree only.

## Leases and claims

On successful pick, `work_once.py` **moves** the plan and writes a lease:

```mermaid
flowchart LR
  ready[".plans/features/foo.md"]
  ip[".plans/in-progress/foo.md"]
  lease[".plans/.leases/in-progress__foo.md.json<br/>agent_id · origin · expires"]

  ready -->|"claim + mv"| ip
  ip --- lease
```

(Leases are gitignored via scaffold `.plans/.gitignore`.) With a git remote, each lease is also published as `leases/<slug>.json` on an orphan **`leases`** branch (fast-forward push = the lock), so workers on different machines see each other's claims: `python scripts/lease_branch.py --status [--json]` lists them, `--check-isolation` verifies the branch holds only `leases/*.json`, and `--compact` (operator only) re-roots its history. No remote or an unreachable one falls back to the local lease with a warning; `ANCHOR_LEASE_STRICT=1` refuses instead. `*.local.md` plans stay private unless `ANCHOR_LEASE_PUBLISH_LOCAL=1`; `ANCHOR_LEASE_BRANCH=0` disables the layer; `ANCHOR_LEASE_REMOTE` renames the remote, `ANCHOR_LEASE_HOST` overrides the host name used for ownership (agent id **plus host** owns a lease, so identical default agent ids on two machines do not collide), and `ANCHOR_LEASE_NET_TIMEOUT` bounds each network git call (default 30s). A remote `leases` branch that is not an isolated orphan is never adopted or overwritten. Clock skew is tolerated with a 5 min slack, so keep hosts on NTP, and the pushing identity needs write access to the `leases` branch. An expired shared lease on a ready-lane plan is reclaimable; an expired lease on `in-progress/` still needs explicit recover. Same agent+host may refresh without recover. Fields: `agent_id`, `origin` (prior path), `claimed_at`, `expires_at` (long **TTL 86400s / 24h**; override with `--lease-ttl`).

- **Ownership** → only that `agent_id` may resume/execute the in-progress file; everyone else ignores it. Bare `/work` and `work_once` never scan in-progress.
- **Double claim** → second worker sees the plan gone from ready lanes; exit 1 if nothing else fits.
- **Heartbeat** → a live worker extends its lease so long jobs never look orphaned:  
  `python scripts/work_once.py --heartbeat in-progress/foo.md --agent-id mid-h100-a`
- **Stale lease** → there is **no silent reclaim**. A lease left untouched past the 24h TTL (crashed worker) is taken over only by an **explicit** recover:  
  `python scripts/work_once.py --recover --path in-progress/foo.md --agent-id mid-h100-b`
- **Release early**:  
  `python scripts/work_once.py --release in-progress/foo.md --agent-id mid-h100-a`
- Failed `--run` (orchestrate) **leaves the plan in `in-progress/` with the lease**—fix the failure, heartbeat to hold it, or `--release` it.

## Bounded loop vs one-shot

| Mode | Flag | Use |
|------|------|-----|
| One plan | `--once` (default when not listing) | Cron / timer / agent turn |
| Up to N plans | `--max-plans N` | Drain a burst without “run forever” |
| Inventory only | `--list` | Debugging fit; no claim |
| Mechanical triage only | `--triage` | No LLM, no network, no claim — accept/skip/reject with a reason per plan |

Never “drain entire backlog forever” as the default—bounded polls keep economics and blast radius under control.

*Right-sized fleet pull is a big part of the [Savings](/savings) story — please consider [donating](https://donate.stripe.com/28E6oHeq8fxQ5p7fmBdjO01) to help support this project.*

## End-to-end checklist

1. [ ] Scaffold or copy `.plans/` + ignore `*.local.md` and `.leases/`.
2. [ ] Authors set **Preferred models** on every ready plan.
3. [ ] Humans promote only ready work: `drafts/` → `bugs|features/`.
4. [ ] Each worker has unique `--agent-id` and correct `--tier` / `--endpoint`.
5. [ ] Pollers treat exit `1` as idle; alert only on exit `2` or repeated claim storms.
6. [ ] Git isolation: **worktree per agent-id** (`worktree_for_agent.py` / `work_once --ensure-worktree`) or single-writer clone.
7. [ ] On autonomous completion after critic **ACCEPT**: `git mv .plans/in-progress/<slug>.md .plans/completed/`, push `feature/<slug>`, open a PR targeting `dev` (never merge; never on REVISE). Human-assisted sessions still park in `review-needed/` for `/review`.
8. [ ] Spot-check with `--list` per tier (deps column shows met/UNMET):

```bash
python scripts/work_once.py --list --tier small
python scripts/work_once.py --list --tier mid
python scripts/work_once.py --list --tier reasoner
```

You should see the same paths with different **fit** columns (`good` / `overqualified` / `underqualified`).

## Related

- [**`/work`**](/skills/work) — interactive pick/execute contract
- [**`/fleet-watch`**](/skills/fleet-watch) — install durable timers for a project
- [Doctrine — tracked plans](/doctrine)
- [Playbook — orchestrator pattern](/playbook)
- [Model fitness](/model-fitness) — who should take which work
- [Utility scripts](/tooling/scripts) — `work_once`, `orchestrate`, registry
- [Site load via MQTT](/tooling/site-load) — cap local inference fleet-wide from one published level
- Source: `scripts/work_once.py`, `scripts/plan_select.py`, `scripts/plan_lease.py`
