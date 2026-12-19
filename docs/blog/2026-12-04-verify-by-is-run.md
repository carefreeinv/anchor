---
title: "A plan step is only ok when its Verify by ran"
authors: [carefree]
tags: [tooling, fleet]
---

`anchor work` used to report a step as `ok` as soon as its edit applied, unless
a global `--verify` command was given. The step's own **Verify by** cell was
never run.

<!-- truncate -->

For a plan file, `orchestrate.py` now runs the backticked commands in each
step's `Verify by` cell in the worktree. A non-zero exit fails the attempt, the
end of the output goes into the retry prompt, and a step that never passes is
`failed-verify`.

A cell written as prose can't be run, so the step is `unverified`. The same goes
for a command that needs a shell, a check that expects a failure, or a tool that
isn't installed. `anchor work` commits the work as partial, exits `3` and leaves
the plan in `in-progress/`. Check those steps yourself, then run
`anchor work --finish <slug>`.

To have a step finish on its own, put a runnable command in the cell, such as
`pytest -q tests/test_api.py`. Commands run without a shell, with a 10-minute
limit each.

These commands come from the plan file and execute on your machine, so read a
plan you did not write before working it.
