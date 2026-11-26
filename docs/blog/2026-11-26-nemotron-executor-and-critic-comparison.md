---
title: "Which nemotron model should run anchor work? A 10-run comparison"
authors: [carefree]
tags: [model-fitness, tooling]
---

We ran four hosted nemotron models through the same `anchor work` executor
pipeline and the same critic prompt, ten runs each. One model applied every
patch it was asked for; the default did not. Set `ANCHOR_BUILD_MODEL` if you
fall back to NVIDIA Build.

<!-- truncate -->

## Setup

`scripts/executor_model_probe.py` runs fixed tasks against each model id and
prints one table. Executor tasks go through `orchestrate.execute_task`, so a
result includes the real prompt, the diff applier and the retry loop, not a
bare chat call. Every trial runs in a fresh throwaway git tree.

| Task | What it asks | Counted as applied when |
|------|--------------|-------------------------|
| `new-file` | create `hello.py` with `greet(name)` returning `'hi, ' + name` | the file exists and `greet("x") == "hi, x"` |
| `edit-large` | in an 8 KB `big.py`, change one function's return value | exactly one line changed, to the requested text |
| `critic-defect` | review a diff that omits a `ValueError` the plan requires | verdict is REVISE or ESCALATE |
| `critic-clean` | review the same diff with the check present | verdict is ACCEPT |

Each model got **10 runs of each task** (40 trials per model, 160 in total).
Each model ran in its own process, all four started together against NVIDIA
Build on **2026-11-26 (UTC)**, and the four result files were merged into the
saved JSON. The command at the end of this post runs models one after another,
so its wall times can differ. The probe used the default sampling Anchor applies to the `nvidia-build` endpoint
(`temperature: 0`, nemotron thinking toggle off). Hosted catalogs and rate
limits drift, so read this as a snapshot.

## Results

| Model | new-file applied | edit-large applied | critic caught defect | critic accepted clean | median s, new-file | median s, edit-large |
|---|---|---|---|---|---|---|
| `nvidia/nemotron-3-ultra-550b-a55b` | 10/10 | 10/10 | 10/10 | 10/10 | 5.1 | 5.9 |
| `nvidia/nemotron-3.5-lightning-30b-a3b` (default) | 2/10 | 9/10 | 10/10 | 10/10 | 8.4 | 21.1 |
| `nvidia/nemotron-3.5-super-vl-120b-a12b` | 0/10 | 10/10 | 10/10 | 10/10 | 16.1 | 40.0 |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` | 0/10 | 1/10 | 10/10 | 10/10 | 30.2 | 20.7 |

Wall time is per task including retries. Raw per-trial results are in
[`executor-model-probe-2026-11-26.json`](/data/executor-model-probe-2026-11-26.json).

### Failure classes

| Model | Failures |
|---|---|
| ultra-550b | none |
| lightning-30b | explore-only: 8, mismatch: 1 |
| super-vl-120b | explore-only: 10 |
| nano-omni-30b | explore-only: 18, escalate: 1 |

- **explore-only**: the reply is a plan to look around (`ls`, `cat`, "let me
  read the files") with no patch. The executor has no tools, so this always
  fails; Anchor stops after the first one instead of retrying.
- **mismatch**: a hunk's context lines are not in the file. Anchor looks for a
  unique content match before giving up, so only text that does not exist fails.
- **escalate**: every attempt came back as a fit-gate or format-gate line (for
  example a request for a bigger tier) until the retries ran out.

## What the numbers do and do not say

- **Executor ranking is clear at this sample size.** Ultra applied 20 of 20
  across both tasks and was also the fastest by median on the executor tasks. Lightning (11/20) and
  super-vl (10/20) are far behind it, and nano-omni (1/20) is not usable as an
  executor here.
- **The two mid-size models fail alike, in different degrees.** Both mostly
  answered the new-file task with an explore-only reply (super-vl 10 of 10,
  lightning 8 of 10), and both handled the edit task (10/10 and 9/10). A single
  task type would have hidden how rarely either model creates a file, which is
  why the probe runs both.
- **The critic tasks did not separate the models.** All four got 20 of 20. One
  planted omission and one clean diff are too easy to rank critics by; this
  says only that none of them failed the basic check. It is not evidence that
  they review equally well on a large diff.
- **One fixture, one prompt.** These are two small tasks and one critic pair.
  They measure the pipeline's failure modes, not general coding ability.
- **Cost was not measured.** Wall time was; token cost and catalog rate limits
  were not.

An earlier pass of the same probe gave every model 0 of 10 on `edit-large`.
The tasks had not named the file in the form the pipeline reads, so the
executor never saw it. The probe now has a test that the task names its file,
and every number above comes from the corrected run.

## What to set

If Anchor falls back to NVIDIA Build, pick the model with `ANCHOR_BUILD_MODEL`:

```bash
export ANCHOR_BUILD_MODEL=nvidia/nemotron-3-ultra-550b-a55b
```

A value that is not in the live catalog is ignored. To reproduce or extend the
table:

```bash
export NVIDIA_API_KEY=...   # from build.nvidia.com; never printed by the probe
python scripts/executor_model_probe.py \
  --models nvidia/nemotron-3-ultra-550b-a55b nvidia/nemotron-3.5-lightning-30b-a3b \
  --runs 10 --json-out probe.json
```
