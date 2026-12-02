# Plan: tighten Quick start docs + propose renames for colliding scaffolded commands

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work.
     Human promotes to features/ when scoped for implementation. -->

- **Value:** medium
- **Priority:** P2
- **Slug:** quick-install-docs
- **Preferred models:** mid, reasoner
- **Depends on:** none
- **Release:** docs-improvements

## Goal

Two bundled changes (kept in one plan at the user's explicit request, even
though the second is code rather than docs):

1. Rewrite the "Quick start" sections in `README.md` and `docs/docs/intro.md`
   to a single, ≤5-step sequence — clone → run `/anchor <target-path>` from
   the Anchor repo in your CLI of choice → run `/config` to save your
   defaults → run the plain `anchor` CLI for any further project(s) — moving
   everything else (fleet endpoints, PATH registration, editable-install
   troubleshooting) out of the numbered steps into short follow-on notes.
2. At scaffold/upgrade time, detect when an Anchor-provided command/skill
   name collides with a common command already provided by the target
   platform (Claude Code, Grok Build, generic chat, …) and **propose** — never
   silently apply — renaming the scaffolded copy with an **`-anchor` suffix**
   (e.g. `/config` → `/config-anchor`) so it doesn't shadow or get shadowed by
   a platform builtin. The proposal is presented to the human as part of the
   existing dry-run/conflict flow and requires explicit confirmation before
   any file is written or renamed — same as every other write `/anchor`
   already gates on. **Exempt:** `/draft` and `/work` are always kept verbatim
   (never even proposed for renaming) since they're core to how a project is
   used day to day; a collision on either is instead surfaced as a plain
   conflict for the human to resolve, consistent with `/anchor`'s existing
   conflict-aware behavior.

## Context read

- `README.md` "Quick start" (current: 4 numbered steps, but step 3 and 4 each
  bundle several sub-actions and three unnumbered paragraphs follow — PATH
  registration, `pip install -e .`, and an editable-install troubleshooting
  callout — making it read like more than 4 steps). **2026-10-28 LHF:** step 3
  now names `/work` **or** `anchor work`; a following block lists `anchor
  plans | work | review | draft` and states `anchor --help` is the scaffolder.
  This plan's ≤5-step rewrite still applies; keep that CLI block when
  collapsing steps.
- `docs/docs/intro.md` "Quick start" — a **second**, differently-ordered
  5-step version (doctrine-read, config, scaffold, draft/work, fleet
  endpoints) that must stay in parity with README's per this repo's own rule
  ("Docs pages mirror repo files — update both when changing doctrine",
  `CLAUDE.md`)
