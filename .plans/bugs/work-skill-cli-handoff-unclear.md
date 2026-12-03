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
