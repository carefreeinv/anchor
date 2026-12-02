# Plan: Opt-in auto-run `/review` after `/work`

- **Value:** medium
- **Priority:** P2
- **Slug:** auto-review-after-work
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Release:** review-automation

## Refresh 2026-12-01
- The auto-chained review must honor `review-default-one-critic-parallel-passes`' `--critic-passes` (one critic by default). Related: `review-auto-needs-work-on-revise` (features/) for the REVISE verdict path.

## Progress

- [ ] Step 1: Doctrine — opt-in handoff, critic-min-tier, self-review floor
- [ ] Step 2: Resolver script + precedence + critic/self-review tests
- [ ] Step 3: Machine defaults via config.sh / /config
- [ ] Step 4: Per-project conventions + CLI setters
- [ ] Step 5: /work records executor, applies policy, chains /review
- [ ] Step 6: /review enforces critic min + self-review floor
- [ ] Step 7: Per-run overrides and platform mirrors
- [ ] Step 8: Docs + CHANGELOG at commit-prep
- [ ] Done when holds

## Goal

Operators can turn on a **machine** and/or **project** setting so an interactive
`/work` that just finished a plan **skips the culmination question and immediately
runs `/review <slug>`** — without ever auto-merging, auto-approving, or changing
unattended/fleet finish behavior — and **every AI critic** (auto-chain or
standalone `/review`, plan or promotion) must be at least a **reasoner**, with a
second setting that can further forbid non-reasoner and/or non-frontier models
from criticizing **work they executed**.

## Context read

- `.grok/skills/work/SKILL.md` §6 — culmination question (Review now / Merge to
  `dev` now / Hold); **“Never infer the answer — not from an earlier yes, a
  flag, or a config default. No answer → answer 1.”** Answer 1 already moves
  the plan to `review-needed/` and hands off to `/review <slug>`
- `.grok/skills/review/SKILL.md` — one plan per invocation; AI critic is a
  **fresh-context** subagent (same product/model unless dispatched elsewhere);
  advisory only; survey is authoritative; never auto-Approve; **no critic-tier
  gate today**
- `anchor/model-fitness.md` — fit tiers `small|mid|reasoner|frontier`; Grok
  reported effort sets **effective** tier; specialty profile `critic` is
  lateral routing, not a power floor
- `.plans/completed/2026-08-04-work-handoff-and-scoped-merge.local.md` —
  shipped the question; this plan **amends only the review-now path** so an
  explicit opt-in may skip asking. Merge/hold stay human-answered
- `docs/docs/tooling/how-work-reaches-dev.md` — gate item 6: human answer
  required for **merge**; “never a flag, never a config default”
- `config.sh` — machine defaults at `~/.config/anchor/defaults` (`$ANCHOR_CONFIG_DIR`);
  currently keys `PLATFORMS`, `FLEET`, `LANGUAGE`, `MODEL_PRIORITY`, `ORCHESTRATOR`;
  a write **replaces the whole file**
- `scripts/anchor.py` `set_project_orchestrator()` — established per-project
  write into `.anchor/conventions.md` (git-tracked, shared with the team)
- `.claude/commands/config.md` / `.grok/skills/config/SKILL.md` — `/config`
  drives `./config.sh` from the Anchor checkout (base-only, not scaffolded)
- `scripts/work_once.py` / fleet workers — unattended; never ask; always finish
  to `review-needed/`; **out of scope for auto-chaining `/review`** (review
  still needs a human survey)
- Inventory 2026-08-15: no open plan owns work→review auto-chain, critic min
  tier, or self-review floor. Soft overlap only: `no-empty-work-to-review-needed`
  (draft); `review-verdict-labels` (critic template); completed `review-skill` /
  `work-handoff-and-scoped-merge`

## Depends on (detail)

- none — `work-handoff-and-scoped-merge` already shipped. Do not wait on
  `no-empty-work-to-review-needed`; if that gate exists at execute time, call it
  before chaining `/review`.

## Constraints

### What auto-review is (and is not)

