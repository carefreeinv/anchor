#!/usr/bin/env python3
"""model-fleet MCP server — lets an orchestrating agent (Claude Code, Grok Build, or a
local planner) delegate work to the hardware fleet (swarm tier, H100 tier, Space-1)
instead of burning frontier credits on keystrokes.

Run: python server.py    (needs: pip install "mcp[cli]>=1.2.0,<3" requests pyyaml)
Claude Code: claude mcp add model-fleet -- python /path/to/mcp/model-fleet/server.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# MCP SDK 2.0 renamed FastMCP to MCPServer and moved it out of
# `mcp.server.fastmcp`, which no longer exists. The decorator surface this server
# uses (tool/prompt/resource) and `run()` are identical across both majors, so a
# two-name shim keeps one implementation working on either — rather than pinning
# operators to a line that is already end-of-life, or breaking everyone still on v1.
try:  # SDK 2.x
    from mcp.server import MCPServer
except ImportError:  # SDK 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer


def _bootstrap_root() -> Path:
    """Minimal root guess used only to locate ``scripts/`` before anchor_client
    is importable. Mirrors anchor_client.project_root_from's mcp/ case; REPO is
    reassigned to the real resolver's output right after the import below."""
    here = Path(__file__).resolve().parent
    if here.parent.name == "mcp" and here.parent.parent.name == ".anchor":
        return here.parent.parent.parent
    if here.parent.name == "mcp":
        return here.parent.parent
    return here.parents[2]


REPO = _bootstrap_root()
for _scripts in (REPO / ".anchor" / "scripts", REPO / "scripts"):
    if _scripts.is_dir():
        sys.path.insert(0, str(_scripts))
        break

from anchor_client import (  # noqa: E402
    EmptyAssistantText,
    Fleet,
    TypedJudgmentError,
    has_required_footer,
    load_prompt,
    project_root_from,
    typed_judgments_enabled,
)
from inference_load import (  # noqa: E402
    endpoint_refusal,
    get_load_policy,
    load_config,
)
from router import endpoint_detail, summarize_endpoints  # noqa: E402

REPO = project_root_from(Path(__file__))

mcp = MCPServer("model-fleet")
_fleet: Fleet | None = None


def fleet() -> Fleet:
    global _fleet
    if _fleet is None:
        _fleet = Fleet()
    return _fleet


def load_refusal(endpoint, root=None) -> str | None:  # noqa: ANN001 — anchor_client.Endpoint
    """Site-load refusal for *endpoint* (see inference_load.endpoint_refusal)."""
    return endpoint_refusal(endpoint, root or REPO)


@mcp.tool()
def list_fleet() -> str:
    """One capped summary line per fleet endpoint (name, tier, context size, capability
    phrase) plus role→tier routing. Deliberately no base_url/model/quirk detail — call
    lookup_endpoint(name) for full non-secret detail on one endpoint you actually need.

    Local endpoints and the site inference-load level are appended when a load
    policy is configured."""
    f = fleet()
    lines = summarize_endpoints(f)
    lines.append("\nroles: " + ", ".join(f"{r}→{t}" for r, t in f.roles.items()))
    cfg = load_config(REPO)
    if cfg.enabled:
        policy = get_load_policy(REPO, cfg)
        lines.append(
            f"\nsite load: {policy.describe()} — local tiers allowed: "
            f"{', '.join(policy.tiers()) or 'none'}"
        )
    return "\n".join(lines)


@mcp.tool()
def lookup_endpoint(name: str) -> str:
    """Full non-secret detail (base_url, model, quirks) for one fleet endpoint by name.
    Use this after list_fleet's summary names the endpoint you need more detail on —
    full detail is resolved on demand, never pasted into context by default. Never
    returns an API key: those come from ANCHOR_API_KEY at request time, not the
    registry."""
    return endpoint_detail(fleet(), name)


@mcp.tool()
def delegate(task_spec: str, role: str = "executor", thinking: bool = False) -> str:
    """Send a self-contained Anchor task spec to the fleet; returns the worker's output.
    role: executor | critic | tuner | planner. The spec must contain everything the
    worker needs — fleet workers have NO access to this conversation.
    Output is format-checked; a missing footer is returned as an error for retry.
    If the picked endpoint is local and the site inference-load policy bars it, the
    call returns a LOAD-LIMITED refusal immediately instead of sending work."""
    ep = fleet().pick(role)
    refused = load_refusal(ep)
    if refused:
        return refused
    system = load_prompt("anchor/system-prompts/mythos-core.md")
    out = ep.chat([{"role": "system", "content": system},
                   {"role": "user", "content": task_spec}],
                  thinking=thinking or role in {"planner", "critic"})
    header = f"[fleet: {ep.name} / {ep.model} / role={role}]\n\n"
    if not has_required_footer(out):
        return (header + "FORMAT-FAIL: worker output missing required footer "
                "(## Result / ## How to verify). Treat as unverified:\n\n" + out)
    return header + out


