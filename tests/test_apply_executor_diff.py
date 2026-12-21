import subprocess
from pathlib import Path

import pytest
from apply_executor_diff import (
    EDIT_FORMAT,
    REJECTED_PER_STEP,
    ApplyError,
    NoApplyableHunks,
    apply_reply,
    extract_file_blocks,
    extract_patches,
    is_explore_only_reply,
    reply_has_applyable,
    save_rejected_patch,
)


def test_extract_rejects_garbage():
    with pytest.raises(NoApplyableHunks):
        apply_reply("## Result\nok\n", Path("/tmp"))
    assert extract_patches("--- a/foo\nthis is not a plusplus\n") == []
    with pytest.raises(NoApplyableHunks):
        apply_reply("--- notes\nstill prose\n", Path("/tmp"))


def test_apply_unified_diff_tmp_path(tmp_path: Path):
    (tmp_path / "hello.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    reply = (
        "did it\n"
        "--- a/hello.txt\n"
        "+++ b/hello.txt\n"
        "@@ -1,3 +1,3 @@\n"
        " one\n"
        "-two\n"
        "+TWO\n"
        " three\n"
        "## Result\nedited hello.txt\n"
        "## How to verify\ncat hello.txt\n"
        "## Deferred / concerns\nnone\n"
    )
    written = apply_reply(reply, tmp_path)
    assert written == ["hello.txt"]
    assert (tmp_path / "hello.txt").read_text(encoding="utf-8") == "one\nTWO\nthree\n"


def test_apply_fenced_diff_new_file(tmp_path: Path):
    reply = (
        "```diff\n"
        "--- /dev/null\n"
        "+++ b/src/new.py\n"
        "@@ -0,0 +1,2 @@\n"
        "+x = 1\n"
        "+y = 2\n"
        "```\n"
    )
    apply_reply(reply, tmp_path)
    assert (tmp_path / "src" / "new.py").read_text(encoding="utf-8") == "x = 1\ny = 2\n"


def test_apply_rejects_plans_and_escape(tmp_path: Path):
    with pytest.raises(ApplyError, match="may not write"):
        apply_reply(
            "--- /dev/null\n+++ b/.plans/bugs/x.md\n@@ -0,0 +1 @@\n+hi\n",
            tmp_path,
        )
    with pytest.raises(ApplyError, match="escapes"):
        extract_patches("--- a/foo\n+++ b/../../etc/passwd\n@@ -1 +1 @@\n-a\n+b\n")
        apply_reply(
            "--- a/foo\n+++ b/../../etc/passwd\n@@ -1 +1 @@\n-a\n+b\n",
            tmp_path,
        )


def test_apply_rejects_context_mismatch(tmp_path: Path):
    (tmp_path / "f.txt").write_text("aaa\n", encoding="utf-8")
    with pytest.raises(ApplyError, match="context mismatch"):
        apply_reply(
            "--- a/f.txt\n+++ b/f.txt\n@@ -1 +1 @@\n-bbb\n+ccc\n",
            tmp_path,
        )


def test_orphan_dash_with_fence_still_writes(tmp_path: Path):
    reply = (
        "```foo.py\n"
        "x = 1\n"
        "```\n"
        "--- notes\n"
        "prose separator\n"
        "## Result\nwrote foo.py\n"
        "## How to verify\ncat foo.py\n"
        "## Deferred / concerns\nnone\n"
    )
    written = apply_reply(reply, tmp_path)
    assert written == ["foo.py"]
    assert (tmp_path / "foo.py").read_text(encoding="utf-8") == "x = 1\n"


def test_apply_fenced_path_whole_file(tmp_path: Path):
    reply = (
        "here is the file\n"
        "```foo.py\n"
        "x = 1\n"
        "```\n"
        "## Result\nwrote foo.py\n"
        "## How to verify\ncat foo.py\n"
        "## Deferred / concerns\nnone\n"
    )
    apply_reply(reply, tmp_path)
    assert (tmp_path / "foo.py").read_text(encoding="utf-8") == "x = 1\n"


