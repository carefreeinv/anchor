# Plan: `/optimize` surveys server/infra tooling preference (Ansible, Kubernetes, …)

- **Value:** medium
- **Priority:** P2
- **Slug:** optimize-server-tooling-survey
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none

## Refresh 2026-12-01
- Both this plan and `optimize-docs-audience-standards` extend `/optimize` (`optimize.md`): land one, rebase the other. This plan is a scan-detected candidate family; the other is a survey question — keep the two mechanisms separate.

## Progress
- [ ] Step 1: Define the deployable-project applicability signal
- [ ] Step 2: Insert the survey step into the pipeline (new §2a) + renumber
- [ ] Step 3: Add "Infra / server tooling" row to the baseline checklist, gated by the survey answer
- [ ] Step 4: Wire survey answer → candidate flavor (Ansible/K8s/Compose/Terraform/Other/None)
- [ ] Step 5: Add `--no-tooling-survey` flag + non-interactive fallback behavior
- [ ] Step 6: Update emit-plan template guidance for infra-tooling candidates
- [ ] Step 7: Mirror to `.grok/skills/optimize/SKILL.md`
- [ ] Step 8: Update `docs/docs/skills/optimize.md`
- [ ] Step 9: CHANGELOG + `/commit-prep`
- [ ] Done when holds

## Goal

Teach `/optimize` to ask a **survey question** — not a scan — about which
server/infra tooling (Ansible, Kubernetes, Docker Compose, Terraform, other,
or none) the project should use, since that choice is project- or
company-specific knowledge no repo scan can infer, then use the answer to
shape any infra-tooling candidates it proposes.

## Context read

- `.claude/commands/optimize.md` — the shipped skill. Section 2 detects
  project type(s); section 3 builds a **standards** checklist (objective,
  scan-verifiable: `robots.txt`, `LICENSE`, etc.); section 5 ranks/caps at 10;
  section 7 does a checkbox confirm of which candidates to write. Hard rule 5:
  never implement, propose only. Hard rule 1: soft model preference, no
  refuse gate — must stay usable by `small`/`mid`.
- `.grok/skills/optimize/SKILL.md` — dual-surface mirror of the same body
  (frontmatter differs; body must not diverge beyond it).
- `docs/docs/skills/optimize.md` — docs mirror of the shipped skill.
- `.plans/drafts/optimize-docs-audience-standards.local.md` — a sibling draft
  also adding a category to `optimize.md` (docs audience structure). Touches
  the same file but a different section/category; soft overlap only, not a
  hard dependency — flagged under Risks so both executors coordinate on
  section numbering when they land.
- `CLAUDE.md` — docs describe shipped state; `/optimize` proposes plans and
  never implements.

## Dependencies (how to fill)

Inventoried `.plans/**` (all lanes). No other draft/ready/in-progress plan
adds a tooling-preference survey to `/optimize`. `optimize-docs-audience-standards.local.md`
touches the same file (different category) — soft overlap, not a hard
dependency (see Risks). No blocking dependency found; **Depends on: none**.

## Constraints

### C1 — This is a survey, not a scan
Every other `/optimize` category is **detected** (file presence/absence). Infra
tooling choice is **not** something a scan can adjudicate — a missing
`ansible/` directory doesn't mean the project *should* use Ansible. The skill
must ask, not infer, and must accept "none of these" as a first-class, silent
answer (no candidate emitted, no re-nagging within the same run).

### C2 — Applicability gate (don't ask pure libraries/docs sites)
Only ask on projects with a plausible server/deployment surface: a web
app/service, a CLI that runs as a long-lived daemon, or a repo that already
has partial infra signals (a `Dockerfile`, `docker-compose.yml`, `k8s/`,
`ansible/`, `terraform/`, `Procfile`, or a deploy config for a PaaS). Do not
ask on a pure library, a docs-only site, or a one-shot script tool.

### C3 — Never blocks non-interactive runs
`--write` still means "skip the checkbox *confirm*", not "skip the survey" —
the survey changes *what* gets proposed, so it must run first when the
session is interactive. In a non-interactive/headless invocation (no ask-UI
available), skip the survey silently and note it in the footer
("tooling survey skipped — non-interactive") rather than hanging.

### C4 — Preserve the existing pipeline shape
This is one new step (survey) feeding one new checklist category (infra
tooling), not a parallel pipeline. Ranking, cap-at-10, checkbox confirm, and
emit-plan mechanics are unchanged; only the checklist's inputs and one new
category are added.

