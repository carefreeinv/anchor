---
audience: both
sidebar_position: 1
slug: /
---

# Anchor

> **Hey Agent! Draft a plan. Promote it. Work it. Review it. Ship it.**

Anchor is a narrowly tailored way to vibe-code — the same chat-driven energy, moored in time-tested project management: written plans, explicit acceptance criteria, a critic plus a human review, and regular documented releases. The loop runs on the **interactive CLI** (bare `anchor` on a terminal opens a menu), **Claude Code**, and **Grok Build** — one loop, three clients.

**Make less-powerful models behave like a Mythos-class model through structure, not capability.**

A Mythos-class model's advantage is disciplined process over long horizons — clarify, plan, decompose, execute verified steps, self-review, know when to stop. Lesser models can't be trusted to *maintain* that discipline, but they don't have to: Anchor imposes it externally through system prompts, forced output formats, one-task-per-context dispatch, and tooling-run verification.

```mermaid
flowchart TB
  doctrine["Doctrine + mythos-core"]
  plans[".plans / anchor work"]
  fleet["Fleet watchers + hardware"]
  platforms["Platform agents"]
  verify["Tooling verifies"]

  doctrine --> platforms
  doctrine --> plans
  plans --> fleet
  platforms --> plans
  fleet --> verify
  platforms --> verify
```

## Where this comes from

Two ideas shaped the design:

**Treating the frontier model as a metered resource.** Once the frontier model is credit-metered, the winning move is the *orchestrator pattern*: the expensive model plans and reviews; cheap models execute; prompts get tuned on a cheap model before any expensive run; and you benchmark your own workload to learn which tasks actually deserve frontier pricing. Anchor generalizes that: the same economics apply when your "cheap models" are a rack of low-cost, always-on hardware.

```mermaid
flowchart LR
  plan["BIG plans"]
  exec["CHEAP executes"]
  tool["TOOLING verifies"]
  rev["BIG reviews"]
  plan --> exec --> tool --> rev
```

**Field-tested choices for running capable models locally**: the [Qwen3](https://qwen.readthedocs.io/en/latest/getting_started/quickstart.html) family (especially 30B-A3B), [Gemma 3](https://ai.google.dev/gemma/docs/core), [Mistral Small](https://huggingface.co/mistralai/Mistral-Small-3.1-24B-Instruct-2503), [DeepSeek-R1 distills](https://huggingface.co/collections/deepseek-ai/deepseek-r1), and [Llama 3.3](https://huggingface.co/meta-llama/Llama-3.3-70B-Instruct) — served via llama.cpp or vLLM, quantized Q4, official chat templates, short contexts. Each name links to that model’s official quick start; Anchor adaptations are under [Local Models](/platforms/local-models).

*Those wins add up — see [Savings](/savings) for the scale of it, and please consider [donating](https://donate.stripe.com/28E6oHeq8fxQ5p7fmBdjO01) to help support this project.*

## The one-paragraph version

Plan on the smartest thing you can afford. Cut the plan into task specs that each fit one context window. Execute each spec on the cheapest model that passes your benchmarks, in a fresh context, with the Mythos-core system prompt. Verify with tooling, never with trust. Review with a fresh-context critic. Two failures anywhere = escalate a tier, never retry a third time. That's the whole system; everything else in this repo is plumbing for it.

```mermaid
flowchart LR
  p["Plan smart"]
  c["Cut specs"]
  e["Execute cheap"]
  v["Verify tooling"]
  r["Review fresh"]
  x["2 fails → escalate"]
  p --> c --> e --> v --> r
  e --> x
```

*Projected inference savings are significant — details on the [Savings](/savings) page. Please consider [donating](https://donate.stripe.com/28E6oHeq8fxQ5p7fmBdjO01) to help support this project.*

## Get the repo

Source lives at [github.com/carefreeinv/anchor](https://github.com/carefreeinv/anchor):

```bash
git clone https://github.com/carefreeinv/anchor.git
cd anchor
```

## Quick start

1. Clone the repo: `git clone https://github.com/carefreeinv/anchor.git && cd anchor`
2. From the Anchor repo, run **`/anchor <target-project-path>`** (path required) in your CLI of choice to scaffold your first project
3. Run **`/config`** (or `./config.sh` headless) once to save your defaults
4. Run the plain **`anchor <project-dir>`** CLI for any additional project(s)
5. (Optional) Register `anchor` on your PATH once with `/install-anchor`

The **[Quick Start](/quick-start)** page has two tracks — [non-technical](/quick-start#for-non-technical-people) and [technical](/quick-start#for-technical-people) — with the same steps in more detail, and the five-step daily loop (**Draft → Promote → Work → Review → Ship**) mapped to verbs.

## Start here

1. [Quick Start](/quick-start) — non-technical and technical paths
2. [The Doctrine](/doctrine) — the behavioral contract everything implements
3. [The Playbook](/playbook) — the economics that motivate it
4. [Savings](/savings) — projected day/month/year inference savings + donate
5. [Skills](/skills/overview) — where each skill is best used: [`/anchor`](/skills/anchor), [`/draft`](/skills/draft), [`/work`](/skills/work), [`/fleet-watch`](/skills/fleet-watch), [`/install-anchor`](/skills/install-anchor), [`/local-models`](/skills/local-models)
6. [FAQ](/faq) — why Anchor is the way it is (lanes over trackers, OpenAI-compatible only, docs describe shipped state, …)
6. [Platforms](/platforms/claude-code) — install instructions per agent/model
7. [Hardware](/hardware/h100) — serve the fleet
8. [Tooling](/tooling/scripts) — scripts, [fleet workers](/tooling/fleet-workers), MCP, and the [`anchor` CLI](/tooling/cli)
9. [Roadmap](/roadmap) — where Anchor is heading (direction, not shipped behavior)
