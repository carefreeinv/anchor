"""Edge cases in `anchor release` and `anchor watch --release` (and watch's log lines)."""
import os
import signal
from pathlib import Path
from types import SimpleNamespace

import anchor_ops as ops
import pytest
from test_anchor_cli import (
    _git,
    _release_with_test,
    _released_with_origin,
    _tags,
    _watch_release,
    _watch_release_repo,
    cli,
)


def _changelog(repo: Path) -> str:
    return (repo / "CHANGELOG.md").read_text(encoding="utf-8")


def _with_next_section(repo: Path, unreleased: str = "- thing\n") -> None:
    (repo / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [Unreleased]\n\n{unreleased}\n## [0.1.1] - 2026-01-01\n\n- older\n",
        encoding="utf-8",
    )
    _git(repo, "commit", "-qam", "changelog with 0.1.1")


def _clean(repo: Path) -> bool:
    return _git(repo, "status", "--porcelain", "--untracked-files=no") == ""


# --- step 1: release only when the changelog was folded ------------------------


def test_watch_does_not_release_onto_an_existing_version_section(git_repo):
    _watch_release_repo(git_repo)
    _with_next_section(git_repo)

    _, doc = _watch_release(git_repo)

    assert doc["result"]["release"]["skipped"] == "changelog-has-next-version"
    assert _tags(git_repo) == ["v0.1.0"]


def test_release_refuses_a_tag_whose_section_exists_while_unreleased_has_bullets(git_repo):
    _watch_release_repo(git_repo)
    _with_next_section(git_repo)
    text = _changelog(git_repo)

    code, doc = cli(["release", "--yes", "--skip-review", "--tag", "v0.1.1", "--json",
                     "--root", str(git_repo)], interactive=True)

    assert code == 2 and "was not folded" in doc["error"]
    assert _tags(git_repo) == ["v0.1.0"]
    assert _changelog(git_repo) == text and _clean(git_repo)


def test_release_of_a_section_folded_by_hand_still_tags(git_repo):
    _watch_release_repo(git_repo)
    _with_next_section(git_repo, unreleased="")

    code, doc = cli(["release", "--yes", "--skip-review", "--tag", "v0.1.1", "--json",
                     "--root", str(git_repo)], interactive=True)

    assert code == 0, doc
    assert "v0.1.1" in _tags(git_repo)


def _symlinked_changelog(repo: Path) -> Path:
    _watch_release_repo(repo)
    (repo / "docs").mkdir()
    target = repo / "docs" / "CHANGELOG.md"
    target.write_text(_changelog(repo), encoding="utf-8")
    (repo / "CHANGELOG.md").unlink()
    (repo / "CHANGELOG.md").symlink_to(Path("docs") / "CHANGELOG.md")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "symlinked changelog")
    return target


def test_watch_skips_a_symlinked_changelog(git_repo):
    target = _symlinked_changelog(git_repo)
    text = target.read_text(encoding="utf-8")

    _, doc = _watch_release(git_repo)

    assert doc["result"]["release"]["skipped"] == "changelog-symlink"
    assert target.read_text(encoding="utf-8") == text


def test_release_refuses_a_symlinked_changelog_and_leaves_it_unfolded(git_repo):
    target = _symlinked_changelog(git_repo)
    text = target.read_text(encoding="utf-8")

    code, doc = cli(["release", "--yes", "--skip-review", "--json", "--root", str(git_repo)],
                    interactive=True)

    assert code == 2 and "symlink" in doc["error"]
    assert target.read_text(encoding="utf-8") == text
    assert _tags(git_repo) == ["v0.1.0"] and _clean(git_repo)


# --- step 2: failed or interrupted releases leave the tree clean, or say so ----


def test_a_test_that_edits_the_changelog_is_reported(git_repo):
    _release_with_test(
        git_repo,
        "def test_x():\n"
        "    with open('CHANGELOG.md', 'a') as fh:\n"
        "        fh.write('scribble\\n')\n"
        "    assert False\n",
    )

    code, doc = _watch_release(git_repo)

    assert code == 2 and _tags(git_repo) == ["v0.1.0"]
    notes = " ".join(doc["result"]["release"]["notes"])
    assert "CHANGELOG.md changed during the release" in notes


