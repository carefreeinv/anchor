# Plan: recommend `/local-models` when no self-hosted capacity is detected

- **Value:** medium
- **Priority:** P2
- **Slug:** local-models-nudge
- **Preferred models:** mid
- **Assignee:** ai
- **Depends on:** none
- **Release:** local-inference-optimizations

## Refresh 2026-12-01
- **Done but unmerged.** Shipped on `feature/local-models-nudge` @5b26f0d (one commit); `scripts/local_capacity.py` is not on `main`/`dev`. The branch is 288 commits behind `dev`: rebase and re-run `/commit-prep` before `/review`. Moved to `review-needed/` because its Result and all steps are complete.

## Progress
- [x] Step 1: Define the self-hosted-capacity predicate
- [x] Step 2: `scripts/local_capacity.py --check` + fixtures
- [x] Step 3: Footer-nudge doctrine in `/optimize`
- [x] Step 4: Footer-nudge doctrine in `/work`
- [x] Step 5: `/config` opt-out key
- [x] Step 6: Grok mirrors
- [x] Step 7: Docs + CHANGELOG + `/commit-prep`
- [x] Done when holds

## Goal
When a cost-sensitive skill runs in a project with **no self-hosted model
capacity**, emit one non-blocking footer line recommending `/local-models` — so
operators paying for cloud tokens on work a local model could do are told once,
cheaply, and never nagged.

## Context read
- `docs/docs/skills/local-models.md` — the skill probes **this machine**
  (`scripts/fit_device.py --probe`), recommends lean models (Qwen3, Gemma 3,
  Mistral Small, R1 distills) and emits install links. Explicitly *"not a
  Anchor-only base skill"*
- `scripts/anchor.py:207,225` — `/local-models` is **scaffold-only**:
  `platforms/claude-code/commands/local-models.md` → `.claude/commands/local-models.md`
  in target projects. **It is not installed in Anchor's own repo.** Drives C4
- `scripts/anchor.py:200–202,218–220` — `/optimize`, `/audit`, `/deploy` are
  dual-use (copied into scaffolded projects); the nudge must work in both contexts
- `scripts/endpoints.yaml` — registry shape: `endpoints:` (name, tier, `base_url`,
  model, quirks) + `roles:`. Existing entries are LAN-hosted
  (`10.0.1.10`, `10.9.0.10`) — i.e. self-hosted but **not** loopback. Drives C2
- `scripts/fit_device.py` — the hardware probe the skill wraps; present in base,
  so it is the fallback recommendation target
- `.claude/commands/optimize.md` §9 footer, `.claude/commands/config.md` — the two
  integration points
- `.plans/drafts/per-prompt-bidirectional-model-fit.local.md` — closest neighbour;
  judges whether a prompt fits the *current tier*. This plan is about whether a
  local option **exists at all**. Adjacent, not overlapping — cited so a later
  reader does not mistake them for duplicates

## Dependencies (how to fill)
Inventoried all lanes for local-model, Ollama, llama.cpp and routing overlap. The
three routing-adjacent drafts (`per-prompt-bidirectional-model-fit`,
`project-fleet-memory`, `deferred-fleet-catalogs`) were read: all concern routing
or context *among configured endpoints*, none concern capacity **absence** or
skill footers. No shared code path. `none`.

## Constraints

### C1 — A nudge, never a gate
One line, in the **footer**, after the skill's real output. It must never block,
never prompt, never interrupt mid-pipeline, and never change what the skill
does. A user who ignores it forever loses nothing.

### C2 — "Local" means self-hosted, not loopback
The registry's existing entries are LAN-hosted H100/Rubin rigs. Someone with an
H100 on the LAN does **not** need to be told to install Ollama on their laptop.

**Predicate:** self-hosted capacity exists if **any** registry endpoint's
`base_url` host is loopback (`localhost`, `127.0.0.0/8`, `::1`) **or** RFC1918
private (`10/8`, `172.16/12`, `192.168/16`). Nudge fires only when **none** is —
including when there is no registry at all.

### C3 — Detection must be free
No network probe by default. The check is: read the registry, parse hosts, done.
It must add no measurable latency and must never fail the host skill — an
unreadable or malformed registry means **stay silent**, not guess.

