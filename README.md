# Anchor

[![Donate](https://img.shields.io/badge/Donate-Stripe-f96854?logo=stripe&logoColor=white)](https://donate.stripe.com/28E6oHeq8fxQ5p7fmBdjO01)

Make less-powerful models behave like a Mythos-class model (Claude Fable 5) through structured prompting, orchestration, and verification — instead of raw capability.

An open-source project by [Carefree Investments LLC](https://carefreeinv.com).

Built from two ideas:

- Treat frontier models as a metered resource: reserve them for long-horizon judgment, run the **orchestrator pattern** (frontier plans + reviews, cheap models execute), tune prompts on a cheap model before an expensive run, and benchmark your own workload instead of trusting a routing table on faith.
- Serve capable open models locally ([Qwen3](https://qwen.readthedocs.io/en/latest/getting_started/quickstart.html) family, [Gemma 3](https://ai.google.dev/gemma/docs/core), [Mistral Small](https://huggingface.co/mistralai/Mistral-Small-3.1-24B-Instruct-2503), [DeepSeek-R1 distills](https://huggingface.co/collections/deepseek-ai/deepseek-r1), [Llama 3.3](https://huggingface.co/meta-llama/Llama-3.3-70B-Instruct) via llama.cpp / vLLM) using the quantization, context-length, and chat-template choices that consistently work well in practice. Model names link to official quick starts.

## The core idea

A Mythos-class model's edge is not intelligence-per-token — it's **discipline over long horizons**: clarify → plan → decompose → execute small verified steps → self-review → verify against acceptance criteria. Lesser models can approximate this when the discipline is imposed *externally*: by system prompts, forced output formats, one-task-at-a-time context, and verification loops run by tooling rather than trusted to the model.

## Layout

| Path | Purpose |
|---|---|
| `anchor/` | Model-agnostic doctrine, system prompts, and templates (scaffolded into projects as **`.anchor/`**) |
| `platforms/` | Instructions for Claude Code, Grok Build, NVIDIA NIM/Nemotron, local models, and generic chat UIs |
| `hardware/personal-devices/` | Mac Mini, AI-optimized laptops, single-GPU desktops |
| `hardware/h100/` | H100 nodes (vLLM, NIM containers) |
| `hardware/space-1-vera-rubin/` | Space-1 Vera Rubin modules (latency-tolerant, autonomy-first ops) |
| `scripts/` | Python utilities: prompt tuner, orchestrator, `work_once` / `fleet_watch`, router, benchmark, device-fit |
| `mcp/` | MCP servers: `anchor-prompts` (scaffolding tools), `model-fleet` (delegation/routing) |
| `docs/` | Docusaurus documentation site (`cd docs && npm install && npm start`) |
| Scaffold plans | Projects get a tracked `.plans/` tree (`anchor work`); source: `anchor/scaffold/plans/` |

**Docs rule (all Anchor projects):** documentation describes the project’s **current shipped state**, not `.plans/` backlog. See `CLAUDE.md` / `anchor/ANCHOR.md`. This repository’s own `.plans/` (if present) is private working backlog and must not appear in public docs.

## Quick start

> **Hey Agent! Draft a plan. Promote it. Work it. Review it. Ship it.**

Anchor is a narrowly tailored way to vibe-code — the same chat-driven energy, moored in time-tested project management: written plans, explicit acceptance criteria, a critic plus a human review, and regular documented releases. The same five-step loop runs on the **interactive CLI** (bare `anchor` on a terminal opens a menu), **Claude Code**, and **Grok Build** — see [Plan workflow verbs](https://carefreeinv.com/anchor/tooling/plan-verbs) for the verb-level contract.

1. Clone the repo: `git clone https://github.com/carefreeinv/anchor.git && cd anchor`
2. From the Anchor repo, in your CLI of choice (Claude Code, Grok Build, chat, …), run **`/anchor <target-project-path>`** (path required) to scaffold your first project
3. Run **`/config`** (or `./config.sh` headless) to save your default platform(s), fleet choice, model priority, and **preferred orchestrator** for future scaffolds
4. Run the plain **`anchor <project-dir>`** CLI for any additional project(s) — it picks up the saved defaults
5. (Optional) Register `anchor` on your PATH once with **`/install-anchor`**

### Notes

- PATH alternatives: symlink `bin/anchor` onto your PATH yourself, or `pip install -e .` / `pipx install .` from the repo root for a packaged `anchor` command — the scaffolder plus the plan-workflow verbs; fleet scripts under `scripts/` stay copy-paste by design.
- Skipping step 3 is fine too — `anchor --platform claude,grok` (etc.) or the interactive survey still work without saved defaults.
- Refresh an existing install: `anchor --check` / `anchor --diff` / `anchor --upgrade --yes`. Set a durable orchestrator anytime: `anchor --set-orchestrator …`.
- Point `scripts/endpoints.yaml` at your endpoints; use `scripts/orchestrate.py` for the orchestrator pattern across them — see your `hardware/` folder's README. Fleet design: docs **Tooling → Fleet workers**.

Once `anchor` is on PATH, the same binary runs the `.plans/` workflow from a terminal (no chat harness, no model on the default path). The five steps map to verbs:

| Step | Verb |
|------|------|
| Draft a plan | `anchor draft "fix leftover worktrees"` |
| Promote it | `anchor draft --promote <slug>` |
| Work it | `anchor work` (or `--no-run` to claim only; `--list --tier mid` to preview) |
| Review it | `anchor review` |
| Ship it | `anchor review --promote`, then `anchor release` when tagging (never merges) |

```bash
anchor plans                 # every plan, by lane
anchor work --list --tier mid
anchor work                  # pick + execute (interactive and headless)
anchor work --no-run         # claim only
anchor review                # critic on the top review-needed/ plan
anchor review --promote      # empty queue: integration → mainline (explicit)
anchor draft "fix leftover worktrees"
anchor models list           # registry + overlay nicknames
anchor fleet-watch --status
```

`anchor --help` is the scaffolder; on a terminal, bare `anchor` opens the interactive menu. Use `anchor work --help` (and the other verbs) for the plan workflow. Contract: `anchor/cli.md` / docs **Tooling → Plan workflow verbs**. `--root` if the cwd has no `.plans/`. A TTY prints tables; no TTY (or `--json` / `--non-interactive`) prints schema-v1 JSON.

> **Editable install fails with "build backend is missing the 'build_editable' hook"?** That's an old distro pip/setuptools (e.g. Ubuntu 22.04 ships setuptools 59, which predates PEP 660) leaking into pip's build isolation — not a problem with this repo. Install into a virtualenv (`python3 -m venv .venv && . .venv/bin/activate && pip install -e .`), or use `pip install -e . --no-build-isolation`, or `pipx install .`.

## Contributing

Anchor is built with its own workflow, so the most useful contribution is a **well-formed plan or a reviewed change**, not a drive-by edit. In rough order of value:

1. **Review finished work.** Plans in `.plans/review-needed/` are done by an agent's account but not yet signed off. Run `/review` (or `anchor review`), read the critic's findings, run the change, and decide Approve or Needs Work. Rebasing a stale branch onto `dev` and re-running its tests helps too.
2. **Fix a ready bug.** Bugs outrank features. `/work` (or `anchor work`) takes the highest-priority plan your model fits. Reproduce first, stay within the plan's listed files, and let its `Done when` decide when you are finished.
3. **Write a plan for something you need.** `/draft` (or `anchor draft "<brief>"`). A good plan has a one-paragraph Goal, a Done when a stranger could check, Steps with files and a verification command, and an honest Depends on. Say what you did not verify.
4. **Settle a parked plan.** `ambiguous/` and `blocked/` need a decision or an unblock; evidence that one is obsolete or ready is cheap and useful.
5. **Improve the docs** for behavior that has shipped.

Ground rules:

- Work on `feature/<slug>`, branched from `dev`. Run `/commit-prep` (tests, CHANGELOG, a blog post if warranted) before any commit that touches a path outside `.plans/`.
- `/review` Approve merges a feature branch into `dev`; only its promotion step moves `dev` to `main`. Nothing is force-pushed.
- `<slug>.md` plans are tracked; `<slug>.local.md` plans stay private.
- Docs describe shipped behavior, not plans. The one exception is the non-binding [roadmap](https://carefreeinv.com/anchor/roadmap).
- Say what you did not check; an honest "unverified" beats a confident guess.

Details: [Plan workflow verbs](https://carefreeinv.com/anchor/tooling/plan-verbs).

## Support

If Anchor saves you time or compute, donations are welcome: please consider [donating](https://donate.stripe.com/28E6oHeq8fxQ5p7fmBdjO01) to support continued development.

## License

[MIT](LICENSE) — Carefree Investments LLC.

---

Built and maintained by [Carefree Investments LLC](https://carefreeinv.com).
