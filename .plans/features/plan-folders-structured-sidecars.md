# Plan: Plans become folders — markdown plus structured sidecars

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work. -->

- **Value:** high
- **Priority:** P1
- **Slug:** plan-folders-structured-sidecars
- **Preferred models:** reasoner, frontier, planner
- **Assignee:** ai
- **Depends on:** anchor-cli-primary-interface
- **Release:** plan-folders
- **Soft coord:** `lane-transition-log` (ships first, writes `.plans/logs/*.csv`;
  Step 6 migrates those events into per-plan `events.csv` — expected rework,
  agreed 2026-09-23), `linear-plans-backend` (a *remote* backend for the same
  data; this plan keeps the local tree and must not fork the read interface),
  `decision-graph-token-efficiency-review` (measured-savings methodology),
  `plan-scoped-dynamic-context` (its consumer)

## Likely touch points
- `scripts/plan_lease.py` — `claim_and_move()`, the atomic-move claim
- `scripts/plan_select.py` — `inventory_ready()`, header parsing per plan
- `scripts/plan_parse.py` — markdown header/section parsing
- `scripts/plan_board.py` — lane scan
- `scripts/check_plans.py` — lane scan
- `scripts/fleet_watch.py` — lane scan
- `scripts/pending_merges.py` — plan lookup by slug
- `scripts/work_once.py` — claim + path reporting
- `scripts/batch_dispatch.py` — touch-point parsing
- `scripts/release_progress.py` — scans every lane for `Release:`
- `scripts/anchor.py` — scaffold + upgrade of the `.plans/` tree
- `mcp/project-orchestrator/coordinator.py` — plan refs over MCP
- `mcp/anchor-prompts/server.py` — plan lookup
- `.plans/.gitignore` — the `*.local` convention
- `anchor/scaffold/plans/.gitignore` — its scaffolded twin
- `scripts/check_plans.py:52` — the one depth-aware `README.md` skip

## Progress
- [x] Step 1: Measure what is actually expensive today
- [x] Step 2: Decide the layout and write an ADR
- [x] Step 3: One access module; port the flat-file tree behind it unchanged
- [x] Step 4: Folder layout + `.local/` gitignore convention
- [x] Step 5: Generated index
- [x] Step 6: Sidecars — events, structured metadata, assets
- [x] Step 7: MCP surface + migration
- [ ] Step 8: Settle the unmerged branch with the operator
- [ ] Step 9: Revise the ADR: index schema with stable ids, parser choice
- [ ] Step 10: Implement the structured index and `var/`
- [ ] Done when holds

## Goal
A plan is a **folder**. `index.yaml` holds the metadata that lives in the
markdown header today, machine-readable without parsing prose. `README.md` is
the **succinct root** — enough to understand the plan, with detail broken into
sibling files the index references. Sidecars (`events.csv`, `*.log`, `assets/`)
carry events and binaries. `foo-bar.local.md` becomes `foo-bar.local/`. A generated index makes
whole-tree queries cheap without reading every plan. Lanes stay directories,
the claim stays an atomic move, and `.local` folders stay untracked.

## Design revision (operator, 2026-11-26)

Where this section disagrees with older text below, this section wins.

- `index.yaml` holds metadata **and** every machine-read part of a plan: steps,
  acceptance criteria, constraints, risks and progress. `README.md` keeps goal,
  context and other prose. A field lives in one place only.
- Each criterion, step, constraint and risk has a stable id (`ac1`, `c2`).
  Ids are never renumbered or reused.
- A step lists the criteria it serves, plus `touches` as file and symbol names
  (no line numbers) and a verify command. A criterion lists its touches and tests.
- A constraint can be marked global, meaning every prompt slice includes it.
- Progress is written by the CLI, never patched by a model.
- `<plan folder>/var/` holds local-only files such as rejected patches. It is
  ignored by `*/*/var/` in `.plans/.gitignore` and its scaffold twin
  (committed as `257c7f6` on `feature/plans-var-gitignore`, not yet merged).
