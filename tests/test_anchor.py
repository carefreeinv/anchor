import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import anchor


def _tty(monkeypatch, is_tty: bool) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: is_tty, raising=False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: is_tty, raising=False)


def _no_input(*_a):
    raise AssertionError("bare anchor must not prompt here")


@pytest.mark.parametrize("is_tty", [True, False])
def test_bare_anchor_inside_plans_tree_says_already_set_up(
    tmp_path, monkeypatch, capsys, is_tty,
):
    (tmp_path / ".plans" / "features").mkdir(parents=True)
    _git_init(tmp_path)  # inside a git repo a folder is a subfolder of its project
    sub = tmp_path / "src" / "pkg"
    sub.mkdir(parents=True)
    (sub / "mod.py").write_text("", encoding="utf-8")
    monkeypatch.chdir(sub)
    _tty(monkeypatch, is_tty)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main([])  # exit 0: returns without SystemExit
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    assert f"already set up for Anchor at {tmp_path.resolve()}" in out
    assert "anchor work" in out


def test_bare_anchor_with_manifest_only_says_already_set_up(tmp_path, monkeypatch, capsys):
    (tmp_path / anchor.MANIFEST_NAME).write_text("{}\n", encoding="utf-8")
    _git_init(tmp_path)
    sub = tmp_path / "docs"
    sub.mkdir()
    (sub / "index.md").write_text("", encoding="utf-8")
    monkeypatch.chdir(sub)
    _tty(monkeypatch, True)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main([])
    assert f"already set up for Anchor at {tmp_path.resolve()}" in capsys.readouterr().out


def test_bare_anchor_outside_project_non_tty_names_init(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _tty(monkeypatch, False)
    monkeypatch.setattr("builtins.input", _no_input)
    with pytest.raises(SystemExit) as ei:
        anchor.main([])
    assert ei.value.code == 2
    assert "anchor init" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("reply", ["", "n", "no", "maybe", None])
def test_bare_anchor_tty_declined_writes_nothing(tmp_path, monkeypatch, capsys, reply):
    monkeypatch.chdir(tmp_path)
    _tty(monkeypatch, True)
    prompts: list[str] = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        if reply is None:
            raise EOFError
        return reply

    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr(anchor, "scaffold_main", lambda *_a: pytest.fail("scaffolded"))
    anchor.main([])
    assert len(prompts) == 1
    assert str(tmp_path.resolve()) in prompts[0] and "[y/N]" in prompts[0]
    assert "anchor init" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("reply", ["y", "Y", "yes", " Yes "])
def test_bare_anchor_tty_yes_runs_init_flow(tmp_path, monkeypatch, reply):
    monkeypatch.chdir(tmp_path)
    _tty(monkeypatch, True)
    monkeypatch.setattr("builtins.input", lambda _p="": reply)
    calls: list = []
    monkeypatch.setattr(anchor, "scaffold_main", lambda argv=None: calls.append(argv))
    anchor.main([])
    assert calls == [[]]


def test_bare_anchor_nearest_marker_wins(tmp_path, monkeypatch, capsys):
    # Manifest-only subproject B inside a .plans/ project A reports B.
    (tmp_path / ".plans" / "features").mkdir(parents=True)
    _git_init(tmp_path)
    sub = tmp_path / "vendor" / "b"
    (sub / "src").mkdir(parents=True)
    (sub / anchor.MANIFEST_NAME).write_text("{}\n", encoding="utf-8")
    (sub / "src" / "b.py").write_text("", encoding="utf-8")
    monkeypatch.chdir(sub / "src")
    _tty(monkeypatch, False)
    anchor.main([])
    assert f"already set up for Anchor at {sub.resolve()} " in capsys.readouterr().out


@pytest.mark.parametrize("marker", ["manifest", "plans"])
def test_bare_anchor_ignores_stray_home_marker(tmp_path, monkeypatch, capsys, marker):
    home = tmp_path / "home"
    work = home / "code" / "newapp"
    work.mkdir(parents=True)
    if marker == "manifest":
        (home / anchor.MANIFEST_NAME).write_text("{}\n", encoding="utf-8")
    else:
        (home / ".plans" / "features").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(work)
    _tty(monkeypatch, False)
    with pytest.raises(SystemExit) as ei:
        anchor.main([])
    assert ei.value.code == 2
    assert "anchor init" in capsys.readouterr().err
    # ...but in $HOME itself the marker counts.
    monkeypatch.chdir(home)
    anchor.main([])
    assert f"already set up for Anchor at {home.resolve()}" in capsys.readouterr().out



# --- an empty folder under a project is a new project, not a subfolder ---------------


def _parent_project(root: Path, marker: str) -> None:
    if marker == "manifest":
        (root / anchor.MANIFEST_NAME).write_text("{}\n", encoding="utf-8")
    else:
        (root / ".plans" / "features").mkdir(parents=True)
        (root / ".plans" / "features" / "x.md").write_text("# Plan: x\n", encoding="utf-8")


@pytest.mark.parametrize("marker", ["manifest", "plans"])
@pytest.mark.parametrize("hidden", [False, True])
def test_bare_anchor_empty_folder_non_tty_names_parent_and_init(
    tmp_path, monkeypatch, capsys, marker, hidden,
):
    _parent_project(tmp_path, marker)
    new = tmp_path / "newproj"
    new.mkdir()
    if hidden:
        (new / ".envrc").write_text("", encoding="utf-8")  # dotfiles still count as empty
    monkeypatch.chdir(new)
    _tty(monkeypatch, False)
    monkeypatch.setattr("builtins.input", _no_input)
    with pytest.raises(SystemExit) as ei:
        anchor.main([])
    assert ei.value.code == 2
    captured = capsys.readouterr()
    assert f"inside the Anchor project at {tmp_path.resolve()}" in captured.out
    assert "already set up" not in captured.out
    assert "anchor init" in captured.err
    assert sorted(p.name for p in new.iterdir()) == ([".envrc"] if hidden else [])


def test_bare_anchor_inside_the_plans_tree_is_the_project(tmp_path, monkeypatch, capsys):
    _parent_project(tmp_path, "manifest")
    drafts = tmp_path / ".plans" / "drafts"
    drafts.mkdir(parents=True, exist_ok=True)
    monkeypatch.chdir(drafts)
    assert anchor._own_folder_below(drafts, tmp_path) is False
    _tty(monkeypatch, False)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main([])
    out = capsys.readouterr().out
    assert f"already set up for Anchor at {tmp_path.resolve()}" in out
    assert "inside the Anchor project" not in out


@pytest.mark.parametrize("reply", ["", "n"])
def test_bare_anchor_empty_folder_tty_offers_init(tmp_path, monkeypatch, capsys, reply):
    _parent_project(tmp_path, "manifest")
    new = tmp_path / "newproj"
    new.mkdir()
    monkeypatch.chdir(new)
    _tty(monkeypatch, True)
    prompts: list[str] = []
    monkeypatch.setattr("builtins.input", lambda p="": prompts.append(p) or reply)
    anchor.main([])
    out = capsys.readouterr().out
    assert f"inside the Anchor project at {tmp_path.resolve()}" in out
    assert prompts and f"{new.resolve()} isn't set up for Anchor" in prompts[0]
    assert "not initialized" in out
    assert list(new.iterdir()) == []


def test_bare_anchor_empty_folder_yes_scaffolds_the_folder(tmp_path, monkeypatch):
    _parent_project(tmp_path, "manifest")
    new = tmp_path / "newproj"
    new.mkdir()
    monkeypatch.chdir(new)
    _tty(monkeypatch, True)
    monkeypatch.setattr("builtins.input", lambda _p="": "y")
    calls: list[list[str]] = []
    monkeypatch.setattr(anchor, "scaffold_main", lambda argv: calls.append(argv))
    anchor.main([])
    assert calls == [[]]


@pytest.mark.parametrize("marker", ["manifest", "plans"])
def test_bare_anchor_non_git_folder_with_files_is_its_own_project(
    tmp_path, monkeypatch, capsys, marker,
):
    # Outside git nothing bounds a project, so a folder with its own files under a
    # parent project (~/work/<parent>/<project>) is offered init, not the parent.
    _parent_project(tmp_path, marker)
    sub = tmp_path / "device-arm"
    (sub / "src").mkdir(parents=True)
    (sub / "README.md").write_text("x\n", encoding="utf-8")
    monkeypatch.chdir(sub)
    _tty(monkeypatch, False)
    monkeypatch.setattr("builtins.input", _no_input)
    with pytest.raises(SystemExit) as ei:
        anchor.main([])
    assert ei.value.code == 2
    captured = capsys.readouterr()
    assert f"inside the Anchor project at {tmp_path.resolve()}" in captured.out
    assert "already set up" not in captured.out
    assert "anchor init" in captured.err
    assert sorted(p.name for p in sub.iterdir()) == ["README.md", "src"]


def test_bare_anchor_non_git_folder_verbs_still_find_the_parent(tmp_path, monkeypatch):
    _parent_project(tmp_path, "manifest")
    sub = tmp_path / "device-arm"
    sub.mkdir()
    (sub / "README.md").write_text("x\n", encoding="utf-8")
    assert anchor.anchor_project_root(sub) == tmp_path.resolve()


def test_bare_anchor_in_the_project_root_itself_is_unchanged(tmp_path, monkeypatch, capsys):
    (tmp_path / anchor.MANIFEST_NAME).write_text("{}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    _tty(monkeypatch, False)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main([])
    assert f"already set up for Anchor at {tmp_path.resolve()}" in capsys.readouterr().out


def test_flag_only_anchor_in_an_empty_folder_is_not_refused_as_a_verb(tmp_path, monkeypatch):
    _parent_project(tmp_path, "plans")
    new = tmp_path / "newproj"
    new.mkdir()
    monkeypatch.chdir(new)
    anchor._refuse_bare_scaffold_inside_plans_tree(["--yes"])  # returns: no SystemExit
    sub = tmp_path / "notes"
    sub.mkdir()
    (sub / "todo.txt").write_text("", encoding="utf-8")
    monkeypatch.chdir(sub)
    anchor._refuse_bare_scaffold_inside_plans_tree(["--yes"])  # files outside git: still no refusal
    _git_init(tmp_path)
    with pytest.raises(SystemExit) as ei:  # inside git it is a subfolder of the project
        anchor._refuse_bare_scaffold_inside_plans_tree(["--yes"])
    assert ei.value.code == 2

def _git_init(path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(path)], check=True)


@pytest.mark.parametrize("marker", ["manifest", "plans"])
def test_bare_anchor_stops_at_git_repo_root(tmp_path, monkeypatch, capsys, marker):
    # Anchor project folder (not a git repo) holding a separate, unset-up repo.
    if marker == "manifest":
        (tmp_path / anchor.MANIFEST_NAME).write_text("{}\n", encoding="utf-8")
    else:
        (tmp_path / ".plans" / "features").mkdir(parents=True)
    repo = tmp_path / "biz" / "device"
    (repo / "docs").mkdir(parents=True)
    _git_init(repo)
    _tty(monkeypatch, False)
    monkeypatch.setattr("builtins.input", _no_input)
    for cwd in (repo, repo / "docs"):
        monkeypatch.chdir(cwd)
        with pytest.raises(SystemExit) as ei:
            anchor.main([])
        assert ei.value.code == 2
        captured = capsys.readouterr()
        assert "already set up" not in captured.out
        assert "anchor init" in captured.err


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
         *args],
        check=True, capture_output=True,
    )


