---
sidebar_position: 4
sidebar_label: Model Fitness
---

<!-- synced-from: anchor/model-fitness.md @ f5f9a39a7f142518698b000ff8c16df5715610fb -->

# Model fitness

Where each supported model excels and where it fails — reviewed **2026-08-12** (dual-axis specialty profiles; Nemotron on NVIDIA Build re-rated **2026-12-06**) — plus the protocol that makes the list actionable: the **dual-axis fit check** (power + specialty). Vendor-reported numbers stay `(unverified)` until your own `benchmark.py` run confirms them; your benchmark table, not this page, is your routing policy.

## The fit check (dual-axis, bidirectional)

Every fleet worker (and interactive session on each user prompt that sets work) gets mythos-core rules 10–11: before planning, compare the pending task against your own row on **two axes**, power first, then specialty. Fit is a **gate**, not chat. Power is **bidirectional** — too hard escalates, too easy downgrades. Good on **both** axes → silence and proceed.

```mermaid
flowchart TB
  task["Pending task / user prompt"]
  row["Compare to own fitness row"]
  power{"Power OK?<br/>weak column / orchestration"}
  spec{"Specialty OK?<br/>product profile"}
  size{"Over-tier?<br/>too easy"}
  go["Plan and execute"]
  esc["SUGGEST-ESCALATE"]
  down["SUGGEST-DOWNGRADE"]
  reroute["SUGGEST-REROUTE"]
  stop["Stop"]
  insist{"Operator insists?"}
  shaky["Proceed in scope<br/>mark unverified"]

  task --> row --> power
  power -->|no, too hard| esc --> stop
  power -->|yes| spec
  spec -->|no| reroute --> stop
  spec -->|yes| size
  size -->|yes, too easy| down --> stop
  size -->|no| go
  stop --> insist
  insist -->|yes| shaky
  insist -->|no| handoff["Handoff / switch model"]
```

| Axis | Direction | First line | When |
|------|-----------|------------|------|
| Power | Too hard | `SUGGEST-ESCALATE: <target> — <reason>` | Weak column, orchestration-class, under-tier |
| Power | Too easy | `SUGGEST-DOWNGRADE: <cheaper> — <reason>` | Clear over-tier (boilerplate, rename, format-only) |
| Specialty | Wrong shape | `SUGGEST-REROUTE: <target or profile> — <reason>` | Power OK but wrong *kind* of model (lateral) |

**Profile tags (v1):** `coding-agent`, `terminal-agent`, `critic`, `planner`, `general-chat`, `multimodal`, `swarm-local`. Example: `SUGGEST-REROUTE: coding-agent — leave multi-file software for a software-dev optimized model`. Specialty is **not** “a stronger model exists.”

The operator can insist (`orchestrate.py --insist` or “do it here”); the worker then proceeds in scope with `(unverified)`. Prefer project model-priority (`ANCHOR-CONVENTIONS.md`) for escalate/downgrade targets. Downgrade heuristics stay **conservative** — normal mid multi-file work is not “too easy.” Plans may list profile tags in **Preferred models** (e.g. `mid, coding-agent`); mechanical pickers still key on tiers + names only.

**What does *not* trigger the fit check.** Do not escalate, downgrade, or re-route because a stronger model exists, because a plan's **Preferred models** names one (only listed *tiers* set the power floor — the **highest** listed tier is the floor for weaker workers; *unknown* fit is **eligible**; unlabeled plans are a mid floor for `small` workers), because the task is unfamiliar or multi-file *within your profile*, or because one step looks hard. Do not spam downgrade because a cheaper model exists for routine executor work. Over-shy refusal is a real failure mode too.

`orchestrate.py` honors first-line `SUGGEST-ESCALATE`, `SUGGEST-DOWNGRADE`, **and** `SUGGEST-REROUTE` immediately (no retry burn). The token may be the entire first line or follow rule 13's six-line preflight; later prose quoting the tokens is ignored.

Copy-paste examples (the argument after the colon is always the **destination** profile or model — never the source):

- `SUGGEST-REROUTE: coding-agent — bulk implementation is wrong shape for R1-distill`
- `SUGGEST-REROUTE: multimodal — long visual design doc is wrong shape for a terminal-only session`

## Frontier / API models

