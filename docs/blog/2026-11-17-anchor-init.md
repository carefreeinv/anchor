---
title: "anchor init scaffolds a project"
authors: [carefree]
tags: [feature, tooling]
---

**`anchor init`** is the named scaffolder. In a directory with no `.plans/`,
it does what no-argument `anchor` used to do: copy doctrine, platforms,
optional fleet, `.plans/`, conventions, and `.anchor-manifest.json`.

<!-- truncate -->

`anchor init <project-dir>` matches historical `anchor <dir>`. Empty `anchor`
never writes; it names `anchor init`, or `anchor work` / `anchor plans` when
`.plans/` already exists. `init` is not a plan verb. `anchor --upgrade` /
`--check` / `--diff` still work without `init`.
