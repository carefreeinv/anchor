---
name: draft
description: >
  Planning mode for ./.plans/drafts: create, list, load/discuss existing drafts,
  and promote a draft to bugs/ or features/ when the user asks. Use when the user
  runs /draft, asks to draft a plan, list drafts, open a draft, or promote a draft.
argument-hint: "[--list|--load|--promote|--shared|--local] [slug|topic…]"
disable-model-invocation: false
metadata:
  short-description: "Drafts: create, list, load, promote"
---

# /draft — planning mode → `./.plans/drafts`

CLI equivalent when `anchor` is on PATH: **`anchor draft "a short brief"`**
asks the planner for a full plan under `drafts/` (remainder after flags is the
description, not always a slug; default `*.local.md`; `--no-delegate` keeps the
skeleton). Also `anchor draft --list`, `anchor draft --promote <slug>`.
Operate on plans under **`.plans/drafts/`**.
Modes: **create/refine**, **list**, **load/discuss**, and **promote** (to the
ready lane the plan implies: `bugs/` or `features/`) when the user explicitly
requests promote.

## CLI this session

Probe **once**: `command -v anchor` (or `./bin/anchor`) **and** `anchor draft --help`.
Success → list/create/promote are **owned by the CLI** for the rest of the session.
Do not re-probe every turn. Last-known-good this session wins over walking
`.plans/drafts/` by hand.

**Runtime failure** of that verb (crash, traceback, unexpected exit 2, rejected
planner body after retries, hang the operator kills) is **not** idle/usage
(empty drafts, missing slug — those stay as reported). On a runtime failure:
(1) file `.plans/bugs/<slug>.local.md` (verb, argv, error, date) from the plan
template — prefer `python scripts/incident_plan.py` when that module exists;
skip if already working a `cli-fail-*` plan or `ANCHOR_NO_INCIDENT_PLANS=1`;
(2) drop CLI ownership of **that verb** for the rest of this session; (3) fall
back **immediately** to `ls .plans/drafts` / in-session write. Do not wait for
the operator to say “do it yourself.” Mention `/install-anchor` if the binary
is missing.

| Intent | argv |
|--------|------|
| List drafts | `anchor draft --list` |
| Planner fill | `anchor draft "a short brief"` (remainder is the description; default `*.local.md`) |
| Skeleton only | `anchor draft --no-delegate --title '…' --goal '…'` |
| Promote | `anchor draft --promote <slug>` (`--to bugs\|features` when the lane is known) |

Do **not** implement product code in this skill. Do **not** run `/work` here.
Promotion is allowed **only** via the promote subcommand below — never as a
side effect of create/load, and never from `/work` or fleet pullers.

Many UIs hide dotfolders — use paths under `.plans/` explicitly.

`$ARGUMENTS` is everything after `/draft`.

## Usage

| Invocation | Behavior |
|------------|----------|
| `/draft` | Create a new draft (**`<slug>.local.md`** — private/uncommitted by default) |
| `/draft <topic…>` | Create; slug from topic (kebab-case; `.local.md` by default) |
| `/draft <slug>` | **If file exists:** load it for discussion (see Load). **If not:** create (`.local.md`) |
| `/draft --load <slug>` | Load existing draft for discussion (error if missing) |
| `/draft --list` | List all drafts (tracked + `.local.md`); do not implement |
| `/draft --promote <slug>` | Move draft → `bugs/` or `features/` (agent **infers** lane); **keep basename** (incl. `.local.md`) |
| `/draft promote <slug>` | Same as `--promote` |
| `/draft --shared …` | New/refine path uses a **tracked** `<slug>.md` (committable draft) |
| `/draft --local …` | Explicitly private `<slug>.local.md` (already the default) |

Flags may appear anywhere. Remaining non-flag tokens are topic/slug.

## Draft privacy (create/refine)

| Mode | Filename under `drafts/` | Git |
|------|--------------------------|-----|
| **default** | `<slug>.local.md` | Ignored via `.plans/.gitignore` — a fresh draft usually isn't ready to commit |
| `--shared` / `--tracked` | `<slug>.md` | Tracked (committable draft) |

