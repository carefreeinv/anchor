---
sidebar_position: 2.6
sidebar_label: Doctrine budget
---

# Doctrine budget

Anchor's pitch is cost efficiency, so the rules and command files it loads must be measured, not assumed. `scripts/doctrine_budget.py` counts every always-loaded rule and command file against a word budget in `anchor/doctrine-budget.toml`. CI fails when a file or group grows past its ceiling, so new doctrine has to fit the same budget.

```bash
python3 scripts/doctrine_budget.py            # report every measured file
python3 scripts/doctrine_budget.py --check    # exit 1 if a ceiling is broken
python3 scripts/doctrine_budget.py --tokens   # exact counts when tiktoken is installed
```

## What is measured

- **Session** — `anchor/system-prompts/mythos-core.md` and the three main platform rule files (`platforms/claude-code/CLAUDE.md`, `platforms/grok-build/GROK.md`, `platforms/chat/CHAT.md`). These are paid on every model call.
- **Other platforms** — `platforms/aider/AIDER.md`, the Aider drone instruction file, capped separately.
- **Reference** — `anchor/ANCHOR.md`, `anchor/model-fitness.md`, `anchor/capacity-routing.md`. Not loaded on every call, but capped so explanation moved behind a pointer is still in the budget.
- **Commands** — every `.claude/commands/*.md` and `.grok/skills/*/SKILL.md`. These are paid per invocation, and the two platform twins are measured separately.

`words` is the CI ratchet because it is deterministic and dependency-free. `bytes` and a labeled `bytes / 4` token proxy are reported too. Exact token counts in the savings table below were measured with `tiktoken` 0.14.0, `cl100k_base`, and are recorded in the budget file's header.

## Measured savings (2026-12-11)

The pass below trimmed elaboration to a pointer while keeping every gate, token, and stop condition. Full before/after counts live in `anchor/doctrine-budget.toml`.

| Scope | Before (words / tokens) | After (words / tokens) | Change |
|-------|-------------------------|-----------------------|--------|
| **Session total** | 9,682 / 16,671 | 6,628 / 11,502 | **−31.5% / −31.0%** |
| All measured doctrine | 71,436 / 123,551 | 66,001 / 113,934 | −7.6% / −7.8% |
| `mythos-core.md` | 2,109 / 3,144 | 1,240 / 1,898 | −41.2% / −39.6% |
| Claude `CLAUDE.md` | 2,576 / 4,545 | 1,439 / 2,569 | −44.1% / −43.5% |
| Grok `GROK.md` | 2,807 / 5,182 | 1,759 / 3,235 | −37.3% / −37.6% |
| `/work` (Claude) | 7,241 / 12,408 | 6,075 / 10,287 | −16.1% / −17.1% |
| `/work` (Grok) | 7,059 / 12,144 | 5,908 / 10,058 | −16.3% / −17.2% |

The `/work` savings are per invocation, not per session: the model-fit explanation now points at `.anchor/model-fitness.md`, which the same project already scaffolds. Session totals are lower than the sum of platform files because a given product loads only its own rule file; the group total is deliberately conservative.

`platforms/chat/CHAT.md` was not trimmed. A chat UI has no filesystem tools, so a pointer to `.anchor/model-fitness.md` is not reachable for that model. Its rules stay self-contained; the budget still caps them.

## The ratchet

`anchor/doctrine-budget.toml` holds a ceiling per file plus a ceiling for each group. To add doctrine, cut the same number of words somewhere in the budget, or raise the ceiling in the same diff and record the reason under `[reasons]` — exactly as `anchor/harness-budget.toml` does for runtime cost.

The point is not that shorter is always better. Prefer tightening prose and removing redundant restatement over cutting a rule that exists so a weaker model cannot miss it. When a passage is load-bearing, keep the gate and move the explanation to the file the rule already names.
