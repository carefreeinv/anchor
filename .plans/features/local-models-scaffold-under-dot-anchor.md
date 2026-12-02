# Plan: scaffold local-model doctrine under `.anchor/local-models/`, not project-root `platforms/local-models/`

- **Value:** medium
- **Priority:** P2
- **Slug:** local-models-scaffold-under-dot-anchor
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none
- **Release:** local-inference-optimizations

## Refresh 2026-12-01
- Sequencing: land before `local-models-config` and `local-models-ensure`, which reference the per-model doctrine file paths this plan moves.

## Progress
- [ ] Step 1: Add `local_models_dest()` mapping + flip `PLATFORMS["local"]`/`LOCAL_MODEL_FILES` dest side
- [ ] Step 2: `resolve_selection()` — stop keeping `platforms/local-models/<file>.md` as the dest
- [ ] Step 3: `--upgrade` migration — detect legacy `platforms/local-models/` tree in scaffolded projects, move to `.anchor/local-models/`
- [ ] Step 4: Update comments/refs that describe the *scaffolded-project* dest path (fit_device.py, endpoints.yaml, hardware docs)
- [ ] Step 5: Tests — dest path, migration, docs-sync unaffected
- [ ] Step 6: CHANGELOG + `/commit-prep`
- [ ] Done when holds

## Goal
When a project scaffolds the `local` platform, the per-model doctrine files land at
`.anchor/local-models/<file>.md` in that project — not at project-root
`platforms/local-models/<file>.md` — matching the same "managed Anchor content
lives under `.anchor/`" convention already used for doctrine and fleet tooling.
Existing scaffolded projects get a `--upgrade` migration path.

## Context read
- `scripts/anchor.py:94-110` — `doctrine_dest()` (`anchor/<path>` → `.anchor/<path>`)
  and `fleet_dest()` (`scripts/`/`mcp/` → `.anchor/scripts|mcp/`) are the two
  existing "managed content moves under `.anchor/`" mappings. Critically, in both
  cases the **source in the Anchor repo itself stays at its current root path** —
  only the path written into a *scaffolded project* changes. This plan follows
  that precedent rather than moving anything in this repo.
- `scripts/anchor.py:170-176` — `LOCAL_MODEL_FILES`: submodel key → source path
  `platforms/local-models/<model>.md`
- `scripts/anchor.py:253` — `PLATFORMS["local"]["files"]` base entry:
  `("platforms/local-models/README.md", "platforms/local-models/README.md")`
  (src == dest today — this is the row that has to change)
- `scripts/anchor.py:326` — `resolve_selection()`: `pairs.append((src, src))  # keep
  platforms/local-models/<file>.md layout` — the per-submodel append that also
  needs the dest side changed
- `scripts/anchor.py:1060-1128` — `plan_layout_migrations` / `_add()`: how
  `--upgrade` detects and offers legacy-path moves, both from the recorded
  manifest (`files` dict) and from an on-disk legacy tree scan (the `scripts/`,
  `mcp/`, `anchor/` filesystem scans). The local-models migration is the same
  shape as the `scripts/`/`mcp/` filesystem scan, not the doctrine one (there's
  no `anchor/`-only prefix rule to reuse) — needs its own scan block
- `scripts/check_docs_sync.py:44` — `"platforms/local-models/README.md":
  "docs/docs/platforms/local-models.md"` — keys off the **Anchor repo's own**
  source path, which is not moving. No change needed here, but worth confirming
  in Step 5 rather than assuming
- `scripts/fit_device.py:67,120` — comments pointing at
  `platforms/local-models/` / `hardware/personal-devices/README.md` as
  human-maintained references. These describe *this repo's* layout (unaffected)
  — checked, and left alone unless a comment specifically claims something about
  the scaffolded-project path
- `mcp/anchor-prompts/server.py:72` — globs `(REPO / "platforms/local-models").glob("*.md")`
  against the **Anchor repo's own** tree (this repo, not a scaffolded project) —
  unaffected
- `scripts/endpoints.yaml:8` — comment pointing at `platforms/local-models/` for
  per-model quirk guidance — describes this repo's source tree, unaffected
- `hardware/h100/README.md:31` — references
  `platforms/local-models/deepseek-r1-distill.md` — this repo's own doc, unaffected
- `anchor/model-fitness.md:147` — "Anchor adaptations:
  `platforms/local-models/`" — this repo's own doc, unaffected
