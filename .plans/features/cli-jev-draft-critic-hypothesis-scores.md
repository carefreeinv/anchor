# Plan: CLI draft and critic can score model questions with Jev

- **Value:** high
- **Priority:** P1
- **Slug:** cli-jev-draft-critic-hypothesis-scores
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** cli-jev-optional-install, cli-jev-typed-judgments
- **Release:** cli-follow-on
- **Soft coord:** `draft-cli-planner-context-roundtrip` (operator file/context roundtrip — different loop). `review-default-one-critic-parallel-passes` (pass count / parallel N). Open `critic-retry-truncated-last-chunk` (non-empty last-chunk truncation). Completed `nvidia-critic-second-confirmation-pass` (empty-body thinking-off). Do not wait on those.

## Likely touch points
- `scripts/jev_judge.py` — noul/choice/score wrapper from `cli-jev-typed-judgments` (do not duplicate)
- `scripts/anchor_ops.py: _delegated_draft()` — hypothesis hop then synthesis hop
- `scripts/anchor_ops.py: _critic()` — same hop on a critic pass; last slice still owns `## Verdict`
- `scripts/anchor_cli.py` — reuse `--jev` / `ANCHOR_JEV=1`; no second flag
- `tests/test_anchor_cli.py` / `tests/test_jev_judge.py` — fake `jev` on PATH
- `anchor/cli.md` and `docs/docs/tooling/plan-verbs.md`
- `CHANGELOG.md`

## Progress
- [ ] Step 1: Hypothesis + Jev-questions protocol (parse, cap, fail closed)
- [ ] Step 2: Wire draft: hop 1 planner → Jev → hop 2 synthesis → keep plan.md
- [ ] Step 3: Wire critic: hop 1 questions → Jev → last-slice synthesis; scores never become ACCEPT
- [ ] Step 4: Tests with fake jev; missing jev = today’s one-shot
- [ ] Step 5: Docs + CHANGELOG
- [ ] Done when holds

## Goal

When Jev is configured, `anchor draft` and `anchor review --delegate` can ask the model for a short hypothesis plus closed Jev questions, score those questions with Jev, and send the hypothesis plus scores back to the model for final plan or critic synthesis. Jev stays optional. The model still writes the plan and the verdict.

## Context read

- Operator 2026-11-24: CLI should *partially* rely on Jev during draft (if configured): model → hypothesis + questions → Jev deterministic scores → model synthesizes the plan. Same idea during critic passes.
- Unpromoted `.plans/drafts/cli-jev-optional-install.local.md` — host install of `tumf/jev-cli`; never a required Python dep.
- Unpromoted `.plans/drafts/cli-jev-typed-judgments.local.md` — `--jev` / `ANCHOR_JEV=1`, `jev_judge.py`, allowlist (fit-unknown, promote-ambiguous, optional empty-work noul). Its table already names an optional draft Value/Priority **suggestion** and a critic-style **choice** ACCEPT/REVISE *instead of* a chat critic. This plan is a **different site**: Jev scores *feed* the chat planner/critic; it does not replace them and does not auto-Approve.
- `.plans/features/draft-cli-planner-context-roundtrip.local.md` — operator confirms files before a second planner pass. That is human context, not Jev. Both can exist; do not merge the protocols.
- Today `_delegated_draft` is one planner chat (+ missing-section retry). `_critic` is N sequential passes; last slice of each pass is the only slice allowed to emit `## Verdict`. Default two critic passes are independent chats, not a Jev hop.
- Memory / doctrine: Jev is TypeSafe System One (noul/choice/score), off by default, fail closed, never required, never a coding agent. Dual engines: deterministic ops + model-driven Steps. Jev-only is not the product.

## Depends on (detail)

- `cli-jev-optional-install` — without `jev` on PATH there is nothing to call; this plan no-ops.
- `cli-jev-typed-judgments` — `--jev` / `ANCHOR_JEV=1` and `jev_judge` wrappers. Reuse them. Do not add a second env flag. Do not re-implement noul/choice/score.
- Soft coord only with context-roundtrip and critic pass-count drafts.

## Protocol (both verbs)

Opt-in only (`jev_enabled`). Otherwise today’s one-shot.

