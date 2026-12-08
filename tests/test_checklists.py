"""Reusable checklists: templates, runs with their own ticks, and the recurring due date."""

from __future__ import annotations

from datetime import date, datetime

import pytest


def call(tool, /, **inp):
    import checklists
    return checklists.run_tool(tool, inp)


def at(p, month, day, year=2026):
    p.set_now(datetime(year, month, day, 9, 0))


def rows():
    import storage
    return storage.load_checklists()


def seed(p):
    at(p, 9, 1)
    call("create_checklist", name="Monthly money close", items="Pay rent; Check bank; Update budget", every_days=30)
    call("create_checklist", name="Before a trip", items=["Passport", "Charger", "Water plants", "Lock windows"])
    at(p, 10, 13)


def test_create_cleans_items(planner):
    out = call("create_checklist", name="  Leaving   the house ",
               items="- Keys\n* Wallet\n\n1. Phone\nkeys\n[ ] Stove off", every_days="7")
    assert out.startswith("Checklist created: Leaving the house (4 items, every 7 days) [id=")
    assert out.endswith("Use it with start_checklist.")
    r = rows()[0]
    assert r["items"] == ["Keys", "Wallet", "Phone", "Stove off"]
    assert r["every_days"] == 7 and r["created"] == "2026-10-13" and r["runs"] == []
    assert "already a checklist" in call("create_checklist", name="leaving the HOUSE", items="x")
    assert len(rows()) == 1


def test_create_one_item_without_every(planner):
    out = call("create_checklist", name="New laptop setup", items="Install updates")
    assert out.startswith("Checklist created: New laptop setup (1 item) [id=")
    assert rows()[0]["every_days"] is None


BAD_CREATE = [
    ({"items": "x"}, "name cannot be empty"),
    ({"name": 5, "items": "x"}, "name must be text"),
    ({"name": "x" * 61, "items": "x"}, "at most 60"),
    ({"name": "A"}, "give the items"),
    ({"name": "A", "items": ""}, "at least one item"),
    ({"name": "A", "items": " ; \n"}, "at least one item"),
    ({"name": "A", "items": []}, "at least one item"),
    ({"name": "A", "items": ["ok", 3]}, "each item must be text"),
    ({"name": "A", "items": {"a": 1}}, "give the items"),
    ({"name": "A", "items": 7}, "give the items"),
    ({"name": "A", "items": ["y" * 121]}, "at most 120 characters"),
    ({"name": "A", "items": [f"item {n}" for n in range(61)]}, "at most 60 items"),
    ({"name": "A", "items": "x", "every_days": 0}, "every_days must be a whole number from 1 to 366"),
    ({"name": "A", "items": "x", "every_days": 367}, "from 1 to 366"),
    ({"name": "A", "items": "x", "every_days": 2.5}, "whole number"),
    ({"name": "A", "items": "x", "every_days": True}, "whole number"),
    ({"name": "A", "items": "x", "every_days": "monthly"}, "whole number"),
    ({"name": "A", "items": "x", "every_days": [30]}, "whole number"),
]


def test_bad_create_adds_nothing(planner):
    seed(planner)
    before = rows()
    for bad, why in BAD_CREATE:
        out = call("create_checklist", **bad)
        assert out.startswith("Checklist not created: ") and why in out, (bad, out)
        assert rows() == before


def test_sixty_items_after_duplicates_are_removed_is_fine(planner):
    items = [f"item {n}" for n in range(60)] + ["ITEM 0", "item 1"]
    assert "(60 items)" in call("create_checklist", name="Big", items=items)


def test_start_shows_numbered_items_and_refuses_a_second_run(planner):
    seed(planner)
    out = call("start_checklist", checklist="trip")
    assert out.startswith("Started Before a trip (4 items) [run=")
    assert out.splitlines()[1:] == ["1. Passport", "2. Charger", "3. Water plants", "4. Lock windows",
                                    "Tick them with check_items (numbers, words or all)."]
    call("check_items", checklist="trip", items="2")
    before = rows()
    again = call("start_checklist", checklist="trip")
    assert again.startswith("Checklist not started: Before a trip already has an open run (started 2026-10-13, 1 of 4 done):")
    assert "1. [ ] Passport\n2. [x] Charger" in again and "abandon_checklist_run" in again
    assert rows() == before


