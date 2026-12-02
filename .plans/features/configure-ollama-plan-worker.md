# Plan: Configure CLI so Ollama models can work `.plans`

<!-- Path is authoritative — no Lane:/Status: in this file.
     Private draft (*.local.md); promote via /draft --promote when ready. -->

- **Value:** high
- **Priority:** P2
- **Slug:** configure-ollama-plan-worker
- **Preferred models:** small, mid
- **Assignee:** human
- **Depends on:** none
- **Release:** local-inference-optimizations
- **Soft coord:** `aider-wsl-ollama-api-base-env`, `wsl-ollama-reachable-base-url`,
  `local-drone-work-and-daemon` (productized drone docs/templates — this plan
  stays the **human** checklist on the current host — **confirmed 2026-11-01:
  leave as Assignee human; not Harness/CLI work**), `aider-anchor-skills-bridge`
  (interactive `/work` in Aider; daemon remains `work_once` / fleet_watch here)

## Progress
- [ ] Step 1: Confirm Ollama reachable + models loaded
- [ ] Step 2: Keep machine-local registry correct after reboot
- [ ] Step 3: Smoke `work_once` print-only / list fit
- [ ] Step 4: Run one plan once with Ollama endpoint
- [ ] Step 5: Optional durable watcher (fleet_watch / systemd)
- [ ] Step 6: Document personal reboot checklist
- [ ] Done when holds

## Goal

**You (the operator)** finish wiring this host so a **CLI command** (existing Anchor `work_once.py` / optional `fleet_watch.py` timer) can claim fit-appropriate ready plans and dispatch them through **Ollama** (`qwen3:4b` / `qwen3:8b` or successors) — without needing Cursor or a cloud agent for thin swarm work.

## Context read

### Already in place on this machine (2026-08-12 session)

| Piece | Status |
|-------|--------|
| Ollama on **Windows** | Installed; `OLLAMA_HOST=0.0.0.0:11434` recommended |
| Models | `qwen3:4b`, `qwen3:8b` pulled |
| WSL → host API | Host IP from `grep nameserver /etc/resolv.conf` (e.g. `172.26.0.1`) |
| Machine-local registry | `~/.config/anchor/endpoints.local.yaml` — `qwen3-4b-local`, `qwen3-8b-local`, tier `swarm` |
| Notes | `~/.config/anchor/local-ollama.NOTES.md` |
| Operator defaults | `MODEL_PRIORITY` includes `local:qwen3`; orchestrator remains frontier |
| Completed host note | `.plans/completed/2026-08-12-local-executor-qwen3-8b.local.md` |

### CLI that already “works plans” (no new product required for v1)

| Command | Role |
|---------|------|
| `python scripts/work_once.py --once --endpoint qwen3-4b-local --registry ~/.config/anchor/endpoints.local.yaml` | Claim one ready plan fit for swarm/small; print path or `--run` into orchestrate |
| `python scripts/plan_fit.py --endpoint qwen3-4b-local --registry ~/.config/anchor/endpoints.local.yaml` | See which ready plans the local model may take |
| `anchor work --list --tier small` / `anchor work` (2026-10-28 LHF in README) | Same loop without naming `work_once.py`; still needs this host's Ollama registry. `anchor` loads gitignored `.env` (setdefault) before verbs |
| `python scripts/fleet_watch.py --project … --emit systemd --worker endpoint=…` | Durable poller after manual install |
| Interactive `/work` | Human/agent session — **not** what this plan configures |

**Important:** `work_once` **never merges** and finishes to `review-needed/`. Ollama workers only **claim + execute** (or print-only); you still `/review`.

### Related product plans (agents; not your checklist)

| Plan | Why not your job |
|------|------------------|
| `anchor-local-models-cli` | `anchor --local-models` probe from anywhere |
| `local-models-config` / `ensure` | Desired-state declaration |
| `daemon-markdown-plan-triage` | Cheaper mechanical pick (future) |
| `local-models-project-stack-specialists` | Stack-aware recommendations |

This human plan uses **shipped** scripts. Soft-wait on those only if you want fancier UX later.

## Dependencies

**Depends on: none.** Ollama + endpoints.local already largely done; this plan is **verify + habit + optional daemon**.

Soft: free RAM (stop competing `llama-server`/heavy apps before 8B); mirrored WSL networking optional.

## Constraints

- **Assignee is human** — agents must **not** auto-claim or complete this plan; they may update Progress notes if asked.
- **Swarm only** — Ollama 4B/8B on this laptop are **not** reasoner/orchestrator. Prefer `Preferred: small` / thin mid plans only.
- **Machine-local registry** — do not commit `127.0.0.1` / host IP into shared `scripts/endpoints.yaml`.
- **Host IP may change** after WSL reboot — re-check `/etc/resolv.conf` and edit `endpoints.local.yaml`.
- **One model server** — prefer Ollama alone; don’t thrash RAM with a second llama.cpp stack.
- **Consent / timeouts** — first load can take tens of seconds; short `max_tokens` smokes can look empty on Qwen3 (reasoning budget) — use real work_once paths, not tiny curls, for “works.”
- **Security** — `OLLAMA_HOST=0.0.0.0` exposes the API on the LAN; OK on trusted home nets only.

