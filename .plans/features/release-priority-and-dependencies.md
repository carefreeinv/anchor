# Plan: Releases get `Priority` and `Depends on`, like plans do

- **Value:** medium
- **Priority:** P2
- **Slug:** release-priority-and-dependencies
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** plan-release-tracking

## Progress
- [ ] Step 1: Add optional `Priority`/`Depends on` fields to the release-file schema + doctrine
- [ ] Step 2: `release_progress.py` parses both; reports a release's dependency status (met/unmet) like a plan's
- [ ] Step 3: `--list` sorts by Priority then completion fraction; unmet-dependency releases are flagged, not hidden
- [ ] Step 4: A release with unmet release-`Depends on` never triggers the completion prompt or the picker's release-affinity nudge, even at 100% member completion
- [ ] Step 5: Tests + docs + CHANGELOG
- [ ] Done when holds

## Goal
`.plans/.releases/<slug>.md` gains two optional headers mirroring the plan
schema: `- **Priority:** P1|P2|P3` (default `P2`) and
`- **Depends on:** <release-slug-a, release-slug-b | none>`. `release_progress.py`
reports both — sorted `--list` output and an explicit met/unmet dependency
status per release — and a release blocked on another incomplete release
never fires the "prepare for deployment?" prompt or contributes the
picker's soft release-affinity nudge, even if every one of its own member
plans happens to already be `completed/`.

## Why (this session's context)

Raised immediately after `plan-release-tracking` shipped its first cut
(still in `review-needed/` as of this draft): releases currently have no way
to say "this matters more than that one" or "don't ship this before that
one" — exactly the two things plans already have via `Priority` and
`Depends on`. A large backlog with many releases (this repo alone has 11 as
of 2026-09-11) has no way to signal which release the operator actually
wants finished first, or that one release's work is a prerequisite for
another's (e.g. a `local-inference-optimizations` release probably needs to
land before an `external-backends` release that assumes a stable local
runtime).

## Context read
- `.plans/drafts/plan-release-tracking.local.md` (hard dependency; ships the
  base release schema, `scripts/release_progress.py`, and the `plan_sort_key`
  release-affinity tiebreak this plan extends). Was in `review-needed/` when
  this draft was written — do not start until it's `completed/`.
- `scripts/plan_select.py`'s existing `PRIORITY_RE`/`PRIORITY_RANK`/
  `parse_priority`, `DEPENDS_RE`/`parse_depends_on`,
  `evaluate_dependencies`/`dependency_status` — this plan's release-level
  Priority/Depends-on parsing should reuse the same tolerant parsing
  conventions (accepts `P1`/`p1`/`1`, trailing notes, etc.) rather than
  reinventing a second dialect for release files.