**`.local` suffix is sticky:** a plan that starts as `*.local.md` **keeps** that
suffix on promote and all later agent lane moves (`in-progress/`, `completed/`,
etc.). Agents must **never** drop or add `.local` on their own. Only a **human
manual rename** may change privacy (e.g. `foo.local.md` → `foo.md` to track it).
Refining an existing draft keeps its current suffix. `--shared` only affects
**new** creates, not promote.

## Resolve draft path

Search `.plans/drafts/` for (in order):

1. Exact path if user passed `.plans/drafts/...`
2. `<slug>.md` then `<slug>.local.md` (and reverse if `--local` was set)
3. Unique prefix match on filenames; if ambiguous, list matches and stop

## Mode: list

```bash
ls -la .plans/drafts
```

For each `*.md` / `*.local.md` (skip `.gitkeep`): print path, local vs tracked,
and one-line Goal (or first heading) if cheap to read. Do not implement. Stop.

## Mode: load / discuss

When the draft **exists** and the user did not ask to promote-only:

1. Read the **full** file.
2. Restate **Goal**, **Preferred models**, **Depends on**, **Done when**, and
   Steps outline in ≤15 lines.
3. Open discussion: questions, gaps, dep risks, Preferred models fit — do **not**
   silently rewrite the whole plan.
4. Apply edits only when the user asks to change something (or clearly wants a
   full refine pass). Write back to the **same** path under `drafts/`.
5. Offer next actions: keep discussing, refine sections, or
   `/draft --promote <slug>` then `/work`.

`--load <slug>` fails if missing (do not create). Bare `/draft <slug>` creates
only when no matching draft file exists.

## Mode: create / refine (new or explicit rewrite)

1. Ensure `.plans/drafts/` exists.
2. Inventory `.plans/**` for **Depends on** / duplicates; read conventions + enough code.
3. Write `.anchor/templates/plan.md` shape: Value, Priority, Slug, Preferred models,
   Depends on, Likely touch points, Progress, Goal, Context, Constraints, Steps,
   Risks, Done when. No `Lane:` / `Status:`. **Human-owned work:** add
   `- **Assignee:** <name|username|email>` (or `human`) for plans a person must
   complete — agents auto-skip claiming them but may still update status/comments.
   Absent or `ai` = agent-eligible (default).
4. **Populate `## Progress` last**, after Steps/Done when exist — one
   `- [ ] Step N: <short label>` bullet per Steps-table row plus a trailing
   `- [ ] Done when holds` bullet, all `[ ]` at draft time. Advisory only;
   `/work` keeps it in sync during execution.
5. **Populate `## Likely touch points` last too**, once Context read/Steps have
   surfaced real files/symbols — a short, deduped, whole-plan list (file, and a
   function/class name when known) so a lesser executor sees roughly where to
   look. Advisory/best-effort only — never invent a plausible file/symbol; write
   "not applicable" for a genuinely exploratory plan. Never changes what's
   enforced: the per-step `Touches` column and a task spec's `## Files in scope`
   (scope-gate-checked) stay authoritative.
   **Write `## Change map` last of all**, only for files you have actually read: one
   fenced `yaml` block listing each file (and symbol, when known) that must change,
   with `id`, `path`, `action` (`modify` / `add` / `remove`), `why` and `steps`.
   Never guess a file or symbol; leave the section out instead, and the plan works
   as usual. The format is in the plan template. Check it with
   `python scripts/plan_changes.py <plan>` (`.anchor/scripts/` in a scaffolded
   project); promotion requires it to pass.
   **Whole-tree gates: one plan, not several.** Findings that share one **whole-
   tree** gate (`ruff check .`, `mypy .`, `tsc --noEmit`, a full `pytest`, any
   check CI runs without path scoping) belong in **one** plan with per-file
   Steps. A step's `Verify by` may still be scoped (`ruff check <one file>`),
   which keeps the isolation a split was reaching for. Splitting them across
   plans makes every branch fail the gate — each is uncommittable until the other
   lands.
6. Path only under `drafts/`. **Default filename `<slug>.local.md`** (private,
   gitignored); `--shared`/`--tracked` writes a committable `<slug>.md`. Report
   path; do not promote unless asked.

## Mode: promote (user-authorized)

