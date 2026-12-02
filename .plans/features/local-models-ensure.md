# Plan: `/local-models-ensure` — make the declared local inference actually true here

- **Value:** medium
- **Priority:** P2
- **Slug:** local-models-ensure
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** local-models-config
- **Release:** local-inference-optimizations

## Refresh 2026-12-01
- Read/write models through the `model-catalog-research` query interface once it exists; until then keep the existing autowire confirm gate. Do not add a second model list beside `fit_device.CATALOG` / `endpoints.yaml`.
- Land `local-models-scaffold-under-dot-anchor` first so the file paths this plan references are final. Chain: `anchor-local-models-cli` → `local-models-config` → this plan.

## Progress
- [ ] Step 1: Doctrine — converge-to-declaration, and the amended no-silent-install rule
- [ ] Step 2: Drift detection — `--check` compares declaration against this machine
- [ ] Step 3: `scripts/local_install.py --plan` emits preflight + ordered command list
- [ ] Step 4: Per-profile runner/weights matrix inside that helper
- [ ] Step 5: Execution loop — per-command confirm, named target machine, stop on first failure
- [ ] Step 6: Verify a **serving** endpoint, then register it in `endpoints.yaml`
- [ ] Step 7: Scaffold wiring + Grok mirror
- [ ] Step 8: Docs + CHANGELOG + `/commit-prep`
- [ ] Done when holds

## Goal
Read the project's local-inference declaration, report how this machine differs
from it, and — on confirmation — close the gap: fetch the runner, pull the
declared weights, verify a serving endpoint, and register it. Idempotent: on a
machine that already satisfies the declaration it changes nothing and says so.

## Why "ensure" rather than "install"

The command's job is **convergence toward a declared state**, not a one-shot
install. That framing buys three things an install script does not have:

- **A no-op is a valid, expected outcome.** Re-running on a satisfied machine is
  the common case, not a misuse.
- **`--check` is meaningful on its own** — "does this machine meet what the
  project declared?" is a question worth answering without changing anything, and
  it is the hook a watcher or a `/work` preflight can use later.
- **Partial states are first-class.** Runner present, weights missing, server
  down — each is a specific drift with a specific next command, not an
  undifferentiated failure.

`/local-models-config` decided *what should be true*. This decides *what is true*
and offers to fix the difference.

## Context read
- `.plans/drafts/local-models-config.local.md` — the producer. Its Step 2 schema
  (`version`, `host_fingerprint`, `derived_at`, per-tier model entries with
  runner + placement) is what this command parses; its C3 ("declared ≠ available")
  is precisely the gap this command exists to close
