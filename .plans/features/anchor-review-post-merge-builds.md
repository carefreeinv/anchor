# Plan: `/anchor-review` plus post-merge build attempt

- **Value:** medium
- **Priority:** P2
- **Slug:** anchor-review-post-merge-builds
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none
- **Release:** cli-naming

## Refresh 2026-12-01
- Deliberately does the `review` rename first and edits `anchor-command-prefix-rename` (Step 6) so that plan treats review as done; keep that order. Shares the post-Approve section with `review-prompt-promote-after-approve`.

## Progress

- [ ] Step 1: Canonical rename + `/review` alias stubs
- [ ] Step 2: Scaffold map + `detect_layout_moves` for review only
- [ ] Step 3: Post-merge build attempt in the skill
- [ ] Step 4: Live cross-references → `/anchor-review`
- [ ] Step 5: Docs page, redirects, overview
- [ ] Step 6: Coordinate the family-wide rename draft
- [ ] Step 7: Tests + docs sync + CHANGELOG
- [ ] Done when holds

## Goal

The human sign-off skill is invoked as **`/anchor-review`** (short **`/review`**
still works as an alias) and, after a **successful** Approve or Promote merge,
**attempts** the project’s relevant local test/build commands for the files
that just landed — report the result, never revert the merge.

## Context read

- `.grok/skills/review/SKILL.md` and `.claude/commands/review.md` — same
  contract: one decision per invocation; Approve merges `feature/<slug>` →
  integration then `completed/`; empty-queue Promote merges integration →
  mainline. **§6 Launch** (`--no-launch`) is **pre-survey** local servers, not
  a post-merge verify. After merge today: report SHA, optional `--push`,
  lane move. Out of scope already includes “Release tags / version bumps.”
- `docs/docs/skills/review.md` — public page at `/skills/review`; install
  table names the unprefixed scaffold paths.
- `scripts/anchor.py` `PLATFORMS`:
  `(".claude/commands/review.md", …)` and
  `(".grok/skills/review/SKILL.md", …)`; `detect_layout_moves` already
  migrates old dest → new dest on `anchor --upgrade`.
- `tests/test_anchor.py` asserts those dests.
- `/commit-prep` Gate 1 — **project-agnostic discovery** of what “green”
  means (CI workflow commands, then `make test` / `npm test` / language
  default). Reuse this *discovery order*, not the whole prep skill (no
  changelog/blog, no commit).
- `/deploy` — ships with the project’s **existing** deploy tooling. Post-merge
  work here is **local verify**, not a deploy.
- Draft `anchor-command-prefix-rename` (still `drafts/`) — family-wide
  `anchor-<verb>` + alias stubs + upgrade MOVEs. Provisional note: `review`
  gets an alias (adjacent to harness `code-review` / `security-review`, not
  equal). **This plan ships the review rename now**; that draft must skip
  review once this lands (step 6). Do **not** wait for it (still a draft;
  user asked for review-only + builds).
- Completed `review-skill` / `review-merge-to-dev-and-promote` — shipped
  behavior this plan extends; do not reopen merge authority.
- `/work` culmination merge (`merge_feature.py`) is a **second** path onto
  `dev`. Out of scope here unless a one-line “same post-merge attempt is
  welcome later” note in Deferred.

## Dependencies (how to fill)

Inventoried all lanes 2026-08-15.

| Plan | Relationship |
|------|----------------|
| `anchor-command-prefix-rename` (drafts/) | Soft collision on the review *files*. This plan owns `/review` → `/anchor-review`. Update that draft in step 6 so it does not `git mv` review twice. **Not a hard dep** — it is not in a ready lane. |
| `review-verdict-labels` (drafts/) | Orthogonal (verdict words). |
| `no-empty-work-to-review-needed` (drafts/) | Orthogonal (`/work` finish). |
| `docs-skill` / `run-skill` / `promote-skill` | Unshipped skills; prefix-rename already says they ship prefixed. |

**Depends on: none.**

## Constraints

### Rename

- Canonical name is **`/anchor-review`**. Files:
  - `.claude/commands/anchor-review.md`
  - `.grok/skills/anchor-review/SKILL.md` with `name: anchor-review`
- Keep a **short alias** `/review` as a **stub** (one-line description +
  “read the canonical file in full; pass `$ARGUMENTS` through”). Do not
  duplicate the body. If a live harness inventory at execution time shows
  `/review` is now a built-in, drop the alias and say so in `## Result`.
