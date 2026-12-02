# Plan: `/anchor-forecast` — predict when major features will be ready to test/deploy

- **Value:** medium
- **Priority:** P2
- **Slug:** anchor-forecast
- **Preferred models:** mid, reasoner, Claude Sonnet 5, Grok 4.5
- **Depends on:** none

## Refresh 2026-12-01
- Uses `lane-transition-log` events when present (else git/mtime) and the `plan-due-dates` `Due` header when present; neither is a dependency.

## Progress
- [ ] Step 1: Author dual-use `/anchor-forecast` skill bodies
- [ ] Step 2: Progress + duration helpers (stdlib, optional script)
- [ ] Step 3: Scaffold registration + platform cross-links
- [ ] Step 4: Tests for helpers and skill smoke expectations
- [ ] Step 5: Docs + CHANGELOG (blog only if warranted)
- [ ] Done when holds

## Goal

Operators can run **`/anchor-forecast`** in a scaffolded project and get a
**rough, evidence-based prediction** of when the next **major** feature (or
epic-shaped cluster of plans) will be ready for **human testing / review /
deployment** — grounded in current `.plans/` lane status, step-level Progress
checklists, dependency graphs, and historical completion times for similar
work — without inventing false precision.

## Context read

- User request (this draft): agent should look at plan statuses (e.g. a major
  image-processing epic ~60% implemented), compare remaining work to how long
  similar completed work took, and estimate when that epic is likely ready for
  testing/deployment
- Shipped kanban + JSON: `scripts/plan_board.py` (`--once`, `--json`
  schema_version 1) — columns, cards (slug/lane/title/priority/value/
  preferred/depends_on/assignee), 7-day **Completed** / **Processed**
  throughput, optional `.plans/logs/` event labels
- Shipped Progress convention: `anchor/templates/plan.md` `## Progress` —
  advisory `- [ ] Step N:` + trailing `- [ ] Done when holds`; **not**
  parsed by board/JSON today (agent or a new helper must read plan bodies)
- Lane doctrine: `.plans/README.md` — path-authoritative; finish defaults to
  `review-needed/` then human `/review` before `completed/` and before
  promote-to-main; interactive `/work` may land on **dev** only with operator
  answer + scoped gate — **deployment readiness ≠ agent Done when alone**
- Selection/header parse: `scripts/plan_select.py` (`parse_depends_on`,
  `parse_value`, `parse_priority`, `plan_slug`, …)
- Skill house style: `.grok/skills/optimize/SKILL.md`,
  `.grok/skills/fleet-watch/SKILL.md`, `.claude/commands/optimize.md` —
  usage tables, hard rules, Result / How to verify / Deferred footer
- Scaffold dual-use pairs: `scripts/anchor.py` (~Claude commands + Grok
  skills); docs mirrors under `docs/docs/skills/`
- Soft-related (not blockers):
  - `lane-transition-log` (drafts) — richer per-event timestamps when present;
    forecast must work without it (git/mtime fallbacks like the board)
  - `deploy-gh-pages-status-monitor` (drafts) — watches a CI deploy *run*;
    orthogonal to *when a feature is ready to deploy*
  - `mcp-coordinator-dashboard` (drafts) — MCP process stats only; must not
    become the forecast source of truth for plan bodies
  - `linear-plans-backend` (features) — future backend; v1 stays filesystem
    `.plans/` like `plan_board`
  - `plans-kanban-board` / `plan-board-json-export` (completed) — primary
    inventory surface this skill reuses

Inventoried `.plans/**` (2026-08-12): **no** open plan owns deployment ETA /
ship-date forecasting / velocity-from-plans analysis.

## Dependencies (how to fill)

| Plan / surface | Relation |
|----------------|----------|
| `plan_board.py --json` (shipped) | **Reuse** as primary inventory dump |
| `## Progress` checklist convention (shipped) | **Reuse** for % remaining; parse in skill/helper |
| `lane-transition-log` (draft) | Soft — better duration signals when logs exist |
| `deploy-gh-pages-status-monitor` (draft) | Soft / orthogonal — post-push CI watch |
| `linear-plans-backend` (features) | Soft — out of scope for v1 |