def test_apply_file_header_then_python_fence(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "mod.py").write_text("old\n", encoding="utf-8")
    reply = (
        "File: src/mod.py\n"
        "```python\n"
        "new = True\n"
        "```\n"
    )
    apply_reply(reply, tmp_path, edit_format="whole")
    assert (tmp_path / "src" / "mod.py").read_text(encoding="utf-8") == "new = True\n"


def test_edit_format_shows_fence_example():
    assert "```path/to/file.py" in EDIT_FORMAT
    assert "--- a/path/to/file" in EDIT_FORMAT


def test_fenced_body_with_nested_diff_writes_only_that_file(tmp_path: Path):
    reply = (
        "```notes.md\n"
        "see this example:\n"
        "--- a/other\n"
        "+++ b/other\n"
        "@@ -1 +1 @@\n"
        "-old\n"
        "+new\n"
        "```\n"
    )
    apply_reply(reply, tmp_path)
    assert (tmp_path / "notes.md").read_text(encoding="utf-8").startswith("see this")
    assert not (tmp_path / "other").exists()


def test_overlapping_file_blocks_error():
    reply = "```a.py\n1\n```\n```a.py\n2\n```\n"
    with pytest.raises(ApplyError, match="overlapping"):
        extract_file_blocks(reply)


def test_empty_fence_is_no_hunks(tmp_path: Path):
    with pytest.raises(NoApplyableHunks):
        apply_reply("```foo.py\n```\n", tmp_path)
    assert not (tmp_path / "foo.py").exists()


def test_file_header_blank_line_then_fence(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "mod.py").write_text("old\n", encoding="utf-8")
    reply = "File: src/mod.py\n\n```python\nnew = True\n```\n"
    apply_reply(reply, tmp_path, edit_format="whole")
    assert (tmp_path / "src" / "mod.py").read_text(encoding="utf-8") == "new = True\n"


def test_fenced_plans_denied(tmp_path: Path):
    with pytest.raises(ApplyError, match="may not write"):
        apply_reply("```.plans/bugs/x.md\nhi\n```\n", tmp_path)


def test_fenced_path_escape(tmp_path: Path):
    with pytest.raises(ApplyError, match="escapes"):
        apply_reply("```../../etc/passwd\nhacked\n```\n", tmp_path)


def test_apply_fenced_scripts_x_py(tmp_path: Path):
    reply = "```scripts/x.py\nprint(1)\n```\n"
    apply_reply(reply, tmp_path)
    assert (tmp_path / "scripts" / "x.py").read_text(encoding="utf-8") == "print(1)\n"


OVERLAP = (
    "--- a/foo.py\n"
    "+++ b/foo.py\n"
    "@@ -1 +1 @@\n"
    "-a\n"
    "+b\n"
    "--- a/foo.py\n"
    "+++ b/foo.py\n"
    "@@ -1 +1 @@\n"
    "-a\n"
    "+c\n"
)


def test_extract_patches_merges_second_patch_same_path():
    patches = extract_patches(OVERLAP)
    assert len(patches) == 1
    assert len(patches[0].hunks) == 2


def test_apply_overlapping_unified_keeps_first_hunk(tmp_path: Path):
    (tmp_path / "foo.py").write_text("a\n", encoding="utf-8")
    apply_reply(OVERLAP, tmp_path)
    assert (tmp_path / "foo.py").read_text(encoding="utf-8") == "b\n"


