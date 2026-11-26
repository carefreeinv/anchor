"""Offline tests for scripts/executor_model_probe.py (fake endpoint, no network)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import executor_model_probe as probe  # noqa: E402
from anchor_client import EmptyAssistantText  # noqa: E402

FOOTER = "\n## Result\nDone.\n## How to verify\nrun it\n## Deferred / concerns\nnone\n"
NEW_FILE_REPLY = (
    "--- /dev/null\n+++ b/hello.py\n@@ -0,0 +1,2 @@\n"
    "+def greet(name):\n+    return 'hi, ' + name\n" + FOOTER
)


class FakeEndpoint:
    """Replays scripted replies; an Exception instance in the script is raised."""

    name = "fake-build"
    tier = "reasoner"
    model = "fake/model"
    quirks: dict = {}
    local = False

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def chat(self, messages, **_kw):
        self.calls += 1
        item = self.replies[min(self.calls - 1, len(self.replies) - 1)]
        if isinstance(item, Exception):
            raise item
        return item


def new_file_trial(ep):
    return probe.run_executor_trial(
        ep, "new-file", probe.NEW_FILE_TASK, probe.check_new_file
    )


def test_tasks_name_their_touches_so_the_executor_is_shown_the_file():
    assert probe.orchestrate.parse_task_touches(probe.EDIT_TASK) == ["big.py"]
    assert probe.orchestrate.parse_task_touches(probe.NEW_FILE_TASK) == ["hello.py"]


def test_big_file_fixture_is_over_eight_kilobytes():
    assert len(probe.big_file_text().encode()) >= probe.BIG_FILE_MIN_BYTES
    assert "def step_17():" in probe.big_file_text()


def test_executor_trial_counts_a_correct_new_file():
    trial = new_file_trial(FakeEndpoint([NEW_FILE_REPLY]))
    assert trial.ok and trial.failure is None


def test_executor_trial_names_an_explore_only_reply():
    explore = "Let me look around first.\n```bash\nls -la\ncat big.py\n```\n"
    trial = new_file_trial(FakeEndpoint([explore]))
    assert not trial.ok
    assert trial.failure == "explore-only"


def test_executor_trial_names_an_empty_reply():
    trial = new_file_trial(FakeEndpoint([EmptyAssistantText("finish_reason=length")]))
    assert not trial.ok
    assert trial.failure == "empty"


def test_executor_trial_flags_wrong_content():
    reply = NEW_FILE_REPLY.replace("'hi, '", "'bye, '")
    trial = new_file_trial(FakeEndpoint([reply]))
    assert not trial.ok
    assert trial.failure == "wrong content"


def test_edit_check_rejects_extra_changes(tmp_path):
    original = probe.big_file_text()
    (tmp_path / "big.py").write_text(
        original.replace("return 'step 17'", "return 'seventeen'").replace(
            "return 'step 3'", "return 'three'"
        ),
        encoding="utf-8",
    )
    assert probe.check_edit(tmp_path) == "wrong content"
    (tmp_path / "big.py").write_text(
        original.replace("return 'step 17'", "return 'seventeen'"), encoding="utf-8"
    )
    assert probe.check_edit(tmp_path) is None


def test_edit_check_reports_an_untouched_file(tmp_path):
    (tmp_path / "big.py").write_text(probe.big_file_text(), encoding="utf-8")
    assert probe.check_edit(tmp_path) == "wrong placement"


@pytest.mark.parametrize(
    ("history", "expected"),
    [
        (["NOOP: explore-only reply (preflight)"], "explore-only"),
        (["NOOP: empty reply from x (len)"], "empty"),
        (["APPLY: hunk context mismatch in big.py"], "mismatch"),
        (["APPLY: hunk context is ambiguous"], "mismatch"),
        (["APPLY: malformed hunk header"], "bad hunk"),
        (["NOOP: no applyable hunks in executor reply"], "no patch"),
        ([], "other (failed)"),
    ],
)
def test_classify_failure(history, expected):
    assert probe.classify_failure({"status": "failed", "history": history}) == expected


def test_classify_failure_names_a_fit_gate_escalation():
    assert probe.classify_failure({"status": "escalate", "history": []}) == "escalate"


def test_critic_defect_is_caught_only_by_a_revise_verdict():
    revise = FakeEndpoint(["Missing the ValueError.\n## Verdict\nREVISE"])
    accept = FakeEndpoint(["Looks fine.\n## Verdict\nACCEPT"])
    task = ("critic-defect", probe.DEFECT_DIFF, {"REVISE", "ESCALATE"})
    assert probe.run_critic_trial(revise, *task).ok
    missed = probe.run_critic_trial(accept, *task)
    assert not missed.ok and missed.failure == "verdict ACCEPT"


def test_critic_clean_diff_needs_accept():
    task = ("critic-clean", probe.CLEAN_DIFF, {"ACCEPT"})
    assert probe.run_critic_trial(FakeEndpoint(["## Verdict\nACCEPT"]), *task).ok
    assert not probe.run_critic_trial(FakeEndpoint(["## Verdict\nREVISE"]), *task).ok


def test_planted_defect_differs_from_clean_diff():
    assert "raise ValueError" in probe.CLEAN_DIFF
    assert "raise ValueError" not in probe.DEFECT_DIFF


def test_critic_chat_error_is_a_failed_trial_not_a_crash():
    ep = FakeEndpoint([EmptyAssistantText("finish_reason=length")])
    trial = probe.run_critic_trial(ep, "critic-clean", probe.CLEAN_DIFF, {"ACCEPT"})
    assert not trial.ok and trial.failure == "crash (EmptyAssistantText)"


def _result():
    return probe.ModelResult("vendor/model-a", [
        probe.Trial("new-file", True, None, 3.0),
        probe.Trial("new-file", False, "explore-only", 5.0),
        probe.Trial("new-file", True, None, 10.0),
        probe.Trial("new-file", True, None, 20.0),
        probe.Trial("edit-large", False, "mismatch", 9.0),
        probe.Trial("critic-defect", True, None, 2.0),
        probe.Trial("critic-clean", False, "verdict REVISE", 2.0),
    ])


def test_table_reports_counts_failures_and_true_medians():
    table = probe.render_table([_result()])
    assert "median s, new-file | median s, edit-large |" in table
    # new-file times 3, 5, 10, 20 -> true median 7.5 (an upper median would say 10)
    assert "| `vendor/model-a` | 3/4 | 0/1 | 1/1 | 0/1 | 7.5 | 9.0 |" in table
    assert "explore-only: 1" in table and "mismatch: 1" in table


def test_median_is_the_true_median_for_even_counts():
    trials = [probe.Trial("t", True, None, s) for s in (8.0, 9.0)]
    assert probe._median_seconds(trials) == "8.5"
    assert probe._median_seconds([]) == "-"


def test_results_json_carries_date_runs_and_source():
    out = probe.results_json([_result()], runs=4)
    assert out["runs_per_model"] == 4
    assert out["source"] == "scripts/executor_model_probe.py"
    assert len(out["date"]) == 10 and out["date"][4] == "-"
    assert out["models"][0]["model"] == "vendor/model-a"


def test_main_never_prints_or_saves_the_api_key(monkeypatch, capsys, tmp_path):
    secret = "nvapi-secret-value"
    base = FakeEndpoint([])
    base.api_key = secret
    monkeypatch.setattr(probe.Fleet, "_nvidia_build_fallback", lambda self: (base, ""))
    monkeypatch.setattr(probe, "probe_model", lambda ep, runs, log=None: _result())
    out_file = tmp_path / "probe.json"
    assert probe.main(["--models", "a/b", "--runs", "1", "--json-out", str(out_file)]) == 0
    seen = capsys.readouterr()
    assert secret not in seen.out + seen.err
    assert secret not in out_file.read_text(encoding="utf-8")
    assert json.loads(out_file.read_text(encoding="utf-8"))["runs_per_model"] == 1


def test_main_keeps_the_key_out_of_crash_text_end_to_end(monkeypatch, capsys, tmp_path):
    secret = "nvapi-secret-value"
    base = FakeEndpoint([RuntimeError(f"upstream said Bearer {secret}")])
    base.api_key = secret
    monkeypatch.setattr(probe.Fleet, "_nvidia_build_fallback", lambda self: (base, ""))
    out_file = tmp_path / "probe.json"
    assert probe.main(["--models", "a/b", "--runs", "1", "--json-out", str(out_file)]) == 0
    seen = capsys.readouterr()
    assert secret not in seen.out + seen.err
    assert secret not in out_file.read_text(encoding="utf-8")


def test_new_file_check_runs_in_a_separate_process(tmp_path):
    (tmp_path / "hello.py").write_text(
        "import os\nos.environ['PROBE_LEAK'] = '1'\n"
        "def greet(name):\n    return 'hi, ' + name\n",
        encoding="utf-8",
    )
    assert probe.check_new_file(tmp_path) is None
    assert "PROBE_LEAK" not in __import__("os").environ
    (tmp_path / "hello.py").write_text("while True:\n    pass\n", encoding="utf-8")
    assert probe.check_new_file(tmp_path, timeout=1) == "wrong content"


def test_probe_model_runs_every_task_each_run(monkeypatch):
    seen = []
    monkeypatch.setattr(
        probe, "run_executor_trial",
        lambda ep, name, *a, **k: seen.append(name) or probe.Trial(name, True, None, 0.0),
    )
    monkeypatch.setattr(
        probe, "run_critic_trial",
        lambda ep, name, *a, **k: seen.append(name) or probe.Trial(name, True, None, 0.0),
    )
    out = probe.probe_model(FakeEndpoint([]), 3)
    assert len(out.trials) == 12
    assert seen.count("edit-large") == 3 and seen.count("critic-clean") == 3


def test_main_reports_missing_build_access(monkeypatch, capsys):
    monkeypatch.setattr(
        probe.Fleet, "_nvidia_build_fallback", lambda self: (None, "no key")
    )
    assert probe.main(["--models", "a/b", "--runs", "1"]) == 2
    assert "no key" in capsys.readouterr().err


def test_main_rejects_zero_runs():
    with pytest.raises(SystemExit):
        probe.main(["--models", "a/b", "--runs", "0"])
