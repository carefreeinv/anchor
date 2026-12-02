---
sidebar_position: 8
sidebar_label: OpenCode
---

<!-- synced-from: platforms/opencode/AGENTS.md @ 9eeef934b857823eae0bd109aee7e977a04fbabc -->

# OpenCode

[opencode](https://opencode.ai) is a terminal coding agent that loads the
project-root **`AGENTS.md`** automatically, so Anchor scaffolds one brief for
it and the harness follows the same `.plans/` workflow as every other
platform: `anchor work` / `anchor review` / `anchor draft`, or the model
following the brief's plan procedure directly.

```bash
anchor init <project-dir> --platform opencode
```

scaffolds `AGENTS.md` at the project root — the full Anchor discipline: the
`.plans/` lanes, the claim → execute → verify → finish-to-review-needed loop,
and the standing rules, plus opencode-specific notes.

## opencode mechanics

- opencode reads the project-root `AGENTS.md` every session, plus the global
  `~/.config/opencode/AGENTS.md` for user-wide rules.
- The `instructions` array in the project's `opencode.json` adds glob-matched
  files to every session's context — not needed for the Anchor brief (it
  auto-loads), but useful for other always-on files.

## /init would erase the brief

`/init` generates a fresh AGENTS.md for a project — it overwrites the Anchor
discipline with a generic one. If the brief is stale, re-scaffold with
`anchor init <dir> --platform opencode` instead of running `/init`.

## Mixing with Claude Code

Scaffolding opencode alongside `claude` is fine: the root then carries both
`CLAUDE.md` and `AGENTS.md`, each harness loading its own. The Anchor
discipline in both is the same, so sessions stay consistent across harnesses.
