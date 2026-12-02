# Plan: `/docs` skill — detect, create, and open a project docs site

- **Value:** high
- **Priority:** P2
- **Slug:** docs-skill
- **Preferred models:** mid, Grok 4.5, Claude Sonnet 5
- **Depends on:** none
- **Release:** docs-improvements

## Refresh 2026-12-01
- Command naming must follow `anchor-command-prefix-rename` (canonical `anchor-<verb>` plus a short alias where it does not collide). If that plan lands first, create this skill under its final name.

## Goal

Ship a dual-use `/docs` skill that, in the current project: **detects** an
existing local docs site (Docusaurus, MkDocs, Sphinx, VitePress, etc.), **starts
its dev server in the background** and **opens the site in the browser** when
one is found; or, when none is found, **asks** whether to create one (and which
stack), scaffolds a minimal site if the user agrees, then launches it the same
way.

## Context read

- This repo’s docs site: `docs/` Docusaurus 3 (`docs/package.json` scripts:
  `start` → `docusaurus start`; README/`CLAUDE.md`: `cd docs && npm install &&
  npm start`)
- Skill house style: `.grok/skills/install-anchor/SKILL.md`,
  `.grok/skills/fleet-watch/SKILL.md`, `.grok/skills/review/SKILL.md` —
  usage tables, confirm-before-writes, Result/How to verify/Deferred footer
- Scaffold registration: `scripts/anchor.py` dual-use pairs (~197–217) for
  Claude commands + Grok skills; platform overview
  `docs/docs/skills/overview.md`
- Soft-related draft only: `quick-install-docs` rewrites Quick start copy and
  command-name collision renames — **not** a runtime “open the docs site”
  skill; no shared code path. Soft: `promote-skill` (same dual-use skill
  packaging pattern). Soft: `dot-anchor-layout-and-release-skills` (scaffold
  path churn — register under layout current at execute time)
- Inventoried `.plans/**` (2026-07-21): **no** open plan owns a `/docs` skill
  or “launch docs server” UX
- No existing `xdg-open` / browser-launch helper in-repo; skill should use
  platform openers (`xdg-open` / `open` / WSL `cmd.exe /c start`) with a clear
  fallback of printing the URL

## Dependencies (how to fill)

| Plan | Relation |
|------|----------|
| `quick-install-docs` | Soft — docs *copy* / rename collisions; not launch UX |
| `promote-skill` | Soft — dual-use skill packaging template only |
| `dot-anchor-layout-and-release-skills` | Soft — register under layout current at execute time |
| `docs-audience-toggle` | **Soft** — defines the `audience:` frontmatter + two-sidebar convention this skill's create path scaffolds. Not blocking: follow it **as drafted** if unlanded, but never invent a variant |
| `optimize-docs-audience-standards` | Soft — the sibling that *recommends* this structure on existing sites; `/docs` supplies it on **new** ones. Same convention, opposite direction |

**Depends on:** `none`.

## Depends on (detail)

- none — detection + scaffold + background server + browser open is new product
  surface; no prerequisite plan must land first.

## Constraints

### Project scope (hard)

- Operate on **one project root** per invocation (CWD / git root / explicit
  path), same resolution spirit as `/fleet-watch` (absolute path → named
  sibling → CWD → git root; ask once if unresolved).
- Do **not** invent product documentation content beyond a minimal scaffold
  homepage (title + one intro stub). No blogging the plan backlog (mythos-core
  rule 12 / docs-not-plans).

### Detect-first flow (hard)

```text
resolve project → detect docs stack →
  if found: ensure deps → start server (bg) → wait ready → open browser → footer
  if none:  ask create? → if no: stop with how-to
                       → if yes: choose stack → scaffold → deps → start → open
```

- **Never** scaffold without an explicit yes (or clear “create Docusaurus
  docs” language in the same turn).
- **Never** overwrite an existing `docs/` / `mkdocs.yml` / conf without
  confirming and offering backup/skip (reuse `/anchor` conflict spirit).

### Detection (v1 stacks)

Detect by **marker files** under the project root (first match wins; report
all candidates if multiple):

| Stack | Markers (any) | Default start | Default URL |
|-------|----------------|---------------|-------------|
| **Docusaurus** | `docs/docusaurus.config.js` or `.ts`; or `package.json` with `@docusaurus/core` and a `docs/` dir | `cd <dir> && npm start` (or `yarn`/`pnpm` if lockfile says so) | `http://localhost:3000` |
| **MkDocs** | `mkdocs.yml` / `mkdocs.yaml` | `mkdocs serve` | `http://127.0.0.1:8000` |
| **Sphinx** | `conf.py` under `docs/` or `doc/` (+ Makefile/`make.bat` optional) | `sphinx-autobuild` if present else `python -m http.server` after `make html` (prefer live reload when installed) | stack-dependent; print discovered port |
| **VitePress** | `docs/.vitepress/config.*` | package script or `npx vitepress dev docs` | usually `:5173` — parse or probe |
| **Generic static** | only if user forces `--static DIR` | `python -m http.server` in DIR | `:8000` |

