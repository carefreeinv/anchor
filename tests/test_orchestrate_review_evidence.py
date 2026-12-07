"""The work critic sees the run's actual changes, not only the executor's summary."""
import subprocess
from pathlib import Path

import orchestrate
from orchestrate import REVIEW_DIFF_CHARS, review, run_changes


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def _repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def _head(root: Path) -> str:
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()


def test_run_changes_lists_and_diffs_tracked_and_untracked_files(tmp_path):
    root = _repo(tmp_path)
    base = _head(root)
    (root / "app.py").write_text("x = 2\n", encoding="utf-8")
    (root / "new_module.py").write_text("def added():\n    return 42\n", encoding="utf-8")
    (root / "var").mkdir()
    (root / "var" / "run.json").write_text("{}", encoding="utf-8")

    files, diff = run_changes(root, base)

    assert files == ["app.py", "new_module.py"]
    assert "-x = 1" in diff and "+x = 2" in diff
    assert "+def added():" in diff
    assert "run.json" not in diff


def test_run_changes_sees_work_a_step_committed(tmp_path):
    root = _repo(tmp_path)
    base = _head(root)
    (root / "app.py").write_text("x = 3\n", encoding="utf-8")
    _git(root, "commit", "-q", "-am", "step 1")

    files, diff = run_changes(root, base)

    assert files == ["app.py"] and "+x = 3" in diff


def test_run_changes_bounds_a_large_diff(tmp_path):
    root = _repo(tmp_path)
    base = _head(root)
    (root / "big.txt").write_text("line\n" * (REVIEW_DIFF_CHARS // 2), encoding="utf-8")

    files, diff = run_changes(root, base)

    assert files == ["big.txt"]
    assert len(diff) <= REVIEW_DIFF_CHARS + 200
    assert "diff truncated" in diff


def test_run_changes_outside_git_is_empty(tmp_path):
    assert run_changes(tmp_path, None) == ([], "")


class _Critic:
    name = "critic-ep"

    def __init__(self):
        self.messages = None

    def chat(self, messages, **_kw):
        self.messages = messages
        return "## Verdict\nACCEPT\n"


class _Fleet:
    def __init__(self, ep):
        self.ep = ep

    def pick(self, _role):
        return self.ep


def test_critic_prompt_contains_the_changes_and_check_results(tmp_path, monkeypatch):
    monkeypatch.setattr(orchestrate, "load_prompt", lambda _p: "")
    root = _repo(tmp_path)
    base = _head(root)
    (root / "app.py").write_text("x = 2\n", encoding="utf-8")
    (root / "new_module.py").write_text("def added():\n    return 42\n", encoding="utf-8")
    results = [{"task": "Change x | app.py", "status": "ok", "output": "done",
                "verify": {"status": "passed", "cell": "pytest -q",
                           "log": "$ pytest -q\n3 passed"}}]
    ep = _Critic()

    review("goal", "plan", results, _Fleet(ep), root=root, base=base)

    prompt = ep.messages[-1]["content"]
    assert "CHANGED FILES" in prompt and "new_module.py" in prompt
    assert "+x = 2" in prompt and "+def added():" in prompt
    assert "3 passed" in prompt and "pytest -q" in prompt


def test_critic_prompt_says_so_when_nothing_changed(tmp_path, monkeypatch):
    monkeypatch.setattr(orchestrate, "load_prompt", lambda _p: "")
    root = _repo(tmp_path)
    ep = _Critic()

    review("goal", "plan", [{"task": "t", "status": "ok"}], _Fleet(ep),
           root=root, base=_head(root))

    assert "no file changes" in ep.messages[-1]["content"]
