# Plan: Add opencode and pi as supported platforms

- **Value:** high
- **Priority:** P2
- **Slug:** opencode-pi-platform
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none

## Likely touch points
- `scripts/anchor.py: PLATFORMS` — add `opencode` and `pi` keys with file mappings
- `config.sh: VALID_PLATFORMS + interactive menu` — add the new platform keys
- `platforms/opencode-pi/` (new) — AGENTS.md-based brief + skill cards for both harnesses
- `docs/docs/platforms/opencode-pi.md` (new) — synced docs page (check `scripts/check_docs_sync.py`)
- `README.md` layout table — mention the new platform folder

## Progress
- [x] Step 1: Write platform briefs under `platforms/`
- [x] Step 2: Wire platform keys into `scripts/anchor.py` PLATFORMS and `config.sh`
- [x] Step 3: Add synced docs pages and README mention
- [x] Step 4: Verify scaffold into a temp project + docs-sync check
- [ ] Done when holds

## Handoff
- Scope grew while executing: the operator asked for three separate platforms
  (opencode, pi, codex), explicitly rejecting a shared `platforms/opencode-pi/`
  brief as mixing distinct harnesses. Shipped as `platforms/<key>/AGENTS.md` per
  harness — each brief self-contained, no shared file, no conditionals.
- Upstream 0.5.0 renamed the scaffolder to `anchor init`; docs, blog post, and
  briefs use `anchor init <dir> --platform <key>`.
- Docs pages: `docs/docs/platforms/{opencode,pi,codex}.md`; blog post
  `2026-12-02-opencode-pi-codex.md`; `test_check_docs_sync.py`'s pinned SYNC_MAP
  grew the three new 1:1 pairs.
- Local test gate: `test_lane_commit.py` (2 tests) and `test_mqtt_load_publish.py`
  need a live executor endpoint / broker; `test_anchor_cli_golden.py` (9),
  `test_anchor_ops.py` (1), `test_plan_watch.py` (hang), harness-budget
  `sys_modules` and 6 ruff findings all reproduce on pristine `origin/main` —
  environment artifacts (Python 3.14, no endpoints), operator approved proceeding.

## Goal
Users of the opencode (opencode.ai) and pi (earendil-works/pi, pi.dev) terminal coding agents can scaffold a project with `anchor <dir> --platform opencode,pi` and get working AGENTS.md-based instructions that drive the same `anchor work` / `draft` / `review` plan loop as the existing platforms.

## Context read
- https://carefreeinv.com/anchor/ and /anchor/roadmap/ ("Reaching more machines and more people"; "Other places to run Anchor")
- `platforms/` layout: single-file briefs dropped at project root (AIDER.md, GROK.md, NEMOTRON.md, CHAT.md); multi-file harnesses get command/skill trees (claude-code, grok-build)
- `scripts/anchor.py` `PLATFORMS` dict maps platform key → (label, [(src, dest)])
- `config.sh` `VALID_PLATFORMS=(claude grok nemotron local chat)` + numbered interactive menu
- opencode reads project-root `AGENTS.md` plus global `~/.config/opencode/AGENTS.md`; `opencode.json` `instructions` field adds glob-matched files; has `/init`
- pi reads project `AGENTS.md`, `~/.agents/skills/` and `.agents/skills/` (Agent Skills spec), prompt templates as markdown invoked via `/name`, extensions as TS modules in `~/.pi/agent/extensions/`
- `docs/docs/platforms/*.md` carry a `<!-- synced-from: platforms/... @ <sha> -->` header enforced by `scripts/check_docs_sync.py`
- `.plans/README.md` lane rules (this file lives in `features/` = ready)

## Constraints
- Both harnesses are AGENTS.md-based, so the scaffolded file is an `AGENTS.md` (plus per-harness extras), not a root file named after the tool
- Do not break existing platforms: `anchor --check/--diff/--upgrade` must still pass for claude/grok/nemotron/local/chat
- Docs rule: docs describe shipped state only; new docs page must pass `check_docs_sync.py`
- No secrets in any scaffolded config; host-specific values stay in gitignored files
- Match existing style of `platforms/aider/AIDER.md` (queen-bee plans, drone executes) where applicable

## Conventions
- Python: Protocols / narrow ABCs, composition over inheritance (repo idiom)
- Shell (config.sh): match existing case/menu style
- Markdown: match existing platform briefs; no Lane:/Status: headers in plan files (path is authoritative)

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write `platforms/opencode-pi/AGENTS.md` (shared brief) plus opencode- and pi-specific cards (opencode.json instructions hint, pi prompt-template/skills note) | `platforms/opencode-pi/*` | files exist; content covers work/draft/review verbs | mid |
| 2 | Add `opencode` and `pi` entries to `PLATFORMS` in `scripts/anchor.py` mapping to the new files; update `--list` output if derived | `scripts/anchor.py` | `python scripts/anchor.py --list` shows opencode, pi | mid |
| 3 | Add keys to `VALID_PLATFORMS` and the interactive menu in `config.sh` | `config.sh` | `bash config.sh --platform opencode,pi --help`-style validation accepts keys; rejects bogus key | mid |
| 4 | Add `docs/docs/platforms/opencode-pi.md` synced page + README layout-table row | `docs/docs/platforms/`, `README.md` | `python scripts/check_docs_sync.py` passes | mid |
| 5 | Scaffold a temp project with `--platform opencode,pi` and confirm files land at expected paths | temp dir | `anchor <tmp> --platform opencode,pi` produces AGENTS.md etc.; `--check` clean | mid |

## Risks
- opencode and pi both auto-load AGENTS.md; if a project scaffolds both plus claude, two root instruction files (CLAUDE.md + AGENTS.md) coexist — verify no conflict in docs wording
- GitHub issue tracking may prefer one issue per harness; keep this plan as the umbrella

## Escalation triggers
- Harness conventions unclear (e.g. pi extension API changes) → check official docs before writing the card
- Scaffold conflicts with existing root files → ask human whether to merge or keep separate

## Done when
- `python scripts/anchor.py --list` includes `opencode` and `pi`
- `./config.sh --platform opencode,pi ...` (non-interactive path) validates
- Scaffolding a temp project with both platforms writes the expected files and `anchor --check` reports no diff
- `python scripts/check_docs_sync.py` passes with the new docs page
- Tests (`pytest tests/`, if covering scaffold) pass
