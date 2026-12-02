# Plan: Opt-in Jev judgments in the Anchor CLI

- **Value:** high
- **Priority:** P2
- **Slug:** cli-jev-typed-judgments
- **Preferred models:** reasoner, mid, coding-agent
- **Assignee:** ai
- **Depends on:** cli-jev-optional-install
- **Release:** cli-follow-on

## Likely touch points
- `scripts/jev_judge.py` (new) — subprocess wrapper: noul/choice/score, timeouts, missing-binary
- `scripts/anchor_ops.py` — opt-in call sites only
- `scripts/plan_select.py` — `classify_fit` stays rule-first; Jev only on `unknown`
- `scripts/anchor_cli.py` — `--jev` / `ANCHOR_JEV=1` flag plumbing
- `scripts/apply_executor_diff.py` — optional noul “is this applyable?” already has `reply_has_applyable`
- `tests/test_jev_judge.py` — fake `jev` on PATH
- `docs/docs/tooling/cli.md` — when Jev runs vs default zero-token path

## Progress
- [ ] Step 1: Inventory CLI decisions vs Jev primitives
- [ ] Step 2: `jev_judge` wrapper + tests with a fake binary
- [ ] Step 3: Wire **only** the allowlisted call sites behind opt-in
- [ ] Step 4: Fail closed to existing rules
- [ ] Step 5: Docs: optional, encouraged for token spend
- [ ] Done when holds

## Goal
Operators who **choose** Jev (`ANCHOR_JEV=1` or `--jev`, with `jev` installed) get typed judgments on a **small allowlist** instead of chat completions, which **reduces token spend**. Jev is **cool and recommended to consider**, **never required**. Default verbs stay fully usable with Jev absent and still spend **zero generated tokens** on the harness path.

## Context read
- Jev primitives (TypeSafe System One): **choice** (unordered closed set), **score** (ordered rubric), **noul** (P(true)). Not free-text, not a coding agent, not a replacement for `orchestrate.py`. Carrying out plan Steps and the review critic is **`cli-harness-free-work-review`** (`anchor work --run`, `anchor review --delegate`) — same CLI, other engine.
- `cli-lightweight-decision-budget` (features, open): default path zero tokens; typed finite outputs; “the CLI itself contains no model.” Jev is **delegation**, same family as `--run` / fleet chat — explicit, off by default.
- `scripts/plan_select.py` `classify_fit` — already typed (`good` / `overqualified` / `underqualified` / `unknown`) from rules. Keep as the default; Jev is a fallback when the rule set returns `unknown` **and** opt-in is on.
- `scripts/anchor_cli.py` `Answers.choose` / `op_review` `REVIEW_CHOICES` — operator TTY choices stay human; do not silently replace `answers.choose` with Jev.
- `reply_has_applyable` — structural probe; a noul is optional extra, not a replacement for parse.
- `cli-jev-optional-install` — provides `jev` on PATH; this plan must no-op without it.
- Companion: `cli-harness-free-work-review` — model-driven Steps/critic on the same CLI.

## Depends on (detail)
- `cli-jev-optional-install` — without the binary, there is nothing to call.
- Soft coord: `cli-lightweight-decision-budget` — default path remains zero tokens; Jev calls count as **opt-in generated-decision** (API round trip, not chat tokens in-process) and must be excluded from the default-path budget measurement.
- Soft coord: `decision-graph-token-efficiency-review` — if measuring Jev latency, reuse that methodology.

## Where Jev **is** appropriate (allowlist)

The product story: **consider Jev** wherever a closed `noul` / `choice` / `score` would replace a chat round-trip (fit-unknown, mixed promote, empty-work, optional critic-shaped gates). That is the token-spend win. Still use Jev only when (a) the output is already a finite type, (b) a local rule is weak or would otherwise spawn a **chat** completion, (c) failure can fall back to the current rule. Never block a verb on Jev.

| Site | Primitive | Question shape | Fallback if jev missing/fails |
|------|-----------|----------------|-------------------------------|
| `classify_fit` when rules say `unknown` | **choice** `good` / `overqualified` / `underqualified` | “Which fit label matches this plan vs this model?” | keep `unknown` (today) |
| Draft `--promote` lane inference when body signals mixed | **choice** `bugs` / `features` | “Is this a fix or a new capability?” | existing heuristic / ask operator |
| Empty-work / no-op executor reply (coord with `no-empty-work-to-review-needed`) | **noul** | “Did this reply change the tree in a way that satisfies Done when?” | existing empty-diff checks |
| Critic-style gate **inside CLI** if a future auto-review path needs ACCEPT/REVISE without a chat critic | **choice** `accept` / `revise` | closed verdict | do not auto-review; leave to `/review` |
| Optional draft Value/Priority suggestion (`anchor draft` helper only) | **score** or **choice** P1–P3 | ordered priority | omit suggestion |

