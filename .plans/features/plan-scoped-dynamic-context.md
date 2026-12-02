# Plan: Serve plan-scoped dynamic context from the store, not the whole tree

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work.
     Promote via /draft --promote when scoped. -->

- **Value:** high
- **Priority:** P1
- **Slug:** plan-scoped-dynamic-context
- **Preferred models:** reasoner, planner
- **Assignee:** ai
- **Depends on:** plan-folders-structured-sidecars
- **Release:** plan-folders
- **Soft coord:** `project-fleet-memory` — **settled 2026-09-23: separate
  stores, one shared retrieval module.** Durable human-authored project facts
  and computed per-plan relations have different writers and lifetimes, so the
  records stay apart; index-first lookup is implemented **once** and both call
  it. Whichever plan implements it first owns the module.
  `provided-context-provenance-tags`, `task-spec-environment-block`

## Likely touch points
- `scripts/plan_store.py` — the access module `plan-folders-structured-sidecars`
  defines; this plan adds a retrieval operation to it
- `mcp/project-orchestrator/server.py` — where a `context_for_plan` tool sits
  beside `plan_read`
- `scripts/work_once.py` — the executor entry point that would request context
  at claim time
- `.claude/commands/work.md` — the doctrine telling an executor what to load
  before Step 1
- `.grok/skills/work/SKILL.md` — its mirror
- `anchor/templates/plan.md` — `## Likely touch points`, the existing
  hand-written version of this idea

## Progress
- [ ] Step 1: Define what "relevant context" means, per query, with a ground truth set
- [ ] Step 2: Retrieval over the store — deterministic, explainable, no model in the loop
- [ ] Step 3: Expose it as one MCP tool and one script entry point
- [ ] Step 4: Measure against the hand-written baseline
- [ ] Step 5: Wire into `/work` doctrine only if Step 4 justifies it
- [ ] Step 6: CLI-written commit trailers
- [ ] Step 7: Attribute branch diff hunks to criteria
- [ ] Step 8: Criterion-based slices for executor and critic
- [ ] Step 9: Compare with size-based slicing on past reviews
- [ ] Done when holds

## Goal
When an agent claims a plan, a deterministic tool hands it the specific
context that plan needs — the touched files, the prior decisions, the related
completed work, the conventions in force — instead of the agent reading the
whole `.plans/` tree and guessing.

## Criterion-based slicing (operator, 2026-11-26)

Lean models such as Nemotron should receive one acceptance criterion (or a few
that share files) with exactly the related code, built from `index.yaml` and git.
No per-criterion chunk files, and no tags in code comments.

- **Commit trailers**, written and validated by the CLI: `Anchor-Step`,
  `Anchor-AC` (one or more), `Anchor-Constraint` and other referenced plan ids,
  and `Anchor-Plan-Rev` (short hash of `index.yaml` without progress fields).
  Ids only, never criterion text. A trailer is a claim, not proof.
- **One feature branch** with many tagged commits; no per-criterion branches.
- **Slices come from the final branch diff.** Attribute surviving lines with
  `git blame` and deletions from commit diffs. Hunks with no attribution go to an
  "unassigned" slice, so every hunk is reviewed.
- A slice holds goal, global constraints, the criterion, constraints and risks its
  commits name, its hunks and tests, surrounding symbols (`ast` for Python, text
  windows otherwise), and one line per other criterion.
- The critic answers `met`, `not met` or `not shown` per criterion. Accept only
  when all are met and no slice reports a defect. An empty or truncated slice
  gives no verdict. Keep a full test run and a short final cross-criterion pass.
- Patches that fail to apply never become commits; they stay in the plan
  folder's `var/`.

**Change map checks (operator, 2026-11-26).** Planned targets (`changes` in
`index.yaml`, first shipped by `plan-change-map-yaml-footer`) join the slices:

- A criterion's slice includes its planned files and symbols even when the diff
  does not touch them.
- Review reports hunks outside every planned target, and planned `modify`, `add`
  or `remove` targets the diff left untouched. Both are findings to explain, not
  automatic failures.
