"""Changelog layouts: detection, fold, migration, and releases from fragments."""
from datetime import date
from pathlib import Path

import changelog_layout as cl
import commit_prep
import pytest
from test_anchor_cli import _git, _tags, _watch_release, _watch_release_repo, cli

RELEASED = "## [0.1.0] - 2026-01-01\r\n\r\n- older   \n\n\n### Added\n- odd spacing\n"


def _fragment(root: Path, name: str, text: str = "note\n") -> Path:
    path = root / "changelog.d" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _fragment_repo(repo: Path) -> None:
    _watch_release_repo(repo)
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n## [0.1.0] - 2026-01-01\n\n- older\n", encoding="utf-8")
    _fragment(repo, "README.md", cl.README)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "fragments layout")


def _commit(repo: Path) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "notes")


def _release(repo: Path, *args: str):
    return cli(["release", "--yes", "--skip-review", "--tag", "v0.2.0", "--json",
                "--root", str(repo), *args], interactive=True)


# --- detection -----------------------------------------------------------------


@pytest.mark.parametrize("files,expected", [
    ({}, (cl.NONE, None)),
    ({"CHANGELOG.md": "x"}, (cl.SINGLE, None)),
    ({"CHANGELOG.md": "x", "changelog.d/README.md": cl.README}, (cl.FRAGMENTS, "anchor")),
    ({"changelog.d/a.fixed.md": "x"}, (cl.FRAGMENTS, "anchor")),
    ({"CHANGELOG.md": "x", "changelog.d/12.feature.md": "x"}, (cl.FRAGMENTS, None)),
    ({"towncrier.toml": "", "changelog.d/a.fixed.md": "x"}, (cl.FRAGMENTS, "towncrier")),
    ({"pyproject.toml": "[tool.towncrier]\n"}, (cl.FRAGMENTS, "towncrier")),
    ({"pyproject.toml": "[tool.scriv]\n"}, (cl.FRAGMENTS, "scriv")),
    ({"setup.cfg": "[scriv]\n"}, (cl.FRAGMENTS, "scriv")),
    ({".changie.yaml": ""}, (cl.FRAGMENTS, "changie")),
])
def test_detect(tmp_path, files, expected):
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    layout = cl.detect(tmp_path)
    assert (layout.kind, layout.tool) == expected


# --- fold ----------------------------------------------------------------------


def test_fold_groups_fragments_with_bullets_left_under_unreleased(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Fixed\n\n- by hand\n\n## [0.1.0] - x\n\n- older\n",
        encoding="utf-8")
    _fragment(tmp_path, "README.md", cl.README)
    _fragment(tmp_path, "b.fixed.md", "- b\n")
    _fragment(tmp_path, "a.fixed.md", "a first\n\nsecond paragraph\n")
    _fragment(tmp_path, "c.added.md", "- c\n")

    assert cl.wants_minor(tmp_path)
    assert cl.fold(tmp_path, "v0.2.0")

    assert (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8") == (
        f"# Changelog\n\n## [Unreleased]\n\n## [0.2.0] - {date.today().isoformat()}\n\n"
        "### Added\n\n- c\n\n### Fixed\n\n- by hand\n- a first\n\n  second paragraph\n- b\n\n"
        "## [0.1.0] - x\n\n- older\n")
    assert [p.name for p in (tmp_path / "changelog.d").iterdir()] == ["README.md"]
    assert cl.detect(tmp_path).ours and not cl.has_unreleased(tmp_path)


