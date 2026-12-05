# Plan: Linear as plans backend (optional instead of `.plans/`)

- **Value:** high
- **Priority:** P2
- **Slug:** linear-plans-backend
- **Preferred models:** mid, reasoner, Claude Sonnet 5, Grok 4.5
- **Depends on:** none
- **Release:** external-backends
- **Outdated:** 2026-09-23 — **its central premise is now owned elsewhere.** This proposes creating "a backend abstraction" so `.plans/` can be Linear instead of the filesystem. `anchor-cli-primary-interface` now builds exactly that abstraction (`scripts/plan_store.py`, the 19-glob-site consolidation) and proves it hides the layout. A Linear backend is still coherent — as an *implementation behind* that module rather than a second abstraction. Rewrite against `plan_store.py` before executing; do not fork a parallel backend layer.

## Refresh 2026-12-01
- **Done but unmerged.** All Done-when items checked; work is on `feature/linear-plans-backend` (3 commits, 226 behind `dev`), so `scripts/linear_backend.py` is not on `dev`. Tests are mocked only (no live Linear smoke, no API key available). No `## Result` was written: add it, rebase, and re-run `/commit-prep` before `/review`. Moved to `review-needed/`.

## Goal

Allow a given Anchor-scaffolded project to associate with a **Linear** project so that ready/claimed/completed work is tracked in Linear instead of (or instead of *only*) the filesystem `.plans/` tree — while preserving Anchor’s path-authoritative *semantics* (lanes, claim, fit, Depends on) behind a backend abstraction.

## Context read

- `.plans/` contract: path-authoritative lanes (`bugs/`, `features/`, `in-progress/`, `ambiguous/`, `blocked/`, `drafts/`, `completed/`); `*.local.md`; no in-file `Lane:`/`Status:` — `anchor/scaffold/plans/README.md`, `/work`, `/draft`
- Selection/claim: `scripts/plan_select.py`, `scripts/plan_lease.py`, `scripts/work_once.py`
- Project MCP: `mcp/project-orchestrator/` — L0/L1 list/claim/complete over `.plans/` only; config `.anchor/mcp.yaml`
- Scaffold layout: doctrine/fleet/conventions under `.anchor/`; `.plans/` still root by design for the filesystem backend
- Related (soft): `dot-anchor-layout-and-release-skills`, `event-driven-plan-watchers`, `mcp-coordinator-dashboard` — assume `.plans/` paths today
- No existing Linear integration in-repo; Linear is commonly available via MCP/API in operator environments

## Dependencies (inventory)

| Plan | Relation |
|------|----------|
| Existing fleet/work/orchestrator (shipped) | Must keep working when backend = filesystem |
| `event-driven-plan-watchers` | Soft — FS watches vs Linear webhooks later |
| `dot-anchor-layout-and-release-skills` | Soft — `/release` branch intake still git-based |
| No open plan owns “Linear backend” | **Depends on:** `none` |

## Constraints

- **Filesystem remains the default** for new scaffolds unless the project opts into Linear.
- **One primary plans backend per project** for executors (`/work`, `work_once`) — no dual-write chaos in v1. Optional export/mirror is a follow-up.
- Preserve Anchor **semantics**: ready vs draft vs claimed vs parked vs completed; agent claim exclusivity; Preferred models fit; Depends on satisfaction; docs-not-plans rule still applies (Linear issues are not product docs).
- Python 3.10+, OpenAI-compatible fleet tooling unchanged; Linear access via official API and/or operator Linear MCP — no secrets committed (token via env / `.anchor/*.local.yaml` gitignored).
- Do not require Linear for the Anchor tree itself.
- Path-authoritative language in skills becomes **backend-authoritative**: “lane” is a state, not always a directory.

## Conventions

Python: narrow `PlansBackend` protocol (list / get / claim / complete / park / create_draft / promote); filesystem implementation wraps today’s path moves; Linear implementation maps states. Config under `.anchor/`. SOLID + composition; no deep inheritance.

## Design

### Association config

Per project, e.g. **`.anchor/plans-backend.yaml`** (or section in `.anchor/mcp.yaml` — pick one home; recommend dedicated file for clarity):

