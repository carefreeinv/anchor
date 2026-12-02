# Plan: per-project toggle to auto-track drafts on promote

- **Value:** medium
- **Priority:** P2
- **Slug:** auto-track-on-promote
- **Preferred models:** mid, Claude Sonnet 5, Grok 4.5
- **Depends on:** none
- **Release:** external-backends
- **Outdated:** 2026-09-23 — **mechanism obsoleted by `cli-driven-plan-platform`.** This toggles a promote-time rename of `<slug>.local.md` to a tracked `<slug>.md`. Under `plan-folders-structured-sidecars` a plan is a *directory* and the suffix moves to it (`<slug>.local/`), so the file rename this plan automates no longer exists. The **intent** — a per-project toggle deciding tracked-vs-private at promote time — is still wanted; retarget it at the folder suffix before executing, or fold it into the CLI's `draft --promote` verb.

## Refresh 2026-12-01
- **Promotion goes through one helper.** `anchor draft --promote` (`op_draft_promote` / `infer_ready_lane` in `scripts/anchor_ops.py`) is the only promote implementation; `promote-skill`, `auto-track-on-promote` and `work-ask-promote-unpromoted-draft` all call it. The `.local.md`→`.md` conversion toggle lives inside that helper so the other two inherit it. Tracked plans are now allowed in this repo, so no repo-specific exception is needed.

## Goal

Let a user set a per-project config toggle so that `/draft --promote` (Claude
and Grok) auto-converts a `.local.md` draft to a tracked `.md` file when it's
promoted, while fresh drafts still always default to `.local.md` — i.e. the
toggle changes what happens **at promote time only**, not draft creation.

## Context read

- `.claude/commands/draft.md`, `.grok/skills/draft/SKILL.md` (canonical; Grok's
  `platforms/grok-build/commands/draft.md` is a thin pointer to the canonical
  file) — both currently state **"`.local` is sticky"**: promote and later
  agent lane moves must keep the same basename, `.local.md` included; only a
  human manual rename can currently make a local plan tracked
- `docs/docs/skills/draft.md` — public doc mirror of the same sticky rule
- `.plans/README.md` — naming section (`*.local.md` gitignored via
  `.plans/.gitignore`), "Fresh drafts default to `<slug>.local.md`" line,
  Write/promote/finish table
- `scripts/anchor.py` — existing precedent for a per-project settings toggle:
  `--set-orchestrator <token>` writes a bold line into a project's
  `.anchor/conventions.md` (`set_orchestrator_in_conventions()`,
  `parse_orchestrator_from_conventions()`, `_ORCH_LINE_RE`, ~lines 356–400),
  read back later by agents at runtime. This plan mirrors that mechanism
  exactly instead of inventing a new config file format (no existing
  `.anchor/plans.yaml` or similar exists for `.plans/` behavior — `.anchor/mcp.yaml`
  is a different, MCP-only optional file and not a good fit for a doctrine
  toggle read by a markdown skill with no code to parse YAML)
- `.plans/.gitignore` — the `**/*.local.md` pattern that currently makes every
  `.local.md` file untracked; stripping the suffix on promote moves the file
  outside that pattern, so the promote step must also `git add` it (a plain
  `git mv`/`mv` alone does not stage a newly-untracked-to-tracked rename)
- Scanned `.plans/drafts/**` for overlap: `promote-skill.local.md` proposes a
  `/promote` review skill built **on top of** `/draft`'s promote mechanics and
  states as a hard constraint that promote "keeps basename including
  `.local.md`" — that assumption becomes conditional once this plan ships

## Dependencies (how to fill)