def test_sigterm_during_the_tests_restores_the_version_files(git_repo, monkeypatch):
    import commit_prep

    _release_with_test(git_repo, "def test_x():\n    pass\n")
    before = signal.getsignal(signal.SIGTERM)

    def killed(_root):
        os.kill(os.getpid(), signal.SIGTERM)
        raise AssertionError("SIGTERM should have stopped the release")

    monkeypatch.setattr(commit_prep, "run_tests", killed)
    with pytest.raises(SystemExit):
        _watch_release(git_repo)

    assert _tags(git_repo) == ["v0.1.0"] and _clean(git_repo)
    assert signal.getsignal(signal.SIGTERM) == before


def test_untracked_files_the_tests_saw_are_named(git_repo):
    _release_with_test(git_repo, "def test_x():\n    pass\n")
    (git_repo / "scratch.py").write_text("x = 1\n", encoding="utf-8")

    _, doc = _watch_release(git_repo)

    notes = " ".join(doc["result"]["release"]["notes"])
    assert "untracked file(s)" in notes and "scratch.py" in notes


def test_pytest_ini_without_tests_does_not_block_a_release(git_repo):
    _watch_release_repo(git_repo)
    (git_repo / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    _git(git_repo, "add", "pytest.ini")
    _git(git_repo, "commit", "-qm", "pytest.ini")

    _, doc = _watch_release(git_repo)

    assert doc["result"]["release"]["tag"] == "v0.1.1"
    assert "collected no tests" in " ".join(doc["result"]["release"]["notes"])


# --- step 3: push reports, review key, redaction ------------------------------


def test_offline_a_pushed_release_at_head_is_not_reported(git_repo, tmp_path):
    origin = _released_with_origin(git_repo, tmp_path)
    _watch_release(git_repo, "--push")
    assert _tags(origin) == ["v0.1.1"]
    _git(git_repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))

    code, doc = _watch_release(git_repo, "--push")

    assert code != 2 and not doc["error"], doc
    assert doc["result"]["release"]["skipped"] == "head-already-tagged"


def test_an_unpushed_release_tag_on_a_plain_commit_is_reported(git_repo, tmp_path):
    _released_with_origin(git_repo, tmp_path)
    _git(git_repo, "tag", "-a", "v0.1.1", "-m", "Release v0.1.1")
    _git(git_repo, "commit", "--allow-empty", "-qm", "later work")

    code, doc = _watch_release(git_repo, "--push")

    assert code == 2 and "v0.1.1 is not pushed" in doc["result"]["release"]["error"]


def test_review_key_changes_with_the_default_registry_and_overlays(tmp_path, monkeypatch):
    import anchor_client

    shared = tmp_path / "endpoints.yaml"
    shared.write_text("endpoints: []\n", encoding="utf-8")
    monkeypatch.setattr(anchor_client, "DEFAULT_REGISTRY", shared)
    monkeypatch.setenv("ANCHOR_CONFIG_DIR", str(tmp_path / "cfg"))
    root = tmp_path / "proj"
    (root / "var").mkdir(parents=True)
    rp = SimpleNamespace(registry=None, delegate="auto", critic_passes=1)

    def key():
        return ops._review_key(root, {}, "plan", rp)

    first = key()
    shared.write_text("endpoints: [x]\n", encoding="utf-8")
    second = key()
    (root / "var" / "endpoints.local.yaml").write_text("endpoints: []\n", encoding="utf-8")
    third = key()

    assert first != second != third != first


@pytest.mark.parametrize("text,secret", [
    ("error: https://bob:pa/ss@h/v1 failed", "pa/ss"),
    ("connect alice:t0ken@api.example.com refused", "t0ken"),
])
def test_redaction_covers_slashes_and_schemeless_userinfo(text, secret):
    assert secret not in ops._redact(text)


def test_redaction_leaves_scp_style_git_remotes_alone():
    assert ops._redact("push to git@github.com:org/repo.git") == "push to git@github.com:org/repo.git"