```yaml
# .anchor/plans-backend.yaml
backend: linear          # filesystem | linear  (default: filesystem if file absent)
linear:
  # Identify the Linear project (one of):
  project_id: "…"        # preferred stable id
  # project_key: "ENG"   # or team/project key if using Linear team model
  # team_id: "…"
  api:
    # Token never committed — read from env:
    # LINEAR_API_KEY or ANCHOR_LINEAR_API_KEY
    base_url: "https://api.linear.app/graphql"   # default
  # Map Anchor lanes → Linear workflow state names (or state ids)
  states:
    drafts: "Backlog"           # or "Triage" — operator-configurable
    bugs: "Todo"                # ready bugs (label Anchor:bugs recommended)
    features: "Todo"            # ready features (label Anchor:features)
    in-progress: "In Progress"
    ambiguous: "Needs Clarification"   # or custom state
    blocked: "Blocked"
    completed: "Done"
  labels:
    bugs: "anchor:bugs"
    features: "anchor:features"
    local: "anchor:local"       # sticky private analogue of *.local.md
  # Optional: custom fields (Linear) for Priority / Preferred models / Depends on
  fields:
    priority: "Priority"        # map P1/P2/P3
    preferred_models: "Anchor Preferred models"
    depends_on: "Anchor Depends on"   # or Linear issue relations
  claim:
    # Lease analogue: assignee + label anchor:claimed-by:<agent-id>
    # or Linear comment + lock field
    mode: assignee_label
```

Scaffold / `/anchor` skill: optional prompt “Plans backend: filesystem (default) or Linear?” and write this file. CLI: `anchor <project> --plans-backend linear --linear-project <id|key>` (or document hand-edit only in v1).

### Semantic mapping

| Anchor concept | Filesystem | Linear (proposed) |
|----------------|------------|-------------------|
| Plan identity | slug / filename | issue id + optional `slug` in description frontmatter / custom field |
| Goal / Steps / Done when | markdown body | issue description (markdown); optional synced template sections |
| Lane | directory | workflow **state** (+ labels for bugs vs features when both map to Todo) |
| Claim | move → `in-progress/` + `.plans/.leases/` | set state In Progress + assignee/agent label; refuse if claimed by other agent |
| Park | `ambiguous/` / `blocked/` | matching states |
| Complete | move → `completed/` | state Done (client still asserts Done when before complete) |
| Private | `*.local.md` gitignored | label `anchor:local` + issue not required in git |
| Depends on | header slugs | Linear **blocks/blocked-by** relations and/or custom field list of identifiers |
| Priority P1–P3 | header | Linear priority or custom select |
| Preferred models | header | custom field text |
| Promote draft → ready | `/draft --promote` path move | change state drafts→ready + set bugs/features label |

### Backend interface (core)

```python
class PlansBackend(Protocol):
    def list_plans(self, *, lanes: Sequence[str] | None = None) -> list[PlanRecord]: ...
    def get_plan(self, key: str) -> PlanRecord: ...  # slug or Linear id
    def claim(self, key: str, agent_id: str, **opts) -> PlanRecord: ...
    def complete(self, key: str, agent_id: str) -> PlanRecord: ...
    def park(self, key: str, lane: Literal["ambiguous","blocked"], agent_id: str) -> PlanRecord: ...
    def return_ready(self, key: str, agent_id: str, *, bugs_or_features: str) -> PlanRecord: ...
    def create_draft(self, plan_md: str, *, local: bool) -> PlanRecord: ...
    def promote(self, key: str, *, lane: Literal["bugs","features"]) -> PlanRecord: ...
```

- **`FilesystemPlansBackend`**: thin adapter over current `plan_select` / `plan_lease` / path moves.
- **`LinearPlansBackend`**: GraphQL (or MCP tool wrappers) implementing the same protocol.
- **Factory**: `load_plans_backend(project_root) -> PlansBackend` reads `.anchor/plans-backend.yaml`.

### Call-site migration (phased)

