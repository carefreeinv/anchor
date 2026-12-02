# Plan: per-event lane-transition log under `.plans/logs/`

- **Value:** medium
- **Priority:** P2
- **Slug:** lane-transition-log
- **Preferred models:** mid, reasoner
- **Depends on:** none
- **Release:** plan-lifecycle-observability

## Coordination
<!-- Operator decision 2026-09-23. -->
**Ships first, on its own.** `plan-folders-structured-sidecars` also wants an
append-only event log; the operator settled that this plan lands first and the
folder work later migrates its CSVs. **Expect that rework** (agreed
2026-09-23): under the folder design each plan's events move from
`.plans/logs/*.csv` into its own folder as `events.csv`. Writing to
`.plans/logs/` now is still correct — the plan folders do not exist yet, and
the migration is row-for-row. Extra urgency: `plan_board.py`
on `dev` already reads `.plans/logs/*.csv`/`*.local.csv`, but `scripts/plan_log.py`
does not exist — the consumer shipped without a producer, so the board's
throughput counters silently fall back to git/mtime today. This plan closes
that gap.

## Refresh 2026-12-01
- `plan-folders-structured-sidecars` (features/, P1) moves plan metadata to typed `index.yaml` fields. Implement against the parsed-plan interface, not prose scraping, so this survives that layout change; do not block on it.

## Goal

Every time a plan enters `completed/` or `review-needed/`, write one small,
self-contained CSV event file into `.plans/logs/` (default `.local.csv` —
untracked, like `.local.md` plans) so tools like the kanban board can compute
accurate throughput stats by listing/parsing plain files instead of
re-deriving timestamps from git log or filesystem mtime.

## Context read

- `scripts/plan_lease.py` — `_move_file()` (~line 347) is the **only**
  existing shared code choke point for headless lane moves, used today by
  `park()` and `return_to_ready()`. There is **no existing headless "complete"
  verb anywhere in `scripts/`** (checked `plan_lease.py`, `work_once.py`) —
  today, `in-progress/ → completed/` is performed **only** by the interactive
  agent running `/work`, via a plain `git mv`/`mv` it issues itself per the
  markdown instructions in `.claude/commands/work.md`, not through any Python
  function. This materially shapes where logging must be wired in (see
  Constraints) — it can't simply be one Python hook.
- `.claude/commands/work.md` "Finish" step / `.plans/README.md` "Finish:
  agent: git mv in-progress/ → completed/" — confirms completion is
  agent-narrated, not code-enforced, today
- `review-needed-lane` (drafts, independent — no ordering dependency) —
  introduces the `in-progress/ → review-needed/` (agent) and
  `review-needed/ → completed/` (human-only) moves this plan's second event
  type applies to. This plan's `entered_completed` event fires regardless of
  whether a project has adopted `review-needed-lane` (completion straight
  from `in-progress/` already exists today); `entered_review_needed` simply
  never fires until that lane exists. No hard dependency either direction.
- `auto-track-on-promote` (drafts) — established the precedent this plan
  reuses: a bold line in a project's `.anchor/conventions.md`
  (`set_orchestrator_in_conventions()`-style get/set functions in
  `scripts/anchor.py`) as the per-project opt-in toggle, rather than
  inventing a new config file format
- `.plans/.gitignore` — currently only `**/*.local.md` and `.leases/`; a new
  pattern is needed for this plan's `.local.csv` files
- `anchor/scaffold/plans/{ambiguous,blocked,bugs,completed,drafts,features,in-progress}/.gitkeep`
  + the explicit pairing list in `scripts/anchor.py` (~lines 178–182) — a new
  `.plans/logs/` dir needs the same treatment
- Design history (from drafting conversation, not to be re-litigated): a
  single shared append-only log file was considered first, which would need
  a merge-conflict-resolution script for tracked/team use; the user then
  preferred **one file per event** instead, which sidesteps that problem by
  construction (concurrent branches adding distinct files never conflict at
  the git level) — **no merge script is being built**, per that decision.
  Content format was then set to **CSV** specifically so consumers can use
  plain `csv`-module parsing instead of needing markdown/prose parsing.