- No generated per-criterion chunk files: slices are built in memory.

**State on 2026-11-26.** Progress for Steps 1-7 was already checked, but
`feature/plan-folders-structured-sidecars` (`0648c88`) is still unmerged and no
review notes in this plan say why. It reads only a flat `index.yaml` subset
(no PyYAML), which cannot hold the nested steps and criteria above, and it edits
both `.gitignore` files. Do not rebuild or extend it before Step 8.

**Open decision (Step 9).** Parser for nested data: a PyYAML dependency, or a
bounded stdlib reader for a defined nested subset. The file stays `index.yaml`.
Either way malformed input is an error.

## Change map (operator, 2026-11-26)

`plan-change-map-yaml-footer` ships first as a `## Change map` YAML block in the
plan markdown. Folder plans move it into `index.yaml` under `changes`, keeping
the same keys (`id`, `path`, `symbol`, `action`, `why`, `steps`) plus
`criteria` (criterion ids). Symbols, never line numbers.

- It replaces the separate file-and-symbol lists on steps and criteria above:
  each target is written once and links to its steps and criteria.
- Reuse that plan's reader and validator; Step 9's parser decision starts from
  its stdlib reader.
- Targets are checked on promote and at work start. An executor may add a target
  with a reason. The map is advisory; file scope stays enforced.
- Optional. Traditional markdown plans, and folder plans without `changes`,
  stay fully supported (operator, 2026-11-26). Slicing a plan for a lean model
  uses the map when present and falls back to touch points and the diff when
  not. Migration copies an existing footer block and never invents one.

## Why folders, not a database
Recorded because this plan previously proposed a `*.local.nosql` document
store, and the operator redirected on 2026-09-23. The redirect is right, for
reasons worth keeping:

- **The claim survives.** Today `claim_and_move()` renames a file between lane
  directories; the rename *is* the claim, and it is atomic. A directory rename
  is equally atomic, so the folder design keeps the concurrency guarantee
  unchanged. A database would have replaced a proven single-writer mechanism
  with one needing fresh proof — this plan's largest risk, now gone.
- **Path stays authoritative.** `.plans/README.md`'s central rule survives
  intact rather than being reinterpreted.
- **Git tracking stays trivial and selective.** `*.local.md` becomes
  `*.local/`; a one-line gitignore change keeps per-plan privacy, and a
  *tracked* plan folder brings its sidecars and assets with it.
- **Rich media becomes possible at all.** A screenshot, a profile trace or a
  failing-run log has nowhere to live today, and would have been an awkward
  blob in a document store.
- **Markdown stays human-editable and diffable** in review, which is most of
  why it was chosen.
- **Metadata belongs in `index.yaml`, not a markdown header** (operator,
  2026-09-23). Today every picker re-parses prose to recover `Priority`,
  `Value`, `Preferred models`, `Assignee`, `Depends on` and `Release`. Those
  are structured data and should be read, not scraped. This is the real
  "db layer" from the original brief — per-plan records, no database.
- **The strongest evidence is `## Likely touch points`.** During this session
  its bullets were malformed twice, and `batch_dispatch.py` silently produced
  garbage entries (`` `.claude/commands` `` from a two-path bullet) rather
  than failing — a conflict detector quietly seeing the wrong files. A typed
  list in `index.yaml` cannot be malformed that way, and a schema check can
  reject it loudly. Moving touch points into the index is the clearest
  single win available here.
- **`README.md` is the succinct root**, with detail in referenced siblings.
  An agent reads `index.yaml` + `README.md` to decide, and opens a detail file
  only when it needs that section — which is the saving the original brief was
  reaching for, without a database.
- **`README.md` is the plan document** (operator, 2026-09-23), not `plan.md`.
  Browsing into `.plans/bugs/foo-bar/` on GitHub or GitLab then renders the
  plan automatically, with no tooling and no new convention to learn. This repo
  already uses README-in-folder throughout (`mcp/*/README.md`,
  `platforms/local-models/README.md`, `.plans/README.md`). The slug comes from
  the **directory** name with `.local` stripped — the same rule as today's
  filename, applied one level up.

