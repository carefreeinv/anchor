# Plan: `/work` dependency-vulnerability pre-flight (Critical/High → auto-file P1 plans)

- **Value:** high
- **Priority:** P1
- **Slug:** work-vuln-preflight
- **Preferred models:** mid, reasoner
- **Depends on:** none
- **Release:** security-hardening

## Refresh 2026-12-01
- **Scope: attended `/work` only.** `anchor work` is now the primary path and slash `/work`
  is the in-harness adapter. The pre-flight is an interactive-harness step that runs
  *before* any `anchor work` argv that claims a plan — the same placement and attended
  definition as the completed `harness-offer-change-map` step in `work.md` §3. Unattended
  `anchor watch` / `work_once.py` never run it (they need no human to read a filed plan
  summary). Mirror that step's wording rather than inventing a second "attended" rule.
- Insertion point is now `.claude/commands/work.md` §2 Parse arguments → before §3 Load
  the plan; the file has changed since this was drafted, so re-locate it before editing.
- Preferred models lowered: the scanners are deterministic and the filed plans use
  `/audit`'s fixed template, so no security judgment is required of the session.
  (`/audit` itself stays frontier/reasoner.)
- Neighbors checked: no other plan covers vulnerability checks; `/audit` and `/optimize`
  are completed and referenced, not duplicated.

## Progress
- [ ] Step 1: `scripts/dep_vuln_cache.py` — staleness/dedup bookkeeping
- [ ] Step 2: `.plans/.gitignore` (+ scaffold source) — ignore the cache file
- [ ] Step 3: `.claude/commands/work.md` — pre-flight step + flags (auto-file)
- [ ] Step 4: `.grok/skills/work/SKILL.md` — mirror
- [ ] Step 5: `.plans/README.md` — document the shipped behavior
- [ ] Step 6: `docs/docs/skills/work.md` — docs mirror
- [ ] Step 7: `/commit-prep` pass
- [ ] Done when holds

## Goal

Bare `/work` (no explicit target) runs a fast, **Critical/High-only**
dependency-vulnerability check before picking a plan. If it finds something
**new** (not already tracked under `.plans/**` and not already recorded in
the scan cache), it **automatically files** P1 bug plan(s)
(`sec-<kebab>.local.md` under `.plans/bugs/`), prints a short summary of
what it filed, then **continues** to its normal ready-lane pick so a
freshly-filed P1 fix is immediately eligible to be the next thing `/work`
executes (bugs already sort before features). Closes the gap where a
newly-vulnerable dependency could sit unnoticed until someone happens to
run `/audit`. **Not** a `/commit-prep` gate — prep stays tests / CHANGELOG /
blog; this tripwire lives on the execution entrypoint.

## Context read

- Operator pivot (this session): initial ask was to extend `/commit-prep`;
  clarified that `/work` pre-flight + auto-create is the right home. No
  separate commit-prep-security draft was written.
- `.plans/drafts/work-vuln-preflight.local.md` (prior revision) — same
  slug; previously **asked** (Write all / Pick subset / Skip) before
  filing. This revision flips filing to **auto-create** and drops the
  declined-findings ask memory in favor of plan-tree + fingerprint dedup
  only (re-file only when the finding is genuinely new).
- `.claude/commands/audit.md` / `.grok/skills/audit/SKILL.md` — exhaustive
  security-audit skill; this plan deliberately does **not** duplicate it:
  - Dependency / supply-chain audit ecosystem-marker → tool table
    (Node/`npm audit`, Python/`pip-audit`, Rust/`cargo audit`,
    Go/`govulncheck`) — **reuse by reference**.
  - Severity → Priority map (`Critical/High → P1`) — this plan's
    threshold is exactly that P1 row, nothing looser.
  - Emit bug plans + plan-body template — `sec-<kebab>.local.md`,
    `Preferred models: frontier, reasoner`, body shape **reused
    verbatim** so provenance is indistinguishable from `/audit`-filed
    plans.
  - **What this plan is NOT:** `/audit`'s frontier/reasoner refuse gate
    does not apply here — the pre-flight runs deterministic scanners and
    files from a fixed template; no security judgment required of the
    `/work` session. First-party code scanning, the 25-plan cap, and
    `--force-model` stay `/audit`-only.
