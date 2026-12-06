# Plan: `Depends on: none` is overridden by the detail section's bullets

- **Priority:** P2
- **Slug:** depends-detail-overrides-none-header
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Outdated:** 2026-09-23 — **the defect may be dissolved rather than fixed.** This fixes an ambiguity between a `Depends on: none` header and a `## Depends on (detail)` prose section. Under `index.yaml`, `depends_on` is a typed field and the prose section stops being a parsed source, so the ambiguity cannot arise. Re-check whether any bug remains once the folder layout lands; if the flat layout survives longer than expected, this is still a live bug worth fixing in the interim.

## Refresh 2026-12-01
- **Re-verified 2026-12-01: still reproduces.** `parse_depends_on` on a plan with `Depends on: none` and a `## Depends on (detail)` bullet that starts with a backticked slug returns that slug as a dependency. `index.yaml` has not landed, so the interim fix is still needed. Moved to `bugs/` (P2).

## Likely touch points
- `scripts/plan_select.py: parse_depends_on()` — the unconditional union of header
  slugs and `## Depends on (detail)` bullets; the fix lives here
- `scripts/plan_select.py: DEPENDS_BULLET_RE` — scrapes *any* bullet in that
  section, so prose bullets become phantom slugs
- `tests/test_plan_deps.py: test_parse_depends_on_header_and_section()` — the
  existing union test; the uncovered case sits directly beside it
- `anchor/templates/plan.md` — documents the detail list as "why this blocks us";
  needs to say which field is authoritative when the two disagree
- `scripts/plan_board.py` — second caller of `parse_depends_on`, so a board
  column can show the same phantom blockers

## Progress
- [x] Step 1: Reproduce with a failing test on the real plan text
- [x] Step 2: Make a `none` header authoritative over detail bullets
- [x] Step 3: Stop scraping prose bullets as slugs
- [x] Step 4: Document which field wins in the template
- [x] Step 5: Re-check the live backlog for other silently-blocked plans
- [x] Step 6: CHANGELOG
- [x] Done when holds

## Goal
A plan whose header says `Depends on: none` is pickable by `/work`, even when it
also carries a `## Depends on (detail)` section that documents *coordination*
rather than blockers — instead of being silently unpickable forever.

## Context read
- `scripts/plan_select.py:281-314` `parse_depends_on()` — reads the header via
  `DEPENDS_RE`, correctly drops `none`/`n/a`/`nil`/`null` in `_add()`, then
  **unconditionally** unions in every bullet matched by `DEPENDS_BULLET_RE`
  inside the `## Depends on (detail)` section. Nothing lets the header's `none`
  suppress the section.
- `scripts/plan_select.py:128-131` `DEPENDS_BULLET_RE` = `^\s*-\s*`?([a-zA-Z0-9][a-zA-Z0-9._/-]*)`?`
  — matches **any** leading-dash line, not just slug bullets. A prose bullet
  (`- Coordination only, see below`) yields the phantom slug `Coordination`.
- `tests/test_plan_deps.py:38-47` asserts the union when the header **has** deps.
  `test_parse_depends_none` (l.50) only covers a header with **no** detail
  section. The header-`none` + populated-section case is untested — which is why
  this shipped.
- `anchor/templates/plan.md` — "Optional detail list" whose bullets read
  "`other-slug` — why this blocks us", and above it: "Write slugs in **Depends
  on** (header)". So the header is intended as the authoritative field, and the
  detail list is intended to explain real blockers.
- **Live repro**, `.plans/features/local-coding-harness-survey.local.md`: header
  `- **Depends on:** none`; detail section opens "`none` — nothing must land
  first. Coordination only:" and then lists three slugs it explicitly disclaims
  ("do not entangle now", "deliberately **not** a hard dependency here").
  `plan_fit.py` reports `deps UNMET: local-only-install-path,
  open-models-language-stack-review, local-models-project-stack-specialists`,
  all three of which are drafts and may never land. The plan is P2/high-value
  and cannot be picked by any worker at any tier.

## Dependencies
None. Self-contained parser fix in `plan_select.py` plus its tests.

