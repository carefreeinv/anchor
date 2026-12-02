# Plan: Scaffold `.anchor/upstream.yaml` when a project has an upstream issue queue

<!-- Local-only draft (*.local.md). Path under drafts/ = not ready for /work.
     Human promotes to features/ when scoped for implementation. -->

- **Value:** high
- **Priority:** P2
- **Slug:** upstream-config-scaffold
- **Preferred models:** mid, coding-agent
- **Depends on:** none
- **Release:** external-backends

## Progress
- [ ] Step 1: Define `.anchor/upstream.yaml` schema + example
- [ ] Step 2: Implement provider-agnostic detect heuristics
- [ ] Step 3: Wire detect into scaffold / upgrade / check
- [ ] Step 4: Unit tests for detectors + write/skip rules
- [ ] Step 5: Docs + CHANGELOG (shipped behavior only)
- [ ] Done when holds

## Goal

When `anchor` scaffolds or upgrades a project that **looks like it has an upstream issue tracker**, automatically write a small **tracked** config file (`.anchor/upstream.yaml`) naming the queue URL(s) and provider — so later skills (especially `/pull-issues`) and humans share one source of truth. Projects with no detectable queue get **no** file (or an empty stub only if the operator asks).

## Context read

- Scaffold / upgrade / check: `scripts/anchor.py` (`detect_framework`, `PLATFORMS`, manifest `.anchor-manifest.json`, conventions write)
- Existing per-project YAML under `.anchor/`: `.anchor/mcp.yaml` (orchestrator), proposed `.anchor/plans-backend.yaml` in `linear-plans-backend` (review-needed) — **do not overload those**; keep upstream queues in their own file
- Clip motivating case: Drupal module `drupal/clip` → `https://www.drupal.org/project/issues/clip` (composer name + `*.info.yml`); not every PHP project is a d.o module
- Soft-related: `pull-issues-skill` (consumer of this config — draft sibling); `linear-plans-backend` (Linear as *plans backend*, not upstream import); `optimize-skill` (completed — project-type detection pattern)
- Inventoried `.plans/**` (2026-09-06): **no** open plan owns upstream-issue-queue config or scaffold detection of trackers

## Depends on (detail)

- `none` — schema + detection + scaffold write is foundational; `/pull-issues` depends on **this** plan, not the reverse.

## Constraints

### Provider-agnostic (hard)

Config must **not** assume Drupal. v1 providers (enum in schema):

| `provider` | Typical project signals | Canonical queue shape |
|------------|-------------------------|------------------------|
| `github` | `git remote` → `github.com/OWNER/REPO`; `package.json` / `composer.json` `repository` URL | `https://github.com/OWNER/REPO/issues` |
| `gitlab` | `git remote` → `gitlab.com/…` or self-hosted GitLab path with `/issues` | `https://…/GROUP/PROJECT/-/issues` |
| `drupal_org` | `composer.json` `"name": "drupal/<project>"`; and/or `*.info.yml` `type: module\|theme\|profile` **plus** a resolvable project machine name | `https://www.drupal.org/project/issues/<project>` |
| `rss` | Operator-supplied feed URL only (no auto-detect required in v1) | any Atom/RSS issues feed |
| `custom` | Explicit URL only | opaque URL for humans / skill adapters later |

Add providers later without breaking the file shape (`queues: [{provider, url, …}]`).

### Write rules (hard)

- **Only write when confidence is high** (at least one queue with `url` + `provider` resolved). Never invent a Drupal.org project from a generic `composer.json` that is not `drupal/*`.
- **Never overwrite** a locally modified `.anchor/upstream.yaml` on upgrade unless `--force` (same spirit as other managed files). Prefer: if file exists and is unmanaged/human, leave it; if scaffold-managed and upstream template changed, follow existing TAKE/KEEP upgrade matrix — **or** treat the file as **project-owned after first write** (recommended for v1): scaffold writes once when missing; upgrades never clobber. Document the choice in the skill/docs.
- **Do not** put secrets in this file (tokens stay in env / gitignored local overlays).
- File is **git-tracked** project metadata (like conventions language), not private.

### Scaffold UX (hard)

