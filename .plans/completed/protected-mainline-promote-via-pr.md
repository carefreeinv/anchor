# Plan: Respect a protected mainline: recover main, promote through pull requests

- **Priority:** P1
- **Value:** high
- **Slug:** protected-mainline-promote-via-pr
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `cli-git-operation-policy` (features/, P1). That plan builds the
  general git-operation policy file and guarded git helper. This plan ships only
  the `protected branches` part, using that plan's proposed file and key
  (`branches.protected`), so that plan extends it rather than replacing it. If
  that plan lands first, use its loader instead of writing one.

## Goal

GitHub now protects this repository's `main`, so Anchor's local promotions
(dev → main) can no longer be pushed. Recover the branches without losing work,
then make Anchor treat a protected mainline as "promote through a pull request",
never a local merge.

1. **Recover:** dev holds everything on local main, local main matches
   `origin/main` again, and nothing is lost.
2. **Detect and configure:** Anchor knows a branch is protected from project
   config, and from the host when `gh` can tell it.
3. **Enforce:** `/review --promote`, `anchor review --promote`,
   `anchor watch --promote`, `/release` and `/push` never merge into, commit on,
   tag or push to a protected branch. They push the integration branch and
   offer the pull request instead.
4. **Review:** the work is reviewed with a fresh critic and `/review`, and the
   recovered `dev` reaches `main` through a pull request.

## Context read (2026-12-08)

- **Remote `main` ruleset** (id 28545173, `~DEFAULT_BRANCH`, active, no bypass
  actors, `current_user_can_bypass: never`): `deletion`, `non_fast_forward`,
  `creation`, `update`, `required_linear_history`, `pull_request`
  (0 approvals), `required_status_checks` (strict, no named checks),
  `code_scanning` (CodeQL, errors / high or higher), `code_quality`, and
  `copilot_code_review` on push. Classic branch protection is not set
  (`branches/main/protection` returns 404); `branches/main` reports
  `protected: true`. Read with `gh api repos/carefreeinv/anchor/rules/branches/main`.
- **Remote branches:** only `main`, at `793b5f7` (v0.5.0). No remote `dev`.
- **Local:** `main` is 145 commits ahead of `origin/main`. `dev` is ahead too and
  contains `793b5f7`. Code is identical: `git diff dev main -- . ':!.plans'` is
  empty. `main` differs only in `.plans/` (28 files), from the lane-move commits
  and the 3 `Merge dev into main` commits (640a008, 51f32fb, ddbe08b). `dev`
  has 13 merge commits since `793b5f7`. Tag `v0.6.0` is local, on dev's
  `1e783df`.
- **Pushing:** `origin` uses SSH, and SSH auth currently fails. `gh` is logged
  in (HTTPS API works).
- **Code:** `scripts/anchor_ops.py`:
  - `ff_mainline` fast-forwards with `merge --ff-only` or `update-ref`.
  - Callers: `op_review_promote`, `_watch_promote`.
  - `_promote_hint` uses `pending_merges.promotion_ahead`.
  - `WATCH_MAINLINE` is a hard-coded set.
  - Release pushes with `push --atomic origin <base> <tag>`, at about lines
    3660 and 4104.
- **Hard-coded protection elsewhere:** `scripts/commit_prep.py` has
  `PROTECTED_BRANCHES` (main, master, dev, develop). This plan does not merge
  these lists; that is `cli-git-operation-policy`'s job.
- **Skills:** promotion is in `.claude/commands/review.md` (Promotion review),
  `release.md` and `push.md`, with Grok mirrors under `.grok/skills/` and docs
  mirrors under `docs/docs/skills/`. The lane-move light path commits on
  "whichever branch the lane move exists on", which in this checkout has been
  `main`.

## Open decisions (operator, before Step 1)

1. **Merge method for the dev → main pull request.** `required_linear_history`
   rules out merge commits, and dev has 13 of them, so a rebase merge is
   impractical. Proposed: squash. As a result, the squashed commit on `main` is
   not a dev commit, so dev and main share no history after it.
2. **Tags.** Today's tags point at dev commits (`v0.5.0` = `793b5f7`; local
   `v0.6.0` = `1e783df`). After a squash merge, `1e783df` is not on main.
   Proposed: keep tagging the release commit on dev, as today, and record the
   main commit in the release notes. Alternative: tag main's squash commit
   after the PR merges.
3. **Where `.plans/` commits live.** Lane moves committed on local `main` can
   never be pushed now. Proposed: the main checkout follows `dev`, and lane
   moves are committed on `dev`, so plans reach `main` with the next pull
   request.
