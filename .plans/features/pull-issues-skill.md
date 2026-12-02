# Plan: `/pull-issues` skill — upstream issue queues → draft plans

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work.
     Human promotes to features/ when scoped for implementation. -->

- **Value:** high
- **Priority:** P2
- **Slug:** pull-issues-skill
- **Preferred models:** mid, reasoner, coding-agent
- **Depends on:** upstream-config-scaffold
- **Release:** external-backends

## Progress
- [ ] Step 1: Skill contract + adapter interface (provider-agnostic)
- [ ] Step 2: Implement github / gitlab / drupal_org / rss fetch adapters
- [ ] Step 3: Dedupe vs `.plans/**` + draft plan emitter
- [ ] Step 4: Dual-use skill files + `anchor.py` PLATFORMS registration
- [ ] Step 5: Docs page + overview row + CHANGELOG
- [ ] Step 6: Manual smoke on a GitHub project and a Drupal module
- [ ] Done when holds

## Goal

Ship a **dual-use** skill **`/pull-issues`** that reads a project’s upstream issue queue config (`.anchor/upstream.yaml`, with ad-hoc detection fallback), fetches **open** upstream issues from **any supported provider**, and writes matching **private draft plans** under `.plans/drafts/` so `/work` / humans can fix them later — without assuming the project is a Drupal module.

## Context read