| Model | Profiles | Excels at | Weak at / quirks |
|---|---|---|---|
| Claude Fable 5 | planner, coding-agent, critic | Long-horizon autonomy, large migrations, multi-service debugging, final review | Credit-metered — keystrokes on it are an economics failure |
| Claude Opus 4.8 | critic, planner, coding-agent | Deep single-problem reasoning, architecture, security | Overkill for scoped edits |
| Claude Sonnet 5 | coding-agent | Default executor: scoped multi-file edits, solid tool use | Hands multi-hour autonomy up a tier |
| Claude Haiku 4.5 | coding-agent (light) | Classification, summaries, spec-tuning | Multi-file reasoning, subtle bugs |
| GPT-5.6 Sol | coding-agent | Agentic coding + cybersecurity `(unverified, vendor)` | System-card-documented over-eagerness: unrequested actions, claiming unperformed work |
| GPT-5.6 Terra | coding-agent | ~GPT-5.5 quality at ~half cost — the executor pick | Same system-card caveats as Sol |
| GPT-5.6 Luna | coding-agent (light) | Frontier-adjacent at $1/$6 — tuner/light executor | Keep off architecture and review |
| ChatGPT (GPT-5.5 + Instant Mini fallback) | general-chat | Conversational spec-shaping, piloted one-step turns | No execution — re-route multi-file software to coding-agent |
| Grok 4.6 | terminal-agent, coding-agent | Long-running agents; **base mid** + effort-effective tier; xhigh 4.6-only | Repo-scale unconfirmed; default effort high — prefer 4.5 for thin mid |
| Grok 4.5 | terminal-agent, coding-agent | Lighter/cheaper Grok: terminal/CLI, token-efficient scoped execute; **base mid** + same effort map | Repo-scale weaker than Fable; 4.5 `xhigh` coerces to high → reasoner (not frontier) |
| Gemini 2.5-class | multimodal, general-chat | Long-context ingestion, multimodal | Same external-verification rules as everyone |
| Nemotron on NVIDIA Build (Lightning 30B, Super-VL 120B) — rated **`small` executor** 2026-12-06 | swarm-local (small executor) | Free hosted fallback for small, file-scoped plans | Observed: no working result on a `mid` plan in six or more runs (cut-off, failing or empty replies); not rated critic or planner — last-resort fallback only; ratings are per model id, override with `tier:` in your `endpoints.local.yaml` |


## Grok 4.5 vs 4.6

Prefer **Grok 4.5** for lighter/cheaper mid work while available; **Grok 4.6** for heavier long-running agent tasks. Keep both in model-priority (`grok:4.5`, `grok:4.6`) until 4.5 is retired.

## Effort as effective tier (Grok family)

For Grok 4.6 / 4.5, a **reported** `reasoning_effort` sets Preferred **effective** tier: `low`→mid, `medium`/`high`→reasoner, `xhigh`→frontier. **Unknown effort → mid** (never silent frontier from API default). Base catalog tier stays mid. Non-Grok products: effort is cost-only. Details in `anchor/model-fitness.md`.

## Local models

Model names link to the **official quick start**. See also [Local Models](/platforms/local-models) for Anchor quirks and serve notes.

| Model | Profiles | Excels at | Weak at / quirks |
|---|---|---|---|
| [Qwen3](https://qwen.readthedocs.io/en/latest/getting_started/quickstart.html) 32B / 30B-A3B | coding-agent (32B); swarm-local (≤8B) | Spec-driven edits; 32B `/think` checklist critic | Small plans only as planner; never greedy while thinking — re-route large software off tiny swarm locals |
| [Gemma 3](https://ai.google.dev/gemma/docs/core) 27B | coding-agent | Best instruction following per size | No system role; agreeable — needs the BLOCKED guardrail |
| [Mistral Small 3.x](https://huggingface.co/mistralai/Mistral-Small-3.1-24B-Instruct-2503) | coding-agent | Fast executor, best local function calling | Terse — drops footers under load; won't push back |
| [DeepSeek-R1 distills](https://huggingface.co/collections/deepseek-ai/deepseek-r1) | critic | Best local critic per GB; hard single problems | Never an executor — bulk implement → SUGGEST-REROUTE coding-agent |
| [Llama 3.3 70B](https://huggingface.co/meta-llama/Llama-3.3-70B-Instruct) | coding-agent, critic | Generalist executor+critic | Confident fabrication; verbose without caps |

The full matrix with pricing, dates, and per-entry sourcing lives in `anchor/model-fitness.md` in this repo, and is scaffolded into projects as `.anchor/model-fitness.md`.

## Observed data (preferred over vendor claims)

After fleet runs, prefer **local** claim-vs-actual rates over vendor scorecards:

1. **Ledger** — `var/fleet-metrics/outcomes.jsonl` (metadata only), written by `orchestrate.py` via `scripts/fleet_metrics.py`.
2. **Report** — `python scripts/fitness_report.py` or `--json`. Rates with **n < 5** are withheld.
3. **Humans** edit `model-fitness.md` from the report; nothing auto-rewrites doctrine.

Rotate the JSONL manually if it grows large.
