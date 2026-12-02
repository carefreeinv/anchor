# Plan: `/deploy` monitors GitHub Pages deploy success via `gh`

- **Value:** low
- **Priority:** P3
- **Slug:** deploy-gh-pages-status-monitor
- **Preferred models:** small, mid
- **Depends on:** none

## Refresh 2026-12-01
- Edits `deploy.md`, which `anchor-doctrine-brevity-audit` also trims (353 lines today); keep additions small and land one before rebasing the other.

## Goal

When `/deploy` detects a Band B GitHub Pages workflow and `gh` is on PATH and
authenticated, it watches the triggered run to completion and folds the
Pages deployment URL + status into the existing verify/footer steps — instead
of stopping at "push succeeded."

## Context read

- `.claude/commands/deploy.md` — Band B table (`.github/workflows/*` with
  `pages` jobs → "push the deploy branch... watch the run when the CLI
  allows (`gh run watch`) and report its conclusion"), step 5 "Verify", step
  7 "Footer"
- `.github/workflows/deploy-docs.yml` (this repo's own Pages workflow —
  `configure-pages` / `upload-pages-artifact` / `deploy-pages`, `pages:
  write, id-token: write`, `environment: github-pages`) — concrete fixture
  for detection + the `page_url` output this plan surfaces
- `docs/docs/skills/deploy.md` — public-facing mirror of the skill; must stay
  in sync if behavior changes

## Dependencies (how to fill)

Inventoried all lanes (drafts, bugs, features, in-progress, ambiguous,
blocked, completed) 2026-07-26 for "pages", "gh run", "deploy-pages",
"github pages" — no hits. `/deploy` itself already shipped (commit `81f16a0`)
and already names `gh run watch` as the Band B mechanism in prose; this plan
only makes that concrete and Pages-specific. No blocking dependency.

## Constraints

- `gh` is optional. When absent or unauthenticated, `/deploy` keeps today's
  behavior exactly (push = done, no watch, no new failure mode). Detect with
  `command -v gh` and `gh auth status`; never install or prompt to log in.
- Read-only: `gh run watch`, `gh run view`, `gh api` GET calls only. Never use
  this monitor to retry, cancel, or re-dispatch a run — that stays out of
  scope per the skill's existing "no destructive infra actions" rule.
- Only activates for the Band B *GitHub Pages* case specifically (workflow
  has a `pages: write` permission or a `deploy-pages`/`configure-pages` step
  and a `github-pages` environment) — not a blanket "watch every CI push."
  Generic Actions deploys keep the current best-effort `gh run watch` prose
  behavior unchanged.
- Must not change Hard rules 1–7 in `deploy.md`; this is additive to step 2
  (detect) and step 5 (verify), not a new pipeline stage.
- Respect `--dry-run` (print that it *would* watch the run, don't watch) and
  `--yes` (still watches; watching isn't the confirm gate).

## Conventions

Markdown skill/command doctrine (Python not involved — `/deploy` is a
prompted skill, not a script). Docs mirror repo files: update
`docs/docs/skills/deploy.md` alongside `.claude/commands/deploy.md`.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Band B detection: identify the GitHub-Pages-shaped workflow specifically (permissions `pages: write` + `deploy-pages`/`configure-pages` step) vs. generic Actions deploy | `.claude/commands/deploy.md` §2 Band B | Manual run against this repo's own `deploy-docs.yml` correctly flags "GitHub Pages" | small |
| 2 | After push, when `gh` present + authenticated: run `gh run watch` (or poll `gh run view --json status,conclusion,url` if `watch` unsupported) for the triggered run; on `success` extract the Pages `page_url` via `gh api` or the run's job output | `.claude/commands/deploy.md` §4 step 4, §5 Verify | Dry run against `deploy-gh-pages-status-monitor` itself: docs push on this repo (or a scratch fork) shows watched run + resolved URL in output | mid |
| 3 | Fold result into Verify (URL + status alongside the existing `curl` check) and Footer (append "Pages run: <url> — <conclusion>") | `.claude/commands/deploy.md` §5, §7 | Footer includes the run URL/conclusion line only when `gh` path was taken; absent otherwise | small |
| 4 | Failure path: `gh` reports `failure`/`cancelled` → `/deploy` reports it as a failed deploy per existing Verify rule ("Failed verification is a failed deploy") and offers the existing `--rollback` path; do not add new rollback logic | `.claude/commands/deploy.md` §5, §6 | Simulated failing run (or documented walkthrough) ends in the same failed-deploy report shape as any other failed Verify | small |
| 5 | Docs mirror + no-`gh` regression check | `docs/docs/skills/deploy.md` | Docs page matches command file; a run with `gh` absent/unauthenticated reproduces byte-identical today's-behavior output | small |

## Risks

- `gh run watch` blocks until the run finishes, which can be slow for a big
  docs build → treat like any other long-running deploy step already in the
  skill (stream/summarize per §4.4); no new timeout mechanism needed since
  none exists for other Band B paths today.
- Misdetecting a non-Pages Actions deploy as Pages and watching/reporting a
  URL that doesn't exist → keep the Pages-specific marker check (permissions
  + `deploy-pages` step) strict; generic Band B deploys must fall through to
  today's unchanged prose behavior.
- `gh api` shape for the Pages URL can vary by repo visibility/settings →
  prefer the `environment.url` already exposed on the deployment job (visible
  in this repo's own workflow output) over guessing a URL pattern.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step looks overqualified for its assigned tier → downgrade to smaller/local model

## Done when

- `/deploy` on a repo with a GitHub-Pages-shaped Band B workflow and `gh`
  present+authenticated watches the triggered run and reports its conclusion
  and Pages URL in Verify + Footer.
- Same repo with `gh` absent or unauthenticated behaves byte-identical to
  today (no new output, no new failure mode).
- A failing watched run surfaces through the existing "failed verification =
  failed deploy" path, not a new one.
- `.claude/commands/deploy.md` and `docs/docs/skills/deploy.md` agree.

---

## Result

## How to verify

## Deferred / concerns

- Low priority: today's prose ("watch the run when the CLI allows... report
  its conclusion") already gestures at this; this plan just makes the
  GitHub-Pages case concrete and gives it a URL. Worth doing whenever
  `/deploy` work is next picked up, not urgent on its own.