def test_tick_by_number_words_range_and_finish(planner):
    seed(planner)
    call("start_checklist", checklist="Before a trip")
    out = call("check_items", checklist="trip", items="1, plants")
    assert out == "Ticked 2 items. Before a trip: 2 of 4 done. Still to do: Charger; Lock windows."
    assert call("check_items", checklist="trip", items=[1]) == "Already ticked. Before a trip: 2 of 4 done."
    at(planner, 10, 15)
    out = call("check_items", checklist="trip", items="1-4")
    assert out == "Ticked 2 items. All 4 done: Before a trip finished on 2026-10-15, took 2 days."
    run = rows()[1]["runs"][0]
    assert run["finished"] == "2026-10-15" and run["started"] == "2026-10-13"
    assert run["done"] == ["Passport", "Charger", "Water plants", "Lock windows"]
    assert "has no open run" in call("check_items", checklist="trip", items="1")


def test_all_ticks_everything_same_day(planner):
    seed(planner)
    call("start_checklist", checklist="money")
    assert call("check_items", checklist="money", items="all") == \
        "Ticked 3 items. All 3 done: Monthly money close finished on 2026-10-13, took 0 days."


BAD_TICKS = [
    (None, "say which items"), ("", "say which items"), ([], "say which items"), (" , ", "say which items"),
    ("9", "no item 9: the items are numbered 1 to 4"), (0, "no item 0"), ("4-2", "runs backwards"),
    ("helicopter", "no item matches 'helicopter'"), ("a", "matches 3 items"), ({"x": 1}, "by number"),
    (True, "by number"), (["1", None], "by number"), ("1, 9", "no item 9"),
]


def test_bad_ticks_change_nothing(planner):
    seed(planner)
    call("start_checklist", checklist="trip")
    before = rows()
    for bad, why in BAD_TICKS:
        out = call("check_items", checklist="trip", items=bad)
        assert out.startswith("Nothing ticked: ") and why in out, (bad, out)
        assert rows() == before


def test_get_overview_with_due_states_and_progress(planner):
    seed(planner)
    call("start_checklist", checklist="trip")
    call("check_items", checklist="trip", items=["Passport", 3, "Lock"])
    out = call("get_checklist").splitlines()
    assert len(out) == 2
    assert out[0].startswith("Before a trip [id=") and out[0].endswith("]: 4 items, never done, open run 3/4")
    # created 2026-09-01 + 30 days = 2026-10-01: 12 days ago
    assert out[1].endswith(": 3 items, every 30 days, never done, overdue 12 days")
    at(planner, 10, 1)
    assert call("get_checklist").splitlines()[1].endswith("never done, due")
    at(planner, 9, 26)
    assert call("get_checklist").splitlines()[1].endswith("never done, due in 5 days")


def test_get_one_shows_open_run_template_and_last_runs(planner):
    seed(planner)
    for day in (2, 5, 8, 11, 12, 13):
        at(planner, 10, day)
        call("start_checklist", checklist="money")
        at(planner, 10, day + 1)
        call("check_items", checklist="money", items="all")
    out = call("get_checklist", checklist="money")
    lines = out.splitlines()
    assert lines[0].endswith(": 3 items, every 30 days, last done 2026-10-14, due in 30 days")
    assert lines[1:5] == ["Template (no open run):", "1. Pay rent", "2. Check bank", "3. Update budget"]
    assert lines[5] == "Last runs (6 runs finished in all):"
    assert lines[6:] == ["- 2026-10-13 to 2026-10-14, took 1 day", "- 2026-10-12 to 2026-10-13, took 1 day",
                         "- 2026-10-11 to 2026-10-12, took 1 day", "- 2026-10-08 to 2026-10-09, took 1 day",
                         "- 2026-10-05 to 2026-10-06, took 1 day"]
    call("start_checklist", checklist="money")
    call("check_items", checklist="money", items="bank")
    lines = call("get_checklist", checklist="money").splitlines()
    assert lines[1].startswith("Open run since 2026-10-14: 1 of 3 done [run=")
    assert lines[2:5] == ["1. [ ] Pay rent", "2. [x] Check bank", "3. [ ] Update budget"]


