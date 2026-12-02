# Plan: Default one critic pass; extra passes in parallel

- **Value:** medium
- **Priority:** P2
- **Slug:** review-default-one-critic-parallel-passes
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** none
- **Soft coord:** `nvidia-critic-second-confirmation-pass` (completed: shipped
  sequential default 2 and `--critic-passes 1` opt-out; this plan flips the
  default and parallelizes N>1). `stop-always-dual-reviewing-with-cli-and-current-llm`
  (completed: one engine CLI vs Grok, not NVIDIA pass count). `cli-work-review-batch`
  (draft: `--batch` across *plans*; this plan is independent critic *chats* for
  one plan). MCP `delegate_parallel_review` still hard-codes two sequential
  MCP chats — out of scope unless the operator later asks.

## Refresh 2026-12-01
- Interacts with `cli-work-review-batch`: batch review runs one full critic per plan, and `--critic-passes` runs inside each; keep parallelism bounded (passes × batch concurrency) and do not let either plan re-implement the other's merge step.

## Likely touch points
- `scripts/anchor_ops.py` — `ReviewParams.critic_passes`, `WatchParams.critic_passes`, `_critic` sequential `for _pass in range(passes)`, `_watch_review` fallback `or 2`
- `scripts/anchor_cli.py` — `review` and `watch` `--critic-passes` argparse `default=2`; wiring `or 2`
- `scripts/anchor_cli.py` — `delegate()` (already a new `Fleet` per call; reuse as-is for parallel passes)
- `tests/test_anchor_cli.py` — `test_review_critic_passes_disagreement_is_revise` (today relies on default 2)
- `anchor/cli.md` + `docs/docs/tooling/plan-verbs.md` (SYNC_MAP pair)
- `CHANGELOG.md` Unreleased

## Progress
- [ ] Step 1: Default `critic_passes` is 1
- [ ] Step 2: N>1 independent passes run concurrently
- [ ] Step 3: Tests cover default-1, explicit-2 sequential chunks, parallel merge
- [ ] Step 4: Docs + CHANGELOG + stamp plan-verbs
- [ ] Done when holds

## Goal
Bare `anchor review` / `anchor watch` run **one** critic chat. When the
operator (or a caller) sets `--critic-passes` greater than 1, those
independent critic chats run **in parallel**, then merge with today's
`merge_critic_verdicts` (more cautious word; UNKNOWN never becomes ACCEPT).

## Context read
- `scripts/anchor_ops.py` `_critic` (current `dev` / worktree
  `grok-46-review-critic-banner`): `passes = max(1, int(getattr(params,
  "critic_passes", 2) or 2))` then a **sequential** outer loop. Inner loop
  over `diff_chunks` stays sequential because later slices get
  `EARLIER SLICE NOTES`. After all passes, verdicts fold through
  `merge_critic_verdicts`; disagreement is a `res.notes` line; `res.data["critic"]`
  keeps `passes` (the verdict list) and concatenated `## Pass N` text.
- `ReviewParams.critic_passes: int = 2` and `WatchParams.critic_passes: int = 2`.
  `_watch_review` copies `max(1, int(params.critic_passes or 2))` into a
  `ReviewParams`.
- `scripts/anchor_cli.py`: both `review` and `watch` argparse
  `--critic-passes` `default=2`; wiring `or 2`. Help: “default 2; 1 skips
  confirmation”.
- `tests/test_anchor_cli.py::test_review_critic_passes_disagreement_is_revise`
  stubs two chat replies (ACCEPT then REVISE) and **does not pass**
  `--critic-passes 2` — it depends on the current default. After this plan,
  that test must pass `--critic-passes 2` (or equivalent) or it will only
  consume the first reply.
- `delegate()` already builds a **new** `Fleet` per call and then
  `ep.chat(...)`. Parallel passes can call `_try_delegate` concurrently
  without sharing one HTTP session object in this layer. Inner chunk
  slices of **one** pass stay serial.
- Inventoried `.plans/**` 2026-11-23. No draft/bug/feature already titled
  “default one critic” or “parallel critic passes.” Completed
  `nvidia-critic-second-confirmation-pass` is the origin of default 2.
  `non-conflicting-parallel-dispatch` is work-batch selection, not critic
  chats. `auto-review-after-work` is opt-in chaining `/review` after
  `/work`. Dual `/review` skills do not currently name pass count.

## Constraints
- **Default is 1.** Bare `anchor review`, `anchor watch`, `ReviewParams()`,
  `WatchParams()`, and every `getattr(..., 2) or 2` fallback become 1.
  `--critic-passes N` with N≥2 remains the opt-in confirmation.
- **Parallel only across independent passes.** Do not parallelize
  `diff_chunks` inside one pass (prior-slice notes are causal).
- **Same merge rule.** Keep `merge_critic_verdicts`. Disagreement still
  notes `critic passes disagreed: … → VERDICT`. `res.data["critic"]["passes"]`
  stays a list of words; concatenated `## Pass N` bodies stay so
  `_present_critic` still prints every pass before `Decision for …`.