4. **After a squash merge, should dev be reset to main?** Not by default:
   Anchor never resets shared branches. Proposed: leave dev as is. A later pull
   request still diffs correctly because GitHub compares trees.

**Decided (operator, 2026-12-08):** 1 squash; 2 tag the release commit on dev;
3 lane moves commit on dev; 4 leave dev as is after a squash.

## Constraints

- **Lose nothing:** before local `main` moves, create a backup ref
  `backup/main-local-2026-12-08` at the current `main` (ddbe08b). Never delete a
  branch or tag. Never force-push. The recovery uses no `reset --hard` except
  the single main reset in Step 2, which the operator confirms.
- **Operator consent:** every remote write (push, pull-request creation) and
  the main reset run only after the operator confirms that exact command in
  the session. Unattended runs (`work_once`, watchers) never do Steps 1–3.
- **Gate:** the dev merge in Step 1 is a gated merge commit: `--no-ff --no-commit`, then
  the full gate, commit only when green.
- **Detection is advisory:** when `gh` is missing, not logged in, or offline,
  use the configured list plus the defaults (`main`, `master`) and say that host
  rules were not checked. Never treat "could not check" as "not protected".
- **One answer:** one function answers "is this branch protected?" and every
  promotion, release and push path calls it. No new per-caller lists.
- **Never** call the hosting API to change protection or rulesets.
- **Pull requests:** Anchor opens one only with `gh pr create` after operator
  confirmation. Without `gh`, it prints the URL or command and stops.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Recovery 1: bring dev up to date with main. In the dev worktree, run a gated `git merge --no-ff --no-commit main` (only `.plans/` changes are expected), run the full gate, and commit if it is green | `.plans/` (via merge), dev branch | `git rev-list --count dev..main` prints `0` and `git diff --stat dev main -- . ':!.plans'` is empty | operator-confirmed |
| 2 | Recovery 2: restore main. Fix fetching first (SSH auth, or `gh auth setup-git` with an HTTPS fetch URL), then `git fetch origin`, create `backup/main-local-2026-12-08` at the current main, and with main checked out and clean run `git reset --hard origin/main` (operator confirms that command) | main branch | `git rev-parse main` equals `gh api repos/carefreeinv/anchor/branches/main --jq .commit.sha`, and `git rev-list --count dev..backup/main-local-2026-12-08` prints `0` | operator-confirmed |
| 3 | Recovery 3: push `dev` (not protected; the ruleset targets only the default branch) and, after confirmation, open the dev → main pull request with `gh pr create --base main --head dev`, using the merge method from decision 1; record the PR URL here | remote | `gh pr view --json state,baseRefName,headRefName` shows an open PR from dev into main | operator-confirmed |
| 4 | Protection lookup: `scripts/branch_protection.py` (new) with `protected_branches(root)` (config `branches.protected`, default `[main, master]`) and `is_protected(root, branch)`. Host rules come from `gh api repos/{owner}/{repo}/rules/branches/{branch}` (any of `update`, `non_fast_forward`, `pull_request`, `required_linear_history`) or `branches/{branch}`'s `.protected`, cached per run, returning `(protected, source)` where source is config, host or default | `scripts/branch_protection.py`, `ANCHOR.yml` handling per `cli-git-operation-policy` | `python3 -m pytest -q tests/test_branch_protection.py` | reasoner |
| 5 | Enforce in the CLI: `ff_mainline` callers (`op_review_promote`, `_watch_promote`) refuse a protected mainline, push the integration branch (confirmed on a terminal, skipped with a note when unattended), and report the pull-request command; the release ship path never pushes a protected base and pushes the tag plus the integration branch instead; replace `WATCH_MAINLINE` checks that decide promotion with `is_protected` | `scripts/anchor_ops.py` | `python3 -m pytest -q tests/test_anchor_ops.py -k "promote or release or watch"` | reasoner |
| 6 | Tests with a bare remote and a stubbed `gh`: a protected main is never moved locally, nothing is pushed to it, and the PR command is reported; without a `gh` result, the configured list applies and the note says host rules were not checked; an unprotected main promotes as today | `tests/test_branch_protection.py`, `tests/test_anchor_ops.py` | `python3 -m pytest -q tests` | mid |
| 7 | Skills: `/review` promotion, `/release` and `/push` check protection first; on a protected mainline they offer "push dev and open a pull request" and never merge locally; lane moves commit on the integration branch (decision 3). Claude, Grok and docs mirrors, plus `CLAUDE.md` standing rules where they name main promotion | `.claude/commands/review.md`, `.claude/commands/release.md`, `.claude/commands/push.md`, `.grok/skills/{review,release,push}/SKILL.md`, `docs/docs/skills/`, `CLAUDE.md`, `platforms/claude-code/CLAUDE.md` | `python3 scripts/check_docs_sync.py` and the harness-budget check | mid |
| 8 | Docs and CHANGELOG: protected branches, how they are detected, the config key, and the pull-request route | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | full gate green | small |
| 9 | Review: a fresh-context critic on the feature branch against this plan, then `/review` sign-off; land through the PR from Step 3 (or a new one) under the ruleset | none (review) | critic verdict recorded in `## Review notes`; PR merged on GitHub | operator |