| Phase | Touch | Behavior |
|-------|--------|----------|
| **A** | New module `scripts/plans_backend.py` (+ `linear_backend.py`); factory; tests with fake HTTP / recorded fixtures | No behavior change for default projects |
| **B** | `plan_select` / `plan_lease` / `work_once` take optional backend or resolve from project root | `/work` via skills still works for filesystem; headless Linear works when configured |
| **C** | Skills `/work`, `/draft`: if backend=linear, use API/MCP instead of `git mv`; document operator Linear MCP setup | Agent UX parity |
| **D** | `project-orchestrator` MCP: bind to backend; refuse path escape still; claim/complete via Linear | Dashboard later can show Linear-backed stats |
| **E** | Scaffold + `/anchor` skill + docs: how to associate a Linear project | Opt-in UX |

### `/work` and `/draft` on Linear

- **List / pick**: query issues in ready states + labels; apply same Priority / Value / fit / Depends on filters in Python after fetch (or Linear filter query where possible).
- **Claim**: transition + agent lock; print Linear issue URL as the “path” analogue (`linear://issue/<id>` or `https://linear.app/...`).
- **Complete**: transition to Done only after skill asserts Done when (unchanged responsibility).
- **Draft**: create issue in drafts state; body = plan template; promote = state + label.
- **Sticky local**: `anchor:local` label; never force-publish to team views if Linear privacy requires a private team — document limitation (Linear privacy ≠ gitignore).

### Auth and secrets

- `LINEAR_API_KEY` / `ANCHOR_LINEAR_API_KEY` in environment or gitignored `.anchor/secrets.local.yaml`.
- Never scaffold tokens into tracked files.
- Optional: use operator’s Linear MCP from the agent session instead of embedding HTTP in Python for interactive `/work` (headless fleet still needs API key).

### Hybrid / migration (explicit non-goals for v1 unless easy)

- **v1:** single backend; choosing Linear means executors do **not** read `.plans/` for pick/claim (may still leave a README stub: “plans backend = Linear → see .anchor/plans-backend.yaml”).
- **Follow-up:** one-shot import `.plans/**` → Linear issues; export Linear → markdown archive under `completed/`.

### Failure modes

| Case | Behavior |
|------|----------|
| Linear unreachable | Fail closed for claim/list; clear error; no silent fallback to stale `.plans/` |
| State map missing a lane | Refuse start; print which config keys to set |
| Issue claimed by other human/agent | Refuse claim (same as foreign in-progress) |
| Rate limits | Retry with backoff; surface to operator |

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Spec + config schema for `.anchor/plans-backend.yaml`; document state/label mapping and env auth | docs design in plan; `docs/docs/tooling/` page when shipping | Review schema against Linear workflow customization | mid |
| 2 | `PlansBackend` protocol + `FilesystemPlansBackend` wrapping current select/lease behavior; factory | `scripts/plans_backend.py`, tests | Existing filesystem `/work` behavior unchanged when no config | mid |
| 3 | `LinearPlansBackend` (list/get/claim/complete/park/create/promote) + unit tests with mocked GraphQL | `scripts/linear_backend.py`, tests | Mock fixtures green; manual smoke with real key optional | mid/reasoner |
| 4 | Wire `work_once` / `plan_select` entry to factory | `work_once.py`, `plan_select.py` or adapters | `work_once --list` against Linear test project | mid |
| 5 | Update `/work` + `/draft` skills for backend-aware operations (Linear URLs, no git mv when linear) | `.grok/skills/work`, `draft`, Claude commands, Chat sections | Skill text covers both backends | mid |
| 6 | Project-orchestrator MCP uses backend | `mcp/project-orchestrator/*` | plans_list/claim against Linear config | mid |
| 7 | Scaffold / `/anchor` / CLI flag to write association; optional skip scaffolding empty `.plans/` when linear | `anchor.py`, `/anchor` skill, CHANGELOG | New project can set linear and skip unused tree or leave stub README | mid |
| 8 | Operator docs: associate Linear project, map states, run `/work` | `docs/docs/tooling/…`, personal playbook links | Docs describe shipped behavior only | small |

## Risks

