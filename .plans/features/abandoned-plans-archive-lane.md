# Plan: Abandoned archive lane for plans kept for posterity

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work.
     Promote with /draft --promote when ready. Path is authoritative —
     no Lane:/Status: fields. -->

- **Value:** medium
- **Priority:** P2
- **Slug:** abandoned-plans-archive-lane
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Release:** plan-lifecycle-observability
- **Soft coord:** `lane-transition-log`, `plan-folder-migration`, `plan-folders-structured-sidecars`

## Likely touch points
- `scripts/check_plans.py: KNOWN_LANES`
- `scripts/plan_select.py: NON_EXECUTABLE_LANES, OPEN_LANES, dependency_status()`
- `scripts/plan_lease.py: park(), return_to_ready()` — add `abandon()`
- `scripts/plan_board.py: COLUMN_LANES / PARKED_COLUMN_LANES`
- `scripts/anchor.py: PLANS_TREE_FILES`
- `mcp/project-orchestrator/coordinator.py: LANES_READ`
- `anchor/scaffold/plans/README.md` — agent move rule + lane table
- `anchor/scaffold/plans/abandoned/.gitkeep` — new
- `.plans/README.md` (this repo copy of the scaffold README)
- `.grok/skills/work/SKILL.md`, `.claude/commands/work.md` — agent move rule
- `.grok/skills/review/SKILL.md`, `.claude/commands/review.md` — skip/defer vs abandon
- `platforms/chat/CHAT.md`, `platforms/claude-code/CLAUDE.md`, `platforms/grok-build/GROK.md`
- `anchor/ANCHOR.md`, `docs/docs/doctrine.md`, `docs/docs/skills/work.md`
- `tests/test_check_plans.py`, `tests/test_plan_select.py`, `tests/test_plan_lease.py`, `tests/test_plan_board.py`, `tests/test_project_orchestrator.py`

## Progress
- [ ] Step 1: Doctrine + scaffold lane + gitkeep
- [ ] Step 2: Scripts (KNOWN_LANES, deps, abandon helper, board, MCP)
- [ ] Step 3: Skills + platform briefs
- [ ] Step 4: Product docs mirrors
- [ ] Step 5: Tests
- [ ] Done when holds

## Goal

Operators can move a plan they are giving up on into **`.plans/abandoned/`**, where it stays readable for posterity and is never auto-picked, never executed, and never confused with **`completed/`** (shipped work).

## Context read

- Current lanes (`anchor/scaffold/plans/README.md`, `scripts/check_plans.py` `KNOWN_LANES`): `drafts/`, `bugs/`, `features/`, `in-progress/`, `ambiguous/`, `blocked/`, `review-needed/`, `completed/`. There is **no** terminal-but-unfinished lane.
- **`completed/`** is the success archive (`/review` Approve, `/work` culmination merge, autonomous critic ACCEPT then PR). Mixing cancelled work there would make `pending_merges.py` “completed awaiting merge” and Depends-on “met” lie.
- **`blocked/`** / **`ambiguous/`** are *parking*: not auto-picked, but expected to return to `bugs/`|`features/` when unblocked or clarified (`plan_lease.park` / `return_to_ready`). Abandoned work is not waiting on a fix; it is given up.
- **`Depends on`** (`plan_select.dependency_status`): a slug is met only if it lives under `completed/` (or git history of `completed/`) and is **not** in `OPEN_LANES`. `OPEN_LANES` = drafts, ready, in-progress, ambiguous, blocked, review-needed. `completed/` is closed-success. A new closed-failure lane must not join `OPEN_LANES` *or* `completed/`’s met-check without an explicit rule (this plan’s rule is below).
- **Kanban** (`plan_board.py`): default columns Drafts | Ready | In Progress | Review Needed | Completed; `--include-parked` adds Ambiguous | Blocked. Abandoned needs a visible column so posterity is not a hidden directory.
- **Scaffold** (`scripts/anchor.py` `PLANS_TREE_FILES`): each lane is a `.gitkeep` pairing. Fresh `anchor` trees must get `abandoned/`.
- **MCP** `coordinator.LANES_READ` lists lanes the dashboard/tools may see; omit `abandoned/` and the lane is invisible to MCP clients.
- Inventory: no open plan owns “abandon/archive lane”. Closest drafts: `lane-transition-log` (CSV on enter completed/review-needed — should also log `entered-abandoned` when that producer exists), `plan-folder-migration` (will need the new lane in the layout). Soft-coord only; this plan does not wait on them.
- `plan_store.py` is not in this tree yet (`plans-tree-hygiene-after-plan-store` is still a draft).

