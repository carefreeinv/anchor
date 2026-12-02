# Plan: Optional plan due dates with automatic priority urgency boost

- **Value:** medium
- **Priority:** P2
- **Slug:** plan-due-dates
- **Preferred models:** mid
- **Depends on:** none
- **Release:** plan-lifecycle-observability
- **Outdated:** 2026-09-23 — **mechanism conflicts with `index.yaml`.** It adds a `- **Due:** YYYY-MM-DD` *markdown header field*, while `plan-folders-structured-sidecars` moves all plan metadata out of the markdown header into `index.yaml` precisely so pickers stop scraping prose. Shipping a new header field now creates one more field to migrate. The feature itself (due-date urgency in mechanical ordering, no LLM judging) is unaffected and worth keeping — respecify it as a typed `index.yaml` field.

## Refresh 2026-12-01
- `plan-folders-structured-sidecars` (features/, P1) moves plan metadata to typed `index.yaml` fields. Implement against the parsed-plan interface, not prose scraping, so this survives that layout change; do not block on it.

## Progress
- [ ] Step 1: Header field + parser (`Due:` → `PlanRecord.due`)
- [ ] Step 2: Urgency classification (overdue / due-soon / not-due)
- [ ] Step 3: Wire urgency into `plan_sort_key` (bare-pick ordering)
- [ ] Step 4: Surface urgency in `--list` / `--json` output (`plan_select`, `plan_fit`, `plan_board`)
- [ ] Step 5: Doctrine + skill docs updated (`/work`, `/review`, plan template)
- [ ] Step 6: Tests + fixtures + CHANGELOG when shipping
- [ ] Done when holds

## Goal

