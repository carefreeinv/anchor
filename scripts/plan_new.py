#!/usr/bin/env python3
"""Place a validated plan as a **P1** ready plan — the machine half of ``/work <description>``.

Writes ``.plans/<lane>/<slug>.local.md`` (``--shared`` writes ``<slug>.md``), never
``drafts/``: this is not a draft promotion. The slug must be unique across **all**
lanes. The body must already carry real ``## Goal`` / ``## Steps`` / ``## Done when``
sections; ``Priority: P1`` is forced (and ``Value: high`` for features).

With ``--outranked``, after placement it runs the same bare pick ``/work`` uses and
reports whether the new plan would be worked now or is queued behind another plan.

Exit codes: 0 placed · 2 invalid input/body · 3 slug collision.

Usage:
  python scripts/plan_new.py --slug fix-login --lane auto --body-file plan.md --root .
  python scripts/plan_new.py --slug fix-login --body-file plan.md --outranked --tier mid --json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import plan_store
from plan_select import select_one, worker_with_effort

READY_LANES = ("bugs", "features")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_SECTION_RE = re.compile(r"^##\s+(Goal|Steps|Done when)\s*$", re.MULTILINE)
_PLACEHOLDER_RE = re.compile(r"<[^>]+>|TODO|TBD|placeholder", re.IGNORECASE)
_PRIORITY_RE = re.compile(r"^-\s+\*\*Priority:\*\*\s*\S+", re.MULTILINE)
_VALUE_RE = re.compile(r"^-\s+\*\*Value:\*\*\s*\S+", re.MULTILINE)
_TITLE_RE = re.compile(r"^#\s+(?:Plan:\s*)?(.+)$", re.MULTILINE)


def _validate_body(body: str) -> str | None:
    """Return an error string when the body is not a real plan, else None."""
    found = {m.group(1).lower() for m in _SECTION_RE.finditer(body)}
    sections = {"goal": "Goal", "steps": "Steps", "done when": "Done when"}
    for key, heading in sections.items():
        if key not in found:
            return f"missing ## {heading} section"
    for key, heading in sections.items():
        m = re.search(
            rf"^##\s+{re.escape(heading)}\s*\n+(.+?)(?=^##\s|\Z)",
            body, re.MULTILINE | re.DOTALL | re.IGNORECASE,
        )
        text = m.group(1) if m else ""
        if len(text.strip()) < 10:
            return f"## {heading} is empty or too thin"
        if _PLACEHOLDER_RE.search(text):
            return f"## {heading} still contains a placeholder"
    return None


def _force_priority(body: str, lane: str) -> str:
    """Force ``Priority: P1`` (and ``Value: high`` for features)."""
    if _PRIORITY_RE.search(body):
        body = _PRIORITY_RE.sub("- **Priority:** P1", body, count=1)
    else:
        body = body.replace("\n## ", "\n- **Priority:** P1\n\n## ", 1)
    if lane == "features":
        if _VALUE_RE.search(body):
            body = _VALUE_RE.sub("- **Value:** high", body, count=1)
        elif _PRIORITY_RE.search(body):
            body = _PRIORITY_RE.sub("- **Value:** high\n- **Priority:** P1", body, count=1)
    return body


def _slug_collision(plans: Path, slug: str) -> str | None:
    for lane in plan_store.lane_names(plans):
        for suffix in (".md", ".local.md"):
            if (plans / lane / f"{slug}{suffix}").exists():
                return f"{lane}/{slug}{suffix}"
    return None


def place_plan(
    plans: Path,
    *,
    slug: str,
    lane: str,
    body: str,
    shared: bool,
) -> tuple[Path | None, str | None]:
    """Validate + atomically write the plan. Returns (path, error)."""
    if not _SLUG_RE.match(slug):
        return None, f"invalid slug {slug!r} (use lowercase kebab-case)"
    if lane not in READY_LANES:
        return None, f"lane must be one of {READY_LANES}, got {lane!r}"
    err = _validate_body(body)
    if err:
        return None, err
    hit = _slug_collision(plans, slug)
    if hit:
        return None, f"slug already exists as {hit}"
    body = _force_priority(body, lane)
    lane_dir = plans / lane
    lane_dir.mkdir(parents=True, exist_ok=True)
    dest = lane_dir / (f"{slug}.md" if shared else f"{slug}.local.md")
    fd, tmp = tempfile.mkstemp(dir=lane_dir, prefix=".plan-new-", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(body)
            if not body.endswith("\n"):
                fh.write("\n")
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return dest, None


def _outranked(plans: Path, dest: Path, args: argparse.Namespace) -> dict:
    worker = worker_with_effort(
        args.model or "plan-new", args.tier or "mid", args.effort,
    )
    winner = select_one(plans, worker, no_fit_check=args.no_fit_check)
    rel = dest.relative_to(plans).as_posix()
    if winner is None or winner.rel != rel:
        if winner is None:
            return {"path": rel, "picked": True, "winner": None, "reason": "bare pick found only this plan"}
        reason = "bug lane" if winner.lane == "bugs" and dest.parent.name == "features" else (
            f"bare pick chose {winner.rel}"
        )
        return {"path": rel, "picked": False, "winner": winner.rel, "reason": reason}
    return {"path": rel, "picked": True, "winner": None, "reason": "bare pick chose this plan"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="plan_new.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--root", default=".", help="project root containing .plans/ (default: cwd)")
    ap.add_argument("--slug", help="plan slug (default: derived from the body title)")
    ap.add_argument("--lane", choices=("auto", *READY_LANES), default="auto",
                    help="target ready lane; auto infers bugs vs features from the body")
    ap.add_argument("--body-file", required=True, help="markdown file with the full plan body")
    ap.add_argument("--shared", action="store_true",
                    help="write <slug>.md (tracked) instead of <slug>.local.md (private default)")
    ap.add_argument("--outranked", action="store_true",
                    help="after placement, report whether the bare pick would work this plan now")
    ap.add_argument("--tier", help="worker fit tier for the bare pick (small|mid|reasoner|frontier)")
    ap.add_argument("--model", help="worker model name for the bare pick")
    ap.add_argument("--effort", help="worker reasoning effort for the bare pick")
    ap.add_argument("--no-fit-check", action="store_true", help="bare pick ignores model fit")
    ap.add_argument("--json", action="store_true", help="print the JSON result")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    plans = plan_store.plans_root_for(root)
    if not plans.is_dir():
        print(f"[plan_new] no .plans/ under {root}", file=sys.stderr)
        return 2

    try:
        body = Path(args.body_file).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"[plan_new] cannot read body file: {exc}", file=sys.stderr)
        return 2

    slug = args.slug
    if not slug:
        from anchor_ops import kebab_slug

        m = _TITLE_RE.search(body)
        slug = kebab_slug(m.group(1)) if m else ""
    if not slug or not _SLUG_RE.match(slug):
        print("[plan_new] could not derive a valid slug; pass --slug", file=sys.stderr)
        return 2

    lane = args.lane
    if lane == "auto":
        from anchor_ops import infer_ready_lane

        inferred = infer_ready_lane(body)
        if inferred is None:
            print("[plan_new] cannot infer lane (ambiguous); pass --lane bugs|features",
                  file=sys.stderr)
            return 2
        lane, why = inferred
        print(f"[plan_new] lane: {lane} ({why})", file=sys.stderr)

    dest, err = place_plan(plans, slug=slug, lane=lane, body=body, shared=args.shared)
    if err:
        print(f"[plan_new] {err}", file=sys.stderr)
        return 3 if "already exists" in err else 2

    result = {"path": dest.relative_to(plans).as_posix(), "picked": None,
              "winner": None, "reason": None}
    if args.outranked:
        result.update(_outranked(plans, dest, args))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"placed {result['path']}")
        if args.outranked:
            if result["picked"]:
                print("work now: this plan is the bare pick")
            else:
                print(f"queued behind {result['winner']} ({result['reason']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