- **One engine.** This is NVIDIA/registry critic vs itself N times, not
  CLI + Grok dual review. Do not restore always-on Grok+NVIDIA.
- **Thread-safety.** Each pass calls `_try_delegate` / `delegate()` which
  constructs its own `Fleet`. If a shared `ctx` field is not thread-safe,
  isolate per-pass state (do not add a process-wide lock that serializes
  the chats). `concurrent.futures.ThreadPoolExecutor` (stdlib) is enough;
  no new dependency. `passes == 1` stays a direct call (no pool).
- **NotDelegated / first failure.** If any pass raises `NotDelegated`,
  keep today's skip-the-critic behavior (notes + `need("critic", …)`).
  Do not partially merge a live pass with a missing one into ACCEPT.
- **Historical blog** `docs/blog/2026-11-10-anchor-041.md` describes the
  0.4.1 ship (default two). Leave it. CHANGELOG Unreleased + `anchor/cli.md`
  (stamp `plan-verbs.md`) describe **current** default 1.
- Dual `/review` skills need a one-line default-pass update **only if**
  they already claim two CLI chats; they currently do not. MCP
  `delegate_parallel_review` stays two sequential MCP chats (out of scope).
- Docs describe shipped CLI; do not cite this plan file.
- Primary checkout stays off this work; implement on a feature branch from
  `dev`.

## Conventions
Python 3.10+; CLI verbs through `anchor_ops` then `anchor_cli`. Model
quirks stay in `anchor_client.py`. Changelog `[Unreleased]` `### Changed`.
`anchor/cli.md` and `docs/docs/tooling/plan-verbs.md` stay a SYNC_MAP pair
(`python3 scripts/check_docs_sync.py --stamp` after reviewing the page).

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Change default `critic_passes` to 1 on `ReviewParams`, `WatchParams`, argparse for `review` and `watch`, and every `getattr`/`or 2` fallback (`_critic`, `_watch_review`, CLI wiring). Help text: default 1; N>1 independent chats. | `scripts/anchor_ops.py`, `scripts/anchor_cli.py` | `anchor review --help` and `anchor watch --help` say default 1; constructing `ReviewParams(root=…)` without the field yields 1 | mid |
| 2 | In `_critic`, when `passes > 1`, run each independent pass (its inner chunk loop still serial) concurrently; collect texts/verdicts in pass-index order; merge with `merge_critic_verdicts`; keep concatenated `## Pass N` + `passes` list. `passes == 1` is today's single loop with no executor. | `scripts/anchor_ops.py` `_critic` | Unit/stub: two chats overlapping in wall time (or both started before either returns); merge ACCEPT+REVISE → REVISE; order of `passes` is `[pass1, pass2]` even if pass 2 finishes first | mid |
| 3 | Update `test_review_critic_passes_disagreement_is_revise` to pass `--critic-passes 2`. Add: default (no flag) consumes **one** stub reply and verdict ACCEPT; `--critic-passes 2` still disagrees to REVISE; a small test that two stub chats are both invoked when N=2 (call count / started-before-join). Watch wiring default 1. | `tests/test_anchor_cli.py` | `pytest tests/test_anchor_cli.py -k critic_passes` green | mid |
| 4 | Operator-facing copy: `anchor/cli.md` “Default one pass; `--critic-passes N` runs N independent chats in parallel.” Stamp `docs/docs/tooling/plan-verbs.md`. CHANGELOG Unreleased Changed. Dual review skills only if they currently say two CLI chats. | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py` green; grep default 1 in cli.md | small |

## Risks
- Default 1 weakens the confirmation insurance from
  `nvidia-critic-second-confirmation-pass` → that is the requested product
  change; keep `--critic-passes 2` as the documented opt-in.
- Parallel HTTP against one NVIDIA key may 429 → still merge whatever
  returned; a `NotDelegated` on one pass must not ACCEPT. Cap the pool at
  `passes` (typically 2–3); do not add a retry storm.
- Race on `Fleet.pick` / shared logging → new `Fleet` per `delegate()`
  already; if a test stub endpoint is not thread-safe, make the stub queue
  thread-safe rather than serializing production chats.
- Existing tests that assume two chats without `--critic-passes 2` go red
  → grep `critic_passes` / two-reply stubs before calling the suite done.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step looks overqualified for its assigned tier → downgrade

## Done when
- `ReviewParams` / `WatchParams` / argparse default `critic_passes` is 1
  (`max(1, … or 1)` everywhere that currently `or 2`).
- Bare `anchor review --help` documents default 1.
- `--critic-passes 2` (and N>2) runs independent chats concurrently, then
  `merge_critic_verdicts`; `_present_critic` still shows every pass body
  before the survey.
- Inner diff-chunk slices of one pass remain sequential.
- `test_review_critic_passes_disagreement_is_revise` passes with explicit
  `--critic-passes 2`; a new or extended test proves default is one chat.
- `python3 scripts/check_docs_sync.py` is green after `cli.md` + stamp.
- CHANGELOG Unreleased records the default change.
- Historical 0.4.1 blog is unchanged.
- `pytest tests/test_anchor_cli.py -k critic_passes` plus the files this
  plan touches are green.
