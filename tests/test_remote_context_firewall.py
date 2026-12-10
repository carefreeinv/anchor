"""Context firewall: every remote request is sized, limited, logged, and streamed on request."""
import json
import sys
import types
from unittest.mock import MagicMock, patch

import anchor_cli
import anchor_client
import orchestrate
import pytest
import requests
from anchor_client import (
    DEFAULT_REMOTE_MAX_CONTEXT,
    Endpoint,
    RequestOverBudget,
    messages_tokens,
    request_limit,
)
from orchestrate import (
    CONTEXT_INJECT_HEADER,
    PLAN_CONTEXT_MAX_CHARS,
    assemble_executor_prompt,
    condense_plan,
    execute_task,
)

REMOTE = "https://api.example.com/v1"
LOCAL = "http://127.0.0.1:8000/v1"
GOOD_OUTPUT = (
    "did the thing\n## Result\nok\n## How to verify\npytest -q\n"
    "## Deferred / concerns\nNone.\n"
)


def remote(**quirks) -> Endpoint:
    return Endpoint(name="hosted", tier="executor", base_url=REMOTE, model="m", quirks=quirks)


def ok_response(content="ok"):
    resp = MagicMock()
    resp.status_code = 200
    resp.raise_for_status.return_value = None
    resp.json.return_value = {"choices": [{"message": {"content": content},
                                           "finish_reason": "stop"}]}
    return resp


@pytest.fixture
def request_log(tmp_path, monkeypatch):
    path = tmp_path / "requests.jsonl"
    monkeypatch.delenv("ANCHOR_NO_REQUEST_LOG", raising=False)
    monkeypatch.setenv("ANCHOR_REQUEST_LOG", str(path))
    return path


def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- step 1: every call logs its size, duration and outcome ---------------------


@patch("anchor_client.requests.post")
def test_every_chat_call_logs_size_duration_and_outcome(mock_post, request_log):
    mock_post.return_value = ok_response()
    ep = remote()
    msgs = [{"role": "system", "content": "S" * 40}, {"role": "user", "content": "U" * 60}]

    ep.chat(msgs, max_tokens=100)

    (rec,) = records(request_log)
    assert rec["endpoint"] == "hosted" and rec["model"] == "m"
    assert rec["prompt_chars"] == 100
    assert rec["prompt_tokens"] == messages_tokens(msgs)
    assert rec["limit"] == DEFAULT_REMOTE_MAX_CONTEXT
    assert rec["outcome"] == "ok" and rec["finish_reason"] == "stop"
    assert isinstance(rec["elapsed_s"], float)
    assert ep.last_call["outcome"] == "ok"


@patch("anchor_client.requests.post", side_effect=requests.exceptions.ReadTimeout("slow"))
def test_a_read_timeout_is_logged_as_timeout_and_raised(_post, request_log):
    with pytest.raises(requests.exceptions.ReadTimeout):
        remote().chat([{"role": "user", "content": "hi"}])
    assert records(request_log)[-1]["outcome"] == "timeout"


@patch("anchor_client.requests.post")
def test_an_http_error_is_logged_with_its_code(mock_post, request_log):
    resp = MagicMock(status_code=429)
    resp.raise_for_status.side_effect = requests.exceptions.HTTPError("429", response=resp)
    mock_post.return_value = resp
    with pytest.raises(requests.exceptions.HTTPError):
        remote().chat([{"role": "user", "content": "hi"}])
    assert records(request_log)[-1]["outcome"] == "http-429"


def test_the_transcript_header_carries_the_call_and_the_trims(tmp_path):
    call = anchor_client.format_call({"prompt_chars": 9000, "prompt_tokens": 2251,
                                      "max_tokens": 8192, "limit": 32768,
                                      "elapsed_s": 600.0, "outcome": "timeout"})
    orchestrate.archive_transcript(tmp_path, task_id="t:abc", attempt=1, ep_name="hosted",
                                   out="", call=call, note="trimmed: retry history")
    text = (tmp_path / orchestrate.TRANSCRIPT_DIR_REL / "abc.log").read_text()
    assert "prompt_chars=9000" in text and "outcome=timeout" in text
    assert "trimmed: retry history" in text


