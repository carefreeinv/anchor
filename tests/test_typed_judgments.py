"""Opt-in typed judgments: ``anchor_client.judge`` / ``judge_choice`` and the
opt-in wiring at the judgment call sites (router classification, the delegated
critic verdict, the model-fleet ``judge`` MCP tool).

The contract under test: typed judgments are **opt-in** (``ANCHOR_TYPED_JUDGMENTS``
or the endpoint's ``typed_judgments`` quirk). Off, every request body is
unchanged — no ``response_format`` key, no ``judge`` call — and a bad typed
answer fails closed to the free-form chat path. Never required.
"""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path
from unittest.mock import patch

import anchor_cli
import anchor_client
import pytest
import router
from anchor_client import Endpoint, TypedJudgmentError, choice_schema, typed_judgments_enabled
from anchor_ops import critic_verdict

REPO = Path(__file__).resolve().parents[1]

ROUTE_CHOICES = ("planner", "critic", "executor", "tuner")


def make_ep(**kw) -> Endpoint:
    return Endpoint(name="t-ep", tier="tuner", base_url="http://fake/v1", model="m", **kw)


class FakeResponse:
    def __init__(self, body, status=200):
        self._body = body
        self.status_code = status

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise AssertionError("unexpected HTTP error in these tests")


def chat_body(content, finish="stop"):
    return {"choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}


@pytest.fixture
def http(monkeypatch):
    """Patch anchor_client._post_with_retry; replies come from http.replies."""
    calls = []

    class HTTP:
        replies: list = ['{"answer": "critic"}']

        @staticmethod
        def post(url, *, json, headers, timeout):
            calls.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
            body = HTTP.replies.pop(0) if len(HTTP.replies) > 1 else HTTP.replies[0]
            return FakeResponse(chat_body(body))

    HTTP.calls = calls
    monkeypatch.setattr(anchor_client, "_post_with_retry", staticmethod(HTTP.post))
    return HTTP


# --- opt-in gating -----------------------------------------------------------


def test_typed_judgments_off_by_default(monkeypatch):
    monkeypatch.delenv("ANCHOR_TYPED_JUDGMENTS", raising=False)
    assert not typed_judgments_enabled()
    assert not typed_judgments_enabled(make_ep())
    assert not typed_judgments_enabled(make_ep(quirks={"typed_judgments": False}))


def test_typed_judgments_env_and_quirk_opt_in(monkeypatch):
    monkeypatch.setenv("ANCHOR_TYPED_JUDGMENTS", "1")
    assert typed_judgments_enabled()
    assert typed_judgments_enabled(make_ep())
    monkeypatch.delenv("ANCHOR_TYPED_JUDGMENTS")
    assert typed_judgments_enabled(make_ep(quirks={"typed_judgments": True}))
    assert not typed_judgments_enabled(make_ep())


# --- chat() is byte-for-byte unchanged when the feature is off ----------------


def test_chat_payload_has_no_response_format_by_default(http):
    ep = make_ep()
    out = ep.chat([{"role": "user", "content": "hi"}], max_tokens=8)
    assert out == '{"answer": "critic"}'
    payload = http.calls[0]["json"]
    assert "response_format" not in payload
    assert set(payload) == {"model", "messages", "temperature", "max_tokens"}


# --- judge / judge_choice ------------------------------------------------------


def test_judge_choice_sends_strict_schema_and_returns_answer(http):
    http.replies = ['{"answer": "critic"}']
    ep = make_ep()
    msgs = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "Q"}]
    answer = ep.judge_choice(msgs, choices=ROUTE_CHOICES, name="route_role")
    assert answer == "critic"
    payload = http.calls[0]["json"]
    rf = payload["response_format"]
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["name"] == "route_role"
    assert rf["json_schema"]["schema"]["properties"]["answer"]["enum"] == list(ROUTE_CHOICES)
    assert payload["messages"] == msgs
    assert payload["max_tokens"] == 64  # typed answers are short by default


def test_judge_choice_accepts_bare_enum_string(http):
    http.replies = ['"tuner"']
    assert make_ep().judge_choice([{"role": "user", "content": "q"}],
                                  choices=ROUTE_CHOICES) == "tuner"


