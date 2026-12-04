---
audience: advanced
sidebar_position: 7
sidebar_label: Docs audience modes
---

# Docs audience modes (Basic / Advanced)

This site carries **one corpus** (`docs/docs/`) projected into **two sidebars** — Basic for installing and using Anchor on a project, Advanced for changing Anchor's own doctrine, tooling, routing, and hardware tiers. There is no duplicated tree and no second docs instance.

## How it works

- Every page declares `audience: basic | advanced | both` in its frontmatter. `both` pages appear in each sidebar; `basic`-only pages (Skills, Platforms) appear in the Basic sidebar; `advanced`-only pages (Tooling) in the Advanced sidebar.
- `sidebars.js` builds the `basic` and `advanced` sidebars from those values at build time — add a page, tag it, done.
- The navbar switcher sets the mode: persisted in `localStorage` (`anchor:audience`), overridable per link with `?mode=basic|advanced`, default **Basic** for new visitors.
- `<Advanced>…</Advanced>` in MDX collapses its children behind an "Advanced detail" affordance in Basic mode and shows them in Advanced mode. With JavaScript disabled the content is always visible — it is presentation, never an access control.

## Honest limits

Docusaurus sidebars are static per document: the switcher **cannot** swap the sidebar of the page you are already on without navigating — the menu reflects the new mode on the next page, while in-page `<Advanced>` blocks react immediately. A Basic-mode reader who follows a link to an Advanced-only page still **sees the page** (never a 404), with the Advanced sidebar shown.

## The rule that keeps tiers from becoming two sources of truth

> How-to pages carry tasks and links. Reference pages carry contracts. A contract is written exactly once.

A Basic page walks the steps and **links** to the reference; it never restates a flag table, option list, or band table. Duplicated *framing* between tiers is healthy; duplicated *facts* are the failure mode.