v1 **create** path supports **Docusaurus** (default — matches Anchor house
style) and **MkDocs** (light Python alternative). Sphinx/VitePress create can
be “point at official init” + open docs, or deferred if timeboxed — must be
listed in skill **Out of scope** or **Deferred** if not fully automated.

### Server + browser (hard)

- Start the dev server as a **background** long-running process (agent
  `background: true` / platform equivalent). Do not block the chat on the
  server process.
- Before starting: if the default port already responds with a docs-like
  page, **reuse** it (do not start a second server); open that URL.
- Wait until HTTP ready (poll `localhost` up to ~60s) then open the browser:
  - Linux: `xdg-open URL`
  - macOS: `open URL`
  - WSL: try `wslview` / `cmd.exe /c start URL`
  - If open fails: print the URL prominently and stop successfully
- On failure to install deps or bind port: report stderr tail + remediation;
  do not silently “succeed.”

### Create path UX

When no site is detected, **one** survey-style question (multi-option):

1. **Create Docusaurus site** (Recommended) — `docs/` package, classic preset,
   minimal `intro.md`, title from project name / `package.json` / directory
2. **Create MkDocs site** — `mkdocs.yml` + `docs/index.md`
3. **Skip** — print short manual recipes for common stacks; do not write files

Optional flags (skill args, not separate commands):

| Invocation | Behavior |
|------------|----------|
| `/docs` | Detect → launch, or ask to create |
| `/docs --status` | Detect only; never start server or write |
| `/docs --create [docusaurus\|mkdocs]` | Create path without re-asking stack (still confirm if files would clobber) |
| `/docs --no-open` | Start server but do not open browser |
| `/docs --port N` | Prefer port when the stack supports it |
| `/docs <path>` | Explicit project root |

### Create scaffolds audience structure (hard)

A **newly created** site gets the basic/advanced/index framework from the start.
Retrofitting structure onto an established docs tree is far more expensive than
starting with it, and site creation is the one moment it costs nothing.

Scaffold, minimally:

| Element | Docusaurus | MkDocs |
|---------|------------|--------|
| Two audience tiers | `basic` + `advanced` sidebars in `sidebars.js`; `audience:` frontmatter on scaffolded pages | two top-level `nav:` sections |
| Index / map page | a hand-maintained page mapping the docs (not just autogenerated nav) | same, as `index.md` |
| FAQ | `faq.md` **stub** — headings only | `faq.md` stub |

**These are stubs, not content.** The existing constraint stands: do not invent
product documentation beyond a minimal scaffold. A heading and a one-line
prompt-to-fill is the ceiling.

**Do not invent a competing convention.** Reuse the `audience: basic | advanced |
both` frontmatter and two-sidebar projection defined by the `docs-audience-toggle`
plan. If that plan has not landed at execute time, follow it **as drafted** rather
than designing a variant — divergence here is worse than waiting.

### Packaging (hard)

- Dual-use like `/fleet-watch` / `/install-anchor`: Anchor base **and**
  scaffolded into projects.
- Ship Claude + Grok twins, register in `scripts/anchor.py` pairs, platform
  skill lists (`platforms/*/CLAUDE.md` / `GROK.md` skill index if present),
  Docusaurus skill page + overview table, CHANGELOG via `/commit-prep`.
- Docs describe **shipped** behavior only (no plan-backlog roadmap).

### Safety

- Confirm before: writing new site files, `npm install` / `pip install` that
  mutate the project, or overwriting markers.
- Prefer project-local deps (`docs/package.json`, project venv) over global
  installs; if a tool is missing (`mkdocs`, `node`), explain install once and
  offer to run only with consent.
- Headless / no-DISPLAY environments: skip browser open, print URL only.

## Conventions

- Markdown skills in the style of `install-anchor` / `fleet-watch` (YAML front
  matter, usage table, numbered steps, Output footer, Out of scope).
- Python 3.10+ only if a tiny helper is justified (prefer pure skill
  instructions + shell; add `scripts/docs_serve.py` **only** if detection /
  port-wait becomes messy enough to need tests — default is skill-only).
- SOLID / short modules if a helper is added. OpenAI-compatible quirks stay
  out of this skill.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Author `/docs` skill body: project resolve, multi-stack detect table, reuse-or-start server, ready-poll, browser open, create survey (Docusaurus + MkDocs), **audience-structure scaffold on create** (two tiers + index/map + FAQ stub, per the Create-scaffolds constraint), flags, footer | `.claude/commands/docs.md`, `.grok/skills/docs/SKILL.md` | Dry read-through: no scaffold without confirm; detect markers match table; `--status` never starts process; create path emits both sidebars, an index/map page and a FAQ stub, and uses the `audience:` frontmatter verbatim from `docs-audience-toggle` | mid |