def test_apply_fence_plus_unified_keeps_unified(tmp_path: Path):
    (tmp_path / "CHANGELOG.md").write_text("old\n", encoding="utf-8")
    reply = (
        "```CHANGELOG.md\n"
        "stub from fence\n"
        "```\n"
        "--- a/CHANGELOG.md\n"
        "+++ b/CHANGELOG.md\n"
        "@@ -1 +1 @@\n"
        "-old\n"
        "+new\n"
    )
    apply_reply(reply, tmp_path)
    assert (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8") == "new\n"


def test_apply_overlapping_hunks_in_one_file_keeps_first(tmp_path: Path):
    (tmp_path / "x.py").write_text("a\nb\n", encoding="utf-8")
    reply = (
        "--- a/x.py\n"
        "+++ b/x.py\n"
        "@@ -1,2 +1,2 @@\n"
        "-a\n"
        "-b\n"
        "+A\n"
        "+B\n"
        "@@ -1,1 +1,1 @@\n"
        "-a\n"
        "+Z\n"
    )
    apply_reply(reply, tmp_path)
    assert (tmp_path / "x.py").read_text(encoding="utf-8") == "A\nB\n"


def test_reply_has_applyable_true_on_overlap():
    assert reply_has_applyable(OVERLAP) is True


def test_whole_file_equal_size_replace_kept(tmp_path: Path):
    dest = tmp_path / "src" / "mod.py"
    dest.parent.mkdir()
    dest.write_text("old = 1\n", encoding="utf-8")
    apply_reply("```src/mod.py\nnew = 2\n```\n", tmp_path, edit_format="whole")
    assert dest.read_text(encoding="utf-8") == "new = 2\n"


def test_whole_file_refuses_cli_md_shaped_shrink(tmp_path: Path):
    dest = tmp_path / "anchor" / "cli.md"
    dest.parent.mkdir()
    original = "# CLI\n\n" + "\n".join(f"line {i} of the contract." for i in range(200)) + "\n"
    dest.write_text(original, encoding="utf-8")
    stub = (
        "```anchor/cli.md\n"
        "# commit prep then park\n\n"
        + "\n".join(f"stub {i}" for i in range(28))
        + "\n```\n"
    )
    with pytest.raises(ApplyError, match="catastrophic replace"):
        apply_reply(stub, tmp_path, edit_format="whole")
    assert dest.read_text(encoding="utf-8") == original


def test_whole_file_create_still_works(tmp_path: Path):
    apply_reply("```new/thing.py\nprint(1)\n```\n", tmp_path)
    assert (tmp_path / "new" / "thing.py").read_text(encoding="utf-8") == "print(1)\n"


def test_diff_mode_refuses_whole_file_fence_over_existing_file(tmp_path: Path):
    dest = tmp_path / "src" / "mod.py"
    dest.parent.mkdir()
    original = "old = 1\n"
    dest.write_text(original, encoding="utf-8")
    reply = "```src/mod.py\nnew = 2\n```\n"

    with pytest.raises(ApplyError) as exc_info:
        apply_reply(reply, tmp_path)

    message = str(exc_info.value)
    assert "unified diff" in message and "hunks" in message
    assert "whole-file fence" in message and "existing" in message
    assert dest.read_text(encoding="utf-8") == original


def test_diff_mode_allows_whole_file_fence_for_new_file(tmp_path: Path):
    apply_reply("```new/thing.py\nprint(1)\n```\n", tmp_path)
    assert (tmp_path / "new" / "thing.py").read_text(encoding="utf-8") == "print(1)\n"


def test_edit_format_prompt_variants():
    from apply_executor_diff import EDIT_FORMAT_DIFF, EDIT_FORMAT_WHOLE, edit_format_text

    assert EDIT_FORMAT is EDIT_FORMAT_DIFF
    assert edit_format_text("diff") == EDIT_FORMAT_DIFF
    assert edit_format_text(None) == EDIT_FORMAT_DIFF
    assert edit_format_text("whole") == EDIT_FORMAT_WHOLE
    assert "for an existing file is refused" in EDIT_FORMAT_DIFF
    assert "for a new file" in EDIT_FORMAT_DIFF
    assert "preferred if you cannot emit @@ hunks" in EDIT_FORMAT_WHOLE


def test_whole_file_refuses_missing_first_heading(tmp_path: Path):
    dest = tmp_path / "docs.md"
    body = "# Title\n\n" + ("paragraph\n" * 80)
    dest.write_text(body, encoding="utf-8")
    replacement = "Intro\n\n" + ("paragraph\n" * 80)
    reply = "```docs.md\n" + replacement + "```\n"
    with pytest.raises(ApplyError, match="first heading"):
        apply_reply(reply, tmp_path, edit_format="whole")
    assert dest.read_text(encoding="utf-8") == body


def test_language_fence_path_only_body_is_not_applyable():
    reply = (
        "```python\n"
        "mcp/project-orchestrator/server.py\n"
        "```\n"
        "```mcp/project-orchestrator/server.py\n"
        "mcp/project-orchestrator/server.py\n"
        "```\n"
    )
    assert extract_file_blocks(reply) == []
    assert reply_has_applyable(reply) is False


def test_path_only_body_does_not_overlap_real_fence(tmp_path: Path):
    dest = tmp_path / "mcp" / "project-orchestrator"
    dest.mkdir(parents=True)
    (dest / "server.py").write_text("old\n", encoding="utf-8")
    reply = (
        "```python\n"
        "mcp/project-orchestrator/server.py\n"
        "```\n"
        "```mcp/project-orchestrator/server.py\n"
        "print(1)\n"
        "```\n"
    )
    apply_reply(reply, tmp_path, edit_format="whole")
    assert (dest / "server.py").read_text(encoding="utf-8") == "print(1)\n"


def test_is_explore_only_reply_preflight_and_cat():
    text = (
        "Goal restated? PASS\n"
        "Acceptance criteria present? PASS\n"
        "```bash\n"
        "cat mcp/project-orchestrator/server.py\n"
        "ls scripts\n"
        "```\n"
        "## Result\nlooked at files\n"
        "## How to verify\nn/a\n"
        "## Deferred / concerns\nnone\n"
    )
    assert is_explore_only_reply(text) is True
    assert is_explore_only_reply(
        "did the thing\n## Result\nok\n## How to verify\npytest -q\n"
        "## Deferred / concerns\nNone.\n"
    ) is False


def _diff(path: str, start: int, body: str) -> str:
    return f"--- a/{path}\n+++ b/{path}\n@@ -{start},3 +{start},4 @@\n{body}"


def test_hunk_with_wrong_line_number_is_found_by_content(tmp_path):
    (tmp_path / "f.txt").write_text(
        "".join(f"line {i}\n" for i in range(50)) + "alpha\nbeta\ngamma\n", encoding="utf-8")
    reply = _diff("f.txt", 2, " alpha\n beta\n+inserted\n gamma\n")
    apply_reply(reply, tmp_path)
    text = (tmp_path / "f.txt").read_text(encoding="utf-8")
    assert text.endswith("alpha\nbeta\ninserted\ngamma\n")
    assert text.startswith("line 0\nline 1\n")


def test_hunk_context_that_matches_in_two_places_is_refused(tmp_path):
    (tmp_path / "f.txt").write_text("a\nb\nc\nx\na\nb\nc\n", encoding="utf-8")
    with pytest.raises(ApplyError, match="ambiguous"):
        apply_reply(_diff("f.txt", 40, " a\n b\n+new\n c\n"), tmp_path)


def test_hunk_context_ignoring_surrounding_whitespace_still_applies(tmp_path):
    (tmp_path / "f.txt").write_text("  keep one\n\tkeep two\nend\n", encoding="utf-8")
    apply_reply(_diff("f.txt", 9, " keep one\n keep two\n+added\n end\n"), tmp_path)
    assert "added\n" in (tmp_path / "f.txt").read_text(encoding="utf-8")


def test_hunk_context_that_exists_nowhere_still_fails(tmp_path):
    (tmp_path / "f.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    with pytest.raises(ApplyError, match="context mismatch"):
        apply_reply(_diff("f.txt", 1, " context\n old line\n+new\n x\n"), tmp_path)


def test_save_rejected_patch_writes_pair_and_is_git_ignored(tmp_path: Path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)

    saved = save_rejected_patch(tmp_path, "my-plan", 2, 1, "the reply", "boom")

    assert saved == tmp_path / "var" / "patches" / "my-plan" / "s2-a1.patch"
    assert saved.read_text(encoding="utf-8") == "the reply"
    assert saved.with_suffix(".err").read_text(encoding="utf-8") == "boom\n"
    status = subprocess.run(
        ["git", "-C", str(tmp_path), "status", "--porcelain", "--untracked-files=all"],
        capture_output=True, text=True, check=True,
    )
    assert status.stdout == ""


def test_save_rejected_patch_keeps_newest_per_step_without_overwriting(tmp_path: Path):
    other = save_rejected_patch(tmp_path, "p", 2, 1, "other step", "e")
    saved = [
        save_rejected_patch(tmp_path, "p", 1, 1, f"reply {i}", "e")
        for i in range(REJECTED_PER_STEP + 3)
    ]

    left = list(saved[0].parent.glob("s1-a*"))
    assert len(left) == 2 * REJECTED_PER_STEP
    assert [p.read_text() for p in saved[-REJECTED_PER_STEP:]] == [
        f"reply {i}" for i in range(3, REJECTED_PER_STEP + 3)
    ]
    assert not any(p.exists() for p in saved[:3])
    assert other.exists()


@pytest.mark.parametrize("slug", ["../../escape", "", "a/b"])
def test_save_rejected_patch_keeps_slug_inside_patches_dir(tmp_path: Path, slug):
    saved = save_rejected_patch(tmp_path, slug, 1, 1, "r", "e")

    assert saved.parent.parent == tmp_path / "var" / "patches"


# A "-90,0" header over real context lines: the built-in applier reads it as a
# pure insertion past the end of the file; git recounts it.
_BAD_COUNT = "--- a/f.txt\n+++ b/f.txt\n@@ -90,0 +90,3 @@\n b\n-c\n+C\n d\n"


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_git_second_try_applies_wrong_counts_and_logs(tmp_path: Path, capsys, newline):
    (tmp_path / "f.txt").write_bytes(newline.join(["a", "b", "c", "d", "e", ""]).encode())

    assert apply_reply(_BAD_COUNT, tmp_path) == ["f.txt"]

    assert (tmp_path / "f.txt").read_text(encoding="utf-8") == "a\nb\nC\nd\ne\n"
    assert "git apply accepted f.txt" in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f.txt"]


def test_git_second_try_refuses_ambiguous_block(tmp_path: Path):
    body = "b\nc\nd\nx\nb\nc\nd\n"
    (tmp_path / "f.txt").write_text(body, encoding="utf-8")

    with pytest.raises(ApplyError, match="do not occur exactly once"):
        apply_reply(_BAD_COUNT, tmp_path)

    assert (tmp_path / "f.txt").read_text(encoding="utf-8") == body


def test_context_mismatch_carries_both_messages(tmp_path: Path):
    (tmp_path / "f.txt").write_text("a\nz\n", encoding="utf-8")

    with pytest.raises(ApplyError) as exc_info:
        apply_reply("--- a/f.txt\n+++ b/f.txt\n@@ -2 +2 @@\n-c\n+C\n", tmp_path)

    message = str(exc_info.value)
    assert "hunk context mismatch in f.txt" in message
    assert "patch failed: f.txt:2" in message


def test_refused_file_leaves_earlier_files_untouched(tmp_path: Path):
    (tmp_path / "one.txt").write_text("a\n", encoding="utf-8")
    (tmp_path / "two.txt").write_text("b\n", encoding="utf-8")
    reply = (
        "--- a/one.txt\n+++ b/one.txt\n@@ -1 +1 @@\n-a\n+A\n"
        "--- a/two.txt\n+++ b/two.txt\n@@ -1 +1 @@\n-nope\n+B\n"
    )

    with pytest.raises(ApplyError):
        apply_reply(reply, tmp_path)

    assert (tmp_path / "one.txt").read_text(encoding="utf-8") == "a\n"


@pytest.mark.parametrize(
    "path", [".git/hooks/pre-commit", "sub/.GIT/config", "link/hooks/pre-commit"]
)
def test_apply_refuses_git_internals(tmp_path: Path, path):
    (tmp_path / ".git" / "hooks").mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / ".git")

    with pytest.raises(ApplyError, match="may not write"):
        apply_reply(f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+echo hi\n", tmp_path)

    assert list((tmp_path / ".git" / "hooks").iterdir()) == []


_EDIT_A = "--- a/{0}\n+++ b/{0}\n@@ -1 +1 @@\n-a\n+A\n"
_EDIT_B = "--- a/{0}\n+++ b/{0}\n@@ -2 +2 @@\n-b\n+B\n"
_CREATE = "--- /dev/null\n+++ b/{0}\n@@ -0,0 +1 @@\n+{1}\n"


def _tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and not p.is_symlink()
    }


@pytest.mark.parametrize("alias", ["s//f", "s/./f", "link", "hard"])
def test_two_names_for_one_file_are_refused(tmp_path: Path, alias):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "f").write_text("a\nb\n", encoding="utf-8")
    (tmp_path / "link").symlink_to(tmp_path / "s" / "f")
    (tmp_path / "hard").hardlink_to(tmp_path / "s" / "f")
    before = _tree(tmp_path)

    with pytest.raises(ApplyError, match="same file"):
        apply_reply(_EDIT_A.format("s/f") + _EDIT_B.format(alias), tmp_path)

    assert _tree(tmp_path) == before