| Risk | Mitigation |
|------|------------|
| Linear workflows differ per team | Configurable state map; validate on load |
| Dual source of truth | v1 single backend; no silent dual-write |
| Loss of offline/git-native plans | Filesystem remains default; Linear opt-in |
| Claim races | Linear assignee + label + re-read before start |
| Skill sprawl / path language | Global “backend-authoritative” wording update |
| Secrets leakage | Env-only tokens; gitignore local secrets |

## Escalation triggers

- Linear product model team vs project vs initiative ambiguity → freeze mapping in config with examples
- Need for bidirectional sync → separate plan
- MCP-only vs pure API for fleet headless → prefer API for `work_once`, MCP OK for interactive agents

## Done when

- [x] Project can set `backend: linear` + Linear project identity in `.anchor/plans-backend.yaml`
- [x] With backend filesystem (default), all existing tests and `/work` behavior remain green
- [x] With backend linear (mocked tests; no live smoke — no API key available in any session that touched this plan): list ready work, claim, park, complete map to Linear states/labels
- [x] Depends on / Preferred models / Priority still enforced in selection layer (shared `sort_key`/`rank_ready` inherited by every backend)
- [x] `/draft` create + promote work against Linear when configured
- [x] project-orchestrator L0/L1 explicitly documents filesystem-only until wired (not implemented against Linear)
- [x] Docs + CHANGELOG describe opt-in association; no requirement that every Anchor project use Linear
- [x] No committed Linear API keys (env-only: `ANCHOR_LINEAR_API_KEY` / `LINEAR_API_KEY`)

## Out of scope

- Replacing git feature-branch / `/release` workflow with Linear (git remains code truth)
- Full product roadmap UI inside Anchor
- Auto-creating Linear workspaces
- Notion/Jira backends (design should allow future backends via same protocol)
- Deleting `.plans/` support

## Open questions (resolve during implement or promote)

1. Prefer **Linear issue description** for full plan markdown vs attachment/link to a file in-repo?
2. Should scaffold still create an empty `.plans/` tree when backend=linear (stub README only) or omit it entirely?
3. Interactive agents: require Linear MCP, or always use API key in Python?

---

### Preferred models note

Protocol + filesystem adapter: **mid**. Linear GraphQL mapping and skill rewrites: **mid/reasoner**. Large multi-file fleet wiring may want **reasoner** for consistency review.

## Handoff
handed to /review 2026-08-18 — feature/linear-plans-backend @ 121afec