| 2 | Optional thin helper **only if** step 1 needs it: detect + wait-for-port + print URL (no silent installs) | `scripts/docs_site.py` (or skip) | `pytest` for detect fixtures (Docusaurus dir, MkDocs yml, empty project) | mid |
| 3 | Register dual-use scaffold pairs (Claude + Grok) | `scripts/anchor.py` | `bin/anchor <tmp> --dry-run` lists new command/skill paths | small |
| 4 | Platform skill indexes + chat surface if they list slash commands | `platforms/claude-code/CLAUDE.md`, `platforms/grok-build/GROK.md`, `platforms/chat/CHAT.md` (as applicable) | Grep shows `/docs` alongside siblings | small |
| 5 | Docs mirror: skills overview row + chooser node, new skill page | `docs/docs/skills/overview.md`, `docs/docs/skills/docs.md`, sidebars if needed | `cd docs && npm run build` exits 0 | small |
| 6 | Manual smoke on this repo | (runtime) | `/docs --status` → Docusaurus; `/docs` starts server, URL reachable; `/docs` in empty tmp dir asks create and does not write until yes | mid |
| 7 | `/commit-prep` (tests, CHANGELOG, blog only if user-visible skill ships) | `CHANGELOG.md`, optional blog | prep green | small |

## Risks

| Risk | Mitigation |
|------|------------|
| Wrong stack detected (monorepo with multiple sites) | List all candidates; pick highest-confidence; allow `/docs --stack docusaurus` / path override |
| Port already in use by unrelated process | Probe response body lightly; if not docs-like, try next port or fail with clear message |
| `npm install` huge / slow in agent session | Report progress; reuse existing `node_modules`; never reinstall if `start` already works |
| Create scaffolds low-quality site | Minimal classic template only; point to official “customize later” docs |
| Headless CI agent opens nothing | Treat open failure as non-fatal; always print URL |
| Skill “helpfully” creates docs without ask | Hard gate: create only on explicit yes / `--create` |
| Divergence Claude vs Grok twins | Same rules; platform-appropriate process start/open only |

## Escalation triggers

- Ambiguous requirement (e.g. user wants full Sphinx autogen from code) → back
  to planner / narrow to “init + link official tutorial”
- Detect/create fails twice on a real project → bigger model or human
- Architectural fork (helper script vs pure skill) → prefer pure skill unless
  tests demand a helper

## Done when

- [ ] `/docs --status` on the Anchor repo reports Docusaurus under `docs/` and
      does not start a server
- [ ] `/docs` on the Anchor repo starts (or reuses) the dev server in the
      background and either opens the browser or prints a working local URL
      that returns HTTP 200 for `/`
- [ ] On a temporary empty project, bare `/docs` **asks** before writing; with
      user yes (or `--create docusaurus` / `mkdocs`) produces a runnable site
      and launches it; **Skip** leaves the tree unchanged
- [ ] A created site ships the audience structure: two tiers (`basic` +
      `advanced` sidebars or nav sections), an index/map page, and a FAQ stub —
      using the `audience:` frontmatter convention verbatim, with no invented
      variant, and no scaffolded content beyond headings
- [ ] Dual-use files present; `anchor <tmp> --dry-run` includes them; skill
      docs page + overview updated; `/commit-prep` green for the change set
- [ ] No plan-backlog language in shipped docs

## Deferred / out of scope (v1)

- Full Sphinx / VitePress / mdBook / GitBook **create** wizards (detect +
  manual recipe OK; automated create optional stretch)
- Deploy to GitHub Pages / Netlify / production hosting
- Editing or generating product docs content from code / OpenAPI
- Multi-site monorepo orchestration beyond detect + ask which root
- Windows native (non-WSL) beyond best-effort URL print
- Replacing this repo’s existing Docusaurus content or theme

---

## Result

(mode: create; path below)

## How to verify

```bash
ls -la .plans/drafts/docs-skill.local.md
# After promote + /work: exercise Done when checks
```

## Deferred / concerns

- Whether v1 must include a tested Python helper or stays skill-only (prefer
  skill-only; step 2 is conditional).
- Exact Docusaurus create recipe (`npx create-docusaurus@latest` vs hand-rolled
  minimal `package.json`) — executor should prefer official init with
  non-interactive flags when available, else minimal hand scaffold matching
  this repo’s `docs/` shape at a fraction of the size.
- Browser open in remote/SSH sessions: URL print is success; optional
  note about port-forward.