**Depends on:** `none` — board JSON + Progress convention are already shipped.

## Depends on (detail)

- none

## Constraints

### Product shape (hard)

- Ship a **dual-use skill** `/anchor-forecast` (Claude command + Grok skill), not
  a always-on daemon. One project per invocation; analysis only.
- **Read-only on `.plans/`** — never promote, claim, move, or edit plans as
  part of a forecast run (same spirit as `plan_board`).
- **Do not implement product features** the forecast discusses — only estimate.
- **Do not document draft backlog as product docs** (mythos-core rule 12 /
  docs-not-plans). Forecast output is a **session report**, not a roadmap
  page, CHANGELOG entry, or blog post about unfinished plans.
- Prefer reusing `python3 scripts/plan_board.py --json` (or the consumer
  project’s `.anchor/scripts/plan_board.py` when fleets-copied) over a second
  full-tree scanner. Add a **small stdlib helper** only where the board JSON
  is insufficient (Progress checklist parse, historical duration samples).

### What “ready to deploy / test” means (hard)

Forecast targets are **human-facing readiness**, not “agent checked Done when”:

| Milestone | Typical signal |
|-----------|----------------|
| **Ready for human test / review** | Plan (or epic cluster) can reach `review-needed/` with Done when holding; Progress steps complete |
| **Ready for integration deploy (dev)** | After `/review` Approve → `completed/` **or** operator-authorized `/work` culmination merge to **dev** (when that path applies) |
| **Ready for production / main** | Only after `/review` promotion path to **main** when that is the project’s release model — call this out separately; never treat `review-needed/` alone as “shipped to prod” |

Always state **which milestone** each ETA is for. Default headline answer =
**next major feature ready for human testing/review** (usually `review-needed/`
entry), plus a second line for **integration/main** if evidence exists.

### Epic / “major feature” identification (hard)

An **epic-shaped unit of forecast** is one of:

1. **Single large plan** — `Value: high` **or** ≥ ~6 Steps **or** Priority P1,
   currently in `in-progress/`, `review-needed/`, or ready (`bugs/`|`features/`)
   with non-trivial remaining Progress.
2. **Depends-on cluster** — connected component of open plans linked by
   `Depends on` (treat as one epic when remaining work is jointly required).
3. **Human-named focus** — if the user passes a slug/theme
   (`/anchor-forecast image-processing`), forecast **that** unit even if smaller.

Do **not** invent epic titles from marketing prose. Prefer plan **Slug** +
**Goal** first line. Soft thematic clustering (shared prefix, overlapping
Goals) is allowed only as a **secondary** grouping with confidence marked
`low` and listed as an assumption.

**“Next major” default pick:** among open epic units, choose the one with the
**earliest predicted ready-for-review date** that is still incomplete; if
several are close, prefer higher Priority/Value and note the runners-up in a
short table (cap 3–5 epics total in the report).

### Progress and remaining work (hard)

- Parse `## Progress` checkboxes when present:
  - `done_steps` / `total_steps` (ignore freeform notes after the checklist)
  - treat missing Progress as **unknown** — fall back to Steps table row count
    vs freeform “done” notes, or lane-only heuristics, with **wider** ranges
- Rough completion fraction for display:
  `checked / max(total, 1)` (exclude or include `Done when holds` consistently;
  document the chosen rule in the skill — prefer **include** that bullet as
  the last gate before review-needed).
- Remaining work units ≈ unchecked Progress bullets (or remaining Steps).
  Do **not** claim calendar precision from step counts alone.

### Historical duration / similarity (hard)

Estimate **time per remaining unit** from project history, in priority order:

1. **`.plans/logs/`** event CSVs when present (entered in-progress →
   review-needed / completed) for same slug or similar plans
2. **Git history** on completed plan paths (first appearance under
   `in-progress/` / last under `completed/`, or commit times) when available
3. **Board throughput** — 7-day Completed/Processed rates as a project-level
   prior when per-plan history is thin
4. **Step-size / Preferred models** prior — e.g. `small` step templates vs
   `reasoner` multi-file steps get different default day-ranges when no
   samples exist (state that defaults are **weak priors**)

**Similarity** for “work like the pending epic work”:

