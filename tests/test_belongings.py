"""Where things are and who has them."""

from __future__ import annotations

from datetime import datetime

import pytest


def save(p, item="Passport", place="blue folder"):
    return p.dispatch_tool("save_item_location", {"item": item, "place": place})


def test_save_and_find(planner):
    assert save(planner) == "Saved: Passport is in blue folder."
    assert "Passport: blue folder (as of 2026-10-13)" in planner.dispatch_tool("find_item", {"item": "pass"})
    assert "Passport" in planner.dispatch_tool("find_item", {"item": "blue"})
    assert planner.dispatch_tool("find_item", {"item": "drill"}).startswith("Nothing saved matches 'drill'")


def test_moving_keeps_history(planner):
    save(planner)
    assert save(planner, "passport", "safe") == "Updated: Passport is in safe (was: blue folder)."
    assert "Before: blue folder (until 2026-10-13)" in planner.dispatch_tool("find_item", {"item": "passport"})


def test_a_partial_name_never_overwrites(planner):
    import storage
    save(planner, "Car key", "hook")
    save(planner, "Key", "bowl")
    assert {r["name"]: r["place"] for r in storage.load_belongings()} == {"Car key": "hook", "Key": "bowl"}
    assert "Car key" not in planner.dispatch_tool("find_item", {"item": "key"})  # an exact name wins


def test_history_is_capped(planner):
    import belongings, storage
    for i in range(15):
        save(planner, "Keys", f"place {i}")
    assert len(storage.load_belongings()[0]["history"]) == belongings.MAX_HISTORY


def test_lend_overdue_and_return(planner):
    import nudges
    d = planner.dispatch_tool
    save(planner, "Drill", "garage")
    out = d("lend_item", {"item": "drill", "to": "Sam", "back_by": "friday"})
    assert "with Sam since 2026-10-13, back by 2026-10-16" in out
    assert "Due back: Drill from Sam" in d("get_week_ahead", {})
    assert d("get_belongings", {"filter": "overdue"}) == "Nothing is overdue."
    planner.set_now(datetime(2026, 10, 20, 9, 0))
    assert "overdue" in d("get_belongings", {"filter": "overdue"})
    assert "Lent things due back:" in d("get_today_agenda", {})
    assert any("Sam still has your Drill" in n for n in nudges._planner_nudges())
    assert d("return_item", {"item": "drill"}) == "Drill is back from Sam. It is in garage."
    assert d("get_belongings", {"filter": "lent"}) == "Nothing is lent out."
    assert "lent to Sam" in d("find_item", {"item": "drill"})


def test_lending_an_unknown_thing_adds_it_but_a_near_name_is_refused(planner):
    d = planner.dispatch_tool
    assert d("lend_item", {"item": "Tent", "to": "Ayse"}).startswith("Lent: Tent")
    assert "already with Ayse" in d("lend_item", {"item": "tent", "to": "Ali"})
    save(planner, "Cordless drill", "garage")
    assert "Did you mean Cordless drill" in d("lend_item", {"item": "drill", "to": "Ali"})
    assert "Say where it went" in d("return_item", {"item": "tent"})
    assert "not lent" in d("return_item", {"item": "tent"})


def test_saving_a_place_ends_the_loan(planner):
    planner.dispatch_tool("lend_item", {"item": "Tent", "to": "Ayse"})
    assert "marked as back from Ayse" in save(planner, "Tent", "attic")
    assert planner.dispatch_tool("get_belongings", {"filter": "lent"}) == "Nothing is lent out."


@pytest.mark.parametrize("call", [
    ("save_item_location", {"item": "", "place": "x"}), ("save_item_location", {"item": "x"}),
    ("lend_item", {"item": "x", "to": ""}), ("lend_item", {"item": "x", "to": "a", "back_by": "2026-10-01"}),
    ("lend_item", {"item": "x", "to": "a", "back_by": "whenever"}),
])
def test_bad_input_changes_nothing(planner, call):
    import storage
    assert planner.dispatch_tool(*call).startswith(("Not saved", "Not lent"))
    assert storage.load_belongings() == []


def test_search_and_junk_rows(planner):
    import storage
    save(planner)
    assert "Passport (blue folder)" in planner.dispatch_tool("search_everything", {"query": "passport"})
    storage.save_belongings([{"id": "a"}, 5, {"id": "b", "name": "x", "back_by": "bad"}])
    assert planner.dispatch_tool("get_belongings", {}).startswith("No things saved yet")


def test_an_id_moves_the_thing_instead_of_adding_one(planner):
    import storage
    save(planner)
    assert "Passport is in safe" in save(planner, storage.load_belongings()[0]["id"], "safe")
    assert len(storage.load_belongings()) == 1
