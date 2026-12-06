# Plan: Nemotron endpoints are rated `reasoner` but only manage low-complexity plans

- **Priority:** P1
- **Slug:** nemotron-overrated-as-reasoner
- **Preferred models:** reasoner
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `executor-reply-cap-8192-truncates`, `remote-context-firewall` (those failures are separate from the capability gap described here)

## Operator finding (2026-12-06)
Nemotron is disappointing in capability. The current model is only qualified to work low-complexity plans.

## Goal
Anchor's ratings for the Nemotron models match what they have been seen to do. As executors they get only low-complexity (`small`) plans by default, so `/work` and watchers stop giving them `mid` work they then fail.

## Context read
- Ratings today:
  - `scripts/anchor_client.py: _nvidia_build_fallback()` hard-codes `tier="reasoner"` for the built-in `nvidia-build` endpoint (currently `nvidia/nemotron-3.5-lightning-30b-a3b`).
  - The operator's `nemotron-build` row (`nvidia/nemotron-3.5-super-vl-120b-a12b`) in `~/.config/anchor/endpoints.local.yaml` is `tier: reasoner`.
  - `anchor/model-fitness.md` lists "Nemotron Super/Ultra (NIM)" as `critic`, `planner`, and "executor only thinking-off".
  - `anchor/templates/plan.md` lists "Nemotron thinking-on" under `reasoner`.
- Evidence, consumer project `drone-module-cargo-receptacle`, plan `roof-target-generator` (Preferred models `mid, coding-agent`; one ~500-line Python script plus a test and a README), six or more `anchor work` runs between 2026-12-03 and 2026-12-06:
  - No run produced a generator that works. Each run repeated the same defect: the signed QR payload `ID|signature` is encoded in QR alphanumeric mode, which cannot hold `|`. The QR library names the fix in its own error ("Proposal: byte"). Retries did not apply it.
  - An earlier run wrote a test that imports `base45`, which is not installed and is not in its requirements file.
  - Earlier runs marked steps done without the work being there (since fixed by `work-step-verify-by-never-run`).
  - nemotron-build: with the 8192 reply cap, the replies were empty (the reasoning used the whole budget). With 32768, the request timed out at 600 s. It never returned an answer that could be judged.
  - nvidia-build (lightning 30B): its replies were cut off before the footer, or the code it wrote failed its check.
- Fewer than 5 runs per model are in `var/fleet-metrics/outcomes.jsonl`, so `fitness_report.py` would withhold the rates. This bug rests on the operator's judgment plus the record above, which the "Observed data" section of `model-fitness.md` allows.

## Constraints
- Default executor tier for the Nemotron NIM models becomes `small`, for both the built-in fallback and the documented guidance. Critic and planner roles are a separate question: record a decision, and do not leave them rated `reasoner` by default.
- An operator can still override the tier in `endpoints.local.yaml`. Document the override; do not edit the operator's file from Anchor code.
- Fit gating then keeps them away from `mid` and higher plans by default. A named slug with `--no-fit-check` still works.
- If lowering the fallback's tier leaves a `mid` plan with no eligible endpoint, the CLI says so before claiming (see `harness-delegates-work-to-anchor-cli`), instead of running the plan on an underqualified model.
- Date-stamp the `model-fitness.md` change and cite this evidence. Do not quote vendor scores as if they were measured here.

## Decision
Decided 2026-12-06 (step 1), on the operator's finding and the run record above.

| Model id (NVIDIA Build) | Registry tier | Fit tier | Executor | Critic / planner |
|---|---|---|---|---|
| `nvidia/nemotron-3.5-lightning-30b-a3b` | `swarm` | `small` | small plans only | last resort only |
| `nvidia/nemotron-3.5-super-vl-120b-a12b` | `swarm` | `small` | small plans only | last resort only |
| any other Build model id | `swarm` | `small` | small plans only, with an `unrated` note | last resort only |

