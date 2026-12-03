"""The buy waiting list."""

from __future__ import annotations

from datetime import datetime

import pytest


def add(p, **kw):
    return p.dispatch_tool("add_wish", {"name": "Camera", "price": 500, **kw})


def test_add_shows_the_wait(planner):
    assert "wait until 2026-10-27 (in 14 days)" in add(planner, reason="holiday photos")
    out = planner.dispatch_tool("get_wishes", {})
    assert "1 item, 500.00 waiting" in out and "holiday photos" in out


def test_ready_after_the_wait_and_shown_in_agenda_and_nudges(planner):
    import nudges
    add(planner, wait_days=3)
    assert planner.dispatch_tool("get_wishes", {"filter": "ready"}) == "Nothing is ready to decide."
    planner.set_now(datetime(2026, 10, 16, 9, 0))
    assert "ready to decide" in planner.dispatch_tool("get_wishes", {"filter": "ready"})
    assert "Ready to decide:" in planner.dispatch_tool("get_today_agenda", {})
    assert any("Camera" in n for n in nudges._planner_nudges())


def test_skip_counts_money_not_spent(planner):
    import storage
    add(planner)
    out = planner.dispatch_tool("decide_wish", {"wish": "cam", "decision": "skipped"})
    assert "14 days before the wait ended" in out and "500.00 not spent" in out
    assert "500.00 not spent" in planner.dispatch_tool("get_wishes", {})
    assert storage.load_spending() == []


def test_buying_logs_the_expense_with_the_paid_price(planner):
    import storage
    add(planner, wait_days=0, category="Hobby")
    out = planner.dispatch_tool("decide_wish", {"wish": "camera", "decision": "bought", "price": 450})
    assert out.startswith("Marked 'Camera' as bought.") and "Expense logged: 450.0" in out
    row = storage.load_spending()[0]
    assert (row["amount"], row["category"], row["notes"]) == (450.0, "hobby", "Camera")
    assert "for 450.00" in planner.dispatch_tool("get_wishes", {"filter": "decided"})


@pytest.mark.parametrize("extra", [{"log_expense": False}, {"log_expense": "false"}])
def test_buying_without_logging(planner, extra):
    import storage
    add(planner)
    planner.dispatch_tool("decide_wish", {"wish": "camera", "decision": "bought", **extra})
    assert storage.load_spending() == []


def test_decide_once_then_reopen(planner):
    add(planner)
    planner.dispatch_tool("decide_wish", {"wish": "camera", "decision": "skip"})
    assert "already decided" in planner.dispatch_tool("decide_wish", {"wish": "camera", "decision": "bought"})
    assert "wait until" in planner.dispatch_tool("update_wish", {"wish": "camera", "fields": {"status": "waiting"}})


def test_a_waiting_entry_wins_over_a_decided_one(planner):
    add(planner)
    planner.dispatch_tool("decide_wish", {"wish": "camera", "decision": "skipped"})
    add(planner)
    assert planner.dispatch_tool("decide_wish", {"wish": "camera", "decision": "skipped"}).startswith("Skipped")


def test_duplicates_are_refused_also_by_rename_and_reopen(planner):
    d = planner.dispatch_tool
    add(planner)
    assert "already on the waiting list" in add(planner)
    d("add_wish", {"name": "Lens"})
    assert "already on" in d("update_wish", {"wish": "lens", "fields": {"name": "camera"}})
    first = d("get_wishes", {})
    assert "Lens" in first and "Camera" in first


@pytest.mark.parametrize("bad", [{"price": 0}, {"price": -1}, {"price": "abc"}, {"price": float("inf")}, {"price": True},
                                 {"price": 0.001}, {"wait_days": -1}, {"wait_days": 366}, {"wait_days": 1.5},
                                 {"wait_days": float("nan")}, {"name": ""}])
def test_bad_input_adds_nothing(planner, bad):
    import storage
    assert planner.dispatch_tool("add_wish", {"name": "X", **bad}).startswith("Item not added")
    assert storage.load_wishes() == []


def test_junk_rows_are_ignored_and_empty_states(planner):
    import storage
    storage.save_wishes([{"id": "a", "name": "x"}, "junk", {"id": "b", "name": "y", "status": "waiting", "added": "no"}])
    d = planner.dispatch_tool
    assert d("get_wishes", {}).startswith("Nothing is waiting")
    assert d("get_wishes", {"filter": "all"}).startswith("The waiting list is empty")
    assert d("get_wishes", {"filter": "zzz"}).startswith("Cannot show")


def test_week_ahead_lists_the_decision_day(planner):
    add(planner, wait_days=2)
    assert "Decide: Camera" in planner.dispatch_tool("get_week_ahead", {})


def test_a_full_name_wins_over_a_waiting_partial_match(planner):
    import storage
    d = planner.dispatch_tool
    add(planner)
    d("decide_wish", {"wish": "camera", "decision": "skipped"})
    d("add_wish", {"name": "Camera bag"})
    assert "wait until" in d("update_wish", {"wish": "camera", "fields": {"status": "waiting"}})
    assert [r["status"] for r in storage.load_wishes()] == ["waiting", "waiting"]