- `.claude/commands/anchor.md` — confirms the **base** `/anchor` (this repo)
  **requires** a project path and never defaults to CWD ("Require a project
  path… do not default to CWD"); the *scaffolded* `/anchor` that ends up
  inside a target project (source `platforms/claude-code/commands/anchor.md`)
  is the one that defaults to the current tree for check/upgrade — these are
  two different commands with the same name and must not be conflated in the
  rewritten steps
- `.claude/commands/config.md` — `/config` asks platform(s)/fleet/model
  priority/orchestrator, runs `./config.sh` non-interactively, and reports the
  exact `anchor <project-dir>` command — confirms config is meant to be run
  once and reused across later scaffolds, so ordering it **after** the first
  `/anchor` scaffold (per the user's requested order) is valid: the README
  already documents that skipping config and using
  `anchor --platform claude,grok` etc. works fine without saved defaults first
- `docs/docs/skills/install-anchor.md`, `docs/docs/skills/anchor.md`,
  `docs/docs/skills/config.md` — per-skill docs already describe each command
  accurately; this plan only touches the two **Quick start** overview
  sections, not these individual skill pages (no factual drift found there)
- Scanned `.plans/drafts/**` for overlap: no existing plan touches
  `README.md` Quick start, `docs/docs/intro.md` Quick start, or command-name
  collision handling
- `.claude/commands/*.md` — the 7 command names Anchor currently scaffolds
  into a project: `anchor`, `commit-prep`, `config`, `draft`, `fleet-watch`,
  `install-anchor`, `work` (mirrored 1:1 as Grok skills under
  `.grok/skills/*`). No existing "reserved name" or collision-detection
  concept anywhere in the repo (checked: no hits for
  collision/reserved/built-in-command/name-clash across `*.md`/`*.py`) —
  this is new mechanism, not a gap in an existing one
- `scripts/anchor.py` — existing conflict-aware scaffold/upgrade flow (dry-run,
  classify each path, propose merge/backup/skip, confirm before writes,
  per `.claude/commands/anchor.md` step 6) is the right place to hang a new
  collision check rather than inventing a separate pass

## Dependencies (how to fill)

Inventoried all lanes 2026-07-12. No plan must land first for the docs half.
The rename half is genuinely new mechanism (no prerequisite code exists to
build on), so also `none` — but see Constraints for the scope split.

## Depends on (detail)
- none

## Constraints

- **≤5 numbered steps**, matching this order and content:
  1. Clone the repo (`git clone … && cd anchor`)
  2. From the Anchor repo, in your CLI of choice (Claude Code, Grok Build,
     chat, …), run `/anchor <target-project-path>` (path required — the base
     `/anchor` never defaults to CWD) to scaffold your first project
  3. Run `/config` (or `./config.sh` headless) to save your default
     platform(s), fleet choice, model priority, and preferred orchestrator for
     future scaffolds
  4. Run the plain `anchor <project-dir>` CLI for any additional project(s) —
     now picking up the saved defaults from step 3
  5. (Optional, only if a 5th step is needed) one line pointing to
     `/install-anchor` for PATH registration — do not expand this into its
     own paragraph of alternatives
- Everything currently in the unnumbered paragraphs after the list (PATH
  symlink alternatives, `pip install -e .` / `pipx install .`, the editable
  -install error callout) moves to a short **"Notes"**/**"Troubleshooting"**
  subsection directly below the numbered list — not deleted, just no longer
  counted among the numbered steps
- Must not blur the two different `/anchor` commands (base vs.
  project-scaffolded) — the rewritten step 2 must say the path is required
  and this is run **from the Anchor repo**, not inside the target project
- `README.md` and `docs/docs/intro.md` must state the **same** sequence and
  step count; wording may differ (README terse, docs prose) but order and
  step boundaries must match
- Docs describe only shipped, current CLI/skill behavior (this repo's "docs
  describe current state, not plans" rule) — no new command or flag may be
  invented to make the sequence prettier; if a real gap is found (e.g. no
  single command does X), report it in `## Deferred / concerns` instead of
  papering over it in the docs
- Do not touch `docs/docs/skills/{anchor,config,install-anchor}.md` for the
  Quick start rewrite itself — those already document each command
  accurately; only add the collision/rename note where each affected skill's
  doc already states its command name (see Steps)

### Propose-rename on collision (second half of this plan)

- **Human-gated, always.** Detecting a collision never by itself writes or
  renames anything. The scaffold/upgrade flow must **propose** the rename
  (name, reason, which platform's builtin it collides with) and wait for
  explicit confirmation — same gate as `/anchor`'s existing "classify →
  propose merge/backup/skip → confirm before writes" flow (`.claude/commands/anchor.md`
  Safety section: "Confirm before overwrite/merge"). A non-interactive
  scaffold run (`--yes`) must **skip** proposed renames by default rather than
  silently auto-applying them — require a separate explicit flag (e.g.
  `--yes-rename` or equivalent) if the human wants renames auto-confirmed in
  a scripted run.
- **Exempt, always:** `/draft` and `/work` are never proposed for renaming,
  regardless of detected collision. If either collides with a platform
  builtin, the scaffold surfaces it as a plain conflict instead (same
  human-gated flow) — there is no "-anchor" option offered for these two.
- **Eligible for proposal:** the other 5 scaffolded names — `anchor`,
  `commit-prep`, `config`, `fleet-watch`, `install-anchor`. On a detected
  collision with a platform's common/builtin command set, the scaffold
  proposes writing the copy as `<name>-anchor` (e.g. `.claude/commands/config.md`
  → `.claude/commands/config-anchor.md`, front-matter/invocation updated to
  match) instead of the bare name; only on confirmation does it write that way.
- **Never silent, at either stage:** the proposal itself must appear in
  dry-run/diff output before confirmation, and the outcome (renamed / declined
  / skipped) must appear in the final scaffold summary — the same visibility
  `/anchor` already gives other conflicts.
- **Reserved/common-name list is data, not hardcoded logic** — keep it as a
  small, separately maintained list (e.g.
  `anchor/scaffold/reserved-command-names.yaml`, one entry per platform) so it
  can be updated as platforms add builtins, without touching the
  detection/proposal algorithm itself. Seed it only with names this plan's
  author can verify are real platform builtins today (do not guess or invent
  entries) — if no verifiable collision exists yet for a given platform, note
  that explicitly rather than padding the list.
- Applies at **both** initial scaffold and `--upgrade` — an upgrade must not
  silently un-rename a file back to the bare name once the human confirmed a
  rename, and must not re-propose a rename for a file the human already
  declined in a prior run without a fresh reason (e.g. a new collision
  appearing). Persist the human's prior answer (confirmed / declined, per
  name) in the project's existing `.anchor-manifest.json` (see
  `scripts/anchor.py` `MANIFEST_NAME`/`build_manifest`) rather than a new
  file, so upgrades don't re-ask the same question every time.

## Conventions

Markdown-only for the Quick start rewrite. Python 3.10+ for the collision
check in `scripts/anchor.py` (small pure function + a data file lookup,
mirroring the existing conflict-classification style in the scaffold/upgrade
flow — no new class hierarchy needed).

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Rewrite `README.md` "Quick start" to the 4 (or 5 if PATH note is kept numbered) steps in Constraints; move PATH/pip/troubleshooting paragraphs into a "Notes" subsection right after the list | `README.md` | Manual read: exactly the specified step count, order matches Constraints, no factual claim beyond currently shipped `/anchor`, `/config`, `anchor` CLI behavior | small |
| 2 | Rewrite `docs/docs/intro.md` "Quick start" to the same sequence/step count as step 1 (adjust prose tone only); keep frontmatter and mermaid diagrams above it untouched | `docs/docs/intro.md` | Side-by-side diff against README's list: same order, same step count, no drift | small |
| 3 | Docs build check | `docs/` | `cd docs && npm run build` (or `npm start` smoke) exits 0 with the edited page rendering | small |
| 4 | Add `anchor/scaffold/reserved-command-names.yaml`: per-platform list of verified builtin/common command names to check the 5 eligible Anchor names against; leave a platform's list empty with a comment if no real collision is currently verifiable | `anchor/scaffold/reserved-command-names.yaml` | File loads as valid YAML; each entry has a one-line source/justification comment (no invented names) | reasoner |
| 5 | Add collision **detection** to `scripts/anchor.py`'s scaffold/upgrade path: for each of the 5 eligible names, look up the target platform in step 4's data; on a hit, add it to the existing conflict-proposal list (never write anything yet) — same object/flow the dry-run conflict classifier already produces for other conflicts; `/draft` and `/work` always bypass detection entirely | `scripts/anchor.py` | Unit test: fixture platform with a seeded collision produces a proposal entry for exactly the colliding name(s), no file written; a fixture with no collision produces zero proposals; `/draft`/`/work` never produce a proposal even when force-seeded with a fake collision in a test-only list | reasoner |
| 6 | Wire proposals into confirmation: on interactive scaffold/upgrade, present each rename proposal (name, reason, colliding platform) and only write `<name>-anchor` on explicit human confirmation; on `--yes` non-interactive runs, skip all rename proposals by default (leave bare name) unless a separate explicit flag confirms renames too | `scripts/anchor.py` | Fixture run: declining leaves the bare name in place and reports "declined"; confirming writes `<name>-anchor` (file + front-matter/invocation updated); `--yes` alone never auto-renames | reasoner |
| 7 | Surface every proposal and its outcome (confirmed / declined / skipped) in `--dry-run`/`--diff` output and the final scaffold summary (reuse existing conflict-report formatting) | `scripts/anchor.py` | `anchor <fixture-with-collision> --dry-run` prints the proposal explicitly before any confirmation prompt; summary states the outcome | mid |
| 8 | Persist confirmed/declined answers in `.anchor-manifest.json` (extend `build_manifest`); `--upgrade` idempotency: re-running upgrade doesn't re-propose a previously-declined rename absent a new reason, and doesn't silently un-rename a previously-confirmed one | `scripts/anchor.py` | Fixture test: upgrade run twice in a row is a no-op re: renames (no re-prompt); manifest records the prior answer per name | mid |
| 9 | Document the propose-then-confirm behavior where each affected skill's own doc states its command name (`docs/docs/skills/{anchor,commit-prep,config,fleet-watch,install-anchor}.md`) — one line each: "may be scaffolded as `/name-anchor` instead of `/name` if `/name` collides with your platform's builtin commands — you'll be asked before this happens" | `docs/docs/skills/*.md` | Doc build exits 0; each of the 5 affected pages has the one-line note (stating it's a proposal, not automatic), `/draft`/`/work` pages do not | small |
| 10 | `/commit-prep` pass (tests + CHANGELOG + blog-if-warranted) before this plan is considered done | repo-wide | `/commit-prep` reports green | small |

## Risks

- README and docs page drifting in wording so much they imply different
  orderings even though both list the "same" steps → step 2's verify is an
  explicit side-by-side diff, not just "reads fine"
- Trimming to ≤5 steps loses a safety detail (e.g. "path required, do not
  default to CWD" for `/anchor`) → keep that one clause explicit in step 2's
  text even under the tightened format; do not sacrifice correctness for
  brevity
- Moving content to a "Notes" section reads as buried/less discoverable →
  keep the Notes subsection directly adjacent (no scrolling gap) to the
  numbered list, not relocated elsewhere in the file
- Reserved-name list goes stale as platforms add new builtin commands over
  time → this is a real, ongoing maintenance cost, not a one-time fix; the
  data file (step 4) should say so in a header comment rather than implying
  the list is ever complete
- Guessing at a platform's builtin names without verification would make the
  docs describe non-shipped/invented behavior → step 4 requires a
  verifiable source per entry; an empty per-platform list is an acceptable,
  honest outcome
- `/upgrade` un-renaming or re-renaming unpredictably would be more disruptive
  than the collision itself → step 8's idempotency test is required, not
  optional, before this is considered done
- A non-interactive `--yes` run silently auto-renaming would violate the
  "never write without confirmation" rule this whole redesign exists to
  satisfy → step 6 requires `--yes` alone to skip proposed renames by default;
  only a separate, explicit flag may auto-confirm them
- Re-prompting the same declined rename on every `--upgrade` would train users
  to blindly click through it → step 8 persists prior answers in the manifest
  specifically to avoid that fatigue

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step looks overqualified for its assigned tier (boilerplate/rename/formatting
  on a frontier route) → downgrade to smaller/local model instead

## Done when

- `README.md` "Quick start" is ≤5 numbered steps in the order: clone →
  `/anchor <path>` (from the Anchor repo) → `/config` → `anchor <dir>` for
  further projects → (optional) PATH note
- `docs/docs/intro.md` "Quick start" matches the same order and step count
- PATH registration / pip install / editable-install troubleshooting content
  is preserved, relocated to an adjacent Notes/Troubleshooting subsection, not
  deleted
- No new/invented command or flag appears in either doc that isn't already
  shipped
- `/draft` and `/work` are never proposed for renaming under any detected or
  seeded collision; a collision on either surfaces as an explicit
  human-facing conflict instead
- The other 5 scaffolded command names (`anchor`, `commit-prep`, `config`,
  `fleet-watch`, `install-anchor`) are only ever **proposed** for rename to
  `<name>-anchor`, and only actually written that way on explicit human
  confirmation, when `anchor/scaffold/reserved-command-names.yaml` verifiably
  lists a collision for the target platform; otherwise scaffolded bare,
  unchanged from today
- `--yes` non-interactive runs never auto-confirm a rename proposal by
  themselves; a separate explicit flag is required to do so
- Every proposal and its outcome (confirmed/declined/skipped) is visible in
  dry-run/diff/summary output, never silent
- `--upgrade` is idempotent with respect to renames: it doesn't re-propose a
  previously-declined rename absent a new reason, and doesn't un-rename a
  previously-confirmed one; prior answers persist in `.anchor-manifest.json`
- The 5 affected skill docs each carry a one-line note stating the rename is
  proposed and confirmed, not automatic; `/draft` and `/work` docs do not
- Docs build passes; `/commit-prep` is green
