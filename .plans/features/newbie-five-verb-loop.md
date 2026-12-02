# Plan: Make Anchor approachable for newbies — Draft, Promote, Work, Review, Ship

- **Value:** high
- **Priority:** P2
- **Slug:** newbie-five-verb-loop
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** anchor-interactive-tui
- **Release:** docs-improvements
- **Soft coord:** `quick-install-docs` (same README / intro / quick-start files; that draft owns install-step collapse + command-name collisions — this plan owns the five-verb daily loop and positioning, not install). `docs-audience-toggle` (Basic/Advanced site chrome; this copy is the Basic-mode story and must not duplicate flag tables). `docs-cli-work-loop` (completed; already put a copy-paste operator loop on `anchor/cli.md`). `anchor-cli-help-reference-generator` (do not implement).

## Likely touch points
- `README.md` — core-idea + Quick start loop
- `docs/docs/intro.md` — hero, one-paragraph, mermaid, Quick start pointers
- `docs/docs/quick-start.md` — non-technical daily loop table
- `anchor/cli.md` — operator-facing five-verb recipe (SYNC_MAP → plan-verbs)
- `docs/docs/tooling/plan-verbs.md` — mirror of `anchor/cli.md`
- `platforms/claude-code/CLAUDE.md` — standing “prefer `anchor`” loop one-liner
- `platforms/grok-build/GROK.md` — same one-liner
- `docs/docs/platforms/claude-code.md` / `docs/docs/platforms/grok-build.md` — synced-from those briefs
- `CHANGELOG.md` — Unreleased Changed
- `scripts/check_docs_sync.py` — stamp after a real mirror match

## Progress
- [ ] Step 1: Confirm TUI is shipped; freeze live verb names
- [ ] Step 2: Hero positioning + five-verb loop on intro + README
- [ ] Step 3: Quick-start daily loop as Draft → Promote → Work → Review → Ship
- [ ] Step 4: Three clients: interactive CLI, Claude Code, Grok Build
- [ ] Step 5: cli.md / plan-verbs / CHANGELOG / docs-sync
- [ ] Done when holds

## Goal
A newcomer who opens README or the docs intro can follow one five-step loop — **Draft a plan. Promote it. Work it. Review it. Ship it.** — and see Anchor as a narrowly tailored way to vibe-code that is moored in time-tested project management, acceptance criteria, rigorous reviews, and regular documented releases. The same loop is offered on the **interactive CLI** (after it ships), **Claude Code**, and **Grok Build**.

