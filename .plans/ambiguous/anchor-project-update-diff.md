# Plan: Anchor project update with diffs

- **Value:** high
- **Priority:** P2
- **Slug:** anchor-project-update-diff
- **Preferred models:** mid, Claude Sonnet 5, Grok 4.5

## Refresh 2026-12-01
- **Superseded; confirm and close.** `anchor --check`, `--diff` and `--upgrade` (alias `--update`, with `--yes` / `--force`) now exist in `scripts/anchor.py` and match this plan's acceptance items. No Progress step is checked, so verify each Done-when item against the shipped CLI, then move to `completed/` (or delete). Parked in `ambiguous/` until a human confirms.

## Goal

Give projects a review-first way to refresh scaffolded Anchor files: show diffs between current Anchor source and the project tree, then apply updates only with explicit (or carefully scoped) consent — without clobbering user-owned or hand-edited instruction files.

## Context read

- `scripts/anchor.py` — `plan_copy`, `apply_copy`, `build_manifest`, `check_project`, refuse-overwrite scaffold
- `tests/test_anchor.py` — four-state check fixture, manifest shape
- `anchor/templates/plan.md` — plan format
- Platform install reality (Claude `.claude/rules/`, Grok AGENTS/rules folders, chat/Nemotron paste) and prior design discussion: prefer **copy + update** over submodule/symlink as default

## Constraints

- **No silent overwrite** of locally modified or unmanifested user files.
- Extend `scripts/anchor.py` (and `tests/test_anchor.py`); do not invent a second installer.
- Keep existing CLI: `--check` stays quiet summary; add `--diff` / `--update` (names may be bikesheded but semantics below are fixed).
- Python 3.10+, stdlib preferred for diffs (`difflib`); no new hard deps for core path.
- Model quirks stay out of callers; this is pure local file tooling.
- Docs that mirror repo behavior (`docs/docs/tooling/cli.md`, README, CHANGELOG) update with the feature.
- Symlink/submodule install modes are **out of scope** for this plan (optional later); this plan ships the portable copy-refresh story.

## Conventions

Python scripts under `scripts/`: functions with clear side-effect boundaries (plan → report → apply), pytest in `tests/`, no deep inheritance. Match existing `anchor.py` style (argparse, `SystemExit` for user errors, `REPO_ROOT` / manifest path constants).

## Background (why this, not symlinks)

Scaffold is a one-time copy. `--check` already classifies each managed file:

| State | Meaning today |
|-------|----------------|
| unchanged | project hash == manifest hash; source hash == manifest hash |
| locally modified | project hash ≠ manifest hash |
| upstream updated | project hash == manifest hash; source hash ≠ manifest hash |
| MISSING | dest gone |

Missing piece: **show the delta** and **apply selected updates**. That solves staleness for team/CI/Windows without requiring a live Anchor tree inside every repo.

## Design

### CLI surface

```text
anchor <project-dir> --check              # existing: one-line status per file
anchor <project-dir> --diff               # status + unified diff per changed/missing file; write nothing
anchor <project-dir> --update             # interactive: prompt per actionable file
anchor <project-dir> --update --yes       # non-interactive: only clean "upstream updated" (+ optional restore missing)
anchor <project-dir> --update --force     # allow taking upstream even when locally modified (still per-file or with --yes)
```

Flags are mutually exclusive in pairs where it matters: `--check` / `--diff` / `--update` are modes (one primary action). `--yes` and `--force` only apply with `--update`.

### Per-file policy

| State | Diff | `--update` default | `--update --yes` | `--update --force` |
|-------|------|--------------------|------------------|--------------------|
| unchanged | none | skip | skip | skip |
| upstream updated | project ↔ current source | prompt: take / skip | **take** | take |
| locally modified | project ↔ current source | prompt: keep / take / skip (default keep) | **keep** (refuse take) | prompt or take if `--yes --force` |
| MISSING (was in manifest) | (empty) ↔ source | prompt: restore / skip | **restore** | restore |
| unmanifested collision* | project ↔ would-be source | **never auto-change**; show in `--diff` as `user-owned` | skip | only with explicit future flag (not v1) |