## Context read
- `scripts/plan_lease.py` — "(`bugs/` or `features/`) **moves** it into
  `.plans/in-progress/` … with the move, so ownership is never skipped". The
  move is the claim.
- **19 glob/iterdir sites across 9 files** (`plan_select`, `plan_lease`,
  `plan_board`, `check_plans`, `fleet_watch`, `pending_merges`, `anchor`,
  `mcp/anchor-prompts/server.py`, `mcp/project-orchestrator/coordinator.py`)
  assume `lane/*.md`. That count is the migration's real size and the reason
  Step 3 comes before any layout change.
- `.plans/.gitignore` — ignores `**/*.local.md` and `.leases/` only. Its
  scaffolded twin `anchor/scaffold/plans/.gitignore` matches.
- `scripts/release_progress.py` — iterates every non-dot lane dir, globbing
  `*.md`. A folder layout changes what "a plan" is for this scan.
- **Nine sites skip `README.md` by name during lane scans** (`plan_select.py`
  ×4, `plan_board.py` ×2, `coordinator.py` ×2, `release_progress.py`). They are
  non-recursive today, so a plan folder's `README.md` sits one level deeper and
  is unaffected — but every one of them is a blanket *name* check, and becomes
  a silent plan-dropper the moment any scan recurses. `scripts/check_plans.py:52`
  is the exception and the model to copy: it tests **depth**
  (`rel.parts == ("README.md",)`), so it skips only the lane-level README.
- **Not read: the "Intel" harness by "Closed Loop".** No copy or citable
  reference was available. Its practices motivated this work but are **not**
  encoded here; Step 1 may still gather them, but the folder design stands on
  Anchor's own constraints.

## Dependencies (how to fill)
`anchor-cli-primary-interface` is a hard dependency (revised 2026-09-23, when
the operator made the CLI the root of this release). It builds
`scripts/plan_store.py` — the 19-glob-site consolidation that was previously
**this** plan's Step 3 — and proves the module hides the layout. This plan then
adds the folder layout *behind* that module rather than creating it, which is
what keeps the CLI's verbs from being written twice.

`lane-transition-log` is settled to ship first and is soft coord, not a
blocker — its `.plans/logs/` CSVs are migrated by Step 6.

## Constraints
- **The claim stays an atomic single rename.** A plan must never be two things
  that have to move together. This rules out the sidecar-beside-the-file layout
  (`bugs/foo.md` + `bugs/foo.d/`): two moves is a torn claim. Step 2 must adopt
  folder-as-plan or justify an alternative that is still one rename.
- **`README.md` stays plain markdown.** No front matter and no schema on the
  prose, so a git host renders it on sight. Machine-read sections move to
  `index.yaml` (design revision). A plan not yet restructured keeps them in
  `README.md` and must still read correctly.
- **Every `README.md` skip must become depth-aware before any scan recurses.**
  Nine sites currently skip by name alone; under this layout that name is a
  plan. Copy `check_plans.py:52`'s form — skip the lane-level README only.
- **`index.yaml` is authoritative for metadata; markdown is authoritative for
  prose.** No field lives in both. A plan's lane still comes from its
  directory, never from the index — `Status:`/`Lane:` stay banned.
- **A malformed `index.yaml` is an error, never a silent default.** The
  failure this design exists to remove is quiet mis-parsing; a schema
  violation must name the file and stop.
- **Don't make the model deterministic — wrap it in tools that are.** Index
  generation, queries and the claim are plain tested code.
- **No cost claim without Step 1's measurement**, and be honest about what
  cannot improve: reading the one plan you are executing is unchanged. The
  saving is in whole-tree surveys, not in the plan itself.
