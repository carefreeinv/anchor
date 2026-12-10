import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True
    )


@pytest.fixture(autouse=True)
def _disable_reasoning_logs_by_default(monkeypatch):
    """Keep unit tests from writing ``<cwd>/var/log`` or the request log unless they opt in."""
    monkeypatch.setenv("ANCHOR_NO_REASONING_LOG", "1")
    monkeypatch.setenv("ANCHOR_NO_REQUEST_LOG", "1")


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "real_executor_check: run anchor_cli.executor_blocker unstubbed",
    )


@pytest.fixture(autouse=True)
def _executor_always_available(request, monkeypatch):
    """`anchor work --run` probes the real fleet before claiming; tests stub the
    run, so they get a stub "an executor is available" too. Tests of the probe
    itself opt out with ``@pytest.mark.real_executor_check``."""
    if request.node.get_closest_marker("real_executor_check"):
        return
    import anchor_cli

    monkeypatch.setattr(anchor_cli, "executor_blocker",
                        lambda **_kw: anchor_cli.ExecutorCheck())


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    """A fresh git repo with one committed file (README) on branch main."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    (root / "README").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README")
    _git(root, "commit", "-m", "init")
    _git(root, "branch", "-M", "main")
    return root