def test_fold_without_an_unreleased_heading_or_any_release(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
    _fragment(tmp_path, "a.fixed.md")
    assert cl.fold(tmp_path, "0.1.0")
    text = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    assert text.startswith("# Changelog\n\n## [Unreleased]\n\n## [0.1.0] - ")
    assert text.endswith("### Fixed\n\n- note\n")


def test_fold_refuses_an_existing_version_and_keeps_the_fragments(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text("## [Unreleased]\n\n## [0.1.0] - x\n", encoding="utf-8")
    note = _fragment(tmp_path, "a.fixed.md")
    assert not cl.fold(tmp_path, "v0.1.0")
    assert note.is_file()


@pytest.mark.parametrize("name,text", [("a.feature.md", "x"), ("a.md", "x"), ("b.fixed.md", " \n")])
def test_fold_refuses_a_fragment_it_would_lose(tmp_path, name, text):
    (tmp_path / "CHANGELOG.md").write_text("## [Unreleased]\n", encoding="utf-8")
    _fragment(tmp_path, "README.md", cl.README)
    _fragment(tmp_path, name, text)
    with pytest.raises(cl.ChangelogError, match=name):
        cl.fold(tmp_path, "0.1.0")
    assert (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8") == "## [Unreleased]\n"


# --- migration -----------------------------------------------------------------


def test_migrate_moves_each_bullet_and_leaves_released_sections_byte_identical(tmp_path):
    path = tmp_path / "CHANGELOG.md"
    path.write_bytes((
        "# Changelog\n\n## [Unreleased]\n\n- loose note\n\n### Added\n\n- **New `thing`.** one\n"
        "  continued\n\n  more\n- **New `thing`.** one\n\n### Docs\n\n- other heading\n\n"
        + RELEASED).encode())

    written = cl.migrate(tmp_path)

    assert [p.name for p in written] == [
        "loose-note.changed.md", "new-thing-one.added.md", "new-thing-one.added.2.md"]
    assert written[1].read_text(encoding="utf-8") == (
        "- **New `thing`.** one\n  continued\n\n  more\n")
    data = path.read_bytes().decode()
    assert data.endswith(RELEASED)
    head = data[: -len(RELEASED)].replace("\r\n", "\n")
    assert head == "# Changelog\n\n## [Unreleased]\n\n### Docs\n\n- other heading\n\n"
    assert cl.detect(tmp_path).ours
    with pytest.raises(cl.ChangelogError):
        cl.migrate(tmp_path)


def test_migrate_keeps_prose_and_link_references(tmp_path):
    path = tmp_path / "CHANGELOG.md"
    path.write_text("## [Unreleased]\n\nIntro.\n\n### Fixed\n\n- a\n\n[Unreleased]: https://x\n",
                    encoding="utf-8")
    assert [p.name for p in cl.migrate(tmp_path)] == ["a.fixed.md"]
    text = path.read_text(encoding="utf-8")
    assert "Intro." in text and "[Unreleased]: https://x" in text and "- a" not in text


def test_main_migrates_once_then_refuses(tmp_path, capsys):
    (tmp_path / "CHANGELOG.md").write_text("## [Unreleased]\n\n- a\n", encoding="utf-8")
    assert cl.main(["--root", str(tmp_path), "--migrate"]) == 0
    assert cl.main(["--root", str(tmp_path), "--migrate"]) == 1
    assert cl.main(["--root", str(tmp_path)]) == 0
    assert "fragments (anchor)" in capsys.readouterr().out


# --- parallel branches and releases --------------------------------------------


def test_branches_adding_fragments_merge_without_conflict(git_repo):
    _fragment_repo(git_repo)
    base = _git(git_repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    for slug in ("one", "two"):
        _git(git_repo, "checkout", "-q", "-b", f"feature/{slug}", base)
        cl.add_fragment(git_repo, slug, "changed", slug)
        _commit(git_repo)
    _git(git_repo, "checkout", "-q", base)
    _git(git_repo, "merge", "-q", "--no-edit", "feature/one")
    _git(git_repo, "merge", "-q", "--no-edit", "feature/two")
    assert [p.name for p in cl.fragments(git_repo)] == ["one.changed.md", "two.changed.md"]


def test_release_folds_fragments_in_the_release_commit(git_repo):
    _fragment_repo(git_repo)
    _fragment(git_repo, "a.fixed.md")
    _commit(git_repo)
    stray = _fragment(git_repo, "stray.fixed.md", "not committed\n")

    code, doc = _release(git_repo)

    assert code == 0, doc
    assert "v0.2.0" in _tags(git_repo)
    shown = _git(git_repo, "show", "--name-status", "--format=", "HEAD")
    assert "D\tchangelog.d/a.fixed.md" in shown and "CHANGELOG.md" in shown
    text = (git_repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "- note" in text and "not committed" not in text
    assert stray.is_file() and "stray.fixed.md" in " ".join(doc["notes"])


def test_a_failed_release_restores_the_fragments(git_repo):
    _fragment_repo(git_repo)
    _fragment(git_repo, "a.fixed.md")
    (git_repo / "tests").mkdir(exist_ok=True)
    (git_repo / "tests" / "test_red.py").write_text("def test_x():\n    assert 0\n", encoding="utf-8")
    _commit(git_repo)

    code, _ = _release(git_repo)

    assert code == 2 and "v0.2.0" not in _tags(git_repo)
    assert (git_repo / "changelog.d" / "a.fixed.md").read_text(encoding="utf-8") == "note\n"
    assert _git(git_repo, "status", "--porcelain", "--untracked-files=no") == ""


def test_release_refuses_fragments_with_no_changelog_to_fold_into(git_repo):
    _fragment_repo(git_repo)
    _fragment(git_repo, "a.fixed.md")
    _git(git_repo, "rm", "-q", "CHANGELOG.md")
    _commit(git_repo)
    code, doc = _release(git_repo)
    assert code == 2 and "no tracked CHANGELOG.md" in doc["error"]


def test_watch_waits_on_an_empty_layout_and_on_a_bad_fragment_then_releases(git_repo):
    _fragment_repo(git_repo)
    assert _watch_release(git_repo)[1]["result"]["release"]["skipped"] == "unreleased-empty"
    bad = _fragment(git_repo, "a.feature.md")
    _commit(git_repo)
    assert _watch_release(git_repo)[1]["result"]["release"]["skipped"] == "changelog-bad-fragment"
    bad.rename(bad.with_name("a.added.md"))
    _commit(git_repo)
    _watch_release(git_repo)
    assert "v0.2.0" in _tags(git_repo)  # an added fragment is a minor bump


# --- the upgrade offer ---------------------------------------------------------


def test_release_dry_run_offers_the_upgrade_and_changes_nothing(git_repo):
    _watch_release_repo(git_repo)
    text = (git_repo / "CHANGELOG.md").read_text(encoding="utf-8")
    _, doc = cli(["release", "--dry-run", "--skip-review", "--json", "--root", str(git_repo)])
    assert "--migrate" in " ".join(doc["notes"])
    assert (git_repo / "CHANGELOG.md").read_text(encoding="utf-8") == text
    assert not (git_repo / "changelog.d").exists()


def test_no_offer_with_fragments_or_another_tool(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text("## [Unreleased]\n", encoding="utf-8")
    assert cl.upgrade_offer(tmp_path)
    (tmp_path / "towncrier.toml").write_text("", encoding="utf-8")
    assert cl.upgrade_offer(tmp_path) is None
    assert "towncrier build" in cl.tool_note(tmp_path)


# --- commit-prep ---------------------------------------------------------------


def test_nudge_follows_the_layout(git_repo):
    (git_repo / "CHANGELOG.md").write_text("## [Unreleased]\n", encoding="utf-8")
    assert commit_prep.nudge_changelog(git_repo, ["a.py"]) == "CHANGELOG.md nudged"

    text = (git_repo / "CHANGELOG.md").read_text(encoding="utf-8")
    _git(git_repo, "checkout", "-q", "-b", "feature/my-plan")
    _fragment(git_repo, "README.md", cl.README)
    note = commit_prep.nudge_changelog(git_repo, ["a.py"])
    assert note == "changelog.d/my-plan.changed.md written"
    assert (git_repo / "CHANGELOG.md").read_text(encoding="utf-8") == text
    assert commit_prep.nudge_changelog(git_repo, ["a.py", "changelog.d/my-plan.changed.md"]) is None

    (git_repo / "towncrier.toml").write_text("", encoding="utf-8")
    assert commit_prep.nudge_changelog(git_repo, ["b.py"]) is None
