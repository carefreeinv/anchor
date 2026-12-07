---
audience: basic
sidebar_position: 2
sidebar_label: /draft · plan backlog
---

# `/draft`

**Best used:** any project with **`.plans/`** when you are **planning** (create,
list, load, promote) — not implementing. See [Skills overview](/skills/overview).

**Planning mode** for **`.plans/drafts/`**: create or refine drafts, **list** them, **load** an existing draft for discussion, and **promote** a draft to a ready lane when you ask. Same contract on every platform — only install paths and “no shell” adaptations differ.

Does **not** implement product code. Does **not** run [`/work`](/skills/work). Promotion is **only** via explicit promote args (not a side effect of create/load, and never from `/work` or fleet pullers). Probe once this session (`anchor draft --help`); then **`anchor draft "a short brief"`** (remainder is the description; default `*.local.md`; `--no-delegate` skeleton) / `anchor draft --list` / `anchor draft --promote <slug>` instead of walking `.plans/drafts/` by hand. A runtime CLI failure files `.plans/bugs/<slug>.local.md` and falls back immediately to in-session write.

| Intent | argv |
|--------|------|
| Planner fill | `anchor draft "a short brief"` |
| List drafts | `anchor draft --list` |
| Skeleton only | `anchor draft --no-delegate --title '…' --goal '…'` |
| Promote | `anchor draft --promote <slug>` |

## Usage

| Invocation | Behavior |
|------------|----------|
| `/draft` | Create from conversation goal → **`.plans/drafts/<slug>.local.md`** (private by default) |
| `/draft <topic…>` | Create; slug from topic (`.local.md` by default) |
| `/draft <slug>` | **File exists → load/discuss**; missing → create (`.local.md`) |
| `/draft --load <slug>` | Load existing draft for discussion (must exist) |
| `/draft --list` | List drafts (path, local?, Goal snippet) |
| `/draft --promote <slug>` | Move draft → **`bugs/` or `features/`** (agent **infers** lane); **keep basename** (incl. `.local.md`) |
| `/draft promote <slug>` | Same as `--promote` |
| `/draft --shared …` | Create/refine as a **tracked** `<slug>.md` (committable draft) |
| `/draft --local …` | Explicitly private `<slug>.local.md` (already the default) |

No `bugs` / `features` flag on promote — the plan body should decide.

## Target paths

```text
./.plans/drafts/          # create, list, load
./.plans/bugs/            # promote when plan is a bug fix
./.plans/features/        # promote when plan is a feature
```

| Flag | Create filename | Git |
|------|-----------------|-----|
| **(default)** | `<slug>.local.md` | Ignored via `.plans/.gitignore` — a fresh draft usually isn't ready to commit |
| `--shared` / `--tracked` | `<slug>.md` | Tracked (committable draft) |

**`.local` is sticky:** a plan that starts as `*.local.md` keeps that suffix on
promote and on later agent lane moves. Agents must **never** rename away `.local`.
Only a **human manual rename** (or creating with `--shared`) makes a plan
git-tracked.

```mermaid
flowchart LR
  list["--list"]
  load["--load / existing slug"]
  create["create / refine"]
  drafts[".plans/drafts/"]
  prom["--promote slug"]
  infer{"Infer from plan"}
  bugs["bugs/"]
  feats["features/"]
  work["/work"]

  list --> drafts
  load --> drafts
  create --> drafts
  drafts --> prom --> infer
  infer -->|fix / regression| bugs --> work
  infer -->|new capability / Value| feats --> work
```

## Modes

### List
Inventory `.plans/drafts/*` (skip `.gitkeep`). Show path, tracked vs local, Goal one-liner when available. Stop.

### Load / discuss
Read the full draft. Restate Goal, Preferred models, Depends on, Done when, and Steps outline. Discuss gaps; edit the draft only when asked. Stay under `drafts/`.

### Create / refine
Fill `.anchor/templates/plan.md` (Preferred models + Depends on after inventory). No `Lane:` / `Status:`. Path only under `drafts/`. For work a person must complete, set `- **Assignee:** <name|username|email>` (or `human`) — agents auto-skip claiming it but may still update status/comments; absent or `ai` = agent-eligible.

Populate `## Progress` **last**, after `## Steps` and `## Done when` exist: one `- [ ] Step N: <short label>` bullet per Steps-table row, plus a trailing `- [ ] Done when holds` bullet, all `[ ]` at draft time. Advisory only — `/work` keeps it in sync as execution proceeds; optional and never retrofitted on plans that predate it.

Populate `## Likely touch points` **last too**, once `## Context read` and `## Steps` have surfaced real files/symbols: a short, deduped, whole-plan list (file, and a function/class name when known) so a lesser executor sees roughly where to look before reading the rest of the plan. Advisory/best-effort only — never invent a plausible file/symbol; write "not applicable" for a genuinely exploratory plan. Never changes what's enforced: the per-step `Touches` column and a task spec's `## Files in scope` (scope-gate-checked) stay authoritative.

**Write `## Change map` last of all**, only for files you have actually read: one
fenced `yaml` block listing each file (and symbol, when known) that must change,
with `id`, `path`, `action` (`modify` / `add` / `remove`), `why` and `steps`.
Never guess a file or symbol; leave the section out instead, and the plan works
as usual. The format is in the plan template. Check it with
`python scripts/plan_changes.py <plan>` (`.anchor/scripts/` in a scaffolded
project); promotion requires it to pass.

**Whole-tree gates: one plan, not several.** Findings that share one **whole-tree** gate (`ruff check .`, `mypy .`, `tsc --noEmit`, a full `pytest`, any check CI runs without path scoping) belong in **one** plan with per-file Steps. A step's `Verify by` may still be scoped (`ruff check <one file>`), which keeps the isolation a split was reaching for. Splitting them across plans makes every branch fail the gate — each is uncommittable until the other lands.

In the plan template, every `## Done when` criterion must also be satisfiable on a **green** tree; a scope guardrail belongs under `## Constraints`, not as an acceptance condition.

### Promote
User passes `--promote <slug>` (or `promote <slug>`). Agent reads the plan and chooses:

| Prefer **`bugs/`** | Prefer **`features/`** |
|--------------------|-------------------------|
| Fix, regression, crash, incorrect behavior | New capability, add / support / enable |
| Repair existing behavior | Header **Value:** high \| medium \| low |
| Defect language in Goal | Product surface expansion |

Before moving a plan by hand, run `python scripts/plan_changes.py <plan>` (`.anchor/scripts/` in a scaffolded project) and refuse to promote it if that fails.

If still ambiguous, ask once (bug vs feature) — do not guess. Optional natural language (“as a bug”) overrides. Then `git mv` (preferred) into that lane with the **same basename** (keep `.local.md` if present). Refuse if the target basename already exists. Warn if Goal/Done when is thin or Depends on looks unmet. Do **not** auto-start `/work`. Report **from → to** and a one-line lane reason.

## Install (platform wiring)

| Platform | Install |
|----------|---------|
| **Claude Code** | `.claude/commands/draft.md` |
| **Grok Build** | `.grok/skills/draft/SKILL.md` |
| **Generic Chat** | `/draft` section in `CHAT.md` (human pastes / runs `git mv`) |
| **Local / NIM** | Same contract when the harness has shell |

## Related

- [**`/work`**](/skills/work) — execute after the plan is in a ready lane
- [**`/fleet-watch`**](/skills/fleet-watch) — durable pullers (ready lanes only)
- [Fleet workers](/tooling/fleet-workers)
- [Doctrine — tracked plans](/doctrine#tracked-plans-plans)
