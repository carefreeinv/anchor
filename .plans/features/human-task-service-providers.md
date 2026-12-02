# Plan: Pluggable human-task service providers (RentAHuman and peers)

<!-- Path is authoritative — no Lane:/Status: in this file.
     Private draft (*.local.md); promote via /draft --promote when ready. -->

- **Value:** high
- **Priority:** P2
- **Slug:** human-task-service-providers
- **Preferred models:** reasoner, frontier
- **Depends on:** none

## Progress
- [ ] Step 1: Freeze the two-human trust model (operator vs task worker)
- [ ] Step 2: Define privileged actions that stay operator-only forever
- [ ] Step 3: Design the provider interface + first RentAHuman adapter (thin)
- [ ] Step 4: Plan-header / Assignee / dispatch semantics (mechanical parse)
- [ ] Step 5: Task-package sanitizer (no secrets, no privileged lane moves)
- [ ] Step 6: Budget, timeout, proof, and escalation policy
- [ ] Step 7: Doctrine + skill + template wording updates
- [ ] Step 8: Tests for parse/gates + docs/CHANGELOG when shipping
- [ ] Done when holds

## Goal

Anchor can dispatch **bounded, unprivileged human work** through pluggable external services (RentAHuman first; peers later) without collapsing that worker into the existing **operator/maintainer** role that today owns `/review` Approve, merges, draft promotion, and secrets.

## Context read

