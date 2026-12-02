# Plan: Opt-in PCB / electronics scope pack (light-touch)

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work.
     Human promotes to features/ when scoped for implementation. -->

- **Value:** medium
- **Priority:** P3
- **Slug:** ai-pcb-product-lifecycle-support
- **Preferred models:** mid, reasoner
- **Depends on:** chatgpt-and-open-models-support
- **Soft coord:** `browser-agent-platform` (drafts/) — KiCad GUI / computer-use only when that harness exists; do not duplicate it inside the PCB pack

## Refresh 2026-12-01
- Opt-in scope packs are a new scaffold mechanism; confirm it against the `local-models-scaffold-under-dot-anchor` convention (managed content under `.anchor/`) before choosing paths.

## Progress
- [ ] Step 1: Design opt-in scope-pack scaffold mechanism
- [ ] Step 2: Author thin `pcb` pack content (lifecycle + Astra pointers)
- [ ] Step 3: Wire CLI / manifest / tests for selective copy
- [ ] Step 4: Minimal discoverability (help + one default-docs pointer)
- [ ] Step 5: Docs sync + CHANGELOG via `/commit-prep`
- [ ] Step 6: `pytest -q`
- [ ] Done when holds

## Goal

Most scaffolded projects stay **software-only**. Operators whose product actually includes a board can **opt in** to a thin PCB/electronics pack so Anchor copies only those files — ChatGPT/GPT-6 Astra–aware lifecycle notes (design → verify → bring-up → maintain) — without bloating every coder’s tree or implying “AI boards just work.”

## Context read

### Why light-touch