### C4 — Never recommend a command that is not installed
`/local-models` is scaffold-only, so it is absent in Anchor's own repo and in any
project scaffolded without it. Resolve the recommendation target by **checking
what exists**, in this order — never by guessing context:

| # | Target | Available when |
|---|--------|----------------|
| 1 | `anchor --local-models` | The `anchor` CLI is on PATH **and** supports the flag (see `anchor-local-models-cli`) |
| 2 | `/local-models` | `.claude/commands/local-models.md` (or the Grok twin) exists in this project |
| 3 | `python scripts/fit_device.py --probe` | Running inside the Anchor repo itself |
| — | **stay silent** | none of the above resolve |

The last row matters: a nudge naming a target the operator cannot run is worse
than no nudge. Silence is a correct outcome, not a failure.

Note the probe is **host-scoped** — it reports what *this machine* can run, so
the answer does not depend on which directory it is invoked from. Recommending
the operator run it from the Anchor directory is therefore a legitimate fallback
rather than a workaround; row 3 is not a lesser answer, just a less convenient
one.

### C5 — Right skills only; `/audit` is excluded
Fire on `/work` (highest volume of routed small/mid work) and `/optimize`.

**Do not fire on `/audit`** — it is frontier/reasoner-gated by design, so
suggesting a lean local model there is actively wrong advice. Do not fire on
`/deploy`, `/run`, `/commit-prep`, `/draft` or `/review`: none route enough
bulk work for a local model to change the economics. Adding surfaces later is a
separate decision, not an executor's judgment call.

### C6 — Suppressible and non-repeating
At most **once per session**. Permanently suppressible via `/config`. If config
records a deliberate cloud-only posture, stay silent — choosing cloud is a
legitimate choice, not a misconfiguration.

## Conventions
Python 3.10+, stdlib only (`ipaddress`, `urllib.parse`, `yaml` as already used by
the registry tooling). Skill doctrine as prose + tables, dual surface
(`.claude/commands/*.md` and `.grok/skills/*/SKILL.md` sharing one body). Helper
is small, pure, and tested — it exists because the host predicate has real edge
cases, per the repo's "skill-only unless tests demand a helper" default.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Specify the predicate exactly: registry resolution order, loopback + RFC1918 host classification, and the silence-on-error rule (missing file, malformed YAML, unparseable `base_url` → no nudge, no warning) | design note in the helper's docstring | Every branch named, including all three silence cases | mid |
| 2 | Build `scripts/local_capacity.py --check`: exit 0 = self-hosted capacity present, exit 1 = absent, `--json` for one-line machine output. Never raises to the caller | `scripts/local_capacity.py`, tests | Fixtures: no registry; cloud-only hosts; loopback entry; RFC1918 entry; malformed YAML; `base_url` missing. Each returns the specified verdict and never throws | mid |
| 3 | Add the footer-nudge rule to `/optimize` §9: after the findings package, if the check says absent, emit one line naming the right target per C4. Explicitly note it never blocks and never alters candidate ranking | `.claude/commands/optimize.md` | Rule present in §9 only, not in the pipeline sections; wording states non-blocking | mid |
| 4 | Same rule in `/work`'s footer, with a note that it must not fire mid-plan or affect plan selection or fit-check | `.claude/commands/work.md` | Rule present; no interaction with fit-check logic | mid |
| 5 | `/config` gains a documented opt-out (e.g. `local_models_hint: off`) plus a cloud-only posture value that suppresses the nudge implicitly per C6 | `.claude/commands/config.md` | Key documented with default; setting it silences both skills | mid |
| 6 | Mirror steps 3–5 to the Grok surfaces, bodies identical | `.grok/skills/{optimize,work,config}/SKILL.md` | Body diffs show no divergence beyond frontmatter | mid |
| 7 | Docs pages for the affected skills note the nudge and the opt-out; CHANGELOG under Added; blog only if `/commit-prep`'s gate says so | `docs/docs/skills/*.md`, `CHANGELOG.md` | `npm run build` in `docs/` clean; `/commit-prep` green | mid |