| Auto-review **does** | Auto-review **does not** |
|----------------------|--------------------------|
| Skip the culmination **question** after a green interactive `/work` finish | Auto-Approve, auto-merge, or skip `/review`'s survey |
| Take culmination **answer 1** (plan → `review-needed/`, run `/review <slug>` in-session) **only if** a legal critic exists for this session | Make merge-to-`dev` or hold a config default — those stay in-session answers only |
| Apply only when `/work` would have asked the question (green `/commit-prep`, feature-branch commit succeeded, **interactive** session, project uses Git) | Apply to `work_once.py`, fleet-watch, coordinator MCP, or any unattended path |
| Leave `/review` hard rules intact (one plan, fresh-context critic, human survey) | Chain a second plan's `/work` or a promotion (`dev`→`main`) review |

Unset auto-review everywhere → **today's ask behavior** (no answer → review).
The **critic-min-tier rule is not opt-in** — it applies to every AI critic pass
even when auto-review is unset.

### Three settings, two scopes each

| Setting | Machine (`~/.config/anchor/defaults`) | Project (`.anchor/conventions.md`) |
|---------|--------------------------------------|-------------------------------------|
| Auto-chain `/review` after `/work` | `AUTO_REVIEW_AFTER_WORK=on\|off` | `**Auto-review after /work:** on \| off` |
| **Every** AI critic’s power floor | `CRITIC_MIN_TIER=reasoner\|frontier\|any` | `**Critic min tier:** reasoner \| frontier \| any` |
| Extra floor on **own** execution | `SELF_REVIEW_FLOOR=reasoner\|frontier\|any\|never` | `**Self-review floor:** reasoner \| frontier \| any \| never` |

Auto-review values are **three-state**: `on` | `off` | **unset**. Do not invent
a `WORK_HANDOFF=merge` value — merge must stay impossible to default.

### Rule A — every critic is a reasoner (required)

This is a **product rule**, not a nice-to-have on the auto-chain path.

- The AI critic (the fresh-context subagent that writes `templates/review.md`
  and the ACCEPT / REVISE / ESCALATE verdict) must have **effective tier ≥
  `reasoner`**. Mid and small **must not** sole-author that verdict — not on
  their own work, not on someone else’s, not on a promotion (`dev`→`main`)
  review.
- A fresh-context spawn of the **same mid model** does not satisfy the rule.
- The **parent** `/review` session may stay mid: it packs evidence, launches
  (if any), presents the package, and runs the **human survey**. Only the
  critic role is gated.
- Unset `CRITIC_MIN_TIER` → **`reasoner`**. Teams may raise it to `frontier`.
  `any` is an **explicit opt-out** of this rule (document as such); do not
  treat missing config as `any`.
- `--skip-ai` skips the critic; it does not let a mid model write the verdict.
- `--review` / “Review it now” cannot lower this floor.

Effective tier uses the same map as `/work` fit (Grok reported effort:
4.6 @ `high` → reasoner, `@ xhigh` → frontier; unknown effort → mid).

### Rule B — self-review floor (additional)

Stacked **on top of** Rule A when the critic would be the **same model
identity** that executed the plan.

| Floor | Who may be the AI critic on work **they executed** |
|-------|-----------------------------------------------------|
| `reasoner` (**default when unset**) | Effective tier `reasoner` or `frontier` **and** they still clear Rule A |
| `frontier` | Effective tier `frontier` only |
| `any` | No extra self-review gate (Rule A still applies) |
| `never` | Nobody — even frontier must use a **different** model or `--skip-ai` |

`any` on the self-review knob does **not** authorize a mid critic. Rule A
still blocks mid. The only way a mid model writes a verdict is
`CRITIC_MIN_TIER=any` **and** (if it is the author) `SELF_REVIEW_FLOOR=any`.

Both knobs are required. Do not collapse them: Rule A is “who may critic at
all”; Rule B is “who may critic **their own** commit.”

### What “own work” means

Self-review is **author = this session’s model**, not “any mid reviewing any
mid.” A Sonnet critic of a Grok-4.5 commit is not self-review — but Sonnet
still needs Rule A (reasoner+) unless `CRITIC_MIN_TIER=any`.

`/work` **must record the executor** on the plan when it finishes (any handoff,
including unattended → `review-needed/`):