@pytest.mark.parametrize("reply", ["not json at all", '{"answer": "bogus"}', '{"answer": 3}',
                                   '{"other": "critic"}'])
def test_judge_choice_rejects_unusable_answers(http, reply):
    http.replies = [reply]
    with pytest.raises(TypedJudgmentError):
        make_ep().judge_choice([{"role": "user", "content": "q"}], choices=ROUTE_CHOICES)


def test_judge_custom_schema_and_required_keys(http):
    http.replies = ['{"verdict": "REVISE", "notes": "fix the loop"}']
    data = make_ep().judge([{"role": "user", "content": "diff"}],
                          name="critic_verdict", schema=anchor_cli.CRITIC_VERDICT_SCHEMA)
    assert data["verdict"] == "REVISE"
    assert data["notes"] == "fix the loop"
    assert "response_format" in http.calls[0]["json"]

    http.replies = ['{"notes": "no verdict key"}']
    with pytest.raises(TypedJudgmentError):
        make_ep().judge([{"role": "user", "content": "diff"}],
                        name="critic_verdict", schema=anchor_cli.CRITIC_VERDICT_SCHEMA)


def test_judge_forwards_response_format_through_the_budget_retry(http):
    # Empty first reply with thinking on triggers chat()'s budget retry; the
    # retry must keep the response_format (and stay typed).
    http.replies = ["", '{"answer": "planner"}']
    answer = make_ep().judge_choice([{"role": "user", "content": "q"}],
                                    choices=ROUTE_CHOICES, thinking=True, max_tokens=64)
    assert answer == "planner"
    assert len(http.calls) == 2
    for call in http.calls:
        assert call["json"]["response_format"]["type"] == "json_schema"


def test_choice_schema_shape():
    schema = choice_schema(("a", "b"), key="verdict")
    assert schema == {
        "type": "object",
        "properties": {"verdict": {"type": "string", "enum": ["a", "b"]}},
        "required": ["verdict"],
        "additionalProperties": False,
    }


# --- router: typed classification only when opted in ---------------------------


class RouterEndpoint:
    def __init__(self, chat_reply="planner", judge_reply="critic", judge_exc=None):
        self.name = "fake-tuner"
        self.quirks = {}
        self.chat_reply = chat_reply
        self.judge_reply = judge_reply
        self.judge_exc = judge_exc
        self.chat_calls = []
        self.judge_calls = []

    def chat(self, messages, **kw):
        self.chat_calls.append({"messages": messages, **kw})
        return self.chat_reply

    def judge_choice(self, messages, **kw):
        self.judge_calls.append({"messages": messages, **kw})
        if self.judge_exc is not None:
            raise self.judge_exc
        return self.judge_reply


class RouterFleet:
    def __init__(self, ep):
        self.ep = ep

    def pick(self, role, effort=None):
        return self.ep


TASK = "xyzzy the plugh"  # matches no RULES regex, so --model-classify decides


def test_router_uses_free_form_chat_when_typed_off(monkeypatch):
    monkeypatch.delenv("ANCHOR_TYPED_JUDGMENTS", raising=False)
    ep = RouterEndpoint(chat_reply="planner")
    assert router.route(TASK, RouterFleet(ep), use_model=True) == "planner"
    assert len(ep.chat_calls) == 1
    assert ep.chat_calls[0]["max_tokens"] == 8
    assert ep.judge_calls == []


def test_router_uses_typed_judgment_when_opted_in(monkeypatch):
    monkeypatch.setenv("ANCHOR_TYPED_JUDGMENTS", "1")
    ep = RouterEndpoint(judge_reply="critic")
    assert router.route(TASK, RouterFleet(ep), use_model=True) == "critic"
    assert ep.chat_calls == []  # no free-form completion was spent
    assert len(ep.judge_calls) == 1
    assert tuple(ep.judge_calls[0]["choices"]) == ROUTE_CHOICES


