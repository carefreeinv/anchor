"""CLI/MCP parity contract: one program, two transports, one registry.

``anchor ops --json`` and the MCP ``anchor://operations`` resource both derive
from ``anchor_ops.REGISTRY`` and must agree; a test fails when an operation is
added to one transport only without a declared disposition.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "mcp" / "project-orchestrator"))

import anchor_cli  # noqa: E402
import anchor_ops  # noqa: E402
import server  # noqa: E402
from anchor_ops import Ctx, Mode, NeverAnswers  # noqa: E402
from coordinator import build_config  # noqa: E402
from test_project_orchestrator import _plans_tree, _write  # noqa: E402

# Tools that are coordinator-native (not backed by an anchor_ops operation).
COORDINATOR_NATIVE = {
    "project_info",
    "plans_list",
    "plan_read",
    "plans_inventory_for_deps",
    "plans_suggest_dependencies",
    "plans_stale_report",
    "conventions_get",
}


def _cli_ops_json(root: Path) -> dict:
    out = io.StringIO()
    code = anchor_cli.main(
        ["ops", "--json", "--root", str(root)],
        stdin=io.StringIO(), stdout=out, env={}, read=lambda _p: (_ for _ in ()).throw(EOFError),
    )
    assert code == 0
    return json.loads(out.getvalue())


def test_catalog_covers_every_registered_operation():
    catalog = anchor_ops.operations_catalog()
    names = [op["name"] for op in catalog["operations"]]
    assert sorted(names) == sorted(anchor_ops.REGISTRY.keys())
    assert catalog["schema_version"] == 1
    assert catalog["verbs"] == list(anchor_ops.VERBS)


def test_every_operation_has_cli_route_and_declared_mcp_disposition():
    catalog = anchor_ops.operations_catalog()
    for op in catalog["operations"]:
        assert op["verb"] in anchor_ops.VERBS, f"{op['name']}: verb not routable"
        assert op["mcp"]["disposition"] != "undeclared", f"{op['name']}: no MCP disposition"
        if op["mcp"]["disposition"] == "exposed" and op["name"] != "ops.catalog":
            for tool in op["mcp"]["detail"].split(","):
                tool = tool.strip()
                assert anchor_ops.MCP_ALIASES.get(tool) == op["name"], (
                    f"{op['name']}: tool {tool} not aliased back"
                )


def test_anchor_ops_json_headless_matches_catalog(tmp_path):
    _plans_tree(tmp_path)
    doc = _cli_ops_json(tmp_path)
    assert doc["verb"] == "ops" and doc["action"] == "catalog"
    assert doc["result"]["catalog"] == anchor_ops.operations_catalog()
    blob = json.dumps(doc)
    assert ".plans" not in blob  # structure only: no plan paths, no secrets
    assert "API_KEY" not in blob


def test_mcp_catalog_resource_equals_cli_catalog(tmp_path):
    _plans_tree(tmp_path)
    cli_catalog = _cli_ops_json(tmp_path)["result"]["catalog"]
    mcp_doc = json.loads(server.operations_catalog())
    assert mcp_doc == cli_catalog
    assert server.CATALOG_RESOURCE_URI == "anchor://operations"


def test_no_orphan_mcp_tools_and_no_missing_exposed_tools():
    tools = set(server._TOOL_FUNCS)
    for tool, op_name in anchor_ops.MCP_ALIASES.items():
        assert tool in tools, f"alias {tool} -> {op_name} not registered on the server"
    for tool in tools:
        assert tool in anchor_ops.MCP_ALIASES or tool in COORDINATOR_NATIVE, (
            f"orphan MCP tool {tool}: no registry entry"
        )
    for op_name, (disposition, detail) in anchor_ops.MCP_DISPOSITION.items():
        if disposition == "exposed" and op_name != "ops.catalog":
            for tool in detail.split(","):
                assert tool.strip() in tools, f"{op_name} declared exposed but {tool} missing"


def _norm(env: dict) -> dict:
    """Normalize an envelope for cross-transport comparison (mode string differs)."""
    return {
        "exit_code": env.get("exit_code"),
        "result": env.get("result"),
        "pending": [
            {k: v for k, v in p.items() if k != "detail"} for p in env.get("pending", [])
        ],
        "error": env.get("error"),
    }


def _cli_envelope(op_name: str, params, root: Path) -> dict:
    res = anchor_ops.run(op_name, params, NeverAnswers(),
                         Ctx(mode=Mode(False, "cli"), agent_id="parity"))
    return res.to_json(Mode(False, "cli"))


@pytest.mark.parametrize("op_name,params", [
    ("work.list", anchor_ops.WorkListParams(root="")),
    ("review.list", anchor_ops.ReviewListParams(root="")),
    ("draft.list", anchor_ops.DraftListParams(root="")),
])
def test_envelope_equivalence_read_only(tmp_path, op_name, params):
    plans = _plans_tree(tmp_path)
    _write(plans / "features" / "f1.md", title="f1")
    cfg = build_config(tmp_path, agent_id="parity", tier="mid")
    server._CFG = cfg

    import dataclasses

    params = dataclasses.replace(params, root=str(tmp_path))
    cli_env = _cli_envelope(op_name, params, tmp_path)
    mcp_env = json.loads(getattr(server, anchor_ops.MCP_ALIASES_INV[op_name])())
    assert _norm(mcp_env) == _norm(cli_env)


def test_envelope_equivalence_work_claim_on_fixture_tree(tmp_path):
    plans = _plans_tree(tmp_path)
    _write(plans / "features" / "f1.md", title="f1")
    cfg = build_config(tmp_path, agent_id="parity", tier="mid")
    server._CFG = cfg

    cli_env = _cli_envelope(
        "work.claim",
        anchor_ops.WorkClaimParams(root=str(tmp_path), slug="f1", no_fit_check=True,
                                   no_dep_check=True, run=False),
        tmp_path,
    )
    mcp_env = json.loads(server.work_claim("f1"))
    assert _norm(mcp_env)["exit_code"] == _norm(cli_env)["exit_code"]
    assert _norm(mcp_env)["result"].get("plan") == _norm(cli_env)["result"].get("plan")


def test_gen_ops_tables_check_in_sync():
    import gen_ops_tables

    assert gen_ops_tables.check() == 0


def test_gen_ops_tables_check_fails_on_hand_edit(tmp_path, monkeypatch):
    import gen_ops_tables

    monkeypatch.setattr(gen_ops_tables, "PAGE", tmp_path / "page.md")
    (tmp_path / "page.md").write_text(
        "before\n\n" + gen_ops_tables.generate_block().replace("| yes |", "| no |") + "\nafter\n",
        encoding="utf-8",
    )
    assert gen_ops_tables.check() == 1
