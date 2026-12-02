# Plan: Protected branches and git operation rules for the Anchor CLI

- **Value:** high
- **Priority:** P1
- **Slug:** cli-git-operation-policy
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `multi-watcher-safety` (bugs/; same git call sites. It lands the
  per-repo git lock helper first — consume it, do not build a second one), `allowlisted-shell` (shell commands; this plan covers only
  Anchor's own git operations)

## Likely touch points
- `scripts/anchor_ops.py: _record_lane_commit(), commit_lane_move(), ff_mainline(), git_ff_pull(), watch_release_recover(), _commit_release(), op_release_ship(), _approve()`
- `scripts/merge_feature.py`, `scripts/commit_prep.py: commit_on_feature(), PROTECTED_BRANCHES`
- `scripts/worktree_for_agent.py`, `scripts/lease_branch.py`, `scripts/pending_merges.py`
- `scripts/orchestrate.py`, `scripts/apply_executor_diff.py` — paths executors may not write
- `scripts/anchor.py` — scaffolding of a new project
- `scripts/plan_changes.py` — example of a bounded, stdlib YAML-subset reader
- `anchor/scaffold/`, `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `pyproject.toml`, `tests/`

## Progress
- [ ] Step 1: Specify rules, schema, defaults and operator decisions
- [ ] Step 2: Policy loader and pure rule check
- [ ] Step 3: Route every Anchor git change through one guarded helper
- [ ] Step 4: Protect the policy itself
- [ ] Step 5: Protected integration branch: push feature branches for PRs
- [ ] Step 6: `anchor policy` commands and scaffolding
- [ ] Step 7: Docs, upgrade note and CHANGELOG
- [ ] Done when holds

## Goal
A project can state, in one file at its root, which git operations Anchor may
perform on which branches. Without that file, `main` and `master` are protected
and pushing is allowed.

## Requirements (operator, 2026-11-26)
- `main` and `master` are protected by default. The user can change the config to
  allow, for example, local `dev` → `main` merges.
- Push is allowed by default and can be restricted in config.
- Config lives in `ANCHOR.yml` (or similar) in the project root.
- A user can protect other branches such as `dev`; Anchor then pushes feature
  branches, and separate cloud workers may open the pull requests.
- A user can forbid `git commit` and similar potentially destructive operations.
- Firewall-style operation rules (as in NemoClaw) are acceptable.
- The file has a schema and is copied into projects initialized for Anchor.

## Context read
On `dev` at `eb5e71b`:
- Branch protection is hard-coded in several places with different lists:
  `commit_prep.PROTECTED_BRANCHES` (main, master, dev, develop),
  `merge_feature` (merges into dev or develop only), `anchor_ops.WATCH_MAINLINE`.
- Anchor changes git state from several modules: lane commits, fast-forward and
  `update-ref` promotion, merge commit, abort and `reset --hard` fallback,
  release commit, tag and push, branch and worktree creation and removal
  (`branch -D`, `worktree remove --force`), `git push -u origin dev`, and the
  lease branch pushes (one with `--force-with-lease`).
- `anchor.py` scaffolds from `anchor/scaffold/`. No `ANCHOR.yml` exists.
- `pyproject.toml` deliberately declares no PyYAML dependency for deterministic
  verbs.
- No policy engine found; `allowlisted-shell` records that none was shipped.
- Not read: NemoClaw / OpenShell policy format. "NemoClaw-style" here means
  declarative allow/deny rules checked before each operation.

## Proposed design (Step 1 confirms)
```yaml
version: 1
branches:
  protected: [main, master]
rules:            # checked in order before the built-in defaults; first match wins
  - allow: merge
    from: dev
    into: main
    mode: ff-only
  - deny: push
    branch: dev
    reason: "dev changes go through pull requests"
```
- Operations: `commit`, `merge`, `update-ref`, `tag`, `push`, `force-push`,
  `delete-ref`, `reset-hard`, `worktree-remove`.
- Defaults: on a protected branch deny `commit`, `merge`, `update-ref`,
  `reset-hard`, `force-push` and `delete-ref`. Allow ordinary push.
- A refusal names the rule, the operation, the branch and how to change it.

## Open decisions (Step 1, operator)
1. Default push to a protected branch: the requirement says push is allowed by
   default. Proposed: an ordinary push of `main` is allowed; force and delete are
   not.
2. `release` commits and tags on its base. When that base is protected, allow the
   version-file commit by default, or require a rule? Proposed: require a rule.
3. Plan lane commits (`.plans/` only) on a protected branch. Proposed: allowed on
   an integration branch, and on `main` only through a path-limited rule.
4. `/review --promote`, `anchor review --promote` and `watch --promote` stop
   working by default. Confirm this change of behavior.
5. File name and parser: `ANCHOR.yml` with a bounded stdlib reader (proposed) or
   a PyYAML dependency. Check the name against `ANCHOR.md` for confusion.

## Constraints
- Fail closed: an unreadable, invalid or unknown-version file refuses every
  mutating operation. A missing file means the built-in defaults.
- Flags such as `--yes` or `--force-approve` never override a deny.
- A branch cannot loosen its own rules: read policy from committed content of the
  trusted branch, not from a feature worktree. An uncommitted or merged-in change
  that loosens rules needs an operator.
- Executors and model replies may not write the policy file.
- Unattended runs never edit the policy.
- One policy check, used by every caller; no per-caller branch lists.
- Never overwrite an existing policy file when scaffolding or upgrading.
- State the limit plainly: this binds Anchor's CLI and scripts. An agent or person
  running `git` directly is not stopped by it; use host branch protection for that.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write the schema (versioned JSON Schema file), rule precedence, default table, a table of every current git mutation with its operation name, and a short threat model; get the open decisions answered | `anchor/policy.schema.json` (new), spec in `anchor/` | Every listed mutation maps to one operation; decisions recorded | reasoner |
| 2 | Loader and pure `check(operation, branch, context)` with reasons | `scripts/git_policy.py` (new), `tests/`, `pyproject.toml` | Table tests for defaults, precedence, invalid files and unknown keys | reasoner |
| 3 | One guarded helper runs all mutating git commands; refused operations leave the repo unchanged and are reported in JSON and watch lines without ending the loop | modules listed above | A test fails if a mutating git call bypasses the helper; one refusal test per operation | reasoner |
| 4 | Trusted-source loading and executor write denial | `scripts/git_policy.py`, `scripts/orchestrate.py`, `scripts/apply_executor_diff.py` | Tests: a feature branch that loosens the policy changes nothing; an executor edit is refused | reasoner |
| 5 | Protected integration branch: push the feature branch, report "awaiting pull request", keep the plan in review, and recognize a remote merge on a later run | `scripts/anchor_ops.py`, `scripts/pending_merges.py`, `scripts/worktree_for_agent.py` | Test with a bare remote: no local commit on `dev`; plan completes only after the merge appears | reasoner |
| 6 | `anchor policy check` and `anchor policy explain <operation> <branch>`; copy a commented template into new projects | `scripts/anchor_cli.py`, `scripts/anchor.py`, `anchor/scaffold/`, tests | Scaffolded project passes `policy check`; an existing file is untouched | mid |
| 7 | Document rules, limits and the upgrade change; update commands and skills that merge to mainline | docs, `anchor/cli.md`, command files, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py`; docs build | mid |

## Risks
- **Breaking upgrade:** promotion and releases on `main` stop for existing users.
  The refusal must show the exact rule to add.
- **False safety:** users may read this as protection against any agent. Docs and
  refusal text must state the limit.
- **Missed call site:** one unguarded mutation defeats the policy; Step 3's test
  is the guard.
- **Half-done flows:** a deny in the middle of land, release or lane move must be
  checked before the first change.
- Scaffolded scripts run without the installed package; the check must ship with
  them.

## Escalation triggers
- A flow cannot be checked before its first change.
- Pull-request creation needs credentials or a hosting API (out of scope here:
  Anchor pushes the branch; something else opens the request).
- Two failed fixes on the same test.

## Done when
- With no policy file, Anchor refuses to commit, merge or move `main` or
  `master`, and still pushes.
- A rule allowing `dev` → `main` fast-forward makes promotion work, and nothing
  broader.
- With `dev` protected, a finished plan ends as a pushed feature branch with no
  local change to `dev`.
- A user can deny `commit` and no Anchor path creates one.
- Invalid policy refuses all mutations; a feature branch cannot loosen it.
- Every mutating git call goes through the guarded helper, proven by test.
- New projects receive the file and schema; existing files are never overwritten.
- `ruff check .`, `python3 -m pytest -q`, `python3 scripts/check_docs_sync.py`
  pass.