## Done when

- Local `main` equals `origin/main`, `backup/main-local-2026-12-08` exists, and
  `git rev-list --count dev..backup/main-local-2026-12-08` is `0`.
- `dev` is on `origin` and a dev → main pull request exists.
- With `main` protected (by config or the host), `anchor review --promote`,
  `anchor watch --promote` and the release path leave local and remote `main`
  unchanged and print the pull-request route. Tests prove it with a bare remote.
- Without `gh`, the configured list still applies and the result says host
  rules were not checked.
- The `/review`, `/release` and `/push` skills never describe a local merge into
  a protected branch.
- `python3 -m pytest -q tests`, `python3 scripts/check_docs_sync.py` and the
  docs build pass.

## Risks

- **CodeQL / code-quality rules** may block the PR merge if no CodeQL workflow
  produces results. That is a repository setting, not Anchor code. Report it;
  don't work around it.
- **Squash history:** after the squash merge, `dev..main` is never 0 again by
  ancestry. Promotion checks must compare trees, or treat "main has a squash of
  dev" as up to date, so `/review` doesn't keep offering an empty promotion.
  Step 5 needs a test for this.
- **Breaking change:** users whose `main` is not protected must see no change.
  The defaults only *mark* main and master as protected for the PR route when
  config or host rules say so. Step 4 settles whether default-protected means
  refuse or PR route, and states the decision in the CHANGELOG.

## Escalation triggers

- SSH and HTTPS fetching both fail (Step 2 cannot verify the remote SHA).
- The Step 1 gate is red on the merged tree.
- The PR cannot be opened or merged because of the CodeQL or Copilot rules.

## Likely touch points

- `scripts/anchor_ops.py`: `ff_mainline`, `op_review_promote`, `_watch_promote`, `_promote_hint`, `WATCH_MAINLINE`, `op_release_ship`, `watch_release_recover`
- `scripts/pending_merges.py`: `promotion_ahead`
- `scripts/commit_prep.py`: `PROTECTED_BRANCHES` (read only here)
- `.claude/commands/review.md`, `release.md`, `push.md`; `.grok/skills/review|release|push/SKILL.md`; `docs/docs/skills/`
- `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md`, `CLAUDE.md`

## Progress

- [x] Step 1: merge main into dev (gated) — f84804b, gate green
- [x] Step 2: back up and restore local main to origin/main — backup at e1c62b2; fetch via HTTPS + gh credential helper
- [x] Step 3: push dev, open the dev → main PR — https://github.com/carefreeinv/anchor/pull/27 (squash)
- [x] Step 4: protection lookup (config + host) — 97eb461
- [x] Step 5: enforce in promote, watch and release
- [x] Step 6: tests with a bare remote and stubbed gh (21 tests)
- [x] Step 7: skills and CLAUDE.md
- [x] Step 8: docs and CHANGELOG — gate green (2173 passed)
- [ ] Step 9: critic + /review, land through a PR
- [x] Rework after Needs Work (2026-12-09): R1–R3 fixed on feature/protected-mainline-promote-via-pr @ d7c6eaa (dev merged in at 2a7e30a), gate green (2187 passed). R2 decision: a release never commits, tags or pushes a protected base — `anchor release` refuses it and `watch --release` skips it (`base-protected`); release from dev. A tag-only release on a protected base counts as published and recovery pushes only the tag. Bare-remote tests assert origin and local main unchanged. R8 (CHANGELOG wording) done; R4–R7, R9, R10 still deferred.
- [x] Rework #2 after Needs Work (2026-12-09): F1–F5 fixed on feature/protected-mainline-promote-via-pr @ 4662744, gate green (2194 passed). `--base HEAD` / `refs/heads/<name>` resolve to the branch before the protection check; a protected checked-out branch is refused (release + watch); watch reports the ANCHOR.yml error and the refusal note; dry-run names the refusal; recovery-pushes-tag-only is tested. 7 new tests fail without the fix (the recovery test covers existing code). Releasing from an unprotected non-base checked-out branch is unchanged (out of this plan's scope).
- [x] Rework #3 after Needs Work (2026-12-09): G1–G3 fixed on feature/protected-mainline-promote-via-pr @ a5e9234, gate green (2197 passed). Every base (override or default) is resolved with `git rev-parse --symbolic-full-name`, so `HEAD`, `heads/<name>`, `refs/heads/<name>` and the no-dev/main fallback name the real branch; a base naming no local branch pushes only the tag. 4 tests fail without the fix.
- [ ] Done when holds

