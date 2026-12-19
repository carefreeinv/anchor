import step_ledger
import work_report


def test_a_record_loads_only_at_its_own_head(tmp_path):
    path = step_ledger.ledger_path(tmp_path, "p")
    led = step_ledger.StepLedger(path, head="aaa")
    led.record(1, "task", None, {"status": "ok", "chats": {"ep": 2}})
    assert step_ledger.StepLedger.load(path, head="aaa").done(1, "task", None)
    assert step_ledger.StepLedger.load(path, head="aaa").chats(1, "task", None) == {"ep": 2}
    assert not step_ledger.StepLedger.load(path, head="bbb").done(1, "task", None)


def test_mark_head_keeps_the_record_after_the_cli_commits(tmp_path):
    path = step_ledger.ledger_path(tmp_path, "p")
    step_ledger.StepLedger(path, head="aaa").record(1, "task", None, {"status": "ok"})
    step_ledger.mark_head(tmp_path, "p", "bbb")
    assert step_ledger.StepLedger.load(path, head="bbb").done(1, "task", None)


def test_a_changed_step_is_not_resumed(tmp_path):
    path = step_ledger.ledger_path(tmp_path, "p")
    step_ledger.StepLedger(path, head="h").record(1, "task", "`check`", {"status": "ok"})
    assert not step_ledger.StepLedger.load(path, head="h").done(1, "task", "`other`")


def test_clear_removes_the_record(tmp_path):
    path = step_ledger.ledger_path(tmp_path, "p")
    step_ledger.StepLedger(path, head="h").record(1, "t", None, {"status": "ok"})
    step_ledger.clear(tmp_path, "p")
    assert not path.exists()


def test_a_heading_inside_check_output_does_not_cut_the_report(tmp_path):
    plan = tmp_path / "p.md"
    plan.write_text("# P\n\n## Goal\ng\n\n## Review notes\nkeep me\n")
    report = work_report.render_run_report({"budget": {}, "results": [
        {"task": "t", "status": "failed-verify",
         "verify": {"cell": "c", "log": "x\n## not a heading\ny"}},
    ]}, exit_code=5)
    work_report.set_run_report(plan, report)
    work_report.set_run_report(plan, None)
    text = plan.read_text()
    assert "Run report" not in text and "not a heading" not in text
    assert "keep me" in text
