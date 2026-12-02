# Plan: Allowlisted shell — revisit extracting php-accelerator's allowlist idea into Anchor

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work.
     Human promotes to features/ when scoped for implementation.
     Step 1 is a DECISION GATE: revisit the analysis below before building anything. -->

- **Value:** medium
- **Priority:** P3
- **Slug:** allowlisted-shell
- **Preferred models:** reasoner (Step 1 decision + Step 2 schema; security-adjacent), then mid, coding-agent
- **Depends on:** none

## Refresh 2026-12-01
- Security-adjacent: keep Step 1's decision on the reasoner tier. `cli-git-operation-policy` (features/) covers Anchor's own git operations; this plan covers agent shell commands only.

## Likely touch points
- `mcp/project-orchestrator/` — README capability matrix lists "L2–L4: handoff / orchestrate / allowlisted shell — off (not shipped in v1)"; this plan would fill the allowlisted-shell slot
- `scripts/roles.py` — `RoleCapabilities`; per-role command allow sets would live here (one glob/capability implementation, no second one)
- `scripts/scope_gate.py: path_matches()` — reuse for any path-glob argument constraints
- `scripts/` (new runner module) and `anchor/scaffold/` (manifest scaffold) — placement TBD in Step 2
- `docs/docs/tooling/scripts.md` — document only after it ships
- external, read only: `../php-accelerator` (`src/Application.php`, `src/Command/*`, `src/Service/CommandWrapperService.php`) and `../php-accelerator-drupal` (`src/Command/*`)

## Progress
- [ ] Step 1: Decision gate — re-verify the analysis, choose go / no-go / narrower scope
- [ ] Step 2: Specify the command manifest schema + threat model
- [ ] Step 3: Runner script (argv-only execution, arg validation, timeout, audit log)
- [ ] Step 4: Role gating via `roles.py` + MCP `run_allowed` tool (default off)
- [ ] Step 5: Scaffold hook so `/commit-prep` and verification steps call manifest entries
- [ ] Step 6: php-accelerator adapter (`list --format=json` → manifest) — lives in that repo, separate plan there
- [ ] Done when holds

## Goal
Anchor gains a language-agnostic, harness-enforced allowlisted-command layer (manifest + runner + role gating) so agents run only named, argument-validated operations — with php-accelerator (and other frameworks) as adapters that supply commands, not as competing projects.

## Context read
Written from a chat analysis comparing `php-accelerator` (+ `php-accelerator-drupal`) with Anchor, on 2026-09-26. Files actually read: php-accelerator `README.md`, `composer.json`, `src/` layout, `src/Service/CommandWrapperService.php`, top of `src/Command/CommitPrepareCommand.php`; php-accelerator-drupal `README.md` and `src/Command/` listing; Anchor `README.md`, `CLAUDE.md` section headings, `scripts/scope_gate.py` (header), `docs/docs/tooling/scripts.md` (role-capabilities and scope-gate entries), `mcp/project-orchestrator/README.md`. Not read in depth: most command implementations in either PHP repo, `scripts/roles.py` source, the MCP server source.

### Findings to revisit (the analysis this plan exists to preserve)
1. **Different problems, not substitutes.** php-accelerator answers *what can the agent run* (runtime allowlist of curated Symfony Console commands; any agent can auto-approve `composer accelerator *`). Anchor answers *how the agent works* (doctrine, plan lanes, orchestration; gates are mostly path-write globs).
2. **Anchor has no command-execution layer.** A grep for firewall / allowlist / auto-approve found only path allowlists (`scope_gate`, role capabilities); the MCP README marks "allowlisted shell" as not shipped. Nothing of php-accelerator's function was absorbed.
3. **php-accelerator's "allowlist" is implicit** — it is "whichever command classes exist". `CommandWrapperService::executeCommand()` runs raw `exec($command)`, so there is no explicit allowlist code to lift out; the abstraction would be designed fresh, using php-accelerator as the first use case.
4. **Extract the contract, not the code.** Extract: declarative manifest (name, argv template — never a shell string —, arg schema, cwd, timeout, allowed roles), one runner + audit log, role gating. Do NOT extract: command implementations with real logic (`drupal:config-import-safe`, `ConfigDeleteValidatorService`, commit-prepare event listeners) or the Composer distribution (PHP devs can use php-accelerator with Copilot today with no Python/MCP/Anchor).
5. **Overlap with `/commit-prep`.** Anchor's `/commit-prep` is the instruction; php-accelerator's `commit:prepare` is an executable it could call. "Never claim success — run the verification" is stronger when verification is one trusted command.
6. **Wildcard auto-approve is a weak boundary.** `composer accelerator *` prefix-matching depends on the client's parser for chained/quoted args — UNVERIFIED. A structured-argument MCP tool sidesteps it.
7. **Housekeeping found in php-accelerator** (belongs in that repo's own plans, listed so it isn't lost): package-name mismatch (`carefreeinv/accelerator` vs `carefreeinv/composer-ai-accelerator` vs `accelerator-drupal` in READMEs); raw `exec` wrapper; `docusaurus-docs-site` draft largely duplicates Anchor docs.

