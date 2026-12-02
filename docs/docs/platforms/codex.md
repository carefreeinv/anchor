---
sidebar_position: 10
sidebar_label: Codex CLI
---

<!-- synced-from: platforms/codex/AGENTS.md @ 6691e9f1e532aa20008f26d64ede4b09b9ccd05e -->

# Codex CLI

[OpenAI Codex CLI](https://developers.openai.com/codex) is a terminal coding
agent that reads the project-root **`AGENTS.md`** automatically, so Anchor
scaffolds one brief for it and the harness follows the same `.plans/` workflow
as every other platform: `anchor work` / `anchor review` / `anchor draft`, or
the model following the brief's plan procedure directly.

```bash
anchor init <project-dir> --platform codex
```

scaffolds `AGENTS.md` at the project root — the full Anchor discipline: the
`.plans/` lanes, the claim → execute → verify → finish-to-review-needed loop,
and the standing rules, plus Codex-specific notes.

## Codex mechanics

- Codex builds an instruction chain per run: the global `~/.codex/AGENTS.md`
  (or `AGENTS.override.md`) first, then the project root's `AGENTS.md`, then
  nested files down to the cwd — root-first merge, later files override
  earlier ones.
- The combined instruction size is capped by `project_doc_max_bytes`
  (32 KiB by default). The Anchor brief fits with room to spare; keep any
  nested `AGENTS.override.md` files small so they don't truncate the chain.
- Codex turns markdown files in `~/.codex/prompts/` (top level only) into
  `/name` slash commands. The brief shows the template recipe for `/work`,
  `/draft`, and `/review` one-liners that trigger the Anchor procedures
  without retyping them. These are user-level prompts — never commit anything
  under `~/.codex/`.

## /init would erase the brief

`/init` writes a starter AGENTS.md and loses the Anchor discipline. If the
brief is stale, re-scaffold with `anchor init <dir> --platform codex` instead of
running `/init`.

## Mixing with Claude Code

Scaffolding codex alongside `claude` is fine: the root then carries both
`CLAUDE.md` and `AGENTS.md`, each harness loading its own. The Anchor
discipline in both is the same, so sessions stay consistent across harnesses.
