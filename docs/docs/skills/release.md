---
sidebar_position: 3.92
sidebar_label: /release · ship a version
---

# `/release`

**Best used:** when it's time to cut a version — not for finishing a single
plan (that's [`/work`](/skills/work) plus an optional [`/push`](/skills/push)).
See [Skills overview](/skills/overview).

`/release` never merges. It reports finished work that is **not** yet on the
release base (so nothing ships silently omitted), plan–diff reviews what
**is** already on the base against its plan, then tags and pushes — in that
order, with hard stops along the way. Branches reach the base through
[`/review`](/skills/review) Approve or a [`/work`](/skills/work) scoped
merge; `/release` is not a third route onto an integration branch.

## Why use it

| Without `/release` | With `/release` |
|---------------------|------------------|
| Finished branches sit forgotten outside integration | Every unmerged branch is reported before a tag ships, classified by its plan's lane |
| A version ships with no second look at what's already on the base | Each shipping branch gets a **plan–diff review** — scope, completeness, correctness, doctrine, fit |
| A weak executor's mistakes ship silently | HOLD blocks the tag until the user overrides after seeing why |
| Tag scheme invented per release | Delegates version detection/creation to [`/tag`](/skills/tag) |

## Usage

| Invocation | Behavior |
|------------|----------|
| (default) | Unmerged-work report + **plan–diff review** + tag/push. **No merging** |
| `/release --dry-run` | Report (+ review if cheap); no tag or push |
| `/release --since <Nd>` | Recency window for "recent" unmerged commits (default `30d`) |
| `/release --all-pending` | Ignore recency; every branch ahead of base is a candidate |
| `/release --base <branch>` | Override the release/integration base |
| `/release --exclude <branch>,…` | Pre-seed exclusions (table still shown; user can change it) |
| `/release --skip-review` | Explicit only — skips the plan–diff review, with a printed risk line |

## Pipeline

```text
resolve base (dev → develop → main/master)
  → refuse a protected base or checked-out branch (before anything is written)
  → unmerged-work report (scripts/pending_merges.py), classified by plan lane
  → stop-and-confirm (hard, if anything sits in completed/ or review-needed/)
  → plan-diff review of what is already on the base → PASS / PASS WITH NOTES / HOLD
  → confirm version (or /tag --suggest)
  → offer the changelog.d/ upgrade (single-file CHANGELOG only) → CHANGELOG dated section
  → /commit-prep if dirty → /tag → push base + tag
  → verify (git describe, excluded/unmerged work list, release URL)
```

## The plan–diff review

For each set of commits already on the release base since the last tag, the
session running `/release` — not a rubber stamp — reads the diff and checks
it against the related plan (resolved from `.plans/completed/` by slug, or a
ready/in-progress match, or flagged **unplanned** if neither exists). This is
the point in the pipeline built specifically to catch a lesser executor's
mistakes — scope creep, an unevidenced `Done when`, tests left red, secrets,
docs restating unfinished plan backlog — while a stronger reviewer is still
in the loop, before a version ships with them in it.

Preferred models for this step: **mid+ / reasoner / frontier**. An
underqualified session opens with `SUGGEST-ESCALATE` for the review rather
than rubber-stamping everything PASS.

## Changelog layouts

Unreleased notes can live in one block or in one file per change:

| Layout | Where a note goes | At release |
|--------|-------------------|------------|
| Single file | a bullet under `## [Unreleased]` in `CHANGELOG.md` | the block becomes the dated section |
| Fragments | a new file, `changelog.d/<slug>.<type>.md` | files are grouped into the dated section, then deleted in the release commit |
| Towncrier, scriv, Changie | that tool's own files | run that tool before tagging; Anchor reports the command and never folds them |

`<type>` is a [Keep a Changelog](https://keepachangelog.com) heading: `added`,
`changed`, `deprecated`, `removed`, `fixed` or `security`. With fragments, parallel
branches add different files, so they do not conflict on the changelog.

On a single-file project `/release` offers the upgrade once per run, and changes
nothing without a yes. `anchor release` prints the offer in a terminal and under
`--dry-run`. To upgrade at any time (in a scaffolded project the script is under
`.anchor/scripts/`):

```bash
python scripts/changelog_layout.py --root . --migrate
```

It moves each unreleased bullet into its own file, leaves released sections byte for
byte as they were, and does not commit. It refuses when git ignores `changelog.d/`
(a `*.d` pattern does), because the notes would never be committed. The
`changelog.d/README.md` it writes marks the directory as Anchor's: keep it. A
`changelog.d/` without it belongs to another tool and is never folded. A release stops, changing nothing, on a
fragment that is empty or misnamed.

## Safety

- **`/release` never merges.** It tags what is already on the release base;
  branches reach `dev` through `/review` Approve or a `/work` scoped merge,
  and `main` only through `/review`'s promotion survey.
- **Never releases on a protected base** — no version commit, tag or push there,
  nor on a protected branch that happens to be checked out (the release commit
  lands on the checked-out branch); release from the integration branch and land
  it through a pull request.
- **The unmerged-work confirmation is not optional** when anything sits in
  `completed/` or `review-needed/` — no silently shipping past finished work.
- **Plan–diff review is not optional** — `--skip-review` is explicit-only
  and prints its risk before running.
- **HOLD blocks the tag** without an explicit user override after seeing why.
- **Never force-pushes, never rebases a shared branch.**
- **Never invents a tag scheme** — delegates to `/tag`.

## Scaffolded?

Yes — dual-use Claude command + Grok skill (`scripts/anchor.py` platform lists).

Full contract: source `.claude/commands/release.md` / `.grok/skills/release/SKILL.md`.
