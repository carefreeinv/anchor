# Plan: `/work` is not a real command in Aider — ship a command shim

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work.
     Promote via /draft --promote when scoped. -->

- **Priority:** P2
- **Slug:** aider-work-slash-command-shim
- **Preferred models:** mid, coding-agent
- **Assignee:** ai
- **Depends on:** aider-skills-index-slash-runtime-claim
- **Release:** local-inference-optimizations
- **Soft coord:** `local-models-confirmed-stack-autowire` (owns the autowire
  this plan extends); `aider-local-files-untracked`, which also edits
  `scripts/write_aider_env.py` — **its change is written but uncommitted**, so
  read that plan's Progress note before starting Step 3.

<!-- `Depends on` was upgraded from Soft coord on 2026-09-21: both plans rewrite
     `platforms/aider/skills-index.md`, so they cannot run in parallel. The
     claim plan is three small steps and corrects a false statement this plan's
     Step 4 would otherwise have to work around — it goes first. -->

## Likely touch points
- `scripts/local_models_autowire.py: wire_project()` — already does
  `shutil.which("aider")` (line 141) and writes `.aider.conf.yml` / `.env` /
  launcher; the shim install is one more result key alongside `aider_gitignore`
- `scripts/write_aider_env.py` — sibling writer whose `.gitignore`/idempotent
  write-action contract the new installer should mirror, not reinvent
- `platforms/aider/AIDER.md` — the "type `work`, not `/work`" paragraph and the
  `## The only skill you run` heading
- `platforms/aider/work-drone.md` — the "Operator note — do not type a bare
  `/work`" block
- `platforms/aider/skills-index.md` — the invocation note + roster row
- `docs/docs/platforms/aider.md` — published mirror
- `scripts/check_docs_sync.py: SYNC_MAP` — maps `platforms/aider/AIDER.md` to
  the docs page; new source files need registering

## Progress
- [ ] Step 1: Add `scripts/aider_work_command.py` — the shim module
- [ ] Step 2: Add the installer: discover Aider's interpreter, write module + `.pth`
- [ ] Step 3: Wire the installer into `/local-models` autowire (confirm-first, idempotent)
- [ ] Step 4: Rewrite the three `platforms/aider/*` workaround passages
- [ ] Step 5: Docs mirror + `check_docs_sync.py` registration + CHANGELOG
- [ ] Done when holds

## Goal
Typing `/work` in an Aider session runs the Anchor work procedure instead of
`Invalid command: work`, while bare `work` keeps working unchanged.

## Context read
- `platforms/aider/AIDER.md` — `## The only skill you run: /work`, which tells
  the operator to type `work` with no slash (verified against Aider 0.86.2,
  2026-09-11)
- `platforms/aider/work-drone.md:18-24` — the same workaround for ≤8B drones
- `platforms/aider/skills-index.md:9-15` — the same workaround a third time,
  prefixed by the claim that "Aider has no slash-command runtime"
- `scripts/local_models_autowire.py:141,218-299` — existing Aider wiring
- Aider 0.86.2 source, read live at
  `~/.local/share/uv/tools/aider-chat/lib/python3.12/site-packages/aider/`:
  - `commands.py:276-285` `get_commands()` enumerates `dir(self)` for `cmd_`
    prefixed attributes — so an attribute set on the class after import is
    picked up for dispatch, `/help`, and tab-completion alike
  - `commands.py:334` — "any method called cmd_xxx becomes a command
    automatically" (Aider's own words; this is the intended extension point)
  - `commands.py:287-298` `do_run()` returns `cmd_method(args)`
  - `coders/base_coder.py` `preproc_user_input()` returns `commands.run(inp)`,
    and `run_one()` sends that return value as the user message

## Verified feasibility (do not re-derive)
Run against Aider 0.86.2 in this repo's environment:

```python
from aider.commands import Commands
Commands.cmd_work = lambda self, args: None
Commands.get_commands(Commands.__new__(Commands))   # -> includes "/work"
```

Because `do_run` returns the method's value and `preproc_user_input` feeds that
straight into `run_one`, the whole shim body is:

```python
def cmd_work(self, args=""):
    "Run the Anchor work procedure (see AIDER.md)"
    return f"work {args}".strip()
```

That is deliberately the *entire* behavior: it hands the model the same text
the operator types today, so no part of the work doctrine is duplicated into
this shim and it cannot drift from `AIDER.md`.

## Dependencies (how to fill)
Checked all lanes. `aider-platform-and-scaffold`, `aider-anchor-skills-bridge`,
`aider-work-slash-interception`, and `local-models-confirmed-stack-autowire`
are all under `completed/` — this plan builds on shipped surfaces.

`aider-skills-index-slash-runtime-claim` **is** a dependency (revised
2026-09-21, was soft coord). Both plans rewrite
`platforms/aider/skills-index.md`; running them in parallel would conflict, and
the claim plan corrects a false statement — "Aider has no slash-command
runtime" — that this plan's Step 4 would otherwise have to write around. Let it
land first; it is three small steps.

## Constraints
- Python 3.10+, stdlib only. Do **not** add a dependency on `aider` itself —
  the installer must work when Anchor's own interpreter has no `aider` module.
- **Never modify Aider's own source files.** Installation is additive: a new
  module plus a `.pth` in Aider's `site-packages`, both removable.
- The shim must degrade silently. If `aider.commands` is missing, renamed, or
  restructured in a future Aider release, the import hook fails closed — Aider
  starts normally and `/work` simply is not registered. A traceback at
  interpreter startup for every `aider` invocation is a worse bug than the one
  being fixed.