## Dependencies (how to fill)

Inventoried drafts, bugs, features, in-progress, review-needed, completed, ambiguous, blocked. No duplicate. No hard dep.

## Depends on (detail)

- none

## Constraints

### Lane name

Directory is **`abandoned/`** (not `archived/`). `completed/` is already the success archive; a second “archive” path would collide in speech and in `pending_merges` copy. Goal language may still say “kept for posterity.”

### Meaning

| Lane | Closed? | Success? | Auto-pick? | Typical next move |
|------|---------|----------|------------|-------------------|
| `completed/` | yes | yes | no | none (agents never leave) |
| `blocked/` / `ambiguous/` | no | no | no | return to ready |
| `abandoned/` | yes | no | no | human restore to `drafts/` or `bugs/`\|`features/` |

Use `abandoned/` for: operator cancelled, superseded, won’t-do, obsolete, duplicate of a plan that already shipped under another slug. Do **not** use it for “stuck until we have X” (`blocked/`) or “underspecified” (`ambiguous/`).

### Who may move

- **Human:** any lane **except** `completed/` → `abandoned/` (do not rewrite a success archive). Human may restore `abandoned/` → `drafts/` or `bugs/`\|`features/` (same basename, including `.local.md`).
- **Agent, interactive only:** operator **explicitly** asked to abandon *this* named plan in-session (`/work` mid-plan, or clear “abandon `<slug>`” language). Then `git mv` (or `mv` if untracked) into `abandoned/`, drop the lease, append `## Abandoned`. Unattended / `work_once.py` / fleet / coordinator MCP **never** abandon.
- Agents **never** move *out* of `abandoned/` (same hardness as never leaving `completed/`).
- Preserve basename; optional `YYYY-MM-DD-` prefix on the way in (same convention as `completed/` in this repo). Do not drop or add `.local`.

Allowed agent sources: `bugs/` \| `features/` \| `in-progress/` \| `review-needed/` \| `ambiguous/` \| `blocked/` \| `drafts/` (drafts only when the operator named that draft to abandon — still not a promote).

### Required note

On every move into `abandoned/`, append (do not invent a `Status:` field):

```markdown
## Abandoned
<reason> — <YYYY-MM-DD>
```

Refuse the agent move if the operator gave no reason. Feature branches stay; do not delete them.

### Depends on

`abandoned/` is **not** in `OPEN_LANES` and **not** treated as `completed/`.

If a dep slug exists **only** under `abandoned/`: `dependency_status` returns **unsatisfied** with note `abandoned: <path> (not completed)`. Bare `/work` skips that dependent the same as any unmet dep. The operator who wants to proceed edits `Depends on` or abandons the dependent too.

Do **not** silently treat abandoned deps as met. That would let a feature ship on a cancelled foundation.

### What does not change

- `completed/` still means shipped / accepted work.
- `blocked/` / `ambiguous/` stay parking.
- No new slash command required in v1 — `/work` + the move rule + a human `mv` are enough. A later `/draft --abandon` is out of scope unless this plan’s executor finds a single call site that needs it.
- `pending_merges.py` must **not** treat `feature/<slug>` + `abandoned/` as “completed awaiting merge.”

## Conventions