- Python 3.10+, stdlib-only. `csv`, `json` and (if needed) an index in
  `sqlite3` are all stdlib; a third-party dependency needs an ADR reason.
- Assets are files on disk, not blobs in an index. Large binaries belong in the
  plan folder's `var/` unless the operator deliberately tracks them.
- No step deletes plan content. The flat tree stays readable until Step 7's
  migration is proven.

## Conventions
Python 3.10+, flat `@dataclass` records and module-level functions, matching
`plan_select.py`. No inheritance. `pytest` with `tmp_path`; concurrency tests
for anything touching the claim.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Measure.** Where does the cost actually go — pickers parsing every plan's headers, an agent surveying the tree, or reading one plan? Instrument `/work` bare pick, `/review` plan mode, `plans_suggest_dependencies`, `release_progress --list`. Separate *tool* I/O from *agent context* | measurement script, notes | A table of real before-numbers, reproducible; the split between tree-survey and single-plan cost is explicit | reasoner |
| 2 | **ADR: layout + index schema.** Settle folder-as-plan (`lane/<slug>/README.md`, slug from the directory name); define `index.yaml`'s schema (the six header fields, typed `touch_points`, and the detail-file manifest); name sidecars and the `.local` convention; state what a tracked plan folder may contain. **Settle the YAML dependency**: PyYAML is declared in `scripts/requirements.txt` but `work_once.py:68` treats it as optional with a crude fallback. Core plan metadata cannot sit behind an optional import — either make it required for plan tooling, or restrict `index.yaml` to a flat subset a small stdlib reader handles. Note `tomllib` is 3.11+ and this repo targets 3.10 | ADR under `anchor/` | ADR names one layout, shows it is one rename, records the rejected sidecar-beside-file option, and states the YAML-dependency decision with its reason | reasoner |
| 3 | **Confirm the inherited module still hides the layout**, then convert the nine `README.md` skips to the depth-aware form. `anchor-cli-primary-interface` built `scripts/plan_store.py` and proved it against a test-only alternate layout; this step re-runs that proof before relying on it, and fixes the skips that a folder layout turns into plan-droppers | `scripts/plan_store.py`, the 9 listed files | Alternate-layout proof still passes; no skip tests a bare filename; full suite green | reasoner |
| 4 | **Folder layout + gitignore.** Teach the module to read a plan as `lane/<slug>/index.yaml` + `README.md`, keeping flat-file reads working. Metadata comes from the index; prose from README and its referenced detail files. On disagreement between `index.yaml`'s slug and the directory name, the **directory wins** (path is authoritative) and the mismatch is reported, never silently reconciled. `**/*.local/` in both `.plans/.gitignore` and the scaffolded twin | `scripts/plan_store.py`, both `.gitignore` files | Mixed tree (some flat, some folders) reads correctly; a `.local/` folder is ignored, a tracked folder is not; **concurrency test proves the claim is still one atomic rename** | reasoner |
| 5 | **Generated index.** Build it from the tree, keyed for Step 1's expensive queries; regenerate cheaply and detect staleness. The index is a cache — deleting it must only cost time, never data | index module, tests | Queries answered from the index match a full scan exactly; deleting the index and regenerating yields identical results; measured cost beats Step 1's baseline, reported | reasoner |
| 6 | **Sidecars.** `events.csv` (migrating `lane-transition-log`'s `.plans/logs/` files into their plan's folder), structured `*.yaml` metadata, `*.log`, and an `assets/` convention | `scripts/plan_store.py`, event/migration modules | Events land in the right plan folder; a migrated log matches its source row-for-row; an asset round-trips | reasoner |
| 7 | **MCP + migration.** Back `project-orchestrator` with the module, unchanged tool signatures. Migrate flat plans to folders with a consistency check that fails loudly on divergence; flat stays readable until it is clean | `mcp/project-orchestrator/*`, migration script | MCP tests unchanged; consistency check green across a full `/draft` → `/work` → `/review` cycle | reasoner |
| 8 | **Settle the branch.** Present `0648c88` to the operator: review as is, rework on top, or drop. Record the answer here. Reconcile its `.gitignore` edits with `*/*/var/` | plan notes | The operator's decision is written in this plan | human decision |
| 9 | **Revise the ADR and schema** for the design revision: sections, stable ids, step-to-criterion links, global constraints, parser choice | ADR under `anchor/` | Every item in the design revision and the change map section maps to a schema rule; parser decision recorded with its reason | reasoner |
| 10 | **Implement** the schema, loud validation, CLI-written progress and the `var/` convention, keeping unrestructured plans readable | `scripts/plan_store.py`, tests | Nested steps and criteria round-trip; duplicate or unknown ids fail naming the file; a flat plan still reads | reasoner |

