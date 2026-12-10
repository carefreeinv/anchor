"""Protected branches: one lookup (config, host, default) and the paths that obey it."""
from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import anchor_ops as ops
import branch_protection as bp
import pytest
from test_anchor_cli import _watch_release, _watch_release_repo, cli

GH_URL = "https://github.com/acme/app.git"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture(autouse=True)
def _fresh_cache():
    bp._HOST_CACHE.clear()
    bp._REMOTE_CACHE.clear()
    yield
    bp._HOST_CACHE.clear()
    bp._REMOTE_CACHE.clear()


def _stub_gh(tmp_path: Path, monkeypatch, *, protected: set[str] | None) -> Path:
    """A fake ``gh`` on PATH. ``protected=None`` makes every call fail (offline)."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    log = tmp_path / "gh-calls.txt"
    if protected is None:
        body = "#!/bin/sh\necho \"$@\" >> '{log}'\necho 'error connecting' >&2\nexit 1\n"
    else:
        rules = json.dumps([{"type": "pull_request"}, {"type": "update"}])
        cases = "".join(
            f"  */rules/branches/{b}) echo '{rules}' ;;\n"
            f"  */branches/{b}) echo '{{\"protected\": true}}' ;;\n"
            for b in sorted(protected)
        )
        body = (
            "#!/bin/sh\necho \"$@\" >> '{log}'\ncase \"$2\" in\n" + cases
            + "  */rules/branches/*) echo '[]' ;;\n"
            "  */branches/*) echo '{{\"protected\": false}}' ;;\n"
            "  *) exit 1 ;;\nesac\n"
        )
    gh = bindir / "gh"
    gh.write_text(body.replace("{log}", str(log)).replace("{{", "{").replace("}}", "}"),
                  encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")
    return log


def _github_origin(root: Path, bare: Path | None = None) -> None:
    """origin reads as github.com; pushes go to the local *bare* repo."""
    _git(root, "remote", "add", "origin", GH_URL)
    if bare is not None:
        _git(root, "config", f"url.{bare}.pushInsteadOf", GH_URL)


def _dev_ahead(root: Path) -> str:
    _git(root, "checkout", "-q", "-b", "dev")
    (root / "extra.txt").write_text("ahead\n", encoding="utf-8")
    _git(root, "add", "extra.txt")
    _git(root, "commit", "-q", "-m", "dev ahead")
    return _git(root, "rev-parse", "dev")


def _bare(tmp_path: Path, root: Path) -> Path:
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    _git(root, "push", "-q", str(bare), "main")
    return bare


def _remote_sha(bare: Path, branch: str) -> str | None:
    p = subprocess.run(["git", "-C", str(bare), "rev-parse", "-q", "--verify", branch],
                       capture_output=True, text=True, check=False)
    return p.stdout.strip() or None


# --- config ------------------------------------------------------------------------


@pytest.mark.parametrize("text, expected", [
    ("branches:\n  protected: [main, release]\n", ["main", "release"]),
    ("branches:\n  protected:\n    - main\n    - 'stable'  # comment\n", ["main", "stable"]),
    ("version: 1\nbranches:\n  other: x\n", []),
    ("branches:\n  rules:\n    protected: [main]\n", []),  # nested key, not branches.protected
    ("branches:\n  naming: x\n  protected: [main]\n", ["main"]),
    ("rules: []\n", []),
])
def test_configured_protected_reads_flow_and_block_lists(tmp_path, text, expected):
    (tmp_path / "ANCHOR.yml").write_text(text, encoding="utf-8")
    assert bp.configured_protected(tmp_path) == expected


def test_missing_config_is_empty_and_a_scalar_is_an_error(tmp_path):
    assert bp.configured_protected(tmp_path) == []
    (tmp_path / "ANCHOR.yml").write_text("branches:\n  protected: main\n", encoding="utf-8")
    with pytest.raises(bp.ConfigError):
        bp.configured_protected(tmp_path)


def test_a_byte_order_mark_does_not_unprotect(tmp_path):
    (tmp_path / "ANCHOR.yml").write_text("branches:\n  protected: [main]\n", encoding="utf-8-sig")
    assert bp.configured_protected(tmp_path) == ["main"]


@pytest.mark.parametrize("text", ["branches: {protected: [main]}\n", "branches: {\n  protected: [main]}\n"])
def test_an_inline_branches_mapping_is_an_error(tmp_path, text):
    (tmp_path / "ANCHOR.yml").write_text(text, encoding="utf-8")
    with pytest.raises(bp.ConfigError):
        bp.configured_protected(tmp_path)


@pytest.mark.parametrize("url, expected", [
    ("https://github.com/acme/app.git", ("acme", "app")),
    ("git@github.com:acme/app.git", ("acme", "app")),
    ("ssh://git@github.com/acme/app", ("acme", "app")),
    ("https://www.github.com/acme/app.git", ("acme", "app")),
    ("https://gitlab.com/acme/app.git", None),
])
def test_github_repo_parses_origin(git_repo, url, expected):
    _git(git_repo, "remote", "add", "origin", url)
    assert bp.github_repo(git_repo) == expected


# --- is_protected ------------------------------------------------------------------


def test_local_repo_without_config_is_unprotected(git_repo):
    p = bp.is_protected(git_repo, "main")
    assert (p.protected, p.source) == (False, "none")


def test_config_marks_a_branch_protected(git_repo):
    (git_repo / "ANCHOR.yml").write_text("branches:\n  protected: [main]\n", encoding="utf-8")
    assert bp.is_protected(git_repo, "main").source == "config"
    assert not bp.is_protected(git_repo, "dev").protected


def test_host_rules_decide_when_gh_answers(git_repo, tmp_path, monkeypatch):
    _github_origin(git_repo)
    log = _stub_gh(tmp_path, monkeypatch, protected={"main"})
    main, dev = bp.is_protected(git_repo, "main"), bp.is_protected(git_repo, "dev")
    assert (main.protected, main.source, main.host_checked) == (True, "host", True)
    assert (dev.protected, dev.source) == (False, "host")
    calls = log.read_text().splitlines()
    bp.is_protected(git_repo, "main")
    assert log.read_text().splitlines() == calls  # cached per run


def test_offline_host_falls_back_to_defaults_and_says_so(git_repo, tmp_path, monkeypatch):
    _github_origin(git_repo)
    _stub_gh(tmp_path, monkeypatch, protected=None)
    main = bp.is_protected(git_repo, "main")
    assert (main.protected, main.source, main.host_checked) == (True, "default", False)
    assert "host rules were not checked" in main.note
    assert not bp.is_protected(git_repo, "dev").protected


def test_missing_gh_still_applies_config(git_repo, monkeypatch):
    _github_origin(git_repo)
    monkeypatch.setattr(bp.shutil, "which", lambda _name: None)
    (git_repo / "ANCHOR.yml").write_text("branches:\n  protected: [dev]\n", encoding="utf-8")
    assert bp.is_protected(git_repo, "dev").source == "config"
    assert bp.is_protected(git_repo, "main").source == "default"


# --- review --promote --------------------------------------------------------------


def test_promote_to_a_protected_main_pushes_dev_and_names_the_pr(git_repo, tmp_path):
    bare = _bare(tmp_path, git_repo)
    _git(git_repo, "remote", "add", "origin", str(bare))
    (git_repo / ".plans" / "review-needed").mkdir(parents=True)
    (git_repo / "ANCHOR.yml").write_text("branches:\n  protected: [main]\n", encoding="utf-8")
    main_before = _git(git_repo, "rev-parse", "main")
    dev_sha = _dev_ahead(git_repo)

    code, doc = cli(["review", "--promote", "--root", str(git_repo), "--json"],
                    interactive=True, answers=["push"])

    assert code == 0, doc
    assert doc["result"]["merged"] is False
    assert doc["result"]["pushed"] == ["dev"]
    assert _git(git_repo, "rev-parse", "main") == main_before
    assert _remote_sha(bare, "main") == main_before
    assert _remote_sha(bare, "dev") == dev_sha
    assert "gh pr create --base main --head dev" in " ".join(doc["notes"])


def test_promote_skip_on_a_protected_main_pushes_nothing(git_repo, tmp_path):
    bare = _bare(tmp_path, git_repo)
    _git(git_repo, "remote", "add", "origin", str(bare))
    (git_repo / ".plans" / "review-needed").mkdir(parents=True)
    (git_repo / "ANCHOR.yml").write_text("branches:\n  protected: [main]\n", encoding="utf-8")
    main_before = _git(git_repo, "rev-parse", "main")
    _dev_ahead(git_repo)

    code, doc = cli(["review", "--promote", "--root", str(git_repo), "--json"],
                    interactive=True, answers=["skip"])

    assert code == 0, doc
    assert _git(git_repo, "rev-parse", "main") == main_before
    assert _remote_sha(bare, "dev") is None


def test_host_protected_main_is_never_fast_forwarded(git_repo, tmp_path, monkeypatch):
    bare = _bare(tmp_path, git_repo)
    _github_origin(git_repo, bare)
    _stub_gh(tmp_path, monkeypatch, protected={"main"})
    (git_repo / ".plans" / "review-needed").mkdir(parents=True)
    main_before = _git(git_repo, "rev-parse", "main")
    dev_sha = _dev_ahead(git_repo)

    code, doc = cli(["review", "--promote", "--root", str(git_repo), "--json"],
                    interactive=True, answers=["push"])

    assert code == 0, doc
    assert doc["result"]["protection"]["source"] == "host"
    assert _git(git_repo, "rev-parse", "main") == main_before
    assert _remote_sha(bare, "main") == main_before
    assert _remote_sha(bare, "dev") == dev_sha


def test_unprotected_main_still_fast_forwards(git_repo, tmp_path, monkeypatch):
    _github_origin(git_repo)
    _stub_gh(tmp_path, monkeypatch, protected=set())
    (git_repo / ".plans" / "review-needed").mkdir(parents=True)
    dev_sha = _dev_ahead(git_repo)

    code, doc = cli(["review", "--promote", "--root", str(git_repo), "--json"],
                    interactive=True, answers=["promote"])

    assert code == 0, doc
    assert doc["result"]["merged"] is True
    assert _git(git_repo, "rev-parse", "main") == dev_sha


def test_squash_merged_dev_is_not_offered_again(git_repo):
    """After a squash PR, main has dev's tree but not its commits: nothing to promote."""
    (git_repo / "ANCHOR.yml").write_text("branches:\n  protected: [main]\n", encoding="utf-8")
    _git(git_repo, "add", "ANCHOR.yml")
    _git(git_repo, "commit", "-q", "-m", "config")
    _dev_ahead(git_repo)
    _git(git_repo, "checkout", "-q", "main")
    _git(git_repo, "merge", "-q", "--squash", "dev")
    _git(git_repo, "commit", "-q", "-m", "squash dev")
    assert ops._promote_hint(str(git_repo)) is None

    _git(git_repo, "checkout", "-q", "dev")
    (git_repo / "more.txt").write_text("more\n", encoding="utf-8")
    _git(git_repo, "add", "more.txt")
    _git(git_repo, "commit", "-q", "-m", "more")
    assert ops._promote_hint(str(git_repo)) is not None


