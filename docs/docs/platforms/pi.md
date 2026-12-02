---
sidebar_position: 9
sidebar_label: Pi
---

<!-- synced-from: platforms/pi/AGENTS.md @ f31826b995e41804f478828cd1c2298463185a67 -->

# Pi

[pi](https://pi.dev) is a minimal, extensible terminal coding agent that reads
the project-root **`AGENTS.md`** automatically, so Anchor scaffolds one brief
for it and the harness follows the same `.plans/` workflow as every other
platform: `anchor work` / `anchor review` / `anchor draft`, or the model
following the brief's plan procedure directly.

```bash
anchor init <project-dir> --platform pi
```

scaffolds `AGENTS.md` at the project root — the full Anchor discipline: the
`.plans/` lanes, the claim → execute → verify → finish-to-review-needed loop,
and the standing rules, plus pi-specific notes.

## pi mechanics

- pi reads the project `AGENTS.md` every session and discovers skills in
  `~/.agents/skills/` and `.agents/skills/` (Agent Skills spec); extensions
  are TypeScript modules in `~/.pi/agent/extensions/`. Anchor needs none of
  those — the brief is self-contained.
- pi ships no plan mode and no sub-agents by design. The `.plans/` lanes are
  the plan mechanism.

## /work as a real slash command

pi turns markdown files in `.pi/prompts/` (project, after trust) or
`~/.pi/agent/prompts/` (user-wide) into `/name` slash commands — the filename
becomes the command. The brief shows the template recipe for `/work`,
`/draft`, and `/review` one-liners that trigger the Anchor procedures without
retyping them. Run `/reload` after adding or changing templates.

## Mixing with Claude Code

Scaffolding pi alongside `claude` is fine: the root then carries both
`CLAUDE.md` and `AGENTS.md`, each harness loading its own. The Anchor
discipline in both is the same, so sessions stay consistent across harnesses.