- Same Priority/Value band and similar step count / Preferred models tier
- Same top-level touch areas when cheap to infer from Steps **Touches** column
  on completed plans (optional; skip if noisy)
- Never require exact domain match (“image processing”) — say so when
  comparing across domains

Emit **ranges** (e.g. “likely 4–10 calendar days of active agent/human review
time, wall-clock ~1–3 weeks if throughput stays near the last 7 days”) plus
**confidence:** `high` | `medium` | `low` with one-line why (sample size,
missing Progress, blocked deps, review bottleneck).

### Honesty / anti-false-precision (hard)

- Never output a single hard date as fact. Prefer windows + assumptions.
- Surface **blockers**: unmet `Depends on`, plans in `blocked/`/`ambiguous/`,
  large **Processed ≫ Completed** gap (human review queue), human-only
  **Assignee**, missing lease / stalled in-progress without progress.
- If history is empty (new project): say so; give order-of-magnitude step
  priors only; confidence `low`.
- Calendar dates may assume **today** as `generated_at` and optional
  operator-active days/week (default: note “agent-days” vs wall-clock; do not
  silently assume 24/7 agent fleet unless fleet-watch / work_once evidence
  exists in the project).

### Implementation footprint (hard)

- Python 3.10+, **stdlib only** for any new helper script (match plan_board).
- Optional script name suggestion: `scripts/plan_forecast.py` **or**
  functions under a thin module imported by tests — only if the skill would
  otherwise reimplement fragile parsing thrice. Prefer:
  - `parse_progress_checklist(text) -> {checked, total, labels}`
  - `estimate_plan_durations(...)` pure helpers with unit tests
  - CLI optional: `--json` summary of inventory + progress fractions for the
    skill to load, **not** a black-box ML predictor
- Skill remains the place for **judgment** (epic pick, narrative, caveats).
- Register dual-use in `scripts/anchor.py` pairs + copy skill files under
  `platforms/` as other skills do.
- Docs: `docs/docs/skills/anchor-forecast.md` (or name matching skill) +
  overview link; describe **shipped** behavior only after implement.

### Out of scope (v1)

- Auto-scheduling agents or changing `/work` pick order based on ETA
- Writing ETAs into plan files or Linear
- CI gates that fail builds on “missed” forecasts
- Production deploy automation (that stays `/deploy`)
- Multi-project fleet rollup (single project root only)
- Training or calling external forecasting APIs

## Conventions

- Skill markdown house style: frontmatter `name` / `description` /
  `argument-hint`; Usage table; Hard rules; numbered pipeline; Result footer.
- Python: pure functions, pathlib, dataclasses or plain dicts; no new deps.
- SOLID: inventory/parse pure; presentation in the skill; CLI thin if present.
- Path is authoritative — never instruct the skill to write `Lane:`/`Status:`.

## Design (skill pipeline)

```text
resolve project root (.plans/ present?)
  → load board (plan_board --json; include-parked if useful for blockers)
  → for open plans of interest: read body → Progress + Steps + Depends on
  → build epic units (single large / dep clusters / user focus)
  → sample historical durations (logs → git → throughput → weak priors)
  → estimate remaining → readiness windows per milestone
  → present forecast package (human)
  → footer (no plan moves, no /work)
```

### Usage

| Invocation | Behavior |
|------------|----------|
| `/anchor-forecast` | Full forecast; pick next major epic + short table of near competitors |
| `/anchor-forecast <slug\|theme>` | Focus that plan or theme/cluster |
| `/anchor-forecast --json` | If helper CLI exists: machine-readable inventory+estimates only; skill may still narrate when run interactively |
| `/anchor-forecast --all` | List forecasts for up to N open epics (cap ~10), no single “next” pick |

### Forecast package (operator-facing)

Present before footer:

1. **Project** path + `generated_at` + throughput snapshot (7d Completed /
   Processed)
2. **Headline:** next major unit (slug/title), ~progress % if known, **ETA
   window** for ready-for-review, confidence, one-line basis
3. **Milestone split:** review-ready vs integration/main (if different)
4. **Evidence:** remaining steps, similar completed plans (slugs + observed
   durations), throughput prior, blockers
