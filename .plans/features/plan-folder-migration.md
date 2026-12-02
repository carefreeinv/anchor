# Plan: Ship a plan-layout migration — this repo *and* every dependent project

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work. -->

- **Value:** high
- **Priority:** P1
- **Slug:** plan-folder-migration
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** plan-folders-structured-sidecars
- **Release:** plan-folders
- **Soft coord:** `lane-transition-log` (its `.plans/logs/*.csv` events are
  relocated into each plan's folder by the same pass), `plan-session-chunks`
  (adds `sessions/` to the same folders — migrate the layout first),
  `anchor-project-update-diff` (owns `--upgrade` reporting)

## Refresh 2026-12-01
- Depends on `plan-folders-structured-sidecars`. Tracked plans are now allowed in this repo, so the migration must handle both `<slug>.md` and `<slug>.local.md` (sticky `.local`) and must not rename an `in-progress/` plan that holds a lease (leases are keyed by filename).

## Likely touch points
- `scripts/plan_store.py` — the access module that must read both layouts
- `scripts/plan_lease.py` — lease filenames encode the plan's relative path
- `.plans/.leases` — live lease files whose names change with the plan path
- `scripts/check_plans.py` — the validator that should gate the result
- `.plans/README.md` — the process contract, which documents the layout
- `anchor/scaffold/plans/README.md` — its scaffolded twin
- `scripts/anchor.py` — `upgrade_project()`, `PLAN_SCAFFOLD_FILES`, `FLEET_FILES`,
  and `.anchor-manifest.json` writing
- `.claude/commands/anchor.md` — base `/anchor <path>`, run from the Anchor repo
- `.grok/skills/anchor/SKILL.md` — its full-procedure twin (257 lines)
- `platforms/claude-code/commands/anchor.md` — the **scaffolded** `/anchor`, which
  defaults to the current tree; this is what a dependent project's operator runs
- `platforms/grok-build/skills/anchor/SKILL.md` — the scaffolded Grok twin
- `docs/docs/skills/anchor.md` — published mirror
- `anchor/scaffold/plans` — the tree new projects are scaffolded from
- `scripts/plan_parse.py` — header parsing the converter reuses

## Progress
- [ ] Step 1: Back up first — there is no git safety net
- [ ] Step 2: Converter: one plan, mechanical only, reversible
- [ ] Step 3: Dry-run the whole tree and triage what cannot convert
- [ ] Step 4: Migrate, lane by lane, lowest-risk first
- [ ] Step 5: Relocate leases and event logs
- [ ] Step 6: Validate; per-project opt-in to reject the old layout
- [ ] Step 7: Ship it — scaffold, manifest, upgrade detection, docs
- [ ] Step 8: Write the removal condition for the temporary skill section
- [ ] Done when holds

## Goal
A **shipped migration tool** converts a `.plans/` tree from flat files to the
folder layout — in this repo and in any Anchor-scaffolded project — without
losing a line of content, reversibly, idempotently, and at each project's own
pace. Anchor keeps reading both layouts for as long as unmigrated projects
exist.

## Revision (operator, 2026-11-26): convert during upgrade

An Anchor upgrade batch-converts **all** of a project's flat markdown plans, in
every lane, into equivalent plan folders. This replaces the 2026-09-23 rule that
`anchor --upgrade` only detects and reports. The safety rules stay and run
inside the upgrade:

1. Take a backup outside the repo and verify that it restores.
2. Dry-run the whole tree and print what will convert and what will not.
3. Convert; verify counts and bytes. If verification fails, restore the backup.
4. Skip and report leased or unparseable plans; the flat reader keeps them usable.
5. Never stage or commit. Tracked plans are left as a reviewable `.plans/` diff.

`--dry-run` changes nothing, and `--no-migrate-plans` upgrades without
converting. The upgrade also delivers the `*/*/var/` ignore rule before it
creates any plan folder. The `/anchor` skill remains the place to resolve the
plans a conversion skipped.

## Where the operator drives it: `/anchor`, temporarily
Migration is a **one-time-per-project** operation, so it belongs in the skill
that already exists to conform a project to current Anchor — `/anchor` — and
it belongs there **temporarily** (operator, 2026-09-23).

There are two `/anchor` surfaces and the distinction matters:

- **Base `/anchor <path>`** (`.claude/commands/anchor.md` +
  `.grok/skills/anchor/SKILL.md`) — run from the Anchor repo *against another
  project*. This is how we migrate a project we maintain.
- **Scaffolded `/anchor`** (`platforms/claude-code/commands/anchor.md` + the
  Grok twin) — defaults to the **current** tree and focuses on check/upgrade.
  This is what a dependent project's own operator runs on themselves, and it is
  the surface that actually matters for repos we do not touch.

**Temporary means it has a removal condition, written down.** A migration
section that outlives its usefulness is permanent doctrine cost in a file
loaded on every invocation of the skill. The section carries an explicit
marker naming what must be true before it is deleted (every project we know of
reports `plans_layout: folders`, and the flat-layout reader is retired), and
Step 8 exists to remove it. Nothing about this is "we'll clean it up later".

## Why a script alone is not enough
The operator's framing (2026-09-23) is **AI + scripts**, and the split is not
arbitrary — it follows the standing rule that the model is wrapped in
deterministic tools, never made deterministic itself:

| Deterministic — script | Judgment — AI, under `/anchor` |
|---|---|
| Header → `index.yaml`, body → `README.md` byte-identical | Reading a triage report and deciding what a non-conforming plan *meant* |
| Round-trip / revert, idempotence | An unparseable or hand-mangled header a converter refuses |
| Backup, restore drill, diff | Duplicate slugs, `<slug>.md` **and** `<slug>/` both present |
| Lease relocation, event-log migration | Whether a tree is safe to migrate at all (dirty, mid-claim, non-standard) |
| Count and byte-equality checks | Reporting to the operator and stopping when it is not routine |

The script must **refuse and report** anything it cannot do mechanically; the
skill is where a model reads that report, resolves the handful of odd cases
with the operator, and re-runs. Neither half is optional: a script alone
cannot triage 125 heterogeneous hand-written files, and a model alone cannot
guarantee byte-equality across them.

## Two very different environments
This is the plan's central complication: the same tool runs against trees with
opposite safety properties.

| | This repo | A dependent project |
|---|---|---|
| Plans tracked? | **No** — 124 of 125 are `*.local.md`, untracked | **Yes** — `.plans/` is scaffolded git-tracked; only `*.local.md` is ignored (`anchor.py:183-190`) |
| Undo | None. Backup is the only recovery | `git checkout` / `git revert` for tracked plans; untracked `.local` ones still need the backup |
| Migration is | A local operation | A **tracked commit** — plans-only, so the light path applies (`CLAUDE.md`) |
| Who runs it | Us, once | Each project's operator, whenever they choose |
| Anchor version | Current | Possibly an older scaffold |

The consequence that shapes every step: **we cannot flag-day this.** Projects
upgrade on their own schedule, so Anchor must read both layouts indefinitely,
and "reject the old layout" can only ever be opt-in **per project**, after
that project has migrated.

## Context read
- **125 plans**: `drafts/` 65, `completed/` 54, `bugs/` 4, `features/` 1,
  `review-needed/` 1. `in-progress/`, `ambiguous/` and `blocked/` are empty
  **today**, which will not stay true — Step 4 must handle a claimed plan.
- **Only 10 files under `.plans/` are tracked** (`git ls-files .plans/`):
  `.gitignore`, `README.md` and eight `.gitkeep`s. **Every one of the 125
  plans is untracked**, because they are `*.local.md`. There is therefore
  **no `git checkout` to undo a bad migration** — this is the single most
  important fact in this plan and the reason Step 1 exists.
- `scripts/plan_lease.py:76` — a lease filename is the plan's relative path
  with `/` replaced by `__`, plus `.json`. Changing a plan's path changes its
  lease filename, so a live claim must be relocated, not orphaned.
- `.plans/logs/*.csv` — where `lane-transition-log` writes events; the folder
  layout wants them per-plan.

## Dependencies (how to fill)
`plan-folders-structured-sidecars` is a hard dependency: the access module must
read both layouts *before* anything is converted, or the tree is unreadable
mid-migration. That plan explicitly stops at "both formats read correctly";
this plan is the conversion it hands off, packaged so other projects can run
it too.

## Constraints
- **Back up before touching anything, and verify the backup restores.** An
  untracked tree has no undo. A backup that was never test-restored is not a
  backup.
- **Mechanical only.** Header → `index.yaml`; the entire remaining body →
  `README.md`, byte-identical. **Do not** split prose into detail files in
  this plan — that is editorial judgment, it cannot be verified mechanically,
  and it would make "no content lost" unprovable. Splitting happens later,
  per plan, by whoever edits it.
- **Reversible per plan.** Every conversion must be undoable to the exact
  original bytes, proven by round-trip test, not asserted.
- **Idempotent.** Re-running over an already-migrated plan is a no-op, never a
  double-wrap (`<slug>/<slug>/`).
- **Never migrate a leased plan out from under its owner.** A plan with a live
  lease is skipped and reported unless its lease is relocated atomically in the
  same operation.
- **Preserve `.local`**, exactly as today's agent move rule requires: the
  suffix moves from the filename to the directory and is never dropped.
- **No content edits.** Not reformatting, not fixing the malformed touch-point
  bullets this session found, not normalizing headers. Wrong content migrates
  as-is and is fixed afterwards, in its own change, where it is reviewable.
- **The tool ships; it is not a one-off script.** It goes in `FLEET_FILES` so
  scaffolded projects get it, and it must run against a project directory it
  is pointed at — never assume it lives inside the tree being migrated.
- **Upgrade converts, never silently.** `anchor --upgrade` batch-converts after a
  verified backup and a printed preview, and reports every converted and skipped
  plan. `--no-migrate-plans` opts out. It never stages or commits.
- **Anchor reads both layouts for as long as unmigrated projects exist.** No
  step may make the flat layout unreadable framework-wide. Rejecting it is a
  per-project setting, switched on only after that project migrates.
- **A dependent project's migration is a plans-only commit** — entirely under
  `.plans/`, so it takes `CLAUDE.md`'s light path. The tool must leave a clean,
  reviewable diff and must not stage anything outside `.plans/`.
- **Tolerate older scaffolds.** A project may be several Anchor versions
  behind. Detect the layout from the tree, not from an assumed version.
- Python 3.10+, stdlib-first, matching the access module's dependency decision.

## Conventions
Python 3.10+, flat functions, `pytest` with `tmp_path`. Every test that asserts
"no content lost" compares bytes, not rendered text.

## Possible later extension: per-AC chunk files (not in scope here)

Idea only; this migration must not create them. Once plans are folders (see
`plan-folders-structured-sidecars`), each `## Done when` item could get a generated
chunk file inside the plan folder for targeted critic/executor context. Migration's only
job here is to keep Done-when items intact and numbered where it rewrites them, so that
extension stays possible. Never as sibling `<slug>.<N>.local.md` files next to the plan.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Backup + restore drill.** Snapshot the whole `.plans/` tree (including untracked plans, leases and logs) to a timestamped archive outside the repo. Then **restore it into a scratch directory and diff against the original** — a backup nobody restored is not a backup | backup script | `diff -r` between original tree and restored copy is empty; the archive is outside the repo and not gitignored away | reasoner |
| 2 | **Converter, one plan at a time.** `convert(plan_path) -> folder`: parse the markdown header into `index.yaml`, write the remaining body to `README.md` **byte-identical**, create the folder preserving `.local`. Provide `--revert`. Skip and report a plan whose header cannot be parsed rather than guessing | `scripts/` converter + tests | Round-trip test over a corpus: convert then revert yields byte-identical input for every one of the 125 plans; re-running convert is a no-op | reasoner |
| 3 | **Dry-run the whole tree, triage failures.** Run the converter in report-only mode across all lanes. Classify every plan that would not convert cleanly — missing headers, odd field spellings, duplicate slugs, a `<slug>.md` and `<slug>/` both existing. Fix the *converter* or list the plan for manual handling; do not edit plan content to suit the tool | report file | A triage list naming every non-clean plan and its reason; zero unexplained failures | reasoner |
| 4 | **Migrate this repo, lane by lane, lowest risk first**: `completed/` (54, archival) → `drafts/` (65, not executing) → `bugs`/`features`/`review-needed` (6, live). Verify after each lane before starting the next. Skip any plan with a live lease and report it. This repo is the tool's first and hardest consumer — untracked plans, no git undo | `.plans/` tree | After each lane: plan count unchanged, every `README.md` byte-identical to the source body, `check_plans.py` clean | reasoner |
| 5 | **Relocate leases and event logs.** Rewrite lease filenames for the new paths (`plan_lease.py:76`'s encoding) and move each plan's `.plans/logs/` events into `<slug>/events.csv`. A claimed plan must remain claimed by the same agent, with its TTL intact | `.plans/.leases`, `.plans/logs/`, migration script | A plan claimed before migration is still claimed by the same agent id afterwards, TTL unchanged; migrated events match their source rows exactly | reasoner |
| 6 | **Validate; make strictness opt-in per project.** Extend `check_plans.py` to reject a flat `*.md` plan **only when that project has recorded itself as migrated** (manifest `plans_layout: folders`). A project still on the flat layout must keep passing — it is not broken, just not migrated | `scripts/check_plans.py` | Migrated tree passes; a reintroduced flat plan fails **in a migrated project**; an unmigrated project's tree still passes unchanged | reasoner |
| 7 | **Ship it: convert in `anchor --upgrade`, resolve leftovers in `/anchor`.** Add the tool to `FLEET_FILES`; record `plans_layout` in `.anchor-manifest.json`; make `anchor --upgrade` **batch-convert** an unmigrated tree (backup, preview, convert, verify, restore on failure; `--no-migrate-plans` opts out), delivering the `*/*/var/` ignore rule first. Add a clearly-delimited **temporary** migration section to both `/anchor` surfaces (base and scaffolded, Claude and Grok), carrying its own removal marker. Convert `anchor/scaffold/plans/` so new projects start as folders | `scripts/anchor.py`, both `/anchor` surface pairs, `anchor/scaffold/plans/`, docs | A freshly scaffolded project starts as folders; `--upgrade` on an unmigrated project converts every eligible plan and reports the rest; `--dry-run` and `--no-migrate-plans` leave plans byte-identical; a forced verify failure restores the original tree; all four skill files carry the same section, delimited and marked temporary; `check_docs_sync.py` OK | reasoner |
| 8 | **Write the removal condition.** The temporary section states, in the file, exactly what must hold before deletion: every known dependent project reports `plans_layout: folders`, and the flat-layout reader is retired. Record it where it will actually be seen — not only in this plan, which will be in `completed/` by then | both `/anchor` surface pairs, `anchor/` doctrine | Each section names its removal condition and the check that proves it; a grep finds every copy | mid |

## Risks
- **No undo.** 124 of 125 plans are untracked; a bad pass is unrecoverable
  without Step 1's backup. Mitigation: the restore drill, before any write.
- **A half-migrated tree nobody can read.** Mitigation: the dependency's
  both-layouts support lands first, and Step 4 verifies after each lane.
- **Silent content loss** — a body section dropped by a converter bug, in a
  file nobody reads for months. Mitigation: byte-level round-trip over the
  whole real corpus, not a sample.
- **A claimed plan orphaned mid-flight.** Mitigation: Step 5, plus the skip
  rule; the empty `in-progress/` today is luck, not a guarantee.
- **Scope creep into content cleanup.** The corpus has known defects
  (malformed touch-point bullets, stale numbers). Fixing them during migration
  makes "no content lost" unverifiable. Mitigation: the no-content-edits
  constraint.
- **Slug collision** — `bugs/foo.md` and `bugs/foo/` both present. Mitigation:
  Step 3 detects it; treat as an error, never a precedence rule.
- **Breaking a downstream project we cannot see.** The tool runs in repos with
  their own history, CI and conventions, against trees we have never read.
  Mitigation: verified backup and preview inside the upgrade, an opt-out flag,
  `git revert` for tracked plans, and the flat layout keeps working if they never migrate.
- **A stale copy of the tool.** Projects carry their own `FLEET_FILES` copies,
  so an old converter may run against a newer layout. Mitigation: the tool
  records the layout version it wrote, and refuses a tree written by a newer
  version than itself.
- **Assuming a dependent tree looks like ours.** Theirs are tracked, may have
  tracked `.md` plans alongside `.local.md`, and may sit on an older scaffold.
  Mitigation: detect layout from the tree; Step 3's triage runs there too.

## Escalation triggers
- Step 1's restore drill does not round-trip → stop. Nothing else runs until a
  backup is proven.
- Step 2's round-trip is not byte-identical for any plan → fix the converter;
  never adjust the plan to suit it.
- More than a handful of plans need manual handling → back to planner; a
  largely-manual migration of 125 plans is a different, longer plan.

## Done when
- A backup exists outside the repo and has been **restored and diffed** clean.
- All eligible plans (count taken at run time) are folders; the count before equals the count after, per lane.
- Every migrated `README.md` is byte-identical to its source body, and every
  `index.yaml` round-trips back to the original header — proven over the whole
  corpus, not a sample.
- `.local` is preserved on every migrated plan; none gained or lost it.
- Leases survive: a plan claimed before migration is claimed by the same agent
  afterwards, TTL intact.
- `.plans/logs/` events are relocated per plan, matching source rows.
- `check_plans.py` passes on the migrated tree and **fails** on a reintroduced
  flat plan **in a project recorded as migrated** — while an unmigrated
  project's tree still passes untouched.
- The tool is in `FLEET_FILES`, runs against a project directory it is pointed
  at, and refuses a tree written by a newer version of itself.
- `anchor --upgrade` on an unmigrated project converts every eligible plan in
  every lane after a verified backup, reports each skipped plan with its reason,
  and stages and commits nothing; a second run is a no-op.
- `--dry-run` and `--no-migrate-plans` leave every plan byte-identical, and a
  failed verification restores the original tree.
- Both `/anchor` surfaces (base and scaffolded, Claude and Grok — four files)
  carry the same delimited migration section, each stating its removal
  condition; the script refuses anything non-mechanical and reports it for the
  skill to resolve with the operator.
- A newly scaffolded project starts in the folder layout.
- A dependent project's migration produces a diff entirely under `.plans/`,
  suitable for the plans-only light path.
- `.plans/README.md` and its scaffolded twin both describe the new layout and
  agree.
- `python3 -m ruff check .`, `python3 -m pytest -q`,
  `python3 scripts/check_docs_sync.py` all pass.
