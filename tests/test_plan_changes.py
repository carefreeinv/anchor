"""plan_changes: the bounded change-map reader and its checks."""
from pathlib import Path

import pytest
from plan_changes import Change, ChangeMapError, check_change_map, main, read_change_map, step_rows

ENTRY = """\
  - id: C1
    path: pkg/mod.py
    symbol: Widget.render
    action: modify
    why: "Escape the title: it breaks"
    steps: [1, 2]
"""

STEPS = """\
## Steps
| # | Task | Touches |
|---|------|---------|
| 1 | one | `pkg/mod.py` |
| 2 | two | `pkg/mod.py` |
"""


def plan(block: str = "version: 1\nchanges:\n" + ENTRY, *, after: str = "") -> str:
    return f"# Plan: x\n\n{STEPS}\n## Change map\n```yaml\n{block}```\n{after}"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/mod.py").write_text(
        "LIMIT = 1\n\n\nclass Widget:\n    def render(self):\n        return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "guide.md").write_text("# Guide\n\n## Usage rows\n", encoding="utf-8")
    return tmp_path


def test_reads_a_good_block_and_ignores_later_sections():
    [change] = read_change_map(plan(after="\n## Handoff\nlater\n"))

    assert change == Change(
        id="C1", path="pkg/mod.py", symbol="Widget.render", action="modify",
        why="Escape the title: it breaks", steps=(1, 2), line=change.line,
    )


@pytest.mark.parametrize(
    "text",
    [
        "# Plan: x\n" + STEPS,
        "# Plan: x\n\n## Change map\nprose only, ids C1 and C2\n",
        "## Change map (operator note)\n```yaml\nnot: a map\n```\n",
        "## Change map\n```python\nx = 1\n```\n",
        "## The block\n````markdown\n## Change map\n```yaml\nbad\n```\n````\n",
    ],
    ids=["no-section", "prose-only", "suffixed-heading", "other-fence", "fenced-example"],
)
def test_a_plan_without_a_change_map_block_has_none(text, tree):
    assert read_change_map(text) is None
    assert check_change_map(text, tree) == ([], [])


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("version: 1", "version: 2", "version must be 1"),
        ("version: 1\n", "", "needs `version: 1`"),
        ("    action: modify\n", "", "missing action"),
        ("action: modify", "action: edit", "action must be one of"),
        ("id: C1", "id: one", "id must look like C1"),
        ("steps: [1, 2]", "steps: 1", "list of step numbers"),
        ("steps: [1, 2]", "steps: []", "list of step numbers"),
        ("    symbol:", "    line:", "unknown key 'line'"),
        ("    symbol:", "    path:", "is repeated"),
        ('why: "Escape the title: it breaks"', "why: Escape: now", "quote this value"),
        ('why: "Escape the title: it breaks"', "why: |", "quote this value"),
        ("    symbol: Widget.render", "      symbol: Widget.render", "nesting is not"),
        ("    symbol: Widget.render", "    symbol:", "expected `key: value`"),
        ("changes:\n", "extra: 1\nchanges:\n", "expected `version: 1`"),
        ("    path:", "\tpath:", "tabs"),
    ],
)
def test_each_violation_names_the_plan_and_line(old, new, reason):
    text = plan().replace(old, new, 1)
    assert text != plan()

    with pytest.raises(ChangeMapError, match=reason) as err:
        read_change_map(text, "demo.md")

    assert str(err.value).startswith("demo.md line ")


def test_the_line_number_points_at_the_bad_line():
    text = plan().replace("action: modify", "action edit")
    bad = text.splitlines().index("    action edit") + 1

    with pytest.raises(ChangeMapError, match=f"^plan line {bad}: "):
        read_change_map(text)


def test_duplicate_ids_and_a_second_block_are_refused():
    with pytest.raises(ChangeMapError, match="used twice"):
        read_change_map(plan("version: 1\nchanges:\n" + ENTRY + ENTRY))
    with pytest.raises(ChangeMapError, match="second change map"):
        read_change_map(plan(after="\n## Change map\n```yaml\nversion: 1\nchanges:\n```\n"))


def test_unknown_step_is_refused(tree):
    with pytest.raises(ChangeMapError, match="names step 7"):
        check_change_map(plan().replace("[1, 2]", "[1, 7]"), tree)


@pytest.mark.parametrize(
    "path", ["/etc/hosts", "../x.py", ".plans/features/a.md", ".git/config", "a/.GIT/x"],
)
def test_denied_paths_are_refused(tree, path):
    with pytest.raises(ChangeMapError, match="path"):
        check_change_map(plan().replace("pkg/mod.py\n    symbol", f"{path}\n    symbol"), tree)