A plan may declare an optional `- **Due:** YYYY-MM-DD` header; when that date is **today, past, or within a configurable "due soon" window**, the plan sorts as more urgent in every mechanical priority ordering (`/work` bare-pick, `plan_select.py`, `plan_fit.py`, `/review`'s queue ordering, `plan_board.py`), without an LLM judging urgency and without breaking any existing behavior for plans that omit the field.

## Context read

- `scripts/plan_select.py` — `plan_sort_key()` (line ~774): the actual bare-pick ordering `(lane, priority, value, mtime, filename)`; `PlanRecord` dataclass (~line 166); `parse_priority()` (~line 222) as the pattern for a new tolerant header parser; `DEFAULT_PRIORITY`, `PRIORITY_RANK`, `VALUE_RANK` module constants.
- `scripts/plan_fit.py` — read-only take/skip CLI; would want to display urgency alongside its existing fit verdict, and its own sort order (if it has one independent of `plan_select`) needs to agree.
- `scripts/plan_board.py` — kanban `--json` dump; per-plan fields (slug/rel/lane/title/priority/value/preferred/depends_on/assignee/path) would gain `due`/`urgency` for dashboards/CI.
- `anchor/templates/plan.md` — the header block or the "how work reaches dev" description would need one more optional field, documented the same way `Assignee` is (optional, defaults, who reads it).
- `.claude/commands/work.md` / `.grok/skills/work/SKILL.md` (and same for `/review`, and `/draft`) — all state the Priority → Value → oldest-mtime → filename algorithm explicitly in prose; a due-date urgency insertion changes that stated order and must be documented in all copies (Claude + Grok), not just one.
- `.plans/README.md` — mentions "do not re-derive priority from chat"; the ordering table there is also a doc-mirror candidate.
- Doctrine precedent: `daemon-markdown-plan-triage` (completed 2026-08-28) established the pattern of **mechanical, LLM-free** header parsing feeding a pure policy function (`plan_parse.py`'s `triage_plan()`) — this plan should follow the same shape: a pure parser + a pure classification function, no daemon/LLM judgment call.
- Inventory (2026-08-28): no existing plan (drafts/features/bugs/in-progress) already owns due dates, staleness, or priority-recompute. `event-driven-plan-watchers` (drafts/) is about **wake latency** (filesystem/MQTT watch vs polling), not urgency ordering — soft thematic overlap only, not a hard dependency in either direction. `review-batch-queue` (drafts/) is about `/review` processing **several** plans per invocation — also soft overlap (both touch "how the queue is ordered/consumed"), no hard dependency.

## Dependencies (how to fill)

Inventoried all lanes 2026-08-28 (see Context read). No sibling plan must land first, and nothing currently open would conflict with this one's Touches. → **Depends on: none**.

## Constraints

- **Backward compatible, additive only.** A plan with no `Due:` header behaves exactly as today — same sort position, same `--list` output shape plus one new (empty/absent) field. No existing test's expected ordering may change unless that fixture is itself given a `Due:` header by this plan's own new fixtures.
- **Mechanical, no LLM.** Date parsing and urgency classification are pure functions over today's date and the header string — no model call, ever, matching the `daemon-markdown-plan-triage` precedent this plan explicitly follows.
- **Tolerant parsing, never crash.** Missing field → `due = None`, no urgency boost (the common case). Malformed date (unparseable, e.g. free text or a typo) → treat as absent, **do not** crash the picker or a fleet daemon's poll loop — same "safe on partial/corrupt input" bar `plan_parse.py`'s `safe_read_text`/`triage_plan` already set.
- **Urgency inserts as its own sort dimension, above Priority but below lane.** `/work`'s hard rule "bugs before features, priority never lets a feature jump a ready bug" must **not** change — an overdue feature still sorts after all ready bugs. Within a lane, an overdue-or-due-soon plan sorts before every not-due plan regardless of stated `Priority`/`Value`; ties within the urgent group, and ties within the non-urgent group, still resolve by the existing Priority → Value → oldest-mtime → filename chain. (Open design question below: is "urgency above Priority" definitely right, or should urgency instead be a tiebreak *within* each Priority tier? Resolve during `/work` or refine now if the operator has a preference — see Open design notes.)
- **One "due soon" window, one place.** A single module-level constant (e.g. `DUE_SOON_DAYS`, default a small number like 3) governs "approaching" everywhere — not a per-call parameter scattered across `plan_select`/`plan_fit`/`plan_board`, so the three tools can't silently disagree about what "soon" means.
- **Timezone/day boundary:** compare **dates**, not datetimes — a plan due "today" is urgent all day regardless of time-of-day or the machine's timezone; avoid `datetime.now()` off-by-one-day surprises across machines in this fleet.
- **Docs mirror repo files; do not restate `.plans/` backlog as product docs** (this repo's own hard rule) — when this ships, `/work`/`/review`/plan-template docs describe the shipped ordering rule, never cite this draft file by slug.
- **Do not invent `Lane:`/`Status:` fields** — `Due:` is a new optional header, not a lane/lifecycle signal; path stays authoritative for lane.

## Conventions

Python 3.10+, stdlib `datetime`/`date` only (no new dependency — matches the `daemon-markdown-plan-triage` precedent of avoiding new deps in `scripts/`, which ships standalone into every consumer project). Pure functions: parse ≠ policy, mirroring `plan_parse.py`'s split. SOLID applies to any new module-level code.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Header + parser:** `- **Due:** YYYY-MM-DD` (ISO date only, no time). New `parse_due(text) -> date \| None`, tolerant (missing/malformed → `None`, never raises). Add `due: date \| None = None` field to `PlanRecord` (additive, keeps existing positional/kwarg call sites working). | `scripts/plan_select.py` | Unit tests: present/absent/malformed/whitespace-variant header | mid |
| 2 | **Urgency classification:** pure `def classify_urgency(due: date \| None, today: date) -> Urgency` (enum or str: `overdue`, `due_soon`, `none`), using the single `DUE_SOON_DAYS` constant. Accept `today` as a parameter (never call `date.today()` inside the pure function) so tests are deterministic. | `scripts/plan_select.py` (or a small new module if it stays cleanly separable, e.g. `plan_urgency.py` — decide during implementation which keeps parse/policy split cleanest) | Unit tests: due yesterday → overdue; due today → overdue-or-due-soon (pick one, document it); due in `DUE_SOON_DAYS`+1 → none; no due date → none | mid |
| 3 | **Wire into `plan_sort_key`:** insert urgency as a new tuple element between `lane_i` and `pri_i` (see Constraints — confirm placement against the Open design note before implementing). Update `plan_fit.py` if it has any independent ordering that also needs urgency, so the two tools agree. | `scripts/plan_select.py`, `scripts/plan_fit.py` | New/updated tests proving: an overdue P3/low plan sorts before a not-due P1/high plan **within the same lane**; a ready bug still sorts before every ready feature regardless of urgency; existing ordering tests for plans with no `Due:` are unchanged | mid |
| 4 | **Surface urgency in output:** `plan_select.py --next`/`--list` and `plan_fit.py`'s take/skip lines show `due=<date>` / `overdue`/`due-soon` when set; `plan_board.py --json` gains additive `due`/`urgency` fields (schema_version bump if the existing JSON schema is versioned — check `plan_board.py`'s `schema_version` handling). | `scripts/plan_select.py`, `scripts/plan_fit.py`, `scripts/plan_board.py` | CLI output spot-checked against fixtures; `--json` additive-only (old field set still present, verified by diffing keys against a pre-change fixture) | mid |
| 5 | **Docs + skill docs:** `anchor/templates/plan.md` header block gains `Due:` (optional, same style as `Assignee`); `.claude/commands/work.md` **and** `.grok/skills/work/SKILL.md` (both copies — do not update only one), same pair for `/review`, plus `.plans/README.md`'s ordering table, all restate the new urgency-insertion rule precisely (where it sits relative to lane/Priority/Value). Docs site mirrors if any of the touched files are synced sources (`check_docs_sync.py` will flag them — review and re-stamp). | `anchor/templates/plan.md`, `.claude/commands/work.md`, `.grok/skills/work/SKILL.md`, `.claude/commands/review.md`, `.grok/skills/review/SKILL.md`, `.plans/README.md`, `docs/docs/` mirrors as flagged | `rg 'Due:' anchor/templates .claude .grok` hits all copies consistently; `check_docs_sync.py` clean after review | small |
| 6 | **Regression suite + CHANGELOG:** full existing `/work`/`/review`/`plan_select`/`plan_fit`/`plan_board` test suites still pass unchanged (proving additive-only); new fixtures under a due-date test file. CHANGELOG entry when shipping (never before). | `tests/`, `CHANGELOG.md` | `pytest -q` exits 0 | mid |

## Risks

- **Urgency placement (above vs. within Priority) is a real design call, not obviously right either way** — see Open design notes below; resolve explicitly rather than picking silently, since it changes what "the next plan" means for every picker in the fleet.
- **Timezone drift across the fleet's machines** — a due-today plan should read the same across every worker; mitigated by comparing dates (not datetimes) and taking `today` as an explicit parameter into the pure classifier rather than each call site computing it independently in a possibly-different timezone.
- **Silent staleness** — a plan sitting in `drafts/` forever with a `Due:` header does nothing (drafts are never bare-picked); this feature only affects `bugs/`/`features/`/the ready-lane pickers. Worth one doc sentence saying so explicitly, so an operator doesn't expect a draft's due date to do anything until promoted.
- **Two tools disagreeing about "soon"** — mitigated by the single shared `DUE_SOON_DAYS` constant constraint above; a reviewer should specifically check `plan_fit.py` doesn't define its own separate window.
- **Test-suite ordering assumptions** — some existing tests may assert exact bare-pick order using fixtures that predate this field; Step 6's "unchanged" claim needs an explicit full-suite run, not just the new tests, to catch any such breakage.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision (urgency-above-vs-within-Priority, or whether `plan_board.py`'s JSON schema needs a version bump) → bigger model / human
- Step overqualified for its tier → downgrade

## Done when

- `PlanRecord` gained an additive `due` field; a plan with no `Due:` header sorts and displays identically to today (proven by the full existing test suite passing unchanged).
- A pure, LLM-free `classify_urgency()` correctly buckets overdue / due-soon / none against a single shared `DUE_SOON_DAYS` constant, with `today` passed in explicitly (deterministic tests, no timezone/day-boundary flakiness).
- `plan_sort_key()` (and `plan_fit.py`'s ordering, if independent) place urgency correctly relative to lane and Priority per the resolved Open design note; bugs still always precede features regardless of urgency.
- `--list`/`--json` output across `plan_select.py`, `plan_fit.py`, `plan_board.py` shows due date and urgency additively.
- `anchor/templates/plan.md`, both `/work` copies, both `/review` copies, and `.plans/README.md` document the new field and the exact urgency-insertion rule; docs site mirrors re-stamped.
- `pytest -q` and any docs build exit 0.
- Diff does not document this plan's own unfinished backlog as product roadmap.

## Open design notes (resolve during /work or refine now)

1. **Urgency above Priority, or a tiebreak within each Priority tier?** This draft currently specs "above Priority" (an overdue P3 plan jumps a not-due P1 plan, within the same lane) because "become higher-priority plan candidates" in the request reads as a hard promotion, not a soft nudge. The alternative — urgency only breaks ties *within* the same P-tier — is more conservative and never lets a low-declared-priority plan leapfrog a high-declared-priority one. **Recommendation: above Priority**, since a human who set a due date presumably wants it honored even against a stale Priority label nobody revisited — but this is exactly the kind of call worth a one-line confirmation from the operator before Step 3 locks it in.
2. **Is "due today" `overdue` or `due_soon`?** Doesn't change sort order (both are in the urgent bucket) but does change what gets printed/logged. Recommendation: `overdue` (a same-day deadline that hasn't been met yet reads as overdue, not merely approaching), but state it explicitly in Step 2's docstring either way so nobody has to guess from behavior.
3. **Should `DUE_SOON_DAYS` be overridable per-invocation** (a `--due-soon-days N` flag on `plan_select`/`plan_fit`) or purely a fixed constant? Recommendation: fixed constant for v1 (simplicity, matches the "one place" constraint) — add a flag later only if an operator actually asks for it.