- Bare `work` must keep working for operators and for every ≤8B drone card.
- Idempotent: re-running the installer over an existing install rewrites in
  place and reports `unchanged` when byte-identical, matching
  `write_aider_env.py`'s existing action-string contract.
- Confirm before writing into an interpreter Anchor does not own.

## Conventions
Python 3.10+, stdlib only, flat module-level functions plus a `@dataclass`
result object — same shape as `local_models_autowire.py`'s `ConfirmedStack` and
`nvidia_build_probe.py`'s `BuildProbe`. No inheritance. Tests under `tests/`
with `pytest`, `tmp_path` fixtures, no network and no writes outside `tmp_path`.

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | Write the shim module: `cmd_work` + `completions_work`, registered onto `aider.commands.Commands` via a `sys.meta_path` post-import hook so nothing imports `aider` at interpreter startup; wrap registration in try/except so failure is silent | `scripts/aider_work_command.py` | `pytest -q tests/test_aider_work_command.py` — a fake `aider.commands` module gets `cmd_work`; a *missing* `aider` import raises nothing | mid |
| 2 | Add `install(interpreter)`: resolve the Aider venv's `site-packages` by running `<interp> -c "import sysconfig;print(sysconfig.get_paths()['purelib'])"`, copy the module there, write `anchor_aider_work.pth` containing one `import` line; add `--uninstall` and `--dry-run`; discover the interpreter from the `aider` launcher shebang with `shutil.which("aider")` as the entry point | `scripts/aider_work_command.py`, `tests/test_aider_work_command.py` | `pytest -q tests/test_aider_work_command.py` — install/uninstall round-trip against a `tmp_path` fake site-packages; `--dry-run` writes nothing | mid |
| 3 | Call the installer from the autowire when `aider_present`, behind the same operator confirm as the launcher copy; add a `work_command` key to the results dict; never install unprompted | `scripts/local_models_autowire.py`, `tests/test_local_models_autowire.py` | `python3 scripts/local_models_autowire.py --detect --json` still exits 0 and writes nothing; `pytest -q tests/test_local_models_autowire.py` | mid |
| 4 | Rewrite the three workaround passages: `/work` is the documented invocation, bare `work` stays supported as the fallback for an un-shimmed install, and each passage says which it is. Keep the Aider-version citation format already used ("Verified against Aider 0.86.2, <date>") and re-verify before restating it | `platforms/aider/AIDER.md`, `platforms/aider/work-drone.md`, `platforms/aider/skills-index.md` | `grep -rn "do not type a bare" platforms/aider/` returns nothing; every remaining `work`-invocation sentence names both forms | mid |
| 5 | Mirror into `docs/docs/platforms/aider.md`, register `work-drone.md` + `skills-index.md` in `SYNC_MAP`, add one `[Unreleased]` CHANGELOG line under `### Fixed` | `docs/docs/platforms/aider.md`, `scripts/check_docs_sync.py`, `CHANGELOG.md` | `python3 scripts/check_docs_sync.py` prints OK | small |

## Risks
- **A broken `.pth` breaks every `aider` invocation, not just `/work`.** A
  `.pth` line runs at interpreter startup and an exception there is fatal and
  confusing. Mitigation: the `.pth` contains exactly one guarded
  `import anchor_aider_work` and the module's own top level is a bare
  try/except that registers a lazy hook — Step 1's test asserts a missing
  `aider` import is silent. Manually confirm `aider --help` still runs after
  install, not only the unit test.
- **Aider is not always in a venv Anchor may write to.** A system/`pipx`/root
  install may be read-only or shared. Mitigation: confirm-first, report the
  resolved path before writing, and fail with the bare-`work` fallback named
  rather than escalating privileges.
- **Version drift.** `get_commands()` reading `dir(self)` is undocumented
  public behavior and could change. Mitigation: fail-closed shim + the
  fallback sentence retained in Step 4's docs, so a future Aider that breaks
  the shim degrades to today's working behavior.
- **A `.pth` is invisible.** Operators will not guess why `/work` exists.
  Mitigation: `--uninstall`, and the docs step names the installed paths.

## Escalation triggers
- Step 1's post-import hook proves unreliable across Aider's import order →
  fall back to a launcher wrapper (`aider-ollama.sh` already exists and is
  Anchor-owned) instead of `.pth`, and say so rather than forcing `.pth`.
- Aider ships a real plugin API before this lands → drop the monkeypatch and
  use it; back to planner.
- Step 3 would require writing into a root-owned interpreter → stop, report.

## Done when
- `python3 scripts/aider_work_command.py --install --dry-run` reports the
  resolved Aider interpreter and target `site-packages` and writes nothing.
- After a real `--install`, a live Aider session accepts `/work` and `/work <slug>`
  and the model receives `work` / `work <slug>`; `/help` lists `/work`; typing
  `/wo<TAB>` completes it.
- `aider --help` exits 0 after install, and again after `--uninstall`.
- Bare `work` behaves exactly as before, shimmed or not.
- No file under Aider's own package directory is modified (`git`-independent
  check: record hashes before/after install).
- `grep -rn "Invalid command: work" platforms/ docs/` returns only text that
  describes the *un-shimmed* fallback, never the current expected behavior.
- `python3 -m ruff check .`, `pytest -q`, and `python3 scripts/check_docs_sync.py`
  all pass.

## Handoff
blocked 2026-10-28 — operator: Aider had limited success; prioritize Anchor CLI (`cli-driven-plan-platform`) instead. Unblock when the Aider `/work` shim is wanted again.