Open questions resolved during implementation (see the plan's "Open questions"):
1. Plan markdown rides in the Linear **issue description** (not an attachment or
   in-repo file link) — one carrier, parsed by the existing header parsers.
2. Scaffold with `--plans-backend linear` writes a **`.plans/README.md` stub only**
   and omits the lane directories, which would otherwise read as an empty backlog.
3. Headless `work_once` uses the **API** (token from env). Interactive agents may
   use an operator's Linear MCP; nothing here requires it.

Not verified against a live Linear workspace — no API key available in this
session. All mapping is covered by a fake GraphQL transport.

## Review attempt — 2026-08-19 (no verdict; plan left this lane mid-review)

`/review` selected this plan from `review-needed/`, built an evidence pack, and
spawned a critic. Two things then happened:

1. **The AI critic pass failed** on an API session limit (resets 19:30
   America/Denver) after reading the plan — no findings, no verdict. A failed
   gate, not an ACCEPT.
2. **The plan was moved out of `review-needed/` into `drafts/`** by something
   outside this session, mid-review. The survey answer was *Skip* (no merge, no
   lane move), so nothing here contradicts that — but the notes below are
   recorded against a draft rather than a queued plan.

Branch `feature/linear-plans-backend` @ `121afec` is **intact and unmerged**;
`dev` is unchanged at `470760b`. No work was lost.

**Established mechanically before the interruption:**

- Full suite **499 passed**.
- `merge-tree` against the moved `dev`: **0 conflicts**. Not fast-forwardable —
  wants a rebase or a `--no-ff` merge.
- The branch's load-bearing claim survived a direct test: `plans_backend.sort_key`
  and `plan_select.plan_sort_key` return **identical** ordering across a mixed set
  covering bugs-before-features, P1→P3, high→low, and mtime tie-breaks. The shared
  layer is a *reimplementation* of those rules, so that was the divergence risk
  worth probing; it did not reproduce.

**Never verified — give these to a critic first if this is ever re-promoted:**

1. The Linear backend is exercised **only against a `FakeTransport` written by the
   same author**. Untested against anything real: pagination past `first: 250`
   (no cursor), rate limits, partial GraphQL errors, and whether `_transition`
   rebuilding `labelIds` from `issue.labels` can **drop labels the code does not
   know about**. No live workspace or API key was available.
2. Claim exclusivity is a read-then-write (state → In Progress plus
   `anchor:claimed-by:<agent>`). The race has not been reasoned about by anyone
   but the author.
3. Whether an **unconfigured** project's filesystem path is byte-identical:
   `work_once.py` gained a branch ahead of its normal flow, `plan_fit.py` a guard,
   `coordinator.py` a gate on six entrypoints. 499 green tests are evidence, not
   proof.
4. Two issues sharing a slug; an unmapped workflow state silently hiding plans.

## Re-claimed and rebased — 2026-09-03

Plan was back in `features/` (ready) with no owning lease, so re-claimed under
`/work`. The branch itself needed no new implementation — everything from the
2026-08-19 review attempt was already there — but `dev` had moved substantially
underneath it (a full `v0.2.0` release landed since `121afec` was cut).

Work done this session, in the existing `var/worktrees/opus5-linear` worktree
(already on `feature/linear-plans-backend` @ `121afec`, clean):

- `git merge --no-ff --no-commit dev` — one real conflict, `CHANGELOG.md` (both
  sides added `## [Unreleased]` entries against the same anchor point). Resolved
  by keeping this branch's entries as the new `## [Unreleased]` section ahead of
  `dev`'s now-released `## [0.2.0]`. No other file conflicted despite the size of
  the gap.
- Ran `/commit-prep`'s three gates against the merged tree before committing, per
  this repo's merge-gate hard rule: `pytest -q` → **782 passed, 5 skipped**;
  `ruff check .` → clean; `python3 scripts/check_docs_sync.py` → in sync; the CI
  shellcheck job's targets (`config.sh`, `bin/anchor`) → clean. No CHANGELOG/blog
  edits were needed beyond the conflict resolution — both sides' entries were
  already written by the commits being merged.
- Committed the merge: `2240339` on `feature/linear-plans-backend`.
- Checked off all eight `## Done when` items against the shipped code (see
  above) — they were unchecked despite the branch actually implementing every
  one; this looks like an oversight from the original implementation session,
  not evidence of missing work.

**Still true, not re-verified this session** (same four items the 2026-08-19
review attempt listed, reproduced above): no live Linear workspace was
available here either, so the Linear backend remains fake-transport-only,
claim-race reasoning is still just the author's word, and the "unconfigured
project sees zero behavior change" claim still rests on 782 (was 499) green
tests rather than a diff-based proof. A critic re-reviewing this should start
there, not re-litigate the parts this session actually re-checked (merge
cleanliness, lint, docs-sync, full suite against current `dev`).

## Review — Needs Work (2026-09-11)

`/review` finally gave this plan the deep critic pass its own history asked
for, targeting the same four flagged concerns directly against the code
(not the plan's prose description of it). Verdict: **REVISE**. Human survey:
**Needs Work**. Full critic report is in this session's `/review` transcript;
the actionable findings, in priority order:

1. **Claim exclusivity race is real, not hypothetical** (concern #2,
   finally confirmed against the actual code): `claim()` in
   `scripts/linear_backend.py` reads the issue, checks the holder in
   Python, then fires one `issueUpdate` mutation — no compare-and-swap, no
   re-read-after-write. Two concurrent workers can both pass the
   not-held-by-someone-else check and both write their own
   `anchor:claimed-by:<agent>` label; whichever write lands last wins
   silently, and the *first* caller's mutation response gives it no signal
   it was overwritten. **Fix:** after the `issueUpdate`, re-fetch the issue
   and raise a `ClaimConflict` (or equivalent) if the claim label that
   actually landed doesn't match `agent_id`. Add a concurrency-shaped test
   (two claims racing against the same fake issue) — none exists today.
2. **Duplicate Linear slug is silently mishandled** (concern #4, the slug
   half): `_issue_for` (used by `get_plan`/`claim`/`complete`/`park`/
   `return_ready`/`promote`) returns the **first** fetch-order match on
   slug, with no uniqueness check anywhere in `list_plans`. Two issues
   sharing a slug means one is permanently second-class, and dependency
   satisfaction (`known_completed` in `ref_of`) is also slug-keyed, so a
   duplicate can produce a **false "dependency satisfied."** **Fix:** raise
   a clear `LinearError` from `list_plans` (a `Counter` over `ref.slug`
   before returning) rather than silently picking one. Add a test.
3. **Unmapped Linear workflow state fails silently, contradicting this
   plan's own Failure-modes table** (concern #4, the state half): the
   table above promises "State map missing a lane → Refuse start; print
   which config keys to set" — that's implemented for *config-time*
   validation only. At **runtime**, `lane_of` returning `None` for a state
   not in the map causes `list_plans` to silently skip the issue with zero
   operator-visible signal (deliberately tested as "leave it alone," but
   that's not the same contract the Failure-modes table promises for a
   workflow state added/renamed in Linear *after* the config was written).
   **Fix:** at minimum, a `stderr` warning when an issue's state can't be
   mapped, so drift between Linear's live workflow and the association
   config is visible rather than silently hiding plans.
4. **Pagination gap, reframed from the original concern #1**: not quite
   "drops labels it doesn't recognize" as originally worried (traced: it
   doesn't) — the real gap is `Q_ISSUES`/`Q_STATES`/`Q_LABELS` all use
   `first: 250` with **no cursor**. A workspace with >250 matching
   issues silently loses visibility past the first page (no error); a
   label not in the first 250 gets `_label_id(..., create=True)`'d into a
   **duplicate** label rather than reused. **Fix:** cursor-follow, or at
   minimum log a warning when a page comes back full (250 nodes).

**Not required, but worth doing while touching this code:** `plan_fit.py`'s
`except ImportError: backend_config = None` fallback is unreachable in this
repo's layout (dead in practice) — a one-line comment noting it's for a
hypothetical standalone deployment would save a future reader from trying
to trigger it.

**Explicitly NOT required to re-verify:** the unconfigured-project
regression risk (concern #3) — this round's critic traced all three guards
(`work_once.py`, `plan_fit.py`, `coordinator.py`, all six
`project-orchestrator` call sites) line-by-line and confirmed every one is
a genuine no-op when `.anchor/plans-backend.yaml` is absent. That is
settled; a future critic should not re-litigate it.

## Needs Work fix (2026-09-12)

All four required findings from the 2026-09-11 review, fixed in
`scripts/linear_backend.py`:

1. **Claim race** — `claim()` now re-fetches the issue with a fresh query
   after its `issueUpdate` commits and raises `ClaimConflict` if the label
   that actually landed isn't ours. The mutation's own response only
   reflects that mutation's immediate effect, not a second worker's write
   landing afterward, so a real second query is required to detect it — not
   just trusting the update response. Regression test
   `test_claim_detects_a_race_lost_after_the_write` simulates the race via a
   transport subclass that rewrites the stored issue's claim label right
   after our own write commits.
2. **Duplicate slug** — `list_plans` now builds the full ref set first, runs
   a `Counter` over slugs, and raises `LinearError` naming every duplicate
   before returning anything, rather than letting `_issue_for`'s
   first-match behavior silently make one issue second-class (and
   dependency satisfaction falsely "met"). Two existing fixture tests that
   happened to reuse the same default plan body across multiple issues
   needed distinct `Slug:` headers added — they were never testing
   duplicates, just sharing test fixture defaults.
3. **Unmapped workflow state** — `list_plans` now prints a `stderr` warning
   naming the issue and its unmapped state before skipping it, so drift
   between Linear's live workflow and the association config is visible at
   runtime, not just at config-validation time.
4. **Pagination** — `_fetch()` (the issues query) now follows
   `pageInfo.hasNextPage`/`endCursor` across pages instead of silently
   truncating at 250. `_states_by_name`/`_labels_by_name` get the cheaper
   "at minimum" fix the review accepted: a `stderr` warning when a page
   comes back full, since >250 distinct workflow states or labels in one
   workspace is a much rarer case than >250 issues.

`FakeTransport` in `tests/test_linear_backend.py` was also fixed to persist
an `issueUpdate`'s write back into `self.issues` (matched by issue id, not
always index 0) — it previously discarded every mutation, which is why the
claim-race scenario wasn't testable before.

`python3 -m pytest tests/test_linear_backend.py tests/ -q` → 788 passed, 5
skipped. `python3 scripts/check_docs_sync.py` → OK (9 pages in sync on this
branch's base — it predates several `dev` merges from other plans that
landed later this session; that gap resolves at `/review` merge time, not
here).

## Review notes (2026-12-04 — /review Needs Work, no merge)

CLI critic hung (900s, no output — incident filed); fresh-context subagent
critic verdict **REVISE**. Human survey: **Needs Work**. Branch
`feature/linear-plans-backend` @ `9667c55` is 236 commits behind `dev`; a
trial merge conflicts in 7 files (`.claude/commands/draft.md`,
`.grok/skills/work/SKILL.md`, `CHANGELOG.md`,
`docs/docs/tooling/fleet-workers.md`, `docs/docs/tooling/scripts.md`,
`scripts/anchor.py`, `tests/test_anchor.py`).

**Rework, not rebase.** Act on the header's Outdated note:

1. **Re-home behind `plan_store.py` (H1).** `scripts/plans_backend.py` is a
   parallel storage layer (own `PlanRef`, direct `lane_dir.glob`, own slug
   lookup, a third copy of plan_select ordering). Drop
   `FilesystemPlansBackend` + duplicate `PlanRef`/`sort_key`/`rank_ready`/
   `select_ref`; make the Linear backend an implementation behind dev's
   `plan_store.py`, reusing plan_select's existing ordering.
2. **Import breakage (H2, verified).** `plans_backend.py:442,469` import
   `plan_select._record_from_path`, renamed `_record_from_ref` on `dev`
   (plan_select.py:844) — every filesystem list/get would ImportError
   post-merge. Moot if (1) removes the module; otherwise fix.
3. **Depends on fails open on named slug (H3).** `work_once --slug X` on
   Linear: `get_plan` builds the ref with `known_completed=None`,
   `plans_root=None` → `met=True`. Pass the completed set; add a test.
4. **Team scoping (M2).** `workflowStates` / `issueLabels`
   (linear_backend.py ~149-151, 264, 279) are keyed by name only across the
   whole workspace — scope by team; don't create labels with `teamId: None`.
5. **Claim race wording (M1).** Post-write re-read narrows but does not
   close the race (no CAS in Linear). Say so in CHANGELOG/docs; optionally
   test the A-reads-before-B-writes ordering.
6. **Docs (M3).** Rewrite CHANGELOG + `docs/docs/tooling/plans-backend.md`
   against the re-homed code; redate/rewrite the blog post
   (`2026-08-18-plans-backend-linear.md`) to the actual ship date. Remove the
   "thin adapter over plan_select/plan_lease" claim.
7. **Small (L1/L2, optional):** `_issue_for` first-match on get/claim;
   unmapped-state issues excluded from duplicate check; `park`/`return_ready`
   with `allow_unclaimed` can reopen completed issues; `--release` default
   adds features label to bugs; non-JSON 2xx raises `ValueError` not
   `LinearError`.

Keep: `linear_backend.py`'s mapping/transport, the four 2026-09-11 fixes and
their tests (verified fixed in substance). Not to re-litigate: unconfigured
filesystem path is a no-op. Then write `## Result`, run `/commit-prep` on the
new tree, and hand back to `/review`.

