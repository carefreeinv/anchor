# Plan: Verify by follow-ups from the work-step-verify-by-never-run review

- **Priority:** P2
- **Slug:** verify-by-followups
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** work-step-verify-by-never-run

## Goal
Close the minor gaps the 2026-12-05 critic found in per-step Verify by checks.

## Context read
Critic findings on c0f08fd (fixed M1 separately in cce68ba):
- m1: a cell mixing a command and prose counts as passed on exit 0 alone (`plan_parse.py` verify_commands); "prints sizes" in the roof-target cell is ignored. Consider `unverified` when meaningful prose remains.
- m2: a Steps table with no Verify by column, or a count mismatch, falls back to `[None]*n` and returns `ok` (`orchestrate.py` main, near the verify-cells setup).
- m3: `check_failure` in `execute_task` is cleared only by a later passing check, so a later NOOP/verify_cmd failure is still labelled `failed-verify`.
- m4: `python` in a check is replaced with Anchor's `sys.executable`, not the consumer project's venv; `pytest` resolves through PATH.
- n1: `anchor review`'s critic does not receive check output.
- n2: retry output cap is a plain 1500 characters, not the `remote-context-firewall` bound.

Coordinate with `work-runs-plan-to-review-ready`, which reworks the same step loop.

## Done when
- Each item above is fixed with a test or explicitly dropped with a reason.
