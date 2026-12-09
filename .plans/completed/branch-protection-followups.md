# Plan: Branch-protection follow-ups (release push, GitHub detection, lookup edge cases)

- **Priority:** P3
- **Slug:** branch-protection-followups
- **Preferred models:** mid, reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** protected-mainline-promote-via-pr

## Likely touch points
- `scripts/anchor_ops.py: _release_push_refs()` — push explicit `refs/heads/<b>:refs/heads/<b>`
- `scripts/anchor_ops.py: op_release_ship()` — refuse `--yes` before `_commit_release` when the base names no local branch
- `scripts/anchor_ops.py: _promote_hint()` — bounded gh wait on the `review.list` path
- `scripts/anchor_ops.py: _promote_via_pull_request()` — check the integration branch's protection before pushing it
- `scripts/branch_protection.py: github_repo(), _GITHUB_URL` — recognise `www.github.com`, SSH host aliases and GitHub Enterprise origins
- `scripts/branch_protection.py: host_protected(), _gh_json(), _HOST_CACHE` — don't cache a failed lookup; timeout parameter
- `scripts/branch_protection.py: is_protected()` — `host_checked` is False when the host was skipped
- `scripts/branch_protection.py: configured_protected()` — match only `branches.protected`, not nested keys
- `tests/test_branch_protection.py` — one test per item, with a bare remote and a stubbed `gh` (`_stub_gh`)
- `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md` (mirror), `CHANGELOG.md`

## Progress
- [x] Step 1: release push uses explicit branch refspecs
- [x] Step 2: `release --yes` refuses a base that names no local branch, before writing
- [x] Step 3: `--no-host` reports `host_checked=False`
- [x] Step 4: config reader matches only `branches.protected`
- [x] Step 5: failed host lookups are not cached for the process lifetime
- [x] Step 6: `review.list` waits at most a few seconds on `gh`
- [x] Step 7: GitHub origins behind SSH aliases, `www.github.com` and GHE are recognised
- [x] Step 8: promote checks the integration branch before pushing it
- [x] Step 9: docs + CHANGELOG, full gate
- [x] Done when holds
Committed on feature/branch-protection-followups at a5936cb (gate green: 2213 passed); 15 new tests, 13 fail without the fix.

## Goal
Close the leftovers from the protected-mainline review: no git config or ref spelling can make a release push
a protected branch, the protection lookup stops misreading some GitHub origins and edge-case configs, and
`review --list` can't stall on `gh`.

## Context read
- `scripts/branch_protection.py` (whole module: `_GITHUB_URL`, `configured_protected`, `github_repo`, `_gh_json`,
  `host_protected`, `_HOST_CACHE`, `is_protected`, `Protection`, `main`)
- `scripts/anchor_ops.py`: `_promote_hint`, `_mainline_guard`, `_promote_via_pull_request`, `_branch_name`,
  `_is_local_branch`, `_release_push_refs`, `watch_release_recover`, `op_release_ship`, `_commit_release`
- `tests/test_branch_protection.py` (helpers `_stub_gh`, `_github_origin`, `_bare`, `_remote_sha`,
  `_protected_release_repo`, `_protected_trunk_repo`)
- `.plans/completed/protected-mainline-promote-via-pr.md`: Review notes R4–R10, the archive note (critic
  finding "low: remote.origin.push mapping", "nit: --yes with a non-branch base")
- `.plans/features/cli-git-operation-policy.md` (Goal only): a broader per-project git-operation policy file.
  Soft overlap on `branch_protection.py`; not a dependency. If it lands first, rebase Step 4 onto its config reader.

## Where each item came from
| Item | Source | Severity |
|------|--------|----------|
| Step 1 | critic, rework #3 — `remote.origin.push` maps `dev` → `main`; `git push origin dev` follows it and moves `main` | low |
| Step 2 | critic, rework #3 — `--yes --base main~0` (or `origin/main`) writes a Release commit + tag on `dev` before the push refuses | nit |
| Step 3 | R9 — `is_protected(..., host=False)` returns `host_checked=True` | low |
| Step 4 | R10 — a `protected:` key nested under another `branches:` child is read as the list | low |
| Step 5 | R5 — a `None` (gh failed) answer is cached in `_HOST_CACHE` for a long-running watcher's lifetime | medium |
| Step 6 | R6 — `_promote_hint` on `review.list` can wait 2 × 20 s on `gh` | medium |
| Step 7 | R4 — SSH host aliases (`git@gh-work:o/r`), `www.github.com`, GHE hosts read as "no GitHub origin", so `main` is unprotected unless configured | medium |
| Step 8 | R7 — `_promote_via_pull_request` pushes the integration branch without checking whether it is protected | low |

## Constraints
- Python 3.10+; no new dependencies.
- Behaviour for projects with no GitHub origin and no `ANCHOR.yml` entry stays exactly as today.
- Never force-push; never push a protected branch; never move `main` locally on a protected mainline.
- Tests use a local bare remote and the stubbed `gh` (`_stub_gh`); no network.
- One whole-tree gate (ruff + full pytest + docs sync/build) covers all steps, so this stays one plan.

