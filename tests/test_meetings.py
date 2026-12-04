"""Meetings, their action items and preparing the next one."""

from __future__ import annotations

import pytest


def meet(p, **kw):
    base = {"title": "Budget sync", "people": ["Ali Demir", "Zeynep"], "notes": "Agreed on Q1.\nRevisit in Jan.",
            "actions": ["Send the slides", "Ali: share the spreadsheet", "@Zeynep book the room", "Bob: call the bank"]}
    return p.dispatch_tool("log_meeting", {**base, **kw})


def test_actions_become_tasks_and_waiting_items(planner):
    import storage
    out = meet(planner)
    assert "Your tasks: Send the slides; Bob: call the bank." in out
    assert "Waiting for: Ali Demir: share the spreadsheet; Zeynep: book the room." in out
    tasks = {t["text"]: t for t in storage.load_tasks()}
    assert tasks["Send the slides"]["tags"] == ["meeting"] and "Budget sync" in tasks["Send the slides"]["notes"]
    assert {(w["what"], w["who"]) for w in storage.load_waiting()} == {("share the spreadsheet", "Ali Demir"),
                                                                       ("book the room", "Zeynep")}


def test_contact_is_logged_for_saved_people_only(planner):
    import storage
    planner.dispatch_tool("add_person", {"name": "Ali Demir"})
    assert "Contact logged with Ali Demir." in meet(planner, date="2026-10-10")
    p = storage.load_people()[0]
    assert p["last_contact"] == "2026-10-10" and p["history"][-1]["note"] == "Meeting: Budget sync"


def test_list_with_progress_and_filters(planner):
    d = planner.dispatch_tool
    meet(planner)
    meet(planner, title="Coffee", people=["Sam"], actions=[], notes="", date="2026-09-01")
    d("complete_task", {"task": "slides"})
    out = d("get_meetings", {})
    assert out.startswith("2 meetings:\n2026-10-13 Budget sync with Ali Demir, Zeynep, actions 1/4 done")
    assert "    [x] Send the slides (you)" in out and "    [ ] book the room (Zeynep)" in out
    assert "Coffee" not in d("get_meetings", {"person": "ali"})
    assert "Coffee" in d("get_meetings", {"person": "sam"})
    assert "Budget" in d("get_meetings", {"query": "spreadsheet"}) and "Coffee" not in d("get_meetings", {"query": "spreadsheet"})
    assert d("get_meetings", {"days": 10, "person": "sam"}).startswith("No meetings with sam in the last 10 days")


def test_deleted_task_shows_as_deleted(planner):
    d = planner.dispatch_tool
    meet(planner)
    d("delete_task", {"task": "slides"})
    assert "Send the slides (you, deleted)" in d("get_meetings", {})


@pytest.mark.parametrize("bad", [{"title": ""}, {"people": 5}, {"actions": 5}, {"actions": ["x"] * 21},
                                 {"notes": "x" * 2001}, {"date": "2026-10-20"}, {"notes": 3}])
def test_bad_meeting_saves_nothing(planner, bad):
    import storage
    assert meet(planner, **bad).startswith("Meeting not saved")
    assert storage.load_meetings() == [] and storage.load_tasks() == []


def test_prepare_gathers_everything(planner):
    d = planner.dispatch_tool
    d("add_person", {"name": "Ali Demir", "birthday": "10-20", "notes": "Likes chess"})
    meet(planner)
    d("add_task", {"text": "Ask Ali about the car"})
    d("add_waiting", {"what": "Book back", "who": "Ali"})
    d("add_debt", {"who": "Ali", "amount": 50, "direction": "owed"})
    d("add_expense_group", {"name": "Trip", "members": ["Ali"]})
    d("log_group_expense", {"amount": 20, "log_expense": False})
    out = d("prepare_meeting", {"person": "ali"})
    assert out.startswith("Before you meet Ali Demir:\nLast in touch: 2026-10-13 (today).\nYour notes: Likes chess\n"
                          "Birthday in 7 days (2026-10-20).")
    assert "- Send the slides (you; from 'Budget sync', 2026-10-13)" in out
    assert "- share the spreadsheet (Ali Demir;" in out and "book the room" not in out
    assert "You are waiting for from Ali Demir: Book back (since 2026-10-13)" in out
    assert "Your open tasks mentioning Ali: Ask Ali about the car" in out
    assert "Money: Ali owes you 50; Trip: Ali owes you 10.00" in out
    assert "- 2026-10-13 Budget sync: Agreed on Q1. Revisit in Jan." in out
    assert "7 things to bring up." in out


def test_prepare_for_someone_new(planner):
    assert planner.dispatch_tool("prepare_meeting", {"person": "Nobody"}) == \
        "Before you meet Nobody:\nNothing open with Nobody, and no earlier meetings. A fresh start."
    assert planner.dispatch_tool("prepare_meeting", {}).startswith("Cannot prepare")


def test_prepare_with_an_ambiguous_saved_name(planner):
    planner.dispatch_tool("add_person", {"name": "Ali Demir"})
    planner.dispatch_tool("add_person", {"name": "Ali Kaya"})
    assert "matches 2 people" in planner.dispatch_tool("prepare_meeting", {"person": "ali"})


def test_delete_keeps_tasks(planner):
    import storage
    meet(planner)
    assert planner.dispatch_tool("delete_meeting", {"meeting": "budget"}).endswith("Its tasks and waiting items stay.")
    assert len(storage.load_tasks()) == 2


def test_split_action():
    import meetings
    people = ["Ali Demir", "Zeynep"]
    assert meetings.split_action("Ali: x", people) == {"who": "Ali Demir", "text": "x"}
    assert meetings.split_action("@zeynep y", people) == {"who": "Zeynep", "text": "y"}
    assert meetings.split_action("Me: z", people) == {"who": None, "text": "z"}
    assert meetings.split_action("Note: 10:30 call", people) == {"who": None, "text": "Note: 10:30 call"}
