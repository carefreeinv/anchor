---
title: "Agents no longer commit unless you ask"
authors: [carefree]
tags: [announcement, doctrine, fix]
---

Experiment freely: outside plan work, Anchor's instructions now tell agents to
leave your changes uncommitted until you ask for a commit.

<!-- truncate -->

The instructions said when finished plan work should be committed, but not that
other work should be left alone. A passing `/commit-prep` or a finished request
is not permission, and in a free-form session the agent should not offer a
commit after each change.

Plan execution (`/work`, `anchor work`) still commits on its feature branch, and
skills that move files under `.plans/` still commit those moves.

The Aider example configs now set `auto-commits: false` and
`dirty-commits: false`, so you commit with `/commit`.

Existing projects need the update, for example `anchor <project-dir> --upgrade`.
If you already copied an Aider example to `.aider.conf.yml`, add both lines
yourself.
