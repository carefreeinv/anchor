---
audience: both
sidebar_position: 8.5
sidebar_label: FAQ
---

# FAQ — why Anchor is the way it is

These are the questions source code cannot answer. Each entry gives the *why*, not a *how* — for the how, follow the linked page.

## Why plans in a `.plans/` folder instead of a tracker like Linear or Jira?

Because the plan is the artifact the agent reads, edits, and is verified against — it has to live next to the code, in version control, diffable in review. A tracker entry can't be `git mv`'d atomically with the work, can't hold a `Done when` a critic checks mechanically, and can't be read by a worker on a machine with no browser. Lanes are directories, so `git status` *is* the queue.

## Why OpenAI-compatible endpoints only?

One client (`anchor_client.py`), one auth header, one quirk list. Every provider that speaks the OpenAI chat shape — hosted, NIM, llama.cpp, vLLM, Ollama — works through the same code path, and provider quirks live in exactly one place instead of being smeared across callers.

## Why do model quirks live in `anchor_client.py` and never in callers?

So a quirk fix lands in one file and every caller (orchestrator, critic, planner, router, fleet) picks it up at once. A caller that special-cases a model is a second quirk table that drifts.

## Why is `.plans/` a dotdir?

It is project-internal working state, not project source — it should be tracked (plans are reviewed like code) but not shout in every directory listing, and it must not be confused with product files. The dot keeps it visible to tooling and quiet to humans; `*.local.md` inside it stays gitignored for private plans.

## Why must docs describe shipped state and never the plan backlog?

Because a doc that describes unshipped plans is a promise the code doesn't keep, and agents reading it will "fix" the mismatch by implementing the plan instead of the bug in front of them. Docs describe what exists now; the roadmap page is the single non-binding exception.

## Why does `anchor review` never merge to `main` by itself?

Promotion to mainline is a human decision with a survey, by design: an unattended merge is exactly the failure the whole gate exists to prevent. Agents move work to `dev` only on an in-session operator answer plus the scoped-merge gate; `main` moves only through `/review`'s promotion step.

## Why does bare `anchor` open a menu instead of erroring?

Because "no verb" on a terminal is almost always "I want the loop" — the menu runs the same verbs (`plans` / `draft` / `work` / `review` / `release`) with `work` defaulting to `--no-run`. Headless (CI, pipes) empty argv still exits 2 and never hangs; `ANCHOR_TUI=0` or `anchor --no-tui` restores the old behavior.