@mcp.tool()
def delegate_parallel_review(task_spec: str, work: str) -> str:
    """Space-1-style verify-twice: run TWO independent critic passes in fresh contexts
    and report whether they agree. Use for high-stakes accept/reject decisions."""
    f = fleet()
    template = load_prompt("anchor/templates/review.md")
    system = load_prompt("anchor/system-prompts/mythos-core.md")
    prompt = (f"You are the critic. Review only; do not fix.\n\nTEMPLATE:\n{template}\n\n"
              f"SPEC:\n{task_spec}\n\nWORK:\n{work}")
    verdicts = []
    for i in range(2):
        ep = f.pick("critic")
        # Two independent passes are the point; running only one because the
        # other endpoint is capped would silently weaken the check.
        refused = load_refusal(ep)
        if refused:
            return refused
        out = ep.chat([{"role": "system", "content": system},
                       {"role": "user", "content": prompt}], thinking=True)
        v = "ACCEPT" if "ACCEPT" in out.upper() else ("REVISE" if "REVISE" in out.upper() else "ESCALATE")
        verdicts.append((ep.name, v, out))
    agree = verdicts[0][1] == verdicts[1][1]
    head = (f"AGREEMENT: {verdicts[0][1]}" if agree
            else f"DISAGREEMENT ({verdicts[0][1]} vs {verdicts[1][1]}) — HOLD for human/frontier review")
    body = "\n\n".join(f"--- critic {n} ({v}) ---\n{o[:3000]}" for n, v, o in verdicts)
    return f"{head}\n\n{body}"


JUDGE_SYSTEM = (
    "You answer with exactly one JSON object and nothing else: "
    '{"answer": "<one of the choices>"}. The answer must be one of the '
    "choices given in the question; never explain, never add keys."
)


@mcp.tool()
def judge(question: str, choices: list[str], role: str = "tuner") -> str:
    """Opt-in typed judgment: a closed-set decision answered as structured output
    (JSON schema, tiny max_tokens) instead of a free-form chat completion, so
    classifications/verifications cost a handful of tokens. NEVER required —
    when typed judgments are off (the default), this returns a one-line refusal
    naming the opt-in and `delegate` remains the way to send work.

    Opt in globally with ANCHOR_TYPED_JUDGMENTS=1 or per endpoint with the
    `typed_judgments: true` quirk in endpoints.yaml. `choices` must be a
    non-empty list of the allowed answers; returns JSON
    {"endpoint": ..., "answer": ...}. If the picked endpoint is local and the
    site inference-load policy bars it, returns a LOAD-LIMITED refusal instead
    of sending anything."""
    cleaned = [str(c).strip() for c in (choices or []) if str(c).strip()]
    if not cleaned:
        return "JUDGE-ERROR: choices must be a non-empty list of allowed answers"
    f = fleet()
    try:
        ep = f.pick(role)
    except LookupError as exc:
        return f"JUDGE-ERROR: {exc}"
    if not typed_judgments_enabled(ep):
        return (
            "typed judgments are OFF (opt-in: ANCHOR_TYPED_JUDGMENTS=1, or the "
            "endpoint's `typed_judgments: true` quirk). Nothing was sent; use "
            "delegate() for a free-form chat completion."
        )
    refused = load_refusal(ep)
    if refused:
        return refused
    try:
        answer = ep.judge_choice(
            [{"role": "system", "content": JUDGE_SYSTEM},
             {"role": "user", "content": f"CHOICES: {', '.join(cleaned)}\n\nQUESTION:\n{question}"}],
            choices=cleaned, name="fleet_judgment", max_tokens=64,
        )
    except (TypedJudgmentError, EmptyAssistantText) as exc:
        return f"JUDGE-ERROR: {exc}"
    return json.dumps({"endpoint": ep.name, "answer": answer})


@mcp.tool()
def fleet_health() -> str:
    """Ping every endpoint with a 1-token request; report reachable/unreachable.

    Diagnostics stay ungated by the load policy — you need to see a box come back
    before the cap lifts — but capped endpoints are labelled."""
    results = []
    for e in fleet().endpoints:
        capped = " CAPPED" if load_refusal(e) else ""
        try:
            e.chat([{"role": "user", "content": "ping"}], max_tokens=1, timeout=15)
            results.append(f"OK    {e.name} [{e.tier}]{capped}")
        except Exception as ex:
            results.append(f"DOWN  {e.name} [{e.tier}]{capped} — {str(ex)[:80]}")
    return "\n".join(results)


if __name__ == "__main__":
    mcp.run()