def test_a_failed_request_still_writes_its_transcript(tmp_path):
    class TimingOut:
        name = "hosted"
        tier = "executor"
        quirks: dict = {}
        last_call = {"prompt_chars": 5, "prompt_tokens": 6, "max_tokens": 8192,
                     "limit": 32768, "elapsed_s": 600.0, "outcome": "timeout"}

        def chat(self, messages, **kw):
            raise requests.exceptions.ReadTimeout("slow")

    class Fleet:
        def pick(self, role, effort=None):
            return TimingOut()

    result = execute_task("do it", "plan", Fleet(), verify_cmd=None, hold_on_fail=False,
                          transcript_root=tmp_path)
    assert result["status"] == "failed-transport"
    (log,) = (tmp_path / orchestrate.TRANSCRIPT_DIR_REL).iterdir()
    assert "outcome=timeout" in log.read_text()


# --- step 3: no remote endpoint is unlimited ------------------------------------


def test_an_undeclared_remote_endpoint_still_gets_a_limit():
    assert request_limit(remote()) == DEFAULT_REMOTE_MAX_CONTEXT
    assert request_limit(remote(max_context=131072)) == 131072
    assert request_limit(remote(max_context="junk")) == DEFAULT_REMOTE_MAX_CONTEXT
    local = Endpoint(name="lan", tier="executor", base_url=LOCAL, model="m")
    assert request_limit(local) is None


def test_the_nvidia_build_fallback_declares_its_limit_and_streams(monkeypatch):
    fake = types.SimpleNamespace(
        probe_build=lambda: types.SimpleNamespace(key_source="env"),
        preferred_backend=lambda probe, prefer_local: "build",
        list_build_model_ids=lambda probe: [],
        choose_build_model=lambda ids: "nvidia/some-model",
        RETIRED_BUILD_MODELS=set(),
        DEFAULT_BUILD_MODEL="nvidia/some-model",
        build_model_tier=lambda model: ("swarm", True),
        BUILD_BASE_URL="https://integrate.api.nvidia.com/v1",
    )
    monkeypatch.setitem(sys.modules, "nvidia_build_probe", fake)
    fleet = object.__new__(anchor_client.Fleet)
    fleet.prefer_local = False

    ep, _note = fleet._nvidia_build_fallback()

    assert ep.quirks["max_context"] == DEFAULT_REMOTE_MAX_CONTEXT
    assert ep.quirks["stream"] is True
    assert request_limit(ep) == DEFAULT_REMOTE_MAX_CONTEXT


# --- step 4: the limit is a hard gate over the whole request --------------------


@patch("anchor_client.requests.post")
def test_an_oversize_request_is_refused_and_never_sent(mock_post, request_log):
    ep = remote(max_context=1000)
    with pytest.raises(RequestOverBudget, match="failed-budget"):
        ep.chat([{"role": "user", "content": "x" * 10_000}])
    mock_post.assert_not_called()
    assert records(request_log)[-1]["outcome"] == "failed-budget"


@patch("anchor_client.requests.post")
def test_a_floor_at_the_limit_names_the_misconfiguration(mock_post):
    ep = remote(min_completion_tokens=DEFAULT_REMOTE_MAX_CONTEXT)
    with pytest.raises(RequestOverBudget, match="min_completion_tokens .* is not below"):
        ep.chat([{"role": "user", "content": "hi"}])
    mock_post.assert_not_called()


