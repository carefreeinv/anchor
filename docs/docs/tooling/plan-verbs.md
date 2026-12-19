---
sidebar_position: 1.5
sidebar_label: Plan workflow verbs
---

<!-- synced-from: anchor/cli.md @ 3df1100fec59a27bcce31e5966eaa03de08c76d7 -->

# The plan-workflow CLI: what `anchor` does itself, and what it hands back

`anchor plans | work | review | draft | fleet-watch | models | release | watch` runs the `.plans/` workflow from a
terminal, with no chat harness. It is a small, deterministic program: every
decision it makes comes from a fixed set of outcomes with a rule you can name,
and it runs no model on list/heartbeat/finish/return. **`anchor work`** picks
the highest-priority ready plan and executes it (`--no-run` claims only).
**`anchor review`** picks the highest-priority `review-needed/` plan and runs
the critic (`--list` still lists). Interactive non-JSON review prints the
critic banner (`--- critic (endpoint) ---`) or a `critic not delegated: …`
skip line on stdout **before** `Decision for …`. `--approve` / `--needs-work` /
`--skip` / `--defer` consume the survey from the CLI (`--force-approve` when
the critic is REVISE). The critic chat uses thinking-on and a short system prompt (no
mythos-core). Default two independent passes; disagreement is the more cautious
verdict. `--critic-passes 1` skips the confirmation. **`anchor draft "a short brief"`** asks the
planner for a full plan under `drafts/` (default `*.local.md`; `--no-delegate`
keeps the skeleton). No decision flag still needs a TTY (or those flags).
**`anchor watch`** (alias **`anchor --watch`**) is the harness-free lifecycle
daemon: ff-only git pull, work one ready plan, critic one `review-needed/`
plan, every 10 minutes and on `.plans/` inotify. It does not merge unless
`--land` is on the argv. It logs one `[watch]` line each on stderr (stdout in an interactive terminal without `--json`): the start settings, every poll and its trigger, the pull result, work, critic, promote and release steps before and after they run, errors, and the stop. A step that does not happen says why. A plan is reviewed again only after its branch head, merge base, plan file, `--delegate` / `--critic-passes` values or a `--registry` file change (not the default registry, local overlays or model priority); delete `anchor-watch-reviews.json` in the git directory to force a review. `--release` runs pytest (when `pytest.ini` or Python files under `tests/` exist), commits only `CHANGELOG.md` and `pyproject.toml`, and refuses uncommitted tracked changes; a failed test or commit, or a HEAD or branch change during the tests, leaves no tag. It is skipped off the release base, or when `CHANGELOG.md` is untracked. Pushes are atomic; a release left unpushed after HEAD moves is reported, not pushed. `--land` only fast-forwards: when `.plans/` is tracked, watch's own plan commit on the integration branch usually prevents that, so the line says why and you land with `/review`. SIGINT or SIGTERM ends a wait at once; during a tick, the tick finishes first. `--quiet` turns the lines off. The JSON result stays on stdout.

