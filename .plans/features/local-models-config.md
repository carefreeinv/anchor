# Plan: `/local-models-config` — declare the local inference this project expects

- **Value:** medium
- **Priority:** P2
- **Slug:** local-models-config
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** anchor-local-models-cli
- **Release:** local-inference-optimizations

## Refresh 2026-12-01
- Read/write models through the `model-catalog-research` query interface once it exists; until then keep the existing autowire confirm gate. Do not add a second model list beside `fit_device.CATALOG` / `endpoints.yaml`.
- Land `local-models-scaffold-under-dot-anchor` first so the file paths this plan references are final.

## Progress
- [ ] Step 1: Decide + document the declaration file (desired state vs. registry)
- [ ] Step 2: Schema with version, provenance, and per-tier model mapping
- [ ] Step 3: Selection inputs — host verdict + project language + `.plans/` tier mix
- [ ] Step 4: Command pipeline — verdict → select → present → confirm → write
- [ ] Step 5: Staleness + re-run behavior against a changed host
- [ ] Step 6: Scaffold wiring (`anchor.py` copy lists) + Grok mirror
- [ ] Step 7: Docs + CHANGELOG + `/commit-prep`
- [ ] Done when holds

## Goal
Give projects a **declared** local-inference expectation: a machine-readable
record of which local model(s) this project wants at which tier, derived from the
host verdict plus the project's own needs, written only on confirmation and
stamped with the host it was derived on.

## The three commands (why this is its own surface)

The original single skill conflated three separable jobs. Splitting them makes
each one's failure mode small and each one's re-run behavior obvious:

| Command | Question | Scope | Writes | Depends on |
|---|---|---|---|---|
| `/local-models` | "What can this machine run?" | **Host** | nothing | hardware only |
| **`/local-models-config`** | "What should *this project* expect to have?" | **Project** | the declaration | host verdict + project context |
| `/local-models-ensure` | "Is that actually true here, and can we make it true?" | **Machine × project** | runner, weights, registry | the declaration |

This plan owns the middle row. It is the **contract** the other two meet at:
`/local-models` supplies the input, `/local-models-ensure` consumes the output.
That makes the declaration an interface between commands, not a private note —
which is why Step 2 treats it as a versioned schema rather than prose.

## Context read
- `scripts/anchor.py:674` — `set_project_orchestrator()` writes into
  **`.anchor/conventions.md`**; the established per-project config precedent and
  the reason a human-readable pointer belongs there (Step 1)
- `scripts/anchor.py:41` — `.anchor/conventions.md` is where lesser models are
  told routing facts; a one-line pointer here is what makes the declaration
  discoverable to a model that never runs the command
- `scripts/anchor.py:207,225` — the scaffold copy lists that move
  `platforms/claude-code/commands/*` → `.claude/commands/*`; a **new** command
  must be added here or it never reaches a project (Step 6)
- `config.sh:28–29` — user-level defaults at `~/.config/anchor/defaults`
  (`MODEL_PRIORITY=…`). Distinct scope; this plan writes project-level only and
  must report conflicts rather than resolve them
- `scripts/endpoints.yaml` — the registry of endpoints that **exist** (name, tier,
  `base_url`, model, quirks). Deliberately *not* this plan's write target — see C2
- `docs/docs/skills/local-models.md` — current skill: probe, fit, install links,
  no project awareness, no persistence
- `.plans/drafts/anchor-local-models-cli.local.md` — supplies the host verdict;
  its C3 forbids a second probe implementation, hence the hard dependency
- `.plans/drafts/local-models-ensure.local.md` — the consumer; its whole job is
  reading this declaration and converging reality to it
- `anchor/model-fitness.md`, `anchor/capacity-routing.md` — the tier vocabulary
  the declaration must reuse rather than reinvent

## Dependencies (how to fill)
Inventoried all lanes. **Hard** dependency on `anchor-local-models-cli`: it
establishes one probe implementation and forbids a second, so selecting before it
lands means duplicating logic that then gets torn out. `local-models-ensure`
depends on **this** plan (not the reverse). `local-models-nudge` is independent —
it points operators at `/local-models`, upstream of here. `project-fleet-memory`
stores project facts in a different store with a different lifecycle; checked, no
shared path.

## Constraints