## Context read
- Operator request (this draft): highlight `Hey Agent! Draft a plan. Promote it. Work it. Review it. Ship it.` Reinforce vibe-code *with* PM discipline (plans, Done when, critic + human survey, `/release` cycles). Depend on the pending interactive CLI upgrade so docs can name that CLI as a first-class option next to Claude Code and Grok Build.
- `.plans/features/anchor-interactive-tui.local.md` — **unworked** P3 ready plan. Bare TTY `anchor` becomes a stdlib REPL over existing verbs (`draft` / promote / `work` / `review` / `release`). Headless empty argv stays refuse. This is the “pending interactive cli plan upgrade.” **Hard dep:** this docs plan must not describe a TUI that is not on the tree it lands on (mythos-core rule 12 / docs-as-current-state).
- Shipped loop today (`docs/docs/quick-start.md` § Step 5): draft → list → promote → work → review → `review --promote` → optional `fleet-watch`. Accurate but table-shaped and CLI-flaggy; the five-word slogan is not the hero. “Ship” is not a verb: mainline is `anchor review --promote`; tags are `anchor release` (never merges).
- `README.md` still leads with Mythos-class / orchestrator / local-model economics, then a 4-step Quick start that mixes doctrine, `config.sh`, scaffold, and fleet `endpoints.yaml`. The five-verb loop is a later code block, not the first thing a newbie sees.
- `docs/docs/intro.md` hero is the Mythos-class one-liner + mermaid of doctrine/plans/fleet. “The one-paragraph version” is plan→cut specs→execute cheap→verify→review. That is the *internal* orchestrator pattern. Newcomers need the *operator* pattern first: draft → promote → work → review → ship.
- `.plans/completed/docs-cli-work-loop.local.md` already added a technical operator recipe to `anchor/cli.md`. Do not replace that contract; add a five-verb *front* that points at it.
- `.plans/drafts/quick-install-docs.local.md` wants a ≤5-step clone → `/anchor` → `/config` → CLI rewrite of README/intro Quick start, plus scaffold command-collision proposals. Overlaps files; different job. Soft coord: keep install steps here only as “get `anchor` on PATH / scaffold once,” then hand the daily loop.
- `.plans/drafts/docs-audience-toggle.local.md` — Basic pages walk tasks and **link** contracts; they do not restate flag tables. This plan’s intro/quick-start copy is that Basic walk.
- `.plans/drafts/optimize-docs-audience-standards.local.md` / `docs-skill.local.md` / `simplify-doctrine-rules.local.md` — no overlap (optimize detection, `/docs` launcher, mythos-core word count).
- Platform briefs (`platforms/claude-code/CLAUDE.md`, `GROK.md`) already “prefer `anchor` for the plan loop” with a long verb list. Newcomers never see that. One short five-verb sentence at the top of that standing rule is enough; do not rewrite routing/doctrine.
- This repo gitignores `.plans/`. Public docs must not cite this plan’s slug or the TUI plan as roadmap.

## Dependencies (how to fill)
Inventoried drafts / bugs / features / in-progress / review-needed / completed / blocked.

| Other plan | Relation |
|------------|----------|
| `anchor-interactive-tui` (features/, open) | **Depends on.** Docs may name bare-TTY `anchor` as a client only after that plan’s Done when holds on the branch this work lands on. |
| `quick-install-docs` (drafts/) | Soft coord — install sequence vs daily loop. Do not implement collisions. |
| `docs-audience-toggle` (drafts/) | Soft coord — this is Basic-mode copy. |
| `docs-cli-work-loop` (completed/) | Already shipped; extend, do not redo. |

No other open plan owns the five-verb newbie slogan or “vibe-code moored in PM” positioning.

## Depends on (detail)
- **`anchor-interactive-tui`:** executor checks the worktree has the TUI (live TTY empty-argv path or the tests/docs that plan added). If it is still unmerged, **stop** — do not write “run `anchor` with no args” as current product. Slash `/draft` `/work` `/review` and one-shot `anchor <verb>` are already shipped and stay documented either way.

## Design (do not re-litigate)

**The slogan (operator-facing, all clients):**

> Hey Agent! Draft a plan. Promote it. Work it. Review it. Ship it.

Map, do not invent verbs:

| Slogan | Shipped action |
|--------|----------------|
| Draft a plan | `anchor draft "…"` / TUI Draft / `/draft` |
| Promote it | `anchor draft --promote <slug>` / TUI Promote / `/draft --promote` |
| Work it | `anchor work` / TUI Work / `/work` |
| Review it | `anchor review` / TUI Review / `/review` (human survey) |
| Ship it | `anchor review --promote` then `anchor release` when tagging; TUI Release; `/release`. **Release never merges.** |

**Positioning sentence** (use once on intro + README, then link): Anchor is a narrowly tailored way to vibe-code — the same chat-driven energy, moored in time-tested project management: written plans, explicit acceptance criteria, a critic plus a human review, and regular documented releases.

**Three clients, one loop.** After the TUI ships, first-run copy names:

1. **Interactive CLI** — TTY `anchor` with no verb (the TUI plan’s menu).
2. **Claude Code** — slash `/draft` `/work` `/review` `/release` after one `anchor` probe.
3. **Grok Build** — same skills.

Do not rank them as “CLI replaces the harness.” Compatibility is the point.