**Operator loop** (any directory inside a tree that has `.plans/`; `anchor` on PATH is the install wrapper; `--root` is optional — parents are walked; nested project B inside A binds B from cwd under B, even when B's `.plans/` is still a lane-only skeleton; a linked git worktree of the same checkout still skips an empty worktree `.plans/` so gitignored plans on the primary stay visible; `anchor --help` is still the scaffolder):

```bash
anchor plans                         # every lane
anchor work --list --tier mid        # ready + fit; add --endpoint <nick> after `anchor models nick`
anchor work --list --model 'Grok 4.6' --effort high   # Grok effort map (high -> reasoner); needs a Grok --model, else effort is ignored for fit
anchor work                          # claim top ready plan + orchestrate.py
anchor work --no-run                 # claim only
anchor work --finish <slug>          # in-progress → review-needed/ (or let execute exit 0 park it)
anchor review --list
anchor review                        # critic on the top review-needed/ plan
anchor review --promote              # empty queue: TTY promote FF-merges dev into main (protected main: pushes dev, names the PR)
anchor draft "fix leftover worktrees"
anchor models list
anchor fleet-watch --status
anchor release --dry-run
anchor watch --once --endpoint <nick>   # one tick; no merge
anchor --watch --endpoint <nick>        # same verb; 10m loop
```

Each `work` / `review` / `draft` run prints one next command: `Run \`anchor …\` to …` (same sentence in JSON `pending[].detail`). Claim-only work names `anchor work --finish &lt;slug&gt;`; a finish or `--run` that parks names `anchor review &lt;slug&gt;`; a failed `--run` names `anchor work &lt;slug&gt;` to resume; draft create names `anchor draft --promote &lt;slug&gt;`; promote names `anchor work &lt;slug&gt;`.

When `work` / `review` cannot complete (failed `--run`, commit-prep red, empty-finish gate, or an uncaught exception), the CLI also files a private bug plan under `.plans/bugs/cli-fail-<verb>-<slug>.local.md` in that project. The file names the in-flight plan path, the command, the error, and a traceback when one exists. JSON includes `result.incident_plan`. Duplicate failures append an `## Incident` section. Empty queues, missing slugs, and holder mismatches do not file. Set `ANCHOR_NO_INCIDENT_PLANS=1` to disable.

`--run` is the default for `anchor work` (interactive **and** headless). Exit 0 **commit-preps** (tests + optional CHANGELOG nudge) and, on green, makes one product commit on `feature/<slug>` before parking in `review-needed/` unless `--no-finish`. Prep red leaves the plan in `in-progress/` (no commit, non-zero exit). `--no-commit` keeps apply-only. `--run` works the plan **one step at a time**. A step may use up to 6 attempts (`orchestrate.py --step-attempts`, `ANCHOR_WORK_STEP_ATTEMPTS`): two on one executor endpoint, then the next healthy one, and each retry is told what went wrong last time (the step's failing check output, the apply error, or an explore-only reply, which also adds the no-tools note). A step that still fails stops the run, so later steps never build on it. A request error or read timeout drops that endpoint for the rest of the run instead of being retried on it. The whole run, resumes included, shares one time budget (`ANCHOR_WORK_TIME_BUDGET` minutes, default 60): no attempt starts after it and each call's timeout is cut to what is left. Each step's result is saved under the worktree's `var/work-runs/<slug>.json`; running `anchor work <slug>` again skips steps that already applied and whose check still passes, and the record is cleared when the plan is parked. A run finishes cleanly only when every step is `ok`. When steps are left unverified, failed or not run, the work is commit-prepped and committed on `feature/<slug>` as `Partial run: …`, a `## Run report` (each step's status, attempts, endpoints and last check output) is appended to the plan, and the plan is parked in `review-needed/` with exit 0 and `result.flagged`. If a step failed or never ran, the CLI also files `.plans/bugs/work-incomplete-<slug>.local.md` with the same report and any Python tracebacks from the run (a later run appends to it); no `cli-fail-*` incident is filed. If nothing could be committed (no work, or red prep), the plan stays in `in-progress/` with a non-zero exit and the bug is still filed. An endpoint that refuses the plan as a poor fit is skipped for the next one (the run exits 2 only if every endpoint refuses); `failed-scope` and role violations stop at once and keep the old incident behaviour. No endpoint ever gets a third attempt at the same step, including on a rerun at the same commit; the step record is ignored once the branch has moved to another commit (for example after a reset or your own fix), and cleared by `anchor work --finish`. When a run kept nothing and every endpoint has used its attempts at the failed step, the CLI says so and suggests `anchor work <slug> --fresh-steps`, which forgets the record and gives every step and endpoint fresh attempts. A failed critic call after the steps ran is recorded as `critic skipped` instead of ending the run. `anchor watch --land` never lands a plan that carries a Run report; a person signs it off with `anchor review`. A clean later run removes the old Run report. A run that ends without the step driver's report (for example no healthy executor at start) **auto-resumes** up to 5 `orchestrate.py` invocations within the same time budget. `--no-resume` or `ANCHOR_WORK_RESUME=0` restores a single attempt. `--run` refuses to check out a different `feature/<slug>` in a per-agent worktree that still has uncommitted or untracked files (it names the dirty paths and leaves them intact); commit or discard them, then re-run. Empty `review-needed/` with integration ahead of mainline: `anchor review` exits 2 and names `anchor review --promote`. `--root` if cwd has no `.plans/`. Overlay nicks in the primary checkout `var/endpoints.local.yaml` apply when orchestrate `--worktree` is a linked worktree (home overlay, then primary `var/`, then worktree `var/` last). Skills (`/work`, `/review`, `/draft`) prefer
these verbs when `anchor` answered once this session.

Implementation: verb logic lives in `scripts/anchor_ops.py` (a typed operations
registry). `scripts/anchor_cli.py` is the terminal adapter — parser, prompts,
text/JSON rendering — reached through `scripts/anchor.py` (`bin/anchor`) when
the first argument is a verb. `anchor init` (and `anchor init <dir>`) is the
scaffolder selector — not a plan verb, and not listed in `anchor_ops.VERBS`.
Every other non-verb invocation is the scaffolder, including `anchor <dir>`
(compat). A project directory that happens to be named `plans`, `work`,
`review`, `draft`, or `init` is scaffolded as `./work` / `./init`. `anchor --help`
is the scaffolder; verb help is `anchor work --help` (etc.). Empty `anchor`
inside a project prints one line — already set up for Anchor, with the next
commands — and exits 0. When that project has an Anchor manifest and `--upgrade`
would change something (files to update or restore, new scaffold files, layout
moves), it adds a one-line summary — counting locally modified files the update
keeps — and on a terminal asks `Update <project> to the current scaffold now? [y/N]`:
yes runs the safe upgrade (`--upgrade --yes`, never `--force`); no, an empty
reply or end-of-input writes nothing; Ctrl-C exits 130. Without a terminal it
names the upgrade command and writes nothing, as it does when the project it
finds is outside the current git checkout (a linked worktree that resolves to
its primary checkout). `anchor init` in such a project
offers the same update on a terminal before refusing, unless `--yes` or
`--dry-run` is given; its refusal names the upgrade command. A project is a `.plans/` tree or an Anchor manifest in
the current folder or the nearest parent that has one, never above the current
git repository's root (when git cannot name that root, the search is not bounded
by it). A marker in your home folder counts only when you run `anchor` there. A
linked git worktree with an empty or missing `.plans/` reports its primary
checkout when that checkout's `.plans/` holds plans (a primary with only an
untracked manifest is not found from such a worktree). Outside any git repository a folder below an Anchor project is its own project, not a subfolder, whatever it holds: there bare `anchor` prints `inside the Anchor project at <parent>` and then offers `anchor init` as it does outside a project, and a flag-only scaffold such as `anchor --yes` is not refused there. Inside a git repository a folder is a subfolder of its project. `anchor work`, `plans` and `draft` still use the parent project. Outside a project on a
terminal it asks `Initialize it now? [y/N]`: yes runs the `anchor init` flow; no,
an empty reply, end-of-input or Ctrl-C (exit 130) writes nothing. Without a
terminal it never prompts or writes: it names `anchor init` and exits 2. A verb
plus a scaffolder-only flag (`--platform`, `--fleet`, …) still exits 2 and prints
``did you mean `anchor ./work …` to scaffold the directory?``.

`--delegate` / `--endpoint` read an endpoints YAML (`--registry`, default
`scripts/endpoints.yaml`) and resolve a canonical `name:` **or an overlay
nickname**. A machine-local overlay such as
`~/.config/anchor/endpoints.local.yaml` (or `var/endpoints.local.yaml`) holds
localhost Ollama, NVIDIA Build, and operator nicknames (`aliases`, `machine`,
`effort`). Duplicate names/aliases fail at load (`RegistryConflict`). Two
overlays that both define the same alias also fail. `anchor models nick`
writes only the overlay, never the shared registry. `--effort` on the CLI
still wins over a nickname default. Machine is a label, not a locality
flag. `anchor` loads a gitignored repo-root `.env`
(cwd, then this tree, then the primary git checkout when cwd is a linked
worktree; setdefault) before verbs run; Authorization is the first set of
`ANCHOR_API_KEY`, `NVIDIA_API_KEY`, `NGC_API_KEY`. Named-slug execute (and the `--run` alias) hands the claimed
plan to `orchestrate.py` with the same `--endpoint`/`--registry` used to claim
(omit them to use the default fleet file) and forwards `--worktree` to the
feature worktree (`var/worktrees/<agent-id>/`, never main/master/dev/develop).
That default `Fleet.pick` probes LAN rows
before chat and falls back to NVIDIA Build when the probe is live (see
`platforms/nvidia-build/BUILD.md`). `orchestrate.py --endpoint` is the first
executor try; remaining healthy executor-role endpoints are failover unless
`--no-failover`. Planner/critic stay on the full fleet. Highest listed Preferred
**tier** is a floor: swarm/`small` workers (and execute / `orchestrate.py`) refuse
mid-or-higher plans unless `--no-fit-check` / `--insist`. Preferred `small` alone
is tiny-ok. `orchestrate.py` applies unified diffs or whole-file fences
from the executor reply into `--worktree` before scope/verify. `work_once.py
--once --ensure-worktree` forwards `--worktree`; extra `-- --worktree <dir>`
still works. Footer-only replies do not write files.

Model calls through `Endpoint.chat` (including `--delegate` and `--run`)
append reasoning to the project `var/log/reasoning-YYYY-MM-DD.log`
(gitignored with the rest of `var/`). Set `ANCHOR_LOG_DIR` to relocate,
`ANCHOR_NO_REASONING_LOG=1` to disable, `ANCHOR_LOG_PROMPTS=1` to include
prompt bodies (local debug only). Each call also appends one JSON line to
`var/fleet-metrics/requests.jsonl` — endpoint, prompt characters and estimated
tokens, reply budget, request limit, elapsed seconds, each HTTP attempt's
status, outcome (`ok`, `empty`, `timeout`, `http-<code>`, `transport`, `error`,
`failed-budget`) — relocate with
`ANCHOR_REQUEST_LOG`, disable with `ANCHOR_NO_REQUEST_LOG=1`. A request whose
estimated prompt plus reply exceeds the endpoint's `max_context` (32,768 tokens
for a remote endpoint that declares none) gets a shorter reply budget, or is
not sent when less than 1,024 tokens (or the endpoint's
`min_completion_tokens`) would be left. Prompt size is estimated at 3
characters per token. Task transcripts remain
`var/task-transcripts/` — full executor replies, not the per-HTTP reasoning
field; each attempt's header carries that request's size, time and outcome. A refused reply changes no file. The built-in applier runs first, then
`git apply` on a scratch copy, used only when each hunk's old lines occur
exactly once. A reply whose edit cannot be applied is also kept, with the error,
as
`var/patches/<plan-slug>/s<step>-a<attempt>.{patch,err}` in the worktree (newest
10 per step; the directory ignores itself in Git).