## Risks
- **Nag fatigue** — the standard failure mode for this class of feature →
  footer-only, once per session, permanently suppressible (C1, C6).
- **Wrong advice on `/audit`** → explicit exclusion in C5, stated as doctrine so
  a later contributor does not "helpfully" add it.
- **Latency added to every scan** → C3 forbids network probes; the check is file
  parsing only.
- **Pointing at a missing command** in Anchor base → C4's file-existence check.
- **False positive for LAN fleet owners** → C2's RFC1918 rule is the whole point;
  get the host classification right or the feature is noise to exactly the users
  who invested most in self-hosting.
- **Scope creep into routing** — "you have a local model but aren't using it" is a
  *different* feature and belongs with `per-prompt-bidirectional-model-fit`, not
  here.

## Escalation triggers
- Ambiguous requirement discovered → back to planner
- Task fails verification twice → bigger model
- Architectural decision needed → bigger model / human
- **Any proposal to fire the nudge on `/audit`, or to make it blocking** → stop
  and ask; both invert the feature's intent
- Step looks overqualified for its assigned tier → downgrade instead

## Done when
- `scripts/local_capacity.py --check` returns the specified verdict for all six
  fixtures and never raises
- Loopback **and** RFC1918 hosts both count as self-hosted capacity
- Missing / malformed / unparseable registry produces silence, not a warning
- `/optimize` and `/work` carry the footer-nudge rule; **no other skill does**,
  and `/audit`'s exclusion is stated in writing
- The nudge resolves its target by the C4 ladder — `anchor --local-models` when
  available, else `/local-models` when the command file exists, else
  `scripts/fit_device.py --probe` inside the Anchor repo — and **stays silent**
  when none resolves
- `/config` documents the opt-out and its default; setting it silences both
- Grok mirrors match; docs build clean; `/commit-prep` green

---

## Result
Shipped on `feature/local-models-nudge` @ `5b26f0d`. `/commit-prep` green: ruff,
444 pytest, shellcheck, `check_docs_sync`, `anchor --list`, docs build.

New `scripts/local_capacity.py` (stdlib only, never raises, no network) with
`--check` (0 present / 1 absent / 2 silent), `--json`, and `--nudge`. Footer
doctrine added to `/work` and `/optimize` on both platforms; `/audit`'s exclusion
written down in both. `LOCAL_MODELS_HINT` opt-out via
`./config.sh --local-models-hint on|off|cloud-only`. 46 new tests.

**Three executor decisions worth review:**
1. Added `--nudge` beyond the plan's `--check`/`--json`. The C4 ladder is
   mechanical resolution; leaving it as prose for a mid-tier model to execute is
   exactly the class of judgment C4 says never to guess at. `--check`'s specified
   exit contract is unchanged.
2. **Two paths outside the plan's `Touches` columns**, both load-bearing:
   - `scripts/anchor.py` — one `FLEET_FILES` line. The repo's existing guard test
     `test_every_script_a_scaffolded_skill_names_is_shipped_to_consumers` **fails**
     without it, since scaffolded skills now name `scripts/local_capacity.py`.
   - `config.sh` — Step 5 documents an opt-out key; `config.md` is explicitly
     forbidden from naming flags `./config.sh --help` does not report, so the flag
     had to exist. Also preserves an existing value when the flag is omitted, so
     re-running `/config` cannot silently re-enable a nudge someone turned off.
   Both are outside the declared touched set, so the scoped-merge gate will refuse
   until they are accepted as part of this run.
3. C2's predicate widened from "loopback or RFC1918" to "provably not public"
   (adds ULA, `.local`/`.lan`/`.internal`/`.home.arpa`, single-label LAN names).
   Same intent, fewer false positives — the failure the plan's Risks call worst.

## How to verify
```bash
python3 -m pytest tests/test_local_capacity.py -q     # 46 passed
python3 scripts/local_capacity.py --check --root .    # present (LAN fleet) → exit 0
python3 scripts/local_capacity.py --nudge --root .    # silent here, by design
D=$(mktemp -d); mkdir -p "$D/.claude/commands"; touch "$D/.claude/commands/local-models.md"
python3 scripts/local_capacity.py --nudge --root "$D" # fires, names /local-models
ANCHOR_CONFIG_DIR=/tmp/c ./config.sh --platform claude --local-models-hint off
ANCHOR_CONFIG_DIR=/tmp/c ./config.sh --platform claude   # LOCAL_MODELS_HINT=off preserved
```
Grok/Claude body identity for all three mirrored sections was diffed and matches.

