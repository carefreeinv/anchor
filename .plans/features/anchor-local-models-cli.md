# Plan: `anchor --local-models` — run host model-fitness from anywhere

- **Value:** medium
- **Priority:** P2
- **Slug:** anchor-local-models-cli
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none
- **Release:** local-inference-optimizations

## Refresh 2026-12-01
- Read/write models through the `model-catalog-research` query interface once it exists; until then keep the existing autowire confirm gate. Do not add a second model list beside `fit_device.CATALOG` / `endpoints.yaml`.

## Progress
- [ ] Step 1: Add `--local-models` action flag to the CLI
- [ ] Step 2: Wire to `fit_device.py`; report parity with the skill
- [ ] Step 3: `--list` / override passthrough
- [ ] Step 4: Make `/local-models` call the CLI (single source of truth)
- [ ] Step 5: `install-anchor` + CLI docs
- [ ] Step 6: Docs mirror + CHANGELOG + `/commit-prep`
- [ ] Done when holds

## Goal
Expose host model-fitness through the `anchor` CLI so **any** machine with Anchor
on PATH can ask "what can this box run?" without a scaffolded project — removing
the reason the nudge has to name three different targets.

## Context read
- `bin/anchor` — thin wrapper: `exec python3 "$DIR/scripts/anchor.py" "$@"`,
  works from anywhere once symlinked onto PATH
- `scripts/anchor.py:1443–1472` — **flag-based** parser: one optional positional
  `project_dir` (`nargs="?"`) plus flags. Existing **action flags** that do
  something *instead of* scaffolding: `--list`, `--check`, `--diff`, `--upgrade`,
  `--update`. No subparsers anywhere. Drives C1
- `scripts/fit_device.py` — the existing probe (33KB); `--probe` is the entry the
  skill already wraps
- `docs/docs/skills/local-models.md` — the skill: probes **this machine**,
  recommends lean models, emits install links. Note it is explicitly *"not a
  Anchor-only base skill"*
- `scripts/anchor.py:207,225` — `/local-models` is scaffold-only, copied from
  `platforms/claude-code/commands/local-models.md` into target projects
- `.claude/commands/install-anchor.md` — registers the CLI on PATH; the natural
  place to mention a new host-level capability
- `.plans/drafts/local-models-nudge.local.md` — the consumer; its C4 resolution
  ladder collapses once this lands

## Dependencies (how to fill)
Inventoried all lanes. `local-models-nudge` **consumes** this but does not require
it — its ladder degrades gracefully, so neither blocks the other. No plan touches
`scripts/anchor.py` argument parsing. `deferred-fleet-catalogs` and
`project-fleet-memory` concern registry *content*, not the CLI surface. `none`.

## The argument for a CLI home

`/local-models` answers **"what can this machine run?"** — it probes hardware. The
answer does not depend on which project you run it from, which makes it
**host-scoped, not project-scoped**. Scaffolding a host-scoped capability into
every project is a design wart: it duplicates the same answer per project and
leaves the capability unavailable exactly where there is no project yet — which is
the moment someone most wants it, before they have set anything up.

A host-level CLI is the semantically correct surface. The skill remains as the
conversational wrapper; the CLI becomes the capability.

## Constraints

### C1 — A flag, not a subcommand
`anchor local-models` **collides**: `local-models` would bind to the optional
positional `project_dir` and the CLI would try to scaffold a directory by that
name. Since `nargs="?"` defaults to CWD, a near-miss could act on the wrong tree.

Use **`anchor --local-models`**, matching the existing `--list` / `--check` /
`--diff` / `--upgrade` action-flag family. Introducing subparsers would be a parser
restructure with real breakage risk to `anchor <dir>` ergonomics, for no gain.

### C2 — Never scaffolds
Like `--list` and `--check`, this flag **reports and exits**. It must not write
files, not resolve a project, and not care whether CWD is a project at all. If
`project_dir` is also supplied, ignore it and say so rather than acting on it.

### C3 — One implementation, two surfaces
The CLI calls `fit_device.py`. The **skill** then calls the CLI rather than
re-deriving the probe, so recommendations cannot drift between surfaces. If the
skill's report is richer (install links, OS-specific procedure), that presentation
layer stays in the skill — but the *fitness verdict* has exactly one source.

### C4 — Degrade honestly
The probe may fail (no GPU tooling, unsupported platform, permissions). Report
what was and was not determinable; never emit a confident recommendation from a
partial probe.