## The rule for the split

A step is **deterministic** when its answer follows from files on disk, git and
the plan headers alone: pick, claim, lane moves, dependency and fit checks, the
merge gate. The CLI does those itself, **by calling the module that already owns
the rule**. It never re-derives lane priority, fit or `Depends on`:

| Rule | Owner the CLI calls |
|------|---------------------|
| where plans live, slugs, lane moves | `plan_store.py` |
| ready-lane priority, fit, `Depends on` | `plan_select.py` |
| claim, lease, heartbeat, finish, return | `plan_lease.py` (through `work_once.pick_claim_one` for a claim) |
| worker identity from tier, model, effort, endpoint | `work_once.resolve_worker` |
| the scoped merge gate | `merge_feature.run` |
| hold notes | `pending_merges.is_held` |

A step **needs a model** when its output is prose or judgment: writing a plan,
a critic pass, carrying out a plan's Steps. A step **needs an operator** when
doctrine requires a human answer given in this session. A flag can't supply
that answer, so the CLI has none that tries.

## Per verb

### `anchor plans`

| Part | Kind | Why |
|------|------|-----|
| list every lane (or `--lane`) with slug and title | deterministic | a directory read |
| `--board` | deterministic | one `plan_board.py --once` frame; JSON wraps that dump as `result.board` |

### `anchor work`

| Part | Kind | Why |
|------|------|-----|
| `--list`: ready plans with your fit and deps | deterministic | `plan_select.inventory` |
| `--next`: the plan a bare `anchor work` with the same flags would claim (same executor probe and picker; claims nothing), its `next.command` (repeating `--tier`, `--model`, `--effort`, `--endpoint`, `--registry`, `--agent-id`, `--no-fit-check`, and `--root` when it is not the current folder, so running it verbatim claims under the same lease identity), and `next.cannot_delegate` when no model can run it. With `--no-run` it neither probes nor derives a tier and names the `--no-run` claim. It takes no plan slug: a named plan is `anchor work <slug>` | deterministic | `work_once.bare_candidates` |
| claim (bare pick or named slug) | deterministic | `work_once.pick_claim_one`: the same pick, skip and lease rules as `work_once.py` |
| `--heartbeat`, `--finish` (→ `review-needed/`), `--return` | deterministic | `plan_lease`; only the lease holder may move its plan |
| carry out the plan's Steps | **model** | bare `anchor work` (or named slug) hands the plan to `orchestrate.py`; `--no-run` claims only |

