# Plan: `/review` offers to promote dev → main right after an Approve lands

- **Value:** medium
- **Priority:** P2
- **Slug:** review-prompt-promote-after-approve
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none
- **Release:** review-automation
- **Soft coord:** `anchor-review-post-merge-builds` (post-merge build/test result should be shown *in* this prompt; order: merge → builds → promote prompt), `review-auto-pick-feature-branch` (changes the start-of-run menu in the same file), `auto-review-after-work` (chains `/work` → `/review`; the new prompt then appears at the end of that chain too), `review-verdict-labels` (critic template only — no overlap)

## Refresh 2026-12-01
- Shares the "integration ahead of mainline" check with `review-advise-promote-when-queue-nonempty` (features/): implement it once (advisory line when the queue is non-empty; this plan's ask right after Approve). Also edits the post-Approve section that `anchor-review-post-merge-builds` edits — land one, rebase the other.

## Likely touch points
- `.claude/commands/review.md` — Hard rules 1 and 6, "Batch mode", §11 "Merge feature → integration", "Promotion review", §13 Footer, Usage table (`--no-promote`), Out of scope
- `docs/docs/skills/review.md` — docs mirror (verify the filename; `docs/docs/skills/work.md` exists as its sibling)
- `scripts/pending_merges.py` — already reports integration-ahead state; reuse for the "ahead of mainline?" check rather than a new git call
- `scripts/anchor.py` `PLATFORMS[...]["files"]` — scaffolds `review.md` verbatim; confirm no change needed
- Grok `/review` skill (locate under `.grok/skills/` or `platforms/grok-build/`; not located yet) — parity

## Progress
- [ ] Step 1: Define the post-Approve promotion offer (conditions, wording, batch behavior)
- [ ] Step 2: Edit `review.md` — hard rules, flow, footer, flag semantics
- [ ] Step 3: Docs mirror
- [ ] Step 4: Grok/other-platform parity
- [ ] Done when holds

## Goal
After `/review` successfully merges an Approved plan into the integration branch and integration is ahead of mainline, it automatically asks the human — once — whether to promote now, and a **Promote** answer runs the existing promotion pipeline (full `/commit-prep` gate included) instead of requiring a second `/review` run.

## Context read
- `.claude/commands/review.md` — Hard rules 1–8, Batch mode, §9 survey, §11 merge, Promotion review (survey Promote/Skip/Defer; FF-only preferred, else `--no-commit` + prep gate), §13 footer ("do not … chain into promotion after a plan Approve")
- `.plans/drafts/` review-automation siblings (goals read; no duplicate, soft overlaps listed above)

## Design (decided here)
1. **What "promote" means.** Promotion is the existing dev → mainline merge in `review.md` ("Promotion review"). This plan adds *when it is offered*; it does **not** change how promotion merges, gates, or pushes. Not `/draft --promote`.
2. **Trigger.** In plan mode, after the Approve merge succeeded in *this invocation* (feature → integration merged, lane moved to `completed/`) **and** `<mainline>..<integration>` is non-empty → ask the promotion survey (**Promote to main / Skip / Defer**, same options and evidence pack as today: `git log --oneline`, `--stat`, optional AI critic on the range, shown below the Approve result and any post-merge build outcome).
3. **Never on:** Needs Work, Skip, Defer, a failed/aborted merge, "nothing to merge", `--no-promote`, non-interactive/unattended invocations, or when the feature branch merged straight to mainline (project with no integration branch).
4. **Batch mode.** Offer **once, after the last plan in the batch**, not per plan; the evidence covers everything the batch landed. Still never chained into the next plan.
5. **Answer is required, never inferred.** Same rule as every other survey: ambiguity re-prompts; AI verdict stays advisory; Promote runs the *unchanged* gate (FF-only if possible, else `merge --no-ff --no-commit` + `/commit-prep` + `git add -A && git commit`). Push remains a separate confirm (`--push` still confirms once).
6. **Hard-rule edits, minimal and explicit.** Rule 1's "never both" becomes: promotion is still a separate *decision* with its own survey, but may follow a plan decision in the same invocation **only via this prompt**; "never auto-start the next plan" is unchanged. §13's "do not chain into promotion" is replaced by "offer — never auto-run — promotion after an Approve that landed". Rule 6 / Out of scope ("merging without survey") are unchanged and still hold.
7. **`--no-promote`** extends from "empty queue → don't offer promotion" to "never offer promotion this run" (including the new post-Approve prompt). `--promote` unchanged. No new config setting in this plan (YAGNI; add only if operators ask).

## Dependencies (how to fill)
Inventoried drafts/bugs/features; none must land first. Edit order vs. siblings only matters as a rebase concern.

## Constraints
- Docs/command text only — no new script. Reuse `pending_merges.py` for the ahead check if a command is needed.
- Must not weaken: human survey required for every merge; `/commit-prep` gate on any mainline merge commit; no force-push; no branch deletion.
- Docs describe shipped behavior only; do not cite `.plans/` contents.
- Touch only files named in Steps.

## Conventions
Command docs are Markdown mirrored in `docs/docs/`; update both together. Keep the wording style of existing hard rules (numbered, bold lead-ins). No dead text: remove superseded sentences rather than layering exceptions.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write the exact prompt wording + conditions block (Design §2–§5) as a new subsection after §11 in `review.md` ("Offer promotion after an Approve lands") | `.claude/commands/review.md` | `grep -n 'Offer promotion after' .claude/commands/review.md` | mid |
| 2 | Update Hard rule 1, §13 footer sentence, Batch-mode paragraph ("Never applies to promotion review"), Usage table + argument-hint for `--no-promote`, Out of scope; remove every sentence the change contradicts | `.claude/commands/review.md` | `grep -n "never both\|chain into promotion" .claude/commands/review.md` returns no stale claim; read-through for contradictions | mid |
| 3 | Mirror into the review skill docs page (and any `docs/docs/` page quoting the hard rules) | `docs/docs/skills/review.md` (verify path), other hits of `grep -rln 'chain into promotion\|never both' docs/docs` | the same grep over `docs/docs` is clean | small, mid |
| 4 | Parity: locate the Grok `/review` skill and apply the same change, or record "not supported on <platform>" | Grok review skill (locate) | `grep -rn 'Offer promotion' .claude .grok platforms 2>/dev/null` lists each platform that supports it | mid |

## Risks
- **Rubber-stamp promotion:** an always-offered prompt right after Approve invites a reflex "Promote" → evidence pack is shown in the prompt, critic range review is offered, default highlighted option is **Skip**, and the `/commit-prep` gate still runs.
- **Contradicting a hard rule silently** (rule 1/§13) → Step 2 edits both and greps for leftovers; reviewers should read the diff of the rules, not only the new section.
- **Prompt fatigue in batch mode** → once per batch, and `--no-promote` silences it.
- **Merge-order conflicts** in `review.md` with sibling drafts → keep edits in labeled sections; rebase before Step 2.

## Escalation triggers
- Ambiguous requirement discovered → back to planner (e.g. wanting promotion without a survey — out of scope, would need a human/architecture decision)
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- Step looks overqualified for its tier → downgrade to smaller/local model

## Done when
- `review.md` contains the post-Approve promotion offer with the conditions in Design §2–§5, and `--no-promote` documented as suppressing it.
- No remaining sentence in `review.md` or `docs/docs/` claims promotion is never offered in the same invocation as a plan Approve (`grep -rn "never both\|chain into promotion" .claude/commands/review.md docs/docs` is empty or only matches the updated wording).
- Hard rule 6, the Promotion-review merge gate, and "Merge only after human survey" are textually unchanged.
- Docs page mirrors the command; every platform with a `/review` entrypoint either has the change or documents that it doesn't.