**Tasks vs contracts.** Intro + README + non-technical quick-start carry the five steps and **link** [Plan workflow verbs](/tooling/plan-verbs) / `anchor/cli.md`. Flag tables, `--json`, `--force-approve`, fleet-watch stay on the contract page.

## Constraints
- Docs describe **shipped** state. No “coming soon TUI,” no `.plans/` slugs in public pages.
- Do not implement the TUI, `scripts/onboard.py`, a timed tutorial, or new verbs (`anchor ship` does not exist).
- Do not rewrite mythos-core, model-fitness, or install/PATH collision handling.
- Update **both** sides of every SYNC_MAP pair (`anchor/cli.md` ↔ `plan-verbs.md`; platform briefs ↔ `docs/docs/platforms/*`). Stamp only after the prose match is real.
- Python 3.10+ unused except verify commands.
- Default drafts stay `*.local.md`; this plan does not change draft privacy.

## Conventions
Docs-as-current-state. `check_docs_sync.py` hashes. Help goldens: `COLUMNS=80` if a quoted `--help` block changes (prefer not to touch help quotes unless they already drift).

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | On the feature branch, confirm `anchor-interactive-tui` is in git history / live empty-argv TTY path exists. Read live `anchor --help`, `anchor draft\|work\|review\|release --help`. Freeze the slogan→verb map in a Progress note. Stop if TUI is absent | notes in this plan | Progress note names the TUI commit or test; no unshipped flags | small |
| 2 | README + intro: lead with the slogan and the positioning sentence. Keep Mythos/orchestrator as the “why it works” section **below** the operator loop. Intro mermaid for newcomers is the five verbs, not the fleet diagram | `README.md`, `docs/docs/intro.md` | grep finds the five words in order on both; Mythos paragraph still present | mid |
| 3 | `docs/docs/quick-start.md` non-technical “daily loop” becomes five rows (Draft / Promote / Work / Review / Ship) matching the map. Install steps stay a short preamble; do not absorb `quick-install-docs` | `docs/docs/quick-start.md` | five rows; Ship names `review --promote` + `release`; no `anchor ship` | mid |
| 4 | Name the three clients on intro + quick-start (interactive `anchor`, Claude Code, Grok Build). Add one five-verb sentence to the “prefer `anchor`” standing rule on both platform briefs; mirrors follow | `docs/docs/intro.md`, `docs/docs/quick-start.md`, `platforms/claude-code/CLAUDE.md`, `platforms/grok-build/GROK.md`, `docs/docs/platforms/claude-code.md`, `docs/docs/platforms/grok-build.md` | each client named; slash aliases still documented | small |
| 5 | Front `anchor/cli.md` with the five-verb recipe pointing at existing flag tables. Mirror to plan-verbs. CHANGELOG Unreleased Changed. `python3 scripts/check_docs_sync.py --stamp` | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py` exits 0 | small |

## Risks
- Landing this before the TUI merge documents a menu that does not exist → **Depends on** + Step 1 stop.
- Colliding with `quick-install-docs` on README Quick start → this plan only rewrites the *loop* block and intro hero; leave numbered install mechanics unless they already contradict the slogan.
- “Ship it” read as auto-merge to `main` → copy must say human Promote on `review --promote`, then optional `release` (no merge).
- Duplicating `anchor/cli.md` flag tables onto intro → links only.

## Escalation triggers
- TUI design changed (Textual extra, different verbs) → update the map, do not invent a second loop.
- Live `--help` disagrees with tests in a way that needs CLI code → stop; file a bug plan.

## Done when
- README and docs intro open with the five-verb slogan and the vibe-code-plus-PM positioning sentence.
- Non-technical Quick start daily loop is those five steps, with Ship mapped to `review --promote` + `release`.
- Interactive CLI, Claude Code, and Grok Build are named as compatible ways to run the same loop.
- `anchor/cli.md` and `plan-verbs.md` stay the contract; `check_docs_sync.py` exits 0.
- No unshipped TUI, no `anchor ship` verb, no `.plans/` slug in public docs.
