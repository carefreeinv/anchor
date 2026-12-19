# Plan: Claude and Grok must delegate work to the `anchor` CLI by default

- **Priority:** P1
- **Slug:** harness-delegates-work-to-anchor-cli
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Operator requirement (2026-12-03)
If running `anchor work` does not immediately return a "no models" message or similar, both Claude and Grok must, by default, delegate all work to the tooling the `anchor` CLI provides.

## Goal
In a Claude or Grok session, a work request runs through `anchor work`, and the session does the work itself only when the CLI says it cannot, or the operator asks for that.

## Context read
Interactive bare `/work` in a Claude session, 2026-12-03, consumer project at scaffold `793b5f7`, with `anchor` on PATH.

- The session ran `anchor work --help` and `anchor work --list`, picked a plan with the project's `plan_select.py --next`, judged it out of date, and stopped to ask the operator. It never ran `anchor work`.
- The operator expected it to, and then ran `anchor work` in a terminal.
- The current `.claude/commands/work.md` says the CLI owns list, claim, execute, finish and return after one successful probe, but puts a change-map question and a separate picker ahead of any claiming call.
- `scripts/anchor_cli.py: delegate()` raises `NotDelegated` on a non-interactive run for roles other than critic and planner. Whether this affects `work --run` from a harness was not checked.

## Constraints
- Delegation is the default. In-session execution needs a CLI answer that it cannot delegate (no models, no endpoint registry, no reachable endpoint, CLI missing, runtime failure) or an explicit operator request.
- "Immediately" needs a definition: a fast, distinct result, with its own message and exit code, that the skills can test for.
- A pre-claim question (such as the change-map offer) may delay the run, but every answer except a refusal ends in `anchor work`.
- Exception to preserve: the operator does not use the CLI to maintain Anchor itself, and the CLI executor must not read Anchor's code. The rule applies to other projects.
- Apply the same rule to Claude and Grok sources.

## Likely touch points
- `.claude/commands/work.md`, `.grok/skills/work/SKILL.md`
- `platforms/claude-code/CLAUDE.md`, `platforms/grok-build/GROK.md`
- `scripts/anchor_cli.py: delegate()`, `scripts/anchor_ops.py` — the "cannot delegate" result
- `review` and `draft` skills — check them against "all work"

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Reproduce from a non-TTY harness: what `anchor work` returns with a working registry, with none, and with unreachable endpoints | none (temp project) | outputs and exit codes recorded in this plan | mid |
| 2 | Make "cannot delegate" an early, distinct result, returned before any claim, lane commit or lease publish | `scripts/anchor_ops.py`, `scripts/anchor_cli.py`, `tests/` | test: no endpoint leaves the plan ready | reasoner |
| 3 | Rewrite the `/work` and standing-rule text: run `anchor work` by default; list the only fallbacks | skill and platform sources | wording present in every source | reasoner |
| 4 | Apply the same default to the `review` and `draft` verbs, or record why a verb differs | same | each verb's rule stated | mid |
| 5 | CHANGELOG | `CHANGELOG.md` | entry present | small |

## Risks
- Until `priority-above-p3-misparsed` is fixed, bare delegation can claim the wrong plan.
- Until `work-claims-before-worktree-check` is fixed, delegation can leave a plan claimed after a refusal.

## Done when
- With a usable model, a harness `/work` turn runs `anchor work` and does not implement the plan itself.
- With no usable model, the CLI says so before claiming, and the skill's fallback is followed.
- Claude and Grok sources state the same rule, and `pytest` passes.

## Progress
- [x] Step 1: reproduced 2026-12-06, non-TTY, temp project. Before: `--registry <missing>` exit 2 before claim (only when the flag was given); an empty or unreachable fleet claimed the plan first and failed later. After (`155c9f7`): missing registry and a dead-only registry with `ANCHOR_PREFER_LOCAL=1` each exit 4 in 0.4 s, `cannot delegate: …; no plan was claimed`, plan still in `bugs/`, no commit. The operator's real fleet (after `.env` loads, as `anchor` does) passes the check in ~4 s (3 s connect probe per unreachable LAN row).
- [x] Step 2: `EXIT_CANNOT_DELEGATE = 4`, `Ctx.check_executor` hook (`anchor_cli.executor_blocker`) run before `pick_claim_one`; tests stub it suite-wide (`real_executor_check` marker opts out).
- [x] Step 3: "Delegate by default" block in both `/work` skills; standing rule in both platform files and their docs pages.
- [x] Step 4: review/draft — critic and planner already delegate headless; the survey/merge and draft discussion stay in-session as operator decisions (stated in the platform rule).
- [x] Step 5: CHANGELOG.
- Found while reproducing: an unignored `var/` lets the CLI's own bookkeeping (`var/work-runs`, transcripts, metrics) count as "partial work" — part of `work-parks-zero-verified-run-for-review`, not fixed here.

## Handoff
handed to /review 2026-12-06