### C1 — Host-provenance or it is a lie
A project config saying "use Qwen3-32B" written on an H100 box is **wrong** when
the same repo is cloned onto a laptop. Every declaration carries a **stable host
fingerprint** (stable across reboots, distinct across machines — not a hostname
alone) and a date. On a host that does not match, the record is advisory history,
not truth, and must be re-derived rather than trusted.

### C2 — Declares; does not provision, does not route
This command writes **desired state only**. It must not install anything, not
start a server, not write `scripts/endpoints.yaml`, and not alter model priority,
`Preferred models`, or orchestrator selection. Provisioning belongs to
`/local-models-ensure`; routing belongs to the routing plans. The split is what
keeps this command safe to run anywhere, at any time, including on a machine that
can run nothing.

### C3 — Declared ≠ available
**The non-obvious failure mode.** The moment a project declares local inference,
something will read that declaration and assume the endpoint answers. It will not
— not before `/local-models-ensure` runs, not after a reboot, not on a teammate's
clone. The schema must make availability an **open question** (declaration carries
no "up" claim), and the docs must state that consumers are required to tolerate an
absent endpoint. A declaration that reads as a promise will produce failures far
from this command.

### C4 — Never write without confirmation; never clobber blind
Follows the repo's existing write-gate convention (`/anchor` conflict spirit).
Present the recommendation, confirm, then write. An existing declaration is shown
as a **diff** before replacement. `--dry-run` and a declined confirmation both
leave every file byte-identical.

### C5 — One probe implementation
Take the host verdict from `anchor --local-models`. Carry no VRAM math, no backend
detection, no hardware thresholds. Project reasoning lives here; hardware truth
lives in the CLI.

### C6 — The declaration is an interface, so version it
`/local-models-ensure` parses this file. That makes it an API between two commands
that can ship at different times and be re-scaffolded independently. It needs an
explicit `version` field and a documented schema from day one; an unversioned
ad-hoc format will break the consumer the first time the format changes.

### C7 — Agree with existing tier vocabulary
Map recommendations onto `anchor/model-fitness.md` tiers (`small`/`mid`/
`reasoner`/`frontier`) and the catalog tiers from the probe. Catalog tier is a
**ceiling**: a 4–8B local is declared `swarm`/`small` work and never declared as
orchestrator or frontier, regardless of what the project wishes it had.

## Conventions
Python 3.10+ stdlib for the writer/parser (matching `anchor.py` style). Declaration
in a machine-readable format the repo already parses — YAML, matching
`endpoints.yaml`'s idiom — not prose. Dual surface
(`platforms/claude-code/commands/` + `platforms/grok-build/skills/`) sharing one
body. Docs pages mirror repo files.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Decide the write target and document why.** Recommendation: a new project-level **`.anchor/local-models.yaml`** holding *desired state*, plus a one-line human-readable pointer appended to `.anchor/conventions.md` (so a model reading conventions learns local inference is expected). Keep `scripts/endpoints.yaml` as the registry of endpoints that **exist** — written later by `ensure`, after verification. Record the desired-vs-actual split in the plan's own docs step | design note in command body, `docs/docs/skills/local-models-config.md` | The written rationale distinguishes desired state from registry; no step in this plan writes `endpoints.yaml` | mid |
| 2 | Schema: `version`, `host_fingerprint`, `derived_at`, `inputs` (what drove the choice), and per-tier `models` entries carrying model id, catalog tier, quant, context, runner, and intended placement (`windows-host`/`macos`/`linux-cuda`/…). Write the fingerprint helper — stable across reboots, distinct across machines. Publish the schema in docs since `ensure` codes against it | `scripts/anchor.py` (writer + fingerprint), `docs/…` | Round-trip write→read→parse; two hosts give different fingerprints, one host across a reboot gives the same; schema doc matches the emitted file field-for-field | mid |
| 3 | Selection inputs and the direction each pushes: **host verdict** (from the CLI); **project language/framework** (detected or recorded); **context pressure** (repo size, typical file sizes); and the **`.plans/` tier mix** — the distribution of `Preferred models` across the backlog is the Anchor-native signal for whether local helps at all. A backlog that is mostly `reasoner, frontier` should be **told local will not help much**, not sold a model | command body | Each input names its direction; the tier-mix rule is explicit; a frontier-heavy fixture backlog produces a "local won't help much" verdict rather than a recommendation | mid |
| 4 | Pipeline: `anchor --local-models` → gather project inputs → recommend per tier → **present** → confirm → write declaration + conventions pointer. `--dry-run` reports and exits. A bare read-only invocation never writes | `platforms/claude-code/commands/local-models-config.md` (new), Grok mirror | Dry-run writes nothing; declining leaves both files byte-identical; accepting produces a schema-valid declaration | mid |
| 5 | Re-run behavior: fingerprint mismatch → say so plainly and re-derive (never silently trust, never silently overwrite); match with no change → report "unchanged", write nothing; match with change → show the diff before writing | command body | Simulated host change surfaces a staleness notice; unchanged re-run performs zero writes; changed re-run shows a diff first | mid |
| 6 | Scaffold wiring: add the new command to `anchor.py`'s copy lists for both platforms so scaffolded projects actually receive it; mirror the body to the Grok surface | `scripts/anchor.py:207,225`, `platforms/grok-build/skills/local-models-config/SKILL.md` (new) | `anchor <tmpdir>` produces the command in the scaffolded tree on both platforms; body diff shows no divergence beyond frontmatter | mid |
| 7 | Docs: new `docs/docs/skills/local-models-config.md` with the three-command table, the schema, and **C3 stated for consumers** ("a declaration is not an availability guarantee"); cross-link from `docs/docs/skills/local-models.md`; CHANGELOG under Added; blog only if `/commit-prep` says so | `docs/docs/skills/*.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py` clean; `npm run build` in `docs/` clean; `/commit-prep` green | mid |

