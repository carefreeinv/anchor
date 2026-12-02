# Plan: `/run` — launch a dependent project with its own tooling (+ its doc site)

- **Value:** low
- **Priority:** P3
- **Slug:** run-skill
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none

## Refresh 2026-12-01
- **Parked (trajectory review): likely duplicate.** The Claude harness already ships a `run` skill, and the docs-site half overlaps `docs-skill`. If a plain `anchor run` CLI is still wanted, re-scope to that single deliverable and un-park.
- **Overlap with `docs-skill`:** both start a dev server and open a browser. This plan owns generic detect-and-launch (`scripts/run_project.py`); `docs-skill` should call it for the docs site instead of its own launcher.
- **Name collision:** the Claude harness already ships a `run` skill, so the canonical name should be `anchor-run` per `anchor-command-prefix-rename`.

## Goal
Ship an Anchor `/run` skill that detects a **dependent project's own** run/dev
tooling and launches it (plus its doc site, if the project ships one), so a
human or agent can see a change working without hand-typing the project's
launch command. The detect-and-launch logic must also work as a **plain CLI**
a human can invoke directly on their dev machine with **no agent session at
all** — the skill markdown is a thin wrapper around that script, not the only
way to reach it (same split as `scripts/fit_device.py`, which this session
already ran directly, un-wrapped, to verify a plan).

## Context read
- `anchor/ANCHOR.md` (doctrine, skill routing, `.plans/` lifecycle)
- `.claude/commands/deploy.md` — closest structural precedent: "detect the
  project's own tooling, don't invent a one-off script" applied to shipping.
  `/run` is the same doctrine applied to *launching*.
- `.grok/skills/deploy/SKILL.md` — cross-platform mirror pattern (Claude
  command ↔ Grok `SKILL.md` frontmatter, same body)
- `docs/docs/skills/deploy.md`, `docs/docs/skills/overview.md`,
  `docs/blog/2026-07-26-deploy-skill.md` — docs/blog deliverables that
  accompanied `/deploy`
- `platforms/claude-code/CLAUDE.md` (`## /deploy` section) — the per-skill
  doctrine block copied into scaffolded projects' CLAUDE.md
- `platforms/chat/CHAT.md` — checked; `/deploy` was **not** mirrored here, so
  `/run` doesn't need a CHAT.md section either (note under Steps, don't add one)
