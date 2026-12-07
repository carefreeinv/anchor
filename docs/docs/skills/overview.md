---
audience: basic
sidebar_position: 0
sidebar_label: Overview
---

# Skills

Day-to-day plan work is **`anchor work`**, **`anchor review`**, and
**`anchor draft "<desc>"`** when `anchor` is on PATH. Slash commands below are
the in-harness adapters (probe the CLI once this session; last-known-good wins;
runtime CLI failure files a `.plans/bugs/` plan and falls back in-session).
Same idea on Claude Code and Grok Build; install paths differ.

## Where each skill is best used

| Skill | Best used | Default project / focus | Scaffolded? |
|-------|-----------|---------------------------|-------------|
| [**`/anchor`**](/skills/anchor) | **In a project:** keep this tree current. **In Anchor:** scaffold/reconfigure **another** project (path required). | Project: CWD/git root. Anchor base: explicit path. | Scaffolded: yes (`claude`/`grok`). Anchor: base skill only. |
| [**`/draft`**](/skills/draft) | Any project with **`.plans/`** when you are **planning**, not implementing. | Current repo’s `.plans/drafts/` | Yes (dual-use base + scaffold) |
| [**`/work`**](/skills/work) | Any project with ready plans under **`.plans/bugs/`** or **`features/`** when you want interactive **execution**. | Current repo’s `.plans/` | Yes |
| [**`/review`**](/skills/review) | When plans sit in **`.plans/review-needed/`** and a human should sign off (AI critic + survey). The only route to `main`. See [How work reaches `dev`](/tooling/how-work-reaches-dev). | Current repo’s `.plans/review-needed/` | Yes |
| [**`/audit`**](/skills/audit) | Exhaustive **security audit** (code + deps) → prioritized bug plans. **Frontier/reasoner only** by default. | Current project root / `.plans/bugs/` | Yes |
| [**`/deploy`**](/skills/deploy) | When a project is ready to **ship** — runs the deploy tooling it already uses, or sets tooling up when it has none. | Current project root / its configured target | Yes |
| [**`/optimize`**](/skills/optimize) | Check a project against **standards for its type** (sharing metadata, discoverability, repo hygiene) → checkbox-picked improvement plans. | Current project root / `.plans/drafts/` | Yes |
| [**`/fleet-watch`**](/skills/fleet-watch) | Turn on **background** pullers for a project’s `.plans/` (often from Anchor CWD with a sibling name, or from the project itself). | CWD if it has `.plans/`, else named path / `../app` | Yes |
| [**`/install-anchor`**](/skills/install-anchor) | Anywhere `anchor` is missing or broken on **PATH** (first machine setup or new shell). | Locates Anchor checkout; not project-specific | Yes |
| [**`/local-models`**](/skills/local-models) | **Any host** (Anchor checkout or project) when choosing/installing a **lean local** executor for **this** machine. Re-run per clone — multi-machine safe. | This host; operator defaults from Anchor; machine-local wiring + portable project notes | Yes (dual-use base + scaffold) |

### Quick chooser

```mermaid
flowchart TD
  q["What do you need?"]
  q --> a["Update / install Anchor in this project"]
  q --> p["Write or promote a plan"]
  q --> e["Execute a ready plan now"]
  q --> r["Sign off review-needed work"]
  q --> u["Security audit → bug plans"]
  q --> d["Ship this project somewhere"]
  q --> o["Standards check → improvement plans"]
  q --> b["Always-on workers for .plans/"]
  q --> c["anchor command not on PATH"]
  q --> l["What local model fits this box?"]
  a --> sa["/anchor"]
  p --> sd["/draft"]
  e --> sw["/work"]
  r --> sr["/review"]
  u --> su["/audit"]
  d --> sp["/deploy"]
  o --> so["/optimize"]
  b --> sf["/fleet-watch"]
  c --> si["/install-anchor"]
  l --> sl["/local-models"]
```

## Related (not separate Skills pages)

| Command | Best used | Notes |
|---------|-----------|--------|
| **`/commit-prep`** | Before any commit outside `.plans/`, and before any merge commit (plans-only commits take the light path) | Scaffolded into every project. Prep only (tests, CHANGELOG, blog-if-warranted); does not commit. Project-agnostic — discovers this repo's CI, changelog, and blog conventions. See platform docs. |
| **`/config`** | From the **Anchor** checkout (or with Anchor checkout available) | Saves global platform/fleet/model-priority defaults via `config.sh`. |

## Packaging reminder

| Kind | Examples | Lives in |
|------|----------|----------|
| **Dual-use** (Anchor base **and** scaffolded into projects) | `/draft`, `/work`, `/review`, `/audit`, `/deploy`, `/optimize`, `/commit-prep`, `/fleet-watch`, `/install-anchor`, `/local-models` | Anchor `.grok/skills` / `.claude/commands` (and scaffolded copies) |
| **Scaffolded into projects** (source under `platforms/`) | project `/anchor` (CWD default) | `platforms/claude-code/…`, `platforms/grok-build/…` |
| **Anchor base only** (path-required `/anchor`) | Anchor `/anchor` | Anchor checkout base skills — not the project CWD-default variant |

CLI reference for scaffold/upgrade without an agent: [The `anchor` CLI](/tooling/cli).
