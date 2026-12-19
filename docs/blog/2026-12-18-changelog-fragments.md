---
title: "One changelog file per change"
authors: [carefree]
tags: [announcement, feature, skills]
---

Parallel branches no longer have to fight over `## [Unreleased]`. Anchor can now
keep unreleased notes in `changelog.d/`, one file per change.

<!-- truncate -->

When several agents work at once, each in its own worktree, they all add a line
to the same block of `CHANGELOG.md`, and the second merge conflicts. With one file
per change, each branch adds its own.

A note is a Markdown file named `<slug>.<type>.md`, for example
`changelog.d/fix-login.fixed.md`. The type is a Keep a Changelog heading: `added`,
`changed`, `deprecated`, `removed`, `fixed` or `security`. `/commit-prep` writes the
file. `anchor release` groups the notes into the dated section of `CHANGELOG.md` and
deletes the files in the same commit, so the published changelog looks the same as
before.

Nothing changes until you choose it. On a project with a single `CHANGELOG.md`,
`/release` offers the move once per run. You can also do it yourself:

```bash
python scripts/changelog_layout.py --root . --migrate
```

In a scaffolded project the script is under `.anchor/scripts/`. It moves each
unreleased note into its own file, leaves released sections untouched and does not
commit.

If you already use Towncrier, scriv or Changie, Anchor leaves your files alone and
tells you which command to run before tagging.
