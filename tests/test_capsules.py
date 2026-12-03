"""Letters to the future self."""

from __future__ import annotations

from datetime import datetime

import pytest

SECRET = "zanzibar plan\nsecond line"


def add(p, open_on="in 6 months", **kw):
    return p.dispatch_tool("add_time_capsule", {"message": SECRET, "open_on": open_on, "title": "To me", **kw})


@pytest.mark.parametrize("text,day", [("in 6 months", "2027-04-13"), ("in 1 year", "2027-10-13"), ("in 2 weeks", "2026-10-27"),
                                      ("tomorrow", "2026-10-14"), ("2030-01-01", "2030-01-01")])
def test_opening_dates(planner, text, day):
    assert f"sealed until {day}" in add(planner, text)


@pytest.mark.parametrize("text", ["today", "2026-10-13", "2020-01-01", "in 0 days", "in 51 years", "in 9999 years",
                                  "2100-01-01", "", "someday", None, 5])
def test_bad_opening_dates_add_nothing(planner, text):
    import storage
    assert add(planner, text).startswith("Time capsule not added")
    assert storage.load_capsules() == []


def test_sealed_text_never_surfaces(planner):
    import nudges
    d = planner.dispatch_tool
    outputs = [add(planner), d("get_time_capsules", {}), d("open_time_capsule", {"capsule": "to me"}),
               d("search_everything", {"query": "zanzibar"}), d("search_everything", {"query": "To me"}),
               d("get_today_agenda", {}), d("get_week_ahead", {}), d("get_repair_suggestions", {}),
               str(nudges._planner_nudges()), d("delete_time_capsule", {"capsule": "to me"}), d("get_trash", {}),
               d("restore_deleted", {"item": "to me"})]
    assert not [o for o in outputs if "second line" in o]
    assert "sealed until 2027-04-13" in outputs[2]


def test_opens_on_the_day_with_line_breaks(planner):
    import nudges, storage
    d = planner.dispatch_tool
    add(planner, "in 1 day")
    planner.set_now(datetime(2026, 10, 14, 9, 0))
    assert "ready to open" in d("get_time_capsules", {})
    assert "Time capsules:" in d("get_today_agenda", {})
    assert any("ready to open" in n for n in nudges._planner_nudges())
    assert SECRET in d("open_time_capsule", {"capsule": "to me"})
    assert storage.load_capsules()[0]["opened"] == "2026-10-14"
    assert "opened 2026-10-14" in d("get_time_capsules", {})
    assert "Time capsules:" not in d("get_today_agenda", {})


def test_default_title_and_limits(planner):
    import capsules
    d = planner.dispatch_tool
    assert "Letter from 2026-10-13" in d("add_time_capsule", {"message": "hi", "open_on": "tomorrow"})
    long = "x" * (capsules.MAX_MESSAGE + 1)
    assert "at most" in d("add_time_capsule", {"message": long, "open_on": "tomorrow"})
    assert "empty" in d("add_time_capsule", {"message": "  ", "open_on": "tomorrow"})


def test_junk_rows_are_ignored(planner):
    import storage
    storage.save_capsules([{"id": "a", "title": "x"}, "junk"])
    assert planner.dispatch_tool("get_time_capsules", {}).startswith("No time capsules yet")
    assert planner.dispatch_tool("open_time_capsule", {"capsule": "x"}).startswith("Not opened")


def test_titles_stay_unique(planner):
    d = planner.dispatch_tool
    add(planner)
    assert "already a time capsule" in add(planner)
    d("add_time_capsule", {"message": "a", "open_on": "tomorrow"})
    assert "Letter from 2026-10-13 (2)" in d("add_time_capsule", {"message": "b", "open_on": "tomorrow"})