## Constraints
- **Do not** simply delete the section union — a plan that lists real blockers
  only in the detail section (the template's documented shape) must keep working.
  The existing `test_parse_depends_on_header_and_section` has to stay green.
- Precedence must be explicit and documented, not emergent from regex order.
- No plan file edits as part of the fix — the survey plan's text is *valid* under
  the template; the parser is what is wrong. Fixing the plan instead of the
  parser would leave every future plan the same trap.

## Conventions
Pure-stdlib parser change; tests via `PYTHONPATH=scripts python3 -m pytest`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add failing tests: header `none` + detail bullets → `[]`; and a prose bullet never becomes a slug. Use the survey plan's real wording as the fixture | `tests/test_plan_deps.py` | Both tests fail before the fix | mid |
| 2 | In `parse_depends_on`, make an explicit `none`-class header authoritative: if the header matched and resolved to zero slugs, skip the detail section entirely. Absent header → keep current union behavior | `scripts/plan_select.py` | Step 1's first test passes; `test_parse_depends_on_header_and_section` still green | mid |
| 3 | Tighten `DEPENDS_BULLET_RE` (or post-filter) so only backticked/slug-shaped bullets count — a bullet whose token is a plain English word is not a slug | `scripts/plan_select.py` | Step 1's second test passes | mid |
| 4 | Document precedence in the template: header wins; detail list explains blockers, never adds them when the header says `none` | `anchor/templates/plan.md` | Template states the rule in one line | small |
| 5 | Re-run fit over every lane and report any other plan whose deps were phantom | — | `python3 scripts/plan_fit.py --tier mid` lists the survey plan as eligible | small |
| 6 | CHANGELOG under Fixed | `CHANGELOG.md` | entry present | small |

## Risks
- A plan that *intended* the detail bullets as hard deps while lazily leaving the
  header at `none` will now become pickable. Step 5's sweep is how we catch that;
  mitigation is to fix that plan's header, not to re-widen the parser.
- `plan_board.py` shares the parser, so board output changes too — expected, and
  in the same correcting direction.

## Escalation triggers
- If the sweep in step 5 finds several plans relying on header-`none` +
  real-blocker-detail, stop: that is a convention problem, not a parser bug, and
  the precedence decision needs the operator.

## Done when
- [ ] A plan with `Depends on: none` plus a populated `## Depends on (detail)`
      section parses to zero dependencies
- [ ] A plan that lists blockers only in the detail section (no header field)
      still parses them — existing test green
- [ ] Prose bullets in the detail section never produce phantom slugs
- [ ] `.plans/features/local-coding-harness-survey.local.md` shows as eligible in
      `plan_fit.py` instead of `deps UNMET`
- [ ] Template states which field is authoritative

## Work notes (2026-12-04, /work parallel batch — Sonnet executor, verified by orchestrator)

`feature/depends-detail-overrides-none-header` @ `bfdf7e5` (4 files, +39/−3).

- Steps 1, 2: `parse_depends_on` — a header that matched and resolves to zero slugs returns `[]` and skips the detail section (docstring states precedence). Tests: `test_header_none_overrides_detail_bullets` (survey-plan wording), `test_detail_section_alone_still_parses_without_header`.
- Step 3: already shipped on `dev` (bullet regex accepts only backticked/slug-shaped tokens); added regression test `test_detail_prose_bullet_is_not_a_slug` only.
- Step 4: one sentence in `anchor/templates/plan.md` "Optional detail list" paragraph.
- Step 5 (read-only sweep of `.plans/`): only `features/local-coding-harness-survey.md` had real phantom slugs; escalation trigger did not fire.
- Step 6: CHANGELOG (Fixed).
- Done-when 4, checked by orchestrator: `plan_fit.py --tier reasoner` on `dev` → `skip … deps UNMET: local-only-install-path, open-models-language-stack-review, local-models-project-stack-specialists`; on this branch → `take … good`. (The plan names the file `.local.md`; it is now `features/local-coding-harness-survey.md`.)
- Gates: pytest 1890 passed / 5 skipped; ruff clean; docs-sync OK; blog skipped (parser fix).

**For the reviewer:** one existing assertion changed — `test_parse_depends_none_trailing_period_and_no_bullet` asserted `"foo" in deps` (a detail bullet under a `none.` header), which is the behavior this plan removes; now `deps == []`. Its `none`/`no` token checks are unchanged.