- Most Anchor users are software agents/operators; PCB-dependent product work is a **minority** scope. Default scaffold must not grow a full EDA doctrine surface.
- Existing scaffold already copies **by selection**, not everything: `CORE_FILES` always; `PLATFORMS` / `local:<model>` by key; `--fleet` optional (`scripts/anchor.py` `plan_copy`). PCB should follow that pattern as an **opt-in pack**, not new always-on `CORE_FILES` or a long CHAT.md appendix for every chat user.
- Motivation (not product claims): [Hackaday 2026-09-05](https://hackaday.com/2026/09/05/can-ai-now-design-pcbs-that-just-work/), [EEBench](https://eebench.org/blog/can-ai-design-circuit-boards-yet/) (code-first + sim > GUI demos; layout ≠ full lifecycle), [GPT-6 Astra](https://openai.com/index/gpt-6-astra/) KiCad demo + [API](https://developers.openai.com/api/docs/models/gpt-6-astra) / [computer use](https://developers.openai.com/api/docs/guides/tools-computer-use) (prefer code execution). Re-verify URLs at execute time; mark scores `(unverified)`.

### Anchor tree

- **Hard dep:** `.plans/drafts/chatgpt-and-open-models-support.local.md` — ChatGPT product + API on-ramp bar. This plan **does not** re-own Astra fitness/CHAT refreshes for the general software audience; it **consumes** that bar and adds pack-local pointers to Astra/Codex computer-use for electronics when the pack is installed.
- `scripts/anchor.py` — `plan_copy(project_dir, platform_keys, want_fleet)`; manifest records platforms + fleet. **No** general “scope pack” registry yet — closest precedents are `--fleet` and `local:*` subkeys.
- `anchor/model-fitness.md` — specialty closed set; no electronics tag required for v1 if pack stays opt-in and self-contained.
- Inventory (2026-09-06, refined same day): no other plan owns PCB packs or generic scope-pack scaffolding. Hardware docs = inference iron, not product PCBs.

## Dependencies (how to fill)

| Plan | Relation |
|------|----------|
| `chatgpt-and-open-models-support` | **Hard** — pack text may say “use ChatGPT/Astra per current platform notes”; needs that bar current so we do not duplicate a second GPT story inside the pack. |
| `browser-agent-platform` | Soft — GUI KiCad path; pack links out, does not implement computer-use doctrine. |

## Depends on (detail)

- `chatgpt-and-open-models-support` — without it, pack authors would reinvent ChatGPT/Astra platform notes for software users who never opt into PCB.

## Constraints

- **Default = no PCB files.** A normal `anchor` / `--platform claude` (etc.) scaffold must not copy PCB doctrine.
- **Opt-in only:** e.g. `--scope pcb` / pack key `pcb` (exact flag name chosen in Step 1; keep one obvious UX). Upgrade/re-scaffold must respect the manifest: packs already chosen stay; never silently add `pcb` to existing software projects.
- **Thin pack:** one primary markdown file (plus optional tiny template if needed), target **≲150 lines** total. Lifecycle table + verify/human fab gates + code-first preference + “when to use Astra/Codex computer-use vs coding agent” — not an EDA tutorial series.
- **Anchor stays Anchor:** no KiCad plugin, Atopile dependency in CI, fab broker, or EEBench clone.
- **OpenAI-compatible fleet client unchanged** in this plan. Document Responses/`computer_use` as operator/Codex paths inside the pack; do not add vendor SDKs.
- Docs = shipped state only; no plan-backlog roadmap language.
- Python 3.10+; `check_docs_sync` green if docs touched.
- Do **not** add `electronics-hw` to the global specialty closed set in v1 unless Step 1 finds a one-line fitness cross-link is necessary — prefer pack-local routing prose so software-only projects never see the tag.

## Conventions

Extend `plan_copy` / manifest with the same idioms as `--fleet` (boolean or small key list). Prefer a small `SCOPE_PACKS: dict[str, list[tuple[src, dest]]]` (or equivalent) over a new subsystem. SOLID; pure helpers for resolve/copy. Pack dest under `.anchor/` (e.g. `.anchor/scopes/pcb.md` or `.anchor/packs/pcb.md`) so root stays clean.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Scope-pack mechanism:** Add an opt-in pack registry (name TBD: `SCOPE_PACKS` / `--scope`) parallel to `--fleet`: resolve keys → `(src, dest)` pairs; record in `.anchor-manifest.json`; `--list` (or help text) shows packs; dry-run / conflict / upgrade paths treat packs like other optional copies. Document that packs are **project scope**, not model platforms | `scripts/anchor.py`, tests for plan_copy/manifest | Unit tests: default plan has **zero** pcb paths; `--scope pcb` (or chosen UX) adds exactly the pack files; unknown key errors clearly | reasoner |
| 2 | **Author `pcb` pack:** Single thin doctrine file — lifecycle bar (design / verify / bring-up / maintain), human fab & power-on gates, prefer code-first EDA (Atopile or equivalent as **example**, not a hard dependency), Astra/ChatGPT computer-use vs pure-chat honesty, link to dep’s ChatGPT notes + soft link to browser-agent if present. No benchmark score tables in product docs | e.g. `platforms/scopes/pcb.md` or `anchor/scopes/pcb.md` (pick one tree in-step) | File exists; greppable gates; no “boards that just work” claim; line count within thin budget | mid |
| 3 | **Wire + tests:** Hook Step 1 registry to the `pcb` pack; interactive survey may ask “Electronics/PCB pack?” default **No**; config.sh / defaults may persist pack keys if cheap and consistent with platforms/fleet | `scripts/anchor.py`, `config.sh` only if needed, `tests/` | `pytest` covers copy plan + manifest round-trip; survey default excludes pcb | mid |
| 4 | **Discoverability without pollution:** `--list`/help mentions scope packs; **one** short pointer in an existing high-traffic doc (scaffold README or docs quick-start) — “PCB/electronics products: opt in with …” — **not** a new always-scaffolded core file and **not** a long CHAT.md appendix | help text + at most one docs/pointer page | Default scaffold file list unchanged aside from mechanism code; pointer does not copy pack content into every project | small |
| 5 | **Docs mirrors + CHANGELOG** via `/commit-prep` | `docs/docs/**` if mirrored, `CHANGELOG.md` | `check_docs_sync` exit 0 when docs touched | small |
| 6 | Full `pytest -q` | `tests/` | exit 0 | mid |

## Risks

| Risk | Mitigation |
|------|------------|
| Building a generic pack framework for one file | Keep registry tiny (dict + flag); PCB is the first pack, not a plugin marketplace |
| Pack still creeps into core doctrine | Constraint: default copy plan asserts no pcb paths in tests |
| Duplicating ChatGPT/Astra notes inside the pack | Hard dep; pack links out; only electronics-specific deltas in-pack |
| Operators never discover the pack | Step 4 one pointer + `--list`; do not “fix” by defaulting on |
| Flag soup (`--fleet`, `--scope`, platforms) | Mirror existing UX; document packs vs platforms in help one-liner |

## Escalation triggers

- Ambiguous pack UX (`--scope` vs `--pack` vs `platform:pcb`) → human once, then lock
- Architectural: packs that alter mythos-core / CORE_FILES → stop; packs are additive files only
- Task fails verification twice → bigger model
- Boilerplate docs → small

## Done when

- Default scaffold / upgrade for a software project copies **no** PCB doctrine files (test-enforced).
- Opt-in selects `pcb` and copies the thin pack into `.anchor/…`; manifest records it; re-scaffold does not surprise-add it elsewhere.
- Pack states lifecycle gates + code-first preference + ChatGPT/Astra pathing without claiming AI boards “just work.”
- Help/`--list` (or equivalent) makes the pack discoverable; core CHAT.md is **not** required to grow a PCB appendix for all users.
- `chatgpt-and-open-models-support` Done when holds (or same-branch evidence); docs sync + `pytest -q` green; CHANGELOG notes opt-in pack support.

## Deferred / concerns

- **Global `electronics-hw` specialty tag** — skip in v1; revisit if pack users need fit-check tokens.
- **Always-on Astra fitness/CHAT refresh** — owned by `chatgpt-and-open-models-support`, not this plan.
- **More packs** (e.g. `mobile`, `data-science`) — mechanism should allow them later; do not author them here.
- **Responses/`computer_use` in `anchor_client`** — out of scope.
- **Atopile/KiCad CI in this repo** — out of scope.
- **Hard capability gates** — wait for `browser-agent-platform`.

## Open questions (for promote / first execute)

1. CLI shape: `--scope pcb`, `--pack pcb`, or a pseudo-platform key? (**Recommendation:** `--scope pcb` — keeps “platform” = model harness, “scope” = project domain.)
2. Source tree: `anchor/scopes/pcb.md` (doctrine-ish) vs `platforms/scopes/pcb.md`?
3. Should `config.sh` persist scope packs next to `PLATFORMS`/`FLEET`, or manifest-only until a second pack exists?
