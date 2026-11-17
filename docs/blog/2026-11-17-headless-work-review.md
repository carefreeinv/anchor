---
title: "Headless `anchor work --run` and `anchor review --delegate`"
authors: [carefree]
tags: [feature, tooling]
---

JSON and `--non-interactive` runs now start the same engines a TTY does:
**work `--run`** calls `orchestrate.py`, **review `--delegate`** runs the
critic. A coding harness is optional.

<!-- truncate -->

`--no-run` still claims only. `--list` still starts no model. Missing registry
on `--run` is exit 2 instead of a silent ignore. Headless Approve stays exit 3
unless you pass `--approve` (and `--force-approve` when the critic is REVISE).
`python scripts/work_once.py --once --run` remains the fallback when `anchor`
is missing.
