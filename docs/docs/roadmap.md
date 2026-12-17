---
sidebar_position: 9
---

# Roadmap

Where Anchor is heading. This page is **direction, not a promise**: nothing here is
shipped unless the rest of the docs say so, and the order within a section is not a
commitment. For what works today, start at the [Quick start](/quick-start) and the
[plan workflow CLI](/tooling/plan-verbs).

The direction comes from the project's own backlog — the tracked work plans in `.plans/`,
the same lane-based workflow described in the [plan verbs](/tooling/plan-verbs) page. This
page summarizes themes; it does not list individual plans.

## How to read the sections

The sections below are **themes, not a sequence**: there is no order, schedule or release
attached to any of them, and an item can move, be reshaped or be dropped.

## The through-line

Anchor makes less-powerful models behave like a stronger one through structure rather
than raw capability. The product shape that has emerged is a **deterministic harness**:
the `anchor` CLI runs the plan lifecycle (draft, promote, work, review, ship) as a
program, and a model is an optional, explicit worker the program hands a bounded task
to. That harness is deliberately **lean and deterministic**, which makes it useful in two
ways: Anchor offers it directly through its own CLI (a lean interactive TUI is a direction, not something that exists yet), and
**Claude Code and Grok Build remain fully supported** — their commands and skills call the
same `anchor` verbs, so a more powerful harness can drive Anchor's loop instead of
re-deriving it. Because the loop can run unattended, the same core is also the basis for a **coach and
players** pattern across machines (see below). Nothing here replaces either harness; the
roadmap strengthens the shared core underneath them. Everything below pushes on one of three things: make that loop **safer to run
unattended**, make each model call **cheaper and better-aimed**, or make Anchor
**easier to adopt** on whatever models and machines people actually have.

## A steadier autonomous loop

The unattended loop (`anchor watch`, `anchor work --run`, `anchor review`) is the part
people leave running, so the work here is making it hard to break.

- **Several watchers on one repository** that each take their own plan, review each
  queued plan exactly once, and survive a collision or a crash without stranding work.
- **Failures that leave a trail.** A work or review run that cannot finish files a private
  bug plan in the project with the backtrace (shipped); follow-ups extend that to the
  remaining failure outcomes.
- **Review verdicts that stick.** A Needs Work decision should move the plan only together
  with its notes, and a critic REVISE should carry its findings back into the plan.
- **Git operations with rules.** One file at a project's root says which branches Anchor
  may touch and what it may do to them; protected branches stay protected by default.
- **Smaller defects** in `watch` and `release` handling, duplicate plan names across lanes,
  an unconfirmed scaffold creating directories, and a stalled critic that never returns.
- **A vulnerability pre-flight** in `/work` that files high-severity dependency findings as
  bug plans before picking the next plan.

## Coach and players

`anchor watch` already runs as a long-lived loop: until it is stopped, it keeps pulling,
works the next ready plan that fits it, and reviews finished ones, with nobody at the
keyboard. Plans declare which model tier they need, a worker claims only plans it fits, and
every claim is recorded as a lease alongside the plans, so workers sharing one repository — on
a shared drive or a network location — see each other's claims with no remote at all. For
separate clones, publishing claims through a git remote is preferred.

Those pieces point at a pattern worth building toward: a **coach** — a full, capable
harness such as Claude Code or Grok Build on one machine — writes the plans, and **players**
of differing skill, from a small local model to a hosted one, run the watcher on many other
machines and each take the plans their configured tier fits. The deterministic `anchor` CLI is
the shared contract between them, so the coach is meant not to need to be present while the players work.

What is still direction rather than done: several watchers sharing one repository and
several machines sharing one queue behaving safely (collisions, crashes, each plan reviewed
once), and tooling to see who is working what across machines.

## Leaner, better-aimed model calls

Anchor's pitch is cost efficiency, so the doctrine and the calls it makes should earn that.

- **Executors that ask for context** instead of being handed whole files: the CLI answers
  plan-fact and file requests so a remote model gets what it needs without running anything.
- **Diff-only edits**, so output tokens scale with the change and a model cannot clobber a
  large file by re-emitting it.
- **A planner that can ask for more information** before the plan body is kept, with a
  confirm step before any project files are sent.
- **Leaner doctrine.** The always-loaded rules and the command files get trimmed to the
  gate, the token and the stop condition, with explanation moved behind a pointer, and the
  savings are measured rather than assumed. New doctrine has to fit the same budget.
- **Plan-scoped context.** Claiming a plan hands the agent the files, decisions and
  conventions that plan needs rather than the whole tree.
- **Optional typed judgments** — shipped as an opt-in: judgment call sites (the
  delegated critic verdict, `router.py` model classification, the model-fleet
  `judge` tool) can answer as structured JSON instead of a free-form chat
  completion when `ANCHOR_TYPED_JUDGMENTS=1` or the endpoint's
  `typed_judgments: true` quirk is set. Never required; with it off, request
  bodies are unchanged.

## A sturdier plan model and a real model catalog

- **Plans as folders.** Each plan becomes a folder with machine-readable metadata, a short
  readable root and sidecar files, plus a reversible, idempotent migration for existing
  trees. Due dates, a lane-transition log, release priority and dependencies, session
  traces and an archive for abandoned plans build on that.
- **One catalog of models and endpoints.** A queryable Model record (what it is) separate
  from an Endpoint record (how Anchor reaches it, its tier and quirks), with runners such as
  Ollama as adapters rather than the source of truth, confirm-before-write, and no secrets
  in the catalog.
- **More hosts.** Google Gemini as a hosted endpoint is under consideration, alongside a sourced survey of other free and trial developer tiers and a check
  that refreshes defaults for vendors already configured. Fitness rows, platform notes and
  per-model identity headers keep pace with new model families.

## Reaching more machines and more people

- **Local and harness-free use.** Declare what a project wants from local inference, see
  how a machine differs, and converge it; recommend models by project stack; scaffold local
  model notes under `.anchor/`; and a path that works with no hosted model or coding agent
  at all, including native Windows.
- **A gentler start.** A five-step loop for newcomers, a lean interactive TUI when `anchor`
  is run with no verb (aimed at using Anchor with no coding agent at all), a
  generated CLI reference, a documented parity contract between the
  CLI and the MCP server (so Claude Code, Grok Build and other harnesses see the same
  program), a basic/advanced audience mode and shorter install docs for this
  site, and `/work` from a one-line description.
- **A single model-routing story** across effort levels, with the remaining rough edges of
  per-effort priority closed.

## Exploring

Ideas that are real but unscheduled, and may be reshaped or dropped:

- Opt-in skills: ontology mapping, marketing and social-media analysis, delivery
  forecasting, and a docs-site launcher.
- Other places to run Anchor: browser and computer-use agents, a phone client, an external
  plans backend such as Linear, a coordinator dashboard, Aider command shims.
- Pulling upstream issues into plans, and dispatching bounded human tasks to outside
  services.
- A hardware-product scope pack and an allowlisted-command layer for agents.

## Feedback and updates

If a theme matters to you, the most useful signal is a use case, not a vote: tell us the
workflow you are trying to run. Shipped changes appear in the
[changelog](https://github.com/carefreeinv/anchor/blob/main/CHANGELOG.md) when they land, and
this page is revised as themes ship, move, or are dropped.
