"""Auto-filed bug plans when CLI work/review cannot complete."""
from __future__ import annotations

from pathlib import Path

import incident_plan
from anchor_ops import Result


def _plans(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    for lane in ("bugs", "features", "in-progress", "review-needed", "drafts",
                 "completed", "ambiguous", "blocked"):
        (root / ".plans" / lane).mkdir(parents=True)
    return root / ".plans"


def test_should_file_orchestrate_fail():
    assert incident_plan.should_file(
        verb="work", action="claim", exit_code=2,
        error="orchestrate.py exited 2; plan stays in in-progress/",
        plan_rel="in-progress/f1.md", env={},
    )


def test_should_not_file_idle_or_usage():
    env = {}
    assert not incident_plan.should_file(
        verb="work", action="claim", exit_code=1,
        error=None, plan_rel=None, env=env,
    )
    assert not incident_plan.should_file(
        verb="work", action="finish", exit_code=2,
        error="no plan 'foo' in in-progress/", env=env,
    )
    assert not incident_plan.should_file(
        verb="work", action="finish", exit_code=2,
        error="in-progress/f1.md held by 'a1'; only its lease holder may finish it",
        plan_rel="in-progress/f1.md", env=env,
    )
    assert not incident_plan.should_file(
        verb="work", action="list", exit_code=2,
        error="boom", env=env,
    )


def test_should_not_file_when_disabled_or_recursive():
    assert not incident_plan.should_file(
        verb="work", action="claim", exit_code=2,
        error="orchestrate.py exited 2", plan_rel="in-progress/f1.md",
        env={"ANCHOR_NO_INCIDENT_PLANS": "1"},
    )
    assert not incident_plan.should_file(
        verb="work", action="claim", exit_code=2,
        error="orchestrate.py exited 2",
        plan_rel="in-progress/cli-fail-work-f1.local.md", env={},
    )


def test_crash_files_even_without_plan():
    assert incident_plan.should_file(
        verb="work", action="claim", exit_code=2,
        error="RuntimeError: boom", traceback_text="Traceback...", env={},
    )


def test_file_incident_writes_local_bug_with_path_and_trace(tmp_path):
    plans = _plans(tmp_path)
    info = incident_plan.file_incident(
        plans, verb="work", action="claim",
        plan_rel="in-progress/widget.local.md",
        plan_path=str(plans / "in-progress" / "widget.local.md"),
        error="orchestrate.py exited 2; plan stays in in-progress/",
        traceback_text="Traceback (most recent call last):\n  File x",
        argv=["anchor", "work", "widget"],
    )
    assert info is not None
    assert info["rel"] == "bugs/cli-fail-work-widget.local.md"
    text = Path(info["path"]).read_text(encoding="utf-8")
    assert "in-progress/widget.local.md" in text
    assert "Traceback (most recent call last)" in text
    assert "orchestrate.py exited 2" in text
    assert "- **Priority:** P1" in text
    assert "**Value:**" not in text.split("## Goal")[0]


def test_file_incident_appends_on_duplicate(tmp_path):
    plans = _plans(tmp_path)
    first = incident_plan.file_incident(
        plans, verb="work", action="claim",
        plan_rel="in-progress/f1.md", error="first fail",
    )
    second = incident_plan.file_incident(
        plans, verb="work", action="claim",
        plan_rel="in-progress/f1.md", error="second fail",
        traceback_text="tb-two",
    )
    assert first is not None and second is not None
    assert first["rel"] == second["rel"]
    text = Path(first["path"]).read_text(encoding="utf-8")
    assert "first fail" in text
    assert "## Incident 1" in text
    assert "second fail" in text
    assert "tb-two" in text
    assert len(list((plans / "bugs").glob("cli-fail-work-f1*"))) == 1


def test_attach_to_result_skips_when_already_filed(tmp_path):
    plans = _plans(tmp_path)
    res = Result("work", "claim", exit_code=2, error="orchestrate.py exited 2")
    res.data["plan"] = "in-progress/f1.md"
    res.data["incident_plan"] = "bugs/already.local.md"
    incident_plan.attach_to_result(res, plans.parent)
    assert res.data["incident_plan"] == "bugs/already.local.md"
    assert not list((plans / "bugs").glob("cli-fail*"))


def test_attach_to_result_writes_into_empty_data_dict(tmp_path):
    plans = _plans(tmp_path)
    res = Result("work", "claim", exit_code=2, error="orchestrate.py exited 2")
    assert res.data == {}
    incident_plan.attach_to_result(
        res, plans.parent, plan_rel="in-progress/f1.md",
        argv=["anchor", "work", "f1"],
    )
    assert res.data["incident_plan"] == "bugs/cli-fail-work-f1.local.md"


def test_attach_to_result_records_rel(tmp_path):
    plans = _plans(tmp_path)
    res = Result("work", "claim", exit_code=2, error="orchestrate.py exited 2")
    res.data.update(plan="in-progress/f1.md", path=str(plans / "in-progress" / "f1.md"))
    incident_plan.attach_to_result(res, plans.parent, argv=["anchor", "work", "f1"])
    assert res.data["incident_plan"] == "bugs/cli-fail-work-f1.local.md"
    assert any("filed bugs/cli-fail-work-f1.local.md" in n for n in res.notes)