```markdown
## Handoff
handed to /review 2026-08-15
executor: grok-4.6 @ low → mid
```

“Own work” if **either**:

1. This is the same interactive `/work` session immediately chaining `/review`, or
2. The current session’s **model identity** matches the recorded `executor:`
   (product/name; ignore effort for identity, use **effective tier** for floors)

No `executor:` line (old plans) → not treated as self-review; Rule A still
applies. Do not invent identity from git author.

### When a critic is illegal

Apply **both** checks, in order: Rule A (critic min) then Rule B (self-review
if author matches). Illegal if either fails.

1. If a **reachable fleet/registry endpoint** maps to a tier that **clears
   both** checks and is **not** the blocked identity, `/review` must spawn
   the critic there. Parent stays on the current model for survey only.
   Record `critic: <endpoint> → <tier>` in the session footer.
2. Else **do not** run the critic as this model.
   - **Auto-chain:** still move the plan to `review-needed/`; **do not** start
     `/review` in this session. Print one line, e.g.
     `critic blocked (you: mid; critic-min: reasoner) → /review <slug> with a reasoner critic`
     or `self-review blocked (you: reasoner; floor: frontier)`. Culmination
     question is still skipped when auto-review is `on`.
   - **Standalone `/review`:** refuse the AI pass the same way; offer
     `--skip-ai` (survey only) or “open / dispatch this on \<tier\>”. Do not
     silently proceed as critic.
3. Flags cannot override Rule A or Rule B.

### Precedence (highest first)

**Auto-review on/off:**

1. This `/work` invocation’s override flag (`--review` / `--ask` / `--hold` /
   `--merge-dev` — see Step 7)
2. Project explicit `on` or `off`
3. Machine explicit `on` or `off`
4. Unset → ask (current default)

**Critic min tier:**

1. Project explicit `reasoner` | `frontier` | `any`
2. Machine explicit same set
3. Unset → **`reasoner`** (the product rule)

**Self-review floor:**

1. Project explicit `reasoner` | `frontier` | `any` | `never`
2. Machine explicit same set
3. Unset → `reasoner`

Project `off` (auto-review) beats a machine `on`. Project `frontier` beats a
machine `reasoner` on either floor. Recommend **machine-level** for personal
taste; **project-level** when the team’s process should be the same for every
clone (especially a stricter critic min or self-review floor).

### Resolver is mechanical

Agents must not parse conventions/defaults by eye. Ship
`scripts/work_handoff_policy.py` (zero extra deps):

```bash
python scripts/work_handoff_policy.py --root <project> \
  --tier mid --model grok-4.6 --effort low \
  [--flag review|ask|hold|merge-dev] \
  [--executor-model grok-4.6] [--executor-tier mid]
```

Prints `ask` | `review` | `review-blocked` and `--json`:

```json
{
  "policy": "review-blocked",
  "source": "machine",
  "auto_review": "on",
  "critic_min": "reasoner",
  "critic_min_source": "default",
  "self_review_floor": "reasoner",
  "floor_source": "default",
  "session_tier": "mid",
  "self_review": "n/a",
  "reason": "session mid < critic-min reasoner"
}
```

`hold` / `merge-dev` flags print `ask` (the skill honors those as explicit
answers). Unknown values → non-zero. `/work` §6 and `/review` (before critic
spawn, including promotion mode) call this.

### `config.sh` must not clobber

Adding `--auto-review-after-work`, `--critic-min-tier`, and
`--self-review-floor` (and interactive prompts) must **merge** into an
existing `defaults` file. A flag-only rerun must not wipe `PLATFORMS` /
`MODEL_PRIORITY` / `ORCHESTRATOR`.

### Docs describe shipped behavior

When this ships, document the settings and the `/work` / `/review` contract —
not this plan file. Do not add a “coming soon” roadmap.

## Conventions

