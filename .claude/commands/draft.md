---
description: Draft plans under ./.plans/drafts — create, list, load/discuss, promote (infer bugs vs features)
argument-hint: "[--list|--load|--promote|--shared|--local] [slug|topic…]"
---

# /draft — planning mode → `./.plans/drafts`

Operate on **`.plans/drafts/`**: create/refine, **list**, **load/discuss**, or
**promote** to a ready lane when the user explicitly requests promote.

Do **not** implement product code. Do **not** promote except via the promote
subcommand. Do not run `/work` here.

`$ARGUMENTS` is everything after `/draft`.

## CLI this session

Probe **once**: `command -v anchor` **and** `anchor draft --help`. Success →
list/create/promote owned by the CLI for the rest of the session.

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
| List | `anchor draft --list` |
| Planner fill | `anchor draft "a short brief"` (remainder is the description; default `*.local.md`) |
| Skeleton only | `anchor draft --no-delegate --title '…' --goal '…'` |
| Promote | `anchor draft --promote <slug>` |

## Usage

| Invocation | Behavior |
|------------|----------|
| `/draft` | Create draft (**`<slug>.local.md`** — private/uncommitted by default) |
| `/draft <topic…>` | Create; slug from topic (`.local.md` by default) |
| `/draft <slug>` | **Exists → load/discuss**; missing → create (`.local.md`) |
| `/draft --load <slug>` | Load existing draft for discussion (must exist) |
| `/draft --list` | List `.plans/drafts/` (Goal one-liners if cheap) |
| `/draft --promote <slug>` | Move draft → `bugs/` **or** `features/` (**infer** from plan); **keep basename** (incl. `.local.md`) |
| `/draft promote <slug>` | Same |
| `/draft --shared …` | Create/refine as a **tracked** `<slug>.md` (committable draft) instead of the default |
| `/draft --local …` | Explicitly private `<slug>.local.md` (this is already the default) |

No `bugs`/`features` flag required on promote. Read the plan and choose the lane.

**Fresh drafts are private by default** — created as `<slug>.local.md` (gitignored
via `.plans/.gitignore`). **`.local` is sticky:** promote and later agent lane
moves keep the same filename; agents never drop `.local`. Only a **human manual
rename** can make a local plan tracked (or use `--shared` when **creating** a new
draft that should be tracked from the start).

## Modes

### List
`ls` drafts; table path · local? · Goal snippet. Stop.

### Load / discuss
Read full draft; restate Goal / Preferred models / Depends on / Done when / Steps
outline; discuss gaps; edit only when asked; stay under `drafts/`.

### Create / refine
Template `.anchor/templates/plan.md`; inventory deps; write only under `drafts/`.
No `Lane:`/`Status:`. **Default filename is `<slug>.local.md`** (private,
gitignored — the user may not be ready to commit a fresh draft). Use `--shared`
(alias `--tracked`) to write a committable `<slug>.md` instead. When refining an
existing draft, keep its current suffix.

**Populate `## Progress` last**, after `## Steps` and `## Done when` exist —
one `- [ ] Step N: <short label>` bullet per Steps-table row (reuse that
row's Task text, shortened) plus a trailing `- [ ] Done when holds` bullet,
all `[ ]` at draft time. Advisory only; `/work` keeps it in sync during
execution.

**Populate `## Likely touch points` last too**, once `## Context read` and
`## Steps` have surfaced real files/symbols — a short, deduped, whole-plan
list (file, and a function/class name when you already know it) so a lesser
executor sees roughly where to look before reading the rest of the plan.
Advisory/best-effort only: never invent a plausible-sounding file or symbol
you haven't actually seen — write "not applicable" instead for a genuinely
exploratory plan. This never changes what's enforced: the per-step Steps
`Touches` column and a task spec's `## Files in scope` (scope-gate-checked)
stay authoritative.

**Write `## Change map` last of all**, only for files you have actually read: one
fenced `yaml` block listing each file (and symbol, when known) that must change,
with `id`, `path`, `action` (`modify` / `add` / `remove`), `why` and `steps`.
Never guess a file or symbol; leave the section out instead, and the plan works
as usual. The format is in the plan template. Check it with
`python scripts/plan_changes.py <plan>` (`.anchor/scripts/` in a scaffolded
project); promotion requires it to pass.

**Whole-tree gates: one plan, not several.** Findings that share one
**whole-tree** gate (`ruff check .`, `mypy .`, `tsc --noEmit`, a full `pytest`,
any check CI runs without path scoping) belong in **one** plan with per-file
Steps. A step's `Verify by` may still be scoped (`ruff check <one file>`), which
keeps the isolation a split was reaching for. Splitting them across plans makes
every branch fail the gate — each is uncommittable until the other lands.

**Human-owned plans:** if the work must be completed by a person (release
sign-off, manual QA, anything gated on human judgment/access), set
`- **Assignee:** <name|username|email>` (or `human`) in the header. The plan
body stays normal; agents auto-skip claiming it but may still update its
status/comments. Absent or `ai` = agent-eligible (the default).

### Promote (explicit only)
Resolve draft under `drafts/`; read fully; **infer** ready lane:

| Prefer `bugs/` when… | Prefer `features/` when… |
|----------------------|---------------------------|
| Fix / regression / crash / incorrect behavior | New capability, add/support/enable |
| Repair existing behavior | Header **Value:** high\|medium\|low |
| Pure defect language in Goal | Expansion of product surface |

Before moving a plan by hand, run `python scripts/plan_changes.py <plan>`
(`.anchor/scripts/` in a scaffolded project) and refuse to promote it if that fails.

If ambiguous: ask once (bug vs feature), then stop. Optional user wording
(“as a bug”, “as a feature”) overrides. Then `git mv` (or `mv`) to
`.plans/bugs/` or `.plans/features/` with the **same basename** (keep
`.local.md` if present — do not drop it). **Then commit the move** via the light
path — the `/commit-prep` exemption for plans-only commits (see `CLAUDE.md`):
state what moved and why, then `git add -- <new path>` and
`git commit -m "…" -- <old path> <new path>` (this plan's files only, never all of `.plans/`); no CHANGELOG, no blog, no test run. If this plan is
untracked (`*.local.md`, or a project that ignores `.plans/`), say “promoted
(untracked)” and commit nothing. Refuse if target exists; warn if
Goal/Done when thin or Depends on unmet; do not auto-`/work`. Report path +
inferred lane + one-line reason (note if still private).

## Footer

`## Result` · `## How to verify` · `## Deferred / concerns`