## Risks
- **19 call sites is the real cost, and it is now paid by the dependency.**
  `anchor-cli-primary-interface` consolidates them. The risk transfers rather
  than disappearing: if that module leaks layout assumptions, this plan
  inherits the problem *after* a CLI has been built on it. Mitigation: Step 3
  re-runs the alternate-layout proof before relying on it, and stops here if
  it fails rather than working around it.
- **A torn claim.** Any layout needing two moves breaks concurrency subtly and
  rarely. Mitigation: the single-rename constraint plus Step 4's concurrency
  test.
- **The saving may be small.** Reading the plan you are working on cannot get
  cheaper. Mitigation: Step 1 separates the two costs before any build; a small
  number is a real result and grounds for stopping.
- **Repo bloat from assets.** Tracked binaries are forever. Mitigation:
  Step 2 states what a tracked folder may hold; default large assets to `var/`.
- **Mixed-state confusion.** Half folders, half files. Mitigation: Step 4 makes
  both readable simultaneously and Step 7 gates on a consistency check.
- **Index drift.** A stale index silently answering wrong is worse than no
  index. Mitigation: it is a pure cache, with staleness detection and an
  equality test against full scan.

## Escalation triggers
- Step 1 shows the tree survey is not a material cost → back to planner; the
  remaining value (sidecars, assets) is a smaller, different plan.
- Step 3 cannot consolidate the glob sites without behavior change → stop.
- Step 4's concurrency test shows any claim weakening → architectural, human.
- Scope reaches `/work`, `/review` or `/draft` doctrine rewrites → separate plan.

## Done when
- An ADR records the layout, proves it is a single atomic rename, names the
  rejected alternatives, and settles whether YAML parsing is a hard dependency
  for plan tooling or a flat subset read by stdlib.
- `index.yaml` carries the six header fields plus typed `touch_points`; no
  picker parses prose to recover metadata.
- A malformed `index.yaml` fails loudly, naming the file — verified by test.
- A slug disagreeing with its directory name is reported, and the directory
  wins.
- All 19 glob sites go through one access module.
- `lane/<slug>/README.md` and a flat `lane/<slug>.md` both read correctly, and
  the slug resolves identically from either; `**/*.local/` is ignored in this
  repo and in the scaffold.
- No `README.md` skip anywhere tests a bare filename — all are depth-aware, so
  a plan's own README can never be silently dropped.
- A concurrency test proves the claim is still atomic and single-writer.
- The index is a pure cache: deleting and regenerating it changes no answer,
  and its results equal a full scan.
- `events.csv` carries migrated `lane-transition-log` events row-for-row; an
  asset round-trips.
- Measured cost is reported against Step 1's baseline, with tree-survey and
  single-plan costs stated separately.
- No plan content was deleted; the flat tree still reads.
- `python3 -m ruff check .`, `python3 -m pytest -q`,
  `python3 scripts/check_docs_sync.py` all pass.
- `index.yaml` carries steps, acceptance criteria, constraints, risks and
  progress with stable ids; duplicate, reused or unknown ids fail loudly.
- No field is stored in both `index.yaml` and `README.md`.
- Files under a plan folder's `var/` are untracked in this repo and in a
  scaffolded project.
