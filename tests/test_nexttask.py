"""What should I do now."""

from __future__ import annotations

import pytest


def task(p, text, **kw):
    p.dispatch_tool("add_task", {"text": text, **kw})


def pick(p, **kw):
    return p.dispatch_tool("suggest_next_task", kw)


def test_nothing_to_do(planner):
    assert pick(planner).startswith("No open tasks or priorities")


def test_overdue_beats_due_later(planner):
    task(planner, "Later", due="2026-10-20")
    task(planner, "Late bill", due="2026-10-10", minutes=15)
    out = pick(planner)
    assert out.startswith("Do this now: Late bill (~15 min) [task id=")
    assert "Why: overdue 3 days." in out and "Or: Later (~30 min)" in out


def test_todays_priority_wins(planner):
    task(planner, "Late bill", due="2026-10-10")
    task(planner, "Write report", minutes=90)
    planner.dispatch_tool("add_priority", {"task": "report"})
    assert pick(planner).startswith("Do this now: Write report (~90 min)")
    assert "one of today's priorities" in pick(planner)


def test_free_text_priority(planner):
    planner.dispatch_tool("add_priority", {"text": "Call mum"})
    assert pick(planner).startswith("Do this now: Call mum [priority id=")


def test_minutes_filter_and_nothing_fits(planner):
    task(planner, "Big", minutes=120, priority="high")
    task(planner, "Small", minutes=10)
    out = pick(planner, minutes=30)
    assert out.startswith("Do this now: Small") and "Based on: 30 minutes, 1 task too long for that." in out
    task(planner, "Medium", minutes=60)
    planner.dispatch_tool("delete_task", {"task": "small"})
    assert pick(planner, minutes=20).startswith("Nothing fits in 20 minutes. The shortest open task is 'Medium' (~60 min)")


def test_energy_changes_the_pick(planner):
    task(planner, "Quick email", minutes=10)
    task(planner, "Deep design", minutes=120)
    assert pick(planner, energy="tired").startswith("Do this now: Quick email")
    assert pick(planner, energy="high").startswith("Do this now: Deep design")
    assert "high energy" in pick(planner, energy="high")


def test_read_only(planner):
    import storage
    task(planner, "A")
    before = storage.load_tasks()
    pick(planner, minutes=60, energy="low")
    assert storage.load_tasks() == before


@pytest.mark.parametrize("bad", [{"minutes": 4}, {"minutes": 601}, {"minutes": "x"}, {"minutes": True}, {"energy": "zz"}])
def test_bad_input(planner, bad):
    assert pick(planner, **bad).startswith("Cannot suggest a task")


def test_broken_priorities_do_not_block(planner, monkeypatch):
    import priorities
    monkeypatch.setattr(priorities, "open_today", lambda: 1 / 0)
    task(planner, "A")
    assert pick(planner).startswith("Do this now: A")