- `scripts/release_progress.py`'s `ReleaseInfo`, `scan_releases`,
  `_read_release_file`, `reconcile_reopen`, `set_status` — this plan adds
  fields to `ReleaseInfo` and parsing to `_read_release_file`; the
  file-rewrite pattern (`set_status`'s line-based approach, not a whole-text
  `.sub()`, per that plan's own hard-won bugfix) is the template for any new
  writer this plan needs.

## Dependencies
Hard-blocked on `plan-release-tracking` landing first — there is no release
schema or script to extend otherwise. No other open plan owns
release-level prioritization or cross-release dependencies.

## Constraints

### C1 — Same tolerant parsing conventions as plan headers
Release `Priority`/`Depends on` fields parse with the same tolerance as the
plan-level versions (`P1`/`p1`/`1`, trailing `— note` text, `none`/`n/a`
equivalents) — reuse `plan_select.py`'s existing parsers rather than writing
a second, subtly-different dialect.

### C2 — A release blocked on another release is not "ready," regardless of member completion
If release `B` depends on release `A` and `A` is not yet `shipped` (or fully
`completed` by member count — decide precisely in Step 2, matching how a
plan's own `Depends on` is evaluated against `completed/`), then `B` never
triggers the completion prompt and never contributes release-affinity bias
to its member plans' picker ordering, **even if `B`'s own members are all
already `completed/`**. Being "done" and being "clear to ship" are different
questions once release-level dependencies exist.

### C3 — Priority never overrides plan-level Priority/Value
This plan's release `Priority` field orders **releases relative to each
other** (for human-facing `--list` sorting, and optionally as an additional,
still-soft term in the picker's tiebreak). It must not become a second path
that lets a release-affinity nudge cross a plan's own Priority/Value
boundary — `plan-release-tracking`'s C1 hard bound stays intact. If
combining release Priority with completion fraction in the picker's bias
term turns out ambiguous or risks weakening that bound, stop and ask rather
than improvising a combined formula.

### C4 — Circular release dependencies are reported, not silently accepted
A cycle (`A` depends on `B`, `B` depends on `A`) must be detected and
reported clearly — never an infinite loop, never a silent pick of one
direction.

## Conventions
Python 3.10+, stdlib only, matching `release_progress.py`'s existing style.
Reuse `plan_select.py`'s parsing helpers rather than duplicating them.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Document the two new optional release-file headers in `.plans/README.md` / scaffold copy, next to the existing `Status`/`Target` schema | `.plans/README.md`, `anchor/scaffold/plans/README.md` | Doctrine shows both fields with tolerant-parsing note | small |
| 2 | Parse `Priority`/`Depends on` in `release_progress.py`'s `_read_release_file` (or a sibling parser reusing `plan_select.py`'s regexes); add dependency-status computation (met/unmet, mirroring plan-level semantics against `completed`/`shipped`) to `ReleaseInfo` | `scripts/release_progress.py` | Fixture: release B depends on release A (not shipped) → B reports `deps unmet: A` | mid |
| 3 | `--list` sorts by Priority then completion fraction (ties: existing slug order); unmet-dependency releases print a distinct marker, never omitted from output | `scripts/release_progress.py` | Fixture with 3 releases at different Priority/completion sorts correctly; blocked release still listed with its marker | mid |
| 4 | Picker integration: a release with unmet release-level deps is excluded from `_release_completion_map`'s bias contribution (its member plans fall back to the neutral bias) and from `/work`'s/`/review`'s completion-prompt eligibility, even at 100% member completion | `scripts/plan_select.py` (`_release_completion_map`), `.claude/commands/work.md`, `.claude/commands/review.md`, `.grok/skills/work/SKILL.md`, `.grok/skills/review/SKILL.md` | Fixture: 100%-complete-but-deps-unmet release does not win the tiebreak over an untagged plan and does not appear as prompt-eligible | mid |
| 5 | Cycle detection (C4); tests for Steps 2-4; CHANGELOG | `scripts/release_progress.py`, `tests/test_release_progress.py`, `CHANGELOG.md` | Fixture with a 2-release cycle reports it clearly, no infinite loop; `pytest tests/ -q` green | small |

## Risks
- **A combined Priority+completion bias term in the picker turns out
  underspecified** → C3's escalation clause; ship Priority as `--list`
  human-facing sort first if the picker-integration design is genuinely
  unclear, and treat picker weighting as a follow-on rather than blocking
  this plan on it.
- **Release dependency semantics drift from plan dependency semantics**
  (e.g. "met" meaning something subtly different) → C1's reuse requirement;
  a second, almost-but-not-quite-identical dependency model is worse than
  reusing the existing one.
- **Cycles** — C4; must be caught, not silently resolved one way.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Whether/how release `Priority` should combine with completion-fraction in
  the picker's numeric bias (vs. staying purely a `--list` sort key) is a
  genuine design call, not a mechanical extension — escalate if Step 4's
  scope isn't obvious once `plan-release-tracking` has actually shipped and
  its real bias formula is in front of you
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- [ ] Release files support optional `Priority`/`Depends on` headers,
      documented in `.plans/README.md` and the scaffold copy
- [ ] `release_progress.py` reports each release's dependency status
      (met/unmet) and sorts `--list` by Priority then completion
- [ ] A release with unmet release-level deps never triggers the completion
      prompt and never contributes release-affinity bias, even at 100%
      member completion
- [ ] A circular release dependency is detected and reported, not looped
- [ ] `pytest tests/ -q` green; docs updated; `/commit-prep` green

## Result
_(executor)_

## How to verify
_(executor)_

## Deferred / concerns
- Whether release `Priority` should numerically combine with completion
  fraction in the picker's bias term, or stay a `--list`-only human sort key,
  is intentionally left for Step 4's executor to judge against the real
  shipped bias formula — see C3's escalation clause.
- Cross-project portability of release dependency cycles (a release in one
  scaffolded project depending on a release slug that only exists in
  another) is out of scope — releases are project-local, same as plans.