## Change map

```yaml
version: 1
changes:
  - id: C1
    path: scripts/branch_protection.py
    action: add
    why: "one lookup for protected branches: config, host rules via gh, defaults"
    steps: [4]
  - id: C2
    path: scripts/anchor_ops.py
    symbol: op_review_promote
    action: modify
    why: "protected mainline: push integration and report the PR route instead of ff"
    steps: [5]
  - id: C3
    path: scripts/anchor_ops.py
    symbol: _watch_promote
    action: modify
    why: "watcher never moves a protected mainline"
    steps: [5]
  - id: C4
    path: scripts/anchor_ops.py
    symbol: op_release_ship
    action: modify
    why: "never push a protected release base; push tag and integration branch"
    steps: [5]
  - id: C5
    path: tests/test_branch_protection.py
    action: add
    why: "config, host and default sources; offline fallback"
    steps: [6]
  - id: C6
    path: tests/test_anchor_ops.py
    action: modify
    why: "bare-remote tests for protected promote, watch and release"
    steps: [6]
  - id: C7
    path: .claude/commands/review.md
    action: modify
    why: "promotion on a protected mainline is a PR, never a local merge"
    steps: [7]
  - id: C8
    path: .claude/commands/release.md
    action: modify
    why: "release never pushes a protected base"
    steps: [7]
  - id: C9
    path: .claude/commands/push.md
    action: modify
    why: "refuse pushing a protected branch; offer the PR route"
    steps: [7]
  - id: C10
    path: CLAUDE.md
    action: modify
    why: "standing rules: lane moves on integration; main only via PR when protected"
    steps: [7]
  - id: C11
    path: anchor/cli.md
    action: modify
    why: "document protected-branch detection and the PR route"
    steps: [8]
  - id: C12
    path: CHANGELOG.md
    action: modify
    why: "Changed entry for protected mainline handling"
    steps: [8]
```

## Handoff
handed to /review 2026-12-08; again after R1–R3 rework 2026-12-09; again after F1–F5 rework 2026-12-09; again after G1–G3 rework 2026-12-09

## Review notes (/review Needs Work, 2026-12-09)
Critic REVISE on feature/protected-mainline-promote-via-pr @ 97eb461. Fix R1–R3 together, then re-run the full gate:
- **R1 (high)** `op_release_ship` (`scripts/anchor_ops.py`, ~4160–4185) still runs `_commit_release` and `git tag` on a
  protected base (`--yes`; base falls back to `main` without dev, or `--base main`). Check protection *before*
  `_commit_release`; refuse with a CliError naming "release from the integration branch (tag on dev)". Update the
  `/release` skill (Claude + Grok + docs) to say it never commits or tags on a protected base.
- **R2 (medium)** No bare-remote test of the release path (Done when). Add CLI tests with a bare remote for
  `release --push` and `watch --release --push` asserting remote and local `main` unchanged. Decide and state: push
  tag only, or tag + integration branch (Step 5 said both). Fix the note "land {base} through a pull request" when
  base is the mainline itself.
- **R3 (medium)** `_unpushed_release` (~3703) hints `git push --atomic origin <tag>^{commit}:refs/heads/<base> <tag>`
  for a protected base, and after a tag-only release reports "not pushed" every tick (released commit on no remote
  head). When base is protected, treat "tag on origin" as published and drop the `refs/heads/<base>` hint.
- Deferred (or to `cli-git-operation-policy`): R4 SSH host aliases / `www.github.com` / GHE origins read as non-GitHub
  (consider `gh repo view --json nameWithOwner`); R5 don't cache a failed (`None`) host lookup for the watcher's
  lifetime (or add a TTL); R6 `_promote_hint` from `review.list` can wait up to 2×20 s on gh (config first, shorter
  timeout); R7 check `is_protected(integ)` before pushing integration in `_promote_via_pull_request`; R8 CHANGELOG: say
  plainly that GitHub-origin repos without `gh` now get the PR route; R9 `--no-host` sets `host_checked=True` (should
  be False); R10 YAML reader matches nested `protected:` keys.