`anchor work` has no merge. Interactive execute that exits 0 (and
`work_once --once` exit 0) moves the plan to `review-needed/` the same way
`--finish` does. `--no-finish` leaves the lease. Exit 2
never finishes. Landing work is `anchor review`'s job (or `/work`'s
culmination question inside a harness).

### `anchor review`

| Part | Kind | Why |
|------|------|-----|
| list `review-needed/` with hold notes | deterministic | directory read + `pending_merges.is_held` |
| the review package: branch, target, head, changed files, fast-forward? | deterministic | git, via `merge_feature` helpers |
| AI critic pass | **model** | interactive `anchor review <slug>` runs it (`--delegate` alias; `--no-delegate` skips; headless still pending). The package includes `git diff --stat` and `check_docs_sync.py` so the critic does not REVISE for missing logs |
| **Approve / Needs Work / Skip / Defer** | **operator** | the `/review` sign-off; never inferred |
| Approve after a critic verdict of REVISE, ESCALATE or unreadable | **operator** | a second, explicit "approve despite critic concerns?" yes; anything else leaves the plan in `review-needed/` |
| Needs Work: which ready lane, and the notes | **operator** | notes must be real; an empty answer counts as no answer |
| Defer: what blocks it | **operator** | same |
| Approve → merge | deterministic, **after** the answer | `merge_feature.run`; fast-forward only; integration branch only |
| lane move after the decision | deterministic | `plan_store.move` |

**Approve merges only by fast-forward.** A merge commit is a tree that neither
branch was prepped in, so it needs `/commit-prep`, which is a harness skill. The
CLI never stages one. It calls `merge_feature.run(..., ff_only=True)`, which
refuses a non-fast-forward before any conflict probe and checks again at the
moment of merging. So even if the integration branch moves while the operator is
deciding, nothing is staged and the checkout is restored. Either way it stops
with exit 3 and a pending `merge-commit` step that names `/review <slug>`.
A `feature/<slug>` that exists only as a remote-tracking branch also stops with
exit 3 (`local-branch`), because approving would otherwise archive the plan
without merging it. The gate gets the head **shown to the operator**
as `--expect-head`, so if the branch moved after they looked, the merge is
refused. Scope is everything they were shown. `main`/`master` is never a
target: `merge_feature` refuses mainline. A lane move is committed on the
light path (`git commit -m "Plans: …" -- <the moved plan>`) when `.plans/` is tracked.
Untracked trees (or `*.local.md`) note `lane move (untracked)` and commit
nothing. A merge in progress, or staged paths outside `.plans/`, refuse
without committing.

### `anchor draft`

| Part | Kind | Why |
|------|------|-----|
| `--list` drafts | deterministic | directory read |
| scaffold `drafts/<slug>` (`--local` for private) | deterministic | a header skeleton; refuses a slug already in use anywhere |
| write the Goal, Steps and Done when | **model** | pending `plan-prose`; `--delegate` asks the planner endpoint; a fenced or variant ATX `## Goal` / `## Steps` / `## Done when` is accepted, with one retry, then the skeleton is kept |
| `--promote <slug> --to bugs\|features` | deterministic | `plan_store.move`; `--to` wins |
| which ready lane, when `--to` is omitted | **inferred** | `Value:` / Goal/title keywords (`infer_ready_lane`); ask (TTY) or exit 3 if ambiguous |

The CLI edits no plan metadata. Priority, assignee and dependencies stay as
their authors wrote them. `--goal` only seeds the skeleton of a new draft.

### `anchor fleet-watch`

| Part | Kind | Why |
|------|------|-----|
| `--status`, `--list`, `--triage` | deterministic | wraps `fleet_watch.py`; fit/lease unchanged |
| `--once` | harness | one `work_once` pull |
| `--emit systemd\|cron` | harness | prints the same unit / crontab text as `fleet_watch.py`; does not write the host |
| `--write-dir` | **operator** | writes unit files into a directory; headless exits 3 and writes nothing |
| `--install-user` | **operator** | writes `~/.config/systemd/user`; headless (including `--yes` without a TTY) exits 3 and writes nothing |

`--worker tier=…,agent=…,interval=5m` defaults to event-driven units (`work_once --watch`, `Type=simple`) plus a oneshot poll timer as heartbeat. `watch=0` restores interval-only oneshot timers. `loop=watch` emits `anchor watch` instead (lifecycle daemon: pull + work + critic). Add `land=1` / `promote=1` / `release=1` / `push=1` on that spec only when those standing flags should be on the unit argv.

### `anchor models`

| Part | Kind | Why |
|------|------|-----|
| `list` (`--json`) | deterministic | merged registry + overlays: name, aliases, machine, model, effort, tier |
| `nick ALIAS --endpoint NAME [--machine …] [--effort …]` | deterministic | writes `endpoints.local.yaml`; refuses the shared registry |

`anchor work --endpoint lightning --list` is a good-fit list for that row’s tier once the nickname exists.

### `anchor watch`