Inventoried all lanes 2026-07-12. No plan must land first — this is additive,
opt-in (default off = today's sticky behavior, zero change for anyone who
doesn't set the toggle).

## Depends on (detail)
- none

Soft, mutual, non-blocking overlap: `promote-skill` (drafts) hard-codes
"keeps `.local.md` basename" as an invariant of promote. Neither plan strictly
requires the other to land first, but whichever ships **second** should update
its cross-reference: if `auto-track-on-promote` ships first, `promote-skill`'s
constraint bullet must say "unless the project's auto-track toggle is on";
if `promote-skill` ships first, this plan's Steps must patch that same bullet.

## Constraints

- Scope is **promote only**. Fresh `/draft` creation always defaults to
  `.local.md` regardless of the toggle — unchanged. `--shared` at creation
  time remains the only way to start a draft tracked from day one.
- **Default is off** (no line present, or line says `no`) → today's behavior:
  promote keeps whatever suffix the draft already had, `.local.md` included,
  forever. This must not regress for any project that hasn't opted in.
- The toggle is **per-project**, stored in that project's own
  `.anchor/conventions.md` (not Anchor's own global `config.sh` defaults,
  and not a new YAML file) — mirror the orchestrator bold-line pattern
  exactly: `**Auto-track promoted drafts:** yes` / `no`.
- Only the **promote** transition (`drafts/` → `bugs/`/`features/`) is in
  scope. Do not retroactively sweep already-promoted `.local.md` plans when
  the toggle is turned on later, and do not apply the toggle to any other
  agent lane move (`in-progress/` → `completed/`, park/return, etc.) — those
  already keep whatever suffix the file has today, unchanged.
- When the toggle is on and a promoted draft is `.local.md`: rename to drop
  the suffix **and** `git add` the resulting file as part of the same
  promote step (plain `mv`/`git mv` is not enough once the file crosses from
  gitignored to tracked). If the toggle is off, or the draft is already
  tracked (`.md`), behavior is identical to today.
- Must ship in parity across every surface that documents promote:
  `.claude/commands/draft.md`, `.grok/skills/draft/SKILL.md`,
  `docs/docs/skills/draft.md`, `.plans/README.md`.
- Docs describe shipped behavior only (this repo's "docs describe current
  state, not plans" rule) — no roadmap language once implemented.

## Conventions

Python 3.10+ for `scripts/anchor.py` additions (mirror the existing
regex-based get/set functions for the orchestrator line — small pure
functions, no new classes). Markdown skill files in the house style of
`.claude/commands/draft.md` / `.grok/skills/draft/SKILL.md` (usage table +
prose rules, no code).

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add `_AUTO_TRACK_LINE_RE`, `parse_auto_track_from_conventions(text)`, `set_auto_track_in_conventions(text, enabled: bool)` in `scripts/anchor.py`, mirroring `_ORCH_LINE_RE`/`parse_orchestrator_from_conventions`/`set_orchestrator_in_conventions`; insert near the existing Preferred-orchestrator section when absent | `scripts/anchor.py` | Unit test: round-trip set→parse on a fixture `conventions.md` (line absent, `yes`, `no`, mixed case); existing orchestrator tests still pass | mid |
| 2 | Add `anchor <project-dir> --set-auto-track-on-promote {yes,no}` CLI flag wired to step 1's setter, following the exact `--set-orchestrator` argparse/handler shape (~lines 1412, 1439) | `scripts/anchor.py` | `python3 scripts/anchor.py <fixture-dir> --set-auto-track-on-promote yes` writes the bold line; rerun with `no` flips it back; `--help` documents the flag | mid |
| 3 | Update `.claude/commands/draft.md` promote section: before renaming, read `.anchor/conventions.md`; if the toggle is `yes` **and** the draft is `.local.md`, strip the suffix as part of the lane move and `git add` the result; otherwise behavior is unchanged (today's sticky rule, stated as the default) | `.claude/commands/draft.md` | Manual promote dry-run against a fixture project with the toggle `yes` produces a tracked `.md` in the target lane, staged; with toggle absent/`no`, behavior matches today exactly | mid |
| 4 | Mirror step 3 in canonical `.grok/skills/draft/SKILL.md` (content parity, Grok phrasing) | `.grok/skills/draft/SKILL.md` | Side-by-side read against step 3's wording: same rule, same default | small |
| 5 | Update `docs/docs/skills/draft.md` and `.plans/README.md` (naming section + Write/promote/finish table) to document the opt-in toggle and the `--set-auto-track-on-promote` flag | `docs/docs/skills/draft.md`, `.plans/README.md` | Doc build exits 0; manual read confirms it describes shipped behavior only, defaults to off, and cross-references `--set-orchestrator` as the sibling pattern | small |
| 6 | If `promote-skill` has shipped by the time this lands, patch its hard-constraint bullet ("keeps `.local.md` basename") to add the toggle exception; otherwise leave a one-line note in this plan's `## Deferred / concerns` for whichever ships second | `.plans/{drafts,bugs,features}/promote-skill*.md` (only if present) | Grep confirms no stale unconditional "always keeps .local.md" claim remains in whichever of the two plans ships second | small |

## Risks

- Silent data-exposure surprise: a user flips the toggle on, forgets, and a
  later promote publishes a plan they meant to keep private → the promote
  step must state clearly in its output "auto-tracked (was local)" so it's
  never a silent transition
- Divergence between Claude/Grok promote wording over time → step 4 requires
  side-by-side parity check, not independent judgment calls
- Someone treats the toggle as retroactive → explicitly documented as
  promote-time-only in Constraints and docs; no sweep behavior to build or
  accidentally rely on

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step looks overqualified for its assigned tier (boilerplate/rename/formatting
  on a frontier route) → downgrade to smaller/local model instead

## Done when

- `.anchor/conventions.md` supports a `**Auto-track promoted drafts:** yes|no`
  bold line, settable via `anchor <dir> --set-auto-track-on-promote {yes,no}`,
  parsed the same way the orchestrator line is
- With the toggle absent or `no`, `/draft --promote` behavior is byte-for-byte
  identical to today (`.local.md` stays `.local.md` forever)
- With the toggle `yes`, promoting a `.local.md` draft yields a tracked `.md`
  file in the correct lane, staged via `git add`, and the promote output
  explicitly states it was auto-tracked
- Claude (`.claude/commands/draft.md`) and Grok (`.grok/skills/draft/SKILL.md`)
  promote behavior stay in parity
- `docs/docs/skills/draft.md` and `.plans/README.md` describe only the shipped
  toggle and default — no plan/roadmap language
