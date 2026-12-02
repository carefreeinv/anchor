# Plan: Generate the verb command reference instead of hand-pasting `--help`

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work. -->

- **Value:** medium
- **Priority:** P2
- **Slug:** anchor-cli-help-reference-generator
- **Preferred models:** small, mid
- **Assignee:** ai
- **Depends on:** anchor-cli-primary-interface
- **Release:** cli-follow-on

## Likely touch points
- `scripts/check_docs_sync.py` or a new `scripts/gen_cli_reference.py`
- `docs/docs/tooling/plan-verbs.md` — `## Command reference`
- `tests/test_anchor_cli.py` — `test_docs_quote_help_verbatim`

## Goal
**Framing:** this is part of the **Anchor Harness** — defined once in `anchor-cli-primary-interface` (§ The Anchor Harness). The Harness's command reference is generated, not hand-pasted.

The docs page quotes each `anchor <verb> --help` verbatim, and a test compares
them at `COLUMNS=80`. argparse formatting shifts between Python versions (usage
wrapping, `options:` heading), so a Python upgrade in CI can turn the test red with
no code change, and the only fix today is hand-editing the page. Add one
generator with a `--check` mode that rewrites or verifies the `## Command
reference` section between explicit markers, and make the test call it.

**2026-10-28 LHF** edited the prose above the reference (`plan-verbs.md`:
`.env` / `API_KEY_ENV` order, CLI loop copy). The generator still owns only
the `## Command reference` block; do not regenerate goldens for that prose.

## Constraints
- Stdlib only. The generated block is still the literal `--help` text (the
  "documented commands match `--help` exactly" contract stays).
- Generation pins `COLUMNS=80`; `--check` output names the stale verb.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Marker comments around the reference section; generator `--write`/`--check` | new script, `plan-verbs.md` | `--check` exit 0 on a fresh tree, 1 after editing a help string | small |
| 2 | Test and CI call `--check`; document the regenerate command | `tests/test_anchor_cli.py`, `.github/workflows/ci.yml` (docs-sync job) | pytest; CI yaml lint | small |

## Done when
- One command regenerates the reference; `--check` guards it in tests and CI.
- Changing a verb's help text fails `--check` with the verb named.
- `ruff`, `pytest -q`, `check_docs_sync.py` pass.