## Conventions

Shell from **WSL** project root (Anchor checkout or scaffolded project). Paths below use Anchor source tree; for a consumer project, use that project’s `.plans/` and the same `--registry` file (or a project-local gitignored overlay).

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | **Ollama healthy:** Windows tray running; `ollama list` shows 4b/8b; from WSL `curl -sS --max-time 5 http://$HOST_IP:11434/api/tags` lists models | Windows + WSL | JSON includes `qwen3:4b` | human |
| 2 | **Registry current:** Open `~/.config/anchor/endpoints.local.yaml`; set both `base_url`s to `http://$HOST_IP:11434/v1` after reboot; keep tier `swarm` and model tags exact | `~/.config/anchor/endpoints.local.yaml` | `python3 -c "from pathlib import Path; import sys; sys.path.insert(0,'scripts'); from anchor_client import Fleet; print([(e.name,e.base_url) for e in Fleet(Path.home()/'.config/anchor/endpoints.local.yaml').endpoints])"` from Anchor root | human |
| 3 | **Fit list only (no claim):** From project root with `.plans/`: `python3 scripts/plan_fit.py --endpoint qwen3-4b-local --registry ~/.config/anchor/endpoints.local.yaml` | — | At least one `take:` for Preferred small/swarm-friendly plans, or honest empty | human |
| 4 | **One-shot worker:** Dry path: `python3 scripts/work_once.py --once --endpoint qwen3-4b-local --registry ~/.config/anchor/endpoints.local.yaml --agent-id ollama-4b --print-only` then, when ready to burn a small plan: same without `--print-only`, add `--run` if you want orchestrate handoff (read work_once help for your tree). Prefer a **P3 / Preferred small** plan first (e.g. blog link fix) | `.plans/` moves under lease | Plan moves to `in-progress/` then later `review-needed/` or you `--release`; no merge by worker | human |
| 5 | **Optional always-on:** `python3 scripts/fleet_watch.py --project $PWD --status` then `--emit systemd --worker endpoint=qwen3-4b-local,agent=ollama-4b,interval=15m` (adjust flags per `--help`); install user timer only if you want unattended pull. Use **long intervals** (10–15m+) on this CPU box | systemd user units | `systemctl --user list-timers` shows unit; one successful claim over a day | human |
| 6 | **Personal checklist:** Update `~/.config/anchor/local-ollama.NOTES.md` with the exact commands you used (HOST_IP re-resolve, work_once one-liner, timer names) | notes file | After reboot: follow notes → tags + `plan_fit` work again | human |

## Risks

- **Ollama thrashing under concurrent Cursor + 8B + browser** → stick to **4b** for workers; stop 8b when idle (`ollama stop qwen3:8b` on Windows).
- **Wrong Preferred** — local takes a reasoner plan with `--no-fit-check` → don’t; leave fit checks on.
- **IP drift** — silent connection refused after reboot → Step 2 before blaming models.
- **Unattended quality** — swarm output needs `/review`; don’t skip human sign-off for real code.
- **Timer spam** — short intervals + slow CPU = lease pileups → interval ≥ 10–15m.

## Escalation triggers

- Want full “ensure Ollama + pull models” automation → promote/work `local-models-ensure` (agent plan)
- Want Cursor itself on Ollama → separate Cursor Settings (not this plan)
- Ollama never reachable from WSL after bind fixes → network/mirrored mode; re-run `/local-models`

## Done when

- [ ] From WSL, Ollama tags work and registry URLs match current host IP
- [ ] `plan_fit.py --endpoint qwen3-4b-local …` runs without error
- [ ] At least **one** successful `work_once.py --once --endpoint qwen3-4b-local …` claim (print-only OK first; real claim preferred) against this machine’s ready backlog
- [ ] You know the one-liner to re-run a worker after reboot (written in notes)
- [ ] Optional: durable timer installed **or** explicit decision “manual only”
- [ ] No shared `endpoints.yaml` pollution with localhost

## Operator cheat sheet (copy when executing)

```bash
# WSL
cd /path/to/project   # must contain .plans/
HOST_IP=$(grep -m1 nameserver /etc/resolv.conf | awk '{print $2}')
curl -sS --max-time 5 "http://${HOST_IP}:11434/api/tags"

REG="$HOME/.config/anchor/endpoints.local.yaml"
# if IP changed, edit base_url in $REG to http://${HOST_IP}:11434/v1

python3 /path/to/anchor/scripts/plan_fit.py \
  --endpoint qwen3-4b-local --registry "$REG" --root .

python3 /path/to/anchor/scripts/work_once.py --once \
  --endpoint qwen3-4b-local --registry "$REG" \
  --agent-id ollama-4b --print-only

# when ready to actually claim:
python3 /path/to/anchor/scripts/work_once.py --once \
  --endpoint qwen3-4b-local --registry "$REG" \
  --agent-id ollama-4b
```

## How to verify

```bash
test -f ~/.config/anchor/endpoints.local.yaml
python3 scripts/plan_fit.py --endpoint qwen3-4b-local \
  --registry ~/.config/anchor/endpoints.local.yaml --root .
# after a claim: ls .plans/in-progress .plans/review-needed
```
