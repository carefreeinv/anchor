from pathlib import Path

import plan_select as ps
from plan_lease import claim_and_move
from plan_select import Fit, Worker, classify_fit, inventory_ready, select_one


def _plan(
    path: Path,
    *,
    value: str = "medium",
    preferred: str | None = "mid",
    title: str = "t",
    priority: str | None = None,
    assignee: str | None = None,
    release: str | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    prio_line = f"- **Priority:** {priority}\n" if priority is not None else ""
    pref_line = f"- **Preferred models:** {preferred}\n" if preferred is not None else ""
    asg_line = f"- **Assignee:** {assignee}\n" if assignee is not None else ""
    rel_line = f"- **Release:** {release}\n" if release is not None else ""
    path.write_text(
        f"# Plan: {title}\n\n"
        f"- **Value:** {value}\n"
        f"{prio_line}"
        f"{pref_line}"
        f"{asg_line}"
        f"{rel_line}\n"
        "## Goal\ng\n\n## Steps\n| 1 | x |\n\n## Done when\n- [ ] ok\n",
        encoding="utf-8",
    )


def _release_file(plans: Path, slug: str, *, status: str = "open") -> None:
    path = plans / ".releases" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# Release: {slug}\n\n- **Status:** {status}\n", encoding="utf-8")


def _tree(tmp_path: Path) -> Path:
    plans = tmp_path / ".plans"
    for lane in ("bugs", "features", "in-progress", "drafts", "completed"):
        (plans / lane).mkdir(parents=True)
    return plans


def test_priority_bugs_before_features_then_value(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "features" / "low.md", value="low", preferred="mid")
    _plan(plans / "features" / "high.md", value="high", preferred="mid")
    _plan(plans / "bugs" / "zzz.md", value="low", preferred="mid")
    worker = Worker("test", "mid")
    recs = inventory_ready(plans, worker)
    assert [r.rel for r in recs] == [
        "bugs/zzz.md",
        "features/high.md",
        "features/low.md",
    ]


def test_parse_priority_tolerant():
    from plan_select import parse_priority

    assert parse_priority("- **Priority:** P1\n") == "P1"
    assert parse_priority("- **priority:** p3\n") == "P3"
    assert parse_priority("- **Priority:** 2\n") == "P2"
    assert parse_priority("- **Priority:** P1 — foundational\n") == "P1"
    assert parse_priority("- **Priority:** `P1`\n") == "P1"
    assert parse_priority("no priority header at all") == "P2"
    assert parse_priority("- **Priority:** banana\n") == "P2"


def test_parse_priority_reads_the_whole_number():
    from plan_select import parse_priority

    assert parse_priority("- **Priority:** P5\n") == "P5"
    assert parse_priority("- **Priority:** P16\n") == "P16"
    assert parse_priority("- **Priority:** P100\n") == "P100"
    assert parse_priority("- **Priority:** P2.\n") == "P2"
    assert parse_priority("- **Priority:** p1\n") == "P1"
    assert parse_priority("- **Priority:** 47\n") == "P47"


def test_parse_priority_out_of_range_is_default_and_reported(capsys):
    from plan_select import parse_priority

    for raw in ("P101", "P0", "P2.5", "P1x", "banana"):
        assert parse_priority(f"- **Priority:** {raw}\n") == "P2", raw
        assert f"Priority {raw!r}" in capsys.readouterr().err, raw
    # A missing header is not a mistake: the default applies quietly.
    assert parse_priority("no header") == "P2"
    assert capsys.readouterr().err == ""


def test_priority_rank_orders_numerically():
    from plan_select import priority_rank

    assert priority_rank("P1") < priority_rank("P2") < priority_rank("P5")
    assert priority_rank("P5") < priority_rank("P16") < priority_rank("P100")


def test_p5_plan_beats_p16_plan(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "features" / "p16.md", value="high", priority="P16")
    _plan(plans / "features" / "p5.md", value="low", priority="P5")
    recs = inventory_ready(plans, Worker("t", "mid"))
    assert [r.rel for r in recs] == ["features/p5.md", "features/p16.md"]


def test_priority_orders_within_lane_and_bugs_first(tmp_path):
    plans = _tree(tmp_path)
    # Same lane: P1 beats P2 even though the P2 plan has higher Value.
    _plan(plans / "features" / "p2high.md", value="high", preferred="mid", priority="P2")
    _plan(plans / "features" / "p1low.md", value="low", preferred="mid", priority="P1")
    # A P1 bug still precedes any feature (lane is authoritative over priority).
    _plan(plans / "bugs" / "p1bug.md", value="low", preferred="mid", priority="P1")
    recs = inventory_ready(plans, Worker("t", "mid"))
    assert [r.rel for r in recs] == [
        "bugs/p1bug.md",
        "features/p1low.md",
        "features/p2high.md",
    ]


def test_missing_priority_defaults_p2(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "features" / "noprio.md", value="high", preferred="mid")  # no Priority
    _plan(plans / "features" / "p1.md", value="low", preferred="mid", priority="P1")
    recs = inventory_ready(plans, Worker("t", "mid"))
    # Explicit P1 sorts before default-P2, regardless of Value.
    assert [r.rel for r in recs] == ["features/p1.md", "features/noprio.md"]
    noprio = next(r for r in recs if r.rel == "features/noprio.md")
    assert noprio.priority == "P2"


def test_fit_skip_overqualified_and_underqualified():
    assert classify_fit(Worker("fable", "frontier"), "small, mid") == Fit.OVERQUALIFIED
    assert classify_fit(Worker("haiku", "small"), "reasoner, frontier") == Fit.UNDERQUALIFIED
    assert classify_fit(Worker("sonnet", "mid"), "mid, reasoner") == Fit.UNDERQUALIFIED
    assert classify_fit(Worker("opus", "reasoner"), "mid, reasoner") == Fit.GOOD
    assert classify_fit(Worker("Grok 4.5", "mid"), "Grok 4.5, Qwen3 32B") == Fit.GOOD
    assert classify_fit(Worker("unknown", "mid"), None) == Fit.UNKNOWN
    assert classify_fit(Worker("haiku", "small"), "small, mid") == Fit.UNDERQUALIFIED
    assert classify_fit(Worker("haiku", "small"), "small") == Fit.GOOD
    assert classify_fit(Worker("sonnet", "mid"), "small, mid") == Fit.GOOD
    assert classify_fit(Worker("tiny", "small"), None) == Fit.UNDERQUALIFIED


def test_specialty_tags_are_ignored_for_power_fit():
    """Profile tags in Preferred must not name-match (e.g. 'agent' in worker name)."""
    from plan_select import parse_specialty_profiles

    assert parse_specialty_profiles("mid, coding-agent") == ["coding-agent"]
    assert parse_specialty_profiles("coding-agent, Claude Sonnet 5") == ["coding-agent"]
    assert parse_specialty_profiles("`critic`, terminal-agent") == [
        "critic",
        "terminal-agent",
    ]
    assert parse_specialty_profiles("mid") == []
    # Without the skip, "coding-agent" name-matches any worker with "agent".
    assert classify_fit(Worker("agent smith", "small"), "coding-agent") == Fit.UNKNOWN
    assert classify_fit(
        Worker("coding helper", "small"), "mid, coding-agent"
    ) == Fit.UNDERQUALIFIED
    assert classify_fit(Worker("sonnet", "mid"), "mid, coding-agent") == Fit.GOOD


def test_lesser_workers_are_not_gated_out_by_stronger_names():
    """Only listed *tiers* set the floor — a stronger product name alongside a
    tier you match must not read as underqualified, and a names-only list you
    miss is `unknown` (eligible), never a skip. Doctrine in `/work` and
    `model-fitness.md` must agree with this; over-shy workers stall the backlog.
    """
    # Tier you match + stronger names present → still a good fit.
    assert classify_fit(
        Worker("Qwen3 32B", "mid"), "mid, Claude Sonnet 5, Grok 4.5"
    ) == Fit.GOOD
    # Names only, none of them you → unknown, which callers treat as eligible.
    for tier in ("small", "mid"):
        assert classify_fit(
            Worker("Qwen3 32B", tier), "Claude Sonnet 5, Grok 4.5"
        ) == Fit.UNKNOWN
    # Unlabeled plans are a mid floor: tiny workers are underqualified.
    assert classify_fit(Worker("tiny", "small"), None) == Fit.UNDERQUALIFIED


def test_unlabeled_plans_are_not_claimable_by_small(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "features" / "unlabeled.md", preferred=None)
    assert select_one(plans, Worker("tiny", "small")) is None

    names_only = _tree(tmp_path / "names")
    _plan(names_only / "features" / "named.md", preferred="Claude Sonnet 5, Grok 4.5")
    assert select_one(names_only, Worker("tiny", "small")) is not None


def test_assignee_parse_agent_vs_human():
    from plan_select import is_agent_assignable

    # Absent field and explicit AI tokens are agent-eligible.
    assert is_agent_assignable("# Plan\n\n- **Value:** high\n")
    for tok in ("ai", "AI", "agent", "unassigned", "none", "-", "any"):
        assert is_agent_assignable(f"- **Assignee:** {tok}\n"), tok

    # A person's name, handle, email, or `human` is not — with or without a note.
    for who in ("human", "Alice", "@bob", "ops@corp.com",
                "human — signs the release", "carol (needs badge access)"):
        assert not is_agent_assignable(f"- **Assignee:** {who}\n"), who


def test_bare_pick_skips_human_assigned(tmp_path):
    plans = _tree(tmp_path)
    # A P1 bug (top priority) assigned to a human must be passed over for a
    # lower-priority agent-eligible feature — assignment beats priority.
    _plan(plans / "bugs" / "human.md", priority="P1", assignee="alice")
    _plan(plans / "features" / "mine.md", assignee="ai")
    picked = select_one(plans, Worker("m", "mid"))
    assert picked is not None and picked.rel == "features/mine.md"

    # Every ready plan human-assigned → nothing to bare-pick, even --no-fit-check.
    only_human = _tree(tmp_path / "h")
    _plan(only_human / "features" / "hers.md", assignee="dana")
    assert select_one(only_human, Worker("m", "mid")) is None
    assert select_one(only_human, Worker("m", "mid"), no_fit_check=True) is None


def test_named_target_returns_human_plan_for_caller_to_refuse(tmp_path):
    # resolve_target/select_one still return the record (with the flag) so a
    # caller can refuse loudly — the skip is a caller decision, not a lookup miss.
    plans = _tree(tmp_path)
    _plan(plans / "features" / "hers.md", assignee="alice@corp.com — owns migration")
    rec = select_one(plans, Worker("m", "mid"), slug="hers")
    assert rec is not None
    assert rec.agent_assignable is False
    assert rec.assignee.startswith("alice@corp.com")


def test_list_table_shows_assignee_column(tmp_path):
    from plan_select import format_list_table, inventory_ready

    plans = _tree(tmp_path)
    _plan(plans / "features" / "mine.md", assignee="ai")
    _plan(plans / "features" / "hers.md", assignee="alice — owns it")
    table = format_list_table(inventory_ready(plans, Worker("m", "mid")))
    assert "assignee" in table.splitlines()[0]
    rows = {line.split("\t")[0]: line.split("\t") for line in table.splitlines()[1:]}
    assert rows["features/mine.md"][-2] == "ai"
    assert rows["features/hers.md"][-2] == "alice"  # note trimmed to identity


def test_select_skips_poor_fit_unless_no_fit_check(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "features" / "hard.md", preferred="reasoner, frontier")
    _plan(plans / "features" / "easy.md", preferred="small")
    small = Worker("tiny", "small")
    picked = select_one(plans, small)
    assert picked is not None
    assert picked.rel == "features/easy.md"

    only_hard = _tree(tmp_path / "only")
    _plan(only_hard / "features" / "hard.md", preferred="reasoner")
    assert select_one(only_hard, small) is None
    assert select_one(only_hard, small, no_fit_check=True) is not None


def test_refuse_drafts_and_completed_paths(tmp_path):
    plans = _tree(tmp_path)
    draft = plans / "drafts" / "nope.md"
    _plan(draft, preferred="mid")
    done = plans / "completed" / "done.md"
    _plan(done, preferred="mid")

    import pytest

    with pytest.raises(ValueError, match="drafts"):
        ps.assert_ready_path(draft, plans)
    with pytest.raises(ValueError, match="completed"):
        ps.resolve_target(plans, path=done)


def test_slug_matches_local_and_tracked(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "features" / "foo.local.md", preferred="mid", title="local")
    rec = ps.resolve_target(plans, slug="foo")
    assert rec is not None
    assert rec.slug == "foo"
    assert rec.rel == "features/foo.local.md"


def test_inventory_ignores_drafts(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "drafts" / "secret.md", preferred="mid")
    _plan(plans / "features" / "ready.md", preferred="mid")
    recs = inventory_ready(plans, Worker("x", "mid"))
    assert len(recs) == 1
    assert recs[0].rel == "features/ready.md"


def test_bare_pick_is_ready_only_never_resumes(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "features" / "ready.md", preferred="mid")
    _plan(plans / "features" / "taken.md", preferred="mid")
    claim_and_move(plans, "features/taken.md", "agent-a", ttl_seconds=600)
    worker = Worker("test", "mid")

    # Neither agent bare-picks in-progress. Both get the remaining ready plan —
    # even agent-a, the owner: resume is an explicit named claim, not a bare pick.
    for aid in ("agent-b", "agent-a"):
        pick = select_one(plans, worker, agent_id=aid)
        assert pick is not None and pick.rel == "features/ready.md"

    # With every ready plan now claimed, bare pick returns nothing — the owner
    # does NOT fall back to resuming its own in-progress plan.
    claim_and_move(plans, "features/ready.md", "agent-b", ttl_seconds=600)
    assert select_one(plans, worker, agent_id="agent-a") is None


def test_resolve_own_in_progress_ok_and_unleased_refuses(tmp_path):
    import pytest

    plans = _tree(tmp_path)
    _plan(plans / "features" / "y.md", preferred="mid")
    claim_and_move(plans, "features/y.md", "agent-a", ttl_seconds=600)

    # Owner may resume its own in-progress plan by explicit named path.
    rec = ps.resolve_target(
        plans, path=plans / "in-progress" / "y.md", agent_id="agent-a"
    )
    assert rec is not None and rec.rel == "in-progress/y.md"

    # Drop the lease → in-progress with no active lease must NOT be silently
    # reclaimed, even by the same agent id (recovery is explicit).
    from plan_lease import release

    release(plans, "in-progress/y.md", force=True)
    with pytest.raises(ValueError, match="no active lease"):
        ps.resolve_target(
            plans, path=plans / "in-progress" / "y.md", agent_id="agent-a"
        )


def test_resolve_foreign_in_progress_refuses(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "features" / "x.md", preferred="mid")
    claim_and_move(plans, "features/x.md", "agent-a", ttl_seconds=600)
    import pytest

    with pytest.raises(ValueError, match="owned by"):
        ps.resolve_target(
            plans,
            path=plans / "in-progress" / "x.md",
            agent_id="agent-b",
        )


def test_next_main_exit_codes_and_claim_writes_lease(tmp_path, capsys):
    root = tmp_path
    plans = _tree(root)
    _plan(plans / "features" / "ready.md", preferred="mid")

    # Nothing ready in an empty backlog → exit 1.
    empty_root = tmp_path / "empty"
    _tree(empty_root)
    rc = ps._next_main(["--next", "--root", str(empty_root), "--tier", "mid"])
    assert rc == 1

    # A ready plan present → exit 0, plan printed, not yet moved.
    rc = ps._next_main(["--next", "--root", str(root), "--tier", "mid"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "features/ready.md" in out
    assert (plans / "features" / "ready.md").is_file()

    # --claim moves it to in-progress/ and writes a lease atomically.
    rc = ps._next_main(
        ["--next", "--claim", "--root", str(root), "--tier", "mid", "--agent-id", "w1"]
    )
    assert rc == 0
    assert not (plans / "features" / "ready.md").exists()
    assert (plans / "in-progress" / "ready.md").is_file()
    lease_file = plans / ".leases" / "in-progress__ready.md.json"
    assert lease_file.is_file()
    assert '"agent_id": "w1"' in lease_file.read_text(encoding="utf-8")

    # Backlog now empty → exit 1 again.
    rc = ps._next_main(["--next", "--root", str(root), "--tier", "mid"])
    assert rc == 1


def test_effective_fit_tier_grok_map():
    from plan_select import effective_fit_tier, grok_effort_to_tier, is_grok_family

    assert is_grok_family("Grok 4.6")
    assert is_grok_family("grok-4.5")
    assert is_grok_family("x-ai/grok-4.6")
    assert is_grok_family("xai/grok-4.5")
    assert not is_grok_family("Claude Sonnet 5")
    assert not is_grok_family("grokking")
    # Lease / worktree ids that contain the token are not Grok products
    assert not is_grok_family("grok-effort-tier-46")
    assert not is_grok_family("grok-46-work")
    assert is_grok_family("grok")
    assert effective_fit_tier("grok-effort-tier-46", "mid", "high") == "mid"
    assert effective_fit_tier("grok-effort-tier-46", "mid", "xhigh") == "mid"
    assert grok_effort_to_tier("low") == "mid"
    assert grok_effort_to_tier("medium") == "reasoner"
    assert grok_effort_to_tier("high") == "reasoner"
    assert grok_effort_to_tier("xhigh") == "frontier"
    assert effective_fit_tier("Grok 4.6", "mid", None) == "mid"
    assert effective_fit_tier("Grok 4.6", "mid", "high") == "reasoner"
    assert effective_fit_tier("Grok 4.6", "mid", "xhigh") == "frontier"
    assert effective_fit_tier("x-ai/grok-4.6", "mid", "high") == "reasoner"
    # 4.5 xhigh coerces like high → reasoner (matches xAI API)
    assert effective_fit_tier("Grok 4.5", "mid", "xhigh") == "reasoner"
    assert effective_fit_tier("xai/grok-4.5", "mid", "xhigh") == "reasoner"
    assert effective_fit_tier("Claude Sonnet 5", "mid", "high") == "mid"


def test_corrupt_file_does_not_crash_inventory(tmp_path):
    """A daemon polling ready lanes must survive one unreadable/corrupt plan."""
    plans = _tree(tmp_path)
    _plan(plans / "features" / "good.md", preferred="mid")
    bad = plans / "features" / "bad.md"
    bad.write_bytes(b"\xff\xfe\x00\x81 not valid utf-8")
    worker = Worker("test", "mid")

    recs = inventory_ready(plans, worker)

    rels = {r.rel: r for r in recs}
    assert "features/good.md" in rels
    assert rels["features/good.md"].parse_error is None
    assert "features/bad.md" in rels
    bad_rec = rels["features/bad.md"]
    assert bad_rec.parse_error is not None
    assert bad_rec.fit is Fit.UNKNOWN


def test_missing_goal_section_is_flagged(tmp_path):
    plans = _tree(tmp_path)
    path = plans / "features" / "no_goal.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Plan: No Goal\n\n- **Value:** medium\n- **Preferred models:** mid\n\n"
        "## Context read\nnotes\n\n## Done when\n- [ ] x\n",
        encoding="utf-8",
    )
    worker = Worker("test", "mid")

    recs = inventory_ready(plans, worker)

    assert recs[0].has_goal is False


def test_normal_plan_has_goal_true(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "features" / "ok.md", preferred="mid")
    worker = Worker("test", "mid")

    recs = inventory_ready(plans, worker)

    assert recs[0].has_goal is True


def test_fenced_example_header_does_not_leak_into_real_fields(tmp_path):
    """A plan that quotes an example header inside a code fence (a doc
    walkthrough, or anchor/templates/plan.md itself) must be parsed by its own
    real fields, not the fenced example's."""
    plans = _tree(tmp_path)
    path = plans / "features" / "fenced.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Plan: Fenced\n\n"
        "- **Value:** low\n"
        "- **Priority:** P3\n"
        "- **Preferred models:** small\n\n"
        "## Context read\n\n"
        "```markdown\n"
        "- **Priority:** P1\n"
        "- **Preferred models:** frontier\n"
        "- **Assignee:** human\n"
        "```\n\n"
        "## Goal\nreal goal text\n\n## Done when\n- [ ] x\n",
        encoding="utf-8",
    )
    worker = Worker("test", "small")

    recs = inventory_ready(plans, worker)
    rec = recs[0]

    assert rec.priority == "P3"
    assert rec.preferred == "small"
    assert rec.agent_assignable is True
    assert rec.fit is Fit.GOOD


def test_release_affinity_breaks_tie_within_same_priority_and_value(tmp_path):
    """Two P2/medium plans, one tagged into a 90%-complete release, one
    untagged -> the tagged one sorts first (soft tiebreak, see plan_sort_key)."""
    plans = _tree(tmp_path)
    _release_file(plans, "near-done", status="open")
    # 9/10 members already completed -> 90% complete.
    for i in range(9):
        _plan(plans / "completed" / f"done{i}.md", release="near-done")
    _plan(plans / "features" / "aaa-untagged.md", value="medium", priority="P2", preferred="mid")
    _plan(
        plans / "features" / "zzz-tagged.md",
        value="medium",
        priority="P2",
        preferred="mid",
        release="near-done",
    )
    worker = Worker("test", "mid")
    recs = inventory_ready(plans, worker)
    rels = [r.rel for r in recs]
    assert rels.index("features/zzz-tagged.md") < rels.index("features/aaa-untagged.md")


def test_release_affinity_never_crosses_priority_boundary(tmp_path):
    """A P1 plan with no Release: still beats a P2 plan in a 100%-complete
    release -- the tiebreak only applies within the same lane+priority+value."""
    plans = _tree(tmp_path)
    _release_file(plans, "all-done", status="open")
    _plan(plans / "completed" / "done0.md", release="all-done")
    _plan(
        plans / "features" / "p2-complete-release.md",
        value="high",
        priority="P2",
        preferred="mid",
        release="all-done",
    )
    _plan(
        plans / "features" / "p1-no-release.md",
        value="high",
        priority="P1",
        preferred="mid",
    )
    worker = Worker("test", "mid")
    recs = inventory_ready(plans, worker)
    assert recs[0].rel == "features/p1-no-release.md"


def test_release_affinity_absent_reproduces_identical_ordering(tmp_path):
    """No .plans/.releases/ files and no plan Release: headers at all ->
    ordering is unchanged from before this tiebreak existed."""
    plans = _tree(tmp_path)
    _plan(plans / "features" / "low.md", value="low", preferred="mid")
    _plan(plans / "features" / "high.md", value="high", preferred="mid")
    _plan(plans / "bugs" / "zzz.md", value="low", preferred="mid")
    worker = Worker("test", "mid")
    recs = inventory_ready(plans, worker)
    assert [r.rel for r in recs] == [
        "bugs/zzz.md",
        "features/high.md",
        "features/low.md",
    ]


def test_barely_started_release_does_not_beat_untagged_plan(tmp_path):
    """A release only 10% complete stays worse than the neutral bias an
    untagged plan gets -- this is a soft nudge toward *close-to-done*
    releases, not "any tagged plan wins.\""""
    plans = _tree(tmp_path)
    _release_file(plans, "barely-started", status="open")
    _plan(plans / "completed" / "done0.md", release="barely-started")
    for i in range(9):
        _plan(plans / "features" / f"pending{i}.md", release="barely-started", value="medium", priority="P3")
    _plan(
        plans / "features" / "zzz-tagged.md",
        value="medium",
        priority="P2",
        preferred="mid",
        release="barely-started",
    )
    _plan(plans / "features" / "aaa-untagged.md", value="medium", priority="P2", preferred="mid")
    worker = Worker("test", "mid")
    recs = inventory_ready(plans, worker)
    p2 = [r.rel for r in recs if r.rel in {"features/zzz-tagged.md", "features/aaa-untagged.md"}]
    assert p2 == ["features/aaa-untagged.md", "features/zzz-tagged.md"]


def test_unknown_release_slug_is_neutral_not_demoted(tmp_path):
    """A plan whose `Release:` names no `.releases/` file (typically a typo)
    must sort *neutrally*, not behind every equal-priority peer.

    Regression for MED-1: `_release_completion_map` filtered only on
    `info.total > 0`. An orphan slug with one incomplete member is a real
    `0/1 = 0.0` fraction, which sorted its plan last — silently demoting a
    plan for a typo. The `file_exists` guard leaves it on
    NEUTRAL_RELEASE_BIAS instead.
    """
    plans = _tree(tmp_path)
    # No _release_file() call: "ghost" is an orphan slug with no release file.
    _plan(
        plans / "features" / "aaa-orphan.md",
        value="medium",
        priority="P2",
        preferred="mid",
        release="ghost",
    )
    _plan(plans / "features" / "zzz-untagged.md", value="medium", priority="P2", preferred="mid")
    worker = Worker("test", "mid")
    rels = [r.rel for r in inventory_ready(plans, worker)]
    # Neutral on both sides -> the filename tiebreak decides, so the orphan
    # (aaa-) comes first. Before the fix it sorted last despite that.
    assert rels.index("features/aaa-orphan.md") < rels.index("features/zzz-untagged.md")


def test_depends_detail_ignores_prose_labels():
    text = (
        "- **Depends on:** alpha\n\n## Depends on (detail)\n"
        "- `beta` — blocks us\n- gamma — also\n- delta (soon)\n- epsilon\n"
        "- zeta-one must land first\n- eta-two [P1]\n- theta-three → next\n"
        "- Soft coord: `iota` is related\n- Also see the kappa notes\n- Note: later\n"
    )

    assert ps.parse_depends_on(text) == [
        "alpha", "beta", "gamma", "delta", "epsilon", "zeta-one", "eta-two", "theta-three",
    ]


def test_next_skips_a_slug_held_in_two_lanes(tmp_path):
    plans = _tree(tmp_path)
    _plan(plans / "bugs" / "dup.md", priority="P1")
    _plan(plans / "drafts" / "dup.md")
    _plan(plans / "bugs" / "other.md", priority="P2")

    rec = select_one(plans, Worker("mid", "mid"), no_fit_check=True)

    assert rec is not None and rec.rel == "bugs/other.md"


def test_next_claim_cli_skips_the_duplicated_slug(tmp_path, capsys):
    plans = _tree(tmp_path)
    _plan(plans / "bugs" / "dup.md", priority="P1")
    _plan(plans / "review-needed" / "dup.md")
    _plan(plans / "bugs" / "other.md", priority="P2")

    code = ps._next_main(["--next", "--claim", "--no-fit-check", "--root", str(tmp_path),
                          "--agent-id", "t1"])

    assert code == 0
    assert (plans / "in-progress" / "other.md").exists()
    assert (plans / "bugs" / "dup.md").exists()


def test_claim_and_move_refuses_a_duplicated_slug(tmp_path):
    import pytest
    from plan_lease import ClaimError

    plans = _tree(tmp_path)
    _plan(plans / "bugs" / "dup.md")
    _plan(plans / "completed" / "dup.md")

    with pytest.raises(ClaimError, match="completed/"):
        claim_and_move(plans, "bugs/dup.md", "t1")
    assert (plans / "bugs" / "dup.md").exists()