def _primary_repo(path: Path, *, tracked: list[str], untracked: list[str]) -> Path:
    """A git repo with ``tracked`` files committed and ``untracked`` files on disk."""
    path.mkdir(parents=True)
    _git_init(path)
    (path / "README.md").write_text("x\n", encoding="utf-8")
    for rel in [*tracked, *untracked]:
        f = path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("# Plan: x\n", encoding="utf-8")
    _git(path, "add", "README.md", *tracked)
    _git(path, "commit", "-q", "-m", "init")
    return path


def test_bare_anchor_worktree_with_skeleton_plans_binds_to_primary(
    tmp_path, monkeypatch, capsys,
):
    primary = _primary_repo(
        tmp_path / "app",
        tracked=[".plans/features/.gitkeep"],
        untracked=[".plans/features/p.local.md"],
    )
    wt = tmp_path / "wt-a"
    _git(primary, "worktree", "add", "-q", str(wt))
    assert (wt / ".plans" / "features").is_dir()
    monkeypatch.chdir(wt)
    _tty(monkeypatch, False)
    anchor.main([])
    assert f"already set up for Anchor at {primary.resolve()} " in capsys.readouterr().out


def test_bare_anchor_worktree_without_plans_binds_to_primary(
    tmp_path, monkeypatch, capsys,
):
    primary = _primary_repo(
        tmp_path / "app", tracked=[], untracked=[".plans/features/p.md"],
    )
    wt = tmp_path / "wt-b"
    _git(primary, "worktree", "add", "-q", str(wt))
    (wt / "src").mkdir()
    assert not (wt / ".plans").exists()
    monkeypatch.chdir(wt / "src")
    _tty(monkeypatch, False)
    anchor.main([])
    assert f"already set up for Anchor at {primary.resolve()} " in capsys.readouterr().out


def test_bare_anchor_nested_worktree_with_tracked_plan_reports_itself(
    tmp_path, monkeypatch, capsys,
):
    primary = _primary_repo(
        tmp_path / "app", tracked=[".plans/features/p.md"], untracked=[],
    )
    wt = primary / "var" / "worktrees" / "x"
    _git(primary, "worktree", "add", "-q", str(wt))
    monkeypatch.chdir(wt)
    _tty(monkeypatch, False)
    anchor.main([])
    assert f"already set up for Anchor at {wt.resolve()} " in capsys.readouterr().out


