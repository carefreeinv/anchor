# AGENTS.md — Anchor discipline

<!-- Scaffolded by Anchor for the opencode platform (opencode.ai). opencode
     loads this project-root AGENTS.md automatically at session start, plus the
     global ~/.config/opencode/AGENTS.md for user-wide rules. Anchor doctrine
     source: anchor/ANCHOR.md in the Anchor checkout. -->

## What Anchor is

Anchor imposes **discipline over long horizons** on models of any capability
tier: clarify → plan → decompose → execute small verified steps → verify
against the plan's acceptance criteria. This project is an Anchor project —
its plan backlog lives in the tracked `.plans/` tree at the repo root:

```
.plans/
  bugs/         ready defect plans (work from here first)
  features/     ready feature plans
  in-progress/  claimed by a session right now
  review-needed/ executed, waiting for review
  drafts/       ideas, not ready
  ambiguous/    unclear scope — needs a human
  blocked/      waiting on something external
  completed/    merged work
```

## Your role: follow ready plans

- **Pick a plan** from `.plans/bugs/` first, then `.plans/features/`, ordered by
  `Priority` (P1 → P2 → P3), then `Value` (high → medium → low), then oldest.
  If the user names a slug, find `<slug>.md` under those lanes.
- **Check `Depends on:`** — skip (and say why) if it names a slug not yet in
  `.plans/completed/`.
- **Claim it**: move the file to `.plans/in-progress/` (same filename; never
  claim a plan already there unless you put it there).
- **Execute `## Steps` in order**, running each row's **Verify by** command
  before moving on. Two failed fix attempts on the same error → stop, summarize
  what you tried, and say the plan needs a stronger model — do not keep
  guessing.
- **Finish to `.plans/review-needed/`** and stop. A work session never merges
  and never asks a merge question; a review session or a human runs the review
  verb next. Exception: when the project's own plan/conventions say otherwise,
  the plan wins.
- Ambiguous or half-baked plan → move it to `.plans/ambiguous/` or
  `.plans/blocked/` with a note, and stop rather than guessing at scope.

The CLI equivalents exist and are preferred when available:
`anchor work`, `anchor review`, `anchor draft "<desc>"` — use them instead of
moving files by hand when the `anchor` command is on PATH.

## Drafting and reviewing (when asked explicitly)

- **draft**: turn a description into a plan in `.plans/drafts/` — Goal, Context
  read, Steps table (Task | Touches | Verify by), Done when. Then promote the
  ready ones to `.plans/bugs/` or `.plans/features/`.
- **review**: read the top plan in `.plans/review-needed/` plus its diff;
  verify each acceptance criterion with a command, not a claim. Pass → move to
  `.plans/completed/`. Fail → back to `.plans/in-progress/` with findings.

## Standing rules

- Restate the plan's Goal and `## Done when` before executing it.
- Touch only files the current plan's Steps name. Log anything else you notice
  in your reply — don't fix it opportunistically.
- Never claim "this works" — name the command that verifies it, then run it.
- **Docs describe current state, not plans.** `README`/`docs/`/`CHANGELOG`
  cover shipped code only — never restate a `.plans/` file's contents as
  documentation. Add a one-line `[Unreleased]` CHANGELOG entry for a
  user-visible change before committing code outside `.plans/`.
- Commit on `feature/<slug>`, never on `main`/`dev`.

## opencode notes

- opencode appends files matched by the `instructions` array in the project's
  `opencode.json` to every session's context. Not needed for this brief — it
  auto-loads — but use the mechanism for other always-on files if the project
  asks for it.
- **Never run `/init` to "fix" this file.** `/init` overwrites AGENTS.md with a
  generic one and loses the discipline above. If the brief is stale,
  re-scaffold with `anchor init <dir> --platform opencode` instead.
- Slash commands starting with `/` are opencode's own; the Anchor workflow is
  file- and CLI-driven — run the `anchor` verbs, or ask in plain words.
- opencode keeps session state under `~/.local/share/opencode/`; session
  artifacts never belong in a commit.