def test_two_names_for_one_new_file_are_refused(tmp_path: Path):
    with pytest.raises(ApplyError, match="same file"):
        apply_reply(_CREATE.format("s/n", "x") + _CREATE.format("s//n", "y"), tmp_path)

    assert _tree(tmp_path) == {}


@pytest.mark.parametrize(
    ("second", "message"),
    [
        (_CREATE.format("g/new", "x"), "parent of g/new is a file"),
        (_CREATE.format("n", "x") + _CREATE.format("n/c", "y"), "parent of n/c is a file"),
        (_CREATE.format("n/c", "y") + _CREATE.format("n", "x"), "parent of n/c is a file"),
        ("--- a/d\n+++ /dev/null\n", "d is a directory"),
        ("```d.txt\nbody\n```\n", "d.txt is a directory"),
        (_CREATE.format("g2", "\udcff"), "cannot write g2"),
        (_EDIT_A.format("latin"), "latin is not UTF-8"),
        (_CREATE.format("x" * 300, "x"), "cannot write"),
        (_CREATE.format("loop/x", "x"), "cannot write loop/x"),
    ],
)
def test_unwritable_reply_is_refused_before_any_write(tmp_path: Path, second, message):
    (tmp_path / "f").write_text("a\n", encoding="utf-8")
    (tmp_path / "g").write_text("kept\n", encoding="utf-8")
    (tmp_path / "d").mkdir()
    (tmp_path / "d.txt").mkdir()
    (tmp_path / "latin").write_bytes(b"a\n\xff\n")
    (tmp_path / "loop").symlink_to(tmp_path / "loop")
    before = _tree(tmp_path)

    with pytest.raises(ApplyError, match=message):
        apply_reply(_EDIT_A.format("f") + second, tmp_path)

    assert _tree(tmp_path) == before


