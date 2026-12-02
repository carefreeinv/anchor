# Plan: Auto-check newer free models for configured vendors

- **Value:** low
- **Priority:** P3
- **Slug:** vendor-free-model-auto-check
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `model-catalog-research` (Model vs Endpoint schema — do not
  wait; do not implement that catalog here), `cloud-hosted-free-dev-models`
  (add new free hosts — Gemini/Groq/etc.; this plan only refreshes vendors
  already keyed), `chatgpt-and-open-models-support` (ChatGPT + local open
  models product bar)

## Refresh 2026-12-01
- Catalog-cluster order: `model-catalog-research` → `cloud-hosted-free-dev-models` → this plan. Build the check on the shipped `anchor models` verb (`op_models_list` / `op_models_nick`) and `scripts/nvidia_build_probe.py`; the `anchor/vendor_catalog.py` it names is new code, not an existing module.

## Likely touch points
- `scripts/nvidia_build_probe.py` — `choose_build_model`, `DEFAULT_BUILD_MODEL`,
  `FALLBACK_BUILD_MODEL`, `PREFERRED_BUILD_MODELS`, `list_build_model_ids`
- `scripts/anchor_client.py` — `Fleet._nvidia_build_fallback`, `overlay_paths`,
  `API_KEY_ENV`, `endpoint_from_mapping`
- `scripts/anchor_ops.py` — `op_models_list`, `op_models_nick`; new check action
- `scripts/anchor_cli.py` — existing `models` verb (`list` / `nick`)
- `tests/test_nvidia_build_probe.py` — mocked `/v1/models` pick order
- `tests/test_anchor_cli.py` — `models` argv
- `platforms/nvidia-build/BUILD.md` and `docs/docs/platforms/nvidia-build.md`

## Progress
- [ ] Step 1: Survey configured vendors vs live catalog helpers
- [ ] Step 2: Read-only check: live free SKU vs pinned default/overlay
- [ ] Step 3: `anchor models check` (dry-run; confirm-before-write)
- [ ] Step 4: Optional nudge on Fleet.pick / work (rate-limited)
- [ ] Step 5: Docs + CHANGELOG for shipped check
- [ ] Done when holds

## Goal
When an operator already has a vendor key or overlay (today: NVIDIA Build),
Anchor can check that vendor's live free catalog and propose a newer reliable
default — confirm-before-write — so SKUs do not stay stale until someone
notices by hand.

## Context read
- 2026-11-23: hosted default moved Lightning 30B-A3B → Super VL 120B-A12B
  (`feature/nvidia-build-default-super-vl`). That bump was a manual catalog
  look + chat smoke. This plan automates the *check*, not a one-off pin.
- `scripts/nvidia_build_probe.py` already does `GET /v1/models` and
  `choose_build_model` (Super VL, then Lightning, skip safety/embed, never
  Super 49B). Chat smoke is a separate POST.
- `Fleet.pick` uses that pick only for the synthetic Build fallback. Overlay
  `nemotron-build` (`~/.config/anchor/endpoints.local.yaml`, optional
  `var/endpoints.local.yaml`) can pin an older `model:` and win at merge.
- `anchor models list` / `nick` already exist. Nick writes overlay only.
- `model-catalog-research` (draft, P1) is a two-record schema ADR — research
  only. This P3 ships a vendor probe on the existing OpenAI `/v1/models`
  path; it does not introduce Model vs Endpoint records.
- `cloud-hosted-free-dev-models` (draft, P1) ranks *new* free hosts. This
  plan does not add Gemini/Groq/OpenRouter keys.
- Catalog ids churn; retired ids return HTTP 410. Never treat a year-old
  example as live. Never print API keys.

## Depends on (detail)
- none — inventory of `.plans/` found overlap, not a hard blocker.
  Soft-coord drafts stay in drafts/; do not merge this work into them.

## Constraints
- **Confirm-before-write.** Probe and report may run unattended. Overlay
  `model:` and in-tree `DEFAULT_BUILD_MODEL` change only after an explicit
  operator confirm (`--yes` / TTY prompt). Headless without `--yes` reports
  and exits 0 (or 1 = nothing newer); it does not write.
- **Configured vendors only.** Detect from `API_KEY_ENV` / overlay
  `base_url` + key presence. No vendor without a key. First vendor: NVIDIA
  Build (`NVIDIA_API_KEY` / `NGC_API_KEY` + `integrate.api.nvidia.com`).
- **Free / trial SKUs** on that vendor's catalog. Skip paid-only, safety
  classifiers, embeddings, and retired ids (HTTP 410 / known retired set).
- **Reliability:** a candidate must appear on live `GET /v1/models` and
  pass a tiny chat smoke (`pong`, thinking off, short max_tokens) before
  it is proposed. Prefer existing `PREFERRED_BUILD_MODELS` order; do not
  auto-prefer Ultra solely because it is larger.