## Conventions
Python, plain functions + small dataclasses (as `branch_protection.Protection`); subprocess via the existing
`_git_c` / `_gh_json` helpers. SOLID; no inheritance.

## Decisions (operator confirmed all four defaults at `/work`, 2026-12-09)
1. **Step 2:** `release --yes` refuses when the base names no local branch (tag, SHA, `origin/main`, detached `HEAD`),
   before any commit. Detached-HEAD releases, which today commit on no branch and push only the tag, become refused.
   *Alternative:* allow detached `HEAD` only.
2. **Step 5:** don't cache a `None` answer at all (each call retries `gh`), rather than adding a TTL. Simpler;
   watchers already tick on minutes.
3. **Step 6:** the `review.list` path passes a 5 s timeout; promote/release keep 20 s.
4. **Step 7:** when the URL regex fails and `gh` is on PATH, ask `gh repo view --json nameWithOwner,url`
   (cached per root, 5 s timeout) and pass the host to `gh api --hostname` for GHE. Without `gh`, add only
   `www.github.com` to the regex.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | `_release_push_refs` returns `refs/heads/<b>:refs/heads/<b>` for the branch (tag unchanged); callers/notes keep the short name. Test: `git config remote.origin.push refs/heads/dev:refs/heads/main`, `release --yes --push` from dev leaves origin `main` unchanged | `scripts/anchor_ops.py`, `tests/test_branch_protection.py` | `pytest tests/test_branch_protection.py -k refspec` | mid |
| 2 | `op_release_ship`: with `--yes`, refuse (EXIT_ERROR, nothing written) when `_is_local_branch(base)` is false. Tests: `--base main~0` and `--base origin/main` from dev leave no Release commit and no new tag | `scripts/anchor_ops.py`, `tests/test_branch_protection.py` | `pytest tests/test_branch_protection.py -k non_branch` | mid |
| 3 | `is_protected(..., host=False)` → `host_checked=False`; `.note` still reads sensibly | `scripts/branch_protection.py`, tests | `pytest tests/test_branch_protection.py -k no_host` | mid |
| 4 | `configured_protected` matches `protected:` only at the first child indent of top-level `branches:`; deeper keys ignored. Tests for a nested `protected:` and the existing flow/block cases | `scripts/branch_protection.py`, tests | `pytest tests/test_branch_protection.py -k configured` | mid |
| 5 | `host_protected` caches only `True`/`False`. Test: stub `gh` failing then succeeding → second call reads the host | `scripts/branch_protection.py`, tests | `pytest tests/test_branch_protection.py -k cache` | mid |
| 6 | `_gh_json` / `host_protected` / `is_protected` take a `timeout`; `_promote_hint` passes 5 s. Test with a `gh` stub that sleeps: `review --list` returns well under 20 s | `scripts/branch_protection.py`, `scripts/anchor_ops.py`, tests | `pytest tests/test_branch_protection.py -k timeout` | mid |
| 7 | `github_repo` accepts `www.github.com`; on a regex miss with `gh` available, falls back to `gh repo view` (cached, 5 s) and records the host; `host_protected` passes `--hostname` for non-github.com hosts. Tests: SSH alias + GHE URL with stubbed `gh` | `scripts/branch_protection.py`, tests | `pytest tests/test_branch_protection.py -k github_repo` | reasoner |
| 8 | `_promote_via_pull_request` checks `is_protected(integ)` first; if protected, pushes nothing and reports the PR command with a note. Test with config protecting `dev` and `main` | `scripts/anchor_ops.py`, tests | `pytest tests/test_branch_protection.py -k promote` | mid |
| 9 | Update the Protected branches paragraph in `anchor/cli.md` (+ mirror `docs/docs/tooling/plan-verbs.md`, re-stamp) and a CHANGELOG `Fixed` entry for shipped behaviour only; run the full gate | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | full gate (`ruff`, `pytest`, `check_docs_sync.py`, docs build) green | mid |

## Risks
- Step 2 changes behaviour for anyone releasing from a detached HEAD → decision 1; say so in CHANGELOG.
- Step 7's `gh repo view` adds a call for non-GitHub origins → cache per root, 5 s timeout, skip when `gh` is absent.
- Step 1's explicit refspec changes `pushed` output → keep reporting short names; check existing release tests.
- `cli-git-operation-policy` may replace the config reader → keep Step 4 small and local.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- GHE `gh api --hostname` behaviour can't be stubbed faithfully → park Step 7 as its own plan, finish the rest
- Step looks overqualified for its assigned tier → downgrade to a smaller model