\* e.g. pre-Anchor `CLAUDE.md` present, not in `.anchor-manifest.json`. v1: report under `--diff` if user passes a future `--diff-proposed` or when comparing full platform plan — **minimum for v1**: only manifest-tracked files. Document follow-up: additive rules-folder install without touching roots.

### Generated files (`ANCHOR-CONVENTIONS.md`)

- `src` is `null` in manifest; content is regenerated from framework + model_priority (existing `plan_conventions` / check path).
- `--diff`: regenerate → diff against on-disk.
- `--update`: treat like upstream updated if regenerated text ≠ on-disk and on-disk hash matches manifest (clean); if on-disk ≠ manifest hash, treat as locally modified.

### Manifest updates

After a successful **take** or **restore**:

- Rewrite file on disk from current source (or regenerated conventions).
- Update that entry’s `hash` to the new content hash.
- Optionally bump top-level `anchor_commit` / `generated_at` once per successful `--update` session (recommended: always refresh these when any file was applied).

Do **not** rewrite the whole `files` map to add new platform files in v1 (that is “re-scaffold / change platforms”). v1 only refreshes files already listed in the manifest. Adding newly introduced CORE_FILES paths can be a follow-up: “orphan source” / “new upstream file” detection.

### Diff format

- Unified diff via `difflib.unified_diff` (or equivalent), paths labeled `a/<dest_rel>` (project) and `b/<src_rel or generated>` (upstream).
- Header per file:

  ```text
  === path/in/project.md  [upstream updated]
  --- project
  +++ anchor:platforms/...
  @@ ...
  ```

- Truncation: if a single diff exceeds a reasonable size (e.g. 500 lines), print first N lines + `... [diff truncated; full: anchor ... --diff --file path]` — optional polish; v1 can dump full diffs.
- Exit codes: `--diff` / `--check` exit `0` always on successful run; optional later: exit `1` if any upstream updated (CI “drift gate”). Document as follow-up; not required for v1.

### Safety

- `--yes` must not take locally modified files without `--force`.
- Refuse to run `--update` / `--diff` without `.anchor-manifest.json` (same as `--check`).
- If source path missing from current Anchor checkout: report `source missing` and skip (do not delete project file).
- Dry-run: `--update --dry-run` shows planned actions without writing (align with existing `--dry-run` for scaffold).

### Out of scope (explicit non-goals for this plan)

- Symlink / hybrid install modes
- 3-way merge using historical scaffold blob (nice-to-have if `anchor_commit` is recoverable via git show; defer)
- Auto-merge conflict markers into `CLAUDE.md`
- Changing default scaffold behavior (still refuse overwrite on first install)
- Chat/Nemotron “paste into UI” automation

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Extract shared “classify file” helper from `check_project` (return structured records: path, state, project_hash, manifest_hash, source_hash, src_rel) so check/diff/update share one code path | `scripts/anchor.py` | unit tests for all four states + generated file | mid |
| 2 | Implement unified-diff renderer; wire `--diff` to print classification + diffs; no writes | `scripts/anchor.py` | `pytest` + manual on a fixture project | mid |
| 3 | Implement `--update` interactive prompts (take/keep/skip/restore) with policy table; refresh manifest hashes + commit/timestamp | `scripts/anchor.py` | interactive smoke; non-tty without `--yes` exits cleanly | mid |
| 4 | Implement `--update --yes` and `--force` / `--dry-run` combinations per safety rules | `scripts/anchor.py` | pytest with monkeypatched stdin / flags | mid |
| 5 | Tests: four-state fixture for `--diff` output; `--yes` takes only upstream-updated; refuses locally modified without `--force`; missing restore; generated conventions | `tests/test_anchor.py` | `pytest -q tests/test_anchor.py` | small/mid |
| 6 | Docs: CLI help docstring, `docs/docs/tooling/cli.md`, README scaffold section, `CHANGELOG.md` under Unreleased | docs + CHANGELOG | `python3 scripts/check_docs_sync.py` if applicable; human skim | small |
| 7 | (Follow-up, same PR or next) Optional: `--file <path>` filter; CI-friendly `--check --fail-on-drift` | `scripts/anchor.py`, docs | pytest | small |