1. **Hypothesis hop.** Planner or critic chat asks for a short `## Hypothesis` and a closed `## Jev questions` list. Each item is one primitive: **noul** (P(true)), **choice** (closed set), or **score** (ordered 2–10). Cap ~8 questions. No free-text Jev items. No secrets in the prompt (truncated goal + headers + short excerpt / last-slice instruct).
2. **Jev.** CLI runs `jev_judge` per item. Missing binary, missing key, timeout, parse failure, or non-zero → **skip the Jev hop** and continue with today’s one-shot body (draft skeleton+one planner fill; critic as now). One stderr notice when `--jev` was set and jev failed; never crash the verb.
3. **Synthesis hop.** Same role (planner / critic) receives hypothesis + typed scores and writes the **final** artifact: a full plan.md (`## Goal` / `## Steps` / `## Done when` still required) or critic last-slice `## Verdict` ACCEPT|REVISE|ESCALATE. Jev scores are evidence. They are **not** a verdict. Never infer ACCEPT from scores. Last critic slice remains the only slice allowed to emit `## Verdict`. Jev hops do not count as `critic_passes` confirmation chats.

`--no-delegate` and Jev-off stay one-shot. Headless draft/review keep existing exit 3 for operator decisions (survey, NEED_CONTEXT). Jev must not invent a new operator prompt.

## Constraints

- Off by default. No Jev subprocess unless opt-in **and** `jev` available.
- Fail closed to pre-Jev draft/critic. Never block `anchor draft` / `anchor review` / CI / `--help` / `--list`.
- Do not add `jev-cli` to required Python deps.
- Do not replace `orchestrate` executor chats or the human `/review` survey with Jev.
- Do not silently replace `Answers.choose` with Jev.
- Do not send NVIDIA keys, `.env`, or plan bodies with secrets; truncate.
- Short timeout (same order as typed-judgments, e.g. 5s per item, overall cap).
- Question parse must be strict; unknown shape → skip Jev hop, keep one-shot.
- Dual-engine: this is optional typed scoring *around* model-driven planner/critic, not a third execute engine.
- Docs describe shipped CLI. Do not cite this plan file.
- Tests fake `jev` on PATH; never the live TypeSafe API.
- Python 3.10+; quirks stay in `anchor_client.py`.

## Conventions

Thin glue in `anchor_ops` on top of `jev_judge`. Keep a Changelog `[Unreleased]` `### Added`. Stamp `anchor/cli.md` / `docs/docs/tooling/plan-verbs.md` together.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Define the hypothesis/questions block (headings + typed items) and a parser with the cap; invalid/empty → no Jev hop | `scripts/anchor_ops.py` (new helpers next to `_delegated_draft` / `_critic`) | Unit: well-formed list parses; free-text item skipped; >cap truncated | mid |
| 2 | Draft path: if `jev_enabled`, first planner hop asks for hypothesis+questions; score; second hop synthesizes; still require Goal/Steps/Done when; reject-retry unchanged | `scripts/anchor_ops.py` `_delegated_draft` | Fake jev: two planner chats, body kept; jev missing: one chat as today | mid |
| 3 | Critic path: if `jev_enabled`, one hop of questions (prefer last pass / last slice) then synthesis hop with scores in the last-slice envelope; `critic_verdict` still parses `## Verdict`; scores cannot flip UNKNOWN→ACCEPT | `scripts/anchor_ops.py` `_critic` | Stub: scores + `## Verdict\nREVISE` stored REVISE; scores + empty verdict stay UNKNOWN | mid |
| 4 | Tests + fail-closed defaults; `--jev` off leaves goldens unchanged | `tests/test_anchor_cli.py`, `tests/test_jev_judge.py` | pytest those files green without `jev` on PATH | mid |
| 5 | Docs: optional hop; Jev does not replace planner/critic; CHANGELOG Added | `anchor/cli.md`, `docs/docs/tooling/plan-verbs.md`, `CHANGELOG.md` | `check_docs_sync.py` exit 0 | small |

## Risks

- Extra planner/critic hops add latency — keep the question cap and timeout small; skip hop when jev is down.
- A last-slice that emits questions instead of `## Verdict` must not store UNKNOWN as ACCEPT; synthesis hop is required before verdict parse.
- Confusing this with `critic_passes` confirmation will double chat spend — document and implement as an inner hop, not an extra pass.
- `cli-jev-typed-judgments` still unpromoted; do not start this plan until that wrapper exists or this branch lands it first (prefer wait; do not copy the wrapper).

## Escalation triggers

- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human

## Done when

- With `--jev` / `ANCHOR_JEV=1` and a working fake `jev`, `anchor draft` and `anchor review --delegate` run hypothesis → Jev scores → synthesis; the kept draft has Goal/Steps/Done when; the stored critic verdict is the synthesis hop’s parsed word.
- With Jev absent or opt-in off, both verbs match today’s one-shot (tests unchanged).
- Jev scores never become ACCEPT by themselves. CHANGELOG and plan-verbs/cli.md describe the optional hop.
