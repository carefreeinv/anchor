from pathlib import Path

import check_plans


def _write_ready(path: Path, extra_header: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"# Plan: t\n\n{extra_header}"
        "## Goal\ng\n\n## Steps\n| 1 | x |\n\n## Done when\n- [ ] ok\n"
    )


def test_check_plans_ok_for_valid_tree(tmp_path):
    root = tmp_path
    (root / ".plans").mkdir()
    (root / ".plans" / "README.md").write_text("# plans\n")
    _write_ready(root / ".plans" / "features" / "foo.md")
    assert check_plans.check_plans(root) == []


def test_check_plans_flags_obsolete_status_header(tmp_path):
    _write_ready(
        tmp_path / ".plans" / "features" / "bad.md",
        extra_header="- **Status:** ready\n\n",
    )
    problems = check_plans.check_plans(tmp_path)
    assert any("obsolete Status" in p for p in problems)


def test_check_plans_flags_obsolete_lane_header(tmp_path):
    _write_ready(
        tmp_path / ".plans" / "features" / "bad.md",
        extra_header="- **Lane:** features\n\n",
    )
    problems = check_plans.check_plans(tmp_path)
    assert any("obsolete Lane" in p for p in problems)


def test_check_plans_flags_missing_sections(tmp_path):
    p = tmp_path / ".plans" / "bugs" / "thin.md"
    p.parent.mkdir(parents=True)
    p.write_text("# Plan: thin\n\n## Goal\nonly goal\n")
    problems = check_plans.check_plans(tmp_path)
    assert any("## Steps" in p for p in problems)
    assert any("## Done when" in p for p in problems)


def test_check_plans_flags_todo_lane(tmp_path):
    (tmp_path / ".plans" / "todo").mkdir(parents=True)
    problems = check_plans.check_plans(tmp_path)
    assert any("todo" in p for p in problems)


def test_check_plans_flags_nested_misfiled_plan(tmp_path):
    _write_ready(tmp_path / ".plans" / "features" / "ok.md")
    nested = tmp_path / ".plans" / "features" / "sub" / "x.md"
    nested.parent.mkdir(parents=True)
    nested.write_text("# Plan: nested\n\n## Goal\nhidden\n")
    problems = check_plans.check_plans(tmp_path)
    assert any("features/sub/x.md: not a plan entry for this layout" in p for p in problems)


def test_check_plans_status_in_fence_is_ok(tmp_path):
    _write_ready(
        tmp_path / ".plans" / "completed" / "done.md",
        extra_header="```markdown\n- **Status:** open\n```\n\n",
    )
    assert check_plans.check_plans(tmp_path) == []


def test_check_plans_drafts_need_no_sections(tmp_path):
    p = tmp_path / ".plans" / "drafts" / "sketch.md"
    p.parent.mkdir(parents=True)
    p.write_text("# Plan: sketch\n\nrough notes only\n")
    assert check_plans.check_plans(tmp_path) == []


def test_check_plans_flags_slug_in_two_lanes(tmp_path):
    _write_ready(tmp_path / ".plans" / "features" / "twice.md")
    _write_ready(tmp_path / ".plans" / "review-needed" / "twice.md")
    problems = check_plans.check_plans(tmp_path)
    assert "duplicate slug: twice in features/ and review-needed/: keep one" in problems
