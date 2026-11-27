---
title: "Rank your models separately for each effort level"
authors: [carefree]
tags: [tooling, fleet]
---

`./config.sh` already saved one ordered list of models. You can now save a separate
order for a reasoning-effort level, and the fleet follows it.

<!-- truncate -->

## Save and read the lists

```bash
./config.sh --model-priority-low nim --model-priority-high local:qwen3,nim
./config.sh --show
anchor --show-model-priority --effort high
```

The fleet reorders its endpoints only for a level with its own list;
`--model-priority` never reorders it.

## What changes in the fleet

`orchestrate.py` reads the tier in each task's `Route to` cell: `small` and `mid`
tasks use the `low` list, `reasoner` and `frontier` tasks use the `high` list.
Delegated critic and planner calls use `high`. The `medium` and `xhigh` lists are
saved and shown, but no fleet call asks for them.

## Limits

- Only `nim` and `local` entries name endpoints the fleet can call. Others are
  skipped with a `[fleet]` note.
- A listed registry endpoint is used only if it is reachable and its tier already
  serves that role. The exception: with no NIM endpoint in the registry, `nim`
  ranks hosted NVIDIA Build where you listed it (never under `ANCHOR_PREFER_LOCAL`).
- `--endpoint` still goes first.
- For a level with no list of its own, endpoint order is unchanged.

Details: [CLI](/tooling/cli#model-priority-by-effort-level).
