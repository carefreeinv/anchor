# Plan: `/ontologize` skill — discover and maintain a project's domain ontology

- **Value:** high
- **Priority:** P2
- **Slug:** ontologize-skill
- **Preferred models:** mid, reasoner
- **Depends on:** none

## Refresh 2026-12-01
- Command naming must follow `anchor-command-prefix-rename` (canonical `anchor-<verb>` plus a short alias where it does not collide). If that plan lands first, create this skill under its final name.

## Progress
- [ ] Step 1: Author `/ontologize` skill body (Claude)
- [ ] Step 2: Grok twin, content parity
- [ ] Step 3: Doc-site offer logic (detect/mirror/hand-off to `/docs`)
- [ ] Step 4: Register both in scaffold distribution
- [ ] Step 5: Optional final-step offer in `/anchor`
- [ ] Step 6: Docs mirror + overview row + mermaid chooser branch
- [ ] Step 7: CHANGELOG via `/commit-prep`
- [ ] Step 8: Smoke `--dry-run` against this Anchor checkout
- [ ] Done when holds

## Goal

Ship a **dual-use** `/ontologize` skill that reads a project (README, docs,
directory structure, domain-model files) to discover its core entities,
categories, and relationships, writes/updates a single `.anchor/ontology.md`
artifact — including a **Mermaid diagram** so the relationships are
actually visible, not just described — offers to mirror that onto a
browsable **doc site page** for humans, and proposes follow-up "deepen this
category" plans as checkbox-picked `.plans/drafts/*.local.md` files —
runnable standalone in any project, or offered as an **opt-in** final step
of `/anchor` after a scaffold/reconfigure.

## Context read

- `.claude/commands/optimize.md` + shipped plan
  `.plans/completed/2026-07-29-optimize-skill.local.md` — nearest structural
  analog: scan → findings package (human-reviewed before any write) →
  checkbox-confirm subset → write plans → stop. Reused here: pipeline shape,
  confirm-subset UX, cap/defer pattern, plan-body template style, "soft
  preference, no hard refuse gate" model-fit stance.
- `.claude/commands/anchor.md` / `.grok/skills/anchor/SKILL.md` — the base
  scaffold skill. Step 8 ("Creative assistance") already offers optional
  follow-on skills (`/local-models`, `/install-anchor`) after a
  scaffold/reconfigure completes; `/ontologize` slots in the same way — an
  offer, never an auto-run.
