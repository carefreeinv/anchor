#!/usr/bin/env python3
"""Headless one-shot (optionally bounded-loop) consumer of the /work contract.

Pull-per-endpoint: each worker knows its own model/tier, picks one fit-appropriate
**ready** plan (bugs/features only), moves it to .plans/in-progress/ and writes a
lease atomically (the move IS the claim), then prints the path or hands off to
orchestrate.py --plan-file. Bare pick never scans in-progress — resuming your own
work is an explicit --slug/--path claim you own; a stalled foreign lease is taken
over only with --recover. Live workers extend their lease with --heartbeat. Other
agents ignore foreign in-progress plans. Not a daemon; not a central assigner.

**Never merges, never asks.** Interactive `/work` may land a finished branch on the
integration branch when the operator answers its end-of-run culmination question
(see `.claude/commands/work.md` §6). That path requires a human answer in-session,
so it does not exist here. On ``--run`` exit 0 this worker parks the claim in
``review-needed/`` (same as ``anchor work --finish``) unless ``--no-finish``.
Nonzero orchestrate leaves the lease on ``in-progress/``. Do not add a flag
that stands in for a merge answer — an unattended merge is exactly what the
gate is designed to prevent. Do not open a PR or archive to ``completed/``
from ``--run`` (now an alias of the default). Auto-finish also requires
``plan_finish_gate`` evidence (a non-``.plans`` commit intersecting the
plan Touches, or a recorded operator exception); empty claims stay in
``in-progress/``. The autonomous critic ACCEPT → completed-on-branch + PR
loop is a separate unattended path, not this flag.

Usage:
  python work_once.py --list
  python work_once.py --once --no-run --tier mid --agent-id worker-1
  python work_once.py --once --ensure-worktree --endpoint h100-executor --registry endpoints.yaml
  python work_once.py --max-plans 3 --tier small --print-only --no-run
  python work_once.py --slug fix-login --no-fit-check

A worker bound to a **local** endpoint also honors the site inference-load policy
(``inference_load.py``): when the published level bars this worker's tier, the run
refuses **before** claiming and exits idle, so a capped site never leaves plans
parked under a lease nobody is running. Opt-in; unconfigured sites are unaffected.

Exit codes:
  0  listed or at least one plan picked/claimed (or --max-plans completed)
  1  nothing to do (empty backlog / no fit / load-capped / claim failures only)
  2  usage or hard error (missing tree, blocked path, etc.)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import plan_store
from inference_load import check_local_work, endpoint_is_local, load_config
from plan_finish_gate import check_finish
from plan_lease import (
    DEFAULT_TTL_SECONDS,
    ClaimError,
    active_lease,
    claim_and_move,
    claimed_rels,
    finish_to_review,
    park,
    release,
    renew,
    return_to_ready,
)
from plan_parse import TriageAction, triage_plan
from plan_select import (
    IN_PROGRESS_LANE,
    REGISTRY_TIER_TO_FIT,
    Fit,
    Worker,
    format_list_table,
    inventory,
    inventory_in_progress,
    lane_miss,
    normalize_fit_tier,
    plan_slug,
    plans_root_for,
    select_one,
)
from step_ledger import run_deadline


def _load_endpoint(
    registry: Path | None,
    name: str,
    overlay_root: Path | None = None,
) -> tuple[str, str, bool, str | None]:
    """Return (model_or_name, fit_tier, is_local, effort) from endpoints.yaml."""
    try:
        import yaml  # type: ignore
    except ImportError:
        yaml = None

    path = registry or Path(__file__).resolve().parent / "endpoints.yaml"
    if not path.is_file():
        raise SystemExit(f"registry not found: {path}")

    try:
        from anchor_client import Fleet, RegistryConflict
        fleet = Fleet(
            path,
            overlay_root=overlay_root or Path.cwd(),
            probe_health=False,
        )
        ep = fleet.lookup(name)
        fit = REGISTRY_TIER_TO_FIT.get(ep.tier, normalize_fit_tier(ep.tier))
        return ep.model or ep.name, fit, ep.is_local, ep.effort
    except LookupError:
        raise SystemExit(f"endpoint {name!r} not found in {path}") from None
    except RegistryConflict as exc:
        raise SystemExit(str(exc)) from None

    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        data = yaml.safe_load(text) or {}
        endpoints = data.get("endpoints") or []
    else:
        # Minimal fallback without PyYAML: scan for name/tier lines (best-effort)
        endpoints = _parse_endpoints_crude(text)

    for ep in endpoints:
        if not isinstance(ep, dict):
            continue
        if ep.get("name") == name or name in (ep.get("aliases") or []):
            reg_tier = str(ep.get("tier") or "executor")
            fit = REGISTRY_TIER_TO_FIT.get(reg_tier, normalize_fit_tier(reg_tier))
            model = str(ep.get("model") or name)
            nick_effort = ep.get("effort")
            effort = str(nick_effort).strip().lower() if nick_effort not in (None, "") else None
            return model, fit, endpoint_is_local(ep), effort
    raise SystemExit(f"endpoint {name!r} not found in {path}")


def _crude_value(line: str) -> str:
    """Value half of a ``key: value`` line, minus any inline comment or quotes.

    YAML starts an inline comment at a ``#`` preceded by whitespace, so that is
    what we cut on — a ``#`` inside a URL or an unspaced token stays put. Getting
    this wrong is not cosmetic: an endpoint annotated ``local: true   # my rack``
    used to parse as the whole string, miss the truthy set, and read as *not*
    local, silently disabling the load governor for that endpoint.
    """
    value = line.split(":", 1)[1]
    for i, ch in enumerate(value):
        if ch == "#" and (i == 0 or value[i - 1] in " \t"):
            value = value[:i]
            break
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value


def _parse_endpoints_crude(text: str) -> list[dict]:
    """Tiny YAML-ish scrape when PyYAML is unavailable."""
    endpoints: list[dict] = []
    current: dict | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if stripped.startswith("- name:"):
            if current:
                endpoints.append(current)
            current = {"name": _crude_value(stripped)}
        elif current is not None and stripped.startswith("tier:"):
            current["tier"] = _crude_value(stripped)
        elif current is not None and stripped.startswith("model:"):
            current["model"] = _crude_value(stripped)
        elif current is not None and stripped.startswith("base_url:"):
            # Needed for locality: without it the load governor could not tell a
            # local box from a cloud tier when PyYAML is unavailable.
            current["base_url"] = _crude_value(stripped)
        elif current is not None and stripped.startswith("local:"):
            current["local"] = _crude_value(stripped)
    if current:
        endpoints.append(current)
    return endpoints


def resolve_worker(args: argparse.Namespace) -> Worker:
    from plan_select import worker_with_effort

    effort = getattr(args, "effort", None)
    if args.endpoint:
        root = getattr(args, "root", None)
        model, tier, is_local, nick_effort = _load_endpoint(
            Path(args.registry) if args.registry else None,
            args.endpoint,
            overlay_root=Path(root) if root else Path.cwd(),
        )
        args.endpoint_is_local = is_local
        name = args.model or model
        if args.tier:
            tier = normalize_fit_tier(args.tier)
        return worker_with_effort(name, tier, effort or nick_effort)
    # Lease / worktree ids are not product names — never feed --agent-id into
    # effective_fit_tier (``grok-effort-*`` would look like the Grok family).
    name = args.model or "work-once"
    tier = normalize_fit_tier(args.tier or "mid")
    return worker_with_effort(name, tier, effort)


def load_gate(root: Path, worker: Worker, args: argparse.Namespace) -> str | None:
    """Refusal reason when the site load policy bars this worker, else None.

    Only **local-bound** workers are gated: one resolved to a local endpoint, or
    one told it is local with ``--local-worker``. A worker driving a cloud tier
    is never blocked by a site power policy — that is the constraint the whole
    governor rests on.
    """
    if getattr(args, "ignore_load", False):
        return None
    is_local = bool(getattr(args, "local_worker", False)) or bool(
        getattr(args, "endpoint_is_local", False)
    )
    if not is_local:
        return None
    cfg = load_config(root)
    if not cfg.enabled:
        return None
    allowed, reason, _policy = check_local_work(worker.tier, root, cfg)
    return None if allowed else reason


def orchestrate_identity_args(args) -> list[str]:
    """Forward claim identity into ``orchestrate.py`` (``--endpoint`` / ``--registry``)."""
    extra: list[str] = []
    registry = getattr(args, "registry", None)
    if registry:
        extra.extend(["--registry", str(registry)])
    endpoint = getattr(args, "endpoint", None)
    if endpoint:
        extra.extend(["--endpoint", str(endpoint)])
    return extra


MAINLINE_BRANCHES = frozenset({"main", "master", "dev", "develop"})


def _git_branch(cwd: Path) -> str | None:
    r = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        return None
    name = (r.stdout or "").strip()
    return name or None


def orchestrate_worktree_args(
    root: Path | str,
    agent_id: str | None,
    slug: str | None,
) -> list[str]:
    """``--worktree`` for a feature tree; never main/master/dev/develop.

    Any failure to prepare the tree in a git project raises ``WorktreeError``
    (a non-``WorktreeError`` is wrapped, cause chained): running without the tree
    would let the executor write into the checkout it was started from. A
    project that is not a git repository still runs with no worktree.
    """
    from worktree_for_agent import (
        DirtyWorktreeError,
        WorktreeError,
        assert_git_repo,
        ensure_worktree,
    )

    path: Path | None = None
    if agent_id:
        try:
            rec = ensure_worktree(Path(root), agent_id, slug=slug)
            path = Path(rec.path)
        except DirtyWorktreeError:
            raise
        except Exception as exc:  # noqa: BLE001 — classified below
            try:
                assert_git_repo(Path(root))
            except WorktreeError:
                print(
                    f"[work_once] worktree ensure skipped: {exc}",
                    file=sys.stderr,
                )
                return []
            if isinstance(exc, WorktreeError):
                raise
            raise WorktreeError(f"worktree ensure failed: {exc}") from exc
    if path is None:
        return []
    branch = _git_branch(path)
    if branch in MAINLINE_BRANCHES:
        print(
            f"[work_once] refusing --worktree on integration/mainline "
            f"branch {branch!r} at {path}",
            file=sys.stderr,
        )
        return []
    return ["--worktree", str(path)]


def run_orchestrate(plan_path: Path, extra: list[str], *, stdout: int | None = None) -> int:
    script = Path(__file__).resolve().parent / "orchestrate.py"
    cmd = [sys.executable, str(script), "--plan-file", str(plan_path), *extra]
    print(f"[work_once] running: {' '.join(cmd)}", file=sys.stderr)
    return subprocess.call(cmd, stdout=stdout)


RESUME_CAP = 5
CLASS_OK = "ok"
CLASS_REMOTE = "remote-give-up"
CLASS_HARD = "hard-stop"
CLASS_OTHER = "other"
_HARD_STOP_STATUSES = frozenset({"failed-scope", "failed-role", "refused-fit"})
_GIVE_UP_STATUSES = frozenset({"escalate", "failed-noop", "hold", "human-report"})
_NO_HEALTHY = "No healthy endpoint for role 'executor'"


def resume_enabled(no_resume: bool = False, env: dict[str, str] | None = None) -> bool:
    """False when ``--no-resume`` or ``ANCHOR_WORK_RESUME=0``."""
    if no_resume:
        return False
    raw = (env if env is not None else os.environ).get("ANCHOR_WORK_RESUME", "1")
    return str(raw).strip().lower() not in {"0", "false", "no", "off"}


def _history_lines(results: list) -> list[str]:
    lines: list[str] = []
    for rec in results:
        hist = rec.get("history") or []
        if isinstance(hist, str):
            lines.append(hist)
        else:
            lines.extend(str(item) for item in hist)
    return lines


def classify_orchestrate_run(
    payload: dict | None, *, exit_code: int, stderr: str = ""
) -> str:
    """Same-issue class for an outer ``run_orchestrate`` attempt.

    FORMAT/NOOP 0-ok and a missing executor (timeout / unreachable) are
    ``remote-give-up``. ``failed-scope`` / ``failed-role`` / ``refused-fit``
    are ``hard-stop``. Exit 0 is ``ok``. A run the step driver finished (its
    payload carries ``budget``) is never ``remote-give-up``: it already tried
    every endpoint within its attempts and time, so a resume would only repeat it.
    """
    if exit_code == 0:
        return CLASS_OK
    err = stderr or ""
    if payload is None:
        if _NO_HEALTHY in err or exit_code == 2:
            return CLASS_REMOTE
        return CLASS_OTHER
    results = list(payload.get("results") or [])
    statuses = [str(r.get("status") or "") for r in results]
    if any(s in _HARD_STOP_STATUSES for s in statuses):
        return CLASS_HARD
    ok = sum(1 for s in statuses if s == "ok")
    hist = _history_lines(results)
    fmt_noop = any(h.startswith("FORMAT:") or h.startswith("NOOP:") for h in hist)
    give = (
        exit_code == 2
        and ok == 0
        and bool(statuses)
        and (all(s in _GIVE_UP_STATUSES for s in statuses) or fmt_noop)
    )
    if "budget" in payload:
        return CLASS_OTHER
    if give:
        return CLASS_REMOTE
    if _NO_HEALTHY in err:
        return CLASS_REMOTE
    return CLASS_OTHER


_EXPLORE_ONLY_MARK = "NOOP: explore-only"


def _is_explore_only_run(payload: dict | None) -> bool:
    """True when every task in the run ended on the explore-only NOOP.

    The executor fails closed on that reply, so a later resume has to tell it
    something new: an identical prompt repeats the same miss.
    """
    results = list((payload or {}).get("results") or [])
    return bool(results) and all(
        any(str(h).startswith(_EXPLORE_ONLY_MARK) for h in (r.get("history") or []))
        for r in results
    )


def load_run_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _strip_out(extra: list[str]) -> list[str]:
    out: list[str] = []
    skip = False
    for tok in extra:
        if skip:
            skip = False
            continue
        if tok == "--out":
            skip = True
            continue
        out.append(tok)
    return out


def _flag_value(extra: list[str], flag: str) -> str | None:
    """Value of ``--flag V`` or ``--flag=V`` in *extra*; None when absent or dangling."""
    for i, tok in enumerate(extra):
        if tok == flag:
            return extra[i + 1] if i + 1 < len(extra) else None
        if tok.startswith(flag + "="):
            return tok.split("=", 1)[1]
    return None


def with_deadline(extra: list[str]) -> tuple[list[str], float]:
    """*extra* carrying one ``--deadline`` for every orchestrate call of this run.

    An explicit ``--deadline`` wins; else ``--time-budget`` minutes from now; else
    ``$ANCHOR_WORK_TIME_BUDGET``. A malformed value falls back to the default.
    """
    def number(flag: str) -> float | None:
        raw = _flag_value(extra, flag)
        try:
            return float(raw) if raw is not None else None
        except ValueError:
            return None

    given = number("--deadline")
    deadline = run_deadline(given, number("--time-budget"))
    if given is None:
        kept: list[str] = []
        skip = False
        for tok in extra:
            if skip:
                skip = False
                if not tok.startswith("--"):
                    continue  # the malformed value of a dropped --deadline
            if tok == "--deadline":
                skip = True
                continue
            if not tok.startswith("--deadline="):
                kept.append(tok)
        extra = kept + ["--deadline", f"{deadline:.0f}"]
    return extra, deadline


def run_orchestrate_with_resume(
    run_fn,
    dest: Path,
    extra: list[str],
    *,
    resume: bool = True,
    cap: int = RESUME_CAP,
    out_dir: Path | None = None,
    payload_sink: dict | None = None,
) -> int:
    """Call ``run_fn`` up to ``cap`` times on the same remote-give-up class.

    Every call gets one shared ``--deadline`` (now + ``$ANCHOR_WORK_TIME_BUDGET``
    minutes) so resumes spend one time budget, not one each, and no resume starts
    after it. Every resume after an explore-only run passes ``--no-tools-retry``.
    The last run's JSON payload goes to ``payload_sink["payload"]``.
    """
    extra, deadline = with_deadline(_strip_out(list(extra or [])))
    if not resume or cap <= 1:
        cap = 1
    attempt_dir = Path(out_dir) if out_dir is not None else Path(
        tempfile.mkdtemp(prefix="anchor-resume-")
    )
    attempt_dir.mkdir(parents=True, exist_ok=True)
    last_code = 2
    first_class: str | None = None
    explored = False
    for i in range(cap):
        out_path = attempt_dir / f"orchestration_run.resume-{i + 1}.json"
        extra_i = extra + ["--out", str(out_path)]
        if explored:
            extra_i.append("--no-tools-retry")
        last_code = int(run_fn(dest, extra_i))
        payload = load_run_json(out_path) if out_path.is_file() else None
        if payload_sink is not None:
            payload_sink["payload"] = payload
        klass = classify_orchestrate_run(payload, exit_code=last_code)
        if last_code == 0 or klass == CLASS_OK:
            return 0
        if klass != CLASS_REMOTE:
            return last_code
        if first_class is None:
            first_class = klass
        elif klass != first_class:
            return last_code
        explored = explored or _is_explore_only_run(payload)
        if time.time() >= deadline:
            print("[work] time budget spent; not resuming", file=sys.stderr)
            return last_code
        if i + 1 < cap:
            print(
                f"[work] remote give-up; resume {i + 2}/{cap}",
                file=sys.stderr,
            )
    return last_code


def _plan_rel(plans_root: Path, plan_path: Path | str) -> str:
    try:
        return str(
            Path(plan_path).resolve().relative_to(plans_root.resolve())
        ).replace("\\", "/")
    except ValueError:
        return str(plan_path)


def _file_run_incident(
    plans_root: Path,
    plan_rel: str,
    plan_path: Path | str,
    *,
    error: str,
    extra: str | None = None,
) -> None:
    try:
        from incident_plan import file_incident

        info = file_incident(
            plans_root, verb="work", action="claim",
            plan_rel=plan_rel, plan_path=str(plan_path),
            error=error, extra=extra,
        )
        if info:
            print(f"[work_once] filed {info['rel']}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001
        print(f"[work_once] could not file incident plan: {exc}", file=sys.stderr)


def _in_progress_rel(
    plans_root: Path, root: Path, path: str | None, slug: str | None
) -> str | None:
    """Resolve --path/--slug to an ``in-progress/<name>`` rel, or None.

    Bypasses lease-ownership checks on purpose — used only by --recover, which
    then goes through claim_and_move(recover=True).
    """
    if path:
        p = Path(path)
        if not p.is_absolute():
            for c in (Path.cwd() / p, root / p, plans_root / p):
                if c.is_file():
                    p = c
                    break
        if not p.is_file():
            return None
        ref = plan_store.ref_for_path(plans_root, p)
        return ref.rel if ref is not None and ref.lane == "in-progress" else None
    if slug:
        hits = plan_store.lookup(plans_root, "in-progress", slug)
        if hits:
            return hits[0].rel
    return None


def cmd_list(plans_root: Path, worker: Worker, agent_id: str) -> int:
    records = inventory(plans_root, worker, agent_id=agent_id)
    print(format_list_table(records))
    others = inventory_in_progress(plans_root, worker, only_mine=False)
    foreign = [r for r in others if r.owner and r.owner != agent_id]
    if foreign:
        print("\n# in-progress (other agents — ignore):", file=sys.stderr)
        for r in foreign:
            print(f"#   {r.rel}  agent={r.owner}", file=sys.stderr)
    claimed = claimed_rels(plans_root)
    if claimed:
        print("\n# active leases:", file=sys.stderr)
        for rel in sorted(claimed):
            lease = active_lease(plans_root, rel)
            who = lease.agent_id if lease else "?"
            print(f"#   {rel}  agent={who}", file=sys.stderr)
    return 0


def cmd_triage(
    plans_root: Path,
    worker: Worker,
    agent_id: str,
    *,
    ignore_deps: bool = False,
) -> int:
    """Mechanical accept/skip/reject over ready + own in-progress plans.

    No LLM, no network, no claim/move/dispatch — purely a read of already-parsed
    ``PlanRecord``s through :func:`plan_parse.triage_plan`. Safe to run on every
    daemon/fleet-worker poll before anything that would cost tokens. Exit ``0``
    when at least one plan is a **take**, ``1`` otherwise (mirrors ``plan_fit.py``).
    """
    records = inventory(plans_root, worker, agent_id=agent_id)
    if not records:
        print("(no ready or own in-progress plans)")
        return 1
    any_take = False
    for rec in records:
        verdict = triage_plan(rec, worker, ignore_deps=ignore_deps, agent_id=agent_id)
        print(f"{verdict.action.value}: {rec.rel} — {verdict.reason}")
        if verdict.action is TriageAction.TAKE:
            any_take = True
    return 0 if any_take else 1


def bare_candidates(
    plans_root: Path,
    worker: Worker,
    args: argparse.Namespace,
    *,
    skip: set[str] | None = None,
    dupes: dict | None = None,
):
    """Ready plans a bare claim would try, best first.

    The one source of truth for a bare pick: ``pick_claim_one`` claims the first
    candidate it can lease, and ``anchor work --next`` reports the first as
    ``next``, so a preview and the claim cannot disagree. Skips duplicated slugs,
    unmet dependencies and (unless ``args.no_fit_check``) plans outside the
    worker's fit. A candidate the caller fails to claim is skipped on resume.
    """
    if skip is None:
        skip = {r for r in claimed_rels(plans_root) if not r.startswith("in-progress/")}
    skip_now = set(skip)
    if dupes is None:
        dupes = plan_store.duplicate_slugs(plans_root)
    for _ in range(32):
        rec = select_one(
            plans_root,
            worker,
            no_fit_check=args.no_fit_check,
            no_dep_check=args.no_dep_check,
            skip_rels=skip_now,
            agent_id=args.agent_id,
        )
        if rec is None:
            return
        skip_now.add(rec.rel)
        if rec.slug.lower() in dupes:
            msg = plan_store.duplicate_message(dupes[rec.slug.lower()])
            print(f"[work_once] skip {rec.rel}: {msg}", file=sys.stderr)
            continue
        if not rec.deps_met and not args.no_dep_check:
            print(
                f"[work_once] skip {rec.rel}: unmet deps {', '.join(rec.deps_unmet)}",
                file=sys.stderr,
            )
            continue
        # Bare pick only yields ready-lane plans (in-progress is never scanned).
        if not args.no_fit_check and rec.fit not in (Fit.GOOD, Fit.UNKNOWN):
            continue
        yield rec


def pick_claim_one(
    plans_root: Path,
    worker: Worker,
    args: argparse.Namespace,
) -> Path | None:
    """Select one ready plan, move to in-progress/, claim lease. Returns path."""
    # Guard against racing a ready plan another worker is mid-claim on (a lease
    # exists transiently on the ready path before the move). In-progress is never
    # bare-picked, so no resume candidates to preserve here.
    skip = {r for r in claimed_rels(plans_root) if not r.startswith("in-progress/")}
    named = bool(args.slug or args.path)
    dupes = plan_store.duplicate_slugs(plans_root)

    if named:
        wanted = args.slug or plan_store.slug_of_path(Path(args.path))
        if wanted.lower() in dupes:
            msg = plan_store.duplicate_message(dupes[wanted.lower()])
            print(f"[work_once] claim refused: {msg}", file=sys.stderr)
            raise ValueError(msg)
        try:
            rec = select_one(
                plans_root,
                worker,
                no_fit_check=args.no_fit_check,
                no_dep_check=args.no_dep_check,
                slug=args.slug,
                path=args.path,
                agent_id=args.agent_id,
            )
        except ValueError as exc:
            # Hard errors (blocked lane, foreign in-progress) — let main map to exit 2
            print(f"[work_once] {exc}", file=sys.stderr)
            raise
        if rec is None:
            miss = lane_miss(plans_root, args.slug) if args.slug else None
            if miss is None:
                print("[work_once] no matching plan for slug/path", file=sys.stderr)
            else:
                ref, hint = miss
                if ref.lane == IN_PROGRESS_LANE:
                    raise ValueError(f"no matching plan to claim: {hint}")
                print(f"[work_once] no matching plan to claim: {hint}", file=sys.stderr)
            return None
        if not rec.agent_assignable and not args.allow_assigned:
            raise ValueError(
                f"{rec.rel} is assigned to {rec.assignee or 'a human'} "
                "— agents do not complete it"
            )
        if not rec.deps_met and not args.no_dep_check:
            raise ValueError(
                f"unmet Depends on: {', '.join(rec.deps_unmet)}. "
                "Pass allow_unmet_deps=true to override. Notes: "
                + "; ".join(rec.deps_notes)
            )
        if not args.no_fit_check and rec.fit not in (Fit.GOOD, Fit.UNKNOWN):
            print(
                f"[work_once] fit={rec.fit.value} for {rec.rel} "
                f"(preferred={rec.preferred!r}; worker={worker.name}/{worker.tier}) "
                f"— proceeding because target was named",
                file=sys.stderr,
            )
        elif rec.fit == Fit.UNKNOWN:
            print(
                f"[work_once] fit=unknown for {rec.rel} (no Preferred models or names-only miss)",
                file=sys.stderr,
            )
        try:
            lease, dest = claim_and_move(
                plans_root,
                rec.rel,
                args.agent_id,
                ttl_seconds=args.lease_ttl,
                recover=bool(getattr(args, "recover", False)),
            )
        except ClaimError as exc:
            print(f"[work_once] claim failed: {exc}", file=sys.stderr)
            return None
        print(
            f"[work_once] claimed {lease.plan_rel} as {args.agent_id}"
            + (f" (from {lease.origin_rel})" if lease.origin_rel else ""),
            file=sys.stderr,
        )
        return dest

    for rec in bare_candidates(plans_root, worker, args, skip=skip, dupes=dupes):
        if rec.fit == Fit.UNKNOWN and not args.no_fit_check:
            print(
                f"[work_once] fit=unknown for {rec.rel}; taking as eligible",
                file=sys.stderr,
            )
        try:
            lease, dest = claim_and_move(
                plans_root,
                rec.rel,
                args.agent_id,
                ttl_seconds=args.lease_ttl,
            )
        except ClaimError:
            continue
        print(
            f"[work_once] claimed {lease.plan_rel} fit={rec.fit.value} "
            f"as {args.agent_id} (from {lease.origin_rel}; "
            f"worker={worker.name}/{worker.tier})",
            file=sys.stderr,
        )
        return dest
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--root",
        default=".",
        help="project root containing .plans/ (default: cwd)",
    )
    ap.add_argument(
        "--list",
        action="store_true",
        help="list ready plans with fit; do not claim or execute",
    )
    ap.add_argument(
        "--triage",
        action="store_true",
        help="mechanical take/skip/reject over ready + own in-progress plans "
             "(no LLM, no network, no claim); exit 0 if anything is a take",
    )
    ap.add_argument(
        "--once",
        action="store_true",
        help="pick and claim exactly one plan (default if no --list/--max-plans)",
    )
    ap.add_argument(
        "--max-plans",
        type=int,
        default=None,
        metavar="N",
        help="bounded loop: claim up to N plans (still one-at-a-time); for cron",
    )
    ap.add_argument(
        "--watch",
        action="store_true",
        help="stay up: pull on .plans/ events (inotify) with a long poll heartbeat",
    )
    ap.add_argument(
        "--watch-debounce",
        type=float,
        default=None,
        metavar="SEC",
        help="coalesce filesystem bursts (default 0.4s)",
    )
    ap.add_argument(
        "--watch-heartbeat",
        type=float,
        default=None,
        metavar="SEC",
        help="poll fallback interval while --watch (default 300s)",
    )
    ap.add_argument(
        "--watch-cycles",
        type=int,
        default=None,
        metavar="N",
        help="stop after N wakeups (tests); omit to run until signal",
    )
    ap.add_argument("--no-fit-check", action="store_true",
                    help="ignore Preferred-models filter (still one plan per pick)")
    ap.add_argument(
        "--no-dep-check",
        action="store_true",
        help="allow pick/claim even when Depends on are unmet (still state them)",
    )
    ap.add_argument(
        "--allow-assigned",
        action="store_true",
        help="claim a named plan even if its Assignee is a human (default: refuse)",
    )
    ap.add_argument("--slug", help="named plan slug under ready lanes")
    ap.add_argument("--path", help="named plan path (refuses drafts/completed)")
    ap.add_argument(
        "--tier",
        help="worker fit tier: small|mid|reasoner|frontier (or registry tier name)",
    )
    ap.add_argument("--model", help="worker model name for Preferred-models name match")
    ap.add_argument(
        "--effort",
        help="reasoning effort; for Grok family sets effective fit tier "
             "(low→mid, medium/high→reasoner, xhigh→frontier; omit→mid)",
    )
    ap.add_argument(
        "--endpoint",
        help="resolve model+tier from endpoints.yaml by endpoint name",
    )
    ap.add_argument(
        "--local-worker",
        action="store_true",
        help=(
            "treat this worker as local inference even without --endpoint, so the "
            "site load policy (inference_load.py) can cap it"
        ),
    )
    ap.add_argument(
        "--ignore-load",
        action="store_true",
        help="bypass the site inference-load policy for this run (operator override)",
    )
    ap.add_argument("--registry", help="path to endpoints.yaml")
    ap.add_argument(
        "--agent-id",
        default=None,
        help="claim identity (default: work-once-$USER or work-once)",
    )
    ap.add_argument(
        "--lease-ttl",
        type=int,
        default=DEFAULT_TTL_SECONDS,
        help=f"lease TTL seconds (default {DEFAULT_TTL_SECONDS})",
    )
    ap.add_argument(
        "--print-only",
        action="store_true",
        default=True,
        help="print claimed plan path(s) to stdout (default)",
    )
    run_g = ap.add_mutually_exclusive_group()
    run_g.add_argument(
        "--run",
        action="store_true",
        help="alias of the default: invoke orchestrate.py after claim; exit 0 parks in review-needed/",
    )
    run_g.add_argument(
        "--no-run",
        action="store_true",
        help="claim only; do not invoke orchestrate.py",
    )
    ap.add_argument(
        "--no-finish",
        action="store_true",
        help="with --run, leave the plan in in-progress/ even when orchestrate exits 0",
    )
    ap.add_argument(
        "--no-commit",
        action="store_true",
        help="with --run, skip commit-prep + feature-branch commit (apply-only)",
    )
    ap.add_argument(
        "--no-resume",
        action="store_true",
        help="do not retry orchestrate after a FORMAT/NOOP or remote-give-up "
             "(also ANCHOR_WORK_RESUME=0)",
    )
    ap.add_argument(
        "--release",
        metavar="PLAN_REL",
        help="release lease for plan rel (e.g. in-progress/foo.md) and exit",
    )
    ap.add_argument(
        "--heartbeat",
        metavar="PLAN_REL",
        help="extend your lease on an in-progress plan (e.g. in-progress/foo.md) and exit",
    )
    ap.add_argument(
        "--recover",
        action="store_true",
        help=(
            "take over an in-progress plan whose lease has expired past the long "
            "TTL (crashed agent); requires --path or --slug. Never reclaims an "
            "active foreign lease."
        ),
    )
    ap.add_argument(
        "--park",
        choices=("ambiguous", "blocked"),
        help="move PLAN into ambiguous/ or blocked/ (use with --path or --slug)",
    )
    ap.add_argument(
        "--return-ready",
        action="store_true",
        help="move plan back to bugs|features (with --path/--slug); drops lease",
    )
    ap.add_argument(
        "--target-lane",
        choices=("bugs", "features"),
        help="with --return-ready, destination ready lane (default: origin or features)",
    )
    ap.add_argument(
        "--ensure-worktree",
        action="store_true",
        help=(
            "after claim, ensure a per-agent git worktree (var/worktrees/<agent-id>/) "
            "and print WORKTREE=… lines; uses worktree_for_agent.py"
        ),
    )
    ap.add_argument(
        "orchestrate_args",
        nargs="*",
        help="extra args after -- forwarded to orchestrate when using --run",
    )
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    plans_root = plans_root_for(root)
    if not plans_root.is_dir():
        print(f"[work_once] no .plans/ under {root}", file=sys.stderr)
        return 2

    if args.agent_id is None:
        user = os.environ.get("USER") or os.environ.get("USERNAME") or "agent"
        args.agent_id = f"work-once-{user}"

    if args.release:
        try:
            ok = release(plans_root, args.release, agent_id=args.agent_id, force=True)
        except ClaimError as exc:
            print(f"[work_once] {exc}", file=sys.stderr)
            return 2
        print("released" if ok else "no lease", args.release)
        return 0

    if args.heartbeat:
        try:
            lease = renew(
                plans_root, args.heartbeat, args.agent_id, ttl_seconds=args.lease_ttl
            )
        except ClaimError as exc:
            print(f"[work_once] {exc}", file=sys.stderr)
            return 2
        print(
            f"[work_once] heartbeat {lease.plan_rel} as {lease.agent_id}; "
            f"expires_at={lease.expires_at}",
            file=sys.stderr,
        )
        print(lease.plan_rel)
        return 0

    if args.recover:
        if not args.path and not args.slug:
            print("[work_once] --recover requires --path or --slug", file=sys.stderr)
            return 2
        rel = _in_progress_rel(plans_root, root, args.path, args.slug)
        if rel is None:
            print(
                "[work_once] --recover needs an existing in-progress plan path/slug",
                file=sys.stderr,
            )
            return 1
        try:
            lease, dest = claim_and_move(
                plans_root,
                rel,
                args.agent_id,
                ttl_seconds=args.lease_ttl,
                recover=True,
            )
        except ClaimError as exc:
            print(f"[work_once] recover failed: {exc}", file=sys.stderr)
            return 2
        print(
            f"[work_once] recovered {lease.plan_rel} as {args.agent_id}",
            file=sys.stderr,
        )
        print(dest)
        return 0

    if args.park or args.return_ready:
        if not args.path and not args.slug:
            print("[work_once] --park / --return-ready require --path or --slug", file=sys.stderr)
            return 2
        try:
            from plan_select import resolve_target

            # resolve under ready/in-progress; for park also allow resolving by path
            rec = None
            if args.path:
                p = Path(args.path)
                if not p.is_absolute():
                    for c in (Path.cwd() / p, root / p, plans_root / p):
                        if c.is_file():
                            p = c
                            break
                if p.is_file():
                    ref = plan_store.ref_for_path(plans_root, p)
                    if ref is None:
                        print(f"[work_once] path outside .plans/: {p}", file=sys.stderr)
                        return 2
                    rec_rel = ref.rel
                else:
                    print(f"[work_once] plan not found: {args.path}", file=sys.stderr)
                    return 2
            else:
                rec = resolve_target(
                    plans_root, slug=args.slug, agent_id=args.agent_id
                )
                if rec is None:
                    # try in-progress by slug without ownership for error message
                    for lane in ("in-progress", "bugs", "features", "ambiguous", "blocked"):
                        hits = plan_store.lookup(plans_root, lane, args.slug)
                        if hits:
                            rec_rel = hits[0].rel
                            break
                    else:
                        print(f"[work_once] no plan for slug {args.slug!r}", file=sys.stderr)
                        return 1
                else:
                    rec_rel = rec.rel

            if args.park:
                dest = park(
                    plans_root, rec_rel, args.park, agent_id=args.agent_id
                )
                print(dest)
                print(f"[work_once] parked → {args.park}/", file=sys.stderr)
                return 0
            dest = return_to_ready(
                plans_root,
                rec_rel,
                agent_id=args.agent_id,
                target_lane=args.target_lane,
            )
            print(dest)
            print("[work_once] returned to ready", file=sys.stderr)
            return 0
        except ClaimError as exc:
            print(f"[work_once] {exc}", file=sys.stderr)
            return 2
        except ValueError as exc:
            print(f"[work_once] {exc}", file=sys.stderr)
            return 2

    try:
        worker = resolve_worker(args)
    except SystemExit as exc:
        if exc.code not in (0, None):
            return 2 if isinstance(exc.code, int) and exc.code != 1 else int(exc.code or 2)
        raise

    if args.list:
        return cmd_list(plans_root, worker, args.agent_id)

    if args.triage:
        return cmd_triage(
            plans_root, worker, args.agent_id, ignore_deps=args.no_dep_check
        )

    if args.watch:
        return _watch_loop(root, plans_root, worker, args)

    return _claim_loop(root, plans_root, worker, args)


def _one_claim(root: Path, plans_root: Path, worker, args) -> tuple[int, int]:
    """Run one pull. Returns (exit_code, picked_count). exit 1 = idle, 2 = hard."""
    refusal = load_gate(root, worker, args)
    if refusal is not None:
        print(f"[work_once] {refusal} — not claiming", file=sys.stderr)
        return 1, 0
    try:
        plan_path = pick_claim_one(plans_root, worker, args)
    except ValueError as exc:
        print(f"[work_once] {exc}", file=sys.stderr)
        return 2, 0
    except FileNotFoundError as exc:
        print(f"[work_once] {exc}", file=sys.stderr)
        return 2, 0
    if plan_path is None:
        return 1, 0
    print(plan_path)
    extra = list(args.orchestrate_args)
    worktree_path = None
    slug = plan_slug(plan_path)
    if args.ensure_worktree:
        try:
            from worktree_for_agent import WorktreeError, ensure_worktree

            rec = ensure_worktree(root, args.agent_id, slug=slug)
            worktree_path = rec.path
            print(f"WORKTREE={rec.path}")
            print(f"BRANCH={rec.branch}")
            print(f"INTEGRATION={rec.integration}")
            print(
                f"[work_once] worktree ready — run code edits in {rec.path}",
                file=sys.stderr,
            )
            if "--worktree" not in extra:
                extra = ["--worktree", str(rec.path), *extra]
        except WorktreeError as exc:
            print(f"[work_once] worktree ensure failed: {exc}", file=sys.stderr)
            rel = _plan_rel(plans_root, plan_path)
            try:
                dest = return_to_ready(
                    plans_root, rel, agent_id=args.agent_id
                )
                print(
                    f"[work_once] released claim after ensure failure → {dest}",
                    file=sys.stderr,
                )
            except Exception as rel_exc:  # noqa: BLE001
                print(
                    f"[work_once] could not release claim: {rel_exc}",
                    file=sys.stderr,
                )
            _file_run_incident(
                plans_root, rel, plan_path,
                error=f"worktree ensure failed: {exc}",
            )
            return 2, 0
        except Exception as exc:  # noqa: BLE001
            print(f"[work_once] worktree ensure failed: {exc}", file=sys.stderr)
            _file_run_incident(
                plans_root, _plan_rel(plans_root, plan_path), plan_path,
                error=f"worktree ensure failed: {exc}",
            )
            return 2, 0
    if not args.no_run:
        if not args.no_fit_check:
            from plan_select import Fit, classify_fit, preferred_from_plan_text

            pref = preferred_from_plan_text(
                Path(plan_path).read_text(encoding="utf-8", errors="replace")
            )
            fit = classify_fit(worker, pref)
            if fit is Fit.UNDERQUALIFIED:
                print(
                    f"[work_once] refuse --run: underqualified "
                    f"(preferred={pref!r}; worker={worker.name}/{worker.tier}) "
                    f"— use --no-fit-check to override",
                    file=sys.stderr,
                )
                return 2, 1
        extra = orchestrate_identity_args(args) + extra
        if "--worktree" not in extra:
            from worktree_for_agent import WorktreeError

            try:
                extra = extra + orchestrate_worktree_args(root, args.agent_id, slug)
            except WorktreeError as exc:
                print(
                    f"[work_once] refuse --run: {exc}\n"
                    f"[work_once] plan stays in in-progress/; lease left on plan",
                    file=sys.stderr,
                )
                return 2, 1
            if "--worktree" in extra:
                i = extra.index("--worktree")
                if i + 1 < len(extra):
                    worktree_path = Path(extra[i + 1])
        code = run_orchestrate_with_resume(
            run_orchestrate,
            plan_path,
            extra,
            resume=resume_enabled(bool(getattr(args, "no_resume", False))),
        )
        from commit_prep import (
            PARTIAL_RUN_EXIT,
            UNVERIFIED_RUN_EXIT,
            after_partial_run,
            after_run_success,
        )

        kept_work = (PARTIAL_RUN_EXIT, UNVERIFIED_RUN_EXIT)
        wt = worktree_path
        if wt is None and "--worktree" in extra:
            i = extra.index("--worktree")
            if i + 1 < len(extra):
                wt = Path(extra[i + 1])
        if code != 0:
            if code not in kept_work:  # kept work is resumable, not a failure
                _file_run_incident(
                    plans_root, _plan_rel(plans_root, plan_path), plan_path,
                    error=f"orchestrate.py exited {code}; plan stays in in-progress/",
                    extra=f"orchestrate_exit={code}",
                )
            if code in kept_work:
                kept = after_partial_run(
                    wt,
                    slug,
                    plan_path,
                    no_commit=bool(getattr(args, "no_commit", False)),
                )
                print(f"[work_once] {kept}", file=sys.stderr)
            print(
                f"[work_once] orchestrate exit {code}; lease left on plan "
                f"(release with --release or wait for TTL)",
                file=sys.stderr,
            )
            return (2 if code in kept_work else code), 1
        prep = after_run_success(
            wt,
            slug,
            plan_path,
            no_commit=bool(getattr(args, "no_commit", False)),
        )
        if not prep.ok:
            print(
                f"[work_once] commit-prep red: {prep.error}; plan stays in-progress/",
                file=sys.stderr,
            )
            _file_run_incident(
                plans_root, _plan_rel(plans_root, plan_path), plan_path,
                error=f"commit-prep red: {prep.error}; plan stays in in-progress/",
                extra="commit-prep red",
            )
            return 2, 1
        if prep.sha:
            print(f"[work_once] committed {prep.sha} on feature/{slug}", file=sys.stderr)
        if not args.no_finish:
            try:
                rel = str(plan_path.resolve().relative_to(plans_root.resolve()))
                evidence = check_finish(root, plan_path)
                if not evidence.ok:
                    print(
                        f"[work_once] auto-finish refused: {evidence.reason} "
                        "(stay in-progress; empty claims do not enter review-needed/)",
                        file=sys.stderr,
                    )
                    return 0, 1
                dest = finish_to_review(plans_root, rel, args.agent_id)
                print(
                    f"[work_once] orchestrate exit 0 → {dest.relative_to(plans_root)}",
                    file=sys.stderr,
                )
            except ClaimError as exc:
                print(f"[work_once] auto-finish skipped: {exc}", file=sys.stderr)
    return 0, 1


def _claim_loop(root: Path, plans_root: Path, worker, args) -> int:
    max_n = args.max_plans
    if max_n is None:
        max_n = 1
    if max_n < 1:
        print("[work_once] --max-plans must be >= 1", file=sys.stderr)
        return 2
    if args.slug or args.path:
        max_n = 1
    picked = 0
    last_hard = 1
    for _ in range(max_n):
        code, n = _one_claim(root, plans_root, worker, args)
        if code == 2:
            return 2
        if n == 0:
            if picked == 0:
                print(
                    "[work_once] nothing to do "
                    "(empty ready lanes, no model-fit plan, or all claimed)",
                    file=sys.stderr,
                )
                return 1
            break
        picked += n
        last_hard = code
        if args.slug or args.path:
            break
        if args.once and args.max_plans is None:
            break
    return 0 if picked else last_hard


def _watch_loop(root: Path, plans_root: Path, worker, args) -> int:
    import plan_watch

    debounce = (
        plan_watch.DEFAULT_DEBOUNCE_S
        if args.watch_debounce is None
        else args.watch_debounce
    )
    heartbeat = (
        plan_watch.DEFAULT_HEARTBEAT_S
        if args.watch_heartbeat is None
        else args.watch_heartbeat
    )
    watch = plan_watch.open_watch(plans_root)
    print(
        f"[work_once] watching {plans_root} debounce={debounce}s heartbeat={heartbeat}s",
        file=sys.stderr,
    )
    picked = 0
    last = 1
    for reason in plan_watch.run_loop(
        watch,
        debounce_s=debounce,
        heartbeat_s=heartbeat,
        cycles=args.watch_cycles,
        on_event=lambda r: plan_watch.publish_mqtt_poke() if r == "inotify" else None,
    ):
        print(f"[work_once] wake ({reason})", file=sys.stderr)
        code, n = _one_claim(root, plans_root, worker, args)
        if code == 2:
            return 2
        picked += n
        last = code
        if n == 0:
            print("[work_once] idle after wake", file=sys.stderr)
    return 0 if picked else last


if __name__ == "__main__":
    sys.exit(main())
