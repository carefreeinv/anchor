# `.plans/` — tracked work plans

**Start here:** run **`/work`** in your coding agent (optional: `/work --list`,
`/work <slug>`, `/work --no-fit-check`). Do not re-derive priority from chat.

Plans are **git-tracked markdown** under this **dotdir**. Do **not** gitignore
the whole `.plans/` tree. Exception: `*.local.md` plans are ignored via
`.plans/.gitignore` (private/dev work you don't want committed). Many UIs hide
dotfolders — always use the explicit path `.plans/`.

## Contributing: the best way to improve Anchor

Anchor is built with its own workflow, so the most useful contribution is a **well-formed
plan or a reviewed change** — not a drive-by edit. In rough order of value:

1. **Review what is already finished.** `review-needed/` holds work an agent believes is
   done and a human has not yet signed off. Run **`/review`** (or `anchor review`): read the
   critic's findings, run the change, and say Approve or Needs Work. Finished work waiting
   on a human is the most common bottleneck. If a branch is far behind `dev`, rebasing it
   onto `dev` and re-running its tests is a contribution on its own.
2. **Fix a ready bug.** Bugs outrank features. `bugs/` is the ready-bug lane: run **`/work`**
   (or `anchor work`) and the picker takes the highest-priority plan your model fits. Reproduce
   the bug first, keep to the plan's listed files, and let the plan's `Done when` decide when
   you are finished.
3. **Write a plan for something you need.** Run **`/draft`** (or `anchor draft "<brief>"`).
   A good plan has a one-paragraph **Goal**, a **Done when** a stranger could check, **Steps**
   with files and a verification command, and an honest **Depends on**. State what you did
   *not* verify. Promote it (`/draft --promote`) only when you would be content for an agent
   to pick it up cold.
4. **Settle a parked plan.** `ambiguous/` and `blocked/` hold work that needs a decision or an
   unblock. Confirming that something is obsolete, superseded or ready to return to a ready
   lane — with evidence — is cheap and helps everyone.
5. **Improve the docs** for behavior that has **shipped**. See the docs rule below.

**Ground rules**
- **Tracked vs private.** `<slug>.md` plans are committed and visible; `<slug>.local.md` plans
  stay private. The `.local` suffix is sticky: agents never drop it, only a human rename
  tracks a plan.
- **Branches.** Work happens on `feature/<slug>`, branched from `dev`. Run **`/commit-prep`**
  (tests, CHANGELOG, a blog post if warranted) before any commit that touches a path outside
  `.plans/`. A commit entirely under `.plans/` takes the light path: say what moved and why.
- **Merging.** `/review` Approve merges a feature branch into `dev`; only `/review`'s promotion
  step moves `dev` to `main`. Nothing merges on an agent's own initiative, and nothing is
  force-pushed.
- **Docs describe shipped behavior, not plans.** Do not cite plan slugs or restate a plan's
  contents in the README, docs, CHANGELOG or blog. The single exception is the roadmap page,
  which states non-binding themes only.
- **Say what you did not check.** An honest "unverified" beats a confident guess; reviewers
  and critics are asked to separate what they verified from what they suspect.

**Support the project.** Anchor is open source from Carefree Investments LLC. If it saves you
time or compute, donations are welcome and fund continued work:
[donate via Stripe](https://donate.stripe.com/28E6oHeq8fxQ5p7fmBdjO01).

## Path is authoritative

**Lane and lifecycle status live only in the filesystem path.** Humans move
files freely; do **not** put `Lane:` or `Status:` inside plan markdown.

| Path | Meaning | Who may execute? |
|------|---------|------------------|
| `bugs/` | ready bug work (highest priority) | any fit agent (then move → `in-progress/`) |
| `features/` | ready feature work | any fit agent (then move → `in-progress/`) |
| `in-progress/` | claimed / being worked | **only the agent that moved it there** |
| `ambiguous/` | half-baked / needs clarification | **no** (parked; not auto-picked) |
| `blocked/` | cannot proceed with current means | **no** (parked; not auto-picked) |
| `review-needed/` | agent believes `Done when` holds; awaiting human sign-off (human-assisted finish) | **no** (human runs **`/review`**: Approve merges `feature/<slug>` → **dev** then → `completed/`; Needs Work → `bugs|features/`; Skip stays; empty queue may **Promote** dev → main). Not the autonomous finish lane |
| `drafts/` | not ready (edit / design) | no one (edit only) |
| `completed/` | finished archive | no one |

## Agent move rule (hard)

Agents may relocate plan files **only** as follows:

```text
bugs|features/<slug>.md     ──mv──►  in-progress/     (starting work + lease)
in-progress/<slug>.md       ──mv──►  review-needed/   (human-assisted: Done when holds)
in-progress/<slug>.md       ──mv──►  completed/       (1) /work culmination merge:
                                                      operator answers in-session +
                                                      scoped-merge gate passes
                                                      (2) autonomous: critic ACCEPT
                                                      on feature/<slug>, immediately
                                                      before opening a PR — never a merge)
review-needed/<slug>.md     ──mv──►  completed/       (HUMAN ONLY via /review Approve)
review-needed/<slug>.md     ──mv──►  in-progress/     (human requested changes; agent resumes)
review-needed/<slug>.md     ──mv──►  bugs|features/   (release/return; also /review Needs Work)
bugs|features|in-progress/  ──mv──►  ambiguous/       (half-baked / underspecified)
bugs|features|in-progress/  ──mv──►  blocked/         (cannot fix now)
in-progress/<slug>.md       ──mv──►  bugs|features/   (release claim for others)
ambiguous|blocked/<slug>.md ──mv──►  bugs|features/   (return when unblocked/clarified)
```

Claiming a ready plan is **required to record a lease** under `.plans/.leases/`
(agent id + long-TTL expiry) as it moves the file into `in-progress/` — the two
happen together so the plan is never left looking unowned. A live agent refreshes
its lease (heartbeat); only a lease untouched past the long TTL is reclaimable,
and only via an explicit recover. There is **no silent reclaim**. Headless:
`work_once.py` claim/heartbeat/recover/park/return helpers, or
`plan_select.py --next --claim`.

**Shared leases.** When the project has a git remote, a claim is also published to
an orphan **`leases`** branch (`leases/<slug>.json`) *before* the plan moves, so a
second clone sees it and is refused; the remote push is the lock. That branch is
the only place lease files are committed — it is never merged and `/work`,
`/review` and `/release` never touch it. `python scripts/lease_branch.py --status`
lists live leases after a fetch. With no remote or an unreachable one, the local
lease still works with a one-line warning (`ANCHOR_LEASE_STRICT=1` refuses
instead). `*.local.md` plans are not published unless
`ANCHOR_LEASE_PUBLISH_LOCAL=1`; `ANCHOR_LEASE_BRANCH=0` turns the layer off.
Ownership is agent id **plus host**. A live foreign lease is never taken. Same
agent+host may refresh without recover. An *expired* shared lease on a **ready**
plan (`bugs/`/`features/`) is reclaimable after the 5 min clock-skew slack; an
expired lease on **in-progress/** still needs an explicit recover.

Agents must **never**:

- Promote: `drafts/` → `bugs/` or `features/` (**promotion is human-only**)
- Move ready/in-progress → `drafts/`
- Swap `bugs/` ↔ `features/` except via explicit return targeting a lane
- Move anything out of `completed/`
- **Move `in-progress/` → `completed/`** on your own judgment — that transition
  exists only as (1) the tail of an operator-authorized `/work` culmination merge
  (question asked, answer given, scoped gate passed) or (2) the tail of a
  fresh-context critic **ACCEPT** on an autonomous/cloud run, immediately before
  opening a PR. Neither path is a self-certified merge
- **Open a PR or archive to `completed/`** after a critic **REVISE**
- **Move `review-needed/` → `completed/`** except under a human-confirmed
  **`/review` Approve** — that is the entire point of the lane
- **Touch another agent’s `in-progress/` plan** (ignore it)
- **Move `in-progress/` → `review-needed/` (or culmination `completed/`) without
  real plan-related work** — at least one commit after claim whose paths
  intersect the plan Touches / Done-when artifacts (``.plans/**`` checkbox
  theater and `/commit-prep` with no product commit do not count). Honest
  incomplete work stays in `in-progress/` (or returns/parks). Operator
  exception: a one-line `## Handoff` citing an explicit instruction to close
  with no further code/docs change. Run `python scripts/plan_finish_gate.py
  --root . --slug <slug>` when available.

If a draft is named for execution: refuse; offer edit-only; tell the human to
move it into `bugs/` or `features/` when ready.

## How to start

1. `/work` — next **ready** plan by priority + **model fit** (bugs/features
   only; never scans `in-progress/`)
2. `/work --list` — inventory ready plans (+ your in-progress); **ignore others’**
3. `/work <slug>` or `/work .plans/features/foo.md` — named plan (a named
   `in-progress/` path resumes only work **you** own)
4. `/work --no-fit-check` — same priority pick, ignore model-fit filter (still
   **one** plan, not the whole backlog)

Headless pull (companion to `/work`, not a replacement):

```bash
python scripts/work_once.py --list --tier mid --agent-id worker-1
python scripts/work_once.py --once --tier mid --agent-id worker-1   # → in-progress/
python scripts/work_once.py --max-plans 3 --tier small --agent-id swarm-a
```

Uses the same priority + Preferred-models rules; moves claimed plans into
`in-progress/` and writes leases under `.plans/.leases/` (gitignored). Prefer
one writer per clone/worktree.

**Multi-agent fleet:** unique `--agent-id` per worker; each ignores
`in-progress/` plans it did not claim. Full guide:
[Multi-agent fleet workers](https://carefreeinv.com/anchor/docs/tooling/fleet-workers)
(source: `docs/docs/tooling/fleet-workers.md`). Durable timers: run **`/fleet-watch`** in your coding agent (from the project, or
`/fleet-watch <name>` from Anchor)—see
[docs](https://carefreeinv.com/anchor/docs/skills/fleet-watch).

**Kanban board (optional, read-only):** `python scripts/plan_board.py` (or
`.anchor/scripts/plan_board.py` once scaffolded) renders this project's
`.plans/` as a terminal kanban board — Drafts | Ready | In Progress | Review
Needed | Completed — with 7-day throughput stats and per-card last-event
labels. Never writes to `.plans/`; `--once` for a single frame, `--no-color`
for plain output, `--include-parked` to also show `ambiguous/`/`blocked/`.

## Priority (bare `/work`)

Ready lanes only — bare `/work` never scans `in-progress/`.

1. All `bugs/*.md` before any feature
2. Within each lane by header `Priority: P1 | P2 | P3` (default **P2**), then
   `Value: high | medium | low` (default medium), then oldest first (mtime):
   P1 → P2 → P3, then high → medium → low
3. Keep only **model-fit** plans unless `--no-fit-check` or user names a plan
4. Never `drafts/`, `completed/`, `ambiguous/`, `blocked/`, `review-needed/`,
   **any** `in-progress/`, or this README

## Write / promote / finish

```text
Write:    /draft → .plans/drafts/<slug>.local.md (private default; --shared → tracked .md)
Promote:  **human only** → move into bugs/ or features/  (path = ready)
Claim:    agent → move into in-progress/ + lease (path = working)
Execute:  /work → follow Steps; verify each step
Park:     agent → ambiguous/ (half-baked) or blocked/ (cannot fix)
Release:  agent → bugs|features/ (give up claim; still ready for others)
Finish:   two workflows. Human-assisted → git mv in-progress/ → review-needed/
          (Done when holds **and** real plan-related work is evidenced — not
          an empty claim). Human runs **`/review`**: AI critic + survey —
          Approve → completed/; Needs Work → bugs|features/ (inferred);
          Skip stays in review-needed/. OR the operator answers /work's
          culmination question with "merge to dev now": scoped gate runs,
          branch lands on dev, plan → completed/ with a ## Handoff note.
          Human-assisted never auto-opens a PR. Autonomous/cloud → critic
          loop until ACCEPT, then in-progress/ → completed/ on feature/<slug>,
          push, open a PR targeting integration; never merge. REVISE never
          archives and never opens a PR.
Worktree: parallel agents use scripts/worktree_for_agent.py ensure
          --agent-id … [--slug …] (var/worktrees/<id>/); or work_once --ensure-worktree
Branch:   from **dev** (else **develop**); if neither exists, **create dev**
          from **main** (else **master**) and push origin when possible
Commit:   **/commit-prep** first (prep only: tests + CHANGELOG + blog); if green
          and plan complete, commit on feature branch (see /work); optional push
          of that branch only. **Agents never merge on their own initiative**;
          `/work` may land on **dev only** via the operator's in-session
          culmination answer + scoped gate. **main is never reached from /work** —
          human **`/review` Approve** merges feature → dev; empty-queue
          **Promote** merges dev → main (survey-gated; no force-push).
```

Mid-session stop: leave the file in **`in-progress/`** with a short `## Progress`
note. Do **not** move to `completed/`. Other agents must ignore that file.

`## Progress` (optional, template-recommended): a checklist — one
`- [ ] Step N: <label>` bullet per Steps-table row, plus a trailing
`- [ ] Done when holds` bullet — kept in sync during `/work` (a Step bullet
checks off once its Verify by passes; `Done when holds` checks off at
finish). Advisory only, never enforced by tooling; most valuable for a
human-assigned plan spanning multiple sessions, where nothing else shows
step-level progress in between. Optional freeform notes may follow the
checklist. Omit entirely on plans that predate this convention — no retrofit
required.

Half-baked or stuck: move to **`ambiguous/`** or **`blocked/`** and note why in
`## Progress` / session footer. Unparking back to ready is allowed when the
blocker is cleared.

## Plan header (recommended)

```markdown
# Plan: <title>

- **Value:** high | medium | low    # features only; omit for bugs
- **Priority:** P1 | P2 | P3         # P1 > P2 > P3; default P2; orders within a lane
- **Slug:** <filename-without-md>
- **Preferred models:** <names and/or tiers>
- **Assignee:** ai                   # optional; default ai. A name/username/email (or `human`) = a person completes it, agents auto-skip claiming
- **Depends on:** <slug-a, slug-b | none>
- **Release:** <release-slug>        # optional; see ## Releases below

## Likely touch points          # optional, advisory/best-effort only — not enforced
- path/to/file.ext: function_or_class()   # why an executor would touch it

## Goal
...
```

**Do not** include `Lane:` or `Status:` — the directory is the marker.

### Dependencies

Plans may list other plan **slugs** they require first. When drafting or coordinating:

1. Inventory existing `.plans/**` (all lanes).
2. Compare goals — add **Depends on** when this work should wait on another plan.
3. Use `none` only after checking.

**Executors must not start** a plan while any dependency is unmet: still open outside
`completed/`, and not evidenced complete in git history of `.plans/completed/`.
Logical checks: open-lane presence wins over stale memory; completed file or git
history of completed/ satisfies. Coordinators (project MCP / planners) should
propose Depends on when discussing a plan.

Body sections match `anchor/templates/plan.md`. **Preferred models** uses tiers
`small | mid | reasoner | frontier` and/or concrete names so `/work` can leave
work for cheaper or stronger models.

## Releases

A plan may optionally point at a named **release** via its own header:

```markdown
- **Release:** v0.3.0   # slug matches a .plans/.releases/<slug>.md file
```

The release file under **`.plans/.releases/<slug>.md`** holds only
release-level metadata — status and an optional target version — **never**
a list of member plans:

```markdown
# Release: v0.3.0 — <name>

- **Status:** open   # open | ready | shipped
- **Target:** v0.3.0 # optional; matches /tag scheme if used
```

Membership always flows **plan → release**, computed by scanning every
plan's `Release:` field — never the other way around. This matters because
a release's membership grows over time: a new plan joining an existing
release only needs its own `Release:` line set, never a second file edited.
Unlike `.leases/`, **`.releases/` is tracked** (not gitignored) — it's a
durable planning decision, not ephemeral claim state.

`/work` gives ready plans in the release closest to complete a **soft**
tiebreak — inserted only between `Priority`/`Value` and the existing
oldest-mtime tiebreak, so it can never promote a lower-priority or
lower-value plan ahead of a higher one. When every plan pointing at an
`open` release has reached `completed/`, `/work` or `/review` asks once
whether to prepare it (hands off to `/release` — never runs it
automatically), then marks the release `ready` so it doesn't ask again.

## Cross-model handoff

| Role | Writes / reads |
|------|----------------|
| Planner (NIM, local, human) | Write under `drafts/` only; **human** moves when ready |
| Executor (`/work`, Fable, Sonnet, Grok, …) | Ready → own `in-progress/`. Human-assisted → `review-needed/` then human **`/review`**. Autonomous → critic ACCEPT → `completed/` on the feature branch + PR (never merge). Ignore others’ in-progress |
| Critic | Plan **Done when** + diff |

Plans must be **self-contained** (Goal, Steps with verify commands, Done when).
Executors open the file first; do not re-plan unless Done when is impossible.

## Naming

- Tracked: `kebab-case-slug.md` — **Slug** is the stem without `.md`
- Untracked (local-only): `kebab-case-slug.local.md` — same **Slug** without
  the `.local` suffix; gitignored by `.plans/.gitignore` (`**/*.local.md`)
- **Fresh drafts default to `<slug>.local.md`** (private/uncommitted); `/draft --promote`
  publishes to a tracked `<slug>.md`, or `/draft --shared` creates one directly
- `/work <slug>` matches either `slug.md` or `slug.local.md` under ready lanes
  (or your own `in-progress/`)
- Optional on completion: `YYYY-MM-DD-<slug>.md` (or `…local.md`) under `completed/`

## Checker

Optional: `python3 scripts/check_plans.py` (path under a known lane, required
sections for executable lanes; flags obsolete `Lane:` / `Status:` headers).
