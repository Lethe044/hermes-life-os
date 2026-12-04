"""The personal playbook and harvesting lessons."""

from __future__ import annotations

import pytest


def add(p, text="Sleep on big decisions", **kw):
    return p.dispatch_tool("add_principle", {"text": text, **kw})


def test_add_list_and_search(planner):
    d = planner.dispatch_tool
    assert add(planner, tags=["Decisions"]).startswith("Added to your playbook: Sleep on big decisions [id=")
    add(planner, "No meeting without an agenda", tags=["work"])
    assert "already in your playbook" in add(planner, "sleep on BIG decisions!")
    out = d("get_playbook", {})
    assert out.startswith("Your playbook (2 principles):\n1. Sleep on big decisions #decisions")
    assert "agenda" in d("get_playbook", {"query": "meeting"}) and "Sleep" not in d("get_playbook", {"query": "meeting"})
    assert "Sleep" in d("get_playbook", {"tag": "#decisions"})
    assert d("get_playbook", {"query": "zzz"}) == "Nothing in your playbook matches."
    assert d("get_playbook", {"query": 5}).startswith("Cannot show the playbook")


def test_empty_and_bad(planner):
    import storage
    assert planner.dispatch_tool("get_playbook", {}).startswith("Your playbook is empty")
    for bad in ({"text": ""}, {"text": "x" * 301}, {"text": "x", "tags": 3}, {"text": "x", "source": "y" * 41}):
        assert planner.dispatch_tool("add_principle", bad).startswith("Principle not added")
    assert storage.load_principles() == []


def test_principle_of_the_day_rotates(planner):
    from datetime import datetime
    d = planner.dispatch_tool
    add(planner, "One")
    add(planner, "Two")
    first = d("get_today_agenda", {})
    planner.set_now(datetime(2026, 10, 14, 9, 0))
    second = d("get_today_agenda", {})
    assert "Principle of the day:" in first and {"One", "Two"} == {
        next(l.strip() for l in t.splitlines()[t.splitlines().index("Principle of the day:") + 1:][:1]) for t in (first, second)}


def test_harvest_finds_lessons_and_hides_kept_ones(planner):
    import storage
    d = planner.dispatch_tool
    d("add_decision", {"title": "Change jobs", "choice": "stay"})
    d("review_decision", {"decision": "jobs", "outcome": "fine", "rating": 4, "lessons": "Talk to people first."})
    d("save_weekly_review", {"lessons": "Mornings are for deep work."})
    d("save_year_review", {"year": 2025, "lessons": "Ask for help early."})
    storage.save_experiments([{"id": "e1", "name": "No coffee", "metric": "sleep", "change": "Skipping coffee", "status": "done",
                               "concluded": "2026-10-01", "result": {"verdict": "better"}},
                              {"id": "e2", "name": "Late run", "metric": "sleep", "status": "done", "concluded": "2026-10-02",
                               "result": {"verdict": "no clear effect"}}])
    out = d("harvest_lessons", {})
    assert out.startswith("4 lessons not yet in your playbook (last 365 days):")
    for bit in ("Talk to people first. (decision 'Change jobs'", "Mornings are for deep work. (weekly review of 2026-10-12",
                "Ask for help early. (year review 2025", "Skipping coffee helps my sleep. (experiment 'No coffee' (better)",
                "source='year:2025'"):
        assert bit in out, bit
    assert "Late run" not in out
    add(planner, "Ask for help early", source="year:2025")
    add(planner, "talk to people first")
    out = d("harvest_lessons", {})
    assert out.startswith("2 lessons") and "Ask for help" not in out and "Talk to people" not in out


def test_harvest_window_and_empty(planner):
    d = planner.dispatch_tool
    assert d("harvest_lessons", {}).startswith("No new lessons in the last 365 days")
    for days in (6, 3651, "x", True):
        assert d("harvest_lessons", {"days": days}).startswith("Cannot harvest lessons")


def test_delete(planner):
    add(planner)
    assert planner.dispatch_tool("delete_principle", {"principle": "sleep"}) == "Removed from your playbook: Sleep on big decisions."