def test_router_endpoint_quirk_opts_in_without_env(monkeypatch):
    monkeypatch.delenv("ANCHOR_TYPED_JUDGMENTS", raising=False)
    ep = RouterEndpoint(judge_reply="tuner")
    ep.quirks = {"typed_judgments": True}
    assert router.route(TASK, RouterFleet(ep), use_model=True) == "tuner"
    assert ep.chat_calls == []


def test_router_falls_back_to_chat_on_bad_typed_answer(monkeypatch, capsys):
    monkeypatch.setenv("ANCHOR_TYPED_JUDGMENTS", "1")
    ep = RouterEndpoint(chat_reply="executor",
                       judge_exc=TypedJudgmentError("not json"))
    assert router.route(TASK, RouterFleet(ep), use_model=True) == "executor"
    assert len(ep.chat_calls) == 1  # failed closed to the free-form path
    assert "falling back to chat" in capsys.readouterr().err


# --- anchor_cli.delegate: typed critic verdict only when opted in --------------


class DelegateEndpoint:
    name = "stub"
    quirks = {}

    def __init__(self, chat_reply="free-form reply", judge_data=None):
        self.chat_reply = chat_reply
        self.judge_data = judge_data or {"verdict": "REVISE", "notes": "tighten the diff"}
        self.chat_calls = []
        self.judge_calls = []

    def chat(self, messages, **kw):
        self.chat_calls.append(kw)
        return self.chat_reply

    def judge(self, messages, **kw):
        self.judge_calls.append(kw)
        return self.judge_data


class DelegateFleet:
    def __init__(self, ep, *a, **kw):
        self.endpoints = [ep]
        self.ep = ep

    def pick(self, role, effort=None):
        return self.ep


def _delegate(monkeypatch, tmp_path, ep, role="critic"):
    monkeypatch.setattr(anchor_client, "Fleet", lambda *a, **kw: DelegateFleet(ep))
    registry = tmp_path / "reg.yaml"
    registry.write_text("endpoints: []\n")
    return anchor_cli.delegate(
        anchor_cli.Mode(True, "test"), endpoint="auto", role=role,
        registry=str(registry), user="review this", overlay_root=tmp_path,
    )


def test_delegate_critic_free_form_when_typed_off(monkeypatch, tmp_path):
    monkeypatch.delenv("ANCHOR_TYPED_JUDGMENTS", raising=False)
    ep = DelegateEndpoint(chat_reply="looks fine\n## Verdict\nACCEPT")
    name, text = _delegate(monkeypatch, tmp_path, ep)
    assert name == "stub"
    assert text == "looks fine\n## Verdict\nACCEPT"
    assert len(ep.chat_calls) >= 1
    assert ep.judge_calls == []


def test_delegate_critic_typed_verdict_when_opted_in(monkeypatch, tmp_path):
    monkeypatch.setenv("ANCHOR_TYPED_JUDGMENTS", "1")
    ep = DelegateEndpoint()
    name, text = _delegate(monkeypatch, tmp_path, ep)
    assert name == "stub"
    assert ep.chat_calls == []  # no free-form completion was spent
    assert len(ep.judge_calls) == 1
    assert ep.judge_calls[0]["schema"] is anchor_cli.CRITIC_VERDICT_SCHEMA
    # Re-rendered into the same shape critic_verdict() parses from free text.
    assert "## Verdict\nREVISE" in text
    assert "tighten the diff" in text
    assert critic_verdict(text) == "REVISE"


def test_delegate_critic_falls_back_when_typed_answer_unusable(monkeypatch, tmp_path):
    monkeypatch.setenv("ANCHOR_TYPED_JUDGMENTS", "1")

    class BadJudge(DelegateEndpoint):
        def judge(self, messages, **kw):
            self.judge_calls.append(kw)
            raise TypedJudgmentError("not json")

    ep = BadJudge(chat_reply="## Verdict\nACCEPT")
    _, text = _delegate(monkeypatch, tmp_path, ep)
    assert text == "## Verdict\nACCEPT"
    assert len(ep.chat_calls) >= 1  # failed closed to free-form
    assert len(ep.judge_calls) == 1