- `tests/test_anchor.py:31,66,75,77-79,131-136` — existing coverage: `srcs`
  contains `platforms/local-models/README.md` (source — will still be true after
  this plan); a separate `test_source_relocation_resolves_legacy_local_models_paths`
  already exercises a *different* local-models migration (the dual-use
  `.grok/skills/local-models/SKILL.md` command file, not the doctrine README) —
  useful as a template for this plan's new migration test, not something this
  plan touches
- `.plans/drafts/local-models-config.local.md`,
  `.plans/drafts/local-models-ensure.local.md`,
  `.plans/drafts/local-models-project-stack-specialists.local.md`,
  `.plans/features/local-models-nudge.local.md` — all address *behavior* of the
  `/local-models` command family (probing, declaring, ensuring, nudging), not
  where its doctrine files land on disk. Read for overlap; none touch scaffold
  destination paths, so no dependency either direction

## Dependencies (how to fill)
Inventoried all lanes under `.plans/` (drafts, bugs, features, in-progress,
ambiguous, blocked, completed). No plan writes to `LOCAL_MODEL_FILES`,
`PLATFORMS["local"]`, `resolve_selection()`, or the migration scanner in
`scripts/anchor.py` — the four `local-models*` plans above are all about the
`/local-models` command's runtime behavior, a different surface. `none`.

## Constraints

### C1 — Source in this repo does not move
Match `fleet_dest()`'s precedent exactly: `platforms/local-models/` stays put at
Anchor-repo root. Only the **destination** written into a target project during
scaffolding changes. Moving the source too would touch `check_docs_sync.py`,
`fit_device.py`, `mcp/anchor-prompts/server.py`'s glob, `endpoints.yaml`,
`hardware/h100/README.md`, and `anchor/model-fitness.md` for no behavioral
benefit — all of those already work correctly against the unmoved source.

### C2 — Migration follows the `scripts/`/`mcp/` filesystem-scan shape, not the doctrine one
`doctrine_dest()`'s migration keys off files already listed in the scaffold
manifest under the `anchor/` prefix (line 1073-1076). Local-models files listed
in the manifest need the same treatment, **plus** a filesystem-scan fallback like
the `scripts/`/`mcp/` block (lines 1101-1126) for partial/older installs where the
manifest doesn't record every per-model file the project selected. Use the same
"only migrate if this looks like Anchor's tree" guard (known filenames — the
`LOCAL_MODEL_FILES` basenames plus `README.md`) so a project's *own*
`platforms/local-models/` directory (if one coincidentally exists for unrelated
reasons) is never swept up.

### C3 — Never overwrite; never lose an unmigrated project
Same rule as every other layout migration here: `--upgrade` only, confirmed or
`--yes`, and `_add()` already refuses to propose a move when the new path exists
without the old (line 1067). No new exception needed — just don't bypass `_add()`.

### C4 — Dual-use command files are out of scope
`.claude/commands/local-models.md` and `.grok/skills/local-models/SKILL.md` (the
*command*, not the doctrine content it reads) already scaffold to
`.claude/commands/` / `.grok/skills/` respectively and are untouched by this
plan — confirmed via `tests/test_anchor.py:131-136`, which covers a **different**
legacy-path migration for those same two files under
`platforms/grok-build/skills/local-models/SKILL.md`. Do not conflate the two.