Markdown skills, doctrine, and docs mirrors (SYNC_MAP: ANCHOR → doctrine; GROK/CLAUDE/CHAT → platform pages). Update Claude + Grok twins together. `ruff` / `pytest` stay whole-tree — this is one plan, not a split per file. SOLID n/a for prose; `abandon()` sits next to `park()` in `plan_lease.py`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add `abandoned/` to doctrine and the scaffold: lane table, agent move rule (in + human-only out), “never” list, `.gitkeep`, `scripts/anchor.py` `PLANS_TREE_FILES` pairing. Copy into this repo’s `.plans/README.md`. | `anchor/ANCHOR.md`, `anchor/scaffold/plans/README.md`, `anchor/scaffold/plans/abandoned/.gitkeep`, `scripts/anchor.py`, `.plans/README.md` | Prose names `abandoned/` vs `completed/` vs `blocked/`; scaffold tree contains the gitkeep | mid |
| 2 | Wire scripts: `KNOWN_LANES`; `NON_EXECUTABLE_LANES`; **not** `OPEN_LANES`; `dependency_status` abandoned note; `plan_lease.abandon(..., reason=)` (interactive helper; drop lease); `plan_board` column (default or `--include-parked` — pick one and document); MCP `LANES_READ`. | `scripts/check_plans.py`, `scripts/plan_select.py`, `scripts/plan_lease.py`, `scripts/plan_board.py`, `mcp/project-orchestrator/coordinator.py` | `python3 -c` / tests in step 5; `dependency_status` on an abandoned-only slug is unsatisfied with `abandoned:` | mid |
| 3 | Skills + briefs: `/work` agent move rule + mid-plan “operator asked to abandon”; `/review` Defer stays `blocked/` (defer ≠ abandon); Chat/Claude/Grok `/work` one-liners. Unattended never-abandon. | `.grok/skills/work/SKILL.md`, `.claude/commands/work.md`, `.grok/skills/review/SKILL.md`, `.claude/commands/review.md`, `platforms/chat/CHAT.md`, `platforms/claude-code/CLAUDE.md`, `platforms/grok-build/GROK.md` | `rg -n "abandoned/" .grok/skills/work/SKILL.md .claude/commands/work.md`; no unattended abandon path | mid |
| 4 | Docs: work skill page + doctrine (SYNC_MAP stamp). CHANGELOG/blog at `/commit-prep` if the new lane is user-visible (it is). | `docs/docs/skills/work.md`, `docs/docs/doctrine.md` | `python3 scripts/check_docs_sync.py` OK | mid |
| 5 | Tests: known-lane acceptance; dep unsatisfied-when-abandoned; `abandon()` drops lease and rejects empty reason / unattended if that’s encoded; board column; MCP list includes the lane. | `tests/test_check_plans.py`, `tests/test_plan_select.py`, `tests/test_plan_lease.py`, `tests/test_plan_board.py`, `tests/test_project_orchestrator.py` | `ruff check .` and `pytest -q` pass | mid |

## Risks
- Operators dump `blocked/` into `abandoned/` to hide stuck work → table in README + `/work` copy: parking vs giving up.
- Treating abandoned deps as met → cancelled foundations look done. Mitigation: unsatisfied + `abandoned:` note.
- `archived/` vs `abandoned/` naming bikeshed after promote → lock the directory name in Constraints; Goal may say posterity.
- `lane-transition-log` not shipped → board throughput won’t count `entered-abandoned` until that producer exists; this plan only adds a label in `plan_board` event map if the consumer already has a string table (it does). Soft-coord, do not implement the CSV writer here.
- Date-prefix on abandon vs sticky basename → same optional prefix as `completed/`; document both.

## Escalation triggers
- Operator insists abandoned deps should count as met → stop and re-draft that one rule; do not guess
- Folder-layout (`plan-folder-migration`) lands first and changes how lanes are directories → rebase this plan onto `plan_store` instead of `KNOWN_LANES` tuples
- Architectural disagreement whether `/review` Skip should offer abandon → human; default Skip stays in `review-needed/`

## Done when
- `.plans/abandoned/` is a first-class path-authoritative lane in doctrine, scaffold, `KNOWN_LANES`, skills, and docs.
- Agents never auto-pick or execute it; unattended runs never move into it; agents never move out of it.
- `completed/` remains success-only; `pending_merges.py` does not call abandoned work “completed awaiting merge.”
- A Depends-on slug that exists only under `abandoned/` is **unmet**, with an `abandoned:` note.
- Moving in requires a `## Abandoned` reason+date; basename (including `.local.md`) is preserved.
- `ruff check .`, `pytest -q`, `python3 scripts/check_docs_sync.py` pass.
