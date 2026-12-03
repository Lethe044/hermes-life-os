"""Tasks that have been sitting."""

from __future__ import annotations

from datetime import datetime

import pytest


def seed(p):
    d = p.dispatch_tool
    p.set_now(datetime(2026, 8, 1, 9, 0))
    d("add_task", {"text": "Sort photos"})
    d("add_task", {"text": "Old bill", "due": "2026-08-05"})
    d("add_task", {"text": "Future thing", "due": "2026-12-01"})
    d("add_task", {"text": "Water plants", "repeat": "weekly"})
    d("add_task", {"text": "Finished"})
    d("complete_task", {"task": "finished"})
    p.set_now(datetime(2026, 10, 13, 9, 0))
    d("add_task", {"text": "Fresh idea"})


def test_lists_only_the_stale_ones_oldest_first(planner):
    seed(planner)
    out = planner.dispatch_tool("get_stale_tasks", {})
    assert out.startswith("2 stale tasks (30 days or more):")
    assert out.index("Sort photos (no date, added 73 days ago)") < out.index("Old bill (overdue 69 days)")
    for name in ("Future thing", "Water plants", "Finished", "Fresh idea"):
        assert name not in out
    assert "delete_task(task=" in out and "update_task(task=" in out


def test_it_changes_nothing(planner):
    import storage
    seed(planner)
    before = storage.load_tasks()
    planner.dispatch_tool("get_stale_tasks", {})
    assert storage.load_tasks() == before


def test_days_and_limit(planner):
    seed(planner)
    d = planner.dispatch_tool
    assert d("get_stale_tasks", {"days": 70}).startswith("1 stale task ")
    assert "... and 1 more" in d("get_stale_tasks", {"limit": 1})
    assert d("get_stale_tasks", {"days": 100}).startswith("No stale tasks")


def test_looks_past_the_first_two_hundred_tasks(planner):
    import storage
    storage.save_tasks([{"id": f"t{i}", "text": f"t{i}", "created": "2026-01-01", "done": False} for i in range(250)])
    assert planner.dispatch_tool("get_stale_tasks", {}).startswith("250 stale tasks")


@pytest.mark.parametrize("bad", [{"days": 1}, {"days": "x"}, {"limit": 0}, {"limit": 51}, {"days": True}])
def test_bad_input(planner, bad):
    assert planner.dispatch_tool("get_stale_tasks", bad).startswith("Cannot list stale tasks")


def test_the_suggested_call_works(planner):
    import storage
    seed(planner)
    tid = next(t["id"] for t in storage.load_tasks() if t["text"] == "Sort photos")
    assert "Task" in planner.dispatch_tool("update_task", {"task": tid, "fields": {"due": "tomorrow"}})
    assert "Sort photos" not in planner.dispatch_tool("get_stale_tasks", {})