- `platforms/grok-build/skills/local-models/SKILL.md` §4 — the current flat rule
  ("Never `pip install vllm` / download multi-GB weights without user
  confirmation") and §6 ("Do not install runners or download weights"). This plan
  amends the prohibition into a **confirmed, preflighted** action; the
  confirmation requirement survives intact. §3's link bank already holds the URLs
  the command matrix needs
- `scripts/fit_device.py` — prints, per profile, a runner install blurb, a launch
  command, and an `endpoints.yaml` stanza with catalog quirks. **The command
  matrix largely exists here as prose**; Step 3/4 is mostly emitting it as data
- Live probe on this host (2026-07-31): profile `wsl-host-cpu`, executor placement
  `windows-host`, `powershell.exe` reachable from the guest, no runner on either
  side, ~8.6 GB budget, best fit `qwen3-8b`. This drives C2 — the install target
  was **not the machine the agent runs on**
- `.claude/commands/install-anchor.md:2,18,34` — the repo's install posture:
  user-local, **no sudo by default**, never clobber a foreign install. Inherited
- `hardware/personal-devices/configs/serve-apple-silicon.sh`, `serve-cuda.sh` —
  existing serve wrappers to hand off to on Mac/CUDA instead of hand-rolled
  launch lines
- `scripts/endpoints.yaml` — registration target: `endpoints:` entries with
  name/tier/`base_url`/model/quirks. Written **here**, after verification, because
  `local-models-config`'s C2 keeps the registry out of the declaring command
- `scripts/anchor.py:207,225` — scaffold copy lists; a new command must be added
  or it never reaches a project
- `.plans/drafts/anchor-local-models-cli.local.md` — host verdict surface;
  consumed indirectly (via the declaration), not called directly

## Dependencies (how to fill)
Inventoried all lanes. **Hard** dependency on `local-models-config`: this command
has nothing to converge to without the declaration, and coding against a schema
that does not exist yet means writing it twice. `anchor-local-models-cli` is
upstream of the declaration, so it is transitively satisfied and not listed again.
`local-models-nudge` only adds a footer line pointing at `/local-models`.
`deferred-fleet-catalogs` and `project-fleet-memory` concern registry *content*,
not acquisition or liveness. `none` beyond the config plan.

## Constraints

### C1 — Confirmation per mutating command; a read-only run is free
`--check` and `--dry-run` install nothing, download nothing, write nothing, and
need no confirmation. Once the operator opts into converging, each **mutating**
command is shown and confirmed **individually** — one up-front "install
everything?" is not sufficient consent for a package-manager install plus a 6 GB
download plus a config write. Read-only probes (`ollama list`, `df`, health
`curl`) run silently.

### C2 — Name the target machine, every time
**The non-obvious failure mode.** On WSL2 — the profile this repo's own operator
runs — the correct target is the **Windows host**, reachable from the guest via
`powershell.exe`. The agent can therefore mutate a machine it is not running on,
and an operator skimming a normal-looking shell command will not register that.
Every command is presented with an explicit target (`[Windows host]` /
`[WSL guest]` / `[this machine]`), and the confirmation names that target.
Anything needing **admin/UAC or sudo** is **printed for the operator to run**,
never executed by the agent.

### C3 — Preflight before the first byte
Before any pull: free disk on the **target volume**, declared weight size,
existing runner detection, port availability, and — for split guest/host setups —
whether the guest can reach the host URL at all. A failed preflight refuses with
the shortfall **in numbers**. On WSL, weights land on the host or the Linux
filesystem, never `/mnt/c` from the guest.

### C4 — Idempotent and resumable
A satisfied machine yields "nothing to do" and zero mutations. An interrupted pull
leaves the operator the exact resume command. Nothing already on disk is silently
re-downloaded. Running this twice in a row must be indistinguishable from running
it once.

### C5 — "Ensured" means a verified serving endpoint
`ollama pull` exiting 0 is not the deliverable. Convergence is complete only when
a health call **and a tiny real completion** succeed against the declared URL
*from the environment Anchor runs in* — on WSL, from the guest against the host.
Anything less is reported as an honest partial with the next command stated.

### C6 — Converges the declaration; does not amend it, does not route
If the declaration cannot be satisfied on this machine (host fingerprint differs,
budget too small, placement impossible), this command **reports and stops** — it
does not quietly pick a smaller model and it does not rewrite the declaration.
Re-deciding is `/local-models-config`'s job; this command sends the operator
there. It also never touches routing, model priority, or `Preferred models`.

### C7 — One implementation of the command matrix
Per-profile install commands live in the helper, not duplicated in prose across
two skill bodies. Two markdown copies of a command matrix drift, and a drifted
install command is a broken machine rather than a stale sentence.

## Conventions
Python 3.10+, stdlib only, matching `fit_device.py`'s style. JSON out for the
command body to consume; human-readable text for direct CLI use. Dual surface
(`platforms/claude-code/commands/` + `platforms/grok-build/skills/`) sharing one
body. Docs pages mirror repo files.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Doctrine: `/local-models-ensure` reads the declaration and converges. State C1/C2/C6 verbatim in the body. Amend the existing skill's §4 so the rule reads "confirmed, preflighted install is allowed; silent install is not" — the flat prohibition must not sit next to a command whose whole job is installing | `platforms/grok-build/skills/local-models/SKILL.md`, new command body | Doctrine contains the per-command confirm rule, the named-target rule, and the no-amend rule; the old prohibition no longer contradicts the new command | mid |
| 2 | **Drift detection** (`--check`, no mutations): parse the declaration, compare against this machine — fingerprint match?, runner present?, weights present?, server listening?, endpoint reachable from here?, model actually served matches declared? Emit a per-item satisfied/missing report and a **non-zero exit on drift** so a watcher or preflight can consume it later | `scripts/local_install.py` (new), command body | On this host: reports fingerprint match, runner missing, weights missing, not serving — and mutates nothing; exit code differs between satisfied and drifted | mid |
| 3 | `--plan` mode of the same helper: preflight results (free disk on target volume, declared weight size, port free, guest→host reachability) plus an **ordered command list**, each entry carrying `target` (`windows-host`/`wsl-guest`/`this-machine`), `mutating`, `needs_admin`, `why`. Plans only — never executes | `scripts/local_install.py` | `--plan` on this WSL host emits `target: windows-host` for runner + pull; JSON round-trips; nothing is executed | mid |
| 4 | Fill the per-profile matrix inside the helper, sourced from `fit_device.py`'s existing blurbs so the two agree: `windows-host` (Ollama for Windows via `powershell.exe`), `macos` (brew llama.cpp / MLX → `configs/serve-apple-silicon.sh`), `linux-cuda` (→ `configs/serve-cuda.sh`), `linux-cpu`, `wsl-guest-fallback`. Weight id and launch line come from the declaration + catalog, not hardcoded per profile | `scripts/local_install.py`, shared catalog access in `scripts/fit_device.py` | Each profile yields a runnable ordered list; Mac/CUDA hand off to existing `configs/` scripts; no duplicated catalog table | mid |
| 5 | Execution loop: present the preflight verdict, then walk the list — echo `[target] command`, confirm, run, stream output, **stop at the first failure** with the failing command, its output, and the next action. Admin-flagged entries are printed, never run. A failed preflight refuses the whole path, quoting the shortfall | both command bodies | Simulated preflight failure aborts before any download; simulated mid-list failure stops rather than continuing; admin-flagged commands are never executed | mid |
| 6 | Verify + register: health call **and** a tiny completion against the declared URL from the Anchor environment; only then append the `fit_device.py` stanza — tier and quirks from the declaration — to `scripts/endpoints.yaml` (or the project registry when scaffolded). An existing entry is diffed, never clobbered; declining registration leaves the file byte-identical | both command bodies, `scripts/endpoints.yaml` (runtime target) | Endpoint answers a real completion before anything is written; declining writes nothing; existing entry produces a diff; registered tier matches the declaration | mid |
| 7 | Scaffold wiring: add the command to `anchor.py`'s copy lists for both platforms; mirror the body to the Grok surface | `scripts/anchor.py:207,225`, `platforms/grok-build/skills/local-models-ensure/SKILL.md` (new) | `anchor <tmpdir>` produces the command on both platforms; body diff shows no divergence beyond frontmatter | mid |
| 8 | Docs: new `docs/docs/skills/local-models-ensure.md` with the three-command table, `--check` semantics and exit codes, and the target-machine rule; cross-link from the other two skill pages; `docs/docs/tooling/scripts.md` picks up the helper; CHANGELOG under Added; blog only if `/commit-prep` says so | `docs/docs/skills/*.md`, `docs/docs/tooling/scripts.md`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py` clean; `npm run build` in `docs/` clean; `/commit-prep` green | mid |

## Risks
- **An agent installing software on a machine it is not running on** — the WSL→
  Windows case is the *default* here, not an edge case → C2's named target plus
  per-command confirmation. This is the one failure that costs trust rather than
  time.
- **A 6 GB download onto a full disk** → C3 preflight with numbers; refuse, don't
  warn.
- **Half-converged state** — runner present, weights missing, nothing serving →
  C5's definition plus Step 5's stop-at-first-failure; a partial is reported as a
  partial with the resume command.
- **Silently "fixing" an unsatisfiable declaration** by picking a smaller model →
  C6. That is a config decision wearing an install command's clothes.
- **Prose command matrices drifting** between surfaces or against `fit_device.py`
  → C7 and Step 4's shared catalog access.
- **Upstream install commands rotting** (winget IDs, brew formulae, Ollama URLs)
  → one helper means one edit; prefer official installers over scraped URLs.
- **Consent fatigue** — per-command confirmation on a long list invites blind
  yessing → keep the mutating list short (runner, pull, serve), group read-only
  probes silently, never pad it.
- **Schema skew** — an `ensure` older or newer than the declaration's `version` →
  read the version field and refuse clearly on mismatch rather than
  misinterpreting fields.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- **Any proposal to run an admin/sudo install non-interactively, or to drop
  per-command confirmation for speed** → stop and ask; that inverts C1/C2
- **Any proposal to have this rewrite the declaration or change routing** → stop
  and ask; that inverts C6 and collapses the three-command split
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- `/local-models-ensure` exists on both platform surfaces, is copied into
  scaffolded projects, and reads the `local-models-config` declaration
- `--check` reports per-item drift, mutates nothing, and exits non-zero on drift
- Accepting convergence actually installs the runner and pulls the declared
  weights
- Every mutating command is shown with its target machine and confirmed
  individually; admin/sudo commands are printed, never executed
- Preflight refuses insufficient disk with the shortfall in numbers
- A machine that already satisfies the declaration reports "nothing to do" and
  performs zero mutations; two consecutive runs are indistinguishable from one
- Convergence is reported complete only after a health call **and** a tiny
  completion succeed from the Anchor environment
- Registration into `endpoints.yaml` is confirmed, tier-correct, diffed against an
  existing entry, and skippable without touching the file
- An unsatisfiable declaration is reported and sent back to
  `/local-models-config`; this command never amends it and never routes
- Grok mirror matches; docs sync + build clean; `/commit-prep` green

---

## Result
_(filled by executor)_

## How to verify
_(filled by executor)_

## Deferred / concerns
- **Restart survival** — a served model does not come back after reboot. A
  service/launchd/Task Scheduler unit is real work and belongs with the
  `fleet-watch` durability family. Until then the report must state the manual
  restart command.
- **Uninstall / reclaim disk** — nothing here removes weights an operator no
  longer wants. `--remove` is the obvious sequel; at minimum the docs should say
  where weights live per profile.
- **`--check` as a `/work` preflight** — the exit-code contract is designed to
  make this possible, but wiring it into `/work` or a watcher changes execution
  behavior and needs its own plan.
- **Non-WSL cross-machine convergence** (installing onto a LAN box over SSH) is a
  far larger consent surface than `powershell.exe` on the same physical machine.
  Not attempted; the WSL host case works because it is the same hardware the
  operator is sitting at.
- **Auto-consuming the endpoint for routing** — excluded under C6 and the natural
  plan after this one lands.
- **Confirmed-stack autowire** (`.plans/features/local-models-confirmed-stack-autowire.local.md`)
  — when Ollama+fit model already answer from the guest, `/local-models` may
  machine-local-wire a consumer *before* this ensure pipeline ships. Share one
  register helper long-term (ensure C7 / autowire C6). Soft-coord; do not block
  ensure on autowire.
- **Memory-safe default** (`.plans/features/local-models-memory-safe-default.local.md`)
  — when pulling/registering, prefer default-for-wire (e.g. 4B) over max-fit (8B)
  on personal devices unless the operator opts up; avoid OOM as the first-run
  experience.
- **WSL reachable URL + Qwen empty `content` + bare Aider `.env`** bugs in
  `.plans/bugs/` — `wsl-ollama-reachable-base-url`,
  `qwen3-openai-empty-content-thinking`, `aider-wsl-ollama-api-base-env` — ensure’s
  completion probe and any Aider-oriented consumer wire will false-fail or leave
  `aider` Connection-refused until those land.