# --- watch --promote ---------------------------------------------------------------


def test_watch_never_promotes_a_protected_main(git_repo, tmp_path):
    bare = _bare(tmp_path, git_repo)
    _git(git_repo, "remote", "add", "origin", str(bare))
    (git_repo / ".plans" / "review-needed").mkdir(parents=True)
    (git_repo / "ANCHOR.yml").write_text("branches:\n  protected: [main]\n", encoding="utf-8")
    main_before = _git(git_repo, "rev-parse", "main")
    _dev_ahead(git_repo)

    _, doc = cli(["watch", "--once", "--no-run", "--promote", "--json",
                  "--root", str(git_repo)])

    promo = doc["result"]["promote"]
    assert promo["ok"] is False and promo["skipped"] == "protected"
    assert "gh pr create --base main --head dev" in promo["error"]
    assert _git(git_repo, "rev-parse", "main") == main_before
    assert _remote_sha(bare, "dev") is None  # unattended: never pushes


# --- release -----------------------------------------------------------------------


def test_release_never_pushes_a_protected_base(git_repo):
    (git_repo / "ANCHOR.yml").write_text("branches:\n  protected: [main]\n", encoding="utf-8")
    refs, note = ops._release_push_refs(git_repo, "main", "v1.0.0")
    assert refs == ["v1.0.0"]
    assert note and "main itself is never pushed" in note
    _git(git_repo, "branch", "dev")
    assert ops._release_push_refs(git_repo, "dev", "v1.0.0") == (["dev", "v1.0.0"], None)
    assert ops._release_push_refs(git_repo, "heads/main", "v1.0.0")[0] == ["v1.0.0"]
    sha = _git(git_repo, "rev-parse", "HEAD")
    refs, note = ops._release_push_refs(git_repo, sha, "v1.0.0")
    assert refs == ["v1.0.0"] and "not a local branch" in note