@patch("anchor_client.requests.post")
def test_the_reply_is_cut_to_the_room_the_prompt_leaves(mock_post):
    mock_post.return_value = ok_response()
    msgs = [{"role": "user", "content": "x" * 4000}]
    remote().chat(msgs, max_tokens=DEFAULT_REMOTE_MAX_CONTEXT)
    sent = mock_post.call_args.kwargs["json"]["max_tokens"]
    assert sent == DEFAULT_REMOTE_MAX_CONTEXT - messages_tokens(msgs)


def _assemble(ep, *, plan="P" * 400, retry="", context=None, step=1, task="T" * 50):
    return assemble_executor_prompt(
        system="sys", plan=plan, task=task, step=step, ep=ep, reserve=0,
        retry=retry, context=context,
    )


def test_a_request_that_fits_is_not_trimmed():
    prompt, trimmed = _assemble(remote(max_context=2000), retry="\n\nR" * 100,
                                context=([("ctx.py", "c" * 400)], []))
    assert trimmed == []
    assert "R" in prompt and "--- ctx.py ---" in prompt


def test_retry_history_is_trimmed_before_context_files():
    prompt, trimmed = _assemble(remote(max_context=2000), retry="\n\n" + "R" * 7500,
                                context=([("ctx.py", "c" * 400)], []))
    assert trimmed == ["retry history"]
    assert "RRRR" not in prompt
    assert "--- ctx.py ---" in prompt


def test_context_files_are_trimmed_before_the_plan_and_named():
    prompt, trimmed = _assemble(remote(max_context=2000),
                                context=([("big.py", "c" * 8000)], []))
    assert trimmed == ["context files: big.py"]
    assert "P" * 400 in prompt
    assert CONTEXT_INJECT_HEADER in prompt and "[omitted: big.py (over budget)]" in prompt


STEPS_PLAN = """# Plan: long

- **Priority:** P1

## Goal
Make the thing.

## Context read
{filler}

## Steps
| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 1 | First step | a.py | pytest | mid |
| 2 | Second step | b.py | pytest | mid |

## Done when
- it works
"""


def test_the_plan_outside_the_step_goes_last_and_the_task_never():
    plan = STEPS_PLAN.format(filler="F" * 10_000)
    prompt, trimmed = _assemble(remote(max_context=2000), plan=plan, step=2,
                                context=([("big.py", "c" * 8000)], []))
    assert trimmed == ["plan text outside step 2", "context files: big.py"]
    assert "| 2 | Second step |" in prompt and "| 1 | First step |" not in prompt
    assert "FFFF" not in prompt
    assert "T" * 50 in prompt


def test_a_task_too_big_on_its_own_fails_budget_without_a_call():
    class Fleet:
        ep = None

        def pick(self, role, effort=None):
            return self.ep

    ep = MagicMock(spec=["name", "tier", "quirks", "base_url", "is_local", "chat"])
    ep.name, ep.tier, ep.quirks, ep.is_local = "hosted", "executor", {"max_context": 2000}, False
    fleet = Fleet()
    fleet.ep = ep

    result = execute_task("x" * 20_000, "plan", fleet, verify_cmd=None, hold_on_fail=False)

    assert result["status"] == "failed-budget"
    ep.chat.assert_not_called()


def test_a_chat_refusal_is_failed_budget_not_a_model_failure():
    class Refusing:
        name = "hosted"
        tier = "executor"
        quirks: dict = {}

        def chat(self, messages, **kw):
            raise RequestOverBudget("failed-budget: hosted: not sent")

    class Fleet:
        def pick(self, role, effort=None):
            return Refusing()

    result = execute_task("do it", "plan", Fleet(), verify_cmd=None, hold_on_fail=False)
    assert result["status"] == "failed-budget"