| Part | Kind | Why |
|------|------|-----|
| `git fetch` + `merge --ff-only` of integration upstream | deterministic | skip (do not abort the tick) when not git, not mainline, tracked-dirty, no upstream, or non-ff; never `--force` |
| work one ready plan | **model** | `work.claim` with `--run` unless `--no-run` |
| critic one `review-needed/` plan | **model** | prefer the slug this tick parked; else the highest-priority plan no other watcher has claimed, plans not yet reviewed at their current head first |
| REVISE with actionable bullets | deterministic | Needs Work → `bugs/` (notes + light-path commit if tracked) |
| ACCEPT without `--land` | deterministic | leave in `review-needed/` |
| `--land` | standing auth | FF-merge ACCEPT only; never `--force-approve` |
| `--promote` | standing auth | empty queue + ahead → same FF as `review --promote`, no TTY |
| `--release` / `--push` | standing auth | `release.ship` gates unchanged; no tag when HEAD is already tagged or Unreleased has no top-level `-` / `*` bullet; an untagged `Release vX` commit is reported, and an unpushed one is pushed with `--push`; never `--force` push |

Default argv is pull + work + critic. `--land` / `--promote` / `--release` / `--push` are opt-in and documented as standing authorization on that argv (a systemd unit with those flags *is* the human decision). `--once` is one tick. The loop heartbeats every `--interval` seconds (default **600**) and also wakes on inotify of ready lanes plus `review-needed/`. `anchor --watch …` rewrites to this verb before the scaffolder runs. MCP does not expose watch land/promote/release.

**Protected branches.** `review --promote`, `watch --promote` and the release push never move or push a protected branch, and a plan lane move is not committed on a protected mainline: it stays on disk, reported as `refused-protected-branch`, to be committed on the integration branch. A branch is protected when `ANCHOR.yml` at the project root lists it under `branches.protected` (`branches:` / `  protected: [main]`), or when `origin` is on GitHub and its rules for that branch (read with `gh api`) block direct updates, force pushes, merge commits or require a pull request. `origin` counts as GitHub when its URL is on `github.com` or `www.github.com`, or, for an SSH alias (`git@gh-work:o/r` or `gh-work:o/r`) or a GitHub Enterprise host, when `gh repo view` in the project answers within 5 seconds with the same `owner/repo` as the origin URL (Enterprise rules are then read from that host). A local-path origin never runs `gh`. If `origin` is on GitHub but `gh` cannot answer (missing, signed out, offline, or only one of its two lookups, rulesets and classic protection, answered), `main` and `master` count as protected and the result says host rules were not checked; such a failed lookup is asked again next time, and only definite answers are remembered for the rest of the run. An empty-queue `anchor review`, which checks whether a squash-merged mainline is already promoted, waits at most 5 seconds per `gh` call. Only a `protected:` key directly under the top-level `branches:` counts; one nested deeper is ignored. `branches:` must be an indented mapping: an inline one (`branches: {…}`) is a configuration error, and a UTF-8 byte-order mark is accepted. A project with no GitHub `origin` and no `ANCHOR.yml` entry promotes exactly as before. On a protected mainline, `review --promote` asks `push` / `skip`; `push` pushes the integration branch (never forced, and never when the integration branch is itself protected: then nothing is pushed and the note says so) and prints `gh pr create --base <mainline> --head <integration>`. `watch --promote` pushes nothing and reports `skipped: protected` with that command. `anchor release` refuses a protected release base before writing anything (no version commit, tag or push) and names the integration branch to release from. Every base, given or defaulted, is read as the local branch it names (`HEAD`, `heads/main` and `refs/heads/main` all mean `main`), a protected checked-out branch is refused too, because the release commit lands there. `release --yes` refuses a base that names no local branch (a tag, a SHA, `origin/main`, a detached `HEAD`) before writing anything, because the release commit needs a branch; `release --push` alone pushes only the tag for such a base. Release pushes name each ref in full (`refs/heads/<base>`, `refs/tags/<tag>`), so a `remote.origin.push` mapping cannot send them to another branch. `watch --release` skips a protected base as `base-protected` (or `protection-config`, with the error, when `ANCHOR.yml` is malformed) and a detached `HEAD` as `base-not-a-branch`, and `release --dry-run` says a real run would refuse. A release tag already on `origin` counts as published when its base is protected, and the unpushed-release hint then names only `git push origin <tag>`. When the mainline is protected and its tree already equals integration's (a squash-merged pull request), there is nothing to promote. `python scripts/branch_protection.py <branch>` prints the answer and its source; nothing in Anchor changes the host's rules.

**Several watchers on one repository.** `anchor watch` can run in several terminals on one repository. Each running watcher holds its own agent id: without `--agent-id` it takes the first free of `anchor-$USER`, `anchor-$USER-2`, `anchor-$USER-3`, …, shown as `agent=` on the start line, so it gets its own worktree (`var/worktrees/<agent-id>/`) and code lands on the plan's own `feature/<slug>` branch. An explicit `--agent-id` that a running watcher already holds is refused. The id is held by an OS file lock under `<git-common-dir>/anchor-locks/watchers/` (`.plans/.locks/` outside git) that the kernel frees when the process dies, so a crashed watcher's id is free again at once. Git changes (pull, lane commits, branch and worktree creation, land, promote, release) run under one per-repository lock, `<git-common-dir>/anchor-locks/repo.lock`, shared by every worktree and never held during a model call; a watcher waits up to `ANCHOR_REPO_LOCK_TIMEOUT` seconds (default 60) for it, then logs the step as `busy` and retries next tick. A lane commit git refuses (for example a foreign `index.lock`, which anchor never deletes) is a note, not an exit; that plan's next lane commit picks the move up. Before a critic runs, the watcher claims the plan (a local lease on its `review-needed/` path, renewed while the critic runs and freed afterwards) and applies the verdict only while it still holds that claim, so no plan is reviewed by two watchers at once. A second land, promote or release attempt re-checks under the lock and reports a skip. The work lease is renewed while a run is active. When a run fails before producing any work (no commit and a clean worktree), the plan returns to its ready lane, at most twice; otherwise it stays in `in-progress/` and the line names the recover command, `anchor work <slug> --agent-id <id>`. Every watcher logs, once, an `in-progress/` plan whose watcher is no longer running, with the same command.