Python 3.10+: small argparse CLI + pure resolve function (project values,
machine values, optional flag, session/executor identity → policy + source).
Reuse existing tier/effort mapping if it is already importable from
`plan_select.py` / `plan_fit.py`; do not fork a second Grok-effort table.
Tests in the existing `tests/` pytest style. Skills stay Markdown doctrine
(Claude `.claude/commands/work.md` + `review.md` are scaffold sources
alongside the Grok skills). Config key writes follow `config.sh` `KEY=value`
and the bold-line conventions.md pattern used by Preferred orchestrator.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Amend doctrine: merge/hold never from config; **review-now may** when policy is `review`. Keep “no answer → review”. State **Rule A** (every AI critic ≥ reasoner; unset → reasoner; `any` is explicit opt-out) and **Rule B** (self-review floor). Same-model fresh spawn still counts as that model. Gate item 6 on `how-work-reaches-dev.md` stays **merge-only** | `anchor/ANCHOR.md`, `anchor/model-fitness.md` (critic role = reasoner+), `.grok/skills/work/SKILL.md`, `.claude/commands/work.md`, `.grok/skills/review/SKILL.md`, `.claude/commands/review.md`, `docs/docs/tooling/how-work-reaches-dev.md` | Grep: “never a config default” only on merge; review skill states critic-min **and** self-review; mid cannot be the verdict author unless `any` | mid |
| 2 | Add `scripts/work_handoff_policy.py`: parse all three settings; both floors; `--root`, `--tier/--model/--effort`, optional `--executor-*`, optional `--flag`; `--json`; refuse unknown values | `scripts/work_handoff_policy.py`, `tests/test_work_handoff_policy.py` | Pytest: unset auto→ask; mid session + default critic-min → `review-blocked` **even with no executor**; different-author mid still blocked by Rule A; project `CRITIC_MIN_TIER=any` + `SELF_REVIEW_FLOOR=any` allows mid self-review; project critic-min `frontier` blocks a reasoner critic; Grok @ high is reasoner and clears default Rule A; self-review `never` blocks frontier author | mid |
| 3 | Extend `config.sh` + `/config`: `--auto-review-after-work on\|off`, `--critic-min-tier reasoner\|frontier\|any`, `--self-review-floor reasoner\|frontier\|any\|never`, `--show` prints all three, interactive questions (auto-review default leave unset; both floors default leave unset → resolver `reasoner`). **Merge-write** existing defaults | `config.sh`, `.claude/commands/config.md`, `.grok/skills/config/SKILL.md` | Knob-only update keeps prior `PLATFORMS`; `--show` lists all three keys | mid |
| 4 | Per-project setters: `anchor --set-auto-review-after-work`, `--set-critic-min-tier`, `--set-self-review-floor` (plus clear/unset). Write/update the three bold lines in `.anchor/conventions.md`. Dual-read legacy `ANCHOR-CONVENTIONS.md` on read | `scripts/anchor.py`, `tests/test_anchor.py` | Setters write the lines; resolver `--root` reports `source=project`; clear removes the line | mid |
| 5 | `/work` §6: after green commit + interactive+git checks, **append `executor:`** to `## Handoff` (also on unattended finish). Run the resolver. `review` → move to `review-needed/`, immediately follow the review skill. `review-blocked` → same lane move + blocked one-liner; **do not** start `/review`. `ask` → current question. Unattended paths never chain `/review` but still write `executor:` | `.grok/skills/work/SKILL.md`, `.claude/commands/work.md` | Fleet/`work_once` never chain; mid + default critic-min never starts `/review` after `/work`; Handoff contains `executor:` | mid |
| 6 | `/review` AI-pass (plan **and** promotion): before spawning the critic, resolve Rule A then Rule B. Below floor → dispatch a legal **different** endpoint if reachable, else refuse the AI pass. Continue to survey only if `--skip-ai` or the human confirms survey-without-AI; otherwise stop with the reroute line. Mid parent + reasoner critic subagent is the happy path | `.grok/skills/review/SKILL.md`, `.claude/commands/review.md` | Mid session cannot sole-author the verdict (own work **or** someone else’s); a dispatched reasoner critic can; `--skip-ai` still works | mid |
| 7 | Per-run flags on `/work`: `--review` (force handoff, still floor-gated), `--ask` (force question), optional `--hold` / `--merge-dev` as explicit answers (never config). Mirror usage tables. Update `platforms/claude-code/CLAUDE.md`, `GROK.md`, `CHAT.md` | work + review skills, platform briefs | Usage tables list flags; Chat mentions resolver + both floors; still never dictate merge from a default | mid |
| 8 | Operator docs: work + review skill pages, CLI, `/config`, conventions lines, model-fitness: critic role defaults to reasoner+. CHANGELOG under Added/Changed at `/commit-prep` time — do not pre-write a blog unless that gate says so | `docs/docs/skills/work.md`, `docs/docs/skills/review.md`, `docs/docs/tooling/cli.md`, `docs/docs/model-fitness.md`, `docs/docs/skills/overview.md` if needed, `CHANGELOG.md` | `npm run build` in `docs/` exits 0; no plan-slug cited as product docs | mid |