def test_delegate_planner_never_uses_typed(monkeypatch, tmp_path):
    monkeypatch.setenv("ANCHOR_TYPED_JUDGMENTS", "1")
    ep = DelegateEndpoint(chat_reply="a full plan body")
    _, text = _delegate(monkeypatch, tmp_path, ep, role="planner")
    assert text == "a full plan body"
    assert ep.judge_calls == []
    assert len(ep.chat_calls) == 1


# --- model-fleet MCP judge tool (stubbed SDK, as in test_model_fleet_load) -----


class _StubMCP:
    def __init__(self, name):
        self.name = name

    def tool(self, *a, **kw):
        return lambda fn: fn

    def run(self):  # pragma: no cover
        raise AssertionError("the stub server must not be run")


@pytest.fixture
def server(monkeypatch):
    for name in ("mcp", "mcp.server", "mcp.server.fastmcp"):
        module = types.ModuleType(name)
        if name == "mcp.server.fastmcp":
            module.FastMCP = _StubMCP
        if name == "mcp.server":
            module.MCPServer = _StubMCP
        monkeypatch.setitem(sys.modules, name, module)
    sys.modules["mcp"].server = sys.modules["mcp.server"]
    sys.modules["mcp.server"].fastmcp = sys.modules["mcp.server.fastmcp"]
    monkeypatch.syspath_prepend(str(REPO / "mcp" / "model-fleet"))
    monkeypatch.delitem(sys.modules, "server", raising=False)
    import server as server_module

    yield server_module
    sys.modules.pop("server", None)


def _stub_fleet(server, ep):
    fleet = types.SimpleNamespace()
    fleet.pick = lambda role, effort=None: ep
    return patch.object(server, "fleet", return_value=fleet)


def test_mcp_judge_refuses_when_off_and_sends_nothing(server, monkeypatch):
    monkeypatch.delenv("ANCHOR_TYPED_JUDGMENTS", raising=False)
    ep = make_ep()
    with _stub_fleet(server, ep), \
         patch.object(Endpoint, "judge_choice") as judge_choice:
        out = server.judge("which role?", ["planner", "critic"])
    assert "OFF" in out
    assert "delegate" in out
    judge_choice.assert_not_called()


def test_mcp_judge_returns_typed_answer_when_on(server, monkeypatch):
    monkeypatch.setenv("ANCHOR_TYPED_JUDGMENTS", "1")
    ep = make_ep()
    with _stub_fleet(server, ep), \
         patch.object(Endpoint, "judge_choice", return_value="critic") as judge_choice:
        out = server.judge("which role?", [" planner ", "critic", ""])
    payload = json.loads(out)
    assert payload == {"endpoint": "t-ep", "answer": "critic"}
    assert tuple(judge_choice.call_args.kwargs["choices"]) == ("planner", "critic")


def test_mcp_judge_validates_choices_and_failures(server, monkeypatch):
    monkeypatch.setenv("ANCHOR_TYPED_JUDGMENTS", "1")
    ep = make_ep()
    with _stub_fleet(server, ep):
        assert "JUDGE-ERROR" in server.judge("q", [])
        assert "JUDGE-ERROR" in server.judge("q", ["  "])
    with _stub_fleet(server, ep), \
         patch.object(Endpoint, "judge_choice",
                      side_effect=TypedJudgmentError("not json")):
        out = server.judge("q", ["a", "b"])
    assert out.startswith("JUDGE-ERROR")


def test_mcp_judge_honors_load_refusal(server, monkeypatch, tmp_path):
    import time as _time

    import inference_load as il

    monkeypatch.setenv("ANCHOR_TYPED_JUDGMENTS", "1")
    il.write_cache(tmp_path / il.DEFAULT_CACHE_REL,
                   il.LoadPolicy(level="off", received_at=_time.time(), reason="grid-peak"))
    ep = Endpoint(name="box", tier="swarm", base_url="http://127.0.0.1:11434/v1",
                  model="qwen3:4b")
    with patch.object(server, "REPO", tmp_path), \
         _stub_fleet(server, ep), \
         patch.object(Endpoint, "judge_choice") as judge_choice:
        out = server.judge("q", ["a", "b"])
    assert out.startswith(il.LOAD_LIMITED)
    judge_choice.assert_not_called()