def test_file_can_be_replaced_by_a_directory(tmp_path: Path):
    (tmp_path / "g").write_text("old\n", encoding="utf-8")

    apply_reply(_CREATE.format("g/new", "x") + "--- a/g\n+++ /dev/null\n", tmp_path)

    assert _tree(tmp_path) == {"g/new": b"x\n"}


@pytest.mark.parametrize("path", ["l/features/x.md", "notes/x.md", "l"])
def test_apply_refuses_plans_through_symlink(tmp_path: Path, path):
    (tmp_path / ".plans" / "features").mkdir(parents=True)
    (tmp_path / "l").symlink_to(tmp_path / ".plans")
    (tmp_path / "notes").symlink_to(tmp_path / ".plans" / "features")

    with pytest.raises(ApplyError, match="may not write"):
        apply_reply(_CREATE.format(path, "x"), tmp_path)

    assert _tree(tmp_path) == {}


def test_apply_refuses_plans_when_plans_is_a_symlink(tmp_path: Path):
    (tmp_path / "private").mkdir()
    (tmp_path / ".plans").symlink_to(tmp_path / "private")

    with pytest.raises(ApplyError, match="may not write"):
        apply_reply(_CREATE.format("private/x.md", "x"), tmp_path)


@pytest.mark.parametrize("path", ["tasks//spec.md", "alias.md"])
def test_extra_deny_covers_the_resolved_path(tmp_path: Path, path):
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "spec.md").write_text("a\n", encoding="utf-8")
    (tmp_path / "alias.md").symlink_to(tmp_path / "tasks" / "spec.md")

    with pytest.raises(ApplyError, match="may not write"):
        apply_reply(_EDIT_A.format(path), tmp_path, extra_deny=("tasks/spec.md",))

    assert (tmp_path / "tasks" / "spec.md").read_text(encoding="utf-8") == "a\n"