- `.plans/README.md` — lane/lease rules for the executing agent
- System skill listing for this session already includes a **built-in,
  product-level** `run` skill ("Launch and drive this project's app... First
  looks for a project skill that already covers launching the app; otherwise
  falls back to built-in patterns per project type"). This plan does **not**
  duplicate that — seed below.
- `scripts/fit_device.py` — precedent for the split this plan now needs: a
  fleet script under `scripts/` that is directly human-runnable
  (`python3 scripts/fit_device.py --probe`, no agent involved) *and* is what a
  skill/agent calls internally. `/run`'s detect+launch logic should follow the
  same shape instead of living only inside `.claude/commands/run.md` prose.

## Dependencies (how to fill)
Checked all lanes (`drafts/`, `bugs/`, `features/`, `in-progress/`,
`ambiguous/`, `blocked/`, `completed/`) for run/launch/dev-server overlap —
none found. No other plan touches this surface. `none`.

## Constraints
- This plan is **not** pure doctrine like `/deploy` — it now includes one
  small Python fleet script (detect + launch logic), because the whole point
  is that a human can run it with no agent in the loop. Everything else stays
  markdown/doctrine: `.claude/commands/run.md`, `.grok/skills/run/SKILL.md`,
  docs, changelog, blog-if-warranted, all as thin callers of the script.
- The script must run **standalone**: `python3 scripts/run_project.py` (name
  tentative) from a plain terminal, zero Claude Code / Grok / agent runtime
  required, no network calls to any AI API. Python 3.10+, stdlib-only unless
  the project's own ecosystem tooling is what's being shelled out to (`npm`,
  `cargo`, `docker compose`, …) — this repo's own convention
  (`OpenAI-compatible endpoints only` in `CLAUDE.md`) doesn't apply here since
  nothing in this script talks to a model.
- Must not collide with the platform's built-in `run` skill by name or
  behavior. Anchor's `/run` should be exactly the "project skill that already
  covers launching the app" the built-in tool says it defers to — i.e. this
  skill is what makes the generic launcher project-aware, not a competing
  reimplementation. State this relationship explicitly in the shipped
  `run.md` so a future reader doesn't "fix" the apparent duplication.
- Launching a dev server is **local and reversible** (unlike `/deploy`) — no
  confirm-before-outward-action gate is needed. Still: never bind to `0.0.0.0`
  or expose a port publicly without the project's own config already doing so;
  never install global tooling silently.
- Low priority / low value: keep scope to detect → launch → report URL(s).
  Do not build process supervision, log tailing UIs, or a watch/restart layer
  — that's the underlying dev tool's job, not this skill's.

## Conventions
Follow `anchor/ANCHOR.md` skill-authoring conventions: one Markdown command
file per platform surface (Claude `.claude/commands/`, Grok
`.grok/skills/<name>/SKILL.md`), doctrine in prose + tables (detection band
tables mirroring `/deploy`'s Band A–F), footer contract
(`## Result` / `## How to verify` / `## Deferred / concerns`), `$ARGUMENTS`
convention for flags.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write `scripts/run_project.py`: standalone CLI (argparse, stdlib-only) implementing detection bands for **app/dev tooling** (Makefile `run`/`dev`/`start`, `Justfile`, `package.json` `dev`/`start`/`serve` scripts matched to the lockfile's runner, `docker-compose.yml`/`compose.yaml` `up`, `manage.py runserver`, `Procfile` via `honcho`/`foreman`, `cargo run`, `go run .`, `mix phx.server`, framework dev servers — Vite/Next/CRA/Vue CLI/Angular CLI — inferred from `package.json` deps when no explicit script exists) and a **separate** band for **doc-site tooling** (Docusaurus `docs/package.json` → `npm start`/`docusaurus start`; `mkdocs.yml` → `mkdocs serve`; Sphinx `conf.py` + `Makefile html` → `sphinx-autobuild`; Jekyll `_config.yml` → `bundle exec jekyll serve`; Hugo `config.toml`/`hugo.toml` → `hugo server`; VuePress/VitePress `docs/.vuepress`/`docs/.vitepress`; Docsify `docs/index.html` + `docsify serve`). Flags: `[<script-name>]`, `--dry-run`, `--status`, `--docs-only`, `--no-docs`, `--port <n>`, `--json` (machine-readable detection result for the skill wrapper to consume). Runnable with zero agent/API involvement: `python3 scripts/run_project.py --dry-run` from a bare terminal | `scripts/run_project.py` | `python3 scripts/run_project.py --dry-run` against this repo and at least one fixture project with only a `package.json` `"start"` script prints the detected command and exits 0, no agent session open | mid |
| 2 | Define concurrent-launch behavior in the script: when both an app and a doc site are detected, launch both (background subprocesses), print each URL/port once ready (or the log line that signals readiness, e.g. "Local:" for Vite, "Serving on" for mkdocs), and report both. `--docs-only` / `--no-docs` narrow to one. Single target when only one exists. `--status` reports currently-tracked launches (e.g. via a pidfile under `.anchor/run/` or project-local tmp) | same file, launch + status logic | Self-review + a manual run: app-only, docs-only, both, and neither, plus `--status` after a launch shows it | mid |
| 3 | Write `.claude/commands/run.md`: usage table mirroring the script's flags (`/run`, `/run <script-name>`, `/run --dry-run`, `/run --status`, `/run --docs-only`, `/run --no-docs`, `/run --port <n>`); state plainly that the skill is a thin wrapper — it shells out to `python3 scripts/run_project.py "$@"` and reports the JSON result, it does not reimplement detection in prose. Explicitly state the relationship to the built-in `run` skill (this file is the "project skill" it looks for first) | `.claude/commands/run.md` | Table structure matches `/deploy`'s band-table pattern; doc explicitly names `scripts/run_project.py` as the implementation, not a reference example | mid |
| 4 | Mirror to `.grok/skills/run/SKILL.md` (frontmatter `name`/`description`/`argument-hint`/`disable-model-invocation`/`metadata.short-description`, same body as step 3, same wrapper framing) | `.grok/skills/run/SKILL.md` | Frontmatter matches `.grok/skills/deploy/SKILL.md` shape | mid |
| 5 | Add `## /run` section to `platforms/claude-code/CLAUDE.md` (short doctrine paragraph + command path + one line noting `scripts/run_project.py` is also directly runnable by a human, no agent needed), same slot pattern as the existing `## /deploy` section | `platforms/claude-code/CLAUDE.md` | Section present, one paragraph, points at `.claude/commands/run.md` and names the standalone script | mid |
| 6 | Add `docs/docs/skills/run.md` (mirrors `deploy.md` shape, plus a short "run it yourself" snippet showing the bare `python3 scripts/run_project.py` invocation) and a row in `docs/docs/skills/overview.md`'s table + mermaid chooser + the "dual-use" skill list (`/run` is dual-use like `/deploy`, scaffolded into projects) | `docs/docs/skills/run.md`, `docs/docs/skills/overview.md` | Docs build succeeds (`npm run build` in `docs/`, per repo's Docusaurus tooling) | mid |
| 7 | Unit tests for `scripts/run_project.py`'s detection logic (fixture dirs per marker type: Makefile, package.json variants, compose file, Procfile, framework-inferred, doc-site generators) — pure detection, no actual process spawns in tests | `tests/test_run_project.py` | `pytest tests/test_run_project.py -q` green | mid |
| 8 | CHANGELOG entry under Added/Changed following existing style; blog post under `docs/blog/` only if `/commit-prep`'s blog-warranted gate says so at commit time — do not pre-write it now | `CHANGELOG.md` | `/commit-prep` gate 2/3 pass at commit time | mid |

## Risks
- **Name collision with the built-in `run` skill** → mitigate by writing this
  skill's doctrine to explicitly declare it as the project-level skill the
  built-in tool defers to, not a rival; call this out in the shipped doc so a
  later pass doesn't merge/delete it as a duplicate.
- **Doc-site detection false positives** (e.g. a `docs/` folder that's just
  static Markdown with no generator) → only trigger the doc-site band on a
  real generator marker (config file or `docs/package.json` script), never on
  the mere presence of a `docs/` directory.
- **Port collisions** when app + doc site both default to common ports → note
  in the output, don't auto-reassign silently; `--port` lets the caller pin
  the app port.
- **Script drifts from the skill markdown** (flags added to one, not the
  other) → the skill files (step 3/4) must not restate flag semantics in
  their own words beyond a usage table; treat `scripts/run_project.py --help`
  output as the source of truth they summarize.
- **Background launches orphaned after the terminal/agent session ends** →
  `--status` (step 2) must be able to find them via pidfile, not rely on the
  spawning process still being alive; document how to stop a launch
  (kill the reported PID) since this script does not manage a daemon.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- `scripts/run_project.py` exists, runs standalone with no agent/API
  involvement, and `--dry-run`/`--status`/`--docs-only`/`--no-docs`/`--port`/
  `--json` all work as documented
- `.claude/commands/run.md` and `.grok/skills/run/SKILL.md` exist, both frame
  themselves as thin wrappers over `scripts/run_project.py`, and both state
  the relationship to the built-in `run` skill
- `platforms/claude-code/CLAUDE.md` has a `## /run` section
- `docs/docs/skills/run.md` exists (with a bare-script usage snippet) and
  `docs/docs/skills/overview.md` lists `/run`
- `tests/test_run_project.py` covers detection for each marker type and
  passes
- `/commit-prep` run clean before commit (tests green; CHANGELOG +
  blog-if-warranted gates satisfied)

---

## Result
_(filled by executor)_

## How to verify
_(filled by executor)_

## Deferred / concerns
- CHAT.md mirror intentionally **not** included — `/deploy` didn't get one
  either; add later only if the Chat platform gains skill parity as a
  separate initiative.
- Process supervision / auto-restart on file change is explicitly out of
  scope (Constraints) — the underlying dev tool already does this.
