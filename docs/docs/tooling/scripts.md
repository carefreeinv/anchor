---
sidebar_position: 2
---

# Utility scripts

`scripts/` — Python, OpenAI-compatible everywhere. `pip install -r scripts/requirements.txt`, then point `endpoints.yaml` at your nodes. Model quirks ([Gemma](https://ai.google.dev/gemma/docs/core) system-folding, [Qwen3](https://qwen.readthedocs.io/en/latest/getting_started/quickstart.html)/Nemotron toggles, `<think>` stripping) live in `anchor_client.py`, keyed by each endpoint's `quirks:` block — callers never special-case models.

```mermaid
flowchart LR
  ep["endpoints.yaml"]
  fit["fit_device / router"]
  wo["work_once"]
  fw["fleet_watch"]
  orch["orchestrate"]
  bench["benchmark"]

  ep --> fit
  ep --> wo
  ep --> orch
  fit --> ep
  fw --> wo
  wo --> orch
  bench --> ep
```

## endpoints.yaml

The fleet registry: endpoints with `tier` (swarm / executor / executor-heavy / reasoner / frontier / detached) and a `roles:` map giving tier preference order per role (tuner, executor, critic, planner).

## prompt_tuner.py

Playbook move #3 as a command: `python prompt_tuner.py "fix the login bug"` → a filled task-spec from a cheap model, with honest `TODO(owner):` markers where the rough description was silent. Never invents details — an honest TODO is a success, a plausible invention is a failure. Pass `--target <endpoint-name>` (a name from `endpoints.yaml`) to have it fill the spec's `## Budget` section with that endpoint's `max_context` and a computed output ceiling; without `--target`, or if the endpoint has no `max_context`, both fields read `unspecified`. The tuning model never fills these numbers in itself — tooling overwrites whatever it wrote.

## router.py

The "which tier deserves this task" rule as code: regex heuristics first (free), optional tiny-model classification fallback. `--send` dispatches immediately with the mythos-core system prompt.

Also home to the deferred-catalog pattern for the registry itself: `summarize_endpoints(fleet)` generates a capped one-line-per-endpoint summary (name, tier, context size, one capability phrase — no `base_url`, model name, or quirk values), and `fleet_summary_block(fleet)` wraps it for splicing into a prompt. `orchestrate.py`'s planner phase and `prompt_tuner.py` (only for a routing-related rough task) inject that summary — never the raw registry. Full endpoint detail is a deliberate, on-demand `endpoint_detail(fleet, name)` call, mirrored as the model-fleet MCP's `lookup_endpoint(name)` tool; secrets never leave tooling either way (`ANCHOR_API_KEY`, then `NVIDIA_API_KEY`, then `NGC_API_KEY`, is an environment read at request time, not a registry field). Plan verbs load a gitignored repo-root `.env` with setdefault before that read.

## plan_fit.py

**Which ready plans should I take?** — read-only triage for one worker, so fit is applied mechanically instead of judged from plan headers. Identify yourself with `--tier` / `--model` / `--endpoint`; add `--effort` for cost advice. Prints one `take:`/`skip:` line per plan with the reason, then a claim command for the top pick. It never claims, moves, or leases — pair with `plan_select.py --next --claim`. Exit `0` something eligible, `1` nothing eligible (useful in cron guards), `2` error.

**Grok family:** `--effort` sets **effective** Preferred eligibility (`low`→mid, `medium`/`high`→reasoner, `xhigh`→frontier on 4.6; 4.5 `xhigh` coerces to high/reasoner; omitted → mid). **Other products:** `--effort` is a cost dial only and does not change which plans are eligible. Optional `--profile <tag>` (`coding-agent`, `terminal-agent`, `critic`, `planner`, `general-chat`, `multimodal`, `swarm-local`) adds a soft JSON `specialty_hint` when Preferred lists known tags — mismatch is reported, not a skip. Plans with a human **Assignee** (a name/username/email, or `human`) are shown as skipped with reason `assigned to <who>` — agents never auto-claim them. `--json` for tooling, `--eligible-only` to quiet the skips, `--next` to print just the top path.

```bash
python plan_fit.py --tier mid --effort high        # what can I take, and am I overpaying?
python plan_fit.py --endpoint h100-nemotron --json
python plan_fit.py --tier mid --profile coding-agent --json
python plan_fit.py --tier small --next             # path only, for scripting
```

## release_progress.py

Reports per-**release** completion by scanning plans — never a static member
list. A release groups plans via a self-declaring pointer: any plan may carry
an optional `- **Release:** <slug>` header naming a
`.plans/.releases/<slug>.md` file, which holds only release-level metadata
(`Status`, optional `Target`) and never enumerates members, since a release's
membership grows over time. `--list` prints one line per release
(`slug  status  completed/total complete (N remaining)`); `--status <slug>`
gives the member breakdown; `--json` for tooling. A plan pointing at an
undefined release slug is reported as `unknown-release`, never silently
dropped or counted toward a phantom "complete" release. Orphans are listed in
their own format with no `Status:` column, so they can never satisfy the
completion prompt `/work` and `/review` raise — a release reads complete only
when every plan pointing at it resolves to a real release file and has reached
`completed/`. Orphaned plans also sort **neutrally**, never demoted, so a typo
in a `Release:` header cannot quietly push a plan down the ready queue.

Scanning is read-only for plans. One release-file field is written: `Status:`
is flipped `ready -> open` automatically when a release marked ready gains an
incomplete member (`--no-reconcile` skips it). The `open -> ready` direction is
never automatic — it comes from `--mark-ready` or the interactive completion
prompt.

```bash
python scripts/release_progress.py --list
python scripts/release_progress.py --status v0.3.0
python scripts/release_progress.py --json
```

Two explicit writes, both narrow: `--mark-ready <slug>` flips a release's
`Status:` to `ready` (called by `/work`/`/review` after asking their
once-only "this release is fully complete — prepare it?" prompt, on any
answer — never automatically). The `--list`/`--status`/`--json` paths also
run an automatic, prompt-free **reopen** pass by default (`--no-reconcile` to
skip it): a `ready` release that gained a new incomplete member — a fresh
plan pointed at it, or one bounced back out of `completed/` — flips back to
`open` so the completion prompt can fire again once it's genuinely done.

`plan_select.py`'s ready-lane picker consults the same completion data as a
**soft** tiebreak: a ready plan in the release closest to 100% complete sorts
earlier than one in a barely-started release or no release at all — but only
among plans that already share the same `Priority` and `Value`. It can never
promote a `P2` plan ahead of a `P1`, or `medium` ahead of `high`.

## plan_store.py

The one access point for plans on disk. Every workflow script (`plan_select`, `plan_lease`, `plan_board`, `check_plans`, `fleet_watch`, `pending_merges`, `release_progress`, `work_once`, `orchestrate`, the project-orchestrator MCP) lists lanes, finds a slug, reads a plan and moves it between lanes through this module. Callers see lanes, slugs and `rel` strings (`<lane>/<name>`, the lease key), never a file extension, glob or file-vs-directory distinction. The layout itself is one `Layout` class (today: one `<slug>.md` / `<slug>.local.md` file per plan). `tests/test_plan_store.py` runs the unchanged callers against a second, folder-per-plan layout and fails if any caller still spells out the file layout. Dot-directories under `.plans/` (`.leases/`, `.releases/`) are sidecars, not lanes, so `check_plans.py` no longer reports `.releases/` as an unknown lane.

## plan_changes.py

Reads and checks a plan's optional **change map**: one fenced `yaml` block under a `## Change map` heading with `version: 1` and a `changes` list (`id`, `path`, optional `symbol`, `action` = `modify` / `add` / `remove`, `why`, `steps`). The reader is stdlib only and accepts exactly that shape; an error names the plan and line. `python scripts/plan_changes.py <plan> [--root DIR]` exits `1` for an invalid map or a `modify` / `remove` target that is not in the tree, `0` otherwise, including for a plan with no map. `anchor draft --promote` refuses a plan that fails this check. `orchestrate.py --plan-file` stops before any model call on an invalid map, logs a `change-map-missing` event for each absent target, and sends each task the files and symbols its step's entries name: a Python definition or a Markdown section whole when it fits the excerpt budget, otherwise the lines around the name. A plan without the block works as before.

## changelog_layout.py

Finds where a project keeps unreleased notes: `CHANGELOG.md` alone, `changelog.d/` fragments (`<slug>.<type>.md`), or another tool's files (Towncrier, scriv, Changie, or a `changelog.d/` without Anchor's README), which it leaves alone. With no flag it reports the layout, and exits `1` if a fragment could not be folded. `--migrate` moves each `## [Unreleased]` bullet into its own fragment and commits nothing. `anchor release`, `anchor watch --release` and `commit_prep.py` use the same module. See [Changelog layouts](/skills/release#changelog-layouts).

## anchor_ops.py

Transport-neutral operations registry for `anchor plans | work | review | draft`. Each verb/action is a named handler (`plans.list`, `work.claim`, `review.review`, …) with typed params, a `mutates` flag, and a `requires` class (`operator` / `model` / `harness` / none). Adapters supply an `Answers` port (the CLI prompts; a headless or MCP adapter never answers) and a `Ctx`. Handlers call `plan_store` / `plan_select` / `plan_lease` / `work_once` / `merge_feature` and add no rules of their own. Safety (no answer-substituting flag, ff-only merge onto integration, never `main`, no nested model when headless) is enforced here, not in the CLI.

## anchor_cli.py

The terminal adapter over `anchor_ops.py`, reached through `anchor.py` when the first argument is a verb. Parser, interactive prompts, text/JSON rendering, exit-code mapping. It emits JSON when headless, never prompts, merge or start a model without an operator in the terminal, and exit `3` when an answer is required. Contract and per-verb split: [Plan workflow verbs](/tooling/plan-verbs).

## plan_parse.py

Mechanical (no-LLM) plan parsing + triage primitives shared by `plan_select.py`, `plan_fit.py`, and daemon entrypoints. `strip_code_fences(text)` blanks fenced code block bodies before any header regex runs, so a plan that quotes an example header inside a fence (a doc walkthrough, `anchor/templates/plan.md` itself) is never read as the plan's own field. `safe_read_text(path)` never raises — a corrupt or unreadable `.local.md` returns `(None, reason)` instead of crash-looping a daemon poll. `triage_plan(record, worker)` is the three-way accept/skip/reject verdict a daemon wants: **reject** (unreadable, missing `## Goal`, human Assignee, unmet deps, underqualified — never eligible for this worker, full stop), **skip** (overqualified, or leased by another agent — eligible for someone else), **take** (good/unknown fit, deps met, agent-assignable). This is a strict superset of `plan_fit.py`'s existing binary take/skip CLI output, which is unchanged.

No new runtime dependency: `scripts/` is designed to be copied standalone into consumer projects, so a maintained CommonMark library was considered and deliberately not added — a fence-aware line scan gets the real-world robustness win (quoted examples can't leak into a plan's own fields) without one more `pip install` for every project that scaffolds Anchor.

## work_once.py

Headless puller for multi-tier fleets: same priority + Preferred-models fit + **Depends on** checks as interactive `/work` — **ready lanes only** (never bare-picks in-progress), one claim per invocation (optional `--max-plans N`). Each worker passes `--tier` or `--endpoint` and a unique `--agent-id`; a claim **moves** the plan to `.plans/in-progress/` and writes its lease under `.plans/.leases/` atomically. Other agents ignore foreign in-progress work; there is no silent reclaim. Keep a long job alive with `--heartbeat`, take over a crashed worker's expired lease with `--recover`. Unmet dependencies are skipped (`--no-dep-check` to override). A plan whose **Assignee** is a human is refused even by name (`--allow-assigned` to force). Park half-baked/stuck work: `--park ambiguous|blocked`. Return to ready: `--return-ready`. Parallel code edits: **`worktree_for_agent.py`** or `work_once.py --ensure-worktree` (one worktree per agent-id under `var/worktrees/`). Exit `1` means idle backlog (normal for cron). Full setup: [Fleet workers](/tooling/fleet-workers).

`--triage` is the explicit **mechanical-only** entrypoint: prints one `take:`/`skip:`/`reject:` line per ready + own-in-progress plan via `plan_parse.triage_plan`, never claims, moves, or dispatches, and never opens a network connection — no LLM is ever consulted for the decision. Exit `0` when at least one plan is a take, `1` otherwise. `fleet_watch.py --triage` mirrors it for the systemd/cron wrapper.

```bash
python work_once.py --list --tier mid --agent-id mid-1
python work_once.py --once --endpoint h100-executor --agent-id mid-1 --run
python work_once.py --triage --tier mid --agent-id mid-1     # mechanical only, no LLM/network
python work_once.py --path .plans/in-progress/x.md --park blocked --agent-id mid-1
```

Shared selection: `plan_select.py` (fit + deps, built on `plan_parse.py`). Claims + moves: `plan_lease.claim_and_move` / `park` / `return_to_ready`.

A worker bound to a **local** endpoint also honors the site inference-load policy: when the published level bars its tier it refuses **before** claiming and exits idle. `--local-worker` marks a tier-only worker as local; `--ignore-load` overrides for one run. See [Site load via MQTT](/tooling/site-load).

## inference_load.py

Site inference-load policy: honor a centrally published cap on **local** inference. Stdlib-only read path — consumers read a JSON mirror (`.anchor/inference-load.json`), and only `--watch` needs `paho-mqtt`. Levels `off|low|mid|high` map to allowed fit tiers; `ttl_s` is measured against local receipt, and a missing/stale/corrupt policy falls back to the configured fail-safe (`hold` by default — treat as `off`). Opt-in: unconfigured projects resolve to `high` from source `disabled`. Cloud tiers are never capped. Full contract: [Site load via MQTT](/tooling/site-load).

```bash
python inference_load.py --status --tier mid
python inference_load.py --watch                    # subscribe + mirror
python inference_load.py --set low --reason grid-peak   # no broker needed
```

## mqtt_load_publish.py

Operator-side publisher for the level above — same configuration, so a publisher and consumer on one host agree by construction. `--retain` so late workers see the current level (pair it with `--ttl`), `--dry-run` to print the payload, `--mirror` to also write the local cache.

```bash
python mqtt_load_publish.py off  --reason grid-peak
python mqtt_load_publish.py high --reason solar-surplus --ttl 900 --retain
```

## plan_board.py

Read-only, zero-dependency terminal kanban board for a project's `.plans/`: **Drafts | Ready | In Progress | Review Needed | Completed**, each column sorted by the same Priority → Value → mtime order as `/work`. Header shows rolling 7-day throughput (**Completed** / **Processed** into `review-needed/`), preferring `.plans/logs/*.csv` event files when present and falling back to git-commit-time/mtime otherwise. Each card shows a brief label for its most recent logged event, if any. Never writes to `.plans/`.

**`--json`** dumps the same board as stable **schema_version 1** JSON (columns, per-plan slug/lane/title/priority/value/preferred/depends_on/assignee, throughput, optional `last_event` from the log) — for CI, dashboards, and other projects that should not import Anchor internals or talk MCP. Single frame (implies `--once`); `--include-parked` adds Ambiguous/Blocked the same way as the TUI. Lane is always the filesystem directory (`bugs`, not `Ready`); column name is separate. Exit `1` only when `.plans/` is missing.

```bash
python scripts/plan_board.py               # live, redraws every 60s
python scripts/plan_board.py --once         # single frame, for piping/CI
python scripts/plan_board.py --json         # machine-readable board dump
python scripts/plan_board.py --json --include-parked
python scripts/plan_board.py --include-parked --no-color
```

Column color accents: green (Completed), yellow (Review Needed), orange (In Progress), red (everything else) — an accent only, never the sole signal; column names stay authoritative under `--no-color` or on non-TTY output (auto-disabled).

## batch_dispatch.py

Selection + preparation for **parallel** `/work` (`/work --batch [N]`, default
`N=10`): picks up to `N` ready plans whose declared `## Likely touch points`
don't overlap, then claims each and creates its own worktree via
`worktree_for_agent.py` — reusing `plan_select.py`'s existing Priority →
Value → fit → Depends-on rules unchanged. A plan with no touch-point data is
excluded from the batch (it still runs through ordinary serial `/work`).
**Never spawns an agent itself** — its output is a prepared batch (plan path,
worktree path, feature branch, agent-id per entry) for an operator or
orchestrating session to hand to K separate executor sessions.

```bash
python scripts/batch_dispatch.py --root . --max 10 --tier mid            # preview only
python scripts/batch_dispatch.py --root . --max 10 --tier mid --claim    # claim + worktree the batch
```

Partial success is normal: a claim race on one plan (another agent grabbed it
between selection and claim) reports the rest of the batch as prepared, not an
all-or-nothing abort.

## fleet_watch.py

Implementation behind [**`anchor fleet-watch`**](/tooling/plan-verbs) and the [**`/fleet-watch`**](/skills/fleet-watch) skill. Direct script for automation: `--project`, `--status`, `--list` / `--once`, `--emit systemd|cron`, `--install-user` (systemd **user** units; reboot-safe with linger). Event-driven `work_once --watch` is the default emit; `watch=0` restores interval-only oneshots. See [Fleet workers](/tooling/fleet-workers).

```bash
python fleet_watch.py --project /path/to/app --status
python fleet_watch.py --project /path/to/app --emit systemd \
  --worker tier=mid,agent=mid-1,interval=5m
```

## pending_merges.py

Advises which finished work is committed but **not yet merged** into integration. For each local branch it counts commits the merge target doesn't have — `feature/*` → `dev`/`develop` (else `main`/`master`), and `dev`/`develop` → mainline — and flags any `feature/<slug>` that matches a plan under `.plans/completed/` as **completed work awaiting merge**. Advisory by default; pass `--exit-code` to return `1` when anything is pending (for a coordinator, monitor, or CI to surface), `--json` for machines.

```bash
python pending_merges.py                 # human table
python pending_merges.py --json --exit-code
```

## orchestrate.py

The whole loop: plan (planner role or `--plan-file`) → split into tasks → execute each in a fresh context → verify with your `--verify` command and, for `--plan-file`, the step's own **Verify by** cell → two-strike escalate or `--hold-on-fail` (detached mode) → fresh-context critic review → JSON run report. Format-gates every executor output (missing footer = failed attempt). Pass `--scope-spec <task-spec.md>` (with `--worktree <root>`) to run the **scope gate** before `--verify`: a change outside the spec's `## Files in scope` marks the task `failed-scope` and tests never run. Before every dispatch attempt it also runs a **budget gate** against the picked endpoint's request limit — its `max_context`, or 32,768 tokens for a remote endpoint that declares none — with the reply's tokens (up to half the limit) held back. An over-limit prompt is trimmed in a fixed order: the retry history, then files (largest first: the step's own files, then context files), then the plan outside the current step; the task itself is never trimmed. A plan over 24,000 characters is always sent as its header, headings, Goal and the current step's row. What is still over after that is marked `failed-budget` and not sent, because an oversized task means it was decomposed wrong, not that it needs a retry; the trims are printed and written in the attempt's transcript header. Roles are also harness-enforced per phase via the `roles.py` capability map: writes made during the planner phase outside `.plans/**`, executor writes into `.plans/**` (or its own spec), or any critic write are **role violations** — logged as events, marked `failed-role` on the task, and the run exits `4` after still emitting its outputs. Role transitions (plan approved → executors spawned → review) are explicit logged events. A task that runs out of room does not fail: at `HANDOFF_THRESHOLD` (80%) of the prompt's room — the request limit above, less the reply reserve — the dispatch carries a **budget notice** telling the executor to emit a handoff instead of a partial answer, and a handoff reply is detected *before* the footer gate (a handoff has no `## Result` footer by design) and respawned as a **fresh** continuation — `--max-respawns` (default 2, `0` disables). Each continuation restates the original task, carries forward accumulated done items and decisions as off-limits, and dispatches only the remaining sub-specs. Past the cap the task is reported back to the planner as a decomposition error rather than respawned again. Often invoked by `work_once.py --run` after a claim.

**Per-step Verify by.** With `--plan-file`, each Steps row's `Verify by` cell is run in the worktree after the edit is applied. Only backticked commands count: ones starting with `pytest`, `python`, `ruff`, `mypy`, `npm`, `make`, `cargo`, `go`, `node`, `tsc`, `eslint`, `shellcheck`, `phpunit` or `rspec`, or naming a `.py`/`.sh` script with arguments (found in the worktree). They run without a shell, with a 10-minute limit each. A non-zero exit fails the attempt, the end of its output goes into the retry prompt, and a task that never passes is `failed-verify`. A cell with no such command, or one that needs a shell, expects a failure or names a tool that is not installed, marks the task `unverified`: it is not `ok`. A run whose only non-`ok` tasks are `unverified` exits `6`; `anchor work` (exit `3`) and `work_once.py` (exit `2`) then commit the work as partial and leave the plan in `in-progress/`. Check those steps by hand, then `anchor work --finish <slug>`. Tables without a `Verify by` column, numbered-list plans and `--goal` runs have no per-step check.

## handoff.py

The machine side of `anchor/templates/handoff.md`. `looks_like_handoff(text)` is a cheap structural check (all five required headings) so the orchestrator can tell a handoff from a normal result; `parse_handoff(text)` is a strict parse into `Handoff` (done, remaining sub-specs, decisions, files touched, concerns) that **raises** on remaining work with no `Verify by:` line — an undispatchable "finish the rest" item is what makes continuations fail, so it earns one corrective retry rather than a shrug. `check_scope_shrinks(handoff, in_scope)` rejects remaining work naming paths the original spec never allowed (reusing `scope_gate.path_matches` — compaction is a convenient place for scope creep to hide, and widening stays the planner's call). `accumulate(previous, latest)` folds earlier windows' history into the newest handoff so window 3 still knows what window 1 finished; `build_continuation(task, handoff, window=…)` produces the next window's task text — original task, done work and decisions marked do-not-redo/do-not-reverse, remaining sub-specs only.

## roles.py

The role→capability map behind ANCHOR.md's role-separation bullet — planner / executor / critic as **harness-enforced capability sets**, not prompt framing, in one module so nothing re-declares role powers elsewhere. Each `RoleCapabilities` carries writable-path allow/deny globs (reusing `scope_gate.path_matches` — one glob implementation), a `can_dispatch` flag (orchestrator only), and the MCP toolset the role may see. `check_role_writes(caps, paths)` classifies a phase's writes; unlike the scope gate it is always active (an empty allowlist means read-only). Consumed by `orchestrate.py` (per-phase enforcement) and the project-orchestrator MCP server (`--role` toolsets). Reads stay unrestricted for every role — only writes and dispatch are gated.

`orchestrate.py` appends a **claimed-vs-actual** row to `var/fleet-metrics/outcomes.jsonl` per task (override with `--metrics-ledger PATH`, disable with `--metrics-ledger ''`). The row is written **after** the executor's role check, not at the verify step, so it can carry that task's `role_verdict` — a task can pass verify and still have written outside its role boundary, and a row written earlier would score that run as an accurate claim. See `fleet_metrics.py` / `fitness_report.py`.

## fleet_metrics.py

Parse an executor `## Result` footer claim (`success` / `should-work` / `blocked` / `unparseable`), pair it with the actual verify exit (plus optional `scope_verdict` and `role_verdict`), and append metadata-only JSONL under `var/fleet-metrics/outcomes.jsonl`. No prompts or task bodies — safe even when `var/` is untracked.

## fitness_report.py

Read-only aggregate of the outcomes ledger: per-model claim accuracy, verify pass-rate, unparseable rate. Rates with **n < 5** are withheld. A row whose `role_verdict` is `fail` never counts toward positive claim accuracy — the executor reached that green by writing outside its boundary, so "it worked" is not a claim worth scoring as accurate. Does **not** rewrite `model-fitness.md` — humans update prose from the report.

```bash
python fitness_report.py
python fitness_report.py --json
python fitness_report.py --ledger var/fleet-metrics/outcomes.jsonl
```

## scope_gate.py

Machine-enforces mythos-core rule 7 ("scope is sacred"). `check_scope(diff_paths, in_scope, allowed_generated)` is a pure classifier; `worktree_changes(root)` reads the git diff (tracked vs HEAD + untracked); `enforce_scope(...)` combines them. Any changed path outside the task spec's `## Files in scope` (or an `Allowed generated files:` allowlist) is a violation. Globs are gitignore-style: `*` within a segment, `**` across segments, trailing `/` for a subtree, plain paths match exactly or as a directory prefix. Use as a **verify pre-step** so tests never run on an out-of-scope diff — `python scope_gate.py --root . --spec spec.md && pytest -q` (exit `3` = violation) — or via `orchestrate.py --scope-spec`.

## benchmark.py

Playbook move #5: your tasks (JSONL with pass regexes) across your endpoints → CSV + per-endpoint pass-rate/latency table. That table *is* your routing policy, derived from your own data instead of leaderboards.

## fit_device.py

The on-ramp for the [personal-devices tier](/hardware/personal-devices):

```bash
python fit_device.py --probe                 # detect OS/RAM/GPU/WSL + install tips + fit
python fit_device.py --memory 48 --backend metal
python fit_device.py --list
```

`--probe` prints machine facts, **markdown-friendly install links** (WSL, CUDA, llama.cpp, Ollama, vLLM, MLX), then **two** fit answers: **Max fit** (largest under the usable budget) and **Default for wire** (memory-safer pick for Aider / `.env` / launcher, using free/available RAM when known; WSL/iGPU/≤24GB biases smallest under pressure). `--emit-endpoint` emits the **default-for-wire** stanza using a **Reachable API** `base_url` — discovered by probing guest loopback → default gateway → `resolv.conf` nameserver, so stanzas do not blindly use dead `localhost` when Ollama only answers on the Windows host. On **WSL**, it also queries the **Windows host** via `powershell.exe` (RAM/CPU/GPUs) so recommendations use bare-metal capacity and prefer a **host** model executor. Manual `--memory` / `--backend` still work. Memory is a conservative weights+KV+overhead estimate — confirm with `benchmark.py`. Agent UX: [**`/local-models`**](/skills/local-models).

## aider_repo_map_preflight.py

One-block warning when the worktree has **deleted tracked files** or **HEAD paths missing on disk** — the class of stale index that makes Aider print dozens of “Repo-map can't include … not from git?” lines (Aider maps roughly `HEAD` ∪ index; `git add -u` alone is not enough). Optional confirmed `--write-aiderignore` / `--stage` (never commits). Full operator notes: `platforms/aider/REPO_MAP_PREFLIGHT.md`.

```bash
python aider_repo_map_preflight.py
python aider_repo_map_preflight.py --ok-exit          # warn-only for launchers
python aider_repo_map_preflight.py --write-aiderignore --yes
python aider_repo_map_preflight.py --stage --yes      # prep commit; no auto-commit
```
