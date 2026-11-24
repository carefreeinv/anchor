---
title: "When the CLI dies, skills file a bug and keep going"
authors: [carefree]
tags: [docs, skills]
---

Grok and Claude `/work`, `/review`, `/draft`, and `/release` now treat a
**runtime** CLI failure as something to recover from, not something to sit
on. They write a `.plans/bugs/` plan and immediately continue with the
skill's in-session logic.

<!-- truncate -->

Probe once this session still stands: when `anchor` works, it owns the
plan loop. Crash, empty critic, hang, unexpected exit 2, or critic not
delegated is different from idle/usage (empty queue, missing slug). Those
idle cases stay as reported. A runtime failure files the bug, drops CLI
ownership of **that verb** for the rest of the session, and falls back —
review spawns a harness critic, work runs `work_once.py` then executes in
chat, draft writes the plan in-session. The operator does not have to say
“do it yourself.”