- A plan without a change map is still sliced and reviewed from the diff and
  touch points, and gets no unplanned or untouched findings.
- Commit trailers may name change ids (`Anchor-Change: C3`); the CLI validates
  them like other ids.

**Open decision (before Step 6).** Per-step commits conflict with the rule that
every commit outside `.plans/` runs `/commit-prep`. Proposed: step commits on a
feature branch after the step's verify command, full prep before review or merge.
This needs the operator's explicit approval. Completion then comes from
`index.yaml` progress, replacing the `Partial run:` subject check.

## Context read
- `anchor/templates/plan.md` — `## Likely touch points` already exists as the
  **hand-written, best-effort** version of this: "the planner's up-front guess
  at where an executor will likely need to look". It is explicitly advisory and
  goes stale. This plan is the computed version of that section, and the
  template's own caveats are the baseline to beat.
- `scripts/batch_dispatch.py` — already parses those bullets into normalized
  paths for conflict detection, so a machine-readable consumer exists today.
- `.plans/drafts/project-fleet-memory.local.md` — "load index-only each task
  and fetch bodies on demand … at near-zero context cost, with a mandatory
  staleness caveat on recall". Same retrieval shape; that caveat applies here.
- `mcp/project-orchestrator/server.py` — `conventions_get` and
  `plans_suggest_dependencies` are the two existing context-ish tools; this
  plan generalizes rather than duplicating them.

## Dependencies (how to fill)
`plan-folders-structured-sidecars` is a **hard** dependency: there is nothing
to retrieve *from* until the per-plan folders, sidecars and index exist.
Building this against the flat markdown tree would mean writing it twice and
would re-introduce the full-tree read this plan exists to remove.

**Design note (2026-09-23):** the dependency is now a *folder* layout, not a
database. That improves this plan — a plan's own folder is the natural place
to find its prior events (`events.csv`), structured metadata and assets, so
retrieval assembles context from files that sit beside the plan rather than
from rows keyed by slug.

## Constraints
- **Retrieval is deterministic and explainable.** No embedding model, no LLM
  ranking, no "semantic" step inside the tool. Given a plan id, the same
  context comes back every time, and the tool can state *why* each item was
  included. The model consumes the output; it does not participate in
  producing it.
- **Recall carries a staleness caveat**, as `project-fleet-memory` requires. A
  computed touch-point list goes stale exactly like the hand-written one; the
  output must say when each item was last verified.
- **Never fabricate a file or symbol.** If the store has no data for a plan,
  the tool returns empty — not a plausible guess. An empty, honest answer is
  the correct output for an exploratory plan, matching the template's "not
  applicable".
- Additive: `## Likely touch points` keeps working by hand. The computed
  answer supplements, and the per-step `Touches` column stays authoritative
  for the scope gate.
- Bounded output. A context payload that rivals the tree read saves nothing —
  Step 1 fixes a budget before Step 2 implements.
- **Index-first retrieval is one module, not two.** Per the 2026-09-23
  decision, this plan and `project-fleet-memory` share the lookup
  implementation while keeping their record stores separate. If this plan
  lands first it writes that module; if `project-fleet-memory` lands first,
  this plan calls it rather than forking.