- `anchor/templates/plan.md` § Assignee — today `- **Assignee:** <name|username|email|human>` marks work a **person must complete**; agents auto-skip claim. The prose assumes that person is a project collaborator with judgment and access, not a hired stranger.
- `scripts/plan_select.py` (`parse_assignee`, `is_agent_assignable`, `AGENT_ASSIGNEE_TOKENS`) — anything that is not an explicit AI token is treated as assigned-away. Literal `human` and any email/name are the same class. There is **no** distinction between "maintainer Alice" and "marketplace worker."
- `scripts/plan_parse.py` / `work_once.py` / project-orchestrator MCP — human Assignee → **reject** for auto-claim; `--allow-assigned` is an operator override, not a dispatch path.
- `.plans/README.md` + `/review` skill — `review-needed/` → `completed/` is **HUMAN ONLY** via survey Approve; promotion of drafts is human-only; merge to mainline is `/review` only. "Human" here means the session operator (trusted), not an API-hired worker.
- `anchor/ANCHOR.md` / mythos-core — escalation ends at "structured human report"; Space-1 tier assumes "if a human must intervene mid-task, the task has already failed." Both assume a reachable **operator**, not a marketplace.
- RentAHuman (verified 2026-09-09 against primary docs): REST + MCP marketplace where agents search humans, post bounties / book directly, message, and collect completion proof. Base `https://rentahuman.ai/api`. Auth via API key (`X-API-Key` / Bearer). Designed for physical / real-world / verification steps (photos, on-site checks, pickups) with minutes-to-hours latency — not for git merge authority. Sources: [API integration](https://rentahuman.ai/docs/use-cases/api-integration), [API docs](https://rentahuman.ai/api-docs), [integrations](https://rentahuman.ai/docs/integrations).
- Soft precedent (not a hard dep): draft `browser-agent-platform` proposes a mechanical `Requires capability:` gate and a specialty profile for a different tool surface. Reuse the *pattern* (additive hard gate + soft profile) if Step 4 needs a capability declaration; do not wait on that draft.
- Inventory (2026-09-09): no existing plan owns outsourced humans, RentAHuman, task-worker trust classes, or human-service providers. Closest thematic overlap is `local-only-install-path` (explicitly keeps `/review` as a **manual operator** procedure) — reinforce that boundary; do not depend on it.

## Depends on (detail)

Inventoried drafts/bugs/features/in-progress/review-needed/completed/ambiguous/blocked on 2026-09-09. No sibling plan must land first. Soft thematic overlap with `browser-agent-platform` (capability gates) and `local-only-install-path` (operator-only review) — mention only; **Depends on: none**.

## Why this is careful (problem statement)

Up to now Anchor's word **"human"** has meant one thing: a **trusted project maintainer / session operator**. That person:

| May do | Must never be delegated to a stranger |
|--------|----------------------------------------|
| `/review` Approve / Needs Work / Promote | Merge `feature/*` → `dev` or `dev` → `main` |
| `/draft --promote` (or filesystem promote) | Move `review-needed/` → `completed/` |
| Hold API keys, deploy credentials, signing keys | Receive repo write credentials or CI secrets |
| Answer culmination / merge surveys in `/work` | Authorize spend without a project budget cap |
| Own `Assignee: human` / named-person plans end-to-end | Be treated as interchangeable with a bounty hunter |

RentAHuman-class services hire **task workers**: people who complete a bounded brief (often physical or judgment-light verification) and return artifacts/proof. Collapsing those two into one `Assignee: human` token would be a **privilege escalation by naming**. This plan exists to split the concepts before any adapter ships.

## Constraints

- **Two humans, forever distinct.** Introduce explicit vocabulary (proposed: **operator** vs **task worker**) in doctrine, templates, and code comments. Do not overload `human` to mean "anyone with a pulse."
- **Privileged transitions stay operator-only.** No provider, MCP tool, webhook, or hired worker may: Approve `/review`, merge to integration/mainline, promote drafts, drop `.local`, write outside an explicit task sandbox, or read secrets. Encode this as hard refusals in any dispatch path, not just prose.
- **RentAHuman is the first adapter, not the product.** Design a small provider interface (create task → poll/status → collect proof → cancel/timeout) so a peer (TaskRabbit-like, internal ops queue, email-to-oncall) can plug in without rewriting doctrine.
- **Opt-in and off by default.** A project with no provider config behaves exactly as today. No plan is silently re-routed to a marketplace.
- **Additive headers.** Existing `- **Assignee:** human` / named person keeps today's meaning (**operator-owned**; agents skip). New dispatch semantics must not reinterpret old plans as "hire someone."
- **No secrets in task packages.** Sanitizer strips env, `.env`, key files, tokens, private URLs, and anything under secret-bearing paths before a brief leaves the trust boundary. Fail closed.
- **Spend is gated.** Every dispatch requires an explicit per-task and/or per-project budget ceiling; missing ceiling → refuse. Log spend events locally (gitignored or under an agreed audit path).
- **Async-first.** Human latency is minutes–hours. Do not block a coding agent's interactive session on completion; park or poll with timeouts and escalate to the **operator** (not another stranger) on failure.
- **Docs describe shipped state only** — never cite this draft's backlog as product roadmap.
- **OpenAI-compatible / Python 3.10+ / stdlib-first** for any new scripts; secrets via env (`RENTAHUMAN_API_KEY` or a generic `ANCHOR_HUMAN_TASK_*`), never committed.

## Conventions

Doctrine + markdown plans + Python harness (`plan_select` / `plan_parse` style). New MCP server (if any) follows `mcp/*/server.py` patterns. Provider adapters live behind one registry, analogous to how platforms register in `scripts/anchor.py` `PLATFORMS` — a dict of named providers, not scattered `if rentahuman` branches.

## Open design notes (resolve in Step 1–4, not silently)

These are intentional forks. Execution must pick one and record the choice in the plan Result / doctrine — do not paper over them:

1. **Where does dispatch live?**
   - (A) A plan with a new header (e.g. `- **Human task:** rentahuman` / `- **Dispatch:** human-task:rentahuman`) that an **agent** may claim, then the agent calls the provider mid-step for a sub-task; or
   - (B) A plan assigned to a **virtual assignee** (`Assignee: task-worker` / `Assignee: service:rentahuman`) that agents still skip, and a dedicated dispatcher daemon/skill posts the bounty and writes results back into the plan body; or
   - (C) Not a whole-plan concern at all — only a **step-level** tool ("hire human for this Verify by") invoked from `/work` when the step is tagged.
   - **Bias to discuss:** (A) or (C) keep `Assignee` semantics clean (operator vs AI). (B) risks teaching every parser that some non-AI assignees are "claimable by machinery," which is the exact collapse this plan forbids unless carefully namespaced.

2. **What may be outsourced?** Allowlist categories (physical verification, photo evidence, public-web research with citation, labeled data checks) vs denylist (code merge, secret handling, anything requiring repo credentials). Prefer **allowlist** for v1.

3. **Who verifies the worker's proof?** Agent critic checklist, operator `/review`-like survey on the artifact only, or automatic schema check (photo present, GPS stamp, checksum)? Bias: **machine-checkable Done when for the artifact** + operator escalation on dispute — never auto-Approve a code merge based on a stranger's thumbs-up.

4. **Capability gate vs soft profile.** Mirror `browser-agent-platform`'s proposed `Requires capability:` hard skip if a plan/step needs a human-task provider and the session has none configured; otherwise soft `Preferred models` / specialty tag only.

5. **Multi-provider policy.** First-match registry vs explicit provider name on the plan. Bias: **explicit name required** for v1 (no silent failover to a cheaper stranger).

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Freeze the trust model** in a short doctrine section: define **operator** (trusted maintainer/session human) vs **task worker** (unprivileged outsourced human). State that today's `Assignee: human` / named person = operator. Record chosen answers to Open design notes 1–5 | new section draft under `anchor/` (e.g. doctrine fragment or `anchor/human-tasks.md` stub) + note in this plan | section names both roles; table of privileged actions; open notes marked decided | reasoner |
| 2 | **Enumerate privileged actions** that any provider path must hard-refuse (review Approve, merges, draft promote, `.local` rename, secret read, unbounded spend). Cross-check against `/review`, `/work` culmination, `/draft --promote`, `merge_feature.py` | doctrine + comments near lane-move helpers | grep/checklist: every privileged transition named; no provider API returns a "approve merge" tool | reasoner |
| 3 | **Provider interface + RentAHuman adapter (thin).** Define create/status/proof/cancel; implement RentAHuman REST client behind it (search optional for v1; bounty or booking enough). Config: provider name + API key env + optional base URL. No MCP required for v1 if a Python module + CLI suffices; MCP may wrap the same module later | `scripts/human_task_*.py` or `mcp/human-tasks/` (choose one surface in-step; prefer script+library first) | unit tests with mocked HTTP: create → status → proof; missing API key → refuse; unknown provider → refuse | mid |
| 4 | **Plan / step semantics + mechanical parse.** Implement the chosen design from note 1 without reinterpreting existing `Assignee: human` plans. Extend `plan_select` / `plan_parse` only as needed (e.g. parse a new header; keep `is_agent_assignable` meaning operator-owned). Document the header in `anchor/templates/plan.md` | `scripts/plan_select.py`, `plan_parse.py`, template, tests | fixtures: old `Assignee: human` still skipped; new dispatch header parsed; no old plan silently becomes marketplace work | mid |
| 5 | **Task-package sanitizer.** Build the brief from Goal / step text / explicit attachments allowlist; strip secrets and privileged instructions ("merge to main", "cat .env"). Fail closed if sanitizer finds secret-shaped content in the outbound brief | sanitizer module + tests | tests: `.env` / `API_KEY=` / private key blocks; clean brief passes; "please Approve /review" stripped or refused | mid |
| 6 | **Budget, timeout, proof, escalation.** Per-dispatch ceiling + project default; timeout → cancel + escalate to **operator** (plan note / `blocked/` / human report — pick one and document); proof stored as paths/URLs in plan Progress; never treat proof as merge authority | provider layer + doctrine | tests for ceiling refuse + timeout path; manual dry-run doc against RentAHuman sandbox/docs | mid |
| 7 | **Doctrine + skills wording.** Update `anchor/ANCHOR.md`, mythos-core escalation language where it says "human" ambiguously, plan template Assignee section, `.plans/README` if needed, `/work` and `/draft` skill notes so operators see the split. Mirror docs pages | doctrine, skills, docs mirrors | `check_docs_sync` (or project equivalent) green; "operator" vs "task worker" appears where Assignee/`/review` are explained | mid |
| 8 | **Ship gate:** tests for parse/sanitizer/provider mocks; CHANGELOG; docs page for configuring a provider (opt-in). No live paid bounty in CI | tests, `CHANGELOG.md`, `docs/` | CI green without network to rentahuman.ai; changelog describes shipped opt-in behavior only | small |

## Risks

- **Privilege collapse** — a future shortcut sets `Assignee: rentahuman` and teaches agents that marketplace identity ≈ maintainer → mitigation: Step 1–2 vocabulary + tests that privileged transitions ignore provider callbacks
- **Secret exfiltration via bounty text** — task briefs are the attack surface → mitigation: Step 5 fail-closed sanitizer; allowlisted attachment paths only
- **Spend runaway** — agent loops posting bounties → mitigation: hard ceiling per dispatch + project daily cap; no default provider
- **Silent reinterpretation of old plans** — `Assignee: human` suddenly means "hire" → mitigation: Constraint on additive headers; regression fixtures in Step 4
- **Provider lock-in / API drift** — RentAHuman endpoints evolve → mitigation: thin adapter behind interface; cite verified docs date in adapter module comment
- **Ethics / product framing** — marketplace labor is sensitive; docs must describe the capability plainly (bounded real-world tasks) without implying humans are interchangeable hardware → mitigation: operator vs task-worker language; allowlist of task categories; no "meatworker" framing in Anchor docs
- **False completion** — worker submits junk proof → mitigation: machine-checkable artifact criteria + operator escalation; never auto-merge

## Escalation triggers

- Ambiguous requirement on trust boundary → back to planner / operator (not to a task worker)
- Provider API fails twice → escalate to operator report; do not hop to another unpaid stranger without explicit config
- Architectural decision on Open design notes still unresolved at promote time → keep in drafts; do not half-ship
- Step looks like "just wire the API" without doctrine → refuse; doctrine is the product here

## Done when

- Doctrine ships a clear **operator vs task worker** split; existing `Assignee: human` / named-person semantics unchanged and regression-tested
- Privileged actions listed in Step 2 are hard-refused on any provider/dispatch path (tested or structurally impossible — e.g. no tool exposed)
- At least one provider (RentAHuman) implements create/status/proof/cancel behind a shared interface; missing config → no-op / refuse, same as today
- Task-package sanitizer blocks secret-shaped outbound content (unit tests)
- Budget ceiling required for dispatch; timeout escalates to operator
- Docs + CHANGELOG describe **opt-in** configuration and the trust split; no backlog-as-roadmap language
- CI does not call the live marketplace

## Discussion prompts (for refine before promote)

1. Prefer whole-plan dispatch, step-level tool, or daemon-owned virtual assignee (Open note 1)?
2. Is v1 allowlist-only (physical/photo/public research), or also "operator-delegated judgment" tasks (copy review) that still must not merge?
3. Should Anchor vendor an MCP server wrapper in-repo, or document wiring RentAHuman's own MCP beside ours?
4. Project-level config home: `.anchor/human-tasks.yaml`, env-only, or `config.sh` flag?
5. Any provider besides RentAHuman that must be named in the interface doc at v1 (even as a stub)?
)