def test_get_empty_and_unknown(planner):
    assert call("get_checklist") == "No checklists yet. Create one with create_checklist."
    seed(planner)
    assert call("get_checklist", checklist="garden").startswith("Cannot show the checklist: no checklist matches 'garden'")
    assert "matches 2 checklists" in call("get_checklist", checklist="e")


def test_only_the_last_50_runs_are_kept(planner):
    import storage
    seed(planner)
    data = rows()
    data[0]["runs"] = [{"id": f"r{n}", "started": "2026-01-01", "finished": "2026-01-02", "done": []} for n in range(50)]
    storage.save_checklists(data)
    call("start_checklist", checklist="money")
    runs = rows()[0]["runs"]
    assert len(runs) == 50 and runs[0]["id"] == "r1" and runs[-1]["finished"] is None


def test_update_items_keeps_ticks_by_text(planner):
    seed(planner)
    call("start_checklist", checklist="trip")
    call("check_items", checklist="trip", items="1, 2")
    out = call("update_checklist", checklist="trip",
               fields={"items": "passport; Adapter; Lock windows", "name": "Trip prep", "every_days": "90"})
    assert out == "Updated Trip prep: name, items, every_days. The open run keeps 1 tick: 1 of 3 done."
    r = rows()[1]
    assert r["items"] == ["passport", "Adapter", "Lock windows"] and r["every_days"] == 90
    assert r["runs"][0]["done"] == ["passport"]
    assert call("update_checklist", checklist="trip prep", fields={"every_days": ""}) == "Updated Trip prep: every_days."
    assert rows()[1]["every_days"] is None
    call("update_checklist", checklist="trip prep", fields={"every_days": 0})
    assert rows()[1]["every_days"] is None


def test_update_that_leaves_only_ticked_items_finishes_the_run(planner):
    seed(planner)
    call("start_checklist", checklist="trip")
    call("check_items", checklist="trip", items="Passport")
    out = call("update_checklist", checklist="trip", fields={"items": ["Passport"]})
    assert out == "Updated Before a trip: items. Every item of the open run is now ticked, so it is finished."
    assert rows()[1]["runs"][0]["finished"] == "2026-10-13"


BAD_UPDATES = [
    (None, "nothing to change"), ({}, "nothing to change"), ("name", "nothing to change"),
    ({"colour": "red"}, "cannot change colour"), ({"name": ""}, "name cannot be empty"),
    ({"name": "before a trip"}, "already a checklist called"), ({"items": []}, "at least one item"),
    ({"every_days": -3}, "from 1 to 366 (or '' / 0 to clear it)"), ({"name": "Ok", "every_days": "x"}, "whole number"),
    ({"name": "Ok", "items": ["a", 1]}, "each item must be text"),
]


def test_bad_update_changes_nothing(planner):
    seed(planner)
    before = rows()
    for fields, why in BAD_UPDATES:
        out = call("update_checklist", checklist="money", fields=fields)
        assert out.startswith("Checklist not updated: ") and why in out, (fields, out)
        assert rows() == before


def test_abandon_and_delete(planner):
    seed(planner)
    assert call("abandon_checklist_run", checklist="trip") == "Run not dropped: Before a trip has no open run."
    call("start_checklist", checklist="trip")
    call("check_items", checklist="trip", items="1")
    assert call("abandon_checklist_run", checklist="trip") == \
        "Dropped the open run of Before a trip (started 2026-10-13, 1 of 4 were ticked)."
    assert rows()[1]["runs"] == []
    call("start_checklist", checklist="money")
    call("check_items", checklist="money", items="all")
    assert call("delete_checklist", checklist="money") == "Deleted checklist Monthly money close with 1 finished run."
    assert call("delete_checklist", checklist="trip") == "Deleted checklist Before a trip."
    assert rows() == []
    assert call("delete_checklist", checklist="trip").startswith("Checklist not deleted: no checklist matches")


def test_single_checklist_needs_no_reference(planner):
    call("create_checklist", name="Leaving the house", items="Keys; Stove")
    assert call("start_checklist").startswith("Started Leaving the house")
    assert call("check_items", items="keys").startswith("Ticked 1 item.")


TOOLS = ["create_checklist", "start_checklist", "check_items", "get_checklist", "update_checklist",
         "abandon_checklist_run", "delete_checklist"]