## Risks
- **Declaration read as a promise** — the headline risk, and it lands in code far
  from here → C3, Step 7's explicit consumer note, and a schema that carries no
  liveness claim.
- **Stale record trusted on a different machine** → C1's fingerprint + Step 5.
  A record without provenance is worse than no record.
- **Scope creep into provisioning or routing** — "we know what it should be, let's
  just install/use it" → C2. Both sequels have their own plans.
- **Unversioned format breaking `ensure`** → C6; the consumer ships separately and
  may be older or newer than the writer.
- **Recommending local for a frontier-heavy backlog** → Step 3's tier-mix rule
  exists precisely to say "local won't help here".
- **`.anchor/conventions.md` collision** with the orchestrator writer → Step 1's
  pointer must extend that file cooperatively; test both blocks coexisting.
- **A new command that never ships** — forgetting `anchor.py`'s copy lists means
  the command exists in `platforms/` and in no project → Step 6.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- **Any proposal to have this install, start, register, or route** → stop and ask;
  that inverts C2 and collapses the three-command split
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- `/local-models-config` exists on both platform surfaces, is copied into
  scaffolded projects, and produces a per-tier recommendation from the host
  verdict **plus** project inputs including the `.plans/` tier mix
- The command carries no hardware thresholds of its own
- A confirmed run writes a **versioned, schema-valid, fingerprint-stamped**
  declaration plus a one-line pointer in `.anchor/conventions.md`
- Nothing is installed, started, registered, or routed by this command
- `--dry-run` and a declined confirmation leave every file byte-identical; an
  existing declaration is diffed before replacement
- Fingerprint mismatch surfaces a staleness notice; unchanged re-run writes nothing
- The schema is published in docs and states that a declaration is not an
  availability guarantee
- Grok mirror matches; docs sync + build clean; `/commit-prep` green

---

## Result
_(filled by executor)_

## How to verify
_(filled by executor)_

## Deferred / concerns
- **Consuming the declaration for routing** — having `/work`, `work_once.py` or
  the routers prefer the declared model changes routing behavior and is a much
  higher-risk surface than writing a note. Its own plan, after `ensure` makes the
  endpoint real.
- **Multi-host projects** (a repo worked from a laptop and an H100 box) may want
  several stamped declarations rather than one. Step 2's schema should not
  preclude a list, but designing it now is speculative — one honest record first.
- **Conflict with `/config` user defaults** — if `MODEL_PRIORITY` disagrees with
  the project declaration, report the conflict; do not resolve it silently. A
  resolution policy deserves its own decision.
- **Teammate clones** get a declaration whose fingerprint never matches their
  machine. Step 5 handles it honestly (re-derive), but a smoother "this was
  written for a different box, want me to re-run?" flow may be worth it later.
- **Confirmed-stack autowire** (`.plans/features/local-models-confirmed-stack-autowire.local.md`)
  writes *actual* machine-local consumer wiring when a stack is already up; it
  must not invent a second desired-state schema. Optional later bridge: autowire
  may stamp/refresh a config declaration once this schema exists.
