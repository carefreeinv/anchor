<!-- anchor: changelog fragments -->
# Changelog fragments

One file per user-visible change, so parallel branches never edit the same lines.

- Name: `<slug>.<type>.md`, where `<slug>` is the plan or branch name and
  `<type>` is one of `added`, `changed`, `deprecated`, `removed`, `fixed`, `security`.
  A second note of the same type is `<slug>.<type>.2.md`.
- Content: the Markdown note, with or without a leading `- `.
- A release moves every fragment into a dated section of `CHANGELOG.md` and
  deletes the files. Keep this README: it marks the layout.