- Python 3.10+; OpenAI-compatible endpoints; quirks only in
  `anchor_client.py`. Docs describe shipped behavior; never cite this plan
  file in public docs.
- Unit tests mock HTTP. Live smoke is opt-in (`--live`) or a documented
  operator command, not CI.
- Do not invent `anchor/vendor_catalog.py` or `anchor/models/defaults.py`.
  Extend `nvidia_build_probe.py` and the existing `models` verb. A second
  vendor adapter is a follow-on when a second key exists.
- Do not wait on or implement `model-catalog-research`.
- Whole-tree pytest is one gate: keep this on one branch; scoped Verify by
  on touched tests is enough per step.

## Conventions
Python 3.10+; OpenAI-compatible fleet; overlay merge in
`anchor_client._merge_endpoint_rows`. CLI verbs go through `anchor_ops`
then `anchor_cli`. Keep a Changelog under `[Unreleased]` `### Added`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Record which configured vendors can be probed today (NVIDIA Build key + overlay `nemotron-build`) and the current pin (`DEFAULT_BUILD_MODEL`, overlay `model:`). No new files. | `scripts/nvidia_build_probe.py`, `scripts/anchor_client.py` (`overlay_paths`, `_nvidia_build_fallback`), `~/.config/anchor/endpoints.local.yaml` (read) | Notes in this plan's Progress if pins drifted; `PYTHONPATH=scripts python3 -c "import nvidia_build_probe as n; print(n.DEFAULT_BUILD_MODEL, n.PREFERRED_BUILD_MODELS)"` | mid |
| 2 | Add a read-only helper: live ids vs pinned default/overlay; return `{vendor, current, proposed, reason}` or empty. Reuse `list_build_model_ids` + `choose_build_model`. Optional tiny chat smoke behind a flag. | `scripts/nvidia_build_probe.py`, `tests/test_nvidia_build_probe.py` | `PYTHONPATH=scripts python3 -m pytest tests/test_nvidia_build_probe.py -q` — mocked catalog with Super VL + Lightning proposes Super VL when pin is Lightning; empty when pin already preferred; retired 49B never proposed | mid |
| 3 | `anchor models check` (dry-run default): print the proposal; exit 1 when nothing newer. `--yes` updates overlay `nemotron-build` `model:` only (machine-local). In-tree `DEFAULT_BUILD_MODEL` stays a code change on a feature branch, not an overlay write. | `scripts/anchor_ops.py`, `scripts/anchor_cli.py`, `tests/test_anchor_cli.py` | `anchor models check --help` lists the action; unit test with fake probe: dry-run prints proposed id and does not write; `--yes` writes overlay `model:` | mid |
| 4 | Optional, rate-limited nudge: when `Fleet.pick` uses Build/overlay and live preferred ≠ pinned, print one stderr line naming `anchor models check` (at most once per process / TTL file). Off when `ANCHOR_PREFER_LOCAL=1`. | `scripts/anchor_client.py`, `tests/test_anchor_client.py` | Test: mocked newer live id prints one nudge; second `pick` in the same Fleet does not reprint; `prefer_local` prints nothing | mid |
| 5 | Document the shipped check on NVIDIA Build + `anchor models`. CHANGELOG Unreleased Added. Stamp docs sync. | `platforms/nvidia-build/BUILD.md`, `docs/docs/platforms/nvidia-build.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py`; CHANGELOG names `anchor models check` | mid |

## Risks
- Catalog churn / 410 → treat as unreachable candidate; keep current pin.
- Overlay pin vs in-tree default diverge → report both; `--yes` only
  writes overlay. Code default still needs a normal feature commit.
- Chat smoke costs quota → default check is list-only; smoke is `--smoke`
  or equivalent, timeout-bounded.
- Nudge noise on every `work` → once per process and/or TTL; never fail
  the pick because the check failed.
- Lightning nick historically aliases `nemotron-build` → `--yes` updates
  that row's `model:`; nick name stays. Do not silently split endpoints.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- A second vendor key appears in-scope (Gemini, Groq, …) → stop; that is
  `cloud-hosted-free-dev-models`, not this plan
- Architectural decision needed (full Model catalog) → `model-catalog-research`

## Done when
- `anchor models check` (dry-run) reports whether a configured NVIDIA
  Build catalog has a newer preferred free SKU than the pin, with mocked
  tests green and no overlay write
- `--yes` writes only the overlay `model:` after confirm; never prints
  the API key
- Safety/embed/retired ids are never proposed
- Nudge (if shipped) is at most once per process and does not fail
  `Fleet.pick`
- `platforms/nvidia-build/BUILD.md` + docs mirror + CHANGELOG describe
  the shipped command
- `python3 scripts/check_docs_sync.py` is green; targeted pytest on
  touched tests is green