def _protected_release_repo(repo: Path, tmp_path: Path) -> Path:
    """main is the release base (no dev), protected by config; origin is a bare repo."""
    _watch_release_repo(repo)
    (repo / "ANCHOR.yml").write_text("branches:\n  protected: [main]\n", encoding="utf-8")
    _git(repo, "add", "ANCHOR.yml")
    _git(repo, "commit", "-q", "-m", "protect main")
    bare = _bare(tmp_path, repo)
    _git(repo, "remote", "add", "origin", str(bare))
    _git(repo, "fetch", "-q", "origin")
    return bare


def _tag_list(repo: Path) -> list[str]:
    return _git(repo, "tag").split()


def test_release_refuses_a_protected_base_and_writes_nothing(git_repo, tmp_path):
    bare = _protected_release_repo(git_repo, tmp_path)
    head = _git(git_repo, "rev-parse", "main")

    code, doc = cli(["release", "--yes", "--push", "--tag", "v0.1.1", "--no-delegate",
                     "--json", "--root", str(git_repo)], interactive=True)

    assert code != 0, doc
    assert "never commits, tags or pushes a protected branch" in doc["error"]
    assert _git(git_repo, "rev-parse", "main") == head  # no Release commit
    assert _tag_list(git_repo) == ["v0.1.0"]
    assert _remote_sha(bare, "main") == head
    assert _tag_list(bare) == []


