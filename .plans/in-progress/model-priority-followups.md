# Plan: Per-effort model priority follow-ups

- **Value:** low
- **Priority:** P3
- **Slug:** model-priority-followups
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** model-priority-by-effort-level

## Refresh 2026-12-01
- These are defects from review (a pinned run still probes Build, a traceback on a non-UTF-8 file, advertised names that do not match), so the plan lives in `bugs/`.

## Goal
Close the non-blocking gaps found when per-effort model priority was reviewed.

## Context read
Critic findings on 8d5228e and earlier passes, 2026-11-26.
- `scripts/orchestrate.py` ranks efforts even under `--endpoint X --no-failover`, where `main()` has already narrowed the fleet to the pin: with `nim` in a list it can probe hosted NVIDIA Build and print a note. Dispatch is unaffected.
- `anchor --show-model-priority` raises `UnicodeDecodeError` on a defaults file that is not UTF-8; the fleet silently ignores the whole file.
- `docs/docs/tooling/cli.md` says `nim:<model>` needs the exact model, name or alias; the code also accepts the model's name after `/`.
- `local:llama33`, `local:mistral-small` and `local:deepseek-r1-distill` (names `config.sh` advertises) do not match their usual Ollama model names.
- A lists-only save drops NUL bytes from other lines.
- `config.sh` has not been run on bash 3.2.

## Constraints
No change to endpoint order when a level has no usable list.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Skip ranking for a pinned `--no-failover` run | `scripts/orchestrate.py`, tests | no Build probe in a stub fleet | mid |
| 2 | Report an unreadable defaults file instead of a traceback or silence | `scripts/anchor.py`, `scripts/anchor_client.py`, tests | non-UTF-8 file gives a message naming it | mid |
| 3 | Match the advertised local family names, or stop advertising them for priority tokens; correct the `nim:<model>` sentence | `scripts/anchor_client.py`, docs, tests | each advertised name matches a sample model | mid |
| 4 | Run `config.sh` on bash 3.2 and fix what fails | `config.sh` | recorded run output | small |

## Done when
- `python3 -m pytest -q` is green and the items above are fixed or recorded as accepted limits.
