"""Closing the day."""

from __future__ import annotations

from datetime import datetime

import pytest


def seed(p):
    d = p.dispatch_tool
    d("add_task", {"text": "Write report", "due": "today", "minutes": 60})
    d("add_task", {"text": "Pay rent", "due": "2026-10-10"})
    d("add_task", {"text": "Water plants", "due": "today", "repeat": "weekly"})
    d("add_task", {"text": "Buy milk", "due": "today"})
    d("add_task", {"text": "Email Sam", "due": "today"})
    d("complete_task", {"task": "sam"})
    d("add_task", {"text": "Call dentist", "due": "tomorrow"})
    d("add_priority", {"task": "report"})
    d("add_priority", {"text": "Gym"})
    d("log_win", {"text": "Fixed the bug"})
    d("add_time_block", {"title": "Deep work", "start": "10:00", "end": "11:00"})


def test_start_shows_done_open_and_tomorrow(planner):
    seed(planner)
    out = planner.dispatch_tool("start_shutdown", {})
    assert out.startswith("Closing 2026-10-13\n\nDone today:\n- 1 task: Email Sam\n- Wins: Fixed the bug")
    assert "- Priorities: Write report; Gym" in out
    assert "- Due today: Water plants; Buy milk" in out and "Write report" not in out.split("Due today:")[1].split("\n")[0]
    assert "- Overdue: 1 task" in out and "- Time blocks not done: Deep work" in out
    assert "Tomorrow:\n- Task: Call dentist" in out
    assert "moves the 4 open items to tomorrow" in out


def test_start_on_an_empty_day(planner):
    out = planner.dispatch_tool("start_shutdown", {})
    assert "- Nothing logged as done. Rest days count too." in out and "- Nothing. A clean finish." in out
    assert "- Nothing with a date yet." in out


def test_close_moves_carries_adds_and_logs(planner):
    import storage
    d = planner.dispatch_tool
    seed(planner)
    out = d("close_day", {"tomorrow_priorities": ["Call dentist"], "win": "Shipped", "note": "Long day"})
    assert "Moved to tomorrow: Buy milk; Write report." in out
    assert "Priorities carried over: Write report; Gym." in out and "Tomorrow's priorities: Call dentist." in out
    assert "Win logged: Shipped." in out
    due = {t["text"]: t.get("due") for t in storage.load_tasks() if not t.get("done")}
    assert due["Write report"] == due["Buy milk"] == "2026-10-14"
    assert due["Pay rent"] == "2026-10-10" and due["Water plants"] == "2026-10-13"   # overdue and repeating stay
    assert [p["text"] for p in storage.load_priorities() if p["date"] == "2026-10-14"] == ["Write report", "Gym", "Call dentist"]
    row = storage.load_shutdowns()[0]
    assert (row["date"], row["done"], row["note"], row["closed_at"]) == ("2026-10-13", 1, "Long day", "09:00")


def test_close_with_overdue_and_without_roll_over(planner):
    import storage
    d = planner.dispatch_tool
    seed(planner)
    d("close_day", {"roll_over": False})
    assert {t["text"]: t.get("due") for t in storage.load_tasks()}["Buy milk"] == "2026-10-13"
    d("close_day", {"include_overdue": True})
    assert {t["text"]: t.get("due") for t in storage.load_tasks()}["Pay rent"] == "2026-10-14"
    assert len(storage.load_shutdowns()) == 1


def test_too_many_priorities_are_reported(planner):
    d = planner.dispatch_tool
    seed(planner)
    out = d("close_day", {"tomorrow_priorities": ["A", "B"]})
    assert "Tomorrow's priorities: A." in out and "Not added: B" in out


@pytest.mark.parametrize("bad", [{"roll_over": "yes"}, {"include_overdue": 1}, {"tomorrow_priorities": ["a", "b", "c", "d"]},
                                 {"tomorrow_priorities": 5}, {"win": "x" * 201}, {"note": "x" * 301}])
def test_bad_input_changes_nothing(planner, bad):
    import storage
    seed(planner)
    before = (storage.load_tasks(), storage.load_priorities())
    assert planner.dispatch_tool("close_day", bad).startswith("Day not closed")
    assert (storage.load_tasks(), storage.load_priorities()) == before and storage.load_shutdowns() == []


def test_history_streak_and_slipping(planner):
    import storage
    d = planner.dispatch_tool
    d("add_task", {"text": "Clean garage", "due": "today"})
    for day in (13, 14, 15, 16):
        planner.set_now(datetime(2026, 10, day, 21, 0))
        d("close_day", {"note": f"day {day}" if day == 16 else ""})
    out = d("get_shutdowns", {})
    assert out.startswith("Closed 4 of the last 30 days, 4-day streak; 0.0 tasks done on a closed day.")
    assert "- Clean garage (moved 4 times)" in out and "split it into a first step" in out
    assert "- 2026-10-16: day 16" in out
    d("complete_task", {"task": "garage"})
    assert "Clean garage" not in d("get_shutdowns", {})
    assert storage.load_shutdowns()[0]["rolled"]


def test_history_empty_and_bad(planner):
    assert planner.dispatch_tool("get_shutdowns", {}).startswith("No closed days in the last 30 days")
    for days in (0, 366, "x", True):
        assert planner.dispatch_tool("get_shutdowns", {"days": days}).startswith("Cannot show shutdowns")


def test_evening_nudge(planner):
    import nudges
    d = planner.dispatch_tool
    seed(planner)
    assert not any("close the day" in n for n in nudges._planner_nudges())
    planner.set_now(datetime(2026, 10, 13, 20, 0))
    assert any("Time to close the day" in n for n in nudges._planner_nudges())
    d("close_day", {})
    assert not any("close the day" in n for n in nudges._planner_nudges())


def test_priority_nudge_plural_is_right(planner):
    import nudges
    planner.dispatch_tool("add_priority", {"text": "A"})
    planner.dispatch_tool("add_priority", {"text": "B"})
    planner.set_now(datetime(2026, 10, 13, 16, 0))
    assert any("2 priorities still open today" in n for n in nudges._planner_nudges())