- Reuse `detect_layout_moves` for existing scaffolded projects. Both-old-and-new
  → skip, resolve manually. Never delete a hand-edited unprefixed file the
  move did not consume.
- **Don’t mass-substitute** `/review` (collides with “code review”,
  `templates/review.md`, `review-needed/`, `docs/blog`). Band-by-band file
  lists in Steps.
- No-touch: `docs/blog/**`, existing CHANGELOG entries, `.plans/completed/**`,
  `## Result` / `## Handoff` already written. Exception: unshipped
  `anchor-command-prefix-rename` body (step 6).

### Post-merge builds

- Run **only after a successful local merge** (Approve feature→integration,
  or Promote integration→mainline). Skip when merge was skipped (“no branch”
  / “already on integration”) unless the operator asks.
- **Attempt, do not gate the merge.** Merge and (on Approve) the
  `completed/` move already happened. A red build **must not** revert the
  merge, force-push, or move the plan back to `review-needed/`. Footer
  reports commands + exit codes; red → human decides (`/work` fix, CI, revert).
- **Relevant** = commands this project already uses to prove the *landed
  tree* builds, discovered like `/commit-prep` Gate 1, then **filtered by
  the merge range** (`<integration>^1..<integration>` after FF, or the merge
  commit’s first-parent range):

  | Range touches… | Auto-run if present |
  |----------------|---------------------|
  | Python / `tests/` / `pyproject` / `scripts/` | `pytest` (or CI’s test command) |
  | `docs/` docs-site sources | `npm run build` in `docs/` (or the project’s docs build) |
  | JS/TS app sources / `package.json` | `npm test` and/or `npm run build` if those scripts exist |
  | `Makefile` with `test` / `build` | that target when sources it covers changed |
  | Nothing matching | one line “no post-merge build”; do not invent a suite |

- **Auto-run OK:** in-tree tests, `npm run build`, docs build, `make test`.
- **Confirm first / print-only:** Docker Compose, migrations, `sudo`,
  remote deploys, Pages/`gh` watches, anything `/deploy` would do, privileged
  ports, destructive resets. This skill does **not** become `/deploy`.
- New flag **`--no-build`**: skip the post-merge attempt. Do **not** overload
  `--no-launch` (that remains pre-survey servers).
- Time-box: if a command has no reasonable local bound, start it and say
  how to watch/stop; do not hang the survey footer forever. Prefer the same
  commands CI already runs (they are the definition of green).
- Two failures on the same command → stop that command; still report others.
  Never weaken tests to go green.
- Skill-only procedure (like `/commit-prep`). No new `scripts/*.py` unless
  discovery proves too fuzzy in execution — then a tiny helper is allowed
  and must be tested.

### Docs / doctrine

- Docs describe **shipped** behavior. CHANGELOG Unreleased only; no `.plans/`
  citations. Mirror every platform file this plan edits (`check_docs_sync.py`).

## Conventions