- `.plans/completed/2026-07-22-audit-skill.local.md` — confirms
  `frontier, reasoner` Preferred models and P1 default for security work.
- `.claude/commands/work.md` / `.grok/skills/work/SKILL.md` — insertion
  point after argument parsing and before Load the plan, so a plan filed
  in this invocation is visible to *this same* priority pick.
- `.plans/README.md` — "Checker" / small-script precedent
  (`check_plans.py`, `plan_lease.py`, `plan_fit.py`).
- `.plans/.gitignore` + `anchor/scaffold/plans/.gitignore` — ignore
  advisory coordination state (same pattern as `.leases/`).
- Inventoried `.plans/**`: no open plan hooks vuln checks into
  `/commit-prep`. Neighbor is this draft only; `audit-skill` is
  completed. `Depends on: none`.

## Dependencies (detail)
- none — `audit-skill` (completed) is referenced for shared vocabulary
  only, not a blocking prerequisite.

## Constraints

- **Threshold: Critical/High only** — exactly `/audit`'s P1 severity row.
  Medium/Low stay `/audit`'s job.
- **Reuse `/audit`'s ecosystem/tool table and emit-plan template by
  reference** — cite section, do not re-paste a second copy that can
  drift.
- **Auto-file, do not ask.** On new Critical/High findings after dedup,
  write `sec-*.local.md` into `.plans/bugs/` immediately. Print paths +
  one-line titles. No Write-all / Skip confirm for v1.
- **Scoped to bare-pick invocations only.** Skip entirely when: `--list`,
  `--no-vuln-check`, or an explicit slug/path target.
- **`--vuln-check` forces a fresh scan**, bypassing the cache TTL (and
  still auto-files only findings that pass plan-tree + fingerprint dedup).
- **Throttled.** `scripts/dep_vuln_cache.py` tracks per-lockfile content
  hash, last-scan timestamp, and fingerprints of findings already
  **filed** (or already known at last scan). Re-scan when: no cache,
  cache older than TTL (default 24h), or any tracked lockfile hash
  changed.
- **Script does bookkeeping only** — never shells out to a scanner. The
  agent runs `npm audit` / `pip-audit` / etc. via the shell, same as
  `/audit`.
- **Dedup before file:** (1) grep package / advisory identity across all
  `.plans/**` lanes so already-filed or already-fixed work is not
  re-created; (2) skip fingerprints already recorded in the cache from a
  prior auto-file. A finding only reappears if the package@version (or
  advisory id) is new, or the operator deletes the plan and clears /
  expires the cache.
- **Never auto-claim or auto-execute** the filed plan as a side effect of
  filing. Continue to normal pick; fit logic (`Preferred models: frontier,
  reasoner`) already prevents an underqualified mid session from claiming
  the new sec plan without an explicit target / `--no-fit-check`.
- **Filing never blocks `/work`.** Scanner missing, empty findings, or
  write failure → note residual risk / error and continue to plan pick.
- **Out of scope for v1:** `/commit-prep` integration; headless
  `work_once.py` auto-scan (coherent follow-on — same auto-file posture,
  no human to ask); first-party code scanning (stays `/audit`).
- Docs describe only shipped behavior.

## Conventions

