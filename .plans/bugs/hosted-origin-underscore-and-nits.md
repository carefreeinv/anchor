# Plan: Hosted-origin detection — underscore SSH aliases, file:// origins, docs comma splice

- **Priority:** P3
- **Slug:** hosted-origin-underscore-and-nits
- **Preferred models:** small, mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Likely touch points
- `scripts/branch_protection.py: _HOSTED_URL` — allow `_` in the scp-like host; never match a `file:` URL
- `tests/test_branch_protection.py: test_which_origins_are_worth_asking_gh` — parametrize cases for both
- `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md` (mirror) — split the comma-spliced release-base sentence
- `CHANGELOG.md` — one `Fixed` line

## Progress
- [ ] Step 1: `_HOSTED_URL` accepts `_` in an scp-like host
- [ ] Step 2: `_HOSTED_URL` never matches a `file:` URL
- [ ] Step 3: split the comma splice in the Protected branches paragraph (+ mirror, re-stamp)
- [ ] Step 4: CHANGELOG entry, full gate
- [ ] Done when holds

## Goal
An SSH-alias origin whose host contains an underscore (`git@github_work:o/r.git`, `github_work:o/r`) is recognised as GitHub through the `gh repo view` fallback again, a `file://` origin never runs `gh`, and the Protected branches paragraph reads as proper sentences.

## Context read
- `scripts/branch_protection.py` — `_HOSTED_URL` (host class `[a-z0-9][a-z0-9.-]+` has no `_`; the scheme branch `[a-z][a-z0-9+.-]*://[^/]+/` matches `file://localhost/a/b`), `github_remote()` (only a `_HOSTED_URL` match reaches `_gh_repo_view`)
- `tests/test_branch_protection.py` — `test_which_origins_are_worth_asking_gh` parametrize table, `_script_gh` (logs every `gh` call)
- `anchor/cli.md` / `docs/docs/tooling/plan-verbs.md` — the sentence "Every base, given or defaulted, is read as the local branch it names (…), a protected checked-out branch is refused too, because the release commit lands there."
- `.plans/completed/branch-protection-followups.md` — round-2 critic findings 1–3 (the underscore regression from round 1, `file://localhost` costing one `gh` call, the comma splice)

## Depends on (detail)
- none — `branch-protection-followups` is completed and on `dev`. No other plan touches `_HOSTED_URL`.

## Constraints
- Local paths still never reach `gh`: `/srv/…`, `../app.git`, `./a:b/c`, `C:/x`, `C:\x`, `file:///…` and `file://localhost/…` must stay non-matches.
- No change to `_GITHUB_URL`, `host_protected`, the timeouts or the `nameWithOwner` path check.
- Docs describe shipped behaviour only; `anchor/cli.md` and `plan-verbs.md` stay byte-identical (re-stamp with `scripts/check_docs_sync.py --stamp`).

## Conventions
Python 3.10+, plain functions, pytest; tests stub `gh` with `_script_gh`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add `_` to the scp-like host class of `_HOSTED_URL`. Add cases `git@github_work:acme/app.git` and `github_work:acme/app.git` (both `True`) to `test_which_origins_are_worth_asking_gh` | `scripts/branch_protection.py`, `tests/test_branch_protection.py` | `pytest tests/test_branch_protection.py -k worth_asking` | small |
| 2 | Make the scheme branch of `_HOSTED_URL` exclude `file:` (for example a `(?!file:)` lookahead). Add `file://localhost/srv/git/app.git` (`False`) to the same table | `scripts/branch_protection.py`, `tests/test_branch_protection.py` | `pytest tests/test_branch_protection.py -k worth_asking` | small |
| 3 | Split "…(`HEAD`, `heads/main` and `refs/heads/main` all mean `main`), a protected checked-out branch is refused too, …" into two sentences in `anchor/cli.md` and the `plan-verbs.md` mirror; re-stamp | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md` | `python3 scripts/check_docs_sync.py` | small |
| 4 | CHANGELOG `Fixed` line (underscore aliases recognised again, `file://` origins never run `gh`); run the full gate | `CHANGELOG.md` | full gate (`ruff check .`, `pytest tests`, `check_harness_budget.py`, `check_docs_sync.py`, shellcheck, docs build) green | small |

## Risks
- A broader host class could start matching a local path → the Constraints list stays in the parametrize table as negative cases.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- A form that git treats as scp-like cannot be told apart from a local path with the regex alone → stop and ask

## Done when
- `bp.github_remote` asks `gh` for `git@github_work:acme/app.git` and `github_work:acme/app.git`, and never for `file://localhost/srv/git/app.git` or `file:///srv/git/app.git` (parametrize cases in `test_which_origins_are_worth_asking_gh`).
- Every existing negative case in that table still passes.
- The Protected branches paragraph has no comma splice, and `check_docs_sync.py` reports the pages in sync.
- Full gate green.

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: scripts/branch_protection.py
    symbol: _HOSTED_URL
    action: modify
    why: "allow _ in the scp-like host; never match a file: URL"
    steps: [1, 2]
  - id: C2
    path: tests/test_branch_protection.py
    symbol: test_which_origins_are_worth_asking_gh
    action: modify
    why: "underscore alias and file://localhost cases"
    steps: [1, 2]
  - id: C3
    path: anchor/cli.md
    action: modify
    why: "split the comma-spliced release-base sentence"
    steps: [3]
  - id: C4
    path: docs/docs/tooling/plan-verbs.md
    action: modify
    why: "mirror of anchor/cli.md"
    steps: [3]
  - id: C5
    path: CHANGELOG.md
    action: modify
    why: "Fixed entry for shipped behaviour"
    steps: [4]
```