def test_bare_anchor_marker_inside_git_repo_still_found(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "app"
    (repo / ".plans" / "features").mkdir(parents=True)
    (repo / "src" / "deep").mkdir(parents=True)
    _git_init(repo)
    monkeypatch.chdir(repo / "src" / "deep")
    _tty(monkeypatch, False)
    anchor.main([])
    assert f"already set up for Anchor at {repo.resolve()} " in capsys.readouterr().out


def test_bare_anchor_empty_folder_inside_a_git_repo_is_a_subfolder(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "app"
    (repo / ".plans" / "features").mkdir(parents=True)
    (repo / "newdir").mkdir()
    _git_init(repo)
    monkeypatch.chdir(repo / "newdir")
    _tty(monkeypatch, False)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main([])
    assert f"already set up for Anchor at {repo.resolve()} " in capsys.readouterr().out


def test_bare_anchor_stdout_piped_never_prompts(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False, raising=False)
    monkeypatch.setattr("builtins.input", _no_input)
    with pytest.raises(SystemExit) as ei:
        anchor.main([])
    assert ei.value.code == 2
    assert list(tmp_path.iterdir()) == []


def test_bare_anchor_ctrl_c_at_prompt_exits_130(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _tty(monkeypatch, True)

    def interrupt(_p=""):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupt)
    monkeypatch.setattr(anchor, "scaffold_main", lambda *_a: pytest.fail("scaffolded"))
    with pytest.raises(SystemExit) as ei:
        anchor.main([])
    assert ei.value.code == 130
    assert "not initialized" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_flag_only_anchor_inside_plans_tree_still_refuses(tmp_path, monkeypatch, capsys):
    (tmp_path / ".plans" / "features").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as ei:
        anchor.main(["--platform", "claude"])
    assert ei.value.code == 2
    assert "already has .plans/" in capsys.readouterr().err


def test_init_is_not_an_ops_verb():
    import anchor_cli
    import anchor_ops

    assert "init" not in anchor_ops.VERBS
    assert not anchor_cli.is_verb_invocation(["init"])
    assert anchor_cli.is_verb_invocation(["--watch"])
    assert anchor_cli.rewrite_watch_argv(["--watch", "--once"]) == ["watch", "--once"]


def test_resolve_selection_returns_platform_files():
    pairs = anchor.resolve_selection(["claude"])
    assert pairs == anchor.PLATFORMS["claude"]["files"]


def test_resolve_selection_unknown_platform_raises():
    with pytest.raises(SystemExit):
        anchor.resolve_selection(["not-a-platform"])


def test_resolve_selection_local_without_submodel_raises():
    with pytest.raises(SystemExit):
        anchor.resolve_selection(["local"])


def test_resolve_selection_local_with_unknown_submodel_raises():
    with pytest.raises(SystemExit):
        anchor.resolve_selection(["local:not-a-model"])


def test_resolve_selection_local_with_valid_submodel():
    pairs = anchor.resolve_selection(["local:qwen3"])
    srcs = {src for src, _ in pairs}
    assert "platforms/local-models/README.md" in srcs
    assert anchor.LOCAL_MODEL_FILES["qwen3"] in srcs


def test_resolve_selection_aider_returns_brief_and_conf_example():
    pairs = anchor.resolve_selection(["aider"])
    assert pairs == anchor.PLATFORMS["aider"]["files"]
    dests = {dest for _, dest in pairs}
    assert "AIDER.md" in dests
    assert "platforms/aider/skills-index.md" in dests
    assert "platforms/aider/work-drone.md" in dests
    assert ".aider.conf.yml.example" in dests
    assert "platforms/aider/.aider.conf.swarm.yml.example" in dests
    assert "platforms/aider/.aider.model.settings.yml.example" in dests


def test_ensure_aider_local_gitignored_covers_machine_local_files(tmp_path):
    action = anchor.ensure_aider_local_gitignored(tmp_path)
    assert action == "created"
    lines = (tmp_path / ".gitignore").read_text().splitlines()
    # Machine-local config written per host by /local-models autowire, plus
    # Aider's own session artifacts — none of it belongs in a shared repo.
    assert "/.aider.conf.yml" in lines
    assert "/.aider.model.settings.yml" in lines
    assert ".aider.input.history" in lines
    # ...while the scaffolded example stays trackable.
    assert ".aider.conf.yml.example" not in lines


def test_ensure_aider_local_gitignored_is_idempotent(tmp_path):
    anchor.ensure_aider_local_gitignored(tmp_path)
    assert anchor.ensure_aider_local_gitignored(tmp_path) == "unchanged"


def test_upgrade_aider_gitignore_skips_non_aider_projects(tmp_path):
    anchor._upgrade_aider_gitignore(tmp_path, {"platforms": ["claude"]})
    assert not (tmp_path / ".gitignore").exists()


def test_upgrade_aider_gitignore_backfills_recorded_aider_project(tmp_path):
    (tmp_path / ".gitignore").write_text("var/\n")
    anchor._upgrade_aider_gitignore(tmp_path, {"platforms": ["aider"]})
    lines = (tmp_path / ".gitignore").read_text().splitlines()
    assert "var/" in lines
    assert "/.aider.conf.yml" in lines


def test_plan_copy_scaffolds_aider_brief_and_plans_tree(tmp_path):
    plan = anchor.plan_copy(tmp_path, ["aider"], want_fleet=False)
    dests = {str(dest.relative_to(tmp_path)) for _, dest in plan}
    srcs = {str(src.relative_to(anchor.REPO_ROOT)) for src, _ in plan}
    assert "AIDER.md" in dests
    assert "platforms/aider/skills-index.md" in dests
    assert "platforms/aider/work-drone.md" in dests
    assert ".aider.conf.yml.example" in dests
    assert "platforms/aider/.aider.conf.swarm.yml.example" in dests
    assert "platforms/aider/.aider.model.settings.yml.example" in dests
    assert "platforms/aider/AIDER.md" in srcs
    assert "platforms/aider/skills-index.md" in srcs
    assert "platforms/aider/work-drone.md" in srcs
    # Aider is a drone: it still needs the .plans/ tree, but no Claude/Grok
    # slash-command files (it has no slash-command runtime — see AIDER.md C2).
    assert ".plans/bugs/.gitkeep" in dests
    assert not any(d.startswith(".claude/") for d in dests)
    assert not any(d.startswith(".grok/") for d in dests)


def test_plan_copy_dedupes_same_destination(tmp_path):
    # claude + chat share the CORE_FILES; the same dest must not appear twice.
    plan = anchor.plan_copy(tmp_path, ["claude", "chat"], want_fleet=False)
    dests = [dest for _, dest in plan]
    assert len(dests) == len(set(dests))


@pytest.mark.parametrize(
    "gitignore", ["anchor/scaffold/plans/.gitignore", ".plans/.gitignore"]
)
def test_plans_gitignore_covers_plan_folder_var(git_repo, gitignore):
    # A root `/var/` rule does not reach plan folders, so .plans/ must carry its own.
    (git_repo / ".gitignore").write_text("/var/\n", encoding="utf-8")
    plan = git_repo / ".plans" / "features" / "demo"
    (plan / "var").mkdir(parents=True)
    (git_repo / ".plans" / ".gitignore").write_text(
        (anchor.REPO_ROOT / gitignore).read_text(encoding="utf-8"), encoding="utf-8"
    )
    (plan / "var" / "s1.patch").write_text("x\n", encoding="utf-8")
    (plan / "README.md").write_text("x\n", encoding="utf-8")
    untracked = subprocess.run(
        ["git", "-C", str(git_repo), "ls-files", "--others", "--exclude-standard"],
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert ".plans/features/demo/README.md" in untracked
    assert ".plans/features/demo/var/s1.patch" not in untracked


def test_plan_copy_includes_plans_tree_and_work_commands(tmp_path):
    plan = anchor.plan_copy(tmp_path, ["claude", "grok"], want_fleet=False)
    dests = {str(dest.relative_to(tmp_path)) for _, dest in plan}
    srcs = {str(src.relative_to(anchor.REPO_ROOT)) for src, _ in plan}
    assert ".plans/README.md" in dests
    assert ".plans/.gitignore" in dests
    assert ".plans/bugs/.gitkeep" in dests
    assert ".plans/features/.gitkeep" in dests
    assert ".plans/drafts/.gitkeep" in dests
    assert ".plans/completed/.gitkeep" in dests
    # Doctrine scaffolds into .anchor/ (source package stays anchor/)
    assert ".anchor/ANCHOR.md" in dests
    assert ".anchor/model-fitness.md" in dests
    assert ".anchor/system-prompts/mythos-core.md" in dests
    assert ".anchor/templates/plan.md" in dests
    assert "anchor/ANCHOR.md" in srcs
    assert "anchor/ANCHOR.md" not in dests
    assert ".claude/commands/work.md" in dests
    assert ".claude/commands/draft.md" in dests
    assert ".claude/commands/review.md" in dests
    assert ".claude/commands/audit.md" in dests
    assert ".claude/commands/deploy.md" in dests
    assert ".claude/commands/optimize.md" in dests
    assert ".claude/commands/install-anchor.md" in dests
    assert ".claude/commands/local-models.md" in dests
    assert ".claude/commands/anchor.md" in dests
    assert ".grok/skills/work/SKILL.md" in dests
    assert ".grok/skills/draft/SKILL.md" in dests
    assert ".grok/skills/review/SKILL.md" in dests
    assert ".grok/skills/audit/SKILL.md" in dests
    assert ".grok/skills/deploy/SKILL.md" in dests
    assert ".grok/skills/optimize/SKILL.md" in dests
    assert ".grok/skills/install-anchor/SKILL.md" in dests
    assert ".grok/skills/local-models/SKILL.md" in dests
    assert ".grok/skills/anchor/SKILL.md" in dests
    # Dual-use /local-models scaffolds from Anchor base (like work/draft)
    assert ".grok/skills/local-models/SKILL.md" in srcs
    assert ".claude/commands/local-models.md" in srcs
    # Scaffolded-only project /anchor still sourced from platforms/
    assert "platforms/grok-build/skills/anchor/SKILL.md" in srcs
    assert "platforms/claude-code/commands/anchor.md" in srcs


def test_plan_copy_scaffolds_commit_prep_for_both_platforms(tmp_path):
    # CLAUDE.md/GROK.md make /commit-prep a hard rule before any commit, and /work
    # calls it — so every scaffolded project must actually receive the command.
    plan = anchor.plan_copy(tmp_path, ["claude", "grok"], want_fleet=False)
    dests = {str(dest.relative_to(tmp_path)) for _, dest in plan}
    assert ".claude/commands/commit-prep.md" in dests
    assert ".grok/skills/commit-prep/SKILL.md" in dests


def test_plan_copy_scaffolds_tag_skill_for_both_platforms(tmp_path):
    # /tag (local annotated version tags) is part of the release-workflow trio
    # (/tag, /push, /release) and must reach every scaffolded project.
    plan = anchor.plan_copy(tmp_path, ["claude", "grok"], want_fleet=False)
    dests = {str(dest.relative_to(tmp_path)) for _, dest in plan}
    assert ".claude/commands/tag.md" in dests
    assert ".grok/skills/tag/SKILL.md" in dests


def test_plan_copy_scaffolds_push_skill_for_both_platforms(tmp_path):
    # /push (branch-only publish) is part of the release-workflow trio
    # (/tag, /push, /release) and must reach every scaffolded project.
    plan = anchor.plan_copy(tmp_path, ["claude", "grok"], want_fleet=False)
    dests = {str(dest.relative_to(tmp_path)) for _, dest in plan}
    assert ".claude/commands/push.md" in dests
    assert ".grok/skills/push/SKILL.md" in dests


def test_plan_copy_scaffolds_release_skill_for_both_platforms(tmp_path):
    # /release (branch intake, exclusion prompt, plan-diff review, merge/tag/push)
    # completes the release-workflow trio (/tag, /push, /release).
    plan = anchor.plan_copy(tmp_path, ["claude", "grok"], want_fleet=False)
    dests = {str(dest.relative_to(tmp_path)) for _, dest in plan}
    assert ".claude/commands/release.md" in dests
    assert ".grok/skills/release/SKILL.md" in dests


def test_plan_copy_never_scaffolds_config_for_either_platform(tmp_path):
    # /config sets the *operator's* Anchor defaults and runs ./config.sh from the
    # Anchor checkout — it has nothing to act on inside a scaffolded project, so it
    # is base-only for both platforms. Claude used to ship it; this locks that shut.
    plan = anchor.plan_copy(tmp_path, ["claude", "grok"], want_fleet=True)
    dests = {str(dest.relative_to(tmp_path)) for _, dest in plan}
    assert ".claude/commands/config.md" not in dests
    assert ".grok/skills/config/SKILL.md" not in dests


def test_source_relocation_resolves_legacy_local_models_paths(tmp_path):
    # Manifests recorded before dual-use promotion still point at platforms/…
    # --check must resolve via _SOURCE_RELOCATIONS, not report source_missing.
    dest_rel = ".grok/skills/local-models/SKILL.md"
    old_src = "platforms/grok-build/skills/local-models/SKILL.md"
    new_src = ".grok/skills/local-models/SKILL.md"
    assert old_src in anchor._SOURCE_RELOCATIONS
    assert anchor._SOURCE_RELOCATIONS[old_src] == new_src
    upstream = (anchor.REPO_ROOT / new_src).read_text(encoding="utf-8")
    dest = tmp_path / dest_rel
    dest.parent.mkdir(parents=True)
    dest.write_text(upstream, encoding="utf-8")
    manifest = {
        "platforms": ["grok"],
        "fleet": False,
        "files": {
            dest_rel: {
                "src": old_src,
                "hash": anchor._sha256_text(upstream),
            }
        },
    }
    statuses = anchor.classify_project(tmp_path, manifest)
    assert len(statuses) == 1
    st = statuses[0]
    assert st.state == "unchanged"
    assert st.src_rel == new_src
    assert st.upstream_text is not None


def test_plan_copy_includes_capacity_routing_doctrine(tmp_path):
    # Standing rules in both platform files reference .anchor/capacity-routing.md.
    plan = anchor.plan_copy(tmp_path, ["claude"], want_fleet=False)
    dests = {str(dest.relative_to(tmp_path)) for _, dest in plan}
    assert ".anchor/capacity-routing.md" in dests


def test_doctrine_dest_maps_anchor_prefix():
    assert anchor.doctrine_dest("anchor/ANCHOR.md") == ".anchor/ANCHOR.md"
    assert anchor.doctrine_dest("anchor/templates/plan.md") == ".anchor/templates/plan.md"


def test_fleet_dest_maps_under_dot_anchor():
    assert anchor.fleet_dest("scripts/work_once.py") == ".anchor/scripts/work_once.py"
    assert anchor.fleet_dest("mcp/model-fleet/server.py") == ".anchor/mcp/model-fleet/server.py"


def test_plan_copy_fleet_never_uses_project_root_scripts_mcp(tmp_path):
    plan = anchor.plan_copy(tmp_path, ["chat"], want_fleet=True)
    dests = {str(dest.relative_to(tmp_path)) for _, dest in plan}
    assert any(d.startswith(".anchor/scripts/") for d in dests)
    assert any(d.startswith(".anchor/mcp/") for d in dests)
    assert not any(d.startswith("scripts/") for d in dests)
    assert not any(d.startswith("mcp/") for d in dests)


def test_ensure_project_var_creates_dir_and_gitignore(tmp_path):
    info = anchor.ensure_project_var(tmp_path)
    assert (tmp_path / "var").is_dir()
    assert (tmp_path / "var" / "worktrees").is_dir()
    assert (tmp_path / "var" / ".gitkeep").is_file()
    gi = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert "var/" in gi
    assert info["gitignore"] == "created"
    # idempotent
    info2 = anchor.ensure_project_var(tmp_path)
    assert info2["gitignore"] == "unchanged"


def test_ensure_project_var_appends_existing_gitignore(tmp_path):
    (tmp_path / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
    info = anchor.ensure_project_var(tmp_path)
    assert info["gitignore"] == "updated"
    text = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert "node_modules/" in text
    assert "var/" in text
    # does not duplicate
    assert text.count("var/") == 1


def test_check_conflicts_flags_existing_destination(tmp_path):
    plan = anchor.plan_copy(tmp_path, ["chat"], want_fleet=False)
    existing_dest = plan[0][1]
    existing_dest.parent.mkdir(parents=True, exist_ok=True)
    existing_dest.write_text("already here")

    conflicts = anchor.check_conflicts(plan)

    assert existing_dest in conflicts


def test_resolve_project_dir_explicit_path(tmp_path):
    target = tmp_path / "app"
    target.mkdir()
    assert anchor.resolve_project_dir(str(target)) == target.resolve()


def test_resolve_project_dir_defaults_to_cwd(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert anchor.resolve_project_dir(None) == tmp_path.resolve()
    assert "current directory" in capsys.readouterr().out


def test_format_scaffold_findings_includes_recommendation(tmp_path):
    plan = anchor.plan_copy(tmp_path, ["chat"], want_fleet=False)
    conventions = anchor.plan_conventions(tmp_path, "php")
    text = anchor.format_scaffold_findings(
        tmp_path, ["chat"], False, "php", ["nim"], "claude:opus", plan, conventions,
    )
    assert "## Draft findings" in text
    assert "## Recommended action" in text
    assert "Framework:           php" in text
    assert "Platforms:           chat" in text
    assert "Fleet tooling:       no" in text
    assert "Preferred orchestrator: claude:opus" in text
    assert "Would write" in text
    assert ".anchor/conventions.md" in text or "conventions.md" in text
    assert "Overwrite conflicts: none" in text


def test_confirm_scaffold_write_yes_flag_skips_prompt(capsys):
    assert anchor.confirm_scaffold_write(yes=True) is True
    assert "--yes" in capsys.readouterr().out


def test_confirm_scaffold_write_accepts_y(monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "y")
    assert anchor.confirm_scaffold_write(yes=False) is True


def test_confirm_scaffold_write_rejects_default(monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "")
    assert anchor.confirm_scaffold_write(yes=False) is False


def test_confirm_scaffold_write_noninteractive_requires_yes(monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(SystemExit, match="--yes"):
        anchor.confirm_scaffold_write(yes=False)


def test_detect_framework_node(tmp_path):
    (tmp_path / "package.json").write_text("{}")
    assert anchor.detect_framework(tmp_path) == "node"


def test_detect_framework_php(tmp_path):
    (tmp_path / "composer.json").write_text("{}")
    assert anchor.detect_framework(tmp_path) == "php"


def test_detect_framework_php_over_node_when_both_present(tmp_path):
    """Drupal/Laravel roots often ship package.json for Playwright/assets."""
    (tmp_path / "package.json").write_text('{"name": "playwright"}')
    (tmp_path / "composer.json").write_text('{"name": "drupal/recommended-project"}')
    assert anchor.detect_framework(tmp_path) == "php"


def test_detect_framework_python_over_node_when_both_present(tmp_path):
    (tmp_path / "package.json").write_text("{}")
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    assert anchor.detect_framework(tmp_path) == "python"


def test_detect_framework_rust(tmp_path):
    (tmp_path / "Cargo.toml").write_text("[package]")
    assert anchor.detect_framework(tmp_path) == "rust"


def test_detect_framework_blank_dir_returns_none(tmp_path):
    assert anchor.detect_framework(tmp_path) is None


def test_detect_framework_unrecognized_files_returns_none(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    assert anchor.detect_framework(tmp_path) is None


def test_load_defaults_reads_saved_platforms_and_fleet(tmp_path, monkeypatch):
    defaults_file = tmp_path / "defaults"
    defaults_file.write_text("PLATFORMS=claude,local:qwen3\nFLEET=1\n")
    monkeypatch.setattr(anchor, "DEFAULTS_FILE", defaults_file)

    result = anchor.load_defaults()

    assert result == (["claude", "local:qwen3"], True)


def test_load_defaults_returns_none_when_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(anchor, "DEFAULTS_FILE", tmp_path / "defaults")
    assert anchor.load_defaults() is None


def test_load_saved_language_reads_value(tmp_path, monkeypatch):
    defaults_file = tmp_path / "defaults"
    defaults_file.write_text("PLATFORMS=chat\nFLEET=0\nLANGUAGE=Node\n")
    monkeypatch.setattr(anchor, "DEFAULTS_FILE", defaults_file)

    assert anchor.load_saved_language() == "node"


def test_load_model_priority_reads_ordered_list(tmp_path, monkeypatch):
    defaults_file = tmp_path / "defaults"
    defaults_file.write_text("PLATFORMS=chat\nMODEL_PRIORITY=nim, Grok, openai:gpt-5, claude:sonnet\n")
    monkeypatch.setattr(anchor, "DEFAULTS_FILE", defaults_file)

    assert anchor.load_model_priority() == ["nim", "grok", "openai:gpt-5", "claude:sonnet"]


def test_load_model_priority_empty_when_unset(tmp_path, monkeypatch):
    defaults_file = tmp_path / "defaults"
    defaults_file.write_text("PLATFORMS=chat\nFLEET=0\n")
    monkeypatch.setattr(anchor, "DEFAULTS_FILE", defaults_file)

    assert anchor.load_model_priority() == []


def test_resolve_framework_cli_override_wins(tmp_path):
    (tmp_path / "package.json").write_text("{}")
    assert anchor.resolve_framework(tmp_path, "Rust", None) == "rust"


def test_resolve_framework_detection_wins_over_saved_default(tmp_path):
    (tmp_path / "Cargo.toml").write_text("[package]")
    assert anchor.resolve_framework(tmp_path, None, "node") == "rust"


def test_resolve_framework_falls_back_to_saved_default_when_non_interactive(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert anchor.resolve_framework(tmp_path, None, "node") == "node"


def test_resolve_framework_returns_none_when_nothing_available(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert anchor.resolve_framework(tmp_path, None, None) is None


def test_build_manifest_records_commit_platforms_and_file_hashes(tmp_path):
    plan = anchor.plan_copy(tmp_path, ["chat"], want_fleet=False)
    conventions = anchor.plan_conventions(tmp_path, "node")

    manifest = anchor.build_manifest(tmp_path, plan, conventions, ["chat"], False, "node",
                                     ["nim", "claude:sonnet"], "claude:sonnet")

    assert manifest["platforms"] == ["chat"]
    assert manifest["fleet"] is False
    assert manifest["framework"] == "node"
    assert manifest["model_priority"] == ["nim", "claude:sonnet"]
    assert manifest["preferred_orchestrator"] == "claude:sonnet"
    assert "anchor_commit" in manifest and "generated_at" in manifest

    dest_rel = str(plan[0][1].relative_to(tmp_path))
    assert manifest["files"][dest_rel]["hash"] == anchor._sha256(plan[0][0])

    conv_dest_rel = str(conventions[0].relative_to(tmp_path))
    assert manifest["files"][conv_dest_rel]["src"] is None
    assert manifest["files"][conv_dest_rel]["hash"] == anchor._sha256_text(conventions[1])


def test_check_project_missing_manifest_raises(tmp_path):
    with pytest.raises(SystemExit):
        anchor.check_project(tmp_path)


def test_check_project_reports_all_four_states(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    project.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "unchanged.md").write_text("stable content")
    (repo / "upstream.md").write_text("new upstream content")
    monkeypatch.setattr(anchor, "REPO_ROOT", repo)

    (project / "unchanged.md").write_text("stable content")
    (project / "modified.md").write_text("hand-edited by the user")
    (project / "upstream.md").write_text("content as of scaffold time")
    # "missing.md" is intentionally never written to the project.

    manifest = {
        "anchor_commit": "abc123",
        "generated_at": "2026-01-01T00:00:00Z",
        "platforms": ["chat"],
        "fleet": False,
        "framework": None,
        "files": {
            "unchanged.md": {"src": "unchanged.md", "hash": anchor._sha256_text("stable content")},
            "modified.md": {"src": "unchanged.md", "hash": anchor._sha256_text("original content")},
            "upstream.md": {"src": "upstream.md", "hash": anchor._sha256_text("content as of scaffold time")},
            "missing.md": {"src": "unchanged.md", "hash": anchor._sha256_text("whatever")},
        },
    }
    (project / anchor.MANIFEST_NAME).write_text(json.dumps(manifest))

    anchor.check_project(project)
    out = capsys.readouterr().out

    assert "unchanged.md: unchanged" in out
    assert "modified.md: locally modified" in out
    assert "upstream.md: upstream updated" in out
    assert "missing.md: MISSING" in out


def test_classify_and_upgrade_yes_takes_upstream_not_local(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "core.md").write_text("NEW UPSTREAM")
    (repo / "other.md").write_text("OTHER")
    monkeypatch.setattr(anchor, "REPO_ROOT", repo)

    (project / "core.md").write_text("content as of scaffold time")
    (project / "local.md").write_text("user edits")
    # missing.md absent
    old_core = "content as of scaffold time"
    manifest = {
        "anchor_commit": "old",
        "generated_at": "2026-01-01T00:00:00Z",
        "platforms": ["chat"],
        "fleet": False,
        "framework": None,
        "files": {
            "core.md": {"src": "core.md", "hash": anchor._sha256_text(old_core)},
            "local.md": {"src": "other.md", "hash": anchor._sha256_text("original")},
            "missing.md": {"src": "core.md", "hash": anchor._sha256_text("x")},
        },
    }
    (project / anchor.MANIFEST_NAME).write_text(json.dumps(manifest))

    statuses = {s.dest_rel: s for s in anchor.classify_project(project, manifest)}
    assert statuses["core.md"].state == "upstream_updated"
    assert statuses["local.md"].state == "locally_modified"
    assert statuses["missing.md"].state == "missing"

    anchor.upgrade_project(project, yes=True, force=False, dry_run=False, add_new=False)
    assert (project / "core.md").read_text() == "NEW UPSTREAM"
    assert (project / "local.md").read_text() == "user edits"  # kept
    assert (project / "missing.md").read_text() == "NEW UPSTREAM"

    # force overwrites local
    (project / "local.md").write_text("user edits again")
    man = json.loads((project / anchor.MANIFEST_NAME).read_text())
    man["files"]["local.md"] = {"src": "other.md", "hash": anchor._sha256_text("not-matching")}
    (project / anchor.MANIFEST_NAME).write_text(json.dumps(man))
    anchor.upgrade_project(project, yes=True, force=True, dry_run=False, add_new=False)
    assert (project / "local.md").read_text() == "OTHER"


def test_layout_move_legacy_anchor_to_dot_anchor(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    repo = tmp_path / "repo"
    (repo / "anchor").mkdir(parents=True)
    (repo / "anchor" / "ANCHOR.md").write_text("DOCTRINE")
    monkeypatch.setattr(anchor, "REPO_ROOT", repo)

    (project / "anchor").mkdir()
    (project / "anchor" / "ANCHOR.md").write_text("DOCTRINE")
    content_hash = anchor._sha256_text("DOCTRINE")
    manifest = {
        "platforms": ["chat"],
        "fleet": False,
        "files": {
            "anchor/ANCHOR.md": {"src": "anchor/ANCHOR.md", "hash": content_hash},
        },
    }
    (project / anchor.MANIFEST_NAME).write_text(json.dumps(manifest))

    moves = anchor.detect_layout_moves(project, manifest)
    assert any(m.old_rel == "anchor/ANCHOR.md" and m.new_rel == ".anchor/ANCHOR.md" for m in moves)

    anchor.upgrade_project(project, yes=True, dry_run=False, add_new=False)
    assert (project / ".anchor" / "ANCHOR.md").is_file()
    assert not (project / "anchor" / "ANCHOR.md").exists()
    man = json.loads((project / anchor.MANIFEST_NAME).read_text())
    assert ".anchor/ANCHOR.md" in man["files"]
    assert "anchor/ANCHOR.md" not in man["files"]


def test_diff_project_prints_unified_diff(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    project.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "f.md").write_text("new\nline\n")
    monkeypatch.setattr(anchor, "REPO_ROOT", repo)
    (project / "f.md").write_text("old\n")
    manifest = {
        "platforms": ["chat"],
        "fleet": False,
        "files": {"f.md": {"src": "f.md", "hash": anchor._sha256_text("old\n")}},
    }
    (project / anchor.MANIFEST_NAME).write_text(json.dumps(manifest))
    anchor.diff_project(project)
    out = capsys.readouterr().out
    assert "upstream updated" in out
    assert "--- a/f.md" in out or "+++ b/f.md" in out


def test_plan_conventions_includes_model_routing_with_priority(tmp_path):
    result = anchor.plan_conventions(tmp_path, "node", ["nim", "grok", "claude:sonnet"], "claude:sonnet")

    assert result is not None
    _, content = result
    assert "SUGGEST-ESCALATE" in content
    assert "SUGGEST-DOWNGRADE" in content
    assert "SUGGEST-REROUTE" in content
    assert ".anchor/model-fitness.md" in content
    assert "1. `nim`" in content and "3. `claude:sonnet`" in content
    assert "**Preferred orchestrator:** `claude:sonnet`" in content
    assert "lesser / executor / local / small model" in content
    assert "Temporary coordinator" in content
    assert "TEMPORARY-COORDINATOR" in content


def test_plan_conventions_generated_from_priority_alone(tmp_path):
    result = anchor.plan_conventions(tmp_path, None, ["claude:sonnet"], "claude:sonnet")

    assert result is not None
    _, content = result
    assert "Model routing" in content
    assert "framework" not in content.split("## Preferred orchestrator")[0]


def test_plan_conventions_from_orchestrator_alone(tmp_path):
    result = anchor.plan_conventions(tmp_path, None, None, "claude:opus")
    assert result is not None
    assert "**Preferred orchestrator:** `claude:opus`" in result[1]


def test_plan_conventions_unset_orchestrator_still_describes_temp_role(tmp_path):
    result = anchor.plan_conventions(tmp_path, "python", ["mid"], None)
    assert result is not None
    content = result[1]
    assert "unset" in content.lower() or "_(unset" in content
    assert "Temporary coordinator" in content
    assert "frontier or near-frontier" in content


def test_plan_conventions_none_when_nothing_to_say(tmp_path):
    assert anchor.plan_conventions(tmp_path, None, None, None) is None


def test_resolve_orchestrator_prefers_explicit_then_saved_then_priority_tail():
    assert anchor.resolve_orchestrator("claude:opus", ["nim", "claude:fable"], "grok") == "claude:opus"
    assert anchor.resolve_orchestrator(None, ["nim", "claude:fable"], "grok") == "grok"
    assert anchor.resolve_orchestrator(None, ["nim", "claude:fable"], None) == "claude:fable"
    assert anchor.resolve_orchestrator(None, None, None) is None


def test_set_project_orchestrator_writes_conventions(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "ANCHOR-CONVENTIONS.md").write_text(
        "# Anchor conventions for this project\n\n## Model routing (fit check)\n\nnotes\n"
    )
    (project / ".anchor-manifest.json").write_text(
        json.dumps({
            "files": {"ANCHOR-CONVENTIONS.md": {"src": None, "hash": "x"}},
            "model_priority": [],
        })
    )
    anchor.set_project_orchestrator(project, "Claude:Opus")
    conv = project / ".anchor" / "conventions.md"
    assert conv.is_file()
    assert not (project / "ANCHOR-CONVENTIONS.md").exists()
    text = conv.read_text()
    assert "**Preferred orchestrator:** `claude:opus`" in text
    assert "SUGGEST-ESCALATE" in text or "lesser" in text
    # --set-orchestrator once wrote a truncated block that told lesser models to
    # escalate and never told them what they may still claim. Both halves ship.
    assert "do not under-claim" in text
    assert "may still execute well-scoped task specs" in text
    manifest = json.loads((project / ".anchor-manifest.json").read_text())
    assert manifest["preferred_orchestrator"] == "claude:opus"
    assert ".anchor/conventions.md" in manifest["files"]
    assert "ANCHOR-CONVENTIONS.md" not in manifest["files"]


def test_resolve_review_batch_precedence_flag_project_machine_builtin():
    # Built-in default is on (trial), and says where it came from.
    assert anchor.resolve_review_batch() == (True, "built-in default")
    # Machine default beats the built-in; project beats machine; flag beats both.
    assert anchor.resolve_review_batch(saved="off") == (False, "machine default")
    assert anchor.resolve_review_batch(project="on", saved="off") == (True, "project convention")
    assert anchor.resolve_review_batch("off", "on", "on") == (False, "flag")


def test_resolve_review_batch_ignores_unrecognised_values():
    # Junk falls through to the next source instead of being guessed at.
    assert anchor.resolve_review_batch("maybe", "sometimes", "off") == (False, "machine default")
    assert anchor.resolve_review_batch(None, "", "  ") == (True, "built-in default")
    assert anchor.resolve_review_batch("ON", None, "off") == (True, "flag")


def test_load_review_batch_from_defaults(tmp_path, monkeypatch):
    defaults_file = tmp_path / "defaults"
    monkeypatch.setattr(anchor, "DEFAULTS_FILE", defaults_file)
    assert anchor.load_review_batch() is None  # file missing
    defaults_file.write_text("PLATFORMS=chat\nREVIEW_BATCH=Off\n")
    assert anchor.load_review_batch() == "off"
    defaults_file.write_text("PLATFORMS=chat\nREVIEW_BATCH=banana\n")
    assert anchor.load_review_batch() is None


def test_parse_and_set_review_batch_in_conventions():
    base = "# Anchor conventions\n\n## Model routing (fit check)\n\nnotes\n"
    assert anchor.parse_review_batch_from_conventions(base) is None
    on = anchor.set_review_batch_in_conventions(base, "on")
    assert "**Review batch:** `on`" in on
    assert anchor.parse_review_batch_from_conventions(on) == "on"
    # Second write replaces the line in place rather than appending another.
    off = anchor.set_review_batch_in_conventions(on, "OFF")
    assert off.count("**Review batch:**") == 1
    assert anchor.parse_review_batch_from_conventions(off) == "off"
    assert "## Model routing (fit check)" in off  # rest of the file intact
    with pytest.raises(ValueError):
        anchor.set_review_batch_in_conventions(base, "maybe")


def test_set_project_review_batch_writes_conventions_and_manifest(tmp_path):
    project = tmp_path / "proj"
    (project / ".anchor").mkdir(parents=True)
    conv = project / ".anchor" / "conventions.md"
    conv.write_text("# Anchor conventions\n\n**Preferred orchestrator:** `claude:opus`\n")
    (project / ".anchor-manifest.json").write_text(
        json.dumps({"files": {".anchor/conventions.md": {"src": None, "hash": "stale"}}})
    )
    anchor.set_project_review_batch(project, "off")
    text = conv.read_text()
    assert "**Review batch:** `off`" in text
    assert "**Preferred orchestrator:** `claude:opus`" in text  # untouched
    manifest = json.loads((project / ".anchor-manifest.json").read_text())
    assert manifest["files"][".anchor/conventions.md"]["hash"] != "stale"


def test_set_project_review_batch_rejects_bad_value_and_missing_conventions(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    with pytest.raises(SystemExit):  # nothing scaffolded yet
        anchor.set_project_review_batch(project, "on")
    (project / ".anchor").mkdir()
    (project / ".anchor" / "conventions.md").write_text("# c\n")
    with pytest.raises(SystemExit):
        anchor.set_project_review_batch(project, "maybe")


def test_show_project_review_batch_reports_source(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(anchor, "DEFAULTS_FILE", tmp_path / "defaults")
    project = tmp_path / "proj"
    (project / ".anchor").mkdir(parents=True)
    conv = project / ".anchor" / "conventions.md"
    conv.write_text("# c\n")
    anchor.show_project_review_batch(project)
    assert capsys.readouterr().out.strip() == "review batch: on (source: built-in default)"
    (tmp_path / "defaults").write_text("REVIEW_BATCH=off\n")
    anchor.show_project_review_batch(project)
    assert capsys.readouterr().out.strip() == "review batch: off (source: machine default)"
    conv.write_text(anchor.set_review_batch_in_conventions("# c\n", "on"))
    anchor.show_project_review_batch(project)
    assert capsys.readouterr().out.strip() == "review batch: on (source: project convention)"


def test_plan_conventions_dest_is_dot_anchor(tmp_path):
    result = anchor.plan_conventions(tmp_path, "php", None, None)
    assert result is not None
    dest, content = result
    assert dest == tmp_path / ".anchor" / "conventions.md"
    assert "php" in content


def test_load_orchestrator_from_defaults(tmp_path, monkeypatch):
    defaults_file = tmp_path / "defaults"
    defaults_file.write_text("PLATFORMS=chat\nORCHESTRATOR=Claude:Fable\n")
    monkeypatch.setattr(anchor, "DEFAULTS_FILE", defaults_file)
    assert anchor.load_orchestrator() == "claude:fable"


def test_every_script_a_scaffolded_skill_names_is_shipped_to_consumers():
    """A skill that tells a consumer agent to run `scripts/x.py` must ship `x.py`.

    `FLEET_FILES` is a hand-maintained allowlist, so a new script referenced from a
    scaffolded skill reaches consumer projects only if someone remembers to add it.
    Nothing errors when they forget — the file simply never appears in the scaffolded
    tree and the skill fails at use time, in someone else's repo.
    """
    import re
    from pathlib import Path

    import anchor

    repo = Path(anchor.__file__).resolve().parent.parent
    shipped = {Path(f).name for f in anchor.FLEET_FILES}
    on_disk = {p.name for p in (repo / "scripts").glob("*.py")}

    # Scripts that deliberately live only in the Anchor checkout. A consumer runs
    # these *from* Anchor (via the `anchor` CLI), never from its own tree, so a skill
    # naming them is correct and shipping them would be wrong. Explicit so the
    # exception is reviewable rather than silent.
    anchor_only = {"anchor.py"}

    missing: dict[str, set[str]] = {}
    for skill_dir, pattern in ((".claude/commands", "*.md"), (".grok/skills", "*/SKILL.md")):
        for skill in (repo / skill_dir).glob(pattern):
            named = set(re.findall(r"scripts/([a-z_]+\.py)", skill.read_text(encoding="utf-8")))
            gap = {n for n in named if n in on_disk and n not in shipped
                   and n not in anchor_only}
            if gap:
                missing[skill.name] = gap

    assert not missing, (
        "scaffolded skills name scripts that FLEET_FILES does not ship to consumer "
        f"projects: {missing}"
    )


def _local_imports(path, local_modules):
    """Top-level names under scripts/ that `path` imports, including imports
    nested inside functions."""
    import ast

    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found & local_modules


def test_shipped_scripts_import_only_shipped_scripts():
    """A script shipped by `--fleet` must be able to import its sibling modules.

    The skill-reference test above only checks scripts that skills *name*; it does
    not follow imports between shipped scripts, so `orchestrate.py` shipped without
    the `fleet_metrics` module it imports at top level and failed on import in
    every consumer. Includes imports nested in functions.
    """
    from pathlib import Path

    import anchor

    scripts = Path(anchor.__file__).resolve().parent
    shipped = {Path(f).stem for f in anchor.FLEET_FILES
               if f.startswith("scripts/") and f.endswith(".py")}
    on_disk = {p.stem for p in scripts.glob("*.py")}

    # (importer, module) pairs that are deliberately not shipped, each with its reason.
    allowed = {
        # anchor.py is Anchor-only (see the skill-reference test). local_models_autowire
        # lazily imports it for ensure_var_gitignored/conventions_path on its --write
        # path only; detection (--detect/--help) works in a consumer. Reproduced in a
        # fresh --fleet scaffold: the write helpers raise ModuleNotFoundError there.
        # Fixing it means moving those helpers out of anchor.py into a shared module,
        # which is out of scope for this fix; the write path is driven from the
        # Anchor checkout (--anchor-root is the template source).
        ("local_models_autowire", "anchor"),
    }

    missing = {}
    for name in sorted(shipped):
        gap = {m for m in _local_imports(scripts / f"{name}.py", on_disk)
               if m not in shipped and m != name and (name, m) not in allowed}
        if gap:
            missing[name] = gap

    assert not missing, f"FLEET_FILES scripts import modules FLEET_FILES does not ship: {missing}"


# --- the plan-workflow verbs must not change the scaffolding invocation --------

ANCHOR_PY = Path(anchor.__file__).resolve()


@pytest.mark.parametrize(
    "argv",
    [
        ["proj"],
        ["proj", "--platform", "claude", "--dry-run"],
        ["./work", "--platform", "claude"],
        ["work/"],
        ["--list"],
        ["--check"],
        ["--upgrade", "--yes"],
        ["proj", "--set-orchestrator", "claude:opus"],
        ["./init", "--platform", "claude", "--dry-run"],
    ],
)
def test_non_verb_argv_goes_to_the_scaffolder_unchanged(monkeypatch, argv, tmp_path):
    monkeypatch.chdir(tmp_path)
    seen = []
    monkeypatch.setattr(anchor, "scaffold_main", lambda a: seen.append(a))
    anchor.main(argv)
    assert seen == [argv]


@pytest.mark.parametrize(
    "argv, forwarded",
    [
        (["init"], []),
        (["init", "proj", "--dry-run"], ["proj", "--dry-run"]),
        (["init", "--list"], ["--list"]),
        (["init", "--platform", "claude", "--yes"], ["--platform", "claude", "--yes"]),
    ],
)
def test_init_strips_selector_then_scaffolds(monkeypatch, argv, forwarded, tmp_path):
    monkeypatch.chdir(tmp_path)
    seen = []
    monkeypatch.setattr(anchor, "scaffold_main", lambda a: seen.append(a))
    anchor.main(argv)
    assert seen == [forwarded]


def test_init_inside_plans_tree_does_not_take_the_refuse_path(monkeypatch, tmp_path):
    (tmp_path / ".plans" / "features").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    seen = []
    monkeypatch.setattr(anchor, "scaffold_main", lambda a: seen.append(a))
    anchor.main(["init", "--list"])
    assert seen == [["--list"]]


@pytest.mark.parametrize("verb", ["plans", "work", "review", "draft"])
def test_verb_argv_goes_to_the_workflow_cli(monkeypatch, verb):
    import anchor_cli

    monkeypatch.setattr(anchor, "scaffold_main", lambda a: pytest.fail("scaffolded"))
    monkeypatch.setattr(anchor_cli, "main", lambda a: 7)
    with pytest.raises(SystemExit) as exc:
        anchor.main([verb, "--list"])
    assert exc.value.code == 7


def _run_anchor(tmp_path, *args):
    env = {"PATH": "/usr/bin:/bin", "ANCHOR_CONFIG_DIR": str(tmp_path / "cfg"), "HOME": str(tmp_path)}
    return subprocess.run(
        [sys.executable, str(ANCHOR_PY), *args],
        cwd=tmp_path, env=env, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=60,
    )


def test_scaffold_dry_run_still_works_end_to_end(tmp_path):
    (tmp_path / "proj").mkdir()
    p = _run_anchor(tmp_path, "proj", "--platform", "claude", "--dry-run")
    assert p.returncode == 0, p.stderr
    assert "(dry run — nothing written)" in p.stdout
    assert not (tmp_path / "proj" / ".anchor-manifest.json").exists()


def test_init_path_matches_historical_path_dry_run(tmp_path):
    (tmp_path / "proj").mkdir()
    via_init = _run_anchor(tmp_path, "init", "proj", "--platform", "claude", "--dry-run")
    via_path = _run_anchor(tmp_path, "proj", "--platform", "claude", "--dry-run")
    assert via_init.returncode == 0, via_init.stderr
    assert via_path.returncode == 0, via_path.stderr
    assert via_init.stdout == via_path.stdout


def test_init_cwd_dry_run(tmp_path):
    p = _run_anchor(tmp_path, "init", "--platform", "claude", "--dry-run")
    assert p.returncode == 0, p.stderr
    assert "(dry run — nothing written)" in p.stdout
    assert not (tmp_path / ".anchor-manifest.json").exists()


def test_dir_named_init_is_scaffolded_via_dot_slash(tmp_path):
    (tmp_path / "init").mkdir()
    p = _run_anchor(tmp_path, "./init", "--platform", "claude", "--dry-run")
    assert p.returncode == 0, p.stderr
    assert "(dry run — nothing written)" in p.stdout


def test_dir_named_like_a_verb_is_scaffolded_via_dot_slash(tmp_path):
    (tmp_path / "work").mkdir()
    p = _run_anchor(tmp_path, "./work", "--platform", "claude", "--dry-run")
    assert p.returncode == 0, p.stderr
    assert "(dry run — nothing written)" in p.stdout


def test_scaffold_ships_plan_store_with_fleet_tooling():
    assert "scripts/plan_store.py" in anchor.FLEET_FILES
    assert "scripts/anchor_ops.py" in anchor.FLEET_FILES


def test_bin_anchor_works_through_a_symlink(tmp_path):
    """/install-anchor puts a symlink to bin/anchor on PATH; it must find scripts/."""
    link = tmp_path / "bin" / "anchor"
    link.parent.mkdir()
    link.symlink_to(ANCHOR_PY.parent.parent / "bin" / "anchor")
    chained = tmp_path / "bin" / "anchor-again"
    chained.symlink_to("anchor")  # relative link to a link
    for exe in (link, chained):
        p = subprocess.run([str(exe), "--list"], capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, p.stderr
        assert "claude" in p.stdout


# ---- per-effort model priority ---------------------------------------------

CONFIG_SH = Path(__file__).resolve().parent.parent / "config.sh"


def _config(tmp_path, *args):
    env = {"PATH": "/usr/bin:/bin", "ANCHOR_CONFIG_DIR": str(tmp_path / "cfg"), "HOME": str(tmp_path)}
    return subprocess.run(
        ["bash", str(CONFIG_SH), *args], env=env, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=60,
    )


def _saved(tmp_path):
    text = (tmp_path / "cfg" / "defaults").read_text()
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def test_config_effort_priority_saves_and_shows_without_a_platform(tmp_path):
    p = _config(tmp_path, "--model-priority-high", " Gemini:gemini-4-neon , nim",
                "--model-priority-low=nim")
    assert p.returncode == 0, p.stderr
    assert _saved(tmp_path) == {
        "MODEL_PRIORITY_LOW": "nim",
        "MODEL_PRIORITY_HIGH": "gemini:gemini-4-neon,nim",
    }
    shown = _config(tmp_path, "--show").stdout
    assert "high: gemini:gemini-4-neon,nim" in shown
    assert "medium: (no own list; flat list: none saved)" in shown


def test_config_effort_priority_keeps_other_settings_and_survives_a_full_rewrite(tmp_path):
    assert _config(tmp_path, "--platform", "chat", "--model-priority", "nim,grok").returncode == 0
    assert _config(tmp_path, "--model-priority-medium", "local:qwen3").returncode == 0
    saved = _saved(tmp_path)
    assert saved["PLATFORMS"] == "chat" and saved["MODEL_PRIORITY"] == "nim,grok"
    assert saved["MODEL_PRIORITY_MEDIUM"] == "local:qwen3"
    assert "low: (no own list; flat list: nim,grok)" in _config(tmp_path, "--show").stdout

    assert _config(tmp_path, "--platform", "claude").returncode == 0
    assert _saved(tmp_path)["MODEL_PRIORITY_MEDIUM"] == "local:qwen3"

    assert _config(tmp_path, "--model-priority-medium", "").returncode == 0
    assert "MODEL_PRIORITY_MEDIUM" not in _saved(tmp_path)


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--model-priority-low", "nim,bogus"], "Valid providers:"),
        (["--platform", "chat", "--model-priority-low", "bogus"], "Valid providers:"),
        (["--model-priority-huge", "nim"], "Valid: low medium high xhigh"),
        (["--model-priority-low"], "needs a value"),
    ],
)
def test_config_effort_priority_rejects_bad_input_without_writing(tmp_path, args, message):
    p = _config(tmp_path, *args)
    assert p.returncode == 1
    assert message in p.stderr
    assert not (tmp_path / "cfg" / "defaults").exists()


def test_load_model_priority_by_effort_falls_back_to_flat(tmp_path, monkeypatch):
    defaults_file = tmp_path / "defaults"
    defaults_file.write_text(
        "MODEL_PRIORITY=nim,grok\nMODEL_PRIORITY_LOW=local\nMODEL_PRIORITY_HIGH=claude:opus\n"
    )
    monkeypatch.setattr(anchor, "DEFAULTS_FILE", defaults_file)

    assert anchor.load_model_priority("high") == ["claude:opus"]
    assert anchor.load_model_priority("max") == ["nim", "grok"]  # xhigh: no own list
    assert anchor.load_model_priority("none") == ["local"]
    assert anchor.load_model_priority("medium") == ["nim", "grok"]
    assert anchor.load_model_priority("sideways") == ["nim", "grok"]
    assert anchor.load_model_priority() == ["nim", "grok"]
    assert anchor.load_effort_priorities() == {"low": ["local"], "high": ["claude:opus"]}


def test_show_model_priority_cli(tmp_path):
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "defaults").write_text("MODEL_PRIORITY=nim\nMODEL_PRIORITY_HIGH=grok\n")

    assert _run_anchor(tmp_path, "--show-model-priority", "--effort", "high").stdout == "high: grok\n"
    medium = _run_anchor(tmp_path, "--show-model-priority", "--effort", "medium")
    assert medium.stdout == "medium: nim (flat list)\n"
    everything = _run_anchor(tmp_path, "--show-model-priority").stdout
    assert "flat: nim" in everything and "xhigh: nim (flat list)" in everything
    bad = _run_anchor(tmp_path, "--show-model-priority", "--effort", "huge")
    assert bad.returncode != 0 and "Valid:" in bad.stderr
    assert _run_anchor(tmp_path, "--effort", "high").returncode == 2


def test_scaffold_records_effort_priorities_without_drift(tmp_path, capsys):
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "defaults").write_text("MODEL_PRIORITY_HIGH=claude:opus,nim\n")
    project = tmp_path / "proj"
    project.mkdir()

    p = _run_anchor(tmp_path, "proj", "--platform", "claude", "--yes")
    assert p.returncode == 0, p.stderr
    assert "high effort:" in p.stdout
    manifest = json.loads((project / anchor.MANIFEST_NAME).read_text())
    assert manifest["model_priority_by_effort"] == {"high": ["claude:opus", "nim"]}
    text = anchor.conventions_path(project).read_text()
    assert "- **high:** `claude:opus`, `nim`" in text

    statuses = {s.dest_rel: s.state for s in anchor.classify_project(project, manifest)}
    assert statuses[".anchor/conventions.md"] == "unchanged"


def test_manifest_without_effort_priorities_regenerates_the_same_conventions(tmp_path):
    old = anchor.plan_conventions(tmp_path, "python", ["nim"], "nim")
    new = anchor.plan_conventions(tmp_path, "python", ["nim"], "nim", {})
    assert old == new
    assert "effort level" not in old[1]


@pytest.mark.parametrize(
    "bad",
    ["bogus'", "nim,local:bob's-model", 'claude:o"pus,nim', "-n", "\nnim", "nim,\ngrok",
     "nim\\", ",", "   "],
)
def test_config_effort_priority_never_drops_a_token_silently(tmp_path, bad):
    assert _config(tmp_path, "--model-priority-high", "local:qwen3,nim").returncode == 0
    p = _config(tmp_path, "--model-priority-high", bad)
    assert p.returncode == 1, p.stdout
    assert _saved(tmp_path)["MODEL_PRIORITY_HIGH"] == "local:qwen3,nim"


def test_config_effort_priority_writes_through_a_symlink(tmp_path):
    real = tmp_path / "dotfiles-defaults"
    real.write_text("PLATFORMS=chat\n")
    real.chmod(0o644)
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "defaults").symlink_to(real)
    assert _config(tmp_path, "--model-priority-high", "nim").returncode == 0
    assert (tmp_path / "cfg" / "defaults").is_symlink()
    assert real.read_text() == "PLATFORMS=chat\nMODEL_PRIORITY_HIGH=nim\n"
    assert real.stat().st_mode & 0o777 == 0o644


def test_config_script_avoids_bash_4_only_syntax():
    text = CONFIG_SH.read_text()
    assert not re.search(r"declare -A|mapfile|readarray|\$\{\w+(\^\^|,,)", text)


def test_config_effort_priority_keeps_lines_that_are_not_utf8(tmp_path):
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "defaults").write_bytes(b"LANGUAGE=caf\xe9\n")
    assert _config(tmp_path, "--model-priority-high", "nim").returncode == 0
    saved = (tmp_path / "cfg" / "defaults").read_bytes()
    assert saved == b"LANGUAGE=caf\xe9\nMODEL_PRIORITY_HIGH=nim\n"


# --- no directory without confirmation; help, version, verb typos --------------


def _scaffold_env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _tty(monkeypatch, False)
    monkeypatch.setattr("builtins.input", _no_input)


@pytest.mark.parametrize("extra", [[], ["--dry-run"]])
def test_unconfirmed_scaffold_creates_no_directory(tmp_path, monkeypatch, capsys, extra):
    _scaffold_env(tmp_path, monkeypatch)
    try:
        anchor.main(["./newdir", "--platform", "claude", "--framework", "node", *extra])
    except SystemExit:
        pass
    assert not (tmp_path / "newdir").exists()
    if extra:
        assert "would create" in capsys.readouterr().out


def test_confirmed_scaffold_still_creates_the_directory(tmp_path, monkeypatch):
    _scaffold_env(tmp_path, monkeypatch)
    anchor.main(["./newdir", "--platform", "claude", "--framework", "node", "--yes"])
    assert (tmp_path / "newdir" / anchor.MANIFEST_NAME).is_file()


@pytest.mark.parametrize("word", ["help", "-h", "--help"])
def test_help_prints_usage_and_creates_nothing(tmp_path, monkeypatch, capsys, word):
    _scaffold_env(tmp_path, monkeypatch)
    anchor.main([word])
    out = capsys.readouterr().out
    assert "usage: anchor" in out and "anchor <project-dir>" in out
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("word", ["--version", "version"])
def test_version_prints_the_checkout_version(tmp_path, monkeypatch, capsys, word):
    _scaffold_env(tmp_path, monkeypatch)
    anchor.main([word])
    out = capsys.readouterr().out.strip()
    assert re.fullmatch(r"anchor \d+\.\d+\.\d+\S*", out), out
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("word,verb", [("plan", "plans"), ("reveiw", "review"),
                                       ("wrok", "work")])
def test_a_verb_typo_is_not_scaffolded(tmp_path, monkeypatch, capsys, word, verb):
    _scaffold_env(tmp_path, monkeypatch)
    with pytest.raises(SystemExit) as exc:
        anchor.main([word])
    assert exc.value.code == 2
    assert f"did you mean `anchor {verb}`" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_a_typo_like_path_with_a_slash_still_scaffolds(tmp_path, monkeypatch):
    _scaffold_env(tmp_path, monkeypatch)
    anchor.main(["./plan", "--platform", "claude", "--framework", "node", "--yes"])
    assert (tmp_path / "plan" / anchor.MANIFEST_NAME).is_file()


# --- an already-initialized project is offered the safe upgrade -----------------


def _drifted_project(tmp_path, monkeypatch, *, upstream="NEW UPSTREAM", local=None):
    """A manifest-tracked project whose ``core.md`` was scaffolded as "OLD"."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "core.md").write_text(upstream)
    monkeypatch.setattr(anchor, "REPO_ROOT", repo)
    project = tmp_path / "project"
    project.mkdir()
    (project / "core.md").write_text(local if local is not None else "OLD")
    manifest = {"platforms": [], "fleet": False,
                "files": {"core.md": {"src": "core.md", "hash": anchor._sha256_text("OLD")}}}
    (project / anchor.MANIFEST_NAME).write_text(json.dumps(manifest))
    monkeypatch.chdir(project)
    return project


def test_scaffold_drift_counts_what_a_safe_upgrade_would_do(tmp_path, monkeypatch):
    project = _drifted_project(tmp_path, monkeypatch)
    drift = anchor.scaffold_drift(project)
    assert drift == {"update": 1, "new": 0, "moves": 0, "kept_local": 0}
    assert anchor.drift_pending(drift)
    assert "1 file(s) to update" in anchor.format_drift_summary(drift)


def test_scaffold_drift_is_quiet_when_current_or_only_locally_edited(tmp_path, monkeypatch):
    current = _drifted_project(tmp_path, monkeypatch, upstream="OLD")
    assert not anchor.drift_pending(anchor.scaffold_drift(current))
    (current / "core.md").write_text("mine")
    drift = anchor.scaffold_drift(current)
    assert drift["kept_local"] == 1 and not anchor.drift_pending(drift)


def test_scaffold_drift_is_none_without_a_readable_manifest(tmp_path):
    assert anchor.scaffold_drift(tmp_path) is None
    (tmp_path / anchor.MANIFEST_NAME).write_text("not json")
    assert anchor.scaffold_drift(tmp_path) is None


@pytest.mark.parametrize("reply", ["y", "yes", " Yes "])
def test_bare_anchor_tty_yes_updates_a_drifted_project(tmp_path, monkeypatch, capsys, reply):
    project = _drifted_project(tmp_path, monkeypatch)
    _tty(monkeypatch, True)
    prompts: list[str] = []
    monkeypatch.setattr("builtins.input", lambda p="": prompts.append(p) or reply)
    anchor.main([])
    assert len(prompts) == 1 and "[y/N]" in prompts[0]
    assert (project / "core.md").read_text() == "NEW UPSTREAM"
    out = capsys.readouterr().out
    assert "already set up for Anchor" in out and "1 file(s) to update" in out


@pytest.mark.parametrize("reply", ["", "n", "maybe", None])
def test_bare_anchor_tty_declined_update_writes_nothing(tmp_path, monkeypatch, capsys, reply):
    project = _drifted_project(tmp_path, monkeypatch)
    _tty(monkeypatch, True)

    def fake_input(_p=""):
        if reply is None:
            raise EOFError
        return reply

    monkeypatch.setattr("builtins.input", fake_input)
    anchor.main([])
    assert (project / "core.md").read_text() == "OLD"
    assert "not updated; run `anchor --upgrade` when ready." in capsys.readouterr().out


def test_bare_anchor_ctrl_c_at_update_prompt_exits_130(tmp_path, monkeypatch):
    project = _drifted_project(tmp_path, monkeypatch)
    _tty(monkeypatch, True)

    def interrupt(_p=""):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupt)
    with pytest.raises(SystemExit) as ei:
        anchor.main([])
    assert ei.value.code == 130
    assert (project / "core.md").read_text() == "OLD"


def test_bare_anchor_non_tty_names_the_upgrade_and_writes_nothing(tmp_path, monkeypatch, capsys):
    project = _drifted_project(tmp_path, monkeypatch)
    _git_init(project)
    sub = project / "src"
    sub.mkdir()
    (sub / "app.py").write_text("", encoding="utf-8")
    monkeypatch.chdir(sub)
    _tty(monkeypatch, False)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main([])
    out = capsys.readouterr().out
    assert f"run `anchor init {project.resolve()} --upgrade` to update" in out
    assert (project / "core.md").read_text() == "OLD"


def test_bare_anchor_current_scaffold_keeps_the_one_line(tmp_path, monkeypatch, capsys):
    _drifted_project(tmp_path, monkeypatch, upstream="OLD")
    _tty(monkeypatch, True)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main([])
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and "already set up for Anchor" in out


def test_init_on_a_drifted_project_tty_yes_updates_it(tmp_path, monkeypatch):
    project = _drifted_project(tmp_path, monkeypatch)
    _tty(monkeypatch, True)
    monkeypatch.setattr("builtins.input", lambda _p="": "y")
    anchor.main(["init"])
    assert (project / "core.md").read_text() == "NEW UPSTREAM"


def test_init_on_a_drifted_project_tty_no_refuses(tmp_path, monkeypatch):
    project = _drifted_project(tmp_path, monkeypatch)
    _tty(monkeypatch, True)
    monkeypatch.setattr("builtins.input", lambda _p="": "n")
    with pytest.raises(SystemExit) as ei:
        anchor.main(["init"])
    assert ei.value.code == 1
    assert (project / "core.md").read_text() == "OLD"


@pytest.mark.parametrize("tty,extra", [(False, []), (True, ["--yes"]), (True, ["--dry-run"])])
def test_init_on_a_drifted_project_never_prompts_without_consent(
    tmp_path, monkeypatch, capsys, tty, extra,
):
    project = _drifted_project(tmp_path, monkeypatch)
    assert anchor.drift_pending(anchor.scaffold_drift(project))
    _tty(monkeypatch, tty)
    monkeypatch.setattr("builtins.input", _no_input)
    with pytest.raises(SystemExit) as ei:
        anchor.main(["init", "--platform", "claude", "--framework", "node", *extra])
    assert ei.value.code not in (0, None)
    assert (project / "core.md").read_text() == "OLD"
    assert "current scaffold now?" not in capsys.readouterr().out


_UNREADABLE_MANIFESTS = [
    {"platforms": ["nope"], "files": {}},
    {"files": {"a": "x"}},
]


@pytest.mark.parametrize("manifest", _UNREADABLE_MANIFESTS)
def test_scaffold_drift_is_none_for_a_manifest_it_cannot_classify(tmp_path, manifest):
    (tmp_path / anchor.MANIFEST_NAME).write_text(json.dumps(manifest))
    assert anchor.scaffold_drift(tmp_path) is None


@pytest.mark.parametrize("tty", [True, False])
@pytest.mark.parametrize("manifest", _UNREADABLE_MANIFESTS)
def test_bare_anchor_keeps_the_one_line_for_an_unreadable_manifest(
    tmp_path, monkeypatch, capsys, manifest, tty,
):
    (tmp_path / anchor.MANIFEST_NAME).write_text(json.dumps(manifest))
    monkeypatch.chdir(tmp_path)
    _tty(monkeypatch, tty)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main([])
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and "already set up for Anchor" in out


@pytest.mark.parametrize("manifest", _UNREADABLE_MANIFESTS)
def test_init_with_an_unreadable_manifest_refuses_without_an_offer(
    tmp_path, monkeypatch, capsys, manifest,
):
    (tmp_path / anchor.MANIFEST_NAME).write_text(json.dumps(manifest))
    monkeypatch.chdir(tmp_path)
    _tty(monkeypatch, True)
    monkeypatch.setattr("builtins.input", _no_input)
    with pytest.raises(SystemExit) as ei:
        anchor.main(["init", "--platform", "claude", "--framework", "node"])
    assert ei.value.code == 1
    assert "Refusing to overwrite" in capsys.readouterr().err


def _git_init(path):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)


def test_inside_current_repo(tmp_path):
    repo = tmp_path / "repo"
    _git_init(repo)
    (repo / "sub").mkdir()
    assert anchor._inside_current_repo(repo / "sub", repo)
    assert anchor._inside_current_repo(repo, repo / "sub")
    assert not anchor._inside_current_repo(repo, tmp_path / "elsewhere")
    assert anchor._inside_current_repo(tmp_path / "no-git", tmp_path / "x")


def test_bare_anchor_only_names_the_upgrade_for_a_project_outside_this_checkout(
    tmp_path, monkeypatch, capsys,
):
    project = _drifted_project(tmp_path, monkeypatch)
    here = tmp_path / "worktree"
    _git_init(here)
    monkeypatch.chdir(here)
    monkeypatch.setattr(anchor, "anchor_project_root", lambda _start: project)
    _tty(monkeypatch, True)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main([])
    out = capsys.readouterr().out
    assert "1 file(s) to update" in out
    assert f"run `anchor init {project.resolve()} --upgrade` to update" in out
    assert (project / "core.md").read_text() == "OLD"


def test_upgrade_hint_quotes_a_path_with_spaces(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert anchor.upgrade_hint(tmp_path / "my project") == (
        f"anchor init '{tmp_path / 'my project'}' --upgrade"
    )

# --- --upgrade can add platforms and fleet tooling -------------------------------


def _inputs(monkeypatch, *replies):
    """Feed ``replies`` to input(); record prompts; fail on an extra prompt."""
    prompts: list[str] = []
    queue = list(replies)

    def fake(prompt=""):
        prompts.append(prompt)
        if not queue:
            raise AssertionError(f"unexpected prompt: {prompt!r}")
        reply = queue.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply

    monkeypatch.setattr("builtins.input", fake)
    return prompts


def _grok_project(tmp_path, monkeypatch):
    _scaffold_env(tmp_path, monkeypatch)
    anchor.main(["./p", "--platform", "grok", "--framework", "node", "--yes"])
    project = (tmp_path / "p").resolve()
    monkeypatch.chdir(project)
    return project


def _manifest(project):
    return json.loads((project / anchor.MANIFEST_NAME).read_text())


def test_offered_platforms_leaves_out_present_ones():
    assert anchor.offered_platforms() == list(anchor.PLATFORMS)
    assert "grok" not in anchor.offered_platforms(["grok"])
    assert "local" in anchor.offered_platforms(["local:qwen3"])
    every_model = [f"local:{m}" for m in anchor.LOCAL_MODEL_FILES]
    assert "local" not in anchor.offered_platforms(every_model)


def test_survey_prompts_are_unchanged(monkeypatch, capsys):
    order = list(anchor.PLATFORMS)
    prompts = _inputs(monkeypatch, "1,3", "n")
    keys, fleet = anchor.survey()
    assert keys == [order[0], order[2]] and fleet is False
    out = capsys.readouterr().out
    assert "Which platform(s) should this project be optimized for?" in out
    assert f"  1. {anchor.PLATFORMS[order[0]]['label']}" in out
    assert prompts[0] == "\nEnter numbers, comma-separated (e.g. 1,3): "


def test_pick_platforms_offers_only_missing_local_models(monkeypatch, capsys):
    offered = anchor.offered_platforms(["local:qwen3"])
    n = str(offered.index("local") + 1)
    _inputs(monkeypatch, n, "gemma3")
    assert anchor.pick_platforms(["local:qwen3"]) == ["local:gemma3"]
    assert "qwen3" not in capsys.readouterr().out.split("Which local model(s)?")[1]
    _inputs(monkeypatch, n, "qwen3")
    with pytest.raises(SystemExit, match="Unknown local model 'qwen3'"):
        anchor.pick_platforms(["local:qwen3"])


def test_pick_platforms_empty_reply_is_none_only_when_allowed(monkeypatch):
    _inputs(monkeypatch, "")
    assert anchor.pick_platforms(["grok"], allow_none=True) == []
    _inputs(monkeypatch, "")
    with pytest.raises(SystemExit, match="No selection made"):
        anchor.pick_platforms()


def test_upgrade_adds_a_platform_and_records_it(tmp_path, monkeypatch, capsys):
    project = _grok_project(tmp_path, monkeypatch)
    anchor.upgrade_project(project, yes=True, add_platforms=["claude"])
    assert (project / "CLAUDE.md").is_file()
    assert (project / ".claude" / "commands" / "review.md").is_file()
    m = _manifest(project)
    assert m["platforms"] == ["grok", "claude"]
    assert ".claude/commands/review.md" in m["files"]
    assert "ADD     platform claude" in capsys.readouterr().out


def test_upgrade_add_platform_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    project = _grok_project(tmp_path, monkeypatch)
    before = (project / anchor.MANIFEST_NAME).read_text()
    anchor.upgrade_project(project, dry_run=True, add_platforms=["claude"])
    assert (project / anchor.MANIFEST_NAME).read_text() == before
    assert not (project / ".claude").exists()
    assert "ADD   .claude/commands/work.md" in capsys.readouterr().out


def test_upgrade_add_platform_declined_writes_nothing(tmp_path, monkeypatch):
    project = _grok_project(tmp_path, monkeypatch)
    before = (project / anchor.MANIFEST_NAME).read_text()
    _tty(monkeypatch, True)
    prompts = _inputs(monkeypatch, "n")
    with pytest.raises(SystemExit, match="Aborted"):
        anchor.upgrade_project(project, add_platforms=["claude"])
    assert prompts == ["Apply upgrade plan? [y/N]: "]
    assert (project / anchor.MANIFEST_NAME).read_text() == before
    assert not (project / ".claude").exists()


def test_upgrade_never_claims_an_existing_unmanaged_file(tmp_path, monkeypatch, capsys):
    project = _grok_project(tmp_path, monkeypatch)
    (project / "CLAUDE.md").write_text("mine")
    anchor.upgrade_project(project, yes=True, add_platforms=["claude"])
    assert (project / "CLAUDE.md").read_text() == "mine"
    assert "CLAUDE.md" not in _manifest(project)["files"]
    assert "SKIP  CLAUDE.md" in capsys.readouterr().out


def test_upgrade_adding_a_present_platform_is_a_no_op(tmp_path, monkeypatch, capsys):
    project = _grok_project(tmp_path, monkeypatch)
    before = _manifest(project)
    anchor.upgrade_project(project, yes=True, add_platforms=["grok"])
    out = capsys.readouterr().out
    assert "Settings:" not in out and "Nothing to do" in out
    assert _manifest(project)["platforms"] == before["platforms"]


@pytest.mark.parametrize("key", ["nope", "local", "local:nope"])
def test_upgrade_unknown_platform_fails_before_any_output(tmp_path, monkeypatch, capsys, key):
    project = _grok_project(tmp_path, monkeypatch)
    capsys.readouterr()
    with pytest.raises(SystemExit):
        anchor.upgrade_project(project, yes=True, add_platforms=[key])
    assert capsys.readouterr().out == ""


def test_upgrade_tty_question_adds_the_chosen_platform(tmp_path, monkeypatch):
    project = _grok_project(tmp_path, monkeypatch)
    _tty(monkeypatch, True)
    n = str(anchor.offered_platforms(["grok"]).index("claude") + 1)
    prompts = _inputs(monkeypatch, "y", n, "n", "y")
    anchor.main(["--upgrade"])
    assert prompts[0] == "Add a platform or fleet tooling? [y/N] "
    assert _manifest(project)["platforms"] == ["grok", "claude"]
    assert (project / ".claude" / "commands" / "work.md").is_file()


@pytest.mark.parametrize("reply", ["", "n", EOFError()])
def test_upgrade_tty_question_declined_changes_nothing(tmp_path, monkeypatch, capsys, reply):
    project = _grok_project(tmp_path, monkeypatch)
    before = (project / anchor.MANIFEST_NAME).read_text()
    _tty(monkeypatch, True)
    prompts = _inputs(monkeypatch, reply)
    anchor.main(["--upgrade"])
    # A current scaffold is still asked, and then has nothing to do.
    assert len(prompts) == 1 and "Nothing to do" in capsys.readouterr().out
    assert (project / anchor.MANIFEST_NAME).read_text() == before


@pytest.mark.parametrize("at", [0, 1, 2])
def test_upgrade_tty_question_ctrl_c_exits_130(tmp_path, monkeypatch, at):
    project = _grok_project(tmp_path, monkeypatch)
    before = (project / anchor.MANIFEST_NAME).read_text()
    _tty(monkeypatch, True)
    n = str(anchor.offered_platforms(["grok"]).index("claude") + 1)
    replies = ["y", n, "n"][:at] + [KeyboardInterrupt()]
    _inputs(monkeypatch, *replies)
    with pytest.raises(SystemExit) as ei:
        anchor.main(["--upgrade"])
    assert ei.value.code == 130
    assert (project / anchor.MANIFEST_NAME).read_text() == before
    assert not (project / ".claude").exists()


@pytest.mark.parametrize("tty,extra", [(False, []), (True, ["--yes"]), (True, ["--dry-run"])])
def test_upgrade_never_asks_without_consent_to_prompt(tmp_path, monkeypatch, tty, extra):
    _grok_project(tmp_path, monkeypatch)
    _tty(monkeypatch, tty)
    monkeypatch.setattr("builtins.input", _no_input)
    anchor.main(["--upgrade", *extra])


def test_bare_anchor_update_offer_never_asks_about_settings(tmp_path, monkeypatch):
    project = _drifted_project(tmp_path, monkeypatch)
    _tty(monkeypatch, True)
    prompts = _inputs(monkeypatch, "y")
    anchor.main([])
    assert len(prompts) == 1 and "current scaffold now?" in prompts[0]
    assert (project / "core.md").read_text() == "NEW UPSTREAM"


def test_upgrade_add_platform_flag_works_without_a_terminal(tmp_path, monkeypatch):
    project = _grok_project(tmp_path, monkeypatch)
    anchor.main(["--upgrade", "--add-platform", "claude", "--yes"])
    assert _manifest(project)["platforms"] == ["grok", "claude"]


def test_add_platform_without_upgrade_is_a_usage_error(tmp_path, monkeypatch, capsys):
    _scaffold_env(tmp_path, monkeypatch)
    with pytest.raises(SystemExit) as ei:
        anchor.main(["--add-platform", "claude"])
    assert ei.value.code == 2
    assert "--add-platform needs --upgrade" in capsys.readouterr().err


def test_upgrade_fleet_flag_dry_run_lists_fleet_files(tmp_path, monkeypatch, capsys):
    project = _grok_project(tmp_path, monkeypatch)
    anchor.main(["--upgrade", "--fleet", "--dry-run"])
    out = capsys.readouterr().out
    assert "ENABLE  fleet tooling" in out and "ADD   .anchor/scripts/" in out
    assert not (project / ".anchor" / "scripts").exists()
    assert _manifest(project)["fleet"] is False


def test_upgrade_fleet_flag_records_fleet(tmp_path, monkeypatch):
    project = _grok_project(tmp_path, monkeypatch)
    anchor.main(["--upgrade", "--fleet", "--yes"])
    assert _manifest(project)["fleet"] is True
    assert (project / ".anchor" / "scripts").is_dir()
