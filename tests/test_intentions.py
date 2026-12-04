"""Intentions for the year with monthly check-ins."""

from __future__ import annotations

from datetime import datetime

import pytest


def setup(p, *texts):
    return p.dispatch_tool("set_intentions", {"intentions": list(texts or ("Walk daily", "Read more"))})


def test_set_skips_duplicates_and_limits(planner):
    assert setup(planner) == "Intentions for 2026: Walk daily; Read more."
    out = planner.dispatch_tool("set_intentions", {"intentions": "walk daily; A; B; C; D"})
    assert out == "Intentions for 2026: A; B; C. Not added (already there or over 5): walk daily; D."


@pytest.mark.parametrize("bad", [{"intentions": []}, {"intentions": 5}, {"intentions": ["a"] * 0 + ["1", "2", "3", "4", "5", "6"]},
                                 {"intentions": ["x"], "year": 2024}, {"intentions": ["x"], "year": 2028}, {"intentions": [""]}])
def test_bad_set(planner, bad):
    import storage
    assert planner.dispatch_tool("set_intentions", bad).startswith("Intentions not set")
    assert storage.load_intentions() == []


def test_check_in_this_month_and_again(planner):
    d = planner.dispatch_tool
    setup(planner)
    out = d("check_in_intention", {"intention": "walk", "rating": 4})
    assert out == "Checked in: 'Walk daily' 4/5 for 2026-10. Still to rate for 2026-10: Read more."
    assert d("check_in_intention", {"intention": "walk", "rating": "5", "note": "every day"}).startswith("Updated: 'Walk daily' 5/5")
    assert d("check_in_intention", {"intention": "read", "rating": 2}).endswith("for 2026-10.")


def test_first_week_rates_the_month_before(planner):
    setup(planner)
    planner.set_now(datetime(2026, 11, 3, 9, 0))
    assert "for 2026-10" in planner.dispatch_tool("check_in_intention", {"intention": "walk", "rating": 3})


def test_january_rates_last_years_intentions(planner):
    d = planner.dispatch_tool
    setup(planner)
    d("set_intentions", {"intentions": ["New thing"], "year": 2027})
    planner.set_now(datetime(2027, 1, 4, 9, 0))
    assert "for 2026-12" in d("check_in_intention", {"intention": "walk", "rating": 4})
    assert "no intentions for 2025" in d("check_in_intention", {"intention": "walk", "rating": 4, "month": "2025-05"})


@pytest.mark.parametrize("bad", [{"rating": 0}, {"rating": 6}, {"rating": 2.5}, {"rating": True},
                                 {"rating": 3, "month": "2026-11"}, {"rating": 3, "month": "2026-13"}, {"rating": 3, "month": "soon"}])
def test_bad_check_in(planner, bad):
    setup(planner)
    assert planner.dispatch_tool("check_in_intention", {"intention": "walk", **bad}).startswith("Not checked in")


def test_year_view_with_months(planner):
    d = planner.dispatch_tool
    setup(planner)
    d("check_in_intention", {"intention": "walk", "rating": 4, "month": "2026-02", "note": "cold"})
    d("check_in_intention", {"intention": "walk", "rating": 2, "month": "2026-10"})
    out = d("get_intentions", {})
    assert "Intentions for 2026 (months: J F M A M J J A S O):" in out
    assert "- Walk daily, average 3.0 [id=" in out and "    . 4 . . . . . . . 2" in out
    assert "    2026-10" not in out and "Not checked in for 2026-10 yet: Read more." in out
    assert d("get_intentions", {"year": 2027}).startswith("No intentions for 2027")


def test_nudge_and_agenda_in_the_first_week(planner):
    import nudges
    d = planner.dispatch_tool
    setup(planner)
    assert not any("check-in" in n for n in nudges._planner_nudges())
    planner.set_now(datetime(2026, 11, 2, 9, 0))
    assert any("how did October go for your 2 intentions" in n for n in nudges._planner_nudges())
    assert "Intentions:" in d("get_today_agenda", {})
    d("check_in_intention", {"intention": "walk", "rating": 4})
    d("check_in_intention", {"intention": "read", "rating": 4})
    assert "Intentions:" not in d("get_today_agenda", {})


def test_junk_checkins_are_ignored(planner):
    import storage
    setup(planner)
    rows = storage.load_intentions()
    rows[0]["checkins"] = {"2026-02": {"rating": 9}, "bad": {"rating": 3}, "2025-01": {"rating": 3}, "2026-03": "x",
                           "2026-04": {"rating": 5}}
    storage.save_intentions(rows)
    assert "average 5.0" in planner.dispatch_tool("get_intentions", {})
