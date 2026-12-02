# Plan: Anchor Harness self-description — operations catalog + CLI/MCP parity contract

- **Value:** medium
- **Priority:** P2
- **Slug:** cli-mcp-parity-contract
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** anchor-mcp-workflow-tools
- **Release:** cli-follow-on
- **Soft coord:** `anchor-cli-help-reference-generator` (both derive docs from a machine-readable description of the CLI — decide there whether the catalog replaces `--help` scraping; do not block on it), `cli-lightweight-decision-budget` (catalog generation must stay cheap)

## Likely touch points
- `scripts/anchor_ops.py` — the registry the catalog is read from (from `cli-operations-core`)
- `scripts/anchor_cli.py: build_parser()` — gains a read-only `anchor ops [--json]` introspection verb (or flag) — name to settle with `anchor-command-prefix-rename`
- `mcp/project-orchestrator/server.py: build_server(), register_tools()` — serves the catalog as an MCP resource
- `docs/docs/tooling/mcp-servers.md`, CLI docs page — catalog-derived tables
- `scripts/check_docs_sync.py` — enforces docs ↔ catalog agreement
- new `tests/test_cli_mcp_parity.py`

## Progress
- [x] Step 1: Emit the operations catalog (`anchor ops --json`)
- [x] Step 2: Serve the catalog as an MCP resource
- [x] Step 3: Parity test — every operation has a CLI path and an MCP disposition
- [ ] Step 4: Envelope-equivalence test across transports
- [x] Step 5: Docs tables generated from the catalog; sync check
- [ ] Done when holds

Verification (worktree `var/worktrees/grok-46-mcp-parity`, 2026-11-24):
- `python3 scripts/anchor.py ops --json` (stdin closed, no `NVIDIA_API_KEY`) → exit 0, `schema_version` 1, 27 operations covering `REGISTRY`.
- MCP `operations_catalog()` JSON equals the CLI `result`. Blob has no `.plans/` paths or `NVIDIA_API_KEY`.
- `python3 -m pytest tests/test_cli_mcp_parity.py` green (catalog coverage, CLI/MCP equality, forgotten `ghost_tool` fails `undeclared_mcp_tools`, envelope list+claim on fixture trees, `check_docs_sync` fails on a hand-edited table).
- `python3 scripts/check_docs_sync.py` OK; generated blocks in `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `docs/docs/tooling/mcp-servers.md`.
- `python3 -m pytest -q` → 1507 passed, 5 skipped. `python3 -m ruff check .` → All checks passed (also wrapped `_decide` and sorted three pre-existing test import blocks so the whole-tree lint gate is green on this branch).

## Goal
**Framing:** this is part of the **Anchor Harness** — defined once in `anchor-cli-primary-interface` (§ The Anchor Harness). The catalog is how the Harness describes itself, and the parity test keeps its two transports one program. Anyone (human, agent, or CI) can ask the program for its own structure — operations, parameters, safety classes, exit codes, lanes — from the CLI or the MCP server, and a test fails if the two transports ever disagree about what exists or what it returns.

## Context read
- `.plans/drafts/cli-operations-core.local.md` and `anchor-mcp-workflow-tools.local.md` (the registry and exposure table this plan reads and verifies)
- `.plans/features/anchor-cli-primary-interface.local.md` (Done when: "documented commands match `--help` exactly"; `--json` stable shapes)
- `scripts/check_docs_sync.py` (existing docs mirror checker)
- Overlap check (Goals read): `anchor-cli-help-reference-generator` fixes a Python-version-fragile `--help` comparison — related but it is about help text, not program structure; not merged into this plan.

## Depends on (detail)
- `anchor-mcp-workflow-tools` — parity only means something once both transports exist.

## Constraints
- **One source of truth:** the catalog is *derived from the registry*, never hand-written. If the registry and a doc disagree, the doc is wrong.
- Catalog content is structure only: operation name/verb/action, params (name, type, required, default), `mutates`, `requires` (`operator`|`model`|`harness`), per-transport disposition (cli / mcp exposed / prepare-only / not exposed + reason), exit-code table, lane names, `schema_version`. **No plan contents, no paths, no secrets.**
- Introspection is read-only and works offline with no model configured (zero generated tokens).
- An operation intentionally absent from one transport must be declared in the registry with a reason; "forgot" is a test failure, "declined, because X" is not.
- Docs describe shipped behavior; the tables are regenerated from the catalog, not summarizing plans.

## Conventions
Python 3.10+, stdlib. JSON output follows the existing `schema_version` convention used by the seven `--json` scripts.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add catalog builder over the registry and a read-only `anchor ops --json` (human table when interactive). Include exit-code table and lane list sourced from the same modules that define them. | `scripts/anchor_ops.py`, `scripts/anchor_cli.py` | `anchor ops --json` parses with `json.loads`; covers every registered operation; works with stdin closed and no endpoint configured | mid |
| 2 | Serve the same catalog as an MCP resource (e.g. `anchor://operations`), same JSON. | `mcp/project-orchestrator/server.py` | Resource read in a test returns a catalog equal to Step 1's output | mid |
| 3 | Parity test: every registered operation has a CLI route; every operation has an MCP disposition (exposed or declared-not-exposed with reason); no MCP tool exists without a registry entry; no exposed tool has an approval-shaped parameter. | `tests/test_cli_mcp_parity.py` | `python -m pytest tests/test_cli_mcp_parity.py` ; deliberately removing a tool fails it | mid |
| 4 | Envelope-equivalence test: for a fixture tree, call each read-only and each mutating-on-copy operation via CLI `--json` and via MCP tool; assert equal `result`/`pending`/`exit_code` (normalizing ids/timestamps). | `tests/test_cli_mcp_parity.py` | Same test file green | mid |
| 5 | Generate the operations/exit-code tables in docs from the catalog and extend `check_docs_sync.py` to fail on drift. | `docs/docs/tooling/mcp-servers.md`, CLI docs page, `scripts/check_docs_sync.py` | `python scripts/check_docs_sync.py` OK; editing a table cell by hand makes it fail | small, mid |