## Two modes, one code path

| | Interactive | Non-interactive |
|---|---|---|
| Chosen when | stdin **and** stdout are terminals, and nothing below applies | `--non-interactive`, `ANCHOR_NONINTERACTIVE=1`, stdin or stdout not a terminal, stdin closed or uninspectable |
| Prompts | yes, through one prompter | **never**: the prompter raises instead of reading |
| Output | text (or `--json`) | always JSON |
| A step that needs an operator | asks it | exit **3**, naming the answer in `pending` |
| A step that needs a model | `--run` starts orchestrate; `--delegate` runs critic/planner; `--no-run` / `--no-delegate` lists it in `pending` | same: `--run` and `--delegate` start a model; when `--run` finds no model (no registry, no reachable executor, unknown `--endpoint`) it exits **4** `cannot delegate: …` before claiming, with a `harness` step in `pending` |
| Merge | only after Approve, through the gate | **never** unless `--approve` (or sibling flags); no decision flag is exit 3 |

Any doubt about the environment resolves to non-interactive. That direction cannot
ask or merge on a guess. `--run` and `--delegate` still start a model (orchestrate /
critic / planner). `--no-run` claims only. Headless Approve stays exit 3 unless a
decision flag is supplied.

## Output contract

Every verb emits one JSON object with `--json`, and always when headless:

```json
{
  "schema_version": 1,
  "verb": "review",
  "action": "review",
  "mode": "non-interactive",
  "exit_code": 3,
  "ok": false,
  "result": {"plan": "review-needed/foo.md", "branch": "feature/foo", "...": "..."},
  "pending": [
    {"step": "critic", "needs": "model", "detail": "..."},
    {"step": "review-decision", "needs": "operator", "detail": "..."}
  ],
  "notes": [],
  "error": null
}
```

`needs` is one of `model`, `operator`, `harness`. `pending` can be non-empty on
exit 0. It then lists the next steps (for example `execute` after a claim);
this run did not stop for them.

| Exit | Meaning |
|------|---------|
| 0 | done |
| 1 | nothing to do (empty list, nothing claimable) |
| 2 | usage or hard error (no `.plans/`, not the lease holder, slug in use, refused merge) |
| 3 | stopped: an operator answer, or a harness-only step, is required. See `pending` |

## Delegation

`--delegate [ENDPOINT]` sends one judgment step through `anchor_client.py` to an
endpoint in `endpoints.yaml` (`--registry`, default `scripts/endpoints.yaml`).
The bare flag takes the first endpoint for the step's role (`critic` for review,
`planner` for draft), using the registry's own `roles:` routing. Model quirks
stay in `anchor_client.py`. Delegation always either happens or says why it
didn't: no registry, no endpoints, no endpoint by that name, a missing
`requests`/`pyyaml`, a failed call, or a headless run. It is never skipped
silently.

## Where plans live: `plan_store`

The CLI and every workflow script reach `.plans/` through `scripts/plan_store.py`.
Callers see lanes, slugs and `rel` strings (`<lane>/<name>`), never a file
extension, a glob, or whether a plan is a file or a directory. Today's layout is
one `<slug>.md` / `<slug>.local.md` file per plan. `tests/test_plan_store.py`
runs the unchanged callers against a second, folder-per-plan layout to show
that a layout change stays inside that module.

## Command reference

Generated from the parser (`COLUMNS=80 anchor <verb> --help`); `tests/test_anchor_cli.py` fails if this section and `--help` disagree.

### `anchor plans`

```text
usage: anchor plans [-h] [--root ROOT] [--json] [--non-interactive]
                    [--lane LANE] [--board]

options:
  -h, --help         show this help message and exit
  --root ROOT        project root containing .plans/ (default: cwd)
  --json             machine-readable output (schema_version 1)
  --non-interactive  never prompt; JSON output; stop with exit 3 where an
                     answer is needed
  --lane LANE        only this lane (repeatable)
  --board            hand off to plan_board (one frame)
```

### `anchor work`

```text
usage: anchor work [-h] [--root ROOT] [--json] [--non-interactive] [--list]
                   [--next] [--agent-id AGENT_ID] [--tier TIER]
                   [--model MODEL] [--effort EFFORT] [--endpoint ENDPOINT]
                   [--registry REGISTRY] [--no-fit-check] [--run] [--no-run]
                   [--no-finish] [--no-commit] [--no-resume] [--fresh-steps]
                   [--heartbeat SLUG] [--finish SLUG] [--return SLUG]
                   [slug]

positional arguments:
  slug                 claim this plan (default: highest-priority fit)

options:
  -h, --help           show this help message and exit
  --root ROOT          project root containing .plans/ (default: cwd)
  --json               machine-readable output (schema_version 1)
  --non-interactive    never prompt; JSON output; stop with exit 3 where an
                       answer is needed
  --list               ready plans with your fit; claim nothing
  --next               the plan a bare `anchor work` with these flags would
                       claim, and the command; claims nothing (probes the
                       fleet like a run)
  --agent-id AGENT_ID  lease identity (default: anchor-$USER)
  --tier TIER          your fit tier: small|mid|reasoner|frontier
  --model MODEL        your model name, for Preferred-models matching
  --effort EFFORT      current reasoning effort. Grok map (low->mid,
                       medium/high->reasoner, xhigh->frontier) applies only
                       when --model (or the endpoint's model) is a Grok name,
                       e.g. --model 'Grok 4.6'; without a Grok --model effort
                       is ignored for fit and --tier is used
  --endpoint ENDPOINT  take model+tier from this registry endpoint
  --registry REGISTRY  endpoints.yaml for --endpoint
  --no-fit-check       ignore Preferred models
  --run                execute after claim (default); kept as an explicit
                       alias
  --no-run             claim only; do not start orchestrate.py
  --no-finish          with --run, leave the plan in in-progress/ even when
                       orchestrate exits 0
  --no-commit          with --run, skip commit-prep + feature-branch commit
  --no-resume          do not retry orchestrate after FORMAT/NOOP or remote
                       give-up (also ANCHOR_WORK_RESUME=0)
  --fresh-steps        with --run, forget the steps an earlier run recorded at
                       this commit and give every step and endpoint fresh
                       attempts
  --heartbeat SLUG     extend your lease on SLUG
  --finish SLUG        your in-progress SLUG → review-needed/
  --return SLUG        release your in-progress SLUG back to its ready lane
```