## Conventions
Python 3.10+, stdlib argparse in the existing style — flag added alongside the
current action flags, same help-text voice. No new dependencies. Skill doctrine
dual-surface (`.claude/commands/` + `.grok/skills/`) sharing one body.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add `--local-models` action flag next to `--list`/`--check` with matching help voice; route it before project resolution so it never scaffolds. If `project_dir` is also given, print a one-line note that it is ignored | `scripts/anchor.py` | `anchor --local-models` from a non-project dir reports and exits 0; no files written; `anchor --local-models /tmp/x` notes the ignored arg | mid |
| 2 | Wire to `scripts/fit_device.py --probe`; render an operator-facing report matching what the skill produces today (detected hardware, fitting lean models, backend). Honor C4 on partial probes | `scripts/anchor.py` | Output on this host names hardware and at least one fitting model, or states plainly what could not be probed | mid |
| 3 | Passthrough for the skill's existing overrides — `--list` catalog-only behavior and `--memory` / `--backend` equivalents — without colliding with the CLI's existing `--list` | `scripts/anchor.py` | Overrides change the verdict; existing `--list` (platform keys) still works unchanged | mid |
| 4 | Rewrite the `/local-models` skill body to call `anchor --local-models` and present the result, keeping install links and OS procedure in the skill. Remove any duplicated fitness logic. The skill stays the **conversational presentation layer** for the host question — project scope now lives in the separate `/local-models-config` command, so this step may legitimately leave the skill thin; it must still remain a real scaffolded command, not a deprecation stub | `platforms/claude-code/commands/local-models.md`, `platforms/grok-build/skills/local-models/SKILL.md` | Skill contains no fitness thresholds of its own; verdict provably comes from the CLI; the skill remains a scaffolded command, not a deprecation stub | mid |
| 5 | `install-anchor` mentions the new host-level capability so operators learn it exists at the moment they put `anchor` on PATH | `.claude/commands/install-anchor.md`, `.grok/skills/install-anchor/SKILL.md` | One line present on both surfaces | small |
| 6 | Docs: CLI page gains the flag, `docs/docs/skills/local-models.md` notes the CLI path for non-project use; CHANGELOG under Added; blog only if `/commit-prep` says so | `docs/docs/tooling/cli.md`, `docs/docs/skills/local-models.md`, `CHANGELOG.md` | `npm run build` in `docs/` clean; `/commit-prep` green | mid |

## Risks
- **Positional collision** if someone later "improves" this into a subcommand →
  C1 records the reason in the plan; the executor should leave a comment at the
  parser noting why it is a flag.
- **Drift between CLI and skill verdicts** → C3's single-source rule; step 4
  explicitly removes duplicated logic rather than leaving both.
- **Overreach into scaffolding** — a flag that quietly resolves a project is a
  footgun given `nargs="?"` defaults to CWD → C2, verified by step 1.
- **Over-confident output from a partial probe** → C4; misreporting host capacity
  is worse than reporting nothing, because it drives real hardware spend.
- **`--list` overload** — the CLI's `--list` already means "platform keys" →
  step 3 must not redefine it; use a distinct name for catalog-only mode.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- **Any proposal to convert the CLI to subparsers** → stop and ask; that is a
  separate breaking-change decision, not a side effect of this plan
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- `anchor --local-models` runs from any directory, including non-projects, and
  writes nothing
- Supplying `project_dir` alongside it is ignored with a stated note
- The report names detected hardware and fitting models, or states plainly what
  could not be probed
- `/local-models` on both surfaces calls the CLI and carries no fitness
  thresholds of its own
- The CLI's existing `--list` behavior is unchanged
- `install-anchor` and the CLI docs mention the capability; docs build clean
- `/commit-prep` run clean before commit

---

## Result
_(filled by executor)_

## How to verify
_(filled by executor)_

## Deferred / concerns
- **Should `/local-models` stop being scaffolded per-project? — Open, and now
  narrower.** Under the three-command split (`/local-models` → host,
  `/local-models-config` → project declaration, `/local-models-ensure` →
  convergence), the project-scoped work has moved **out** of this skill. What
  remains is presentation: the OS-specific procedure and install links a bare CLI
  report does not carry. That is a real job, but it is a thin one — if Step 4
  leaves the skill too thin to justify scaffolding, folding it into the CLI's
  report becomes a reasonable follow-up. Do not decide that here; ship the CLI
  first and judge the residue.
- **Other host-scoped capabilities** may belong on the CLI for the same reason
  (anything answering "what is true of this machine" rather than "this project").
  Worth a survey later; not in scope.
- **`local-models-nudge` C4 simplifies** once this ships — its three-target
  ladder collapses toward `anchor --local-models` as the universal answer. That
  plan is written to degrade gracefully either way, so no coordination is needed.
