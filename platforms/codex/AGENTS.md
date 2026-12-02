# AGENTS.md — Anchor discipline

<!-- Scaffolded by Anchor for the codex platform (OpenAI Codex CLI). Codex
     reads this project-root AGENTS.md automatically at session start, plus the
     global ~/.codex/AGENTS.md (or AGENTS.override.md) for user-wide rules,
     merging root-first down to the cwd with a 32 KiB combined cap
     (project_doc_max_bytes). Anchor doctrine source: anchor/ANCHOR.md in the
     Anchor checkout. -->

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

## codex notes

- Codex merges instructions root-first down to the cwd and caps the combined
  size at `project_doc_max_bytes` (32 KiB by default). This brief fits with
  room to spare, but keep any **nested** `AGENTS.override.md` files small — a
  directory closer to the cwd overrides what you just read.
- **Never run `/init` to "fix" this file.** `/init` writes a starter AGENTS.md
  and loses the discipline above. If the brief is stale, re-scaffold with
  `anchor init <dir> --platform codex` instead.
- Codex turns markdown files in `~/.codex/prompts/` (top level only) into
  `/name` slash commands. To make the verbs one command each, create e.g.
  `~/.codex/prompts/work.md`:

  ```markdown
  ---
  description: Run the Anchor work verb against a ready plan
  ---
  Follow the Anchor discipline in AGENTS.md and run the work procedure on the
  next ready plan under .plans/bugs/ or .plans/features/. Stop after executing
  one plan, finishing to .plans/review-needed/.
  ```

  Same shape for `/draft` and `/review`. These are user-level prompts, not
  project files — never commit anything under `~/.codex/`.
- For Codex code review in GitHub, add project-specific checks under a
  `## Code Review Rules` section in the AGENTS.md closest to the governed
  code; keep formatting and lint checks in CI instead.
