# Plan: Succinct machine name from `anchor draft` argument

- **Value:** medium
- **Priority:** P1
- **Slug:** draft-succinct-machine-name
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none

## Likely touch points
- `scripts/anchor_ops.py: kebab_slug()` — today's full-brief kebab + 72-char hard cap
- `scripts/anchor_cli.py` `_dispatch` draft branch — `slug = kebab_slug(brief)` before `draft.create`
- `scripts/anchor_ops.py: op_draft_create()` — uniqueness via `plan_store.find_slug`
- `tests/test_anchor_cli.py: test_draft_brief_kebabs_and_writes_planner_plan` — expects `drafts/a-short-brief.local.md`
- `docs/docs/tooling/plan-verbs.md` — `words` help: "kebab slug is derived"
- `CHANGELOG.md` Unreleased

## Progress
- [x] Step 1: Succinct deterministic slug helper
- [x] Step 2: Wire helper into `anchor draft` create; keep Goal = full brief
- [x] Step 3: Collision suffix when the succinct slug is already taken
- [x] Step 4: Tests for short briefs, long sentences, stopwords, cap, collisions
- [x] Step 5: Docs + CHANGELOG
- [ ] Done when holds
- [ ] Review fixes (see Review notes)

## Goal
`anchor draft "<long English brief>"` writes `drafts/<short-kebab>.local.md` whose
slug is a few content words, not a 72-character truncation of the whole sentence.

## Context read
- `scripts/anchor_ops.py` `kebab_slug`: `re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")` then `s[:72] or "draft"`.
- `scripts/anchor_cli.py` ~721–733: `brief = " ".join(words)`; `slug = kebab_slug(brief)`; Goal is the joined brief when it has spaces.
- `op_draft_create` refuses if `find_slug` already has that slug (no numeric suffix).
- `tests/test_anchor_cli.py` `test_draft_brief_kebabs_and_writes_planner_plan`: `"a", "short", "brief"` → `drafts/a-short-brief.local.md`.
- `docs/docs/tooling/plan-verbs.md` and `anchor_cli.py` help: "kebab slug is derived".
- 2026-11-23 live create of this plan: `anchor draft "have anchor draft compute a succinct machine name from the given argument"` wrote
  `drafts/have-anchor-draft-compute-a-succinct-machine-name-from-the-given-argumen.local.md`
  (72-char cap mid-word at `argumen`). Planner body was exploratory and invented
  `slugify("Hello World! 2024")`; that is already today's kebab, not the gap.
- Soft overlap only: `.plans/features/draft-cli-planner-context-roundtrip.local.md`
  (planner NEED_CONTEXT roundtrip). Different problem; do not wait on it.
- Shipped `cli-default-work-review-draft` already made remainder-after-flags the
  description and kebab'd it. This plan tightens the kebab, not that contract.
- `scripts/incident_plan.py: kebab()` is a separate 72-char helper for incident
  filenames. Leave it alone.

## Depends on (detail)
none — uniqueness and kebab already exist; this is a derivation change.

## Constraints
- Slug is computed **before** planner chat (needed for the skeleton and the
  uniqueness check). Do not call a model to name the file.
- Goal, planner user text, and `--goal` stay the **full brief**. Only the
  filename / `Slug:` / JSON `plan` path become succinct.
- Default title: human-readable brief (or `--title`), not the shortened slug.
- Deterministic: same brief → same slug (modulo collision suffix).
- Filesystem-safe: `[a-z0-9]+` tokens joined by `-`; no leading/trailing `-`.
- Do not change `--promote`, `--list`, `--no-delegate`, `.local` stickiness, or
  other verbs.
- Do not edit `scripts/incident_plan.py`.
- One plan for the whole-tree pytest gate.

