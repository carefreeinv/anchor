# Plan: A docs page can carry a `synced-from` stamp that nothing checks

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work.
     Promote via /draft --promote when scoped. -->

- **Value:** low
- **Priority:** P3
- **Slug:** docs-sync-orphaned-mirror-guard
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** mcp-guard-docs-sync-and-sdk-pin
- **Release:** docs-improvements

## Progress
- [ ] Step 1: Decide the orphan rule and its false-positive boundary
- [ ] Step 2: Implement the reverse check in `check_docs_sync.py`
- [ ] Step 3: Tests, including the multi-comment page
- [ ] Step 4: Docstring + CHANGELOG
- [ ] Done when holds

## Goal

`scripts/check_docs_sync.py` reports a docs page that carries a `synced-from`
stamp but is **not** registered in `SYNC_MAP`, so a page cannot be silently
unguarded while a stale comment leaves it looking supervised.

## Why this exists

Raised by the `/review` critic on `mcp-guard-docs-sync-and-sdk-pin` (2026-08-21)
as a follow-up explicitly outside that plan's scope.

`check()` iterates `SYNC_MAP.items()` (`scripts/check_docs_sync.py:57`). It only
ever visits pages that are **registered**. A page whose entry is deleted — or
renamed, or never added after someone copied the stamp from a neighbouring page —
is never visited at all. The `<!-- synced-from: … @ <hash> -->` comment stays in
the file, so the page still *looks* supervised in review, in a diff, and to the
next person who opens it. Nothing anywhere says otherwise.

This is the same failure shape the checker exists to prevent, pointed the other
way: the existing guard catches *"source moved, page not re-reviewed"*, and this
one catches *"page left the guard, comment stayed"*.

## Not a live defect — a latent one

Verified 2026-08-21 on `main`; there are **zero** orphans today:

    $ grep -rl 'synced-from:' docs/docs/ | sort            # 8 pages
    $ python3 -c "…; print(sorted(set(SYNC_MAP.values())))"  # the same 8 pages
    $ comm -23 has_comment.txt registered.txt              # (empty)

34 markdown pages exist under `docs/docs/`; 8 are registered mirrors. Nothing is
broken right now, and the guard would print nothing on day one. That is the
argument for **low value / P3** — it buys insurance against a future deletion,
not a repair. Do not let this plan's framing drift into claiming a live bug.

## Context read

- `scripts/check_docs_sync.py` — `SYNC_MAP` at `:28`, `SYNC_COMMENT_RE` at `:39`,
  `check()` at `:54` (iterates registered entries only), `stamp()` at `:79`,
  `main()` at `:93` (prints `OK — {len(SYNC_MAP)} docs page(s) in sync`)
- `tests/test_check_docs_sync.py` — every `check()` test monkeypatches a
  single-entry `SYNC_MAP` and a `tmp_path` `REPO_ROOT`; the pattern to reuse
- `.plans/features/mcp-guard-docs-sync-and-sdk-pin.local.md` — the sibling plan
  that widens `SYNC_MAP` keys to a tuple of sources (see Depends on)

## Depends on (detail)

- `mcp-guard-docs-sync-and-sdk-pin` — that plan makes one page carry **three**
  `synced-from` comments (one per registered source). A guard written against
  today's one-comment-per-page assumption would start failing the moment it
  lands. Build this on top of the many-source schema, not before it. It also adds
  the `_sources()` helper this plan should reuse rather than re-deriving.

## Constraints

- **Match the exact stamp shape, not the substring.** Reuse `SYNC_COMMENT_RE`
  (`<!-- synced-from: <path> @ <40 hex> -->`). A bare `grep synced-from` would
  false-positive the moment anyone documents the format in prose or a fenced code
  block. Nothing does today (verified — every occurrence in `docs/docs/` is a real
  stamp), which is exactly why the boundary must be fixed now rather than after a
  confusing red run.
- **Scope the scan deliberately and say so.** `docs/docs/**/*.md` is the mirror
  tree; `docs/blog/` is not, and blog posts are free to quote anything. Whichever
  is chosen, record the reason next to the code.
- Stdlib only, Python 3.10+ — same as the rest of the checker.
- Must not change the existing exit-code contract or `--stamp` behaviour: CI
  consumes both.
- The new failure must be **actionable**: naming the page is not enough, since the
  reader's next question is always "so should it be registered, or should the
  comment go?" Say both options in the message.

## Open questions

1. Is an orphan an **error** (exit 1, blocks CI) or a **warning** (reported,
   exit 0)? An accidental deletion is a real regression, which argues for error.
   But a deliberate un-mirroring — a page that stops being a copy — would then
   fail CI until someone strips a comment they may not know about. Leaning error,
   because the fix is one line and the message can say exactly which line.
2. Should `--stamp` **remove** a stamp from an unregistered page, or only report
   it? Removing is convenient and also destructive; reporting keeps `--stamp`
   honest. Leaning report-only.
3. Does the reverse case matter — a page registered in `SYNC_MAP` that does not
   exist on disk? `check()` may already surface this as a read failure; confirm
   before adding a second code path for it.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Answer the three open questions and write the decisions into the module docstring. Confirm question 3's current behaviour by pointing `SYNC_MAP` at a non-existent page and observing what `check()` actually does — do not assume | `scripts/check_docs_sync.py` docstring | decisions recorded; question 3 answered with observed output pasted into the plan | mid |
| 2 | Add the orphan scan to `check()`: walk the chosen tree, match `SYNC_COMMENT_RE`, and report any page not among `SYNC_MAP`'s values. Reuse `_sources()`; do not re-derive the page set | `scripts/check_docs_sync.py` | `python3 scripts/check_docs_sync.py` still exits 0 on a clean tree and still prints its OK line | mid |
| 3 | Tests: (a) a page with a stamp and no entry is reported; (b) a **multi-comment** page that *is* registered is **not** reported — the sibling plan's `mcp-servers.md` shape; (c) the 8 real pairs still pass; (d) a page containing the literal text `synced-from` in prose is not reported | `tests/test_check_docs_sync.py` | `pytest -q tests/test_check_docs_sync.py`; then delete one `SYNC_MAP` entry and confirm the suite goes **red** | mid |
| 4 | Docstring + CHANGELOG describing the shipped guard. State plainly that this checks **registration**, not content — the checker still compares hashes only | `scripts/check_docs_sync.py`, `CHANGELOG.md` | `check_docs_sync.py` 0; docs build green | mid |

## Done when

- [ ] A page carrying a valid `synced-from` stamp but absent from `SYNC_MAP` is reported, with a message naming both remedies (register it, or remove the stamp)
- [ ] A registered page carrying **several** stamps is not reported
- [ ] Deleting any single `SYNC_MAP` entry turns the test suite red
- [ ] Prose containing the words `synced-from` outside the exact stamp shape is not reported
- [ ] The existing 8 entries, the exit-code contract, and `--stamp` are unchanged
- [ ] The docstring states this guards registration, not content

## Out of scope

- Verifying that a mirror's **content** matches its source — the checker compares
  git blob hashes and cannot do this. That limitation is deliberate and documented;
  this plan must not blur it.
- Auto-registering discovered pages, or auto-stripping stamps
- Extending the checker beyond markdown mirrors
- Any change to the many-source schema itself (`mcp-guard-docs-sync-and-sdk-pin`)