## Implementation notes

### Suggested API sketch (internal)

```python
@dataclass
class FileStatus:
    dest_rel: str
    state: str  # unchanged | locally_modified | upstream_updated | missing | source_missing
    src_rel: str | None
    project_text: str | None
    upstream_text: str | None  # current source or regenerated conventions
    manifest_hash: str

def classify_project(project_dir: Path) -> list[FileStatus]:
    ...

def render_diff(status: FileStatus) -> str:
    ...

def apply_updates(project_dir: Path, statuses: list[FileStatus], *, yes: bool, force: bool, dry_run: bool) -> None:
    ...
```

Refactor `check_project` to call `classify_project` and print one-liners only.

### Prompt UX (interactive)

```text
anchor/ANCHOR.md  [upstream updated]
  take this file from Anchor? [Y/n/d(diff)/q(quit)]
```

- `d` re-prints diff for that file
- `q` stops; already-applied files stay applied; manifest rewritten for applied only (or rewrite manifest once at end with all successful applies — prefer **end-of-run rewrite** of whole manifest file list hashes for applied set to avoid partial corrupt JSON: write temp then replace)

### Compatibility

Projects scaffolded before this change still have valid manifests; no migration needed. Projects without manifests still only get “run scaffold first / no manifest” errors.

## Risks

| Risk | Mitigation |
|------|------------|
| User takes upstream and loses careful CLAUDE.md edits | Default keep on locally modified; clear state label; no `--yes` take without `--force` |
| Large binary-ish or huge markdown dumps | Doctrine files are text; if non-UTF8, skip with error line |
| Manifest hash drift after partial update | Atomic manifest write at end; only update hashes for files actually written |
| Source Anchor repo moved/outdated relative to user’s expectation | Diff header shows `src_rel` and current `REPO_ROOT` commit in session banner (same as `--check`) |
| New CORE_FILES not in old manifests never appear | Document: re-scaffold or future “sync file list” command; v1 refreshes known files only |
| Interactive mode in CI | Require `--yes` when stdin is not a tty; else exit with message |

## Escalation triggers

- Ambiguity about whether unmanifested roots should appear in `--diff` → product decision; default v1 = manifest only
- Desire for 3-way merge / git-object recovery from `anchor_commit` → separate plan
- Symlink install mode → separate plan (compose later with same classify/diff engine)

## Done when

- [ ] `anchor <dir> --diff` prints per-file state and unified diffs for all non-unchanged manifest files; writes nothing
- [ ] `anchor <dir> --update --yes` updates only clean `upstream_updated` (and restores `missing` if agreed in policy); leaves `locally_modified` untouched
- [ ] `anchor <dir> --update --yes --force` can replace locally modified with upstream
- [ ] After apply, `.anchor-manifest.json` hashes match on-disk content for updated files
- [ ] `anchor <dir> --check` still works; uses shared classifier
- [ ] `pytest -q tests/test_anchor.py` green with new cases
- [ ] CHANGELOG + CLI docs mention `--diff` / `--update`
- [ ] Manual smoke: scaffold tmp project → edit Anchor source file → `--diff` shows it → `--update --yes` applies → `--check` all unchanged

## PR slicing (optional)

1. **PR1:** classify refactor + `--diff` + tests (read-only, low risk)  
2. **PR2:** `--update` + `--yes` / `--force` / `--dry-run` + tests + docs  

## Related later work (not this plan)

- Additive install into `.claude/rules/` / `.grok/rules/` without overwriting root instruction files  
- Opt-in symlink/hybrid install mode  
- `anchor update` as argv alias of `--update` if desired for discoverability  
- Exit code / CI drift gate on `--check`  
- 3-way merge when scaffold-time content is recoverable from `anchor_commit`
