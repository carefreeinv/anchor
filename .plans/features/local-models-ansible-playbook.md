# Plan: `/local-models` emits an Ansible playbook for Ollama + model install

- **Value:** medium
- **Priority:** P3
- **Slug:** local-models-ansible-playbook
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** local-models-ensure
- **Release:** local-inference-optimizations

## Refresh 2026-12-01
- Chain: `local-models-ensure` owns the install command list; this plan only renders it as a playbook. `local-models-nudge` is complete but unmerged (in `review-needed/`), so rebase onto it if it lands first.

## Progress
- [ ] Step 1: Doctrine — playbook is a generated artifact, never a silent install path
- [ ] Step 2: Jinja/templated playbook body sourced from `local_install.py`'s command matrix
- [ ] Step 3: `--emit-ansible [path]` mode on the ensure helper
- [ ] Step 4: `/local-models` offers the playbook alongside (not instead of) `/local-models-ensure`
- [ ] Step 5: Scaffold wiring + Grok mirror
- [ ] Step 6: Docs + CHANGELOG + `/commit-prep`
- [ ] Done when holds

## Goal
When `/local-models` (or `/local-models-ensure`) has a per-profile install
command list for this host, let the operator ask for it as a **portable Ansible
playbook** — `ollama` installed and the declared model(s) pulled — instead of
(or in addition to) running the commands interactively now. Useful for
operators who provision a fleet of similar boxes with Ansible rather than
running Anchor's install flow by hand on each one.

## Why this is not a duplicate of `local-models-ensure`

`local-models-ensure` (in-flight draft, this plan's hard dependency) already
owns "install the runner and pull the declared weights on **this** machine,
right now, interactively, with per-command confirmation." That is the correct
default and this plan does not re-implement it.

An Ansible playbook is a **different artifact for a different workflow**:
write-once, reviewable, re-runnable against **many** hosts of the same
profile, and idempotent by Ansible's own module semantics (`ansible.builtin.*`
/ community `ollama` role or raw shell tasks guarded by `creates:`/`changed_when:`)
rather than by `local_install.py`'s own drift-detection logic. An operator who
already manages a homelab or a small fleet via Ansible does not want to babysit
an interactive confirm loop on every box — they want a `.yml` file to hand to
`ansible-playbook -i inventory site.yml`.

**Hard rule to avoid the anti-pattern `local-models-ensure`'s C7 already names:**
this plan does not grow a second, divergent per-profile command matrix. It
templates the playbook directly from `scripts/local_install.py --plan`'s JSON
output (Step 3/4 of `local-models-ensure`) — one source of truth, two renderers
(the interactive loop, and this template). If `local-models-ensure` changes a
runner command, the playbook picks it up automatically on next generation; nothing
here hand-codes a `winget`/`brew`/`curl` line independently.

## Context read
- `.plans/drafts/local-models-ensure.local.md` — hard dependency. Its Step 3
  (`scripts/local_install.py --plan`) emits, per profile, an ordered command
  list with `target` (`windows-host`/`wsl-guest`/`this-machine`), `mutating`,
  `needs_admin`, `why` — exactly the shape a playbook's tasks are templated
  from. Its C7 ("one implementation of the command matrix") is the constraint
  this plan is built around, not worked around.
- `.plans/drafts/local-models-config.local.md` — supplies the **declaration**
  (which model(s), which tier) that both `ensure` and this plan consume; this
  plan reads the same schema, never a second one.
- `.grok/skills/local-models/SKILL.md` §4 — no-silent-install rule; a generated
  playbook is even further from "silent" than `ensure`'s interactive loop (the
  operator reviews a file and runs it themselves, later, possibly on a
  different host), so the doctrine note in Step 1 has to say why that is still
  consistent with C1's spirit rather than a loophole around it.
- `hardware/personal-devices/configs/serve-apple-silicon.sh`,
  `serve-cuda.sh` — existing per-profile serve wrappers; the playbook's "start
  the server" task should invoke these rather than re-deriving a launch line.
