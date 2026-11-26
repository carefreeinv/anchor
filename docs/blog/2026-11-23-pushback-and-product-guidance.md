---
title: "Agents push back once, suggest market research, and recommend a docs site"
authors: [carefree]
tags: [doctrine]
---

A capable session should reason like a colleague: disagree when the proposed path
is actually worse, flag product-shaped work before a heavy build, and recommend a
docs site when a new project has none. Three small doctrine additions make that
standing behavior, not a frontier-only habit.

<!-- truncate -->

## Push back once (rule 16)

When the operator names a **materially sub-par** path — a security hole, an
abandoned dependency, a known-broken pattern, a clearly worse default than a
nameable alternative — the agent pushes back **exactly once**: the concern in one
line, plus at least one concrete better alternative with a one-line reason. Facts
it cannot verify get `(unverified)`. If it cannot name an alternative, it stays
silent. Style and taste never trigger this.

After that one push-back, the operator's call is final. The agent executes the
chosen path in good faith: no nagging, no silent sandbagging. Agreeable
execution of a known-bad proposal is now an anti-pattern.

## Product-development research (rule 17)

When the work looks like building something to **sell, launch, or compete**, the
agent suggests — and does not perform unless asked — a deep research pass covering
practicality, competition, marketability, and difficulty, **once per project or
major feature**. Internal tooling, infrastructure, doctrine, scaffolding, and
bugfixes skip the nudge.

## Docusaurus by default on `/anchor`

During `/anchor` onboarding, if the target has no Docusaurus / MkDocs / Sphinx /
VitePress markers, the agent **suggests** scaffolding Docusaurus with
`@docusaurus/theme-mermaid`. It never auto-creates the site, and it never fires
inside the Anchor tree (which already has `docs/`).

## Where it lives

- `anchor/system-prompts/mythos-core.md` — rules 16 and 17 plus the new
  anti-pattern.
- `anchor/ANCHOR.md` and [`/doctrine`](/doctrine) — the shipped write-up.
- `platforms/claude-code/CLAUDE.md` — standing rules for Claude Code projects.
- All four `/anchor` skill variants (Anchor base and scaffolded Claude/Grok).
