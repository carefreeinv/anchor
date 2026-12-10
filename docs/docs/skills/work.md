---
sidebar_position: 3
sidebar_label: /work · execute plans
---

# `/work`

**Best used:** interactive **execution** of ready plans under `.plans/bugs/` or
`.plans/features/` in the current project. See [Skills overview](/skills/overview).

Execute the next (or named) ready plan from **`.plans/`**. Same contract on every platform — only install paths and “no shell” adaptations differ.

**Prefer the CLI for the plan loop** when `anchor` is on PATH (or `./bin/anchor`): **`anchor work`** (pick+execute; `--no-run` claims only), **`anchor review`**, **`anchor draft "<desc>"`**. Also `anchor work --list|--finish|--return`, `anchor models list|nick`, `anchor fleet-watch`, `anchor plans`. Probe **once** this session (`anchor work --help` or `--list --json`); last-known-good CLI wins over re-implementation in later turns. Unattended `python scripts/work_once.py --once --ensure-worktree --endpoint …` is the fallback when `anchor` is missing. A **runtime CLI failure** (crash, empty `--run`, hang) files `.plans/bugs/<slug>.local.md` and falls back immediately to `work_once.py` then in-session execution — it does not wait for the operator. Idle/usage (empty queue, missing slug) does not file. Slash **`/work`** stays the operator-facing skill for in-session implementation; do not re-implement lane moves in chat when the CLI can do them. Missing `anchor` → `python scripts/…`, then mention [`/install-anchor`](/skills/install-anchor). Full verb contract: [Plan workflow verbs](/tooling/plan-verbs).

| Intent | argv |
|--------|------|
| List ready | `anchor work --list --json` |
| Pick + execute | `anchor work` (default `--run`; interactive **and** headless) |
| Named execute | `anchor work <slug>` |
| Claim only | `anchor work --no-run` (`anchor work --no-run <slug>` when named) |
| Finish / return | `anchor work --finish|--return &lt;slug&gt; --agent-id &lt;id&gt;` |

To **create** a plan first, use [**`/draft`**](/skills/draft) (writes under `.plans/drafts/`; optional `--local`).

Plans are git-tracked markdown under the **`.plans/`** dotdir. Do not gitignore the whole tree (scaffold ignores only `*.local.md`). Many UIs hide dotfolders — use the explicit path.

**Path is authoritative.** Lane and lifecycle come only from the directory a plan file sits in. Do not put `Lane:` or `Status:` inside plan markdown; ignore them if present.

## Usage

| Invocation | Behavior |
|------------|----------|
| `/work` | Pick highest-priority **model-fit** ready plan and execute it (never scans `in-progress/`) |
| `/work --list` | List ready plans (Preferred models + fit); **do not** implement |
| `/work --no-fit-check` | Same priority as bare `/work`, skip model-fit filtering (still **one** plan) |
| `/work --no-fit-check <slug>` | Execute that plan even if Preferred models say otherwise |
| `/work <slug>` | Match `slug.md` or `slug.local.md` under ready lanes |
| `/work .plans/features/foo.md` | Execute that path if it is a ready-lane file |
| `/work in-progress/<slug>.md` | Explicit named resume of **your own** in-progress work (leased or your just-expired lease) |
| `/work --batch [N]` | **Opt-in**: select and prepare up to `N` (default 10) non-conflicting ready plans for *separate* parallel sessions — never runs them |

## Lanes

| Path | Meaning | Execute? |
|------|---------|----------|
| `.plans/bugs/` | ready bug work | **yes** (highest priority) → then move to `in-progress/` |
| `.plans/features/` | ready feature work | **yes** (after bugs) → then move to `in-progress/` |
| `.plans/in-progress/` | claimed / being worked | **only if you moved it there** — others **ignore** |
| `.plans/ambiguous/` | half-baked / needs clarification | **no** (agent may park here) |
| `.plans/blocked/` | cannot proceed | **no** (agent may park here) |
| `.plans/review-needed/` | agent believes `Done when` holds, awaiting human sign-off | **no** (human [**`/review`**](/skills/review): Approve merges feature→dev then → `completed/`; empty queue may Promote dev→main) |
| `.plans/drafts/` | not ready | **no** (edit only) |
| `.plans/completed/` | finished archive | **no** |