- Ansible's own idempotency conventions (`creates:`, `changed_when:`,
  `check_mode`) — the playbook must be safe to re-run, matching `ensure`'s C4
  without needing `local_install.py` running on the target host at all.

## Dependencies (how to fill)
**Hard** dependency on `local-models-ensure`: there is nothing to template
without its command-matrix helper (`scripts/local_install.py --plan`) existing
first, and building a playbook renderer against a schema that doesn't exist
yet means designing it twice. Transitively depends on `local-models-config`
(the declaration) and `anchor-local-models-cli` (the host verdict) through
`local-models-ensure`'s own dependency chain — not listed again here.
`local-models-nudge` only adds a footer line and is unaffected.

## Constraints

### C1 — Generated artifact, not an execution path
This plan never runs `ansible-playbook` itself, never installs `ansible` as a
dependency of Anchor, and never treats "the playbook exists" as evidence
anything was actually installed. It writes a file; the operator runs it (or
doesn't) on their own schedule, against their own inventory, outside Anchor's
process. `/local-models-ensure` remains the path that actually converges this
machine right now.

### C2 — One command matrix, two renderers
The playbook's tasks are generated from `local_install.py --plan`'s JSON, not
hand-written per profile. If a profile's command list changes, both the
interactive loop and this template pick it up from the same source without a
second edit. No profile-specific Jinja branches beyond what the JSON already
encodes (target, mutating, needs_admin, why).

### C3 — Admin/sudo tasks stay visible, never silently escalated
`needs_admin` entries from the command matrix become explicit `become: true`
Ansible tasks with a comment naming why — never folded into a `raw` block that
hides the escalation from someone reading the playbook before running it.

### C4 — Multi-host aware, not this-host-only
Unlike `ensure` (this machine, right now), the playbook is written to run
against **any** host matching the declared profile — so it must not bake in
this machine's fingerprint, this machine's free-disk numbers, or a literal
`localhost`-only inventory. Preflight-style checks (disk, port) become Ansible
`assert:`/fact-gathering tasks that run per-target-host, not values computed
once at generation time.

### C5 — Where it lives
Generated under `var/` (gitignored, like other local/derived output) by
default, never committed automatically — same posture as other machine-derived
artifacts in this repo. `--emit-ansible <path>` lets the operator choose a
tracked location if they want to commit it themselves.

## Conventions
Python 3.10+, stdlib only (no Jinja2 dependency — hand-roll simple string
templating consistent with the rest of `scripts/`, matching `fit_device.py`'s
style; if the generated YAML gets non-trivial, prefer stdlib `yaml`-free
string building over adding a new dependency). Dual surface
(`platforms/claude-code/commands/` + `platforms/grok-build/skills/`) sharing
one body, per repo convention.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Doctrine: state C1–C5 verbatim in both skill bodies; explain why a generated, operator-run playbook is consistent with the no-silent-install rule rather than a loophole around it | `.grok/skills/local-models/SKILL.md`, `.claude/commands/local-models.md` | Doctrine names the distinction between "Anchor installs" (ensure) and "Anchor writes a file the operator installs with" (this plan) | mid |
| 2 | Playbook renderer: take `local_install.py --plan`'s JSON (per-profile ordered command list) and emit a valid Ansible playbook — one play per profile, tasks templated from `target`/`mutating`/`needs_admin`, `become: true` on admin entries, `creates:`/`changed_when:` guards for idempotency, a final task that starts the server via the existing `configs/serve-*.sh` wrapper | `scripts/local_install.py` (extends `local-models-ensure`'s helper) | `ansible-playbook --syntax-check` passes on generated output for at least two profiles (e.g. `linux-cuda`, `macos`) | mid |
| 3 | `--emit-ansible [path]` flag on the same helper: default `var/local-models.playbook.yml`, `--emit-ansible <path>` for a tracked location. Read-only — no mutation of this machine, no `ansible` invocation | `scripts/local_install.py` | Running with `--emit-ansible` writes the file and mutates nothing else; declared model(s) and tier appear correctly in the generated tasks | mid |
| 4 | `/local-models` (and `/local-models-ensure`'s own report) mentions the playbook option alongside the interactive convergence offer — never as the only or default path | `.claude/commands/local-models.md`, `.grok/skills/local-models/SKILL.md`, `local-models-ensure`'s command bodies | Manual read: playbook is offered, not defaulted to; `/local-models-ensure`'s existing interactive flow is unchanged | mid |
| 5 | Scaffold wiring: no new copied files (the flag lives inside `local-models-ensure`'s existing helper/command bodies), but confirm scaffolded projects that already carry `local-models-ensure` pick up the new flag automatically | `scripts/anchor.py` (verify only, likely no diff) | `anchor <tmpdir> --platform ...` scaffold includes the updated command body with the new flag documented | small |
| 6 | Docs: extend the existing `local-models-ensure` doc page with an "Ansible playbook" section (flag, output shape, idempotency notes, what it does *not* do); CHANGELOG under Added; blog only if `/commit-prep` says so | `docs/docs/skills/local-models-ensure.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py` clean; `/commit-prep` green | mid |

## Risks
- **Operator mistakes a generated playbook for a supported/maintained Ansible
  role** → doc it plainly as a generated starting point, not a versioned
  community role with its own compatibility guarantees.
- **Command matrix drift between the interactive loop and the playbook** → C2;
  both read the same `--plan` JSON, so there is exactly one thing to keep
  correct.
- **`become: true` used to quietly grant sudo the operator didn't expect** →
  C3; admin tasks stay visibly `become: true` with a comment naming why, never
  folded into an opaque shell block.
- **Playbook baked with this-host-only assumptions** (fingerprint, absolute
  paths, free-disk numbers computed once) breaks on a different but
  same-profile host → C4; preflight becomes per-target Ansible facts/asserts,
  not generation-time constants.
- **Scope creep into "Anchor also runs Ansible for you"** → rejected by C1;
  this plan writes a file and stops.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- **Any proposal to have Anchor invoke `ansible-playbook` itself, or install
  `ansible`/`ansible-core` as a project dependency** → stop and ask; that
  inverts C1
- **Any proposal to hand-write a second per-profile command table for the
  playbook** → stop and ask; that inverts C2 and repeats `local-models-ensure`'s
  own C7 mistake one plan later
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- `--emit-ansible [path]` on `scripts/local_install.py` writes a syntactically
  valid Ansible playbook installing the runner and pulling the declared
  model(s) for at least two profiles, without mutating this machine
- The playbook's tasks are demonstrably sourced from `--plan`'s JSON, not a
  second hand-written matrix (a change to one profile in `--plan` output
  changes the corresponding playbook task on next generation)
- Admin/sudo commands appear as explicit `become: true` tasks with a comment,
  never hidden inside a raw shell block
- `/local-models` and `/local-models-ensure` mention the option without
  defaulting to it or replacing the interactive convergence path
- Docs updated on the existing `local-models-ensure` page; docs-sync clean;
  `/commit-prep` green

---

## Result
_(filled by executor)_

## How to verify
_(filled by executor)_

## Deferred / concerns
- **Real multi-host smoke** (running the generated playbook against a second
  physical/VM host of the same profile) is out of scope for this plan's Done
  when — `ansible-playbook --syntax-check` plus a `--check` (dry-run) pass is
  the verification bar; a full live-fleet smoke belongs to whoever actually
  runs it operationally.
- **Inventory generation** (writing a starter `inventory.ini` alongside the
  playbook) is a natural follow-on if operators ask for it; not attempted
  here to keep this plan's surface to "one file, one job."
- **Non-Ollama runners** (llama.cpp, vLLM) — the declaration schema from
  `local-models-config` already carries per-tier runner info, so extending the
  playbook to other runners is mechanical once this lands, but this plan's
  Done when only requires Ollama to keep the first cut small.
- Blocked until `local-models-ensure` (and transitively `local-models-config`,
  `anchor-local-models-cli`) actually lands — this draft can be refined now
  but should not be promoted to `features/` before its dependency is at least
  promoted itself, or `/work` will report it as blocked on pickup.
