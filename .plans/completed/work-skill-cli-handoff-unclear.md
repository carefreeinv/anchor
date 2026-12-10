# Plan: `/work` instructions let a session stop without using or naming `anchor work`

- **Priority:** P2
- **Slug:** work-skill-cli-handoff-unclear
- **Preferred models:** reasoner, coding-agent
- **Assignee:** ai
- **Depends on:** priority-above-p3-misparsed, harness-delegates-work-to-anchor-cli

## Goal
In an interactive `/work` turn, the operator can tell which plan the CLI would claim and whether the session is going to run it.

## Context read
Interactive bare `/work`, 2026-12-03, consumer project.

- The session probed the CLI and ran `anchor work --list`, then picked with the project's `plan_select.py --next`, as "Offer a missing change map" instructs before any claiming `anchor` call.
- It judged the picked plan out of date and asked the operator what to do. It did not ask the change-map question and did not say whether `anchor work` would execute the chosen plan.
- The operator expected `anchor work` to have been run.
- The skill gives no step for a plan that is stale against the current tree (design changed, paths moved, feature branch already merged).
- The pre-claim picker and bare `anchor work` named different plans (see `priority-above-p3-misparsed`).

## Scope
`harness-delegates-work-to-anchor-cli` sets the default (delegate to the CLI). This plan covers only the pick, the pre-claim message and the stale-plan check within that default.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Make the pre-claim pick come from the same engine that claims | `.claude/commands/work.md`, `.grok/skills/work/SKILL.md` and platform sources | one documented command | reasoner |
| 2 | Require the pre-claim message to state the exact `anchor work <slug>` that will run | same | wording present in each source | mid |
| 3 | Add a stale-plan check before claiming: what to look for, what to ask, which lane moves are allowed | same | wording present in each source | reasoner |

## Done when
- Each `/work` source carries the three rules, and any parity tests pass.

## Change map
```yaml
version: 1
changes:
  - id: C1
    path: scripts/work_once.py
    symbol: pick_claim_one
    action: modify
    why: "move the bare-pick filters into one candidate generator that both the claim and a preview use"
    steps: [1]
  - id: C2
    path: scripts/anchor_ops.py
    symbol: op_work_next
    action: modify
    why: "`anchor work --next` (op work.next) reports the plan bare `anchor work` would claim, with the same executor-tier probe and picker; `--list` stays off the network"
    steps: [1]
  - id: C3
    path: scripts/anchor_ops.py
    symbol: op_work_claim
    action: modify
    why: "share the executor-tier derivation with the list preview so both judge fit the same way"
    steps: [1]
  - id: C4
    path: scripts/anchor_ops.py
    symbol: WorkListParams
    action: modify
    why: "carry --no-fit-check, --no-run and an explicit --agent-id into work.next so the preview matches the claim"
    steps: [1]
  - id: C5
    path: scripts/anchor_cli.py
    symbol: _dispatch
    action: modify
    why: "pass --no-fit-check, --no-run and --agent-id to work.next; render `next` as one line in text output"
    steps: [1]
  - id: C6
    path: tests/test_anchor_cli.py
    action: modify
    why: "preview names the same plan the claim takes, including with a smaller reachable executor"
    steps: [1]
  - id: C7
    path: .claude/commands/work.md
    action: modify
    why: "pre-claim pick from `anchor work --list --json` next; state the exact command; stale-plan check"
    steps: [1, 2, 3]
  - id: C8
    path: .grok/skills/work/SKILL.md
    action: modify
    why: "same three rules as the Claude command"
    steps: [1, 2, 3]
  - id: C9
    path: docs/docs/skills/work.md
    action: modify
    why: "docs page for /work carries the same rules"
    steps: [1, 2, 3]
  - id: C10
    path: anchor/cli.md
    action: modify
    why: "document `anchor work --next` and its `next` field"
    steps: [1]
  - id: C11
    path: docs/docs/tooling/plan-verbs.md
    action: modify
    why: "mirror of anchor/cli.md"
    steps: [1]
  - id: C12
    path: CHANGELOG.md
    action: modify
    why: "Unreleased entry"
    steps: [1, 2, 3]
```

## Handoff

handed to /review 2026-12-09 (round 2)

review — /work culmination: operator chose Review it now — feature/work-skill-cli-handoff-unclear at 99158f5, full gate green — 2026-12-07

## Review notes (2026-12-07, /review Needs Work)

Branch `feature/work-skill-cli-handoff-unclear` @ 99158f5 (not merged). Critic verdict REVISE. Fix on the same branch:

- **R1 (medium):** `_preview_next` (scripts/anchor_ops.py) carries only `--tier/--model/--effort/--endpoint/--no-fit-check` into `next.command`. Also carry `--agent-id` (when given), `--registry` (when given) and `--root` (when not cwd), shell-quoted. Today a session that runs the command verbatim claims as `anchor-$USER`, then its `--finish --agent-id <id>` is refused (holder mismatch); `--endpoint X --registry R` resolves X against the default registry → exit 4. Add a test.
- **R2 (low-medium):** `anchor work --next --no-run` ignores `--no-run`: it probes and derives a tier, while `op_work_claim` does neither without `run`. Repro: small-only fleet, needs-mid (mid, P1) + tiny (small, P3) → preview `anchor work tiny`, `anchor work --no-run` claims needs-mid. Honour it (skip probe/derivation, emit `--no-run`) or reject the combination. Add a test.
- **R3 (low):** `work_once.bare_candidates` docstring says `anchor work --list` reports `next`; it is `anchor work --next`.
- **R4 (low):** stale-plan check sign 1 (`.claude/commands/work.md`, `.grok/skills/work/SKILL.md`, docs page if it repeats it): `merge-base --is-ancestor feature/<slug> dev` is also true for a branch with no commits of its own. Require commits since the fork point and none outside dev (`git rev-list dev..feature/<slug>` empty AND `git rev-list $(git merge-base dev feature/<slug>)..feature/<slug>` non-empty).
- **Change map:** C2/C4/C5/C10 still describe `next` on `--list`; update them to the shipped `--next` flag (op `work.next`) before re-review.

## Progress
Round 2 (/work 2026-12-09) on `feature/work-skill-cli-handoff-unclear`:
- Merged dev into the branch at 09cb2d8 (gate green); the CHANGELOG entry moved to `[Unreleased]`.
- R1–R4 fixed at e17ff96 (gate green: 2236 passed). Two new tests fail without the fix.
- R4 deviates from the suggested check: `git rev-list $(git merge-base dev feature/<slug>)..feature/<slug>` is empty for a merged branch too (the merge base is the branch tip), so the sign never fires. The sign now requires nothing outside dev **and** a branch that moved since it was created (`git reflog show feature/<slug>` lists more than its creation).
- Change map C2/C4/C5/C10 now describe the shipped `--next` flag (op `work.next`).
