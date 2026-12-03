"""The energy audit."""

from __future__ import annotations

import pytest


def rate(p, activity, effect, **kw):
    return p.dispatch_tool("log_energy_activity", {"activity": activity, "effect": effect, **kw})


def test_rating_text(planner):
    assert rate(planner, "Team meeting", -1).startswith("Noted: Team meeting left you a bit drained (-1) [id=")
    assert "on 2026-10-10 left you charged (+2)" in rate(planner, "Run", "charged", date="2026-10-10")


@pytest.mark.parametrize("value,score", [("drained", -2), ("Draining", -1), ("neutral", 0), (" 1 ", 1), ("2", 2), (-2, -2), (2.0, 2)])
def test_effect_words_and_numbers(planner, value, score):
    import energyaudit
    assert energyaudit.parse_effect(value) == score


@pytest.mark.parametrize("bad", [3, -3, 1.5, "meh", True, None, [], "nan"])
def test_bad_effect_logs_nothing(planner, bad):
    import storage
    assert rate(planner, "x", bad).startswith("Not logged")
    assert storage.load_energy() == []


def test_audit_ranks_only_activities_rated_twice(planner):
    for activity, effect in (("Run", 2), ("run", 1), ("Email", -1), ("Email", -2), ("Lunch", 0), ("Lunch", 0), ("Nap", 2)):
        rate(planner, activity, effect)
    out = planner.dispatch_tool("get_energy_audit", {})
    assert out.startswith("Energy audit, last 30 days (7 ratings):")
    assert "Gives you energy:\n  - Run: +1.5 over 2 ratings" in out
    assert "Takes energy:\n  - Email: -1.5 over 2 ratings" in out
    assert "Neutral: Lunch" in out and "Rated once so far (needs 2): Nap" in out
    assert "Idea: after 'Email', plan some 'Run'." in out


def test_spelling_follows_the_first_rating(planner):
    import storage
    rate(planner, "Deep Work", 1)
    rate(planner, "deep work", 1)
    assert {r["activity"] for r in storage.load_energy()} == {"Deep Work"}


def test_old_ratings_fall_out_of_the_window(planner):
    rate(planner, "Run", 2, date="2026-08-01")
    rate(planner, "Run", 2, date="2026-08-02")
    assert planner.dispatch_tool("get_energy_audit", {}).startswith("No energy ratings in the last 30 days")
    assert "Run: +2.0" in planner.dispatch_tool("get_energy_audit", {"days": 90})


@pytest.mark.parametrize("days", [6, 366, "x", False])
def test_bad_window(planner, days):
    assert planner.dispatch_tool("get_energy_audit", {"days": days}).startswith("Cannot run the energy audit")


def test_delete_needs_an_id_when_ambiguous(planner):
    import storage
    rate(planner, "Run", 2)
    rate(planner, "Run", 1)
    assert "matches 2" in planner.dispatch_tool("delete_energy_entry", {"entry": "run"})
    rid = storage.load_energy()[0]["id"]
    assert planner.dispatch_tool("delete_energy_entry", {"entry": rid}).startswith("Deleted the rating of Run on 2026-10-13")