- `scripts/anchor.py` — `CONVENTIONS_REL = ".anchor/conventions.md"` and
  `doctrine_dest()` establish the precedent this plan follows: `.anchor/`
  already holds **project-specific generated content** (`conventions.md` is
  synthesized per-project, not copied verbatim from Anchor's own source), so
  a generated `.anchor/ontology.md` fits the same slot. `PLATFORMS["claude"]
  ["files"]` (~207-209) and `PLATFORMS["grok"]["files"]` (~226-228) are the
  exact registration lists every prior dual-use skill (`audit`, `optimize`,
  `deploy`, …) appears in — this is what makes a skill install into
  dependent projects rather than living only in this repo.
- `docs/docs/skills/overview.md` — skill table (line ~22 for `/optimize`'s
  row) + mermaid chooser (~lines 36-48) to extend the same way.
- Draft doctrine (`/draft`): fresh proposals default to private `.local.md`
  under `drafts/`; only an explicit human `--promote` moves work to a ready
  lane. `/ontologize`'s follow-up plans should land there too, not invent a
  second promotion path.
- `.plans/drafts/docs-skill.local.md` — a full "detect an existing docs
  site (Docusaurus/MkDocs/Sphinx/VitePress) → launch it, or ask to create
  one" `/docs` skill, not yet built. This is the natural mechanism for
  turning the ontology into a **browsable doc site page**, so
  `/ontologize`'s diagram step should **reuse** its detect-or-create logic
  rather than hand-rolling a second one. Soft relation, not a hard
  dependency (see "Visual diagrams + doc-site offer" constraint below for
  how `/ontologize` degrades gracefully when `/docs` hasn't landed yet).
- This repo's own docs site already renders Mermaid natively —
  `docs/package.json` depends on `@docusaurus/theme-mermaid`, and
  `docs/docs/doctrine.md`/`playbook.md` already embed ```mermaid fences.
  GitHub, VS Code, and Obsidian also render Mermaid inline in plain
  markdown, which is why embedding the diagram directly in
  `.anchor/ontology.md` is viable as a baseline with zero extra
  infrastructure, independent of whether a doc site exists at all.
- Inventoried `.plans/**` (2026-08-23): no open or completed plan owns
  domain-model discovery or ontology documentation. Three **soft**, non-
  overlapping relations found:
  - `.plans/drafts/project-fleet-memory.local.md` — accumulates
    **operational** facts discovered *during* work (flaky tests, endpoint
    quirks) into an indexed per-fact memory store. `/ontologize` maps the
    **static** domain/entity model instead. Complementary, no shared file,
    no hard dependency.
  - `.plans/drafts/anchor-project-update-diff.local.md` — a future
    scaffolded-file diff/update mechanism. Once it lands, it should
    eventually account for `.anchor/ontology.md` too, but that's its
    problem to pick up later, not a blocker here.
  - `.plans/review-needed/dot-anchor-layout-and-release-skills.local.md` —
    if/when this lands, `.anchor/` stays the doctrine-dest regardless
    (already true today per `doctrine_dest()`); register scaffold paths
    under whatever the current layout is at execute time.

## Dependencies (detail)

| Plan | Relation |
|------|----------|
| `optimize-skill` (completed) | Soft — pipeline shape, checkbox-confirm UX, cap/defer pattern reused |
| `project-fleet-memory` (draft) | Soft — complementary (operational facts vs. static domain ontology); no shared file, no hard dependency |
| `anchor-project-update-diff` (draft) | Soft — future scaffold-diff mechanism should eventually cover `.anchor/ontology.md`; not a blocker now |
| `dot-anchor-layout-and-release-skills` (review-needed) | Soft — register scaffold paths under whatever `.anchor/` layout is current at execute time (already `.anchor/` today) |
| `docs-skill` (draft) | Soft — reuse its detect-or-create-docs-site logic for the doc-site offer when it has landed; `/ontologize` ships a minimal inline fallback (baseline Mermaid-in-markdown always works) so it is not blocked waiting on it |

**Depends on:** `none` — new product surface on top of the existing dual-use
scaffold mechanism, plan template, and draft doctrine; no prerequisite plan
must land first.

## Constraints

### Must be scaffold-installed, not repo-local (hard)

Same hard requirement as `/optimize`: this skill is useless if it only lives
in the Anchor repo. Ship as a genuine dual-use skill (`.claude/commands/
ontologize.md` + `.grok/skills/ontologize/SKILL.md`), registered in
`scripts/anchor.py`'s `PLATFORMS["claude"]["files"]` and `PLATFORMS["grok"]
["files"]` so `bin/anchor <project>` and `bin/anchor <project> --check`
install and keep it current in every scaffolded project.

### Soft model preference, no refuse gate

Unlike `/audit`'s hard frontier/reasoner-only gate, this is not
security-critical — but ontology *quality* compounds: a wrong category or
relationship quietly misleads every future agent that reads it, worse than a
missing standard `/optimize` would just re-flag next run. State
`Preferred models: mid, reasoner` (domain-understanding judgment benefits
from a stronger model) but never hard-block a `mid` session.

### Discovery is reading, not marker-grepping (hard)

`/optimize` checks for the *presence* of known marker files against a fixed
checklist — mechanical. This skill instead reads to understand: README, docs
entry points, top-level directory structure, domain-model files (models/
entities/schema/migrations), API route definitions, and any existing
glossary. There is no fixed "standards" table to check off; the discovered
entities/categories are themselves the output. Because this is inherently
more judgment-laden than `/optimize`'s presence checks, a human-reviewed
findings package before any write is **non-negotiable**, not just good
practice.

### Ontology artifact: one file, human-editable, never silently overwritten (hard)

- **Location:** `.anchor/ontology.md` (creates `.anchor/` if it doesn't
  exist — this skill does not require a full prior Anchor scaffold to run
  standalone). Single file for v1, matching the `.anchor/conventions.md`
  precedent; a later plan may split into `.anchor/ontology/` per-category
  files if real usage shows a project's ontology outgrowing one file — not
  designed for here.
- **Shape (default; see Open question 1):**
  - `## Overview` — one paragraph: what this project/system is, for a
    reader with zero context
  - `## Core entities` — table: name, category, one-line description
  - `## Relationships` — a **Mermaid diagram** (```mermaid fence — see the
    "Visual diagrams" constraint below) **plus** a short prose/table
    restatement of the same edges (e.g. "Order belongs-to User; Order
    has-many LineItems"). Diagram and prose stay in sync — never
    diagram-only, since not every viewer of a raw markdown file renders
    Mermaid (a plain `cat`/terminal read must still be usable)
  - `## Glossary` — canonical terms where drift is likely (e.g. "call it
    'Workspace', not 'Team'")
  - `## Open gaps` — categories identified but under-specified; this list
    is exactly the seed for the follow-up plans below
- **Create vs. update:** first run creates the file. A re-run reads the
  existing `.anchor/ontology.md`, discovers current structure fresh, diffs
  the two, and presents the diff for confirmation before writing — mirrors
  `anchor --check`/`--diff`/`--upgrade`'s respect for existing content.
  **Never** silently overwrite a file a human may have hand-corrected.

### Visual diagrams + doc-site offer (hard)

- **Baseline (always happens, zero extra infra):** every write of
  `.anchor/ontology.md` embeds a Mermaid diagram of the core entities and
  their relationships directly in the `## Relationships` section. Default
  diagram type is `flowchart`/`graph` (nodes = entities, labeled edges =
  relationships) — the same style already used throughout this repo's own
  doctrine docs. When the discovered domain looks more like a formal data
  model (clear primary/foreign-key-shaped relationships), prefer an
  `erDiagram` instead; this is a per-project heuristic choice by the
  executing model, not a hard rule. Mermaid renders natively in GitHub,
  Docusaurus (`@docusaurus/theme-mermaid`, already a dependency of this
  repo's own docs site), VS Code, and Obsidian, so this baseline needs no
  doc site to be useful.
- **Diagram size cap:** past roughly 20 entities in one diagram, split into
  a top-level **category** diagram (one node per category, not per entity)
  plus one Mermaid diagram per category in the corresponding follow-up
  section — mirrors the per-category granularity `## Open gaps` already
  uses. Never emit one unreadably dense graph.
- **Doc-site offer (confirm, never silent):** additionally **offer** to
  create/update a browsable doc site page presenting the ontology and its
  diagram(s):
  1. Detect an existing docs site first (Docusaurus/MkDocs/Sphinx/VitePress
     markers — reuse `/docs`'s detection table when that skill has landed
     by execute time; otherwise apply the same marker checks inline as a
     minimal fallback, without hand-rolling a second create-a-docs-site
     mechanism).
  2. If found: offer to mirror/update an ontology page there (e.g.
     `docs/docs/ontology.md` on Docusaurus) so it appears in the site's own
     navigation.
  3. If not found: offer to hand off to `/docs`'s create flow when
     available; if `/docs` has not landed yet, say so plainly and stop at
     the baseline (`.anchor/ontology.md` with its inline diagram) rather
     than inventing a parallel scaffold-a-docs-site mechanism.
  4. **Never** create or overwrite a docs site file without an explicit yes
     — same confirm discipline as every write this skill makes.

### Follow-up plans (hard, mirrors `/optimize`'s emit-plan rules)

Each entry under `## Open gaps` becomes **one** candidate follow-up plan
(not yet written): Goal = deepen/clarify that category; body states what's
currently known/unknown and any explicit question only a human can answer.
Present the full candidate list, checkbox-confirm a subset (same UX as
`/optimize`: prefer the platform's native multi-select ask; `--dry-run`
shows and writes nothing; `--write` skips confirm and writes all). Written
files: `.plans/drafts/ontology-<short-kebab>.local.md` (sticky `.local`),
shape from `anchor/templates/plan.md` only — no `Lane:`/`Status:`. Never
auto-promote, never auto-run `/work` on them.

### Optional `/anchor` integration (hard: opt-in only)

After a scaffold/reconfigure completes, `/anchor`'s Step 8 ("Creative
assistance") may **offer** running `/ontologize` next — phrased as a
suggestion, exactly like the existing `/local-models`/`/install-anchor`
offers there. Never auto-run it as part of scaffolding; a fresh project has
nothing ontology-worthy to discover yet in many cases, and the offer should
read as "want to build a domain map now?", not an implied requirement.

### Docs rule

The skill's docs page describes the shipped skill and its discovery method
only — never cites example project-specific ontology content (entity names,
categories) as if it were product roadmap or `.plans/` backlog.

## Conventions

Markdown skill in the house style of `/audit`/`/optimize` (usage table, hard
rules, confirm-before-write, `## Result`/`## How to verify`/
`## Deferred / concerns` footer). No new Python helper for v1 — discovery is
prose-guided reading, matching `/optimize`'s v1 decision to skip a scanner
framework.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Author `/ontologize` skill body: discovery procedure (README/docs/dir-structure/domain-model reading), `.anchor/ontology.md` schema **including the Mermaid diagram + size-cap rule**, create-vs-update diff flow, findings-package + confirm, follow-up-plan proposal + checkbox-confirm, `--dry-run`/`--write`/`--continue` flags, footer | `.claude/commands/ontologize.md` | Dry read-through against this repo (Anchor itself — entities like Plan, Skill, Fleet/Endpoint, MCP server) produces a sane candidate outline **and a readable Mermaid diagram**, not a fixed checklist rehash | mid |
| 2 | Grok twin, content parity (platform phrasing only) | `.grok/skills/ontologize/SKILL.md` | Same hard rules as step 1; frontmatter triggers on `/ontologize`, "build an ontology", "map the domain model", "what are the entities in this project", "diagram the relationships" | mid |
| 3 | Doc-site offer logic: detect existing docs site (reuse `/docs`'s marker table if landed, else inline fallback) → offer to mirror the ontology page there; offer to hand off to `/docs`'s create flow when none exists and it's available | `.claude/commands/ontologize.md`, `.grok/skills/ontologize/SKILL.md` | Dry read-through against this repo (has a Docusaurus site under `docs/`) correctly offers to mirror rather than create; against a project with no docs site and no `/docs` skill, correctly states the baseline-only fallback rather than inventing a scaffold | mid |
| 4 | Register both in scaffold distribution | `scripts/anchor.py` (`PLATFORMS["claude"]["files"]`, `PLATFORMS["grok"]["files"]`) | `bin/anchor <tmp-project> --dry-run` lists the new ontologize paths; `anchor --check` on an already-scaffolded fixture project installs it cleanly | mid |
| 5 | Optional final-step offer, phrased as opt-in suggestion | `.claude/commands/anchor.md`, `.grok/skills/anchor/SKILL.md` (Step 8 "Creative assistance") | Skill text reads as an offer, never an instruction to auto-run; matches existing `/local-models`/`/install-anchor` offer pattern exactly | small |
| 6 | Docs mirror + overview row + mermaid chooser branch | `docs/docs/skills/ontologize.md`, `docs/docs/skills/overview.md` | `npm run build` (docs) exits 0; overview table lists `/ontologize`; chooser has a reachable branch | small |
| 7 | CHANGELOG via `/commit-prep` when shipping | `CHANGELOG.md` | `/commit-prep` run is green | small |
| 8 | Smoke: run skill instructions against this Anchor checkout with `--dry-run`; confirm discovery identifies genuine top-level entities (Plan, Skill, Fleet/Endpoint, MCP server, ...) without inventing fictional ones, the emitted Mermaid diagram is syntactically valid and readable, the doc-site offer correctly detects this repo's Docusaurus site, and follow-up-plan proposals are reasonable in number | (no product commit required for smoke notes) | Findings package non-empty, entities recognizably map onto this repo's actual structure, diagram renders without Mermaid syntax errors, zero files written under `--dry-run` | mid |

## Risks

| Risk | Mitigation |
|------|------------|
| Skill only ships inside Anchor's own repo, never reaches dependent projects | Step 4 non-optional; `Done when` requires scaffold registration verified via `--dry-run`/`--check`, not just file existence |
| A wrong category/relationship compounds into every future agent's mental model of the project | Soft `mid, reasoner` preference (not hard-gated, but stated); mandatory human-reviewed findings package before any write, same discipline as `/optimize` |
| Silently overwriting a human-hand-corrected `ontology.md` | Create-vs-update flow always diffs against the existing file and confirms before writing |
| Skill floods `drafts/` with too many low-value follow-up plans | Cap + checkbox confirm + `--dry-run`, same pattern as `/optimize` |
| Divergence from `/draft`/plan-template shape for follow-up plans | Emit plans from `anchor/templates/plan.md` fields only |
| Confusion with `project-fleet-memory` (operational facts) or `anchor-project-update-diff` (scaffold file diffing) | Both noted as soft/complementary in Context read; no shared file ownership between them |
| Mermaid diagram becomes an unreadable wall of nodes on a large/complex project | Size cap (~20 entities) triggers a category-level diagram plus per-category sub-diagrams instead of one dense graph |
| Doc-site offer hand-rolls a second "create a docs site" mechanism, diverging from `/docs` once that skill lands | Reuse `/docs`'s detection table and create flow when available; ship only a minimal marker-check fallback otherwise, never a competing scaffold path |

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed (e.g. whether the ontology should eventually
  split into a directory) → human
- Disagreement on the artifact schema (entities/categories/relationships
  shape) → human survey once; default schema above stands unless corrected

## Done when

- Dual-use `/ontologize` skill exists (Claude command + Grok skill) with
  parallel content.
- **Registered in `scripts/anchor.py`** for both `claude` and `grok`
  platform file lists, verified to install via `bin/anchor <project>
  --dry-run` and reconcile via `--check` on an already-scaffolded fixture
  project.
- Skill discovers candidate entities/categories/relationships by reading
  README/docs/directory-structure/domain-model files (not a fixed marker
  checklist), writes or updates `.anchor/ontology.md`, and on a re-run never
  writes without first diffing against the existing file and confirming.
- `.anchor/ontology.md` always includes a Mermaid diagram of entities and
  relationships alongside the prose restatement; diagrams past ~20 entities
  split into a category-level diagram plus per-category sub-diagrams.
- Skill detects an existing docs site (reusing `/docs`'s table when
  available) and **offers** — never silently performs — mirroring the
  ontology page there, or handing off to `/docs`'s create flow when none
  exists; degrades to the baseline in-file diagram with a stated fallback
  message when `/docs` is unavailable.
- Findings package + confirm gate before any write; `--dry-run` writes zero
  files; `--write` skips confirm.
- Follow-up "deepen this category" candidates proposed via checkbox
  confirm, written only to `.plans/drafts/ontology-*.local.md`.
- `/anchor` base skill offers `/ontologize` as an opt-in final step
  (phrased as a suggestion, never auto-run).
- Docs page + overview row + mermaid chooser updated; docs build green;
  `/commit-prep` green.
- Smoke `--dry-run` against this Anchor checkout produces a recognizable,
  non-fictional entity outline, a syntactically valid Mermaid diagram, and a
  correct doc-site detection (finds this repo's Docusaurus site), all
  without writing any file.

## Open questions (for promote / first execute)

1. **Artifact schema** — defaulting to a single `.anchor/ontology.md` with
   `## Overview` / `## Core entities` (table) / `## Relationships` /
   `## Glossary` / `## Open gaps`. Confirm this is the right shape versus a
   lighter free-form doc, or something heavier (e.g. a small structured
   YAML/JSON alongside the prose for machine consumption). Current plan:
   markdown-only for v1, matching `conventions.md`'s own style — an agent
   reading `.anchor/*` already expects prose, and a structured export can be
   a later addition if something needs to consume it programmatically.
2. **Name** — user specified "ontologize" explicitly; keeping `/ontologize`
   (alternatives considered and rejected: `/map-domain`, `/model` — too
   generic, collides conceptually with ML "model").
3. **Follow-up plan Assignee** — should each follow-up plan default to
   `Assignee: ai` (agent researches deeper via more reading) or sometimes
   `Assignee: human` (when the gap is a judgment call only a person can
   resolve, e.g. "is Account the same thing as Organization here?")? Current
   plan: infer **per-candidate** at proposal time — a gap that's "we haven't
   looked at this directory yet" is agent-doable; a gap that's "these two
   names might mean the same thing, please disambiguate" is human-owned.
   Mirrors `/draft`'s own Assignee guidance rather than inventing a new
   rule. First execute may need to refine the heuristic.
4. **`/anchor` offer timing** — should the offer in Step 8 ask every time,
   or skip asking when the user already said something like "just scaffold
   everything, no extra questions"? Current plan: always offer/ask, never
   silently run — matches `/anchor`'s existing conservative default for
   every other follow-on skill it mentions there.
5. **Doc-site offer vs. `docs-skill` dependency** — should the doc-site
   mirroring step (Step 3) be deferred entirely until `docs-skill` ships
   (cleaner, no duplicated detection logic, but blocks a real user-visible
   part of this plan indefinitely on an unrelated, unscheduled draft), or
   ship now with the minimal inline marker-check fallback described above
   (available immediately, small risk of a short-lived logic duplication
   until `docs-skill` lands and this skill is updated to delegate to it)?
   Current plan: ship now with the fallback — matches this repo's general
   bias toward soft relations over hard blocking dependencies when a
   baseline can stand on its own (the Mermaid-in-markdown diagram already
   delivers the core "make relationships visible" ask without a doc site
   at all).