def test_watch_release_skips_a_protected_base(git_repo, tmp_path):
    bare = _protected_release_repo(git_repo, tmp_path)
    head = _git(git_repo, "rev-parse", "main")

    _, doc = _watch_release(git_repo, "--push")

    release = doc["result"]["release"]
    assert release["skipped"] == "base-protected" and release["ok"] is False
    assert "never commits, tags or pushes a protected branch" in release["note"]
    assert _git(git_repo, "rev-parse", "main") == head
    assert _tag_list(git_repo) == ["v0.1.0"]
    assert _remote_sha(bare, "main") == head
    assert _tag_list(bare) == []


@pytest.mark.parametrize("alias", ["HEAD", "refs/heads/main"])
def test_release_resolves_a_base_alias_before_the_protection_check(git_repo, tmp_path, alias):
    bare = _protected_release_repo(git_repo, tmp_path)
    head = _git(git_repo, "rev-parse", "main")

    code, doc = cli(["release", "--yes", "--push", "--base", alias, "--tag", "v0.1.1",
                     "--no-delegate", "--json", "--root", str(git_repo)], interactive=True)

    assert code != 0, doc
    assert "never commits, tags or pushes a protected branch" in doc["error"]
    assert _git(git_repo, "rev-parse", "main") == head
    assert _tag_list(git_repo) == ["v0.1.0"]
    assert _remote_sha(bare, "main") == head
    assert _tag_list(bare) == []


def _protected_main_checked_out_at_dev(repo: Path, tmp_path: Path) -> Path:
    """dev and main at one commit, protected main checked out: the state after a promote."""
    bare = _protected_release_repo(repo, tmp_path)
    _git(repo, "branch", "dev")
    _git(repo, "checkout", "-q", "main")
    return bare


def test_release_refuses_when_the_checked_out_branch_is_protected(git_repo, tmp_path):
    bare = _protected_main_checked_out_at_dev(git_repo, tmp_path)
    head = _git(git_repo, "rev-parse", "main")

    code, doc = cli(["release", "--yes", "--push", "--tag", "v0.1.1", "--no-delegate",
                     "--json", "--root", str(git_repo)], interactive=True)

    assert code != 0, doc
    assert "checked-out branch main" in doc["error"]
    assert _git(git_repo, "rev-parse", "main") == head
    assert _git(git_repo, "rev-parse", "dev") == head
    assert _tag_list(git_repo) == ["v0.1.0"]
    assert _remote_sha(bare, "main") == head
    assert _tag_list(bare) == []