### C5 — Honest labeling
Whatever tool the user names is a **preference**, not a detected standard —
any infra-tooling candidate carries `(from tooling survey — project
preference, not a detected standard)` in the findings package, distinct from
the existing `(emerging — verify still current)` tag (which means "we're not
sure this is common practice yet"). Don't conflate the two labels.

## Conventions

Anchor skill authoring: doctrine as prose + tables, dual surface
(`.claude/commands/optimize.md` and `.grok/skills/optimize/SKILL.md` sharing
one body, differing only in frontmatter and the two known divergences
`diff`-confirmed today: the Grok-tier note in hard rule 1, and
`ask_user_question` vs "platform's native multi-select ask UI" in section 7).
Docs page mirrored under `docs/docs/skills/`. Match the existing table idiom
in `optimize.md` exactly. Use `AskUserQuestion`-style multiSelect semantics
for the survey, matching section 7's existing "prefer native checkbox ask UI"
convention.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Define the applicability signal from C2 as a table row/bullet: what counts as "plausible server/deployment surface" vs. what's excluded (pure library, docs-only, one-shot script) | `.claude/commands/optimize.md` §2 | Signal list is concrete enough that a `pyproject.toml`-only CLI tool and a Flask app get opposite answers | mid |
| 2 | Insert a new pipeline step **between** current §2 (detect project type) and §3 (build checklist): "Survey server tooling preference" — runs only when Step 1's signal fires; presents a multiSelect survey framed as gathering the operator's/company's tooling preference (explicitly: "some projects have their own tooling conventions — this isn't a gap we detected"), options **Ansible, Kubernetes, Docker Compose, Terraform, Other (free text), None / already handled**; renumber all following `## N.` headers (old §3→§4 … old §9→§10) and every in-body cross-reference (e.g. "section 3 baseline checklist", "section 5" in the docs-audience draft's own future edit — leave a note, don't fix that draft) | same file, pipeline order block, hard rule 3 | New step appears once, in order; no stale "section N" reference left pointing at the wrong heading | mid |
| 3 | Add one row to the (renumbered) baseline checklist table: `Infra / server tooling` → check for the chosen tool's markers (`ansible/`, `playbook*.yml` for Ansible; `k8s/`, `*.yaml` with `apiVersion:`/Helm `Chart.yaml` for Kubernetes; `docker-compose.yml`/`compose.yaml` for Compose; `*.tf`/`terraform/` for Terraform) present/missing/weak (e.g. a lone `Dockerfile` but no compose/orchestration) | same file, checklist section | Row present; matches surrounding idiom; three states defined per C1 | mid |
| 4 | Wire the survey answer into candidate generation: selected tool(s) with missing/weak markers become one candidate each, tagged per C5; **"None"** selected → suppress the whole category for this run (no candidate, not even as a deferred/backlog item); **"Other"** → free-text tool name flows into the candidate title, tagged `(emerging — verify still current)` **in addition to** the C5 preference tag since it's also not a checklist-verified standard | same file, checklist + ranking sections | A "None" answer yields zero infra-tooling candidates; an "Ansible" answer with no `ansible/` dir yields exactly one, correctly tagged | mid |
| 5 | Add `--no-tooling-survey` to the Usage table (skip the survey outright, e.g. for scripted/headless runs) and state the non-interactive fallback from C3 in the pipeline-order block | same file, Usage table + pipeline order | Flag documented; non-interactive behavior stated once, not scattered | mid |
| 6 | Update the "Emit plans" section 8 (renumbered) plan-body template guidance: an infra-tooling candidate's body must name the operator's chosen tool and carry the C5 tag alongside `(emerging)` if applicable | same file, emit-plans section | Template guidance shows the tag placement | mid |
| 7 | Mirror the full change to the Grok surface, preserving the two known existing divergences (frontmatter, Grok-tier note, `ask_user_question` wording) and changing nothing else differently | `.grok/skills/optimize/SKILL.md` | `diff` of the two bodies shows no new divergence beyond the two pre-existing ones | mid |
| 8 | Update the docs page for `/optimize` to describe the survey step, the applicability gate, and `--no-tooling-survey` | `docs/docs/skills/optimize.md` | `npm run build` in `docs/` succeeds | mid |
| 9 | CHANGELOG entry under Changed; blog only if `/commit-prep`'s gate says so | `CHANGELOG.md` | `/commit-prep` green | mid |

## Risks

- **Section-renumbering collision with `optimize-docs-audience-standards.local.md`** —
  that sibling draft also edits `optimize.md` by section number. Whichever
  plan lands second must re-check its own section references against the
  merged file rather than trusting its own draft's numbering. Noted here and
  should be noted symmetrically in that draft when either ships first.
- **Survey fatigue** — asking on every full-scan run of a deployable project
  could annoy repeat users. C1's "None answer suppresses for this run" only
  covers one run; whether to persist the answer across runs (e.g. a marker
  file) is explicitly **not** in scope here — see Deferred.
- **Conflating C5's two tags** — a preference-sourced candidate that is also
  unverified-as-common-practice needs both tags, not one collapsing into the
  other; Step 4's verify step exists specifically to catch this.
- **Over-asking on ambiguous projects** — a repo with only a `Dockerfile` and
  no clear service framework sits at the edge of C2's signal; Step 1 must
  give a concrete enough test that this doesn't become a judgment call made
  differently each run.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step looks overqualified for its assigned tier → downgrade instead

## Done when

- `.claude/commands/optimize.md` has a new pipeline step presenting the
  server/infra-tooling survey, gated by the C2 applicability signal, before
  the checklist is built
- The baseline checklist has an `Infra / server tooling` row driven by the
  survey answer, with present/missing/weak states defined
- A "None" survey answer yields zero infra-tooling candidates for that run
- `--no-tooling-survey` is documented in the Usage table; non-interactive
  fallback behavior is stated
- Candidates sourced from the survey carry the C5 preference tag (and the
  existing `(emerging)` tag when the tool is "Other")
- `.grok/skills/optimize/SKILL.md` body matches the Claude surface (modulo
  the two pre-existing documented divergences)
- `docs/docs/skills/optimize.md` documents the survey and the flag; docs
  build clean
- `/commit-prep` run clean before commit

---

## Result
_(filled by executor)_

## How to verify
_(filled by executor)_

## Deferred / concerns

- **Persisting the tooling answer across `/optimize` runs** (so the operator
  isn't asked every time) is out of scope. It would need a small state marker
  somewhere under the project (or `.plans/`) and a policy for staleness/change
  of mind — worth its own draft if repeat-run fatigue turns out to matter in
  practice.
- **Auto-generating the actual tooling scaffold** (an Ansible playbook skeleton,
  a Helm chart, a `docker-compose.yml`) is explicitly not this skill's job per
  hard rule 5 — `/optimize` only ever proposes a plan; a *future* plan (written
  by this skill) would do the scaffolding work, likely reusing `/deploy`'s or
  `/anchor`'s existing tooling-detection conventions if any overlap exists
  there — not audited in this draft.