## Deferred / concerns
- **Non-fleet scaffolded projects get nothing.** `local_capacity.py` ships via
  `FLEET_FILES`, so a project scaffolded without `--fleet` has the doctrine but not
  the helper — and the doctrine correctly says stay silent when it is missing.
- **Ladder row 3b** (`.anchor/scripts/fit_device.py`) extends the plan's C4 table:
  same host-scoped probe at the path a fleet-scaffolded project actually has.
- **`anchor --local-models` (row 1) is untested against a real CLI** — the flag
  does not exist yet (`anchor-local-models-cli`, unstarted). The probe is a guarded
  `anchor --help` grep with a 10s timeout, so today it always falls through.
- **"Once per session" is skill doctrine, not enforced** — a helper has no session.
- Everything the plan itself deferred (routing-aware nudges, live health probing,
  widening the surface) is untouched.

## Deferred (from the plan)
- **"You have local capacity but aren't routing to it"** is the natural sequel
  and is deliberately excluded — it needs usage data, not config inspection, and
  overlaps `per-prompt-bidirectional-model-fit`.
- **Live health probing** (is the local endpoint actually up?) is out of scope
  under C3. If it is ever added it belongs behind an explicit flag, never in the
  default path of a scan skill.
- **Extending to more skills** should be evidence-driven — measure whether the
  nudge on `/work` and `/optimize` actually changes behavior before widening the
  surface.
- **Whether `/local-models` should ship into Anchor base** rather than being
  scaffold-only is a separate question this plan works around via C4. If it is
  ever installed in base, C4's branch simplifies but should not be deleted —
  scaffolded projects can still lack it.

## Handoff
handed to /review 2026-08-06

## Review notes (2026-08-07 — /review Needs Work, no merge)

Critic verdict **REVISE**; every finding below was reproduced independently by the
review session. Work continues on `feature/local-models-nudge` @ `5b26f0d` (branch
and worktree `var/worktrees/claude-opus-5-local-nudge` left intact). Fix in
priority order, then re-run `/commit-prep` and return to `review-needed/`.

### 1. HIGH — the scaffolder's copy of `endpoints.yaml` silences the nudge everywhere it matters
`FLEET_FILES` ships Anchor's own `scripts/endpoints.yaml` to
`.anchor/scripts/endpoints.yaml`, which is `resolve_registry`'s **first** candidate.
A freshly scaffolded `--fleet` project therefore inherits `10.0.1.10`, `10.0.1.11`,
`10.9.0.10` and reports capacity **present** — so the nudge never fires for the
audience most likely to act on it. Reproduce:
```bash
python3 scripts/anchor.py /tmp/p --platform claude --fleet --yes
python3 scripts/local_capacity.py --check --json --root /tmp/p   # present: 10.0.1.10, ...
```
The module docstring's promise ("Anchor's own fleet cannot answer for another
project") is currently true only for the script-relative path, not for the copy.
The predicate needs to distinguish **inherited template** from **configured fleet** —
compare against the shipped default (hash/manifest; `.anchor-manifest.json` is
already written by the scaffolder and may hold enough), or have the scaffolder emit
a commented-out registry stub instead of the live one. Whatever the fix, add a test
that **actually scaffolds** a `--fleet` project and asserts the verdict; every
current test builds its root by hand, which is how this survived 313 lines of tests.