Markdown skills: existing frontmatter (`name` matches Grok dir). `git mv` so
history follows. Python 3.10+ for `anchor.py` / tests; Protocols only if a
helper appears. SOLID applies.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | `git mv` Claude `review.md` → `anchor-review.md` and Grok `skills/review/` → `skills/anchor-review/`. Update frontmatter `name:`, H1, “`$ARGUMENTS` is everything after…”, and trigger phrases (`Use when the user runs /anchor-review` plus `/review`). Write alias stubs at the old paths (≤10 lines, delegate). Re-check harness collision at execution time; drop alias if `/review` is now built-in. | `.claude/commands/anchor-review.md`, `.claude/commands/review.md`, `.grok/skills/anchor-review/SKILL.md`, `.grok/skills/review/SKILL.md` | `git status` shows `R` for the canonical files; Grok `name:` equals dir; stubs name exactly one canonical file | mid |
| 2 | Point `PLATFORMS` at the canonical paths **and** the alias stubs. Add review-only rows to `detect_layout_moves`. Keep the both-exist skip. | `scripts/anchor.py` | On a tree copied from pre-rename dests: `--check` lists MOVE + stub ADD; `--upgrade --yes` leaves `anchor-review` + stub, no lost hand-edits | mid |
| 3 | Add **§ Post-merge build** after successful merge (plan §11 and promotion merge): discovery + range filter + auto vs confirm table + `--no-build` + footer fields (`builds: <cmd> → <exit>` or `skipped`). Pipeline diagram gains one line after merge. `--no-launch` unchanged. | same canonical skill files (Claude + Grok must stay aligned) | Skill greps for `--no-build` and “must not revert”; launch section still separate | mid |
| 4 | Live operator-facing `/review` **command** mentions → `/anchor-review` (alias in one clause). Targeted files only: `CLAUDE.md`, `platforms/{claude-code,grok-build,chat,nvidia-nim}/**`, `.claude/commands/work.md` + other skills that tell the human to run `/review`, `.grok/skills/*/SKILL.md`, `anchor/scaffold/plans/README.md`, `.plans/README.md`, `scripts/pending_merges.py` / `work_once.py` / `merge_feature.py` **newly emitted** strings + their tests. Leave `review-needed/`, `templates/review.md`, and “code review” prose alone. | those paths | `rg -n '/review\\b' platforms .claude/commands .grok/skills CLAUDE.md` is only alias stubs + “alias for /anchor-review” + lane-name hits | mid |
| 5 | `git mv docs/docs/skills/review.md` → `anchor-review.md`; retitle; document alias, `--no-build`, post-merge attempt. Update `docs/docs/skills/overview.md` and in-repo links (`quick-start`, `how-work-reaches-dev`, platform pages, doctrine). Preserve old `/skills/review` URL (Docusaurus `slug:` **or** client-redirects — pick the smaller change; if adding the plugin is heavier than a `slug:`, use `slug:` and note it). | `docs/docs/**` | `cd docs && npm run build` has no broken `/skills/review` or `/skills/anchor-review` link | mid |
| 6 | Edit `drafts/anchor-command-prefix-rename.local.md`: review is **already** `anchor-review`; that plan must not MOVE it again; alias policy already satisfied for this verb. | `.plans/drafts/anchor-command-prefix-rename.local.md` | That draft’s Steps no longer list `review` as a file to `git mv` | small |
| 7 | Update `tests/test_anchor.py` dests + a MOVE case for review. Full pytest for touched scripts. `check_docs_sync.py`. CHANGELOG **Changed**: `/anchor-review` is the canonical name (`/review` alias); after a successful merge the skill attempts relevant local builds (`--no-build` to skip). Blog only if `/commit-prep` Gate 3 says so. | `tests/test_anchor.py`, `CHANGELOG.md`, tests for any string changes | `pytest -q tests/test_anchor.py` (and any other touched tests) green; `python scripts/check_docs_sync.py` exits 0 | mid |

## Risks

- **Family-wide rename draft double-moves review** → step 6 is required
  before that draft is promoted; this plan still ships alone.
- **Alias stub is read and improvised** → stub is an imperative to open
  `anchor-review` in full.
- **`/review` vs harness `code-review`** → keep the short alias but lead
  descriptions with “Anchor plan sign-off,” not generic “review.”
- **Post-merge build is long or destructive** → range filter + confirm
  table + `--no-build`; never run `/deploy` from this path.
- **Red build after merge looks like a failed review** → footer separates
  `merge: ok` from `builds: red`; plan stays in `completed/`.
- **Mass-sub of `/review`** → banded file lists; `review-needed/` stays.
- **Docs URL break** → `slug:` or redirect (step 5).
- **Weights / operators still type `/review`** → alias stub exists so both
  names work until the family-wide plan lands.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision (drop `/review` alias; add a Python helper; also
  hook `/work` scoped merge) → human
- Step overqualified → downgrade

## Done when

- Canonical skill files are `/anchor-review` on Claude and Grok; Grok
  `name:` matches the directory.
- `/review` is an alias stub **or** was omitted because of a documented
  harness collision.
- `anchor --upgrade` migrates old review dests without deleting local edits.
- After Approve/Promote **merge success**, the skill attempts relevant
  in-tree test/build commands (or prints “none” / “skipped via `--no-build`”);
  a red build does not revert or un-archive.
- `--no-launch` still only skips pre-survey servers.
- Live skills/platforms/docs use `/anchor-review` as the command name;
  `review-needed/` and `templates/review.md` unchanged.
- Prefix-rename draft no longer claims the review `git mv`.
- Tests + docs sync green; CHANGELOG records the shipped rename + post-merge
  attempt (not this plan file).

## Deferred / concerns

- Applying the same post-merge attempt to `/work`’s scoped-merge path
  (operator already watched the work; still useful on `dev`).
- Family-wide `anchor-*` rename remains a separate draft.
- Whether alias stubs should be scaffolded into every project (context
  cost) is the prefix-rename draft’s call; this plan scaffolds the
  `/review` stub to match today’s “every command is present” layout.