- The rating is keyed by model id (`nvidia_build_probe.BUILD_MODEL_TIERS`). A model id without an entry is treated as `small` and named as unrated in the fleet note, so a new release is re-rated on purpose rather than silently promoted.
- Critic and planner: not rated `reasoner` any more. The built-in endpoint stays reachable for those roles only through the existing last-resort fallback (`Fleet.pick` uses NVIDIA Build when no endpoint of the role's tiers is healthy), and the fleet note says so. No evidence here says it is a good critic; the fallback keeps `anchor review` from failing outright on a machine with nothing else.
- Bare `anchor work --run` with no `--tier`/`--endpoint` takes its worker tier from the best executor it can reach (the pre-claim probe), so a Nemotron-only fleet claims only `small` plans; `--no-fit-check` and an explicit `--tier` still override.
- Operators override per row in `~/.config/anchor/endpoints.local.yaml` (`tier:`); Anchor never edits that file.

## Likely touch points
- `scripts/anchor_client.py: _nvidia_build_fallback()`
- `scripts/nvidia_build_probe.py` (if the tier should follow the chosen model)
- `anchor/model-fitness.md` (Nemotron row, review date), `anchor/templates/plan.md` (tier table)
- `scripts/endpoints.yaml` example comments
- `tests/` for endpoint tier and fit selection
- `CHANGELOG.md`

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Decide the default tier and roles for each Nemotron NIM model (executor `small`; critic and planner either kept with a reason or lowered) and record it here under `## Decision` | this plan | decision section present | reasoner |
| 2 | Set the built-in `nvidia-build` tier from the decision | `scripts/anchor_client.py`, `scripts/nvidia_build_probe.py` | `pytest tests -k "nvidia or endpoint"` | mid |
| 3 | Update the doctrine: the `model-fitness.md` row with the evidence and date, and the tier table in `plan.md` | `anchor/model-fitness.md`, `anchor/templates/plan.md` | `pytest tests` | mid |
| 4 | Test: with only the built-in `nvidia-build` endpoint, a `mid` plan is not claimed, and a `small` plan is | `tests/` | `pytest tests` | mid |
| 5 | CHANGELOG, plus a note telling operators to update their own `nemotron-*` rows | `CHANGELOG.md` | `pytest tests` | small |

## Risks
- Operators who rely on the free NVIDIA endpoint as their only executor will see fewer plans picked up. That is the intended effect; the message must say why and what to add.
- Later Nemotron releases may be better. Tie the rating to model ids, not to the name "Nemotron", so a new model gets re-evaluated rather than inheriting `small`.

## Done when
- The built-in fallback and the doctrine rate the Nemotron NIM models as `small` executors by default, with the decision on critic and planner roles recorded.
- `anchor work` with only Nemotron endpoints does not claim a `mid` plan unless the operator passes `--no-fit-check`.
- `pytest` passes.

## Progress
- [x] Step 1: decide the ratings (see `## Decision`)
- [x] Step 2: built-in `nvidia-build` endpoint rated by model id (`swarm` → fit `small`), unrated ids flagged
- [x] Step 3: `model-fitness.md`, plan template and docs mirrors re-rated, dated 2026-12-06
- [x] Step 4: bare `anchor work --run` takes its worker tier from the best reachable executor; a small-only fleet leaves `mid` plans unclaimed and says why
- [x] Step 5: CHANGELOG `[Unreleased]` entry with the `endpoints.local.yaml` override note
- [x] Done when holds — full gate green (1998 passed, ruff clean, docs in sync), commit `3ea339f` on `feature/nemotron-overrated-as-reasoner`

**Merge order:** this branch is stacked on `feature/harness-delegates-work-to-anchor-cli` (it builds on that branch's pre-claim executor probe) — land that one first. It and `feature/executor-reply-cap-8192-truncates` both edit the `nvidia-build` `Endpoint(...)` block in `scripts/anchor_client.py`; expect a small conflict there and keep both changes (`tier=` from this branch, the `min_completion_tokens` quirk from that one).

**Test-harness note:** `tests/test_multi_watcher.py` now stubs `executor_blocker` in its fake watcher subprocess; before, those subprocesses probed the machine's real fleet, so their outcome depended on which endpoints the machine could reach.

## Handoff
handed to /review 2026-12-06
