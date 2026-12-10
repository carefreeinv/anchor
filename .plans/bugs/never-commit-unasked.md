# Plan: Agents never commit unasked

- **Priority:** P1
- **Slug:** never-commit-unasked
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

Retrospective: written after the edits were made, to put them through review.

## Likely touch points
- `platforms/claude-code/CLAUDE.md`, `platforms/grok-build/GROK.md`, `platforms/chat/CHAT.md`, `platforms/aider/AIDER.md`, `platforms/aider/work-drone.md`
- `platforms/aider/.aider.conf.yml.example`, `platforms/aider/.aider.conf.swarm.yml.example`
- `anchor/ANCHOR.md`, `anchor/system-prompts/mythos-core.md`, `CLAUDE.md`
- `.claude/commands/commit-prep.md`, `.grok/skills/commit-prep/SKILL.md`
- `docs/docs/doctrine.md`, `docs/docs/platforms/`, `CHANGELOG.md`, `docs/blog/`

## Progress
- [x] Step 1: State the rule in every instruction surface
- [x] Step 2: Turn off Aider auto-commit
- [x] Step 3: Docs, CHANGELOG, blog
- [x] Done when holds

## Goal
An operator experimenting with an agent outside plan work keeps their changes uncommitted until they ask for a commit.

## Context read
The files under Likely touch points. The instructions said when a plan's work may be committed, but never said to leave other work uncommitted. Both Aider example configs also left Aider's commit-after-every-edit default on.

## Constraints
- Plan execution (`/work`, `anchor work`) and plans-only commits keep their current commit behaviour.
- Existing rule numbering stays stable.

## Conventions
Markdown instructions and YAML config; docs pages mirror repo files.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | State the rule in every instruction surface | platforms, anchor, CLAUDE.md, commit-prep skills | `git grep -il "never commit unasked"` lists them | mid |
| 2 | Turn off Aider auto-commit and dirty-commit | two example configs, AIDER.md, work-drone.md | `git grep -n "auto-commits: false" platforms/aider` | mid |
| 3 | Mirror in docs; CHANGELOG; blog post | docs, CHANGELOG.md | `cd docs && npm run build` | mid |

## Risks
- An unattended Aider run relied on auto-commit → the plan steps now say to commit with `/commit`.
- Already-scaffolded projects and copied Aider configs do not change by themselves → the CHANGELOG says what to add.

## Escalation triggers
- Task fails verification twice → bigger model

## Done when
- Claude Code, Grok, chat and Aider instructions, the doctrine, the system prompt and both `/commit-prep` skills say not to commit unasked.
- Both Aider example configs set `auto-commits: false` and `dirty-commits: false`.
- `python3 -m pytest -q tests`, `python3 scripts/check_harness_budget.py` and the docs build pass.