### 2. MEDIUM-HIGH — the nudge's own opt-out names a command that is not installed
`nudge_line` ends with ``silence this with `/config --local-models-hint off` ``, but
`/config` is **deliberately not scaffolded** (`scripts/anchor.py` — "it has nothing
to act on inside a scaffolded project"). This is precisely the failure C4 exists to
prevent, committed inside the C4-compliant line. Resolve the suppression hint the
same way the recommendation target is resolved, or name the mechanism that always
exists (`./config.sh --local-models-hint off` **from the Anchor checkout**).

### 3. MEDIUM — non-mapping endpoint entries route to `absent` instead of silence
`parse_endpoints` drops non-dict entries; `check` then sees an empty list, skips the
`if endpoints and not usable` guard, and returns `absent` — i.e. it would nudge an
H100 owner whose registry it failed to understand. The docstring says this case must
be `unknown`. Track the dropped count and return `UNKNOWN` when entries were
discarded and none survived. Reproduce: `endpoints:` with a bare string item
(`  - http://10.0.1.10:8000/v1`) instead of a mapping.

### 4. MEDIUM — a bogus saved `LOCAL_MODELS_HINT` aborts unrelated `config.sh` runs
The preservation block validates the value it *read from the file*, not just the
flag. A hand-edited or future-version `LOCAL_MODELS_HINT=maybe` makes
`./config.sh --platform claude` exit 1, breaking platform/priority changes that have
nothing to do with the hint. Validate the flag argument only; drop or warn on an
unrecognized preserved value.

### 5. Lower, but fix in the same pass
- **PyYAML fallback cannot return silence.** Without PyYAML the `base_url:`
  line-scrape has no failure mode, so "malformed registry → silent" is false on a
  bare install (the malformed fixture yields `present`). Worse, the test
  `importorskip`s past it, so the suite *stops covering* a Done-when criterion
  instead of failing. Decide deliberately: either PyYAML is a hard dependency (drop
  the scrape branch and the `importorskip` guards) or the fallback returns `None`
  whenever the text does not round-trip. Then reconcile CHANGELOG's "stdlib only".
- **Six tests shell out to the machine's real `anchor` binary.**
  `_anchor_cli_supports_local_models` is never monkeypatched, so the ladder tests
  pass only because no local `anchor` advertises `--local-models`. They execute a
  foreign binary on a machine with Solana's `anchor` installed, and four assertions
  flip the day Anchor's own CLI gains the flag. Inject the probe or patch
  `shutil.which`. Rung 1 of the ladder is currently untested.
- **The single-label-host rule is "any host without a dot".** It classifies
  `${OPENAI_BASE_URL}`, `<your-endpoint>`, `TODO` and `changeme` as self-hosted. The
  widening's direction is right; constrain the last rule to something
  hostname-shaped.
- **Docs claim an invocation that fails.** `./config.sh --local-models-hint off`
  without `--platform` exits 1 non-interactively — which is exactly how `/config`
  runs it. `docs/docs/tooling/cli.md` has the correct form; both `/config` skill
  files and the blog post do not.
- **`--nudge --json` resolves the target twice**, spawning `anchor --help` even when
  the operator has opted out — against `/optimize`'s own "no measurable latency" rule.

### Confirmed sound, do not redo
C1 (footer-only, never a gate), C3 (no network anywhere in the module), C5 (`/audit`
exclusion stated in writing in all four skill files; nothing outside the two skills
calls the helper, so unattended runs cannot fire it). Grok/Claude blocks are
byte-identical for `work` and `optimize`. Both out-of-scope files are justified —
the critic re-ran the guard test with the `scripts/anchor.py` line removed and it
fails, and `config.md` forbids naming flags `./config.sh --help` does not report.
The `--nudge` mode was judged a good call: it keeps the C4 ladder and the opt-out in
one tested place instead of prose the calling model must re-derive.

## Review notes (2026-12-05 — /review Needs Work, no merge)

- `feature/local-models-nudge` is still at `5b26f0d`, the commit the 2026-08-07 critic returned
  REVISE on. None of findings 1–5 above has been addressed; they stand as written.
- **First:** rebase (or merge `dev` into) the branch. It is 330 commits behind `dev` and the merge
  conflicts. Re-check findings 1–5 against current `dev`, because `scripts/anchor.py`,
  `FLEET_FILES` and the scaffolder have changed since August.
- Then fix 1–5 in the order given, run `/commit-prep` (`pytest -q tests`, `ruff check .`,
  `check_docs_sync.py`), and return to `review-needed/`.
- Do not move this plan back to `review-needed/` without new commits on the branch.