## Risks

- **Surprise chain after a long `/work`** — operator wanted hold or merge.
  Mitigation: opt-in only; `--ask` / `--hold` / `--merge-dev` per run;
  project `off` beats machine `on`; footer states `source=`.
- **Today’s mid `/review` breaks** — Rule A is a behavior change for
  standalone `/review`, not only auto-chain. Mitigation: document in
  CHANGELOG; default is the rule the operator asked for; `any` is the
  explicit escape; mid parent + dispatched reasoner critic remains legal.
- **No reasoner endpoint on the box** — auto-chain parks in `review-needed/`
  instead of a mid verdict; standalone `/review` refuses the AI pass and
  points at `/review --skip-ai` or a stronger session.
- **Same-session context rot** — critic stays a fresh-context subagent;
  parent only presents + surveys; same *model* still fails Rule A/B.
- **Grok effort games the floors** — `@ high` → reasoner clears default
  Rule A and default self-review. Document it. Operators who want only
  Fable-class critics set `CRITIC_MIN_TIER=frontier`.
- **Executor line missing** — old plans skip Rule B only; Rule A still
  applies. Do not treat git author as identity.
- **`config.sh` overwrite** — merge-write is a hard constraint (Step 3).
- **Models treat auto-review as auto-Approve** — policy skips the
  *question*, not the *survey*. Review hard rule 3 stays.
- **Empty `/work` then auto-review** — if `no-empty-work-to-review-needed`
  has shipped, honor that gate; if not, do not invent it here.

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed (e.g. someone wants merge-as-default) → human:
  **refuse** merge-as-default; that contradicts scoped-merge gate item 6
- Request to drop Rule A or treat unset critic-min as `any` → human; do not
  silently weaken the default
- Step looks overqualified for mid → downgrade docs/boilerplate to small

## Done when

- Interactive `/work` with resolved policy `review` finishes a plan by moving
  it to `review-needed/` and running `/review <slug>` without asking the
  three-way culmination question
- Policy `ask` (the unset auto-review default) still asks; no answer still
  means review
- Merge-to-`dev` and hold **cannot** be set in machine or project config
- **Every AI critic pass** (auto-chain, standalone `/review`, promotion
  review) requires effective tier ≥ configured critic min; **unset min is
  `reasoner`**; mid/small cannot sole-author the verdict unless the operator
  explicitly set `any`
- Self-review floor stacks on Rule A; `any` on self-review does not waive
  critic min; `never` blocks even frontier authors
- Machine and project expose **all three** settings; project explicit beats
  machine; flags beat auto-review on/off but **do not** beat either floor
- Blocked critic parks the plan in `review-needed/` (auto-chain) or refuses
  the AI pass (standalone `/review`); a reachable legal **different**
  endpoint may take the critic role (mid parent + reasoner critic is OK)
- Every `/work` finish writes `executor:` on `## Handoff`
- `scripts/work_handoff_policy.py` + tests cover auto-review precedence,
  critic min (including different-author mid blocked), and the self-review
  table (including Grok effort → effective tier)
- `config.sh` merge-write does not clobber existing defaults
- Unattended `work_once` / fleet paths never chain `/review`
- `/review` still requires a human survey; AI never auto-Approves
- Doctrine, skills (Grok + Claude), platforms, and docs describe the shipped
  contract; docs build exits 0
