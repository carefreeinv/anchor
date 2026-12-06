---
title: "anchor work keeps going until the plan is ready for review"
authors: [carefree]
tags: [tooling, fleet]
---

`anchor work` used to give up early. Each step got two chats on one endpoint,
and the CLI only tried another endpoint when *no* step had succeeded. One step
that worked was enough to leave a failing one stuck, and the run ended as a
"CLI failure" with nothing for the reviewer.

<!-- truncate -->

Now the CLI works a plan one step at a time:

- **Retries move between endpoints.** A step gets up to 6 attempts: two on one
  endpoint, then the next. The next model is told what went wrong, such as the
  step's failing check output or the reason a patch did not apply.
- **A broken step stops the run.** Later steps are not built on top of it.
- **Dead endpoints cost one call.** A read timeout or request error drops that
  endpoint for the rest of the run instead of being retried on it.
- **One time budget.** The whole run, resumes included, stops starting new
  attempts after `ANCHOR_WORK_TIME_BUDGET` minutes (default 60).
- **Reruns resume.** Steps that already applied and still pass their check are
  skipped, and no endpoint gets a third try at a step on the same commit. Commit
  a fix, or pass `--fresh-steps`, to give every step a new round.

When the budget runs out with steps not done but at least one step passed its
check, the work is committed on the plan's feature branch. A `## Run report` lists each step's status, attempts,
endpoints and last check output. The plan is parked in `review-needed/`
flagged, so a person can judge the work. A failed or unrun step also files a
`work-incomplete-<slug>` bug carrying the same report and any tracebacks.
When no step passed, nothing is committed or parked: the edits are saved as a
patch under the worktree's `var/work-runs/`, the worktree goes back to its
HEAD, and the plan stays in `in-progress/` with a non-zero exit.