def test_an_over_budget_critic_request_is_reported_as_failed_budget(tmp_path, monkeypatch):
    class Refusing:
        name = "hosted"

        def chat(self, messages, **kw):
            raise RequestOverBudget("failed-budget: hosted: prompt too big; not sent")

    class StubFleet:
        endpoints = [Refusing()]

        def __init__(self, *a, **kw):
            pass

        def pick(self, role, effort=None):
            return self.endpoints[0]

    monkeypatch.setattr(anchor_client, "Fleet", StubFleet)
    registry = tmp_path / "reg.yaml"
    registry.write_text("endpoints: []\n")
    with pytest.raises(anchor_cli.NotDelegated, match="failed-budget"):
        anchor_cli.delegate(anchor_cli.Mode(True, "test"), endpoint="auto", role="critic",
                            registry=str(registry), user="u", overlay_root=tmp_path)


# --- step 5: a long plan is sent as headings plus the current step --------------


def test_condense_plan_keeps_header_headings_goal_and_the_step_row():
    out = condense_plan(STEPS_PLAN.format(filler="filler text"), 1)
    assert "# Plan: long" in out and "- **Priority:** P1" in out
    assert "## Context read" in out and "filler text" not in out
    assert "Make the thing." in out
    assert "| # | Task |" in out and "| 1 | First step |" in out
    assert "| 2 | Second step |" not in out
    assert "## Done when" in out and "- it works" not in out


def test_condense_plan_reads_a_numbered_step_list():
    plan = "# Plan\n## Goal\ng\n## Steps\n1. one\n2. two\n3. three\n"
    out = condense_plan(plan, 2)
    assert "2. two" in out and "1. one" not in out and "3. three" not in out


def test_a_plan_over_the_threshold_is_condensed_even_when_it_fits():
    plan = STEPS_PLAN.format(filler="F" * (PLAN_CONTEXT_MAX_CHARS + 1))
    prompt, trimmed = _assemble(remote(max_context=1_000_000), plan=plan, step=1)
    assert trimmed and trimmed[0].startswith("plan text outside step 1")
    assert "FFFF" not in prompt and "| 1 | First step |" in prompt


# --- step 6: streamed replies -----------------------------------------------------


def sse(*chunks):
    lines = [f"data: {json.dumps(c)}".encode() for c in chunks]
    return [*lines, b"", b"data: [DONE]"]


@patch("anchor_client.requests.post")
def test_a_streaming_endpoint_collects_the_reply(mock_post, request_log):
    resp = MagicMock(status_code=200)
    resp.raise_for_status.return_value = None
    resp.iter_lines.return_value = sse(
        {"choices": [{"delta": {"reasoning_content": "hmm "}}]},
        {"choices": [{"delta": {"content": "hel"}}]},
        {"choices": [{"delta": {"content": "lo"}, "finish_reason": "stop"}]},
    )
    mock_post.return_value = resp

    text = remote(stream=True).chat([{"role": "user", "content": "hi"}])

    assert text == "hello"
    assert mock_post.call_args.kwargs["stream"] is True
    assert mock_post.call_args.kwargs["json"]["stream"] is True
    rec = records(request_log)[-1]
    assert rec["stream"] is True and rec["outcome"] == "ok" and rec["finish_reason"] == "stop"
    resp.close.assert_called()


def test_a_stream_past_the_call_timeout_raises_read_timeout():
    resp = MagicMock()
    resp.iter_lines.return_value = sse({"choices": [{"delta": {"content": "x"}}]})
    with pytest.raises(requests.exceptions.ReadTimeout):
        anchor_client._read_stream(resp, deadline=0.0)
    resp.close.assert_called()


@patch("anchor_client.requests.post")
def test_a_non_streaming_endpoint_does_not_ask_for_a_stream(mock_post):
    mock_post.return_value = ok_response()
    remote().chat([{"role": "user", "content": "hi"}])
    assert "stream" not in mock_post.call_args.kwargs
    assert "stream" not in mock_post.call_args.kwargs["json"]


# --- review fixes (2026-12-06 /review Needs Work) ---------------------------------


def test_the_estimate_never_counts_fewer_tokens_than_three_chars_each():
    text = '{"key": [1, 2, 3]}' * 100
    assert anchor_client.estimate_tokens(text) >= len(text) / 3