## Conventions
Python 3.10+, stdlib-only retrieval, flat dataclasses, `pytest` with fixtures
that assert *exact* returned sets — a ranking that drifts silently is the
failure mode these tests exist to catch.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Define relevance concretely and build ground truth.** Pick ~10 completed plans, and for each record by hand what an executor actually needed (files touched, prior related plan, conventions, gotchas). That set is the target. Fix a token budget for the payload | research notes | A ground-truth table exists for ≥10 plans; budget is a number | reasoner |
| 2 | **Deterministic retrieval.** Given a plan id, assemble context from store relations only — declared touch points, git history of those paths, completed plans sharing paths, the charter section in force, prior session-log events for the same files. Every item carries its inclusion reason | `scripts/plan_store.py`, new retrieval module, tests | Against Step 1's set: report precision/recall as real numbers. Same input → byte-identical output across runs | reasoner |
| 3 | **One tool, one script.** `context_for_plan(plan_ref)` on the orchestrator MCP plus a CLI entry point, both returning the same payload within budget | `mcp/project-orchestrator/server.py`, `scripts/` | MCP tool returns within budget; script output identical to the tool's | mid |
| 4 | **Measure against the hand-written baseline.** Compare the computed payload to that plan's own `## Likely touch points` for coverage, staleness and cost, using `plan-folders-structured-sidecars` Step 1's methodology | measurement script, notes | A table: computed vs hand-written vs whole-tree read, in tokens and in coverage | reasoner |
| 5 | **Wire into `/work` — only if Step 4 justifies it.** If computed context beats hand-written, add a doctrine line telling an executor to request it at claim time. If it does not, stop and record why; keep the tool available opt-in | `.claude/commands/work.md`, `.grok/skills/work/SKILL.md`, docs mirror | Both surfaces identical; `check_docs_sync.py` OK — **or** a written finding that the wiring was not justified | reasoner |
| 6 | Write and validate commit trailers per applied step (after the commit-policy decision) | `scripts/commit_prep.py`, `scripts/orchestrate.py`, tests | Trailers parse with `git log`; an unknown id is refused | mid |
| 7 | Attribute final-diff hunks to criteria, including deletions and an unassigned bucket | new module, tests | Rewritten, deleted and hand-edited lines each land correctly; every hunk appears in some slice | reasoner |
| 8 | Build criterion slices for executor and critic; per-criterion verdicts that fail closed; report unplanned hunks and untouched change-map targets | `scripts/anchor_ops.py`, `scripts/orchestrate.py`, tests | Missing, empty or `not shown` slices never yield ACCEPT; global constraints are in every slice | reasoner |
| 9 | Replay past reviews with both slicing methods on the critic model | measurement script, notes | Table of prompt size, calls, empty or truncated replies and planted defects caught | mid |

## Risks
- **Silent irrelevance.** A retrieval that returns plausible-but-wrong context
  is worse than none: the agent trusts it and skips looking. Mitigation:
  Step 1's ground truth and Step 2's exact-set tests; inclusion reasons make a
  bad result visible rather than invisible.
- **Budget creep.** Context that grows to tree-sized reintroduces the cost.
  Mitigation: budget fixed in Step 1, asserted in Step 3.
- **Staleness read as truth.** Computed lists age like hand-written ones.
  Mitigation: per-item last-verified marker, mandatory caveat on recall.
- **Forking retrieval with `project-fleet-memory`.** Two index-first stores
  with two retrieval paths. Mitigation: settle whether they share one path
  before Step 2.

## Escalation triggers
- Step 2's precision/recall against ground truth is poor and deterministic
  rules cannot close the gap → back to planner. Do **not** reach for an
  embedding model to rescue it; that breaks the plan's core constraint and is a
  different plan with a different risk profile.
- Step 4 shows computed context is no better than the hand-written section →
  stop at Step 4, keep the tool opt-in, record the finding.

## Done when
- A ground-truth relevance set exists for ≥10 completed plans.
- Retrieval is deterministic: identical input yields byte-identical output, and
  every returned item states why it was included and when it was last verified.
- An empty store yields an empty answer — proven by test, never a guess.
- `context_for_plan` is reachable from both the orchestrator MCP and a script,
  with identical payloads inside the fixed budget.
- Precision/recall against ground truth, and cost against the hand-written and
  whole-tree baselines, are reported as real measured numbers.
- `/work` doctrine is updated **or** a written finding records why it was not.
- `python3 -m ruff check .`, `python3 -m pytest -q`,
  `python3 scripts/check_docs_sync.py` all pass.
- Commits made by the CLI carry validated trailers.
- Every hunk of the final branch diff appears in a criterion slice or the
  unassigned slice, proven by test.
- The critic accepts only when every criterion is `met` and no slice reports a
  defect.
- Measured results against size-based slicing are recorded.
- Unplanned hunks and untouched planned targets are reported, proven by test.