## Dependencies (how to fill)

Inventoried all lanes 2026-07-12. No plan must land first. `review-needed-lane`
is a soft, non-blocking, bidirectional-independent relationship (see Context);
`plans-kanban-board` (features/) is the primary intended **consumer** of this
log and should prefer reading it once both exist, but does not require it —
see that plan's own fallback constraint.

## Depends on (detail)
- none

## Constraints

- **Location & naming:** `.plans/logs/<timestamp>-<slug>-<event>-<disambiguator>.csv`
  (or `.local.csv` — see tracked/untracked below), where `<timestamp>` is
  `YYYY-MM-DDTHH-MM-SS` (filesystem/URL-safe, no colons), `<event>` is one of
  `entered-completed` / `entered-review-needed` today (string, extensible
  later), and `<disambiguator>` is a short random hex (e.g. 4 chars) purely
  to guarantee filename uniqueness on a same-second collision from two
  different machines/agents — **not** a merge mechanism, just collision
  avoidance on the write path.
- **One file = one event, content is authoritative.** Each file holds exactly
  one CSV data row, **no header row** (the file itself is the unit):
  `timestamp,slug,event,from_lane,to_lane` — ISO 8601 timestamp. Consumers
  must parse the **content**, not the filename, as the source of truth (the
  filename is for human `ls`/sort convenience only; a manually-renamed file
  must still parse correctly from its body).
- **Default untracked, opt-in tracked, project-wide (not per-file):** default
  extension is `.local.csv`, covered by a new `**/*.local.csv` line in
  `.plans/.gitignore` (add alongside the existing `**/*.local.md` line — do
  not replace it). A project may opt in to a **tracked** history via a bold
  line in `.anchor/conventions.md` (e.g. `**Track plan-transition log:**
  yes`), reusing the exact get/set-in-conventions mechanism `auto-track-on-promote`
  established — when set, `plan_log.py` writes bare `.csv` (no `.local`)
  instead. This is a project-wide switch, not a per-file human rename (unlike
  `.local.md` plans) — renaming thousands of individual append-only event
  files by hand isn't a workable "promote" story.
- **No merge script.** Per-event files are additive; two branches/worktrees
  each adding their own new files is a conflict-free git operation by
  construction. This was explicitly decided during drafting — do not add
  reconciliation tooling "just in case."