- Motivating run: Clip module open queue had one actionable issue (#3596322 D12 compatibility) → draft in the *project* `.plans/`; this skill generalizes that workflow into Anchor
- Nearest analogs: `/optimize` and `/audit` (scan → findings → checkbox → write plans only; never auto-`/work`); packaging from completed `optimize-skill` / `audit-skill`
- Config foundation: draft sibling **`upstream-config-scaffold`** (`.anchor/upstream.yaml` schema + scaffold detect) — **hard dependency**
- Soft-related: `linear-plans-backend` (review-needed) — Linear as *where plans live*; this skill *imports* tracker issues *into* filesystem drafts. Do not conflate.
- Soft-related: `docs-skill` / `promote-skill` drafts — dual-use packaging pattern only
- Scaffold registration: `scripts/anchor.py` `PLATFORMS["claude"|"grok"]["files"]`
- House skill naming: short verbs (`/work`, `/draft`, `/optimize`). Prefer **`/pull-issues`** over `/anchor-pull-issues` (optional alias in frontmatter description for discoverability). Confirm at implement time if operator insists on the longer name.
- Inventoried `.plans/**` (2026-09-06): no open plan owns “pull upstream issues into drafts”

## Depends on (detail)

| Plan | Relation |
|------|----------|
| **`upstream-config-scaffold`** | **Hard** — config schema, detection helpers, scaffold write-once. Skill may call the same `detect_upstream` when the YAML is missing, but must not invent a second schema. |
| `optimize-skill` / `audit-skill` (completed) | Soft — pipeline UX (dry-run / checkbox / `--write`) |
| `linear-plans-backend` | Soft — different problem; mention in docs “not a plans backend” |

## Constraints

### Abstract providers (hard)

Skill talks to queues through a small **adapter interface** (fetch open issues → normalized records). v1 adapters:

| Provider | Fetch approach (v1) | Notes |
|----------|---------------------|-------|
| `github` | GitHub Issues REST/GraphQL or unauthenticated HTML/Atom where enough; prefer API when `GITHUB_TOKEN` / `GH_TOKEN` present | Public repos must work without token (rate-limited OK with clear error) |
| `gitlab` | GitLab Issues API or project issues Atom; `GITLAB_TOKEN` optional | Works for gitlab.com; self-hosted via full `url` |
| `drupal_org` | Project issues RSS (`/project/issues/rss/<name>?status=Open`) + optional HTML enrichment | No Drupal-specific *behavior* beyond this adapter |
| `rss` | Generic Atom/RSS parse | Escape hatch |
| `custom` | Print URL + instruct human / stop unless `--paste` | No silent scrape of arbitrary HTML in v1 |

Normalized issue record (minimum): `id`, `title`, `url`, `status`, `priority` (optional), `category`/`type` (bug/feature/task/… if known), `updated`, `summary` (truncated body).

### Plans-only, human-gated (hard)

Mirror `/optimize`:

```text
resolve project → load .anchor/upstream.yaml (else detect_upstream / ask URL)
  → fetch open issues → normalize → dedupe against .plans/**
  → present findings table → checkbox confirm (or --dry-run / --write)
  → write chosen items as .plans/drafts/<slug>.local.md → stop
```

- **Never** implement product fixes in this skill.
- **Never** auto-promote to `bugs/`/`features/` unless explicit `--to bugs|features` (same opt-in spirit as `/optimize`).
- **Never** start `/work`.
- Default filename: sticky **`*.local.md`** under `drafts/`.
- Cap new plans per run (`defaults.max_new_plans` / `--max`); remainder → `--continue`.

### Deduping (hard)

Skip writing when an existing plan (any lane) already references the same upstream URL or a stable key (`upstream:<provider>:<id>` in Context / a `## Upstream` footer). Matching on slug alone is insufficient. Closed upstream issues: do not draft; optionally note “N closed skipped.”

### Plan body quality (hard)

Each emitted plan must follow `anchor/templates/plan.md` (no `Lane:`/`Status:`): Goal, Context (with upstream URL), Constraints, Steps (actionable against *this* repo), Done when, Preferred models tier guess (bug → mid/reasoner; chore → small/mid). Include:

```markdown
## Upstream
- Tracker: <provider>
- Issue: <url>
- Id: <id>
```

so later dedupe and humans can find the source.

### Auth & safety (hard)

- Tokens only from environment / existing `gh` auth — never write tokens into `.anchor/upstream.yaml`.
- Do not fetch or store other users’ private issue bodies beyond what’s needed for the draft; respect robots/ToS of the host.
- Cloudflare / bot walls (e.g. some d.o HTML): prefer RSS/API; on failure report remediation, don’t fake success.

### Scaffold install (hard)

Dual-use, same as `/optimize`:

- `.claude/commands/pull-issues.md`
- `.grok/skills/pull-issues/SKILL.md`
- Registered in both `PLATFORMS` file lists in `scripts/anchor.py`
- Docs: `docs/docs/skills/pull-issues.md` + overview table + mermaid chooser branch
- CHANGELOG on ship; existing projects pick it up via `/anchor --upgrade`

### Out of scope

- Closing / commenting on upstream issues from the skill (follow-up)
- Bidirectional sync / watching (soft: `event-driven-plan-watchers`)
- Using Linear/Jira *as* `.plans` backend (`linear-plans-backend`)
- Auto-implementing upstream patches/MRs

## Conventions

Skill markdown house style (usage table, hard rules, Result / How to verify / Deferred footer). Python helpers optional under `scripts/` (e.g. `upstream_fetch.py`) reusable by fleet later; adapters as plain functions/classes with a narrow protocol. PHP/Drupal is **one adapter**, not the skill’s worldview.

## Usage (target)

| Invocation | Behavior |
|------------|----------|
| `/pull-issues` | Use `.anchor/upstream.yaml` or detect → fetch → confirm → draft plans |
| `/pull-issues <path>` | Run against that project root |
| `/pull-issues --dry-run` | Findings only; zero plan files |
| `/pull-issues --write` | Write all presented candidates |
| `/pull-issues --to drafts` | Default lane (explicit) |
| `/pull-issues --to bugs` / `--to features` | Opt-in ready lane |
| `/pull-issues --url <queue-url>` | Override / one-shot without config file |
| `/pull-issues --provider github\|gitlab\|drupal_org\|rss` | Force adapter when URL is ambiguous |
| `/pull-issues --continue` | Resume capped backlog |
| `/pull-issues --max N` | Cap new drafts this run |

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | After `upstream-config-scaffold` lands (or in parallel against its drafted schema), write adapter protocol + dry-run CLI or library entrypoint that prints normalized JSON for one fixture URL per provider | `scripts/upstream_fetch.py` (name flexible), tests with recorded fixtures | `pytest` offline fixtures green | mid |
| 2 | Implement four v1 adapters with fixtures (GitHub public repo, GitLab public project, Drupal.org RSS, generic RSS); document token env vars | same + `tests/fixtures/upstream/…` | Each adapter returns ≥0 issues without network in fixture mode; live smoke optional behind mark | mid |
| 3 | Dedupe + plan emitter writing `anchor/templates/plan.md`-shaped `.local.md` drafts; bug-vs-feature inference for `--to` | emitter module + tests | Given two fake issues + one existing plan with same Upstream URL → only one new file | mid |
| 4 | Author dual-use skill markdown (Claude + Grok) matching `/optimize` UX; register in `PLATFORMS`; proactive-skill one-liner eligible | `.claude/commands/pull-issues.md`, `.grok/skills/pull-issues/SKILL.md`, `scripts/anchor.py` | `anchor --check` on a throwaway tree lists the new skill files | mid |
| 5 | Docs page + overview + CHANGELOG | `docs/docs/skills/pull-issues.md`, `overview.md`, `CHANGELOG.md` | Docs describe shipped skill only; no backlog dump | small |
| 6 | Manual smoke: (a) GitHub-backed sample repo (b) Drupal module with `.anchor/upstream.yaml` pointing at d.o — `--dry-run` then one confirmed draft | (manual) | Draft cites Upstream URL; second run dedupes | mid |

## Risks
- **Host bot-walls / unstable HTML → mitigation:** RSS/API first; fixtures for CI; clear FAILED output.
- **Issue spam / automated bot issues → mitigation:** present table with author/type; human checkbox; optional later filter for known bots.
- **Huge queues → mitigation:** `--max`, open-only default, rank by updated/priority when available.
- **Schema drift vs config plan → mitigation:** hard **Depends on** `upstream-config-scaffold`; import shared detect/schema constants, don’t fork YAML shape.
- **Name bikeshed `/pull-issues` vs `/anchor-pull-issues` → mitigation:** ship `/pull-issues`; mention alias in description; one human confirm if desired before merge.

## Escalation triggers
- Private monorepo needs GitHub App / complex auth → separate plan
- Want auto-comment upstream when plan completes → separate plan
- Adapter for Jira/Linear *import* (not plans-backend) requested → new provider plan, don’t inflate v1

## Done when
- `/pull-issues` exists as dual-use Claude command + Grok skill and is registered in `scripts/anchor.py` for both platforms.
- `.anchor/upstream.yaml` (from dependency plan) is the primary config input; `--url` / detect fallback work when file absent.
- At least **github**, **gitlab**, **drupal_org**, and **rss** adapters pass offline fixture tests.
- Confirmed runs write only checkbox-selected (or `--write`) drafts with `## Upstream` metadata; dry-run writes nothing.
- Re-run dedupes against existing `.plans/**` by upstream URL/id.
- Docs + CHANGELOG describe the shipped skill; skill never implements fixes or promotes without explicit `--to` / human `/draft --promote`.
