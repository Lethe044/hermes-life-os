"""The wins journal."""

from __future__ import annotations

import pytest


def log(p, text="Shipped the login page", **kw):
    return p.dispatch_tool("log_win", {"text": text, **kw})


def test_log_and_list_by_month_with_tags(planner):
    assert log(planner, tags=["work", "#Code"]).startswith("Win logged for today: Shipped the login page [id=")
    log(planner, "Ran 10 km", tags="health", date="2026-09-20")
    out = planner.dispatch_tool("get_wins", {"days": 60})
    assert out.startswith("2 wins in the last 60 days:")
    assert out.index("October 2026:") < out.index("Shipped") < out.index("September 2026:") < out.index("Ran 10 km")
    assert "#work #code" in out and "Most common tags: code (1), health (1), work (1)" in out


def test_window_and_tag_filter(planner):
    log(planner, tags=["work"])
    log(planner, "Old one", date="2026-08-01")
    d = planner.dispatch_tool
    assert "Old one" not in d("get_wins", {})
    assert d("get_wins", {"tag": "#WORK"}).startswith("1 win in the last 30 days tagged work:")
    assert d("get_wins", {"tag": "nope"}).startswith("No wins in the last 30 days tagged nope")


@pytest.mark.parametrize("bad", [{"text": ""}, {"text": "x" * 201}, {"text": "x", "date": "2026-10-20"},
                                 {"text": "x", "date": "2025-01-01"}, {"text": "x", "tags": 5}, {"text": 7}])
def test_bad_input_logs_nothing(planner, bad):
    import storage
    assert planner.dispatch_tool("log_win", bad).startswith("Win not logged")
    assert storage.load_wins() == []


@pytest.mark.parametrize("days", [0, 3651, "x", True, 1.5])
def test_bad_window(planner, days):
    assert planner.dispatch_tool("get_wins", {"days": days}).startswith("Cannot show wins")


def test_weekly_review_shows_the_wins(planner):
    log(planner)
    assert "- Wins logged: 1 (e.g. Shipped the login page)" in planner.dispatch_tool("start_weekly_review", {})


def test_delete_and_junk_rows(planner):
    import storage
    log(planner)
    assert planner.dispatch_tool("delete_win", {"win": "login"}) == "Deleted win: Shipped the login page."
    storage.save_wins([{"id": "a", "text": "x", "date": "bad"}, 3, {"id": "b", "text": "y", "date": "2026-10-13", "tags": "no"}])
    assert planner.dispatch_tool("get_wins", {}).startswith("No wins")