def test_junk_input_never_raises(planner):
    import checklists
    for junk in [None, 5, [], ["x"], {"a": 1}, True, 2.5, float("nan"), [None], {"name": []}]:
        seed(planner)
        call("start_checklist", checklist="trip")
        for tool in TOOLS:
            inp = {"checklist": junk, "name": junk, "items": junk, "every_days": junk, "fields": junk}
            assert isinstance(checklists.run_tool(tool, inp), str)
            assert isinstance(checklists.run_tool(tool, junk), str)
            assert isinstance(checklists.run_tool(tool, {"checklist": "trip", "items": junk, "fields": junk}), str)
    assert checklists.run_tool("nope", {}) == "Unknown checklist tool: nope"


def test_junk_rows_are_skipped(planner):
    import checklists, storage
    seed(planner)
    data = rows() + [
        "junk", 7, None,
        {"id": "nn", "items": ["a"], "created": "2026-01-01"},
        {"id": "bi", "name": "Bad items", "items": "a", "created": "2026-01-01"},
        {"id": "be", "name": "Bad every", "items": ["a"], "every_days": "x", "created": "2026-01-01"},
        {"id": "bc", "name": "Bad created", "items": ["a"], "every_days": 3, "created": "soon"},
        {"id": "br", "name": "Bad runs", "items": ["a"], "created": "2026-01-01", "runs": "lots"},
    ]
    data[0]["runs"] = ["junk", {"started": "never"}, {"started": "2026-09-01", "finished": "later"},
                       {"id": "ok", "started": "2026-09-02", "finished": "2026-09-05", "done": "x"},
                       {"id": "op", "started": "2026-10-01", "finished": None, "done": [0, 99, "check BANK", None]}]
    storage.save_checklists(data)
    lines = call("get_checklist").splitlines()
    assert len(lines) == 2
    assert lines[1].endswith(": 3 items, every 30 days, last done 2026-09-05, open run 2/3, overdue 8 days")
    assert "1. [x] Pay rent\n2. [x] Check bank\n3. [ ] Update budget" in call("get_checklist", checklist="money")
    assert "cannot be read" in call("start_checklist", checklist="Bad items")
    assert checklists.agenda_lines() == ["Monthly money close: 2 of 3 done"]
    assert len(checklists.year_lines(2026)) == 1 and len(checklists.timeline_events("2026-01-01", "2026-12-31")) == 1
    assert checklists.week_items(7) and checklists.calendar_items(date(2026, 1, 1), date(2027, 1, 1))


def test_repair_hints(planner):
    import checklists
    seed(planner)
    good = rows()[0]
    assert checklists.valid(good) and checklists.repair_hint(good) is None
    assert checklists.repair_hint({"id": "a1", "items": ["x"], "created": "2026-01-01"}) == \
        ("the checklist has no name", "update_checklist(checklist='a1', fields={'name': 'Before a trip'})")
    assert "fields={'items':" in checklists.repair_hint({"id": "a2", "name": "N", "items": [], "created": "2026-01-01"})[1]
    hint = checklists.repair_hint({"id": "a3", "name": "N", "items": ["x"], "every_days": 0, "created": "2026-01-01"})
    assert hint[1] == "update_checklist(checklist='a3', fields={'every_days': ''})"
    assert checklists.repair_hint({"id": "a4", "name": "N", "items": ["x"], "created": "x"})[1].startswith(
        "delete_checklist(checklist='a4')")
    assert "runs" in checklists.repair_hint({"id": "a5", "name": "N", "items": ["x"], "created": "2026-01-01",
                                              "runs": 3})[0]


def test_suggested_repair_works(planner):
    import storage
    storage.save_checklists([{"id": "a3", "name": "Gym bag", "items": ["Towel"], "every_days": 0, "created": "2026-10-01"}])
    assert call("start_checklist", checklist="a3").startswith("Checklist not started: 'Gym bag' cannot be read")
    assert call("update_checklist", checklist="a3", fields={"name": "Gym"}).startswith(
        "Checklist not updated: the checklist would still not be readable (every_days")
    assert call("update_checklist", checklist="a3", fields={"every_days": ""}) == "Updated Gym bag: every_days."
    assert call("start_checklist", checklist="gym").startswith("Started Gym bag")