def test_watch_release_skips_when_the_checked_out_branch_is_protected(git_repo, tmp_path):
    bare = _protected_main_checked_out_at_dev(git_repo, tmp_path)
    head = _git(git_repo, "rev-parse", "main")

    _, doc = _watch_release(git_repo, "--push")

    release = doc["result"]["release"]
    assert release["skipped"] == "base-protected"
    assert "checked-out branch main" in release["note"]
    assert _git(git_repo, "rev-parse", "main") == head
    assert _tag_list(git_repo) == ["v0.1.0"]
    assert _tag_list(bare) == []


def test_watch_release_reports_the_protection_config_error(git_repo, tmp_path):
    _protected_release_repo(git_repo, tmp_path)
    (git_repo / "ANCHOR.yml").write_text("branches:\n  protected: main\n", encoding="utf-8")
    _git(git_repo, "commit", "-q", "-am", "scalar protected")

    _, doc = _watch_release(git_repo, "--push")

    release = doc["result"]["release"]
    assert release["skipped"] == "protection-config"
    assert "protected" in release["error"]
    assert _tag_list(git_repo) == ["v0.1.0"]


def test_release_dry_run_names_the_protected_base_refusal(git_repo, tmp_path):
    _protected_release_repo(git_repo, tmp_path)

    _, doc = cli(["release", "--dry-run", "--no-delegate", "--json", "--root", str(git_repo)])

    assert any("a real release would refuse" in n and "protected" in n for n in doc["notes"]), doc


def test_watch_release_recovery_on_a_protected_base_pushes_the_tag_only(git_repo, tmp_path):
    bare = _protected_release_repo(git_repo, tmp_path)
    before = _remote_sha(bare, "main")
    # A ship stopped after commit + tag, before the push.
    _git(git_repo, "commit", "-q", "--allow-empty", "-m", "Release v0.1.1")
    _git(git_repo, "tag", "-a", "v0.1.1", "-m", "Release v0.1.1")

    out = ops.watch_release_recover(git_repo, True)

    assert out and out["exit_code"] == ops.EXIT_OK, out
    assert out["pushed"] == ["v0.1.1"]
    assert "main itself is never pushed" in out["note"]
    assert _remote_sha(bare, "main") == before
    assert _tag_list(bare) == ["v0.1.1"]
    assert ops.watch_release_recover(git_repo, True) is None  # published: nothing left


def test_release_reads_heads_main_as_the_protected_main(git_repo, tmp_path):
    bare = _protected_release_repo(git_repo, tmp_path)
    before = _remote_sha(bare, "main")
    _git(git_repo, "commit", "-q", "--allow-empty", "-m", "local only on main")
    _git(git_repo, "tag", "-a", "v0.1.1", "-m", "Release v0.1.1")
    _git(git_repo, "checkout", "-q", "-b", "dev")

    code, doc = cli(["release", "--push", "--base", "heads/main", "--tag", "v0.1.1",
                     "--no-delegate", "--json", "--root", str(git_repo)], interactive=True)

    assert code != 0, doc
    assert "never commits, tags or pushes a protected branch" in doc["error"]
    assert _remote_sha(bare, "main") == before
    assert _tag_list(bare) == []


