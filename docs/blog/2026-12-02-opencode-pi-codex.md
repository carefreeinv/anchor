---
title: Anchor runs in OpenCode, Pi, and Codex CLI
authors: [carefree]
tags: [feature, tooling]
---

Anchor started as a Claude Code and Grok Build workflow. The scaffolder now
also speaks to three AGENTS.md-based terminal harnesses: [OpenCode](https://opencode.ai),
[pi](https://pi.dev), and the [OpenAI Codex CLI](https://developers.openai.com/codex).
All three read a project-root `AGENTS.md` on their own, so one scaffolded file
drops the full Anchor discipline into every session they open.

<!-- truncate -->

## One key per harness

Each harness is its own platform with its own self-contained brief, not a
shared file with conditionals:

```bash
anchor init <project-dir> --platform opencode
anchor init <project-dir> --platform pi
anchor init <project-dir> --platform codex
```

Every brief carries the same core — the `.plans/` lanes, the
claim → execute → verify → finish-to-review-needed loop, and the standing
rules — plus a short harness-specific section: opencode's global
`~/.config/opencode/AGENTS.md` and the `instructions` array in `opencode.json`;
pi's Agent Skills discovery and `.pi/prompts/` template recipes (and why pi
has no plan mode to wait for); Codex's `~/.codex/AGENTS.md` instruction chain
with its 32 KiB combined cap and `~/.codex/prompts/` one-liners that turn
`/work`, `/draft`, and `/review` into real slash commands.

Picking several at once (`--platform opencode,pi,codex`) still writes exactly
one `AGENTS.md` — the first platform listed provides it — and `./config.sh`
accepts all three keys in its platform list and interactive menu.

## One warning, twice

`/init` regenerates an AGENTS.md from scratch, which erases the Anchor
discipline with a generic one. Both the opencode and codex briefs call that
out in place: if the brief is stale, re-scaffold with
`anchor init <dir> --platform <harness>` instead of running `/init`.

## Mixing harnesses

Scaffolding one of these alongside `claude` is normal: the project root
carries both `CLAUDE.md` and `AGENTS.md`, each harness loading its own. The
discipline inside is the same, so sessions stay consistent no matter which
terminal an operator opens.

Platform pages for all three are live under **Docs → Platforms**, each synced
from its scaffold source.