- Merging into dev will conflict-check against the empty-folder merge (CHANGELOG, `anchor/cli.md`,
  `docs/docs/tooling/plan-verbs.md`, `scripts/anchor.py`).

## Review notes (/review Needs Work #2, 2026-12-09)
Critic REVISE on feature/protected-mainline-promote-via-pr @ d7c6eaa. R2, R3 and R8 hold; R1 is incomplete. Fix F1–F2 (high) with tests, then F3–F5:
- **F1 (high)** The protection check uses the raw `--base` string: `anchor release --yes --push --base HEAD` (or
  `--base refs/heads/main`) on a protected `main` commits, tags and pushes main to origin. Resolve the base to a
  short branch name first (`HEAD` → `git symbolic-ref --short HEAD`, strip `refs/heads/`) in `_release_base`
  (`scripts/anchor_ops.py` ~3575), then check protection (~4170). Test both spellings with a bare remote.
- **F2 (high)** `_commit_release` commits on the checked-out branch, not the base. With dev == main and protected
  `main` checked out, the default base `dev` passes the check and local `main` gets the Release commit + tag (push then
  aborts). `watch_release_idle_reason` (~3630) has the same hole. Refuse when the checked-out branch is protected or is
  not the base, in both `op_release_ship` and the idle reason; a test for each.
- **F3 (medium)** No test for `watch_release_recover` on a protected base (~3785): assert origin main unchanged and
  only the tag pushed.
- **F4 (low)** `watch --release` `{"skipped": "protection-config"}` drops the ConfigError text (~3637); include
  `error` as `_watch_promote` does.
- **F5 (low)** `release --dry-run` on a protected base says "would suggest vX on main"; add the refusal as a note.
- Critic repro scripts (scratch, may be gone): /tmp/claude-1000/s/735056764492/scratchpad/crit/test_bypass.py,
  test_same.py (`PYTHONPATH=tests:scripts python3 -m pytest -s <file>` from the worktree).
- R4–R7, R9, R10 stay deferred.

## Review notes (/review Needs Work #3, 2026-12-09)
Critic REVISE on feature/protected-mainline-promote-via-pr @ 4662744. F2–F5 confirmed fixed and docs match; F1 is
only fixed for `HEAD` and `refs/heads/<name>`. One fix covers all three: resolve every release base, override or
default, with `git rev-parse --symbolic-full-name <ref>`, and use the short name only when it starts with
`refs/heads/`. Otherwise, push only the tag, or refuse.
- **G1 (high)** `watch_release_recover` pushes a protected branch through the `"HEAD"` fallback. `_release_base(root, None)`
  returns the literal `"HEAD"` when no dev/develop/main/master exists. Recovery (~3801, 3828) calls
  `_release_push_refs(root, "HEAD", tag)`, where `is_protected("HEAD")` is False, and then runs `git push --atomic origin HEAD <tag>`.
  Repro: rename main to `trunk`, set `protected: [trunk]`, push, then add an empty commit `Release v0.1.1` and tag it.
  `watch_release_recover(repo, True)` reports pushed `['HEAD','v0.1.1']` and origin trunk moves. Resolve the default
  through the same helper (or inside `_release_push_refs`), and add a test.
- **G2 (medium)** `--base heads/main` (any spelling other than `refs/heads/`) gets past `_branch_name` (~3600). With dev
  checked out and a tag at protected main's tip, `release --push --base heads/main --tag v0.1.1` pushes main. Add a test.
- **G3 (low)** An unprotected `"HEAD"` fallback reports and pushes the literal refspec `HEAD`, not the branch name.
  The G1 fix resolves this too.
- Critic repros (scratch, may be gone): /tmp/claude-1000/s/735056764492/scratchpad/crit2/test_bypass2.py.
- R4–R7, R9 and R10 stay deferred.

## Archive note (/review Approve, 2026-12-09)
Critic ACCEPT @ a5e9234; merged to dev. Deferred to a follow-up: (low) `_release_push_refs` pushes the bare branch name,
so a deliberate `remote.origin.push` mapping dev → main could move main (push an explicit `refs/heads/<b>:refs/heads/<b>`);
(nit) `--yes` with a non-branch base (`main~0`, `origin/main`) leaves a local Release commit + tag before the push refuses;
R4–R7, R9, R10 from the first review.