**Never** implement from `drafts/`, `completed/`, `ambiguous/`, `blocked/`, or `review-needed/`. **Ignore** every `in-progress/` plan you did not claim.

### Agent move rule (hard)

```mermaid
stateDiagram-v2
  [*] --> drafts: write plan
  drafts --> ready: human promote only
  ready --> in_progress: start work + lease
  in_progress --> review_needed: human-assisted Done when
  in_progress --> completed: operator merge answer + scoped gate
  in_progress --> completed: autonomous critic ACCEPT then PR
  review_needed --> completed: human /review Approve
  review_needed --> in_progress: human requested changes
  review_needed --> ready: Needs Work or release/return
  ready --> ambiguous: half-baked
  ready --> blocked: cannot fix now
  in_progress --> ambiguous: half-baked
  in_progress --> blocked: cannot fix now
  in_progress --> ready: release for others
  ambiguous --> ready: return when clarified
  blocked --> ready: return when unblocked
  completed --> [*]

  note right of ready
    bugs/ or features/
  end note
  note right of completed
    in-progress → completed after
    operator-authorized /work merge
    or autonomous critic ACCEPT + PR
  end note
```

Agents must **never** promote drafts except via [**`/draft --promote`**](/skills/draft), move work into `drafts/`, move `review-needed/` → `completed/` except under human-confirmed [**`/review` Approve**](/skills/review), self-certify `in-progress/` → `completed/` without either the operator's in-session merge answer and a passing scoped-merge gate **or** a fresh-context critic **ACCEPT** on an autonomous run immediately before opening a PR, open a PR or archive on critic **REVISE**, or touch another agent’s `in-progress/` plan. **Preserve basename** on every lane move (including `.local.md`); only a human may rename for privacy/tracking.

## Priority (bare `/work`)

Ready lanes only — bare `/work` never scans `in-progress/` (resume is an explicit named target you own).

1. All of `.plans/bugs/*.md` before any feature
2. Then `.plans/features/*.md` by header `Value: high | medium | low` (default medium)
3. Among ready plans, keep only **model-fit** plans — unless `--no-fit-check` or the user names a plan
5. **Skip plans with unmet `Depends on`** (dependency still open / not completed). Report blockers; do not start them.
6. Skip `drafts/`, `completed/`, `ambiguous/`, `blocked/`, `review-needed/`, foreign `in-progress/`, and `README.md`

## Model fit