Before moving a plan by hand, run `python scripts/plan_changes.py <plan>`
(`.anchor/scripts/` in a scaffolded project) and refuse to promote it if that fails.

**Only** when args include `--promote` or bare `promote` plus a resolvable
slug/path. Do **not** require a `bugs`/`features` flag — **infer the ready lane
from the plan body** (and optional user wording).

1. Resolve the draft file under `.plans/drafts/` (must exist); read it fully.
2. **Choose lane** (`bugs/` vs `features/`) using the plan, in order:
   - Explicit user override in this turn only (“promote as a bug”, “to features”)
     if they said so without needing a flag in the skill syntax.
   - **Bug signals:** Goal/title about fix, regression, crash, incorrect behavior,
     “bug”, broken test, security hole; no product **Value:** field or Value omitted
     for a pure fix; Steps are restore/repair rather than new capability.
   - **Feature signals:** new capability, add/support/enable, refactor-as-product,
     header **Value:** high|medium|low present; expansion of surface area.
   - If still ambiguous: ask **one** clarifying question (bug fix vs feature) and
     stop — do not guess silently.
3. Target dir: only `.plans/bugs/` or `.plans/features/` — never `in-progress/`,
   `completed/`, `ambiguous/`, `blocked/`.
4. Refuse if target basename already exists (report both paths; stop).
5. **Preserve basename:** move with the **same filename** (e.g.
   `drafts/foo.local.md` → `features/foo.local.md`; `drafts/foo.md` →
   `features/foo.md`). Do **not** drop `.local`. Prefer `git mv` when the source
   is already tracked; else `mv`. Create the target dir if needed. A promote of a
   **tracked** plan is a tracked change — commit it via the **light path** — the
   `/commit-prep` exemption for plans-only commits (see the platform brief) —
   state what moved and why, then `git add -- <new path>` and
   `git commit -m "…" -- <old path> <new path>`; name this plan's files only, never
   all of `.plans/`, and never run a bare `git commit` (it commits the whole index). No CHANGELOG, no blog,
   no test run. Untracked (`.local.md`, or a project that ignores `.plans/`): say
   "promoted (untracked)" and commit nothing.
6. Do **not** start `/work` unless the user immediately asks.
7. Report old path → new path **and** the inferred lane + one-line reason
   (e.g. `features/ — Value: high + “add fleet-watch skill” Goal`; note if still
   `.local.md` / private).

Pre-promote sanity (warn, don’t block unless catastrophic):

- Missing Goal or Done when → warn and ask once to confirm promote anyway.
- Unmet **Depends on** → warn; promote still allowed if user insisted with promote.
- If the plan looks half-baked for a ready lane → warn; offer stay in drafts.

## Planning rules (all modes)

1. **No product implementation** outside the plan file.
2. **No promote** except Mode: promote.
3. **No execute** of Steps (that is `/work` on a ready plan).
4. Path is authoritative — no `Lane:` / `Status:` fields.
5. Fit check / Preferred orchestrator: escalate architecture if this session is a
   poor fit; temporary coordinator only for frontier/near-frontier when unset.

## Argument parse order

1. `--list` / `-l` → list; stop.
2. `--promote` or bare `promote` → promote (infer bugs vs features from plan).
3. `--load` → require slug; load/discuss.
4. `--shared` / `--tracked` → committable `<slug>.md` for create/refine (default is
   private `<slug>.local.md`); `--local` / bare `local` is the explicit default.
5. Else slug/topic → load if exists, else create.

Ignore obsolete tokens `bugs`/`features` immediately after `--promote` if a user
still types them; treat as optional override of inferred lane.

## Output footer

```text
## Result
(mode; paths; promote from→to if any)
## How to verify
(ls / open file / git status)
## Deferred / concerns
(open questions; promote readiness; deps)
```

## Out of scope

- Implementing plan Steps
- Promoting without explicit promote args (or clear “promote this to features”
  language that you treat as promote mode)
- Promoting from `/work`, `work_once`, or fleet-watch
- Documenting draft backlog as product docs

## Quick discovery

```bash
ls -la .plans/drafts
ls .plans/bugs .plans/features .plans/in-progress \
   .plans/ambiguous .plans/blocked .plans/completed 2>/dev/null
```