## Risks
- **Catalog becoming a second hand-maintained description** → generated from the registry only; Step 5 makes drift a red build.
- **Catalog leaking project content over MCP** → structure-only constraint; Step 2 test asserts no plan text/paths appear.
- **Test flakiness from ids/timestamps** → shared normalization helper reused from the golden tests in `cli-operations-core`.
- **Scope creep into a docs site generator** → tables only; broader doc tooling belongs to `anchor-cli-help-reference-generator`.

## Escalation triggers
- Registry lacks information needed for the catalog (e.g. typed param metadata) → back to `cli-operations-core` / planner
- The parity test cannot distinguish "declined" from "forgotten" without a schema change → planner
- Naming of the `ops` verb collides with `anchor-command-prefix-rename` → defer to that plan

## Done when
- `anchor ops --json` and the MCP catalog resource return identical structure, derived solely from the registry, with no plan content.
- The parity test fails when an operation is added to one transport only without a declared reason, and passes now.
- For each operation, CLI `--json` and its MCP tool return equal `result`, `pending` and `exit_code` on a fixture tree.
- Docs tables are generated from the catalog and `python scripts/check_docs_sync.py` fails on hand-edited drift.
- `python -m ruff check .`, `python -m pytest -q` pass.

## Review notes
- `/review` 2026-11-24 Needs Work — CLI critic `nemotron-build` **REVISE** (1 pass). No `feature/cli-mcp-parity-contract` (local or origin). Package: empty DIFF, `changed=[]`, Steps 1–5 unchecked.
- Implement Steps 1–5 on a new `feature/cli-mcp-parity-contract` cut from current `dev`: catalog builder + `anchor ops --json`; MCP resource (`anchor://operations` or equivalent) equal to that JSON; `tests/test_cli_mcp_parity.py` (CLI route + MCP disposition + no orphan tool + envelope-equivalence on a fixture tree); docs tables generated from the catalog; `check_docs_sync.py` fails on hand-edited drift.
- Paste verification into Progress: `anchor ops --json` parses and covers every registered op (stdin closed, no endpoint); MCP resource equality; `pytest tests/test_cli_mcp_parity.py` green including a deliberate-removal negative; `python scripts/check_docs_sync.py` OK plus a drift-fail demo; `python -m ruff check .` and `python -m pytest -q`.
- Depends-on `anchor-mcp-workflow-tools` is already in `completed/`. Do not park in `review-needed/` again until the feature branch has the implementation and tests in range.

- `/review` 2026-11-24 Needs Work — harness critic **REVISE** (CLI critic failed: `nemotron-build` empty `finish_reason=length`; Lightning retry hung). Feature branch `feature/cli-mcp-parity-contract` @ `3c0dde9` vs `dev` (`6f643fa`), 19 files +876/−22, FF. Catalog, MCP resource, docs tables, ruff, and full pytest **do** hold. Step 4 / Done-when envelope contract does not.
- **High:** `tests/test_cli_mcp_parity.py` only samples `work.list` / `review.list` / `draft.list` / `work.claim`. Cover every dual-transport op (`work_heartbeat`, `work_return`, `work_finish`, `review_prepare`, `draft_create`, and the lists/claim already present). Assert normalized equal `result`, `pending`, and `exit_code` — `_norm` currently compares `result_keys` and pending `step`/`needs` only.
- **High:** `test_envelope_work_claim` is a tautology (`exit_code in (0, 2) or "ok" in mcp_doc`). Replace with a fresh-tree equality assert like `test_envelope_claim_fresh_tree_matches`, then drop the tautology.
- **Medium:** if `MCP_DISPOSITION` is `exposed` or `prepare-only` with a tool name, that tool must be in `server._TOOL_FUNCS` and `MCP_ALIASES[tool] == op`. Extra/ghost tools are already caught; removing an exposed tool is not.
- **Low:** derive `PARAMS_FOR` from the handler signature (or assert it matches) so a wrong dataclass cannot ship wrong catalog params.
- Stay on `feature/cli-mcp-parity-contract`; do not recut from `dev`. Do not park in `review-needed/` until Step 4 Verify by actually compares envelopes.

## Handoff
Needs Work 2026-11-24 — returned to features/ (Value: medium). Harness critic REVISE: envelope tests are a sample, not the contract. Branch `feature/cli-mcp-parity-contract` @ `3c0dde9` kept.