5. **Also moving:** 2–4 other open majors with shorter one-liners
6. **Assumptions** bullet list (active days/week, review lag, no new scope)

Example tone (illustrative, not a fixture):

> **Next major:** `image-pipeline` — Progress 5/8 (~63%).  
> **Ready for human review:** ~5–12 days wall-clock (confidence: medium) —
> remaining 3 steps resemble `thumb-cache` + `exif-normalize` completed in 2–4
> agent-days each; 7d throughput 3 completed plans; review queue currently 1.  
> **Main/prod:** add human `/review` + promote lag (not estimated tightly).

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Author dual-use `/anchor-forecast` skill (Claude command + Grok skill): Usage, hard rules, epic pick, progress/history heuristics, forecast package, footer, out-of-scope | `.claude/commands/anchor-forecast.md`, `.grok/skills/anchor-forecast/SKILL.md`, `platforms/claude-code/commands/anchor-forecast.md`, `platforms/grok-build/skills/anchor-forecast/SKILL.md` (match existing dual-use layout) | Dry read-through against a fixture tree with in-progress Progress 60% + 2 completed similars → package names milestones + range + confidence; never moves plans | mid |
| 2 | Add stdlib Progress parse + optional duration/inventory helpers (and thin CLI only if it materially helps the skill); unit tests for checkbox math, missing Progress, dep-cluster grouping smoke | `scripts/plan_forecast.py` and/or helpers next to `plan_board.py`; `tests/test_plan_forecast.py` (names may adjust) | `pytest` green; parse of sample Progress yields stable checked/total; empty history → low-confidence path without crash | mid |
| 3 | Register skill in scaffold dual-use pairs / fleet or platform copy paths as other skills; cross-link from work/review/deploy related sections if one line fits | `scripts/anchor.py`, platform overview mirrors as needed | Fresh-scaffold or pair list includes anchor-forecast; no broken relative links | mid |
| 4 | Tests for helpers + any CLI JSON schema stability; skill smoke expectations documented in tests or skill “Quick discovery” | `tests/…` | CI/`pytest` subset passes offline | mid |
| 5 | Public docs page + skills overview bullet + CHANGELOG; blog only if the feature is user-visible enough to warrant (operator ETA skill) | `docs/docs/skills/…`, `docs/docs/skills/overview.md`, `CHANGELOG.md`, optional blog | Docs describe shipped behavior only; check_docs_sync / manual mirror if this repo requires it | small / mid |

## Risks

- **False precision** → skill hard-rules force ranges + confidence; forbid single hard dates as facts
- **Progress not on older plans** → wider uncertainty; lane + Steps fallbacks only
- **Thin history / new repos** → weak priors; explicit `low` confidence
- **Confusing “deploy” with “agent done”** → milestone table (review vs dev vs main)
- **Epic hallucination** → prefer Depends-on clusters + Value/size; soft theme group = low confidence
- **Duplicating plan_board scanners** → reuse `--json`; helpers only for Progress/duration
- **lane-transition-log still draft** → dual path logs → git → throughput
- **Review bottleneck dominates** → always surface Processed vs Completed gap

## Escalation triggers

- Ambiguous definition of “major” for a given project’s backlog → ask once or default to table of top candidates
- Architectural choice: heavy predictive model vs skill heuristics → stay heuristics (this plan); bigger model only if operator demands research-grade forecasting
- Step fails verification twice → reasoner pass on parsing edge cases
- Forecast skill starts wanting to write into plans or change pick order → stop; new plan

## Done when

- [ ] `/anchor-forecast` exists as dual-use Claude + Grok skill (scaffold-registered) with the pipeline and hard rules above
- [ ] Progress checklist parsing is defined and covered by unit tests (helper or equivalently testable pure functions)
- [ ] Forecast package distinguishes review-ready vs integration/main milestones and always includes confidence + assumptions
- [ ] Read-only: documented and no code path moves/edits `.plans/` during forecast
- [ ] Reuses board inventory (`plan_board --json` or shared builders) rather than a divergent lane model
- [ ] Docs + CHANGELOG updated for **shipped** behavior; no draft-backlog product docs
- [ ] Tests green for helpers; dry read-through of skill against a multi-plan fixture narrative works without inventing deploys