Plan headers SHOULD include **Preferred models** (tiers `small | mid | reasoner | frontier` and/or concrete names). Bare `/work` skips plans that are a poor fit for the current model (overqualified or underqualified). Named slug/path or `--no-fit-check` overrides the skip; still state fit in one line when mismatched. See [model fitness](/model-fitness) and the [plan template](https://github.com/carefreeinv/anchor/blob/main/anchor/templates/plan.md).

**Know yourself:** model name + catalog tier — identity comes from the **harness/system-prompt** name (or an explicit `/model`/`--model` override), never a guess from training weights; e.g. if the harness says "You are Grok 4.6", you are **mid** and report Grok 4.6. Cost posture (reasoning effort / thinking toggle) and cheaper capacity on this host round out the check.

**Cheaper capacity probe:** before hard-skipping overqualified work or burning a high-cost session on `small`/`mid` Preferred, check `scripts/endpoints.yaml` (and product-local / conventions models) for a lesser **reachable** executor. Registry map: `swarm`→`small`, `executor`|`executor-heavy`|`detached`→`mid`. If one fits, leave the plan unclaimed and print a dispatch line (`anchor work --list` then `work_once.py --once --ensure-worktree --endpoint …`). If none are up, you are the available executor — do not permanent-refuse mid work.

**Same-model effort right-size:** when no cheaper worker exists, emit a pasteable command for the plan’s Preferred tier (`small`/`mid` → low/medium effort; `reasoner`+ → high). Examples: Grok Build **`/effort low`** or CLI **`--effort low`**; Nemotron/Qwen3 thinking off for bulk execute. **Grok family:** a reported dial sets **effective** Preferred tier (`low`→mid, `medium`/`high`→reasoner, `xhigh`→frontier on 4.6; 4.5 `xhigh` coerces to reasoner; unknown → mid). Mid-only Preferred needs **`low` or omitted** effort — **`medium` already promotes to reasoner**. Grok @ high is **overqualified for mid-only**; Grok @ xhigh is overqualified for mid **and** reasoner. **Non-Grok:** high effort stays a cost dial — good-fit mid plans stay eligible. True overqualified + no cheaper worker → suggest `/work --no-fit-check` and the effort command; underqualified still skips.

**Let the script decide fit:** `python scripts/plan_fit.py --tier <yours> [--effort <current>]` prints one `take:`/`skip:` line per ready plan with the reason, plus an effort note when the dial is wrong for that plan's tier (`--endpoint` for fleet workers, `--json` for tooling). Read-only — claim with `plan_select.py --next --claim`. Its verdicts are the fit rules; a session that disagrees with it is wrong. See [scripts](/tooling/scripts).

**Refusals are terse.** A poor-fit skip is a one-line verdict (`skip: features/<slug> — underqualified (Preferred: reasoner; you: Sonnet 5/mid)`) plus at most two `→` lines — the dispatch command or model to escalate to, and `/work --no-fit-check <slug>`. The capacity probe shows up only as the target in that `→` line; narrating what was checked and what was unreachable is noise. No restated Goal, no re-derived fit rules, and no `## Result` footer on a turn that did no work.

**Do not under-rate yourself:** only the **tiers** a plan lists set the floor. Stronger product *names* alongside a tier you match are extra good-fit hits, not a raised bar; a names-only list you miss — or no **Preferred models** line at all — is **unknown** fit, which is eligible after a one-line fit note. Difficulty found *after* claiming is a per-step **Route to** / escalation-trigger decision, not grounds to refuse the claim. An unnecessary skip stalls the backlog exactly the way a wasteful frontier pickup burns credits.

**Specialty axis (dual-axis fit):** after power/tier fit is OK, judge whether you are the right *kind* of model (profiles in [model fitness](/model-fitness): `coding-agent`, `terminal-agent`, `critic`, `planner`, `general-chat`, `multimodal`, `swarm-local`). Material specialty mismatch → entire first line `SUGGEST-REROUTE: <target or profile> — <reason>` and stop unless the operator insists (same insist contract as escalate). Example: swarm-local / general-chat leaving multi-file software for `coding-agent`. Good fit on **both** power and specialty → silence. Preferred models may list profile tags next to tiers; mechanical `plan_fit` / pickers still use tiers + names only — profile tags guide self-assessment. Optional `plan_fit.py --profile` adds a soft JSON `specialty_hint` and does not change eligibility.

**Depends on:** comma-separated other plan slugs (or `none`). A dependency is **met** when that slug is under `completed/` (or git history shows it was under `completed/`) and is **not** still open in another lane. Coordinators/planners should inventory existing plans when drafting and fill this field. Executors must not start work with unmet dependencies.

**Assignee (human-owned plans):** an optional `- **Assignee:**` header names who owns *completion*, separate from **Preferred models** (which model *executes*). It defaults to **ai** — absent, `ai`, `agent`, or `unassigned` means any agent may claim it. A person's name, username, email, or `human` means a person completes it: `/work`, `plan_fit.py`, `work_once.py`, and the coordinator MCP all **auto-skip** claiming it, whatever its fit. Agents may still read it and edit its body (status/comments) and commit that — only claiming/completing it (`in-progress/` / `review-needed/` / `completed/`) is reserved. `work_once.py --allow-assigned` forces a named claim when an operator wants an agent to take it anyway.

## Change map offer

A plan may end with a [`## Change map`](/tooling/scripts) block naming the files and symbols to change. The CLI uses it when present and works a plan without it as usual. When you are in a Claude Code or Grok Build session, `/work` first offers to add a missing block, once, before working the plan. It edits the plan only on a clear yes, lists the files and symbols it has read and the new files the steps create, and checks the block with `plan_changes.py` (in a project scaffolded without fleet tooling it says the block was not checked). If the block cannot be made to pass, it leaves it out and works the plan. Unattended runs, `--list` and `--batch` never ask.

## Before a run

For a named plan (`/work <slug>`), the session says `anchor work <slug>` and runs it. For a bare `/work` it takes the plan from the CLI, never from its own pick: `anchor work --next --json` reports `result.next`: the plan a bare `anchor work` with the same flags would claim, chosen by the same executor probe and picker as the claim. With no `--tier`, fit is judged at the tier of the best executor the machine can reach. Before it runs anything, the session says in one line which plan that is and the exact command (`next.command`, for example `anchor work fix-login`; it repeats the flags that change the claim or its holder, such as `--agent-id`, `--registry` and `--root`), then runs that command. When nothing fits, `next.slug` is `null` and the session stops. When no model can run the plan, `next.cannot_delegate` says why and `next.command` is the `--no-run` claim.

**Stale-plan check.** Before claiming, an interactive session checks for three signs, and only these:

- the plan's `feature/<slug>` branch is already on `dev`: it has commits of its own and none outside `dev` (a branch that never got a commit does not count, even after a fast-forward to `dev`);
- its change map names a file or symbol that no longer exists;
- a path in its Steps `Touches` column is gone and no step creates it.

With no sign it runs the plan without comment. With one, it names the sign and asks once whether to work the plan anyway, park it in `ambiguous/` with that note, or leave it where it is. It never moves the plan to `completed/` and never edits its Goal or Steps.

## Lifecycle

```mermaid
flowchart LR
  write["Write<br/>drafts/"]
  promote["Promote<br/>human only"]
  claim["Claim<br/>in-progress/ + lease"]
  exec["Execute<br/>/work steps"]
  park["Park<br/>ambiguous/ or blocked/"]
  release["Release<br/>back to bugs|features"]
  review["Finish human-assisted<br/>review-needed/"]
  finish["Archive<br/>completed/ (/review Approve)"]
  mergeDone["Archive<br/>completed/ (operator merge answer)"]
  autoPr["Archive on branch<br/>+ open PR (critic ACCEPT)"]

  write --> promote
  promote --> claim
  claim --> exec
  exec --> review
  exec --> mergeDone
  exec --> autoPr
  exec --> park
  exec --> release
  review --> finish
  review -.->|"Needs Work / changes"| claim
  park -.->|"when unblocked"| claim
  release -.->|"another agent"| claim
```

Mid-session stop: leave the file in **`in-progress/`** with a short `## Progress` note. Other agents must ignore it. Half-baked → `ambiguous/`; stuck → `blocked/` or return to ready.

**Two finish workflows.** *Human-assisted:* Done when holds **and** real plan-related work is evidenced (non-`.plans` commit intersecting Touches; empty claims stay in `in-progress/`) → `review-needed/`; the human runs [**`/review`**](/skills/review) (AI critic + survey) to **Approve** (merges `feature/<slug>` → `dev`, then → `completed/`), Needs Work → `bugs|features/`, or Skip — or answers the culmination question **merge to `dev` now** and the scoped gate passes. Human-assisted sessions never auto-open a PR. *Autonomous / cloud:* critic loop until **ACCEPT**, then `in-progress/` → `completed/` **on `feature/<slug>`**, push, open a PR targeting integration. REVISE never archives and never opens a PR. Autonomous runs never merge.

**`## Progress` checklist (optional, template-recommended):** a `- [ ] Step N: <label>` bullet per Steps-table row plus a trailing `- [ ] Done when holds` bullet, populated by `/draft` after Steps/Done when exist. `/work` checks off a Step bullet once its Verify by passes and `Done when holds` at finish; "resume from the first incomplete step" means the first unchecked bullet. Advisory only, never enforced — most valuable for a human-assigned plan spanning multiple sessions.

## Batch dispatch (`--batch [N]`)

An explicit opt-in that prepares work for **parallel execution**. It hands off
to `scripts/batch_dispatch.py`, which selects up to `N` ready plans (default
10) whose declared `## Likely touch points` don't overlap, then claims each and
creates a dedicated worktree for it — so up to `N` *separate* executor sessions
can run them with a low a-priori chance of merge conflicts or shared-file races.

**It never spawns, launches, or runs an agent.** Anchor doesn't run its own
agents. The output is a list of prepared plans — path, worktree, feature
branch, agent-id — that an operator or an orchestrating session hands to
separate sessions. Without `--claim` it only previews.

A plan that declares no touch points is excluded from the batch rather than
guessed at; it still runs fine through ordinary serial `/work`. Lane priority,
`Depends on`, assignee and model-fit rules are unchanged — batching adds the
conflict filter on top of the normal picker.

```bash
python scripts/batch_dispatch.py --root . --max 10 --tier mid          # preview
python scripts/batch_dispatch.py --root . --max 5 --claim --agent-prefix batch
```

Flags: `--root --max --tier --model --effort --no-fit-check --claim
--agent-prefix --json`.

This is orthogonal to review. `/review` batches by default (`--no-batch` opts out) for
chaining sign-off cycles; neither changes the other's doctrine.

## Install (platform wiring)

The behavior above is identical everywhere. Only how the agent loads the skill differs:

| Platform | Install |
|----------|---------|
| **Claude Code** | Scaffold installs `.claude/commands/work.md` |
| **Grok Build** | Scaffold installs `.grok/skills/work/SKILL.md` |
| **Generic Chat** | No command file — follow the no-shell adaptation below (and in `CHAT.md`) |
| **Local / NIM** | Same contract when the harness has shell; headless: `work_once.py` / `orchestrate.py --plan-file` |

Scaffold always creates the empty `.plans/` tree + README. Process contract also lives in `.plans/README.md` once scaffolded.

### Chat / no shell

When the user types `/work` without tool access: ask them to `ls .plans/bugs .plans/features .plans/in-progress` and paste output; pick by the same priority and model-fit rules; dictate `git mv` into `in-progress/` when starting. **Human-assisted** finish: dictate `git mv` into **`review-needed/`** when Done when holds **and** real plan-related work is evidenced. After a green prep and feature-branch commit you may ask the culmination question; on **merge to `dev` now**, dictate the scoped-merge check and merge (see [How work reaches `dev`](/tooling/how-work-reaches-dev) and `platforms/chat/CHAT.md`) and only then dictate `in-progress/` → `completed/` with a `## Handoff` note. Never dictate `gh pr create` in a human-assisted session. **Autonomous** finish: dictate a critic loop until ACCEPT, then `in-progress/` → `completed/` on the feature branch, push, and `gh pr create --base dev` — never on REVISE, never a merge. Never dictate a promote move, a merge to `main`/`master`, or a `review-needed/` → `completed/` move (use [**`/review`**](/skills/review)). Never work a foreign in-progress path.

### Headless / fleet

Interactive `/work` stays one-plan-per-invocation (not a daemon). For always-on or multi-tier workers that **pull** work, see the full guide: **[Multi-agent fleet workers](/tooling/fleet-workers)** (cron/systemd, capability tiers, leases, git isolation).

**Cross-machine claims:** with a git remote, a claim is first published to the orphan `leases` branch, so a plan already leased on another machine is refused *before* it leaves `bugs/`|`features/`, and bare `plan_select.py --next` skips it. An expired shared lease on a ready plan is reclaimable; an expired lease on `in-progress/` still needs `--recover`. Offline, the local lease is used with a warning (`ANCHOR_LEASE_STRICT=1` refuses). Private `*.local.md` plans are not published by default. See [fleet workers](/tooling/fleet-workers).

```bash
python scripts/work_once.py --list --tier mid --agent-id worker-1
python scripts/work_once.py --once --no-run --tier mid --agent-id worker-1   # claim only → in-progress/
python scripts/work_once.py --once --ensure-worktree --endpoint h100-executor
```

Shared rules with `/work`: ready lanes only (never bare-pick in-progress), bugs before features, Value order, Preferred models fit, refuse `drafts/`/`completed/`, never promote, **ignore foreign in-progress** (owned via a required lease; no silent reclaim). Selection logic: `scripts/plan_select.py` + `plan_lease.py`. Small models: `plan_select.py --next [--claim]`.

### Git branches + commits + worktrees

When the project uses Git and work needs a branch:

1. **Parallel agents:** do **not** share one checkout. Prefer a **worktree per agent**:
   ```bash
   python scripts/worktree_for_agent.py ensure --project . --agent-id <id> --slug <plan-slug>
   # or: work_once.py … --ensure-worktree
   ```
   Edit only under the printed `WORKTREE=` path.
2. Integration branch: **`dev`**, else **`develop`**. **If neither exists, create `dev` from `main` (else `master`)** (the ensure helper does this).
3. Feature branch `feature/<slug>` inside that worktree. `/work` may land it on
   **integration only**, and only through the culmination question below; it
   **never** merges to `main`/`master` and never merges unasked (human
   [**`/review` Approve**](/skills/review) also merges feature → dev; empty-queue
   **Promote** merges dev → main).
4. When plan work is complete: run **`/commit-prep`** (prep only). If gates are
   **green**, stage + commit on the feature branch; optional push of that branch
   only. Record the commit SHA — the merge gate checks it.

### The culmination question

After a green prep and a successful feature-branch commit, an **interactive** `/work`
asks once what should happen to the finished plan:

| Answer | Outcome |
|---|---|
| **Review it now** (default) | Plan → `review-needed/`; run [`/review`](/skills/review) |
| **Merge to `dev` now** | Scoped-merge gate runs; on pass the branch lands on `dev` and the plan goes to `completed/` with a `## Handoff` note recording the skipped review |
| **Hold for testing** | Plan → `review-needed/` with a `## Handoff` hold note; branch and worktree left intact |

The merge answer trades the AI critic for a narrower mandate — the operator watched
the work happen — so a mechanical gate proves nothing else rode along:
**provenance** (branch HEAD is the commit this run made), **clean tree**, **file
scope** (every path named in range history `base..head`, not only the net
two-dot diff), **mergeable**
(fast-forward preferred), **target is integration only**, and the **human answer**
itself. Any failure falls back to `/review` and says which check refused.

```bash
python scripts/merge_feature.py --root <worktree> --slug <slug> \
  --touched touched.txt --expect-head <sha> --dry-run
# 0 would merge · 3 scope violation · 4 precondition · 5 conflict · 2 git error
```

Unattended runs — `work_once.py`, fleet workers, the coordinator MCP — never ask
and never merge. They run the autonomous critic loop (work → review → review →
PR) and open a PR only after critic **ACCEPT**. `main` is reached only through
`/review`'s promotion survey.

See [Fleet workers — isolation](/tooling/fleet-workers#4-isolation-git-multi-writer).

## Related

- [Multi-agent fleet workers](/tooling/fleet-workers) — architecture for multi-tier pull
- [`/fleet-watch`](/skills/fleet-watch) — install durable timers for a project
- [MCP servers](/tooling/mcp-servers) — **project-orchestrator** exposes list/claim/complete for a bound project without shell
- [Doctrine — tracked plans](/doctrine)
- [Playbook — orchestrator pattern](/playbook)
- [Platforms](/platforms/claude-code) — install and model-specific notes
- Source skill: `.grok/skills/work/SKILL.md` / `.claude/commands/work.md` in the [Anchor repo](https://github.com/carefreeinv/anchor)