def _protected_trunk_repo(repo: Path, tmp_path: Path) -> Path:
    """No dev/develop/main/master: the release base falls back to the checked-out trunk."""
    bare = _protected_release_repo(repo, tmp_path)
    _git(repo, "branch", "-m", "main", "trunk")
    (repo / "ANCHOR.yml").write_text("branches:\n  protected: [trunk]\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "protect trunk")
    _git(repo, "push", "-q", "origin", "trunk")
    return bare


def test_release_base_fallback_names_the_checked_out_branch(git_repo, tmp_path):
    _protected_trunk_repo(git_repo, tmp_path)
    assert ops._release_base(git_repo, None) == "trunk"


def test_watch_release_recovery_never_pushes_a_protected_fallback_base(git_repo, tmp_path):
    bare = _protected_trunk_repo(git_repo, tmp_path)
    before = _remote_sha(bare, "trunk")
    _git(git_repo, "commit", "-q", "--allow-empty", "-m", "Release v0.1.1")
    _git(git_repo, "tag", "-a", "v0.1.1", "-m", "Release v0.1.1")

    out = ops.watch_release_recover(git_repo, True)

    assert out and out["pushed"] == ["v0.1.1"], out
    assert _remote_sha(bare, "trunk") == before
    assert _tag_list(bare) == ["v0.1.1"]


def test_tag_only_release_on_a_protected_base_counts_as_published(git_repo, tmp_path):
    bare = _protected_release_repo(git_repo, tmp_path)
    _git(git_repo, "tag", "-a", "v0.1.1", "-m", "Release v0.1.1")
    _git(git_repo, "commit", "-q", "--allow-empty", "-m", "later")

    missing = ops._unpushed_release(git_repo)
    assert missing and "git push origin v0.1.1" in missing["error"]
    assert "refs/heads/main" not in missing["error"]

    _git(git_repo, "push", "-q", str(bare), "v0.1.1")
    assert ops._unpushed_release(git_repo) is None
    _, doc = _watch_release(git_repo, "--push")
    assert "not pushed" not in json.dumps(doc["result"].get("release"))


# --- follow-ups: lookup edge cases ---------------------------------------------------


def _script_gh(tmp_path: Path, monkeypatch, body: str) -> Path:
    """A fake ``gh`` running *body* (sh); every call is logged to gh-calls.txt."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    log = tmp_path / "gh-calls.txt"
    gh = bindir / "gh"
    gh.write_text(f"#!/bin/sh\necho \"$@\" >> '{log}'\n{body}\n", encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")
    return log


def test_no_host_says_host_rules_were_not_checked(git_repo, capsys):
    p = bp.is_protected(git_repo, "main", host=False)
    assert p.host_checked is False and "host rules were not checked" in p.note
    assert bp.main(["main", "--root", str(git_repo), "--no-host", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["host_checked"] is False


def test_a_failed_host_lookup_is_tried_again(git_repo, tmp_path, monkeypatch):
    _github_origin(git_repo)
    _stub_gh(tmp_path, monkeypatch, protected=None)  # offline
    assert bp.is_protected(git_repo, "dev").source == "default"
    _stub_gh(tmp_path, monkeypatch, protected={"dev"})  # back online, same process
    p = bp.is_protected(git_repo, "dev")
    assert (p.protected, p.source) == (True, "host")


def test_a_hanging_gh_bounds_the_empty_queue_review(git_repo, tmp_path, monkeypatch):
    import time

    _github_origin(git_repo)
    log = _script_gh(tmp_path, monkeypatch, "exec sleep 30")
    _git(git_repo, "checkout", "-q", "-b", "dev")
    _git(git_repo, "commit", "-q", "--allow-empty", "-m", "squash-merged: same tree as main")
    (git_repo / ".plans" / "review-needed").mkdir(parents=True)

    start = time.monotonic()
    cli(["review", "--root", str(git_repo), "--json"])  # empty queue: the promote hint
    assert time.monotonic() - start < 10
    assert log.exists()  # gh was asked, and given up on


def test_github_remote_reads_an_ssh_alias_through_gh(git_repo, tmp_path, monkeypatch):
    _git(git_repo, "remote", "add", "origin", "git@gh-work:acme/app.git")
    log = _script_gh(tmp_path, monkeypatch, (
        'case "$1 $2" in\n'
        '  "repo view") echo \'{"nameWithOwner": "acme/app", "url": "https://github.com/acme/app"}\' ;;\n'
        '  *) exit 1 ;;\nesac'
    ))
    assert bp.github_remote(git_repo) == ("github.com", "acme", "app")
    assert bp.github_repo(git_repo) == ("acme", "app")
    p = bp.is_protected(git_repo, "main")
    assert (p.protected, p.source) == (True, "default")  # GitHub, rules unreadable
    assert "--hostname" not in log.read_text()


def test_github_enterprise_rules_are_read_from_its_host(git_repo, tmp_path, monkeypatch):
    _git(git_repo, "remote", "add", "origin", "git@ghe.corp.example:acme/app.git")
    rules = json.dumps([{"type": "pull_request"}])
    log = _script_gh(tmp_path, monkeypatch, (
        'case "$*" in\n'
        '  "repo view"*) echo \'{"nameWithOwner": "acme/app", "url": "https://ghe.corp.example/acme/app"}\' ;;\n'
        f'  "api --hostname ghe.corp.example repos/acme/app/rules/branches/release") echo \'{rules}\' ;;\n'
        '  *) exit 1 ;;\nesac'
    ))
    p = bp.is_protected(git_repo, "release")
    assert (p.protected, p.source) == (True, "host")
    assert "api --hostname ghe.corp.example" in log.read_text()


def test_a_local_path_origin_never_asks_gh(git_repo, tmp_path, monkeypatch):
    bare = _bare(tmp_path, git_repo)
    _git(git_repo, "remote", "add", "origin", str(bare))
    log = _script_gh(tmp_path, monkeypatch, "exit 1")
    assert bp.github_remote(git_repo) is None
    assert not log.exists()


# --- follow-ups: release push and promote --------------------------------------------


def _dev_checked_out_at_protected_main(repo: Path, tmp_path: Path) -> Path:
    bare = _protected_release_repo(repo, tmp_path)
    _git(repo, "checkout", "-q", "-b", "dev")
    _git(repo, "push", "-q", "origin", "refs/heads/dev:refs/heads/dev")
    return bare


def test_release_push_ignores_a_remote_push_mapping(git_repo, tmp_path):
    bare = _dev_checked_out_at_protected_main(git_repo, tmp_path)
    main_before = _remote_sha(bare, "main")
    _git(git_repo, "config", "remote.origin.push", "refs/heads/dev:refs/heads/main")

    code, doc = cli(["release", "--yes", "--push", "--tag", "v0.1.1", "--no-delegate",
                     "--json", "--root", str(git_repo)], interactive=True)

    assert code == 0, doc
    assert doc["result"]["pushed"] == ["dev", "v0.1.1"]
    assert _remote_sha(bare, "main") == main_before
    assert _remote_sha(bare, "dev") == _git(git_repo, "rev-parse", "dev")
    assert _tag_list(bare) == ["v0.1.1"]


@pytest.mark.parametrize("base", ["main~0", "origin/main"])
def test_release_yes_refuses_a_base_that_is_not_a_branch(git_repo, tmp_path, base):
    _dev_checked_out_at_protected_main(git_repo, tmp_path)
    dev_before = _git(git_repo, "rev-parse", "dev")

    code, doc = cli(["release", "--yes", "--base", base, "--tag", "v0.1.1", "--no-delegate",
                     "--json", "--root", str(git_repo)], interactive=True)

    assert code != 0, doc
    assert "is not a local branch" in doc["error"]
    assert _git(git_repo, "rev-parse", "dev") == dev_before
    assert _tag_list(git_repo) == ["v0.1.0"]


def test_watch_release_skips_a_detached_head(git_repo, tmp_path):
    _watch_release_repo(git_repo)
    _git(git_repo, "checkout", "-q", "--detach")  # then no base branch is left at all
    for b in ("dev", "develop", "main", "master"):
        subprocess.run(["git", "-C", str(git_repo), "branch", "-D", b], capture_output=True)

    _, doc = _watch_release(git_repo, "--push")

    assert doc["result"]["release"] == {"ok": False, "skipped": "base-not-a-branch"}
    assert _tag_list(git_repo) == ["v0.1.0"]


def test_promote_never_pushes_a_protected_integration_branch(git_repo, tmp_path):
    (git_repo / "ANCHOR.yml").write_text("branches:\n  protected: [main, dev]\n", encoding="utf-8")
    _git(git_repo, "add", "ANCHOR.yml")
    _git(git_repo, "commit", "-q", "-m", "protect main and dev")
    bare = _bare(tmp_path, git_repo)
    _git(git_repo, "remote", "add", "origin", str(bare))
    (git_repo / ".plans" / "review-needed").mkdir(parents=True)
    _dev_ahead(git_repo)

    code, doc = cli(["review", "--promote", "--root", str(git_repo), "--json"],
                    interactive=True, answers=["push"])

    assert code == 0, doc
    assert "pushed" not in doc["result"]
    assert any("dev: protected" in n and "not pushed" in n for n in doc["notes"]), doc
    assert _remote_sha(bare, "dev") is None


# --- follow-ups, review round 2 ------------------------------------------------------


def _rules_then(tmp_path, monkeypatch, branches_body: str, rules: str = "echo '[]'") -> Path:
    """A gh whose rulesets call runs *rules* and whose branches call runs *branches_body*."""
    return _script_gh(tmp_path, monkeypatch, (
        'case "$2" in\n'
        f'  */rules/branches/*) {rules} ;;\n'
        f'  */branches/*) {branches_body} ;;\n'
        '  *) exit 1 ;;\nesac'
    ))


@pytest.mark.parametrize("branches_body", ["exit 1", "exec sleep 30", "echo '{}'"])
def test_a_half_answered_host_lookup_is_unknown(git_repo, tmp_path, monkeypatch, branches_body):
    _github_origin(git_repo)
    _rules_then(tmp_path, monkeypatch, branches_body)

    p = bp.is_protected(git_repo, "main", timeout=1)

    assert (p.protected, p.source, p.host_checked) == (True, "default", False)
    assert bp._HOST_CACHE == {}


def test_unread_rulesets_never_mean_not_protected(git_repo, tmp_path, monkeypatch):
    _github_origin(git_repo)
    _rules_then(tmp_path, monkeypatch, "echo '{\"protected\": false}'", rules="exit 1")
    assert bp.is_protected(git_repo, "main").source == "default"
    _rules_then(tmp_path, monkeypatch, "echo '{\"protected\": false}'")  # both read now
    p = bp.is_protected(git_repo, "main")
    assert (p.protected, p.source) == (False, "host")


def test_classic_protection_alone_is_definite(git_repo, tmp_path, monkeypatch):
    _github_origin(git_repo)
    _rules_then(tmp_path, monkeypatch, "echo '{\"protected\": true}'", rules="exit 1")
    p = bp.is_protected(git_repo, "dev")
    assert (p.protected, p.source) == (True, "host")


def test_only_the_review_hint_shortens_the_gh_wait(git_repo, monkeypatch):
    seen: list[float] = []

    def fake(root, branch, *, host=True, timeout=bp.HOST_TIMEOUT):
        seen.append(timeout)
        return bp.Protection(branch, False, "none", host_checked=True)

    monkeypatch.setattr(bp, "is_protected", fake)
    _git(git_repo, "checkout", "-q", "-b", "dev")
    _git(git_repo, "commit", "-q", "--allow-empty", "-m", "squash-merged: same tree as main")
    (git_repo / ".plans" / "review-needed").mkdir(parents=True)

    cli(["review", "--root", str(git_repo), "--json"])
    cli(["review", "--promote", "--root", str(git_repo), "--json"], interactive=True, answers=["skip"])

    assert seen[0] == 5
    assert seen[1:] and set(seen[1:]) == {bp.HOST_TIMEOUT}


def test_gh_answering_for_another_remote_is_not_taken(git_repo, tmp_path, monkeypatch):
    _git(git_repo, "remote", "add", "origin", "git@gh-work:me/fork.git")
    _script_gh(tmp_path, monkeypatch, (
        'case "$1 $2" in\n'
        '  "repo view") echo \'{"nameWithOwner": "acme/app", "url": "https://github.com/acme/app"}\' ;;\n'
        '  *) exit 1 ;;\nesac'
    ))
    assert bp.github_remote(git_repo) is None


def test_repo_view_waits_at_most_its_own_timeout(git_repo, tmp_path, monkeypatch):
    import time

    _git(git_repo, "remote", "add", "origin", "git@gh-work:acme/app.git")
    _script_gh(tmp_path, monkeypatch, "exec sleep 30")
    monkeypatch.setattr(bp, "REPO_VIEW_TIMEOUT", 1)

    start = time.monotonic()
    assert bp.github_remote(git_repo, timeout=bp.HOST_TIMEOUT) is None
    assert time.monotonic() - start < 5


@pytest.mark.parametrize(("url", "asks_gh"), [
    ("gh-work:acme/app.git", True),           # user from ~/.ssh/config
    ("git@gh-work:acme/app.git", True),
    ("ssh://git@ghe.corp.example/acme/app.git", True),
    ("/srv/git/app.git", False),
    ("../app.git", False),
    ("file:///srv/git/app.git", False),
])
def test_which_origins_are_worth_asking_gh(git_repo, tmp_path, monkeypatch, url, asks_gh):
    _git(git_repo, "remote", "add", "origin", url)
    log = _script_gh(tmp_path, monkeypatch, "exit 1")
    bp.github_remote(git_repo)
    assert log.exists() is asks_gh


def test_a_branch_named_like_the_tag_is_pushed_as_a_branch():
    from anchor_ops import _explicit_refspecs

    assert _explicit_refspecs(["v1.0.0", "v1.0.0"], "v1.0.0") == [
        "refs/heads/v1.0.0:refs/heads/v1.0.0", "refs/tags/v1.0.0:refs/tags/v1.0.0",
    ]
    assert _explicit_refspecs(["v1.0.0"], "v1.0.0") == ["refs/tags/v1.0.0:refs/tags/v1.0.0"]