### `anchor review`

```text
usage: anchor review [-h] [--root ROOT] [--json] [--non-interactive] [--list]
                     [--promote] [--delegate [ENDPOINT]] [--no-delegate]
                     [--registry REGISTRY]
                     [slug]

positional arguments:
  slug                  review this plan (default: highest-priority in review-
                        needed/)

options:
  -h, --help            show this help message and exit
  --root ROOT           project root containing .plans/ (default: cwd)
  --json                machine-readable output (schema_version 1)
  --non-interactive     never prompt; JSON output; stop with exit 3 where an
                        answer is needed
  --list                list review-needed plans
  --promote             promote integration → mainline when the review queue
                        is empty
  --delegate [ENDPOINT]
                        send the judgment step to ENDPOINT from the registry
                        (bare flag: first endpoint for the 'critic' role;
                        critic/planner also run headless); alias of the
                        default critic
  --no-delegate         skip the critic chat (package + operator decision
                        only)
  --registry REGISTRY   endpoints.yaml (default: scripts/endpoints.yaml)
```

### `anchor draft`

```text
usage: anchor draft [-h] [--root ROOT] [--json] [--non-interactive] [--list]
                    [--title TITLE] [--goal GOAL] [--local] [--shared]
                    [--promote SLUG] [--to {bugs,features}]
                    [--delegate [ENDPOINT]] [--no-delegate]
                    [--registry REGISTRY]
                    [words ...]

positional arguments:
  words                 brief (spaces ok) or existing slug; kebab slug is
                        derived

options:
  -h, --help            show this help message and exit
  --root ROOT           project root containing .plans/ (default: cwd)
  --json                machine-readable output (schema_version 1)
  --non-interactive     never prompt; JSON output; stop with exit 3 where an
                        answer is needed
  --list                list drafts
  --title TITLE         plan title (default: the slug)
  --goal GOAL           one-paragraph Goal to seed the draft
  --local               private *.local.md (default)
  --shared              tracked drafts/<slug>.md instead of .local.md
  --promote SLUG        move drafts/SLUG to a ready lane
  --to {bugs,features}  with --promote: the ready lane
  --delegate [ENDPOINT]
                        send the judgment step to ENDPOINT from the registry
                        (bare flag: first endpoint for the 'planner' role;
                        critic/planner also run headless); alias of the
                        default critic
  --no-delegate         skip the critic chat (package + operator decision
                        only)
  --registry REGISTRY   endpoints.yaml (default: scripts/endpoints.yaml)
```

### `anchor fleet-watch`

```text
usage: anchor fleet-watch [-h] [--root ROOT] [--json] [--non-interactive]
                          [--project PROJECT] [--status] [--list] [--once]
                          [--triage] [--emit {systemd,cron,both}]
                          [--install-user] [--yes] [--worker SPEC]
                          [--tier TIER] [--agent-id AGENT_ID]
                          [--endpoint ENDPOINT] [--model MODEL]
                          [--registry REGISTRY] [--run] [--load-watcher]
                          [--write-dir WRITE_DIR] [--python PYTHON]

options:
  -h, --help            show this help message and exit
  --root ROOT           project root containing .plans/ (default: cwd)
  --json                machine-readable output (schema_version 1)
  --non-interactive     never prompt; JSON output; stop with exit 3 where an
                        answer is needed
  --project PROJECT     project root (alias of --root)
  --status              inspect .plans/ and installed timers
  --list                work_once --list for this project
  --once                work_once --once (one pull)
  --triage              mechanical take/skip/reject
  --emit {systemd,cron,both}
                        print unit files / crontab lines (does not install)
  --install-user        write systemd user units (interactive operator only)
  --yes                 with --install-user, skip the confirm (still requires
                        a TTY)
  --worker SPEC         tier=mid,agent=id,interval=5m[,watch=0][,loop=watch]
                        (repeatable)
  --tier TIER           for --list/--once/--triage
  --agent-id AGENT_ID   for --list/--once/--triage
  --endpoint ENDPOINT   registry endpoint for --list/--once
  --model MODEL         model name for --list/--once
  --registry REGISTRY   endpoints.yaml for --endpoint
  --run                 with --once, execute (omit to pass --no-run to
                        work_once)
  --load-watcher        also emit the inference_load --watch unit
  --write-dir WRITE_DIR
                        write emitted units into this directory (interactive
                        operator only)
  --python PYTHON       interpreter for ExecStart
```

### `anchor models`

```text
usage: anchor models [-h] [--root ROOT] [--json] [--non-interactive]
                     [--endpoint ENDPOINT] [--machine MACHINE]
                     [--effort EFFORT] [--overlay OVERLAY]
                     [--registry REGISTRY] [--list]
                     [{list,nick}] [alias]

positional arguments:
  {list,nick}
  alias                with nick: the short name

options:
  -h, --help           show this help message and exit
  --root ROOT          project root containing .plans/ (default: cwd)
  --json               machine-readable output (schema_version 1)
  --non-interactive    never prompt; JSON output; stop with exit 3 where an
                       answer is needed
  --endpoint ENDPOINT  canonical registry name to nickname
  --machine MACHINE    operator machine label (flippy, rack, …)
  --effort EFFORT      default reasoning effort for this nickname
  --overlay OVERLAY    write nicknames here (default:
                       ~/.config/anchor/endpoints.local.yaml)
  --registry REGISTRY  shared endpoints.yaml to resolve --endpoint
  --list               same as `models list`
```