## Conventions
Python 3.10+, helpers on `anchor_ops` (quirks stay out of callers). Docs pages
mirror `anchor/` + CLI help. Tests in `tests/test_anchor_cli.py` (and a focused
unit for the helper if it is not already covered there).

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Replace or wrap `kebab_slug` with a succinct helper used by draft create. Algorithm: (a) lowercase, split on non-alnum; (b) if the naive kebab is already short (≤5 tokens **or** ≤40 chars), keep it — preserves `a-short-brief`; (c) else drop a small closed stopword set (`a, an, the, to, for, of, from, with, and, or, in, on, at, by, as, is, be, have, has, given, that, this, those, these, plan`) and tokens of length 1; (d) take the first 5 remaining tokens (or until ~40 chars, whichever first); (e) join with `-`; (f) fallback `draft` if empty. Keep a hard cap only as a last resort, never mid-token. | `scripts/anchor_ops.py` `kebab_slug` or new `succinct_machine_name` next to it | unit: long brief from Context read → `anchor-draft-compute-succinct-machine` (or the 5-token prefix the helper actually emits); `"a short brief"` still `a-short-brief`; `"Hello World! 2024"` still `hello-world-2024` | mid |
| 2 | `anchor draft` create: `slug = succinct_…(brief)`; Goal remains joined words; default title is the brief when `--title` is omitted. Parser help says "succinct kebab slug is derived". | `scripts/anchor_cli.py` `_dispatch` draft branch; `op_draft_create` only if title default lives there | `anchor draft --no-delegate --json "have anchor draft compute a succinct machine name from the given argument"` → `drafts/<≤5-token-slug>.local.md`, Goal contains the full sentence | mid |
| 3 | If that slug is already taken in any lane, append `-2`, `-3`, … until free. Refuse only if a sane suffix range is exhausted. Existing exact-slug create of a short name that is free still writes that name. | `scripts/anchor_ops.py` `op_draft_create` | tmp-root: seed `drafts/foo.local.md`, create brief that succincts to `foo` → `foo-2.local.md` | mid |
| 4 | Update `test_draft_brief_kebabs_and_writes_planner_plan` (short brief unchanged). Add cases for the 2026-11-23 long brief, stopword-only leftover fallback, and collision suffix. | `tests/test_anchor_cli.py`; helper unit if split out | `pytest tests/test_anchor_cli.py -q` then full `pytest` | mid |
| 5 | Docs + Unreleased changelog: remainder is still the description; the **filename** is a short content-word kebab. | `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md`; `anchor/cli.md` only if it currently describes kebab derivation | `python3 scripts/check_docs_sync.py` from the worktree | small |

## Risks
- Stopword list eats a load-bearing token (`plan`, `given`) → keep the set small and listed in the helper; tests pin the long-brief example from Context.
- Short-circuit (≤5 tokens / ≤40 chars) leaves some medium sentences unshortened → that is intended; only long briefs are compressed.
- Collision suffixes make slugs less predictable → JSON `result.plan` and the TTY next-command already print the real path; document the `-N` rule.
- Sharing the helper with `incident_plan.kebab` would retarget incident filenames → out of scope.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step looks overqualified for its assigned tier → downgrade

## Done when
- `kebab_slug("a short brief")` (or the new helper, if draft create calls it) is still `a-short-brief`.
- The 2026-11-23 brief yields a hyphenated slug of at most 5 content tokens, no mid-word 72-char chop, and the draft file's Goal still contains that full sentence.
- A second create that would reuse the same succinct slug writes `…-2.local.md` (or the next free suffix) instead of `CliError`.
- `pytest` is green; `python3 scripts/check_docs_sync.py` is OK.
- `plan-verbs.md` help text and CHANGELOG Unreleased describe the succinct filename rule.

## Handoff
handed to /review 2026-11-27

## Review notes
2026-11-27 /review: Needs Work (operator). Critic verdict REVISE (fresh-context
subagent; the CLI critic hung). Work so far is commit `c24a44b` on
`feature/draft-succinct-machine-name`, not merged; continue on that branch.

1. Medium, `scripts/anchor_cli.py` draft branch: an existing long slug is
   shortened before the collision check, so `anchor draft <existing-slug>` writes
   a differently named draft with no note (and calls the planner unless
   `--no-delegate`). A single argument matching a slug in any lane must be used as
   the requested slug, so it gets `-2` and a note. Add a test with a long
   existing slug and make the CHANGELOG claim match.
2. Low, same branch: bound the default title (first line or truncated), including
   in the "to promote ..." next-command text and `draft --list`. Keep the full
   brief as the Goal.
3. Low, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md`: say
   "alphanumeric tokens" rather than words, state the ~40-character bound for long
   briefs, and that five or fewer tokens are kept whole only within 72 characters.
4. `.claude/commands/draft.md` and the Grok draft skill: say that
   `anchor draft <existing-slug>` now creates a suffixed copy.