def test_save_rejected_patch_keeps_unencodable_reply(tmp_path: Path):
    saved = save_rejected_patch(tmp_path, "plan", 1, 1, "x\udcff", "bad \udcff")

    assert saved.read_text(encoding="utf-8") == "x\\udcff"


def test_deleting_a_path_under_a_file_is_a_no_op(tmp_path: Path):
    (tmp_path / "f").write_text("kept\n", encoding="utf-8")
    (tmp_path / "g").write_text("old\n", encoding="utf-8")
    (tmp_path / "e").write_text("a\n", encoding="utf-8")
    reply = (
        _EDIT_A.format("e")
        + "--- a/g\n+++ /dev/null\n--- a/f/z\n+++ /dev/null\n"
        + "--- a/missing\n+++ /dev/null\n"
    )

    apply_reply(reply, tmp_path)

    assert _tree(tmp_path) == {"e": b"A\n", "f": b"kept\n"}


@pytest.mark.parametrize(
    ("old", "message"),
    [
        # From a saved reply: the excerpt's gap marker copied in as context.
        (["... [861 lines omitted]", "def real():"], "copies the excerpt marker"),
        # From a saved reply: an invented parameter.
        (["def real():", "    fleet: Fleet,"], "this line is not in the file: '    fleet"),
        # From a saved reply: a typographic quote rewritten in a long line.
        (["x" * 200 + " model's end"], "closest line is …'x+ model’s end'"),
        (["def real():", "tail = 1"], "not as one consecutive block"),
    ],
)
def test_mismatch_says_why(tmp_path: Path, old, message):
    (tmp_path / "f.py").write_text(
        "def real():\n    return 1\n" + "x" * 200 + " model\u2019s end\ntail = 1\n",
        encoding="utf-8",
    )
    hunk = "".join(f"-{line}\n" for line in old)

    with pytest.raises(ApplyError, match=message):
        apply_reply(f"--- a/f.py\n+++ b/f.py\n@@ -1 +1 @@\n{hunk}+new\n", tmp_path)


@pytest.mark.parametrize(
    ("expected", "reason"),
    [
        (["", ""], "all blank"),
        ([], "past the end of the file"),
    ],
)
def test_mismatch_reason_for_hunks_that_cannot_be_searched(expected, reason):
    from apply_executor_diff import ApplyError, _locate_hunk

    with pytest.raises(ApplyError, match=reason) as err:
        _locate_hunk(["a", "", "", "b"], expected, 9, "p")

    assert "consecutive" not in str(err.value)


def test_zero_count_header_with_context_lines_does_not_duplicate_them(tmp_path):
    (tmp_path / "f").write_text("a\nb\nc\nd\ne\n", encoding="utf-8")

    apply_reply("--- a/f\n+++ b/f\n@@ -3,0 +3,3 @@\n b\n-c\n+C\n d\n", tmp_path)

    assert (tmp_path / "f").read_text(encoding="utf-8") == "a\nb\nC\nd\ne\n"