@patch("anchor_client.requests.post")
def test_a_reply_cut_below_min_completion_tokens_is_refused(mock_post):
    ep = remote(max_context=10_000, min_completion_tokens=4096)
    msgs = [{"role": "user", "content": "x" * 3 * 8000}]  # ~8000 tokens: 2000 left
    with pytest.raises(RequestOverBudget):
        ep.chat(msgs, max_tokens=4096)
    mock_post.assert_not_called()


@patch("anchor_client.requests.post")
def test_an_empty_reply_is_not_retried_when_the_retry_would_be_identical(mock_post):
    mock_post.return_value = ok_response(content="")
    ep = remote(max_context=4000)
    msgs = [{"role": "user", "content": "x" * 3 * 2500}]  # reply cut to the room left
    with pytest.raises(anchor_client.EmptyAssistantText):
        ep.chat(msgs, max_tokens=8192, thinking=False)
    assert mock_post.call_count == 1


@patch("anchor_client.requests.post")
def test_each_http_attempt_is_in_the_one_record(mock_post, request_log):
    rejected = MagicMock(status_code=400)
    mock_post.side_effect = [rejected, ok_response()]
    ep = Endpoint(name="ollama", tier="executor", base_url=REMOTE, model="m",
                  quirks={"openai_think": True})

    ep.chat([{"role": "user", "content": "hi"}])

    (rec,) = records(request_log)
    assert rec["http_attempts"] == ["http-400", "http-200"] and rec["outcome"] == "ok"
    rejected.close.assert_called()


@patch("anchor_client.requests.post")
def test_a_malformed_body_is_logged_as_an_error(mock_post, request_log):
    resp = ok_response()
    resp.json.return_value = {"no": "choices"}
    mock_post.return_value = resp
    with pytest.raises(KeyError):
        remote().chat([{"role": "user", "content": "hi"}])
    assert records(request_log)[-1]["outcome"] == "error"


def test_an_unsent_request_does_not_use_up_an_attempt():
    class Refusing:
        name = "hosted"
        tier = "executor"
        quirks: dict = {}

        def chat(self, messages, **kw):
            raise RequestOverBudget("failed-budget: hosted: not sent")

    class Fleet:
        def pick(self, role, effort=None):
            return Refusing()

    chats: dict[str, int] = {}
    result = execute_task("do it", "plan", Fleet(), verify_cmd=None, hold_on_fail=False,
                          chats=chats)
    assert result["status"] == "failed-budget"
    assert chats.get("hosted", 0) == 0


def test_the_handoff_threshold_is_reachable_at_the_default_limit():
    from orchestrate import EXECUTOR_MAX_TOKENS, HANDOFF_THRESHOLD, budget_pressure, check_budget

    ep = remote()
    reserve = anchor_client.reply_reserve(ep, EXECUTOR_MAX_TOKENS)
    text = "x" * 3 * 20_000  # ~20,000 tokens: fits with the reply held back
    assert check_budget(text, ep, reserve=reserve)[0]
    assert budget_pressure(text, ep, reserve=reserve) >= HANDOFF_THRESHOLD


def test_condense_plan_keeps_the_body_of_a_step_subsection():
    plan = ("# Plan\n## Goal\ng\n## Steps\n### Step 1: one\nfirst body\n"
            "### Step 2: two\nsecond body\n### Step 12: twelve\ntwelfth body\n## Done when\n- x\n")
    out = condense_plan(plan, 2)
    assert "second body" in out
    assert "first body" not in out and "twelfth body" not in out
    assert "### Step 1: one" in out  # headings stay


def test_an_error_chunk_in_a_stream_is_raised_not_read_as_empty():
    resp = MagicMock()
    resp.iter_lines.return_value = sse({"error": {"message": "overloaded"}})
    with pytest.raises(requests.exceptions.HTTPError, match="overloaded"):
        anchor_client._read_stream(resp, deadline=float("inf"))
    resp.close.assert_called()