Small, focused, pure-function Python module (module-level constants + small
functions, no classes) in the style of `plan_lease.py` / `plan_fit.py`.
Doctrine edits in the house style of neighboring skill patches.
Python 3.10+.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | `scripts/dep_vuln_cache.py`: `cache_path`, `detect_lockfiles` (same markers as `/audit`), `lockfile_hashes`, `read_cache`/`needs_rescan` (no cache, TTL-stale, or hash change → True), `record_scan`, `record_filed`, `filter_already_filed` | `scripts/dep_vuln_cache.py` | `pytest tests/test_dep_vuln_cache.py`: fresh → needs_rescan True; within TTL + unchanged lockfiles → False; lockfile hash change → True; filed fingerprint filtered until TTL expiry / cache clear | reasoner |
| 2 | Ignore the cache file in `.plans/.gitignore` and `anchor/scaffold/plans/.gitignore` (same treatment as `.leases/`) | `.plans/.gitignore`, `anchor/scaffold/plans/.gitignore` | `git check-ignore -v` confirms; cache stays untracked after a scan | small |
| 3 | Insert pre-flight between Parse arguments and Load the plan (renumber later steps): consult `needs_rescan`; if stale, run `/audit`'s ecosystem tools, filter Critical/High, dedup against `.plans/**` + filed-cache; **auto-emit** `sec-<kebab>.local.md` into `bugs/` using `/audit`'s emit template (Priority P1, `Preferred models: frontier, reasoner`); print summary; `record_scan` / `record_filed`; always continue to pick. Usage: `--no-vuln-check` / `--vuln-check`. Skip under `--list`, `--no-vuln-check`, or explicit target | `.claude/commands/work.md` | Step sits between 2 and Load; flags listed; skip conditions stated; emit matches `/audit`; **no confirm prompt** in the step text | reasoner |
| 4 | Mirror step 3 in the Grok twin | `.grok/skills/work/SKILL.md` | Parity with step 3 | mid |
| 5 | Document shipped pre-flight in `.plans/README.md` (threshold, throttle, auto-file + dedup, reuse-not-duplicate vs `/audit`) | `.plans/README.md` | Concise; cross-ref `/audit` severity map | small |
| 6 | Docs mirror for shipped behavior only | `docs/docs/skills/work.md` | Doc build exits 0; no roadmap language | small |
| 7 | Tests + `/commit-prep` pass | `tests/test_dep_vuln_cache.py`, repo-wide | `pytest tests/ -q` green; `/commit-prep` green | mid |

## Risks

- **False sense of security** (Medium/Low never via `/work`) → intentional;
  docs state `/audit` remains the full sweep
- **Plan spam** (noisy scanners → many auto-filed P1s) → Critical/High-only
  + dedup against `.plans/**` and filed fingerprints; missing tools → note
  and continue, never invent CVEs
- **Duplicate audit engine drift** → cite `/audit` by reference; verify
  step checks no pasted second table
- **Performance on every bare `/work`** → cache/TTL + lockfile-hash
  throttle (step 1 tests)
- **Underqualified session claims the new sec plan** → existing Preferred
  models fit gate; filing does not imply claim
- **Auto-file surprises operators who preferred ask-first** → documented
  behavior; `--no-vuln-check` escape hatch; plans stay `.local.md` /
  private by default like `/audit` emits

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed (e.g. extend to `work_once.py`, or
  reintroduce an opt-in ask mode) → human — see Open questions
- Step looks overqualified for its assigned tier → downgrade

## Done when

- `scripts/dep_vuln_cache.py` exists with the Step 1 API, covered by
  `tests/test_dep_vuln_cache.py` (TTL, hash-change, filed-filter)
- Cache path gitignored in repo + scaffold `.plans/.gitignore`
- Claude and Grok `/work` skills run the pre-flight on bare-pick only,
  Critical/High only, **auto-file** without a confirm prompt, reuse
  `/audit` tools + emit template by reference, dedup against `.plans/**`
  and filed cache, always continue to normal pick
- `.plans/README.md` and `docs/docs/skills/work.md` describe shipped
  behavior only
- `pytest tests/ -q` green; `/commit-prep` green

## Open questions (for promote / first execute)

1. **Headless/fleet (`work_once.py`).** Out of scope for v1 — follow-on
   should keep auto-file (no human present) and still never auto-claim.
2. **TTL default (24h).** Judgment call; make configurable later only if
   an operator asks (env or `.anchor/conventions.md`).
3. **Opt-in ask mode.** Prior draft asked before filing. If operators
   want that back, prefer a flag (e.g. `--vuln-ask`) rather than changing
   the default again — default stays auto-file per this revision.
4. **Provenance marker** beyond shared `sec-` prefix — deferred; identical
   template to `/audit` is enough for v1.
