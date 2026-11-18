---
title: "`anchor watch` pulls, works, and critics without a coding harness"
authors: [carefree]
tags: [feature, tooling]
---

Leave a project with **`anchor watch --endpoint <nick>`** (or **`anchor --watch`**)
in a plain shell or a systemd user unit. Every ten minutes, and when `.plans/`
changes, it fast-forward pulls integration, works one ready plan, and runs the
critic on one `review-needed/` plan. Cursor, Grok Build, and Claude Code are
optional.

<!-- truncate -->

Default argv is critic-only: ACCEPT stays in `review-needed/` until a human
`anchor review --approve` or you pass **`--land`**. `--land` fast-forwards ACCEPT
onto local `dev` and never implies `--force-approve`. `--promote` and
`--release` are standing authorization on that same argv; existing release
gates still refuse a tag when finished work is off-base.

`anchor fleet-watch --worker …,loop=watch` emits `ExecStart=… anchor watch`.
The default worker is still `work_once --watch` (claim + orchestrate only).
