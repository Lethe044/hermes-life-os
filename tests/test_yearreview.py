"""The year review."""

from __future__ import annotations

from datetime import datetime

import pytest


def seed_year(p):
    d = p.dispatch_tool
    p.set_now(datetime(2026, 3, 2, 9, 0))
    d("add_task", {"text": "File taxes"})
    d("complete_task", {"task": "taxes"})
    d("add_priority", {"text": "Call the bank"})
    d("complete_priority", {"priority": "bank"})
    d("add_project", {"name": "Garden"})
    d("update_project", {"project": "garden", "fields": {"status": "done"}})
    d("add_library_item", {"title": "Dune", "kind": "book", "status": "done"})
    d("update_library_item", {"item": "dune", "fields": {"rating": 5}})
    d("add_trip", {"name": "Spring", "destination": "Lisbon", "start": "2026-04-01", "end": "2026-04-05"})
    d("log_win", {"text": "Gave a talk"})
    d("add_skill", {"name": "Piano"})
    d("log_practice", {"skill": "piano", "minutes": 90})
    d("add_wish", {"name": "Drone", "price": 300, "wait_days": 0})
    d("decide_wish", {"wish": "drone", "decision": "skipped"})
    d("add_subscription", {"name": "Stream", "amount": 10})
    d("cancel_subscription", {"subscription": "stream"})
    d("add_decision", {"title": "Change jobs", "choice": "stay", "confidence": 6, "review": "2026-03-10"})
    d("review_decision", {"decision": "jobs", "outcome": "fine", "rating": 4, "lessons": "Talk to people first."})
    d("add_time_capsule", {"message": "hi", "open_on": "2027-01-01"})
    p.set_now(datetime(2026, 12, 3, 9, 0))


def test_default_year_follows_the_month(planner):
    import yearreview
    assert yearreview.default_year() == 2025          # the fixture is in October
    planner.set_now(datetime(2026, 11, 1, 9, 0))
    assert yearreview.default_year() == 2026


def test_facts_from_every_corner(planner):
    seed_year(planner)
    out = planner.dispatch_tool("start_year_review", {})
    assert out.startswith("Year in review: 2026")
    for line in ("- 1 task done, 1 top priority, busiest March", "- Projects finished: Garden",
                 "- Finished: 1 book (favourites: Dune)", "- Trips: Lisbon", "- 2 wins logged, such as:",
                 "- Practice: Piano 1.5 h", "- Decisions: 1 written down, 1 reviewed, average outcome 4.0/5",
                 "- Buy waiting list: 1 skipped, 300.00 not spent, 0 bought",
                 "- Subscriptions cancelled: Stream (10.00/month less)", "- Time capsules: 1 written, 1 open in 2027",
                 "3. One word for 2027?"):
        assert line in out, line


def test_other_years_stay_out(planner):
    seed_year(planner)
    out = planner.dispatch_tool("start_year_review", {"year": 2025})
    assert "Not much was logged in Hermes this year" in out and "Dune" not in out


@pytest.mark.parametrize("year", [1999, 2027, "x", True, 2025.5])
def test_bad_year(planner, year):
    assert planner.dispatch_tool("start_year_review", {"year": year}).startswith("Cannot start the year review")


def test_save_sets_next_years_intentions_and_replaces(planner):
    import storage
    d = planner.dispatch_tool
    out = d("save_year_review", {"year": 2025, "highlights": "Moved", "lessons": "Ask early.", "word": "Steady",
                                 "intentions": ["Walk daily", "Read more"], "rating": 4})
    assert out == ("Year review for 2025 saved. 2 intentions set for 2026: Walk daily; Read more. "
                   "Turn the lessons into principles with harvest_lessons.")
    assert [i["text"] for i in storage.load_intentions() if i["year"] == 2026] == ["Walk daily", "Read more"]
    out = d("save_year_review", {"year": 2025, "word": "Calm", "intentions": "Walk daily; Cook"})
    assert "1 intention set for 2026: Cook. Already there or over the limit: Walk daily." in out
    assert len(storage.load_yearreviews()) == 1
    assert d("get_year_reviews", {}).startswith("2025 - word for 2026: Calm (saved 2026-10-13)")


@pytest.mark.parametrize("bad", [{}, {"rating": 6}, {"rating": 0}, {"word": "x" * 31}, {"intentions": ["a"] * 1 + ["b", "c", "d", "e", "f"]},
                                 {"intentions": 5}, {"year": 2030, "word": "x"}])
def test_bad_save(planner, bad):
    import storage
    assert planner.dispatch_tool("save_year_review", {"year": 2025, **bad} if "year" not in bad else bad).startswith("Year review not saved")
    assert storage.load_yearreviews() == []


def test_list_and_delete(planner):
    d = planner.dispatch_tool
    assert d("get_year_reviews", {}).startswith("No year reviews yet")
    d("save_year_review", {"year": 2024, "rating": 3})
    d("save_year_review", {"year": 2025, "rating": 5})
    assert d("get_year_reviews", {}).index("2025") < d("get_year_reviews", {}).index("2024")
    assert d("delete_year_review", {"year": "2024"}) == "Deleted the year review for 2024."
    assert d("delete_year_review", {"year": 2023}).startswith("Year review not deleted")