## Where Jev is **not** appropriate

Lane moves, leases, git, `--help`, `--list`, heartbeat, merge/scoped-merge gates, `Depends on` parsing, FORMAT footer detection that is already structural, replacing operator `answers.choose` on `/review`. Orchestrate **executor** and **critic** roles are chat models on purpose and live in the CLI via `cli-harness-free-work-review` — they are out of Jev, not out of `anchor`.

## Constraints
- **Not required.** Off by default. No Jev subprocess unless `ANCHOR_JEV=1` or `--jev`.
- **Encourage once, never nag.** Docs + `anchor deps` (and at most **one** stderr hint on a chat-heavy path such as `--run` when `jev` is missing) should invite the operator to consider Jev to cut token spend. No hint on `--list` / `--help` / heartbeat. Hint copy is invitational (“consider `anchor deps` / Jev for cheap typed decisions”), never an error.
- Missing binary, missing key, timeout, non-zero `jev` → **fail closed** to the pre-Jev rule; never crash the verb. With `--jev` set and jev missing: one stderr notice, then today’s behavior.
- Do not import a TypeSafe SDK into `anchor` if `jev` CLI suffices (keeps dep budget).
- Do not send plan bodies that contain secrets; pass truncated state (goal + headers + short excerpt).
- Timeouts: short (e.g. 5s); Jev must not block `work --list`.
- Unattended `work_once` / fleet-watch: Jev stays off unless the operator set `ANCHOR_JEV` in that unit’s env **and** the site is on the allowlist.
- Python 3.10+, stdlib `subprocess`.

## Conventions
Thin wrapper module; callers pass typed question structs; parse `jev --json` / `--value` only. Tests use a fake executable, never the live TypeSafe API.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write the allowlist table into code comments / a constant `JEV_SITES`; drop any site that is already a pure function | `scripts/jev_judge.py` (new) | table matches this plan; no extra sites | reasoner |
| 2 | Implement `jev_available()`, `noul` / `choice` / `score` wrappers: PATH, env, timeout, JSON parse, typed return or `None` | `scripts/jev_judge.py`, `tests/test_jev_judge.py` | fake `jev` on PATH; missing binary → `None`; timeout → `None` | mid |
| 3 | Gate with `jev_enabled(args, env)`; wire **fit-unknown** and **promote-ambiguous** first (highest leverage, smallest blast radius) | `scripts/plan_select.py`, `scripts/anchor_ops.py` draft promote, CLI flag | default tests unchanged; with fake jev + `--jev`, unknown fit becomes a choice label | mid |
| 4 | Optional third site: empty-work noul **only if** `no-empty-work-to-review-needed` still needs a fuzzy check after structural diff; otherwise skip | `scripts/work_once.py` or `anchor_ops.op_work_claim` | default auto-finish behavior unchanged without `--jev` | mid |
| 5 | Docs: Jev optional; **consider it to reduce chat-token spend** on allowlisted judgments; allowlist; fail-closed; zero-token default without Jev | `docs/docs/tooling/cli.md`, CHANGELOG | Docs say optional + encouraged; `check_docs_sync.py` 0 | small |

## Risks
- Fighting `cli-lightweight-decision-budget` if someone enables Jev on the default path → flag + env only; CI default-path measurement must not set `ANCHOR_JEV`.
- Prompt-injection via plan files into Jev state → truncate; never execute Jev output as shell.
- Latency / paid API on every `--list` → do not call Jev from list/heartbeat; only allowlisted sites.
- Over-trusting noul as a boolean → threshold in code (e.g. ≥ 0.8), treat mid band as fallback.

## Escalation triggers
- A site needs free-text → it is not a Jev site; use orchestrate/chat or a human.
- Fit-unknown Jev disagrees with operator-named `--endpoint` → prefer the named endpoint; Jev must not override explicit flags.
- Live API required to develop → stop; fake binary is enough for this plan.

## Done when
- Default `anchor` verbs (no `--jev`, unset `ANCHOR_JEV`) never spawn `jev` (test with PATH hijack).
- With `--jev` and a fake `jev`, at least **classify_fit unknown** and **ambiguous promote** consume typed answers and fall back on wrapper `None`.
- Missing jev + `--jev` degrades to today’s behavior with a single stderr notice.
- No new required Python package.
- Docs state the allowlist, that Jev is **optional**, and that operators should **consider it** to spend typed judgments instead of chat tokens.
- Default `anchor` with Jev absent is a complete product; CI does not require `jev`.
- `python3 -m pytest -q tests/test_jev_judge.py` plus existing CLI tests green.