- **Wiring must cover the actual write paths that exist today**, not an
  idealized single hook:
  - Interactive: add one line to `.claude/commands/work.md`'s "Finish" step
    (and `.grok/skills/work/SKILL.md`'s equivalent) instructing the agent to
    run `python3 scripts/plan_log.py <slug> entered-completed in-progress
    completed` immediately after the `git mv .../completed/` it already
    performs (and, once `review-needed-lane` ships, the analogous line for
    `entered-review-needed`). This is markdown-instruction wiring, not a code
    hook, because no code hook exists for this transition today.
  - Headless: no headless "complete" verb exists yet to hook — if/when one is
    added to `plan_lease.py`/`work_once.py` in the future, it must call
    `plan_log.log_event()` directly rather than shelling out; note this as a
    forward-compatibility requirement, not something to build now
    (`park()`/`return_to_ready()` moves are not in this plan's scope — they
    aren't the events the board needs)
- **Growth is unbounded** and out of scope for v1 — no rotation/pruning/archiving
  logic; note it as an accepted future concern, not something to solve here
- No new third-party dependency — stdlib `csv`, `pathlib`, `secrets` (for the
  disambiguator) only, consistent with every other fleet script

## Conventions

Python 3.10+, stdlib only, small pure functions (`log_event()`, a thin CLI
`main()`), matching the house style of `plan_lease.py`/`plan_select.py`.
Markdown edits to `.claude/commands/work.md`/`.grok/skills/work/SKILL.md`
follow their existing house style (numbered steps, no prose bloat).

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add `scripts/plan_log.py`: `log_event(plans_root, slug, event, from_lane, to_lane) -> Path` writes one CSV file per Constraints (default `.local.csv`; reads the `.anchor/conventions.md` tracked-toggle to decide extension); thin CLI wrapper `python3 scripts/plan_log.py <slug> <event> <from> <to>` | `scripts/plan_log.py` | Unit test: calling it twice for the same slug/event in the same second produces two distinct files (disambiguator works); content round-trips via `csv.reader` | mid |
| 2 | Add the `**Track plan-transition log:** yes|no` get/set functions in `scripts/anchor.py`, mirroring `parse_orchestrator_from_conventions`/`set_orchestrator_in_conventions` exactly; default (absent or `no`) = `.local.csv` | `scripts/anchor.py` | Round-trip unit test on a fixture `conventions.md`, mirroring the orchestrator line's existing test | mid |
| 3 | Add `**/*.local.csv` to `.plans/.gitignore` (both `anchor/scaffold/plans/.gitignore` source and any already-scaffolded copy relevant to this repo's own tree) | `anchor/scaffold/plans/.gitignore` | Fresh scaffold's `.plans/.gitignore` ignores a fixture `.local.csv` file; `git status` confirms | small |
| 4 | Add `anchor/scaffold/plans/logs/.gitkeep` + its pairing entry in `scripts/anchor.py` (~line 178 area, same pattern as the other lane dirs) | `anchor/scaffold/plans/logs/.gitkeep`, `scripts/anchor.py` | Fresh scaffold of a fixture project creates `.plans/logs/` | small |
| 5 | Wire the interactive write: one line in `.claude/commands/work.md`'s Finish step invoking `plan_log.py` after the existing `git mv → completed/`; mirror in `.grok/skills/work/SKILL.md` | `.claude/commands/work.md`, `.grok/skills/work/SKILL.md` | Side-by-side parity check; manual dry-run of `/work`'s documented Finish sequence includes the new line in the right place | small |
| 6 | Document the log's existence, format, and tracked/untracked toggle in `.plans/README.md` and a docs mirror if the site documents fleet scripts | `.plans/README.md`, `docs/` (if applicable) | Doc build passes; describes only shipped behavior | small |
| 7 | `/commit-prep` pass before this plan is considered done | repo-wide | `/commit-prep` reports green | small |

## Risks

- Interactive agents forgetting the extra `plan_log.py` invocation (since it's
  a markdown instruction, not code-enforced) → accepted for v1 given no
  headless hook exists for this transition today; note in Risks/Deferred
  rather than pretending it's guaranteed — the board's fallback (git
  commit-time/mtime, from `plans-kanban-board`) covers gaps this creates
- A same-second collision from two machines writing the exact same
  slug+event → the short random disambiguator in the filename avoids a path
  collision; both events still get recorded as distinct files (this is a
  feature, not something to dedupe — two real events did happen)
- Someone expects a merge script for the tracked case and is surprised there
  isn't one → Context/Constraints state the reasoning plainly so a future
  reader doesn't "fix" this by adding one unnecessarily

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step looks overqualified for its assigned tier (boilerplate/rename/formatting
  on a frontier route) → downgrade to smaller/local model instead

## Done when

- `scripts/plan_log.py` writes one collision-safe CSV file per event, content
  parseable via stdlib `csv`, defaulting to `.local.csv` and switching to
  tracked `.csv` only via the `.anchor/conventions.md` toggle
- `.plans/.gitignore` ignores `.local.csv` by default; `.plans/logs/`
  scaffolds on fresh install and `--upgrade`
- `/work` (Claude and Grok) writes an `entered-completed` event on every
  completion, and an `entered-review-needed` event on that move once
  `review-needed-lane` ships (instruction present even if that lane doesn't
  exist yet — it simply won't be reached)
- No merge/reconciliation script exists or is implied necessary anywhere in
  the shipped docs
- `.plans/README.md` (and docs site, if applicable) describes the shipped log
  format and toggle; `/commit-prep` is green
