# Plan: Safe `--batch` on `anchor work` and `anchor review`

- **Value:** high
- **Priority:** P2
- **Slug:** cli-work-review-batch
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** `cli-default-work-review-draft`,
  `work-once-ensure-existing-worktree`
- **Release:** cli-follow-on
- **Soft coord:** `/work --batch` skill + `scripts/batch_dispatch.py` (already
  shipped: prepare-only parallel claims), `/review --batch` skill (already
  shipped: serial per-plan survey, default-on in the harness),
  `skills-cli-loop-instructions` (argv tables after CLI flags land),
  `cli-harness-free-work-review` (headless critic is a different plan)

## Refresh 2026-12-01
- Coordinate with `review-default-one-critic-parallel-passes` (per-plan critic passes inside a batch) and `auto-review-after-work`; this plan owns batch preparation only.

## Likely touch points
- `scripts/anchor_cli.py` — `work` / `review` parsers, `_dispatch`
- `scripts/anchor_ops.py` — new `work.batch` / `review.batch` ops (or wrap
  `batch_dispatch`)
- `scripts/batch_dispatch.py` — reuse `select_batch` + claim/worktree
- `tests/test_anchor_cli.py`, `tests/test_batch_dispatch.py`
- `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`

## Progress
- [ ] Step 1: `anchor work --batch [N]` wraps batch_dispatch
- [ ] Step 2: Safety gates for work batch (overlap, empty touches, no merge)
- [ ] Step 3: `anchor review --batch [N]` serial per-plan, TTY only
- [ ] Step 4: Refuse unsafe flag combos
- [ ] Step 5: Tests + cli.md
- [ ] Done when holds

## Goal
`anchor work --batch` and `anchor review --batch` are the CLI surface for the
**already-shipped** skill batch contracts, with the same safety rules: work
batch **prepares** non-conflicting claims and worktrees and does **not** run
executors or merge; review batch runs **one full critic+survey per plan**
and never a batched Approve, never promotion, never a merge on critic ACCEPT.

## Context read
Harness skills already document `--batch`. The `anchor` CLI does **not**:
`work` help is list/claim/heartbeat/finish; `review` help is “decide one”.
`--set-review-batch` is a **scaffolder** flag (`_SCAFFOLD_ONLY_FLAGS`), not
a plan-verb.

Shipped work batch (`scripts/batch_dispatch.py`, completed
`non-conflicting-parallel-dispatch`): pick up to N ready plans whose
`## Likely touch points` do not overlap; exclude zero-touch plans; claim +
`ensure_worktree` per plan; **never spawn an agent**. Soft-fail one claim
race. Default N=10.

Shipped review batch (skill + blog 2026-09-12): default-on in **harness**
`/review` when 2+ eligible; cap N=3; exclude hold notes, large diffs
(>8 files or ±300 lines), interdependent touches; **required survey per
item**; never batch promotion; `--batch` refuses `--skip-ai`, a slug, or
`--promote`.

CLI must **not** copy the harness default-on for review: a headless
`anchor review` that auto-batches would skip surveys or invent Approves.
CLI review `--batch` is **opt-in**, **interactive TTY**, and still one
decision per plan.

`work_once --max-plans` is a **serial** loop on one worker, not this
feature.

## Constraints
- Reuse `batch_dispatch.select_batch` / claim / `ensure_worktree`. Do not
  invent a second overlap parser.
- Work `--batch` never calls `orchestrate.py`, never merges, never
  `--finish`es the whole batch in one shot.
- Review `--batch` never infers survey answers from a sibling plan, never
  merges on ACCEPT alone, never includes `--promote`, never runs when
  `not sys.stdin.isatty()` (exit 3, say use `--list`).
- Bare `anchor work` / `anchor review` stay **one plan** (after
  `cli-default-work-review-draft`). `--batch` is the only way to get N.
- Cap: work default 10, review default 3; N above default only when the
  operator passed an integer.
- `--batch` + named slug, `--promote`, `--skip-ai` / `--no-delegate` →
  EXIT_ERROR with why.
- Do not `git worktree remove` foreign trees. Reuse leftover
  `feature/<slug>` under `var/worktrees/` (Depends-on already shipped).
- Docs describe shipped CLI flags only after they land.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | `anchor work --batch [N]` dispatches to `batch_dispatch` (print JSON envelope: prepared paths, worktrees, branches, agent-ids). No orchestrate. | `scripts/anchor_cli.py`; `scripts/anchor_ops.py` | `anchor work --batch 2 --json` on a fixture with two non-overlapping plans | mid |
| 2 | Encode work safety: overlap / empty-touch exclusion; partial claim success; `--claim` default true for CLI (print-only with `--no-claim` if cheap). Document that the operator/harness runs K sessions. | `scripts/batch_dispatch.py` (call, don’t fork logic) | existing `tests/test_batch_dispatch.py` still pass; one CLI golden | mid |
| 3 | `anchor review --batch [N]` on TTY: pick eligible `review-needed/` (same exclude rules as the skill), then **loop** existing `review` op once per slug. Stop after any Skip/Defer/Needs Work if operator says stop — at minimum stop the loop on Needs Work unless `--continue`. Each item still `answers.choose`. | `scripts/anchor_ops.py`; `scripts/anchor_cli.py` | unit: two-plan fixture, two `choose` calls, no merge until Approve | mid |
| 4 | Parser refusals: `--batch` with slug / `--promote` / `--list` / `--skip-ai` / headless review `--batch`. Work `--batch --run` is EXIT_ERROR (batch does not execute). | parsers + `_dispatch` | pytest on each combo | mid |
| 5 | `anchor/cli.md` + docs mirror: work prepare-only; review opt-in serial surveys; harness default-on is **not** the CLI default. Tests + CHANGELOG. | `anchor/cli.md`; `docs/docs/tooling/plan-verbs.md`; `CHANGELOG.md` | `check_docs_sync.py`; goldens | mid |

## Risks
- Operators expect `anchor work --batch` to run Lightning on all plans.
  Mitigate: JSON `notes` + stderr “prepared; run one session per worktree”.
- Harness `/review` default-on vs CLI opt-in will confuse. Mitigate: docs
  one paragraph; skills-cli-loop-instructions update is a later plan.
- Review loop that auto-merges Approves in one process is still N merges.
  That is allowed **per survey Approve**, same as N invocations. Never skip
  the survey.

## Done when
- `anchor work --batch` prepares a non-conflicting set and does not start a
  model or merge.
- `anchor review --batch` on TTY runs one critic+survey per eligible plan
  (or documents that critic still needs `--delegate` / harness until
  `cli-harness-free-work-review`).
- Headless `anchor review --batch` exits 3 without merging.
- Illegal flag combos exit 2.
- Overlap / empty-touch / hold / large-diff / promote exclusions match the
  shipped skill rules.
- cli.md states CLI review batch is **opt-in**.