## Conventions
Python 3.10+ stdlib, matching `scripts/anchor.py`'s existing style — a small pure
mapping function (`local_models_dest()`) alongside `doctrine_dest()`/`fleet_dest()`,
not a special-cased branch inline.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Add `local_models_dest(src_rel: str) -> str` mapping `platforms/local-models/<x>` → `.anchor/local-models/<x>`, raising on anything else (mirrors `doctrine_dest`/`fleet_dest`'s validation style). Flip the dest side of `PLATFORMS["local"]["files"]`'s base `README.md` entry to use it | `scripts/anchor.py` | Unit call: `local_models_dest("platforms/local-models/qwen3.md") == ".anchor/local-models/qwen3.md"`; invalid input raises | mid |
| 2 | `resolve_selection()`: change the per-submodel `pairs.append((src, src))` to `pairs.append((src, local_models_dest(src)))`; update its comment | `scripts/anchor.py` | `resolve_selection(["local:qwen3"])` returns dest `.anchor/local-models/qwen3.md`, not `platforms/local-models/qwen3.md` | mid |
| 3 | Migration: in `plan_layout_migrations`, add a manifest-driven rule (any recorded dest starting `platforms/local-models/` → `local_models_dest(dest)`, mirroring the doctrine/fleet `_add()` calls at lines 1073-1088) **and** a filesystem-scan fallback under a project's `platforms/local-models/` dir guarded by known local-model filenames (mirrors the `scripts/`/`mcp/` block, lines 1101-1126) | `scripts/anchor.py` | `--diff`/`--upgrade --dry-run` against a fixture project with old-layout local-model files reports the move; a project with an unrelated `platforms/local-models/` dir (no known filenames) reports nothing | mid |
| 4 | Sweep for any doc/comment that describes the **scaffolded-project** dest path (not this repo's own source) and update it — expected to be none beyond code comments already covered in Steps 1-3; confirm rather than assume (`grep -rn "platforms/local-models" --include=*.md --include=*.py` and check each hit against C1) | repo-wide grep, fix only what actually claims a project-side dest | Post-sweep grep shows every remaining hit is either this repo's own unmoved source or already updated | mid |
| 5 | Tests: assert the new dest in a scaffold run/`resolve_selection` test; add a migration test following the shape of `test_source_relocation_resolves_legacy_local_models_paths` but for the README/per-model doctrine files landing under `.anchor/local-models/`; confirm `test_check_docs_sync.py` and existing `srcs` assertions (source path unchanged) still pass untouched | `tests/test_anchor.py` | `pytest tests/test_anchor.py tests/test_check_docs_sync.py` green | mid |
| 6 | CHANGELOG entry under Added/Changed; blog only if `/commit-prep` says so | `CHANGELOG.md` | `/commit-prep` green | mid |

## Risks
- **Conflating this with moving the Anchor repo's own `platforms/local-models/`
  source** — the request text reads that way at a glance, but the existing
  `doctrine_dest`/`fleet_dest` precedent is explicit that source stays put and
  only scaffold dest moves → C1, and Step 4 sweeps for anything left describing
  the wrong side.
- **Migration sweeping up a project's unrelated `platforms/local-models/` dir** →
  C2's filename guard, same shape as the existing `scripts`/`mcp` guard.
- **Silent overwrite on a project that already has both old and new paths
  present** (e.g. partial manual migration) → C3, relies on existing `_add()`
  behavior; add a fixture for it in Step 5 rather than trusting untested reuse.
- **Missed comment describing scaffolded-project layout** (fit_device.py,
  endpoints.yaml, hardware docs, model-fitness.md all currently describe *this
  repo's* tree, not a scaffolded one — worth double-checking each in Step 4
  rather than assuming from this plan's read).

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- **Any proposal to move this repo's own `platforms/local-models/` source
  directory** → stop and ask; that's a bigger, unrequested change (see C1 and the
  first Risk) and should be its own plan if actually wanted
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- A fresh `anchor <project> --platform local:qwen3` scaffold writes
  `.anchor/local-models/README.md` and `.anchor/local-models/qwen3.md` into the
  target project — not `platforms/local-models/…`
- `anchor <project> --upgrade` on a project with the old layout offers (and, on
  confirm, performs) the move to `.anchor/local-models/`, without touching a
  project's unrelated `platforms/local-models/` dir if one exists for other
  reasons
- This Anchor repo's own `platforms/local-models/` source tree, `check_docs_sync.py`
  mapping, `fit_device.py`, `endpoints.yaml`, `hardware/h100/README.md`, and
  `anchor/model-fitness.md` are all unchanged (per C1) and still correct
- `pytest tests/test_anchor.py tests/test_check_docs_sync.py` green;
  `/commit-prep` green

---

## Result
_(filled by executor)_

## How to verify
_(filled by executor)_

## Deferred / concerns
- **Whether to also move this Anchor repo's own `platforms/local-models/`
  source** into `.anchor/`-adjacent territory (e.g. `anchor/scaffold/local-models/`,
  matching how `anchor/scaffold/plans/` sources content whose dest differs from
  its source layout) was deliberately left alone here (C1) — if the user actually
  wants the *source* relocated too, not just the scaffold dest, that's a distinct,
  larger plan and should be scoped separately rather than folded in silently.