## Done when
- With `remote.origin.push` mapping `dev` → `main`, `anchor release --yes --push` from `dev` leaves origin `main` unchanged.
- `anchor release --yes --base main~0` (and `--base origin/main`) exits non-zero with no Release commit and no new tag.
- `python scripts/branch_protection.py main --no-host --json` reports `"host_checked": false`.
- A `protected:` key nested below a `branches:` child is ignored by `configured_protected`.
- A failed `gh` lookup followed by a working one is read correctly within the same process.
- An empty-queue `anchor review` (the promote hint; `review --list` never calls `gh`) with a `gh` that hangs returns in under 10 s.
- `github_repo` returns `(owner, repo)` for `https://www.github.com/o/r.git`, and, with a stubbed `gh`, for an SSH host alias and a GHE URL.
- `review --promote` with `dev` protected pushes nothing and prints the pull-request command.
- New tests in `tests/test_branch_protection.py` cover each line above; full gate green.

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: scripts/anchor_ops.py
    symbol: _release_push_refs
    action: modify
    why: "push explicit refs/heads/<b>:refs/heads/<b> so remote.origin.push cannot redirect a release"
    steps: [1]
  - id: C2
    path: scripts/anchor_ops.py
    symbol: op_release_ship
    action: modify
    why: "refuse --yes before writing when the base names no local branch"
    steps: [2]
  - id: C3
    path: scripts/branch_protection.py
    symbol: is_protected
    action: modify
    why: "host_checked is False when the host lookup was skipped; accept a timeout"
    steps: [3, 6]
  - id: C4
    path: scripts/branch_protection.py
    symbol: configured_protected
    action: modify
    why: "match protected: only directly under top-level branches:"
    steps: [4]
  - id: C5
    path: scripts/branch_protection.py
    symbol: host_protected
    action: modify
    why: "cache only definite answers; pass timeout and hostname through"
    steps: [5, 6, 7]
  - id: C6
    path: scripts/branch_protection.py
    symbol: _gh_json
    action: modify
    why: "take a timeout and an optional hostname"
    steps: [6, 7]
  - id: C7
    path: scripts/anchor_ops.py
    symbol: _promote_hint
    action: modify
    why: "short gh timeout on the review.list path"
    steps: [6]
  - id: C8
    path: scripts/branch_protection.py
    symbol: github_repo
    action: modify
    why: "recognise www.github.com, SSH aliases and GHE via a cached gh repo view fallback"
    steps: [7]
  - id: C9
    path: scripts/anchor_ops.py
    symbol: _promote_via_pull_request
    action: modify
    why: "never push a protected integration branch; report the PR command instead"
    steps: [8]
  - id: C10
    path: tests/test_branch_protection.py
    action: modify
    why: "one test per Done-when line, bare remote + stubbed gh"
    steps: [1, 2, 3, 4, 5, 6, 7, 8]
  - id: C11
    path: anchor/cli.md
    action: modify
    why: "Protected branches paragraph describes the shipped behaviour"
    steps: [9]
  - id: C12
    path: docs/docs/tooling/plan-verbs.md
    action: modify
    why: "mirror of anchor/cli.md; re-stamp"
    steps: [9]
  - id: C13
    path: CHANGELOG.md
    action: modify
    why: "Fixed entry for the shipped changes"
    steps: [9]
```

## Handoff
handed to /review 2026-12-09

## Review notes
/review 2026-12-09 — Needs Work (critic REVISE on a5936cb; every Done-when line otherwise met, 13 new tests fail on dev).
- **M1 (must fix):** `branch_protection.host_protected` — when `rules/branches/<b>` returns no blocking rule and `branches/<b>` then fails, times out or lacks `"protected"`, it returns a cached `False` (`source="host"`). Return `None` (not cached) instead so `main`/`master` fall back to the protected default. Add a test: rules → `[]`, branches hangs/fails → `main` is `source="default"`, protected, and a later working lookup is read.
- **m1:** `_promote_hint` uses the 5 s timeout on promote paths too (`op_review_promote`, `_watch_promote`); Decision 3 keeps 20 s there. Pass the 5 s timeout from the `review.list` path only.
- **m2:** the `gh repo view` fallback uses the caller's timeout (20 s on promote/release; Decision 4 says 5 s), and with no argument it picks gh's preferred remote (`upstream` > `github` > `origin`). Cap it at 5 s, and check the `nameWithOwner` it returns against the origin URL's path (or document the limit).
- **m3:** `_HOSTED_URL` needs `user@` for scp-like URLs, so `gh-work:acme/app.git` (user from `~/.ssh/config`) never reaches the fallback. Accept a user-less `host:owner/repo` form (not a local path), or narrow the docs.
- **Nits:** Done-when line 6 should name the bare empty-queue `anchor review`, not `review --list`; CHANGELOG `--no-host` sentence (true on any project) and the "five gaps" count; test_watch_release_skips_a_detached_head deletes `main` twice; `_explicit_refspecs` decides tag vs branch by name only.

Round 2 (/work 2026-12-09): M1, m1, m2, m3 and the nits fixed at d2e2c19 on the feature branch (gate green: 2228 passed); 15 more tests, 9 fail on a5936cb (the rest are guards).

## Handoff
handed to /review 2026-12-09 (round 2)

/review 2026-12-09 round 2 — Approve (critic ACCEPT); merged to dev at 1bb3ce9. Follow-up left open: `_HOSTED_URL` host class lacks `_` (SSH aliases like `github_work` read as non-GitHub, as on dev before); `file://localhost/...` costs one gh call; comma splice in the Protected branches paragraph.