## Depends on (detail)
- none. Inventoried `.plans/` on 2026-09-26: all existing drafts are unrelated to command execution (a grep for allowlisted shell / run_allowed / command allowlist / php-accelerator across `.plans/` matched nothing). Re-inventory before promoting.

## Constraints
- Decision gate first: do not write code until Step 1 records go / no-go.
- argv-only execution (list of args, no shell interpretation, no string concatenation into a shell). Arguments validated against a per-entry schema.
- Default OFF; opt-in per project. Must not weaken existing L0/L1 refuse matrix.
- One glob/capability implementation: reuse `scope_gate.path_matches` and `roles.py`; do not add a parallel one.
- Language-agnostic: no PHP/Drupal knowledge in Anchor core; framework specifics arrive only through manifests.
- Docs describe shipped state only (Anchor docs rule); do not document this plan.
- Cross-repo work in `../php-accelerator*` is a separate plan in those repos (Step 6 is a pointer, not executed here).

## Conventions
Python 3.10+, stdlib-first, `ruff check .` clean, pytest — follow existing `scripts/` layout: pure classifier function (no I/O) plus a thin executing layer, mirroring `scope_gate.py`'s `check_scope` / `enforce_scope` split. Composition over inheritance; SOLID.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Decision gate: re-read findings above against the current state of Anchor and both PHP repos (has `roles.py` / MCP L2 moved? did php-accelerator gain a real allowlist? still want this?). Record go / no-go / narrower scope in `## Progress`. | this file only | Progress note states decision + date | reasoner / human |
| 2 | Write the manifest schema (fields above) and a short threat model (arg injection, path escape, env leakage, output size, timeouts, audit log content). Decide runner placement and whether php-accelerator's `list --format=json` output is the seed format. | new spec doc under `docs/` or plan appendix | Reviewer can trace each threat to a schema field or runner rule | reasoner |
| 3 | Implement pure `check_command(entry, args)` + executing `run_entry(...)` + JSONL audit log; argv-only. | `scripts/allowlisted_shell.py` (new), `tests/test_allowlisted_shell.py` (new) | `pytest -q tests/test_allowlisted_shell.py`; `ruff check .`; tests include injection attempts (`;`, `&&`, `$(...)`, `--` smuggling, path traversal) | mid, coding-agent |
| 4 | Add per-role command allow sets and the MCP `run_allowed` tool, default off; planner/critic get read-only entries only. | `scripts/roles.py`, `mcp/project-orchestrator/`, matching tests | `pytest -q`; role toolset test shows deny-by-omission | mid, coding-agent |
| 5 | Scaffold an example manifest and point `/commit-prep` / verification guidance at manifest entries when present. | `anchor/scaffold/`, `platforms/**/commands/commit-prep.md` | scaffold test + `anchor --check` on a temp project | mid |
| 6 | Hand off to php-accelerator: open a plan in that repo for `accelerator list --format=json` and the `exec` hardening. | `../php-accelerator/.plans/` (other repo) | plan file exists there | small |

## Risks
- Over-building: a generic runner nobody but php-accelerator uses → Step 1 gate; require one non-PHP consumer in Step 2 or narrow scope.
- Security theater: a manifest that permits shell strings recreates the weakness → argv-only rule + injection tests in Step 3.
- Two sources of truth for capabilities → reuse `roles.py`; no parallel role model.
- Manifest schema churn breaks adapters → version the schema from day one.
- Analysis staleness: findings 3 and 6 are point-in-time (6 is unverified) → Step 1 re-verifies before trusting them.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed (schema shape, MCP vs script placement) → bigger model / human
- Step looks overqualified for its assigned tier (boilerplate/rename/formatting on a frontier route) → downgrade to smaller/local model instead

## Done when
- Step 1 decision is recorded; if no-go, the plan is closed with the rationale and steps 2–6 are dropped.
- If go: a manifest entry with a disallowed argument is rejected and one with valid arguments runs argv-only, both covered by passing tests.
- `pytest -q` and `ruff check .` pass on the whole tree.
- MCP `run_allowed` is absent by default, and a planner/critic role toolset does not expose write-capable entries.
- A scaffolded temp project passes `anchor --check` with the example manifest present.
- Docs describe the shipped layer only, with no reference to this plan.