def test_a_symlink_does_not_get_around_the_path_rules(tree):
    (tree / ".plans").mkdir()
    (tree / "link").symlink_to(tree / ".plans")

    with pytest.raises(ChangeMapError, match="may not name"):
        check_change_map(plan().replace("pkg/mod.py\n    symbol", "link/a.md\n    symbol"), tree)


@pytest.mark.parametrize(
    ("path", "symbol", "found"),
    [
        ("pkg/mod.py", "Widget.render", True),
        ("pkg/mod.py", "render", True),
        ("pkg/mod.py", "Widget", True),
        ("pkg/mod.py", "LIMIT", True),
        ("pkg/mod.py", "Other.render", False),
        ("pkg/mod.py", "vanished", False),
        ("guide.md", "Usage rows", True),
        ("guide.md", "## Usage rows", True),
        ("guide.md", "Usage", False),
        ("gone.py", "render", False),
    ],
)
def test_targets_are_checked_against_the_tree(tree, path, symbol, found):
    text = plan().replace("pkg/mod.py\n    symbol: Widget.render",
                          f'{path}\n    symbol: "{symbol}"')

    changes, missing = check_change_map(text, tree)

    assert len(changes) == 1
    assert (missing == []) is found


def test_add_targets_and_targets_an_earlier_step_adds_are_not_missing(tree):
    new = ENTRY.replace("pkg/mod.py", "pkg/new.py").replace("    symbol: Widget.render\n", "")
    added = new.replace("action: modify", "action: add").replace("[1, 2]", "[1]")
    later = new.replace("C1", "C2").replace("[1, 2]", "[2]")

    assert check_change_map(plan("version: 1\nchanges:\n" + added + later), tree)[1] == []
    assert check_change_map(plan("version: 1\nchanges:\n" + later), tree)[1]


def test_step_rows_fall_back_to_a_numbered_list_and_skip_fences():
    text = "## Steps\n1. first\n```\n2. fenced\n```\n3. third\n## Done when\n4. no\n"

    assert step_rows(text) == [(1, "first"), (3, "third")]


def test_cli_reports_ok_missing_and_no_map(tree, capsys):
    good = tree / "good.md"
    good.write_text(plan(), encoding="utf-8")
    assert main([str(good), "--root", str(tree)]) == 0
    bad = tree / "bad.md"
    bad.write_text(plan().replace("Widget.render", "gone"), encoding="utf-8")
    assert main([str(bad), "--root", str(tree)]) == 1
    old = tree / "old.md"
    old.write_text("# Plan: old\n", encoding="utf-8")
    assert main([str(old), "--root", str(tree)]) == 0

    out, err = capsys.readouterr()
    assert "1 change(s) OK" in out and "no change map" in out
    assert "bad.md line" in err and "gone is not in pkg/mod.py" in err


def test_prose_that_starts_with_backticks_does_not_hide_the_map():
    text = plan().replace("# Plan: x\n", "# Plan: x\n```diff``` output is expected.\n")

    assert [c.id for c in read_change_map(text)] == ["C1"]
    with pytest.raises(ChangeMapError):
        read_change_map(text.replace("action: modify", "action: bogus"))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('why: "Escape the title: it breaks"', "why: null"),
        ('why: "Escape the title: it breaks"', "why: ~"),
        ('why: "Escape the title: it breaks"', "why: fix this:"),
        ("path: pkg/mod.py", "path: NULL"),
        ("  - id: C1", "  -   id: C1"),
        ("steps: [1, 2]", "steps: [" + "9" * 5000 + "]"),
    ],
)
def test_values_yaml_would_read_differently_are_refused(old, new):
    with pytest.raises(ChangeMapError, match="line "):
        read_change_map(plan().replace(old, new, 1))


@pytest.mark.parametrize(("added", "later"), [("Foo", ""), ("Foo", "Foo.bar"), ("", "x")])
def test_parts_of_an_earlier_add_are_not_missing(tree, added, later):
    def entry(ident, action, symbol, step):
        line = f"    symbol: {symbol}\n" if symbol else ""
        return (f"  - id: {ident}\n    path: new.py\n{line}    action: {action}\n"
                f"    why: x\n    steps: [{step}]\n")

    block = "version: 1\nchanges:\n" + entry("C1", "add", added, 1) + entry("C2", "modify", later, 2)

    assert check_change_map(plan(block), tree)[1] == []


@pytest.mark.parametrize("symbol", ["a", "b", "os", "alias", "rest"])
def test_tuple_assignments_and_imports_count_as_symbols(tree, symbol):
    (tree / "pkg/mod.py").write_text(
        "import os.path\nfrom x import y as alias\na, (b, *rest) = f()\n", encoding="utf-8",
    )

    text = plan().replace("Widget.render", symbol)

    assert check_change_map(text, tree)[1] == []