- On **new scaffold**: if detection succeeds, print the proposed queue(s) and write the file; if interactive tty, offer a one-line confirm/edit (“Use detected issue queue? [Y/n/edit]”) — non-interactive (`--yes`) writes when detected.
- On **`--upgrade` / `--check`**: if file missing and detection now succeeds, **propose** adding it (`--check` reports; `--upgrade` adds when missing and not refused). Do not spam projects that intentionally have no upstream.
- CLI escape hatch: `anchor <dir> --set-upstream <url>` and/or `--no-upstream` to skip write this run.

### Out of scope (this plan)

- Fetching issues or writing `.plans/` drafts (that is `pull-issues-skill`)
- Authenticating to private trackers
- Replacing Linear/GitHub as the *plans backend*

## Conventions

Python in `scripts/anchor.py` (+ small helper module if needed, e.g. `scripts/upstream_detect.py`): pure detect functions, composition over inheritance; YAML via existing project patterns. SOLID; no secrets in tree.

## Design (config shape)

```yaml
# .anchor/upstream.yaml — optional; absent means "no configured upstream"
# Written by `anchor` scaffold/upgrade when heuristics match; human-editable.

version: 1
queues:
  - id: primary                 # stable slug for plan footers / dedupe keys
    provider: github            # github | gitlab | drupal_org | rss | custom
    url: https://github.com/acme/widget/issues
    # Optional hints for adapters (skill may ignore unknown keys):
    # owner: acme
    # repo: widget
    # project: clip             # drupal.org machine name
    # atom: https://…/issues/rss/…
defaults:
  open_only: true
  # Skill defaults (overridable by /pull-issues flags):
  write_lane: drafts            # drafts | features | bugs — skill still defaults private .local.md in drafts
  max_new_plans: 20
```

Detection priority when multiple signals conflict: explicit CLI → existing file → `git remote get-url origin` → package manifest `repository` → ecosystem-specific markers (`drupal/*`, etc.). Prefer **one** primary queue; additional queues only when clearly distinct (rare).

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Lock schema + example under `anchor/scaffold/` (or docs fixture); document providers table | `anchor/scaffold/…`, short schema comment in example YAML | Example validates mentally against Design section | small |
| 2 | Implement `detect_upstream(project_dir) -> list[Queue]` with unit tests: GitHub remote, GitLab remote, `drupal/foo` composer, generic PHP composer → **no** d.o, no-remote blank project → empty | `scripts/upstream_detect.py` (or equiv), `tests/…` | `pytest` cases green | mid |
| 3 | Integrate into `anchor.py` scaffold / upgrade / check / optional `--set-upstream` / `--no-upstream`; write-once-when-missing policy | `scripts/anchor.py`, manifest handling if needed | Manual: scaffold a temp dir with a fake github remote → file appears; second upgrade does not clobber edits | mid |
| 4 | Mention in CLI docs + brief note in skills overview that projects may carry `.anchor/upstream.yaml` | `docs/docs/tooling/cli.md`, maybe `docs/docs/skills/overview.md` one line | Docs describe **shipped** behavior only | small |
| 5 | CHANGELOG via `/commit-prep` when landing | `CHANGELOG.md` | Entry present | small |

## Risks
- **False positive Drupal/GitHub URLs → mitigation:** require strong signals (`drupal/` vendor, parseable `github.com/OWNER/REPO`); interactive confirm when tty; easy human edit/delete of the YAML.
- **Collision with `linear-plans-backend` mental model → mitigation:** docs one-liner: upstream = *import source for drafts*; plans-backend = *where Anchor plans live*.
- **Self-hosted GitLab / Gitea / Forgejo → mitigation:** v1 `custom`/`rss` + optional `gitlab` if remote host looks like GitLab; expand later.
- **Managed-file vs project-owned → mitigation:** v1 write-once-when-missing avoids upgrade fights.

## Escalation triggers
- Need OAuth / private-repo detection at scaffold time → human / separate plan
- Schema wants to merge into `.anchor/mcp.yaml` instead → ask human once; do not bikeshed mid-implement

## Done when
- `.anchor/upstream.yaml` schema is documented and an example ships in the Anchor tree.
- `detect_upstream` has passing unit tests for github, gitlab, drupal_org positive cases and at least two negative cases.
- New scaffold / missing-file upgrade path writes the file when detection succeeds and skips when it does not.
- Existing human-edited file is not clobbered by default upgrade.
- CLI docs mention the behavior; CHANGELOG updated on ship.
- No issue-fetching or `.plans` draft writes land in this plan’s diff.