### `anchor release --help`

```text
usage: anchor release [-h] [--root ROOT] [--json] [--non-interactive]
                      [--dry-run] [--yes] [--push] [--base BASE]
                      [--since DAYS] [--all-pending] [--skip-review]
                      [--force-omit-finished] [--force-tag]
                      [--bump {patch,minor,major}] [--tag TAG]
                      [--delegate [ENDPOINT]] [--no-delegate]
                      [--registry REGISTRY]

options:
  -h, --help            show this help message and exit
  --root ROOT           project root containing .plans/ (default: cwd)
  --json                machine-readable output (schema_version 1)
  --non-interactive     never prompt; JSON output; stop with exit 3 where an
                        answer is needed
  --dry-run             print the report and suggested tag; do not write git
  --yes                 TTY: fold CHANGELOG, bump pyproject, annotated tag (no
                        push)
  --push                TTY: git push the release base and tag (never --force)
  --base BASE           release base branch (default: dev, else main)
  --since DAYS          recency window in days (default 30)
  --all-pending         list every branch ahead of its merge target
  --skip-review         skip the plan-diff critic (warns)
  --force-omit-finished
                        tag even if completed/review-needed work is still off-
                        base
  --force-tag           tag even if plan-diff is HOLD
  --bump {patch,minor,major}
                        semver bump when --tag is omitted
  --tag TAG             exact tag name (must match the repo scheme)
  --delegate [ENDPOINT]
                        send the judgment step to ENDPOINT from the registry
                        (bare flag: first endpoint for the 'critic' role;
                        critic/planner also run headless); alias of the
                        default critic
  --no-delegate         skip the critic chat (package + operator decision
                        only)
  --registry REGISTRY   endpoints.yaml (default: scripts/endpoints.yaml)
```

### `anchor review --help`

```text
usage: anchor review [-h] [--root ROOT] [--json] [--non-interactive] [--list]
                     [--promote] [--approve | --needs-work | --skip | --defer]
                     [--force-approve] [--critic-passes N] [--notes NOTES]
                     [--to {bugs,features}] [--delegate [ENDPOINT]]
                     [--no-delegate] [--registry REGISTRY]
                     [slug]

positional arguments:
  slug                  review this plan (default: highest-priority in review-
                        needed/)

options:
  -h, --help            show this help message and exit
  --root ROOT           project root containing .plans/ (default: cwd)
  --json                machine-readable output (schema_version 1)
  --non-interactive     never prompt; JSON output; stop with exit 3 where an
                        answer is needed
  --list                list review-needed plans
  --promote             promote integration → mainline when the review queue
                        is empty
  --approve             survey Approve: FF-merge feature → integration and
                        archive
  --needs-work          return the plan to bugs/ or features/
  --skip                leave the plan in review-needed/
  --defer               move the plan to blocked/
  --force-approve       with --approve: merge even if the critic is
                        REVISE/UNKNOWN/ESCALATE
  --critic-passes N     independent critic chats to merge (default 2; 1 skips
                        confirmation)
  --notes NOTES         with --needs-work or --defer: required notes
  --to {bugs,features}  with --needs-work: ready lane (default: bugs)
  --delegate [ENDPOINT]
                        send the judgment step to ENDPOINT from the registry
                        (bare flag: first endpoint for the 'critic' role;
                        critic/planner also run headless); alias of the
                        default critic
  --no-delegate         skip the critic chat (package + operator decision
                        only)
  --registry REGISTRY   endpoints.yaml (default: scripts/endpoints.yaml)
```

### `anchor watch`

```text
usage: anchor watch [-h] [--root ROOT] [--json] [--non-interactive]
                    [--interval SEC] [--once] [--quiet] [--endpoint ENDPOINT]
                    [--registry REGISTRY] [--agent-id AGENT_ID] [--land]
                    [--promote] [--release] [--push] [--no-run]
                    [--watch-cycles N] [--delegate [ENDPOINT]]
                    [--critic-passes N]

options:
  -h, --help            show this help message and exit
  --root ROOT           project root containing .plans/ (default: cwd)
  --json                machine-readable output (schema_version 1)
  --non-interactive     never prompt; JSON output; stop with exit 3 where an
                        answer is needed
  --interval SEC        heartbeat seconds (default 600)
  --once                one tick then exit (no loop)
  --quiet               no [watch] status lines (stderr; stdout in an
                        interactive terminal without --json)
  --endpoint ENDPOINT   registry endpoint for work/critic
  --registry REGISTRY   endpoints.yaml (default: scripts/endpoints.yaml)
  --agent-id AGENT_ID   lease identity (default: anchor-$USER, or
                        anchor-$USER-N while another watcher runs as it)
  --land                FF-merge critic ACCEPT to local integration
  --promote             empty review-needed/ + ahead: FF integration →
                        mainline
  --release             standing auth for release.ship (existing gates still
                        apply)
  --push                with --release: push the tag (never --force)
  --no-run              skip work; pull + critic only
  --watch-cycles N      stop after N loop ticks (tests)
  --delegate [ENDPOINT]
                        critic endpoint (default: --endpoint or auto)
  --critic-passes N     independent critic chats (default 2)

critic only; pass --land to FF-merge ACCEPT. `anchor --watch` is this verb.
Default interval 600s.
```