def test_nudges_and_agenda(planner):
    import checklists
    seed(planner)
    call("create_checklist", name="Weekly review", items="Inbox; Calendar", every_days=7)
    assert checklists.nudges() == ["Time for Monthly money close (every 30 days)"]
    assert checklists.agenda_lines() == ["Monthly money close: overdue 12 days"]
    call("start_checklist", checklist="money")
    call("check_items", checklist="money", items="1")
    call("start_checklist", checklist="trip")
    assert checklists.nudges(3) == []
    assert checklists.agenda_lines() == ["Before a trip: 0 of 4 done", "Monthly money close: 1 of 3 done"]
    call("check_items", checklist="money", items="all")
    assert checklists.agenda_lines() == ["Before a trip: 0 of 4 done"]
    at(planner, 10, 20)
    assert checklists.nudges(5) == ["Time for Weekly review (every 7 days)"]
    assert checklists.agenda_lines()[-1] == "Weekly review: due"


def test_week_items_and_calendar(planner):
    import checklists
    seed(planner)
    call("create_checklist", name="Plants", items="Water", every_days=3)
    assert checklists.week_items(7) == [("2026-10-13", "Checklist due: Monthly money close"),
                                        ("2026-10-16", "Checklist due: Plants"),
                                        ("2026-10-19", "Checklist due: Plants")]
    assert checklists.week_items(2) == [("2026-10-13", "Checklist due: Monthly money close")]
    money_id = rows()[0]["id"]
    items = checklists.calendar_items(date(2026, 9, 1), date(2026, 10, 31))
    assert (f"checklist-{money_id}-2026-10-01", date(2026, 10, 1), "Checklist: Monthly money close", "checklist") in items
    assert len(items) == 2
    assert checklists.calendar_items(date(2026, 10, 2), date(2026, 10, 15)) == []
    call("start_checklist", checklist="money")
    call("check_items", checklist="money", items="all")
    assert checklists.calendar_items(date(2026, 11, 12), date(2026, 11, 12))[0][0] == f"checklist-{money_id}-2026-11-12"


def test_year_lines_and_timeline(planner):
    import checklists
    seed(planner)
    assert checklists.year_lines(2026) == [] and checklists.timeline_events("2026-01-01", "2026-12-31") == []
    for name, times in (("money", 3), ("trip", 1)):
        for _ in range(times):
            call("start_checklist", checklist=name)
            call("check_items", checklist=name, items="all")
    for n in range(5):
        call("create_checklist", name=f"Extra {n}", items="x")
        call("start_checklist", checklist=f"Extra {n}")
        call("check_items", checklist=f"Extra {n}", items="1")
    assert checklists.year_lines(2026) == ["Checklists completed: Monthly money close 3 times, Before a trip 1 time, "
                                           "Extra 0 1 time, Extra 1 1 time, Extra 2 1 time"]
    assert checklists.year_lines(2025) == []
    events = checklists.timeline_events("2026-10-13", "2026-10-13")
    assert len(events) == 9 and ("2026-10-13", "checklists", "Completed Before a trip") in events
    assert checklists.timeline_events("2026-10-14", "2026-12-31") == []


def test_search_text_and_label(planner):
    import checklists
    seed(planner)
    r = rows()[1]
    assert checklists.search_text(r) == "Before a trip Passport Charger Water plants Lock windows"
    assert checklists.search_label(r) == f"Checklist: Before a trip [id={r['id']}]"
    assert checklists.search_text({"name": None, "items": [3, "ok"]}) == "ok"
    assert checklists.search_text("junk") == "" and checklists.search_label(None) == "Checklist"


def test_item_text_with_a_comma_is_matched_whole(planner):
    call("create_checklist", name="Close up", items=["Lock door, windows", "Lights off"])
    call("start_checklist")
    assert call("check_items", items="lock door, windows").startswith("Ticked 1 item. Close up: 1 of 2 done.")


def test_numbers_separated_by_spaces(planner):
    seed(planner)
    call("start_checklist", checklist="trip")
    assert call("check_items", checklist="trip", items="1 3").startswith("Ticked 2 items. Before a trip: 2 of 4 done.")


def test_schemas_match_the_tools(planner):
    import planner_schemas as ps
    names = [t["function"]["name"] for t in ps.CHECKLIST_SCHEMAS]
    assert sorted(names) == sorted(TOOLS) and all(ps.TOOL_MODULES[n] == "checklists" for n in names)
