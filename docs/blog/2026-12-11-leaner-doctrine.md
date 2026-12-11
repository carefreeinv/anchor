---
title: "Leaner doctrine, measured: 31.6% fewer session tokens"
authors: [carefree]
tags: [doctrine, tooling]
---

Anchor claims to cut inference cost, so its own always-loaded rules should earn their place. This pass trimmed them to the gate, the token, and the stop condition, moved explanation behind the reference file each rule already names, and recorded the savings instead of assuming them.

<!-- truncate -->

## What changed

`anchor/system-prompts/mythos-core.md` rules 9–17 were the bulk. Rule 11 alone was 403 words restating `.anchor/model-fitness.md`. Each rule now states only what an executor must decide: the gate, the literal token to emit, and when to stop. The reference file keeps the table, the examples, and the edge cases.

The Claude Code and Grok Build standing-rule files had grown a second copy of the same rules. They now point at `.anchor/model-fitness.md`, `.anchor/ANCHOR.md`, and the command file that owns the procedure. The platform-specific routing, command contracts, and Grok effort map stay inline.

`/work` keeps its mechanical fit gate but no longer re-explains `.anchor/model-fitness.md` and `scripts/plan_fit.py` in prose. Nothing was deleted outright: each removed paragraph resolves to a file that ships in the same scaffold.

## The numbers

Measured 2026-12-11 with `tiktoken` 0.14.0, `cl100k_base`:

| Scope | Before | After | Change |
|-------|--------|-------|--------|
| Session rules | 16,671 tokens | 11,502 tokens | **−31.0%** |
| All measured doctrine | 123,551 tokens | 113,934 tokens | −7.8% |
| `mythos-core.md` | 3,144 | 1,898 | −39.6% |
| Claude `CLAUDE.md` | 4,545 | 2,569 | −43.5% |
| Grok `GROK.md` | 5,182 | 3,235 | −37.6% |
| `/work` (Claude) | 12,408 | 10,287 | −17.1% |
| `/work` (Grok) | 12,144 | 10,058 | −17.2% |

Session rules are paid on every call, so that first row is the one that compounds.

## The ratchet

`scripts/doctrine_budget.py` counts every measured file, and `anchor/doctrine-budget.toml` holds a word ceiling per file and per group. CI runs it with `--check`. New doctrine must fit the budget: cut the same number of words somewhere, or raise the ceiling in the same diff and record why under `[reasons]`.

Words are the CI ratchet because they are deterministic and dependency-free. Token counts are recorded in the budget file and the [doctrine budget page](/tooling/doctrine-budget) for the savings report.

## What was not trimmed

`platforms/chat/CHAT.md` stays self-contained. A chat UI has no filesystem tools, so a pointer to `.anchor/` is not reachable for that model. The budget still caps it.

Every `SUGGEST-ESCALATE:`, `SUGGEST-REROUTE:`, `SUGGEST-DOWNGRADE:`, and `TEMPORARY-COORDINATOR:` contract, rule 13's six-line pre-flight, and the anti-under-rating sentence stay byte-identical. Shorter is not the goal; paying only for the gate is.
