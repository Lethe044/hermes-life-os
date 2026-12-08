"""The event planner."""

from __future__ import annotations

from datetime import date, datetime



def call(p, name, inp):
    import events
    return events.run_tool(name, inp, dispatch=p.dispatch_tool)


def rows():
    import storage
    return storage.load_events()


def seed(p):
    """Birthday party on Saturday 2026-10-24 (in 11 days) with five guests."""
    call(p, "add_event", {"name": "Birthday party", "date": "2026-10-24", "time": "19:00", "place": "Home",
                          "budget": 5000})
    call(p, "add_event_guests", {"event": "birthday", "guests": "Ali Can; Ayse +1; Ali Veli, Deniz +2; Emre"})
    call(p, "set_rsvp", {"event": "birthday", "guest": "ayse", "rsvp": "yes", "diet": "vegetarian"})
    call(p, "set_rsvp", {"event": "birthday", "guest": "deniz", "rsvp": "maybe"})
    call(p, "set_rsvp", {"event": "birthday", "guest": "emre", "rsvp": "no", "note": "abroad"})
    return rows()[0]


def test_add_event(planner):
    out = call(planner, "add_event", {"name": "  Team  offsite ", "date": "friday", "time": "9:30", "place": "Lake house",
                                      "budget": "12,000", "notes": "Bring laptops"})
    r = rows()[0]
    assert out == (f"Event added: Team offsite on 2026-10-16 at 09:30, in 3 days [id={r['id']}]. "
                   f"Add guests with add_event_guests and to-dos with add_event_task.")
    assert r["budget"] == 12000.0 and r["place"] == "Lake house" and r["created"] == "2026-10-13"
    assert r["guests"] == [] and r["costs"] == [] and r["task_ids"] == []
    assert call(planner, "add_event", {"name": "Dinner", "date": "today"}).startswith("Event added: Dinner on 2026-10-13, today")


BAD_EVENTS = [
    ({"name": "", "date": "2026-11-01"}, "the name cannot be empty"),
    ({"name": "X", "date": "2026-10-12"}, "2026-10-12 has passed (today is 2026-10-13)"),
    ({"name": "X"}, "give the date"),
    ({"name": "X", "date": "someday"}, "the date must be YYYY-MM-DD"),
    ({"name": "X", "date": 20261101}, "the date must be YYYY-MM-DD"),
    ({"name": "X", "date": "2040-01-01"}, "more than 10 years ahead"),
    ({"name": "X", "date": "2026-11-01", "time": "25:00"}, "is not a time"),
    ({"name": "X", "date": "2026-11-01", "time": 19}, "time must be HH:MM"),
    ({"name": "X", "date": "2026-11-01", "budget": -5}, "the budget must be a number from 0"),
    ({"name": "X", "date": "2026-11-01", "budget": "lots"}, "the budget must be a number"),
    ({"name": "X", "date": "2026-11-01", "budget": True}, "the budget must be a number"),
    ({"name": "X" * 61, "date": "2026-11-01"}, "at most 60 characters"),
    ({"name": ["X"], "date": "2026-11-01"}, "the name must be text"),
    ({"name": "X", "date": "2026-11-01", "place": 5}, "the place must be text"),
]


def test_bad_event_adds_nothing(planner):
    for bad, reason in BAD_EVENTS:
        out = call(planner, "add_event", bad)
        assert out.startswith("Event not added: ") and reason in out, (bad, out)
        assert rows() == []


def test_same_name_same_day_is_refused(planner):
    call(planner, "add_event", {"name": "Dinner", "date": "2026-11-01"})
    assert "already an event called 'Dinner' on 2026-11-01" in call(planner, "add_event", {"name": "dinner",
                                                                                            "date": "2026-11-01"})
    assert call(planner, "add_event", {"name": "Dinner", "date": "2026-12-01"}).startswith("Event added")
    assert len(rows()) == 2


def test_add_guests_with_plus_ones_and_duplicates(planner):
    seed(planner)
    out = call(planner, "add_event_guests", {"event": "birthday", "guests": ["ALI CAN", "Fatma +1", "fatma", "  "]})
    assert out == "Added 1 guest to Birthday party: Fatma (+1). Already on the list: ALI CAN, fatma. 6 guests in all."
    gs = {g["name"]: g for g in rows()[0]["guests"]}
    assert gs["Deniz"]["plus"] == 2 and gs["Fatma"]["rsvp"] == "invited" and gs["Fatma"]["diet"] == ""
    before = rows()
    out = call(planner, "add_event_guests", {"event": "birthday", "guests": "Ayse"})
    assert out == "No guests added to Birthday party. Already on the list: Ayse. 6 guests in all."
    assert rows() == before


BAD_GUESTS = [
    ({"guests": []}, "at least one guest"), ({"guests": None}, "must be a list of names"),
    ({"guests": ["Ali", 5]}, "must be names (text)"), ({"guests": "Zeynep +25"}, "at most 20 plus-ones"),
    ({"guests": "+1"}, "the guest name cannot be empty"), ({"guests": 7}, "must be a list of names"),
    ({"event": "nothing", "guests": "Zeynep"}, "no event matches 'nothing'"),
]


def test_bad_guests_change_nothing(planner):
    seed(planner)
    before = rows()
    for bad, reason in BAD_GUESTS:
        out = call(planner, "add_event_guests", {"event": "birthday", **bad})
        assert out.startswith("Guests not added: ") and reason in out, (bad, out)
        assert rows() == before


def test_set_rsvp(planner):
    seed(planner)
    out = call(planner, "set_rsvp", {"event": "birthday", "guest": "veli", "rsvp": "Accepted", "plus": "1",
                                     "diet": "no nuts"})
    assert out == "Ali Veli (+1): yes for Birthday party. Headcount 4 (up to 7), 1 not answered."
    g = next(g for g in rows()[0]["guests"] if g["name"] == "Ali Veli")
    assert (g["rsvp"], g["plus"], g["diet"], g["note"]) == ("yes", 1, "no nuts", "")
    gid = g["id"]
    assert call(planner, "set_rsvp", {"event": "birthday", "guest": gid, "rsvp": "maybe", "diet": ""}).startswith(
        "Ali Veli (+1): maybe")
    assert next(g for g in rows()[0]["guests"] if g["id"] == gid)["diet"] == ""


def test_ambiguous_guest_is_refused_with_the_matches(planner):
    seed(planner)
    before = rows()
    out = call(planner, "set_rsvp", {"event": "birthday", "guest": "ali", "rsvp": "yes"})
    assert out == ("RSVP not saved: 'ali' matches 2 guests of Birthday party (Ali Can, Ali Veli). "
                   "Use the full name or the id.")
    assert rows() == before
    assert call(planner, "set_rsvp", {"event": "birthday", "guest": "ali can", "rsvp": "yes"}).startswith("Ali Can: yes")


BAD_RSVPS = [
    ({"guest": "Ayse", "rsvp": "sure"}, "rsvp must be one of yes, no, maybe, invited"),
    ({"guest": "Ayse"}, "rsvp must be one of"), ({"guest": "Ayse", "rsvp": "yes", "plus": -1}, "plus must be a whole"),
    ({"guest": "Ayse", "rsvp": "yes", "plus": True}, "plus must be a whole"),
    ({"guest": "Ayse", "rsvp": "yes", "plus": 1.5}, "plus must be a whole"),
    ({"guest": "Ayse", "rsvp": "yes", "diet": 3}, "the diet must be text"),
    ({"guest": "Zeynep", "rsvp": "yes"}, "no guest of Birthday party matches 'Zeynep'"),
    ({"guest": None, "rsvp": "yes"}, "say which guest"),
]


def test_bad_rsvp_changes_nothing(planner):
    seed(planner)
    before = rows()
    for bad, reason in BAD_RSVPS:
        out = call(planner, "set_rsvp", {"event": "birthday", **bad})
        assert out.startswith("RSVP not saved: ") and reason in out, (bad, out)
        assert rows() == before


def test_event_tasks_are_real_tasks(planner):
    import storage
    seed(planner)
    out = call(planner, "add_event_task", {"event": "birthday", "text": "Order cake", "days_before": 3})
    t = storage.load_tasks()[0]
    assert out == f"Task added for Birthday party: Order cake, due 2026-10-21 (3 days before) [id={t['id']}]."
    assert t["tags"] == ["event"] and t["notes"] == "For Birthday party" and t["priority"] == "normal"
    out = call(planner, "add_event_task", {"event": "birthday", "text": "Send invites", "days_before": "30"})
    assert "due today (30 days before has passed)" in out and storage.load_tasks()[1]["due"] == "2026-10-13"
    assert call(planner, "add_event_task", {"event": "birthday", "text": "Buy candles"}).endswith(
        "due 2026-10-24 (the day itself) [id=" + storage.load_tasks()[2]["id"] + "].")
    assert rows()[0]["task_ids"] == [x["id"] for x in storage.load_tasks()]


def test_bad_event_task_adds_nothing(planner):
    import storage
    seed(planner)
    before = rows()
    for bad, reason in [({"text": ""}, "the task needs some text"), ({"text": 5}, "the task needs some text"),
                        ({"text": "x", "days_before": -1}, "days_before must be a whole number from 0 to 365"),
                        ({"text": "x", "days_before": 400}, "from 0 to 365"), ({"text": "x", "days_before": "soon"}, "from 0"),
                        ({"text": "x", "event": "wedding"}, "no event matches 'wedding'")]:
        out = call(planner, "add_event_task", {"event": "birthday", **bad})
        assert out.startswith("Task not added: ") and reason in out, (bad, out)
        assert rows() == before and storage.load_tasks() == []


def test_costs_go_to_spending(planner):
    import storage
    seed(planner)
    out = call(planner, "log_event_cost", {"event": "birthday", "amount": "1,200", "what": "Cake"})
    c = rows()[0]["costs"][0]
    first, second = out.split("\n")
    assert first == f"Cost logged for Birthday party: Cake 1,200.00 [id={c['id']}]. Budget 5,000.00: 3,800.00 left."
    assert second.startswith("Expense logged: 1200.0 (events)")
    e = storage.load_spending()[0]
    assert (e["amount"], e["category"], e["notes"], e["date"]) == (1200.0, "events", "Birthday party: Cake", "2026-10-13")
    out = call(planner, "log_event_cost", {"event": "birthday", "amount": 4000, "what": "Venue", "date": "2026-10-10",
                                           "log_expense": "no"})
    assert out.endswith("Budget 5,000.00: 200.00 over.") and "\n" not in out
    assert len(storage.load_spending()) == 1
    import events
    assert events.run_tool("log_event_cost", {"event": "birthday", "amount": 5, "what": "Napkins"}).endswith("over.")


def test_bad_cost_logs_nothing(planner):
    import storage
    seed(planner)
    before = rows()
    for bad, reason in [({"amount": 0, "what": "x"}, "the amount must be a number above 0"),
                        ({"amount": "x", "what": "x"}, "the amount must be a number"), ({"what": "x"}, "give the amount"),
                        ({"amount": 5}, "the what cannot be empty"),
                        ({"amount": 5, "what": "x", "date": "2026-10-20"}, "that date is in the future"),
                        ({"amount": 5, "what": "x", "log_expense": "maybe"}, "log_expense must be true or false"),
                        ({"amount": 5, "what": "x", "log_expense": 1}, "log_expense must be true or false"),
                        ({"amount": float("inf"), "what": "x"}, "the amount must be a number")]:
        out = call(planner, "log_event_cost", {"event": "birthday", **bad})
        assert out.startswith("Cost not logged: ") and reason in out, (bad, out)
        assert rows() == before and storage.load_spending() == []


def test_event_page(planner):
    import storage
    r = seed(planner)
    call(planner, "add_event_task", {"event": "birthday", "text": "Order cake", "days_before": 3})
    call(planner, "add_event_task", {"event": "birthday", "text": "Book DJ", "days_before": 7})
    planner.dispatch_tool("complete_task", {"task": "Book DJ"})
    call(planner, "log_event_cost", {"event": "birthday", "amount": 300, "what": "Balloons", "log_expense": False})
    ids = {g["name"]: g["id"] for g in rows()[0]["guests"]}
    t = storage.load_tasks()
    cost = rows()[0]["costs"][0]
    out = call(planner, "get_event", {"event": "party"})
    assert out.split("\n") == [
        f"Birthday party [id={r['id']}]",
        "When: Saturday 2026-10-24 at 19:00, in 11 days",
        "Where: Home",
        "Guests: 5 invited, headcount 2 (up to 5 with the maybes).",
        "Yes (1):",
        f"  Ayse (+1, vegetarian) [id={ids['Ayse']}]",
        "Maybe (1):",
        f"  Deniz (+2) [id={ids['Deniz']}]",
        "No answer yet (2):",
        f"  Ali Can [id={ids['Ali Can']}]",
        f"  Ali Veli [id={ids['Ali Veli']}]",
        "No (1):",
        f"  Emre (abroad) [id={ids['Emre']}]",
        "Diets: Ayse: vegetarian",
        "To do (1 of 2 done):",
        f"- [ ] Order cake, due 2026-10-21 [id={t[0]['id']}]",
        f"- [x] Book DJ [id={t[1]['id']}]",
        "Costs (1):",
        f"- 2026-10-13 Balloons: 300.00 [id={cost['id']}]",
        "Budget: 5,000.00, spent 300.00, 4,700.00 left.",
    ]


def test_event_page_without_guests_or_budget_and_deleted_tasks(planner):
    import storage
    call(planner, "add_event", {"name": "Dinner", "date": "tomorrow", "notes": "Pasta night"})
    call(planner, "add_event_task", {"event": "dinner", "text": "Buy wine"})
    storage.save_tasks([])
    call(planner, "log_event_cost", {"event": "dinner", "amount": 50, "what": "Wine", "log_expense": False})
    out = call(planner, "get_event", {"event": "dinner"})
    assert "When: Wednesday 2026-10-14, tomorrow" in out and "Notes: Pasta night" in out
    assert "No guests yet. Add them with add_event_guests." in out
    assert "To do" not in out and out.endswith("Spent: 50.00 (no budget set).")


def test_event_list_upcoming_and_last_three_past(planner):
    r = seed(planner)
    planner.set_now(datetime(2026, 6, 1, 9, 0))
    for i, day in enumerate(("2026-06-02", "2026-06-03", "2026-06-04", "2026-06-05")):
        call(planner, "add_event", {"name": f"Old {i}", "date": day})
    planner.set_now(datetime(2026, 10, 13, 9, 0))
    call(planner, "log_event_cost", {"event": "birthday", "amount": 300, "what": "Balloons", "log_expense": False})
    out = call(planner, "get_event", {})
    lines = out.split("\n")
    assert lines[0] == "Upcoming events:"
    assert lines[1] == (f"- 2026-10-24 19:00 Birthday party at Home: in 11 days; 1 yes, 1 maybe, 2 not answered, 1 no; "
                        f"budget 300.00 of 5,000.00 used [id={r['id']}]")
    assert lines[2] == "Past events:"
    assert [x.split(" ")[2:4] for x in lines[3:]] == [["Old", "3:"], ["Old", "2:"], ["Old", "1:"]]
    assert "130 days ago" in lines[3]


def test_empty_store_and_no_upcoming(planner):
    assert call(planner, "get_event", {}) == "No events yet. Plan one with add_event."
    planner.set_now(datetime(2026, 6, 1, 9, 0))
    call(planner, "add_event", {"name": "Picnic", "date": "2026-06-02"})
    planner.set_now(datetime(2026, 10, 13, 9, 0))
    assert call(planner, "get_event", {}).startswith("No upcoming events. Plan one with add_event.\nPast events:\n- 2026-06-02")


def test_birthday_means_the_upcoming_one(planner):
    planner.set_now(datetime(2025, 10, 1, 9, 0))
    call(planner, "add_event", {"name": "Birthday party", "date": "2025-10-24"})
    planner.set_now(datetime(2026, 10, 13, 9, 0))
    seed(planner)
    assert "When: Saturday 2026-10-24" in call(planner, "get_event", {"event": "Birthday party"})
    assert "When: Saturday 2026-10-24" in call(planner, "get_event", {"event": "birth"})
    old = next(r for r in rows() if r["date"] == "2025-10-24")
    assert "When: Friday 2025-10-24, 354 days ago" in call(planner, "get_event", {"event": old["id"]})


def test_ambiguous_event_is_refused(planner):
    call(planner, "add_event", {"name": "Dinner with Ali", "date": "2026-10-20"})
    call(planner, "add_event", {"name": "Dinner with Can", "date": "2026-10-21"})
    out = call(planner, "add_event_guests", {"event": "dinner", "guests": "X"})
    assert out == ("Guests not added: 'dinner' matches 2 events (Dinner with Ali; Dinner with Can). "
                   "Use the full name or the id.")
    assert "say which event" in call(planner, "add_event_guests", {"guests": "X"})
    assert all(r["guests"] == [] for r in rows())


def test_update_event(planner):
    seed(planner)
    call(planner, "add_event_task", {"event": "birthday", "text": "Order cake", "days_before": 3})
    out = call(planner, "update_event", {"event": "birthday", "fields": {"date": "2026-10-25", "time": "",
                                                                         "budget": "6000", "place": "Garden"}})
    assert out == ("Updated Birthday party: date 2026-10-25, time cleared, place Garden, budget 6,000.00. "
                   "Its tasks keep their due dates (change them with update_task).")
    r = rows()[0]
    assert (r["date"], r["time"], r["budget"], r["place"]) == ("2026-10-25", None, 6000.0, "Garden")
    assert call(planner, "update_event", {"event": "birthday", "fields": {"name": "Ece turns 30"}}) == \
        "Updated Ece turns 30: name Ece turns 30."


BAD_UPDATES = [
    ({}, "nothing to change"), (None, "nothing to change"), ({"guests": []}, "cannot change guests"),
    ({"name": ""}, "the name cannot be empty"), ({"date": ""}, "give the date"), ({"date": "soon"}, "the date must"),
    ({"time": "7pm"}, "is not a time"), ({"budget": -1}, "the budget must be"), ({1: "x"}, "fields must be named"),
    ({"name": "Dinner", "date": "2026-11-01"}, "already an event called 'Dinner' on 2026-11-01"),
]


def test_bad_update_changes_nothing(planner):
    seed(planner)
    call(planner, "add_event", {"name": "Dinner", "date": "2026-11-01"})
    before = rows()
    for fields, reason in BAD_UPDATES:
        out = call(planner, "update_event", {"event": "birthday", "fields": fields})
        assert out.startswith("Event not updated: ") and reason in out, (fields, out)
        assert rows() == before


def test_delete_event_keeps_tasks(planner):
    import storage
    seed(planner)
    call(planner, "add_event_task", {"event": "birthday", "text": "Order cake"})
    call(planner, "log_event_cost", {"event": "birthday", "amount": 10, "what": "Cups"})
    assert call(planner, "delete_event", {}).startswith("Event not deleted: say which event")
    out = call(planner, "delete_event", {"event": "birthday"})
    assert out == ("Deleted Birthday party (2026-10-24) with 5 guests and 1 cost. Its task stays in your task list. "
                   "Costs logged as expenses stay there too.")
    assert rows() == [] and len(storage.load_tasks()) == 1 and len(storage.load_spending()) == 1
    assert call(planner, "delete_event", {"event": "birthday"}).startswith("Event not deleted: no event matches")


def test_nudges_and_agenda_for_unanswered_guests(planner):
    import events
    seed(planner)
    assert events.nudges() == [] and events.agenda_lines() == []
    planner.set_now(datetime(2026, 10, 18, 9, 0))
    assert events.nudges(5) == ["2 guests have not answered for Birthday party (in 6 days)."]
    assert events.agenda_lines() == ["Birthday party in 6 days: 2 guests have not answered"]
    call(planner, "set_rsvp", {"event": "birthday", "guest": "Ali Can", "rsvp": "no"})
    assert events.nudges() == ["1 guest has not answered for Birthday party (in 6 days)."]
    call(planner, "set_rsvp", {"event": "birthday", "guest": "Ali Veli", "rsvp": "yes"})
    assert events.nudges() == [] and events.agenda_lines() == []
    planner.set_now(datetime(2026, 10, 23, 9, 0))
    assert events.agenda_lines() == ["Event tomorrow: Birthday party (19:00, Home)"]
    planner.set_now(datetime(2026, 10, 24, 9, 0))
    assert events.agenda_lines() == ["Event today: Birthday party (19:00, Home)"]
    planner.set_now(datetime(2026, 10, 25, 9, 0))
    assert events.agenda_lines() == [] and events.nudges() == []


def test_agenda_today_with_unanswered_guests(planner):
    import events
    call(planner, "add_event", {"name": "Dinner", "date": "today"})
    call(planner, "add_event_guests", {"event": "dinner", "guests": ["Ali"]})
    assert events.agenda_lines() == ["Event today: Dinner, 1 guest has not answered"]


def test_week_items_and_calendar(planner):
    import events
    r = seed(planner)
    call(planner, "add_event", {"name": "Dinner", "date": "2026-10-13"})
    assert events.week_items(7) == [("2026-10-13", "Event: Dinner")]
    assert events.week_items(11) == [("2026-10-13", "Event: Dinner"), ("2026-10-24", "Event: Birthday party at 19:00")]
    items = events.calendar_items(date(2026, 10, 20), date(2026, 10, 31))
    assert items == [(f"event-{r['id']}", date(2026, 10, 24), "Event: Birthday party (19:00, Home)", "event")]
    assert events.calendar_items(date(2026, 11, 1), date(2026, 11, 30)) == []


def test_year_lines_and_timeline(planner):
    import events
    r = seed(planner)
    call(planner, "add_event", {"name": "Dinner", "date": "2026-10-30"})
    call(planner, "add_event_guests", {"event": "dinner", "guests": "Ali; Can +1"})
    assert events.year_lines(2026) == [] and events.timeline_events("2026-01-01", "2026-12-31") == []
    planner.set_now(datetime(2026, 12, 8, 9, 0))
    assert events.year_lines(2026) == ["Hosted 2 events: Birthday party (2 guests), Dinner (3 guests)"]
    assert events.year_lines(2025) == []
    assert events.timeline_events("2026-10-01", "2026-10-31") == [
        ("2026-10-24", "events", "Hosted Birthday party with 2 guests"), ("2026-10-30", "events", "Hosted Dinner with 3 guests")]
    assert events.timeline_events("2026-10-25", "2026-10-29") == []
    assert r["id"]


def test_search_and_repair_hints(planner):
    import events
    r = seed(planner)
    call(planner, "update_event", {"event": "birthday", "fields": {"notes": "Surprise!"}})
    r = rows()[0]
    assert events.search_text(r) == "Birthday party Home Surprise! Ali Can Ayse Ali Veli Deniz Emre"
    assert events.search_label(r) == f"Event 2026-10-24: Birthday party [id={r['id']}]"
    assert events.repair_hint(r) is None and events.valid(r)
    assert events.repair_hint({"id": "a1", "date": "2026-10-01"}) == (
        "the event has no name", "update_event(event='a1', fields={'name': '...'}) or delete_event(event='a1')")
    assert events.repair_hint({"id": "a1", "name": "X", "date": "soon"})[1] == \
        "update_event(event='a1', fields={'date': 'YYYY-MM-DD'}) or delete_event(event='a1')"
    assert "fields={'time': ''}" in events.repair_hint({"id": "a1", "name": "X", "date": "2026-10-01", "time": "7pm"})[1]
    assert "budget" in events.repair_hint({"id": "a1", "name": "X", "date": "2026-10-01", "budget": "lots"})[0]
    assert events.repair_hint({"id": "a1", "name": "X", "date": "2026-10-01", "guests": "Ali"}) == (
        "the guests list cannot be read", "delete_event(event='a1')")
    assert events.search_text(5) == "" and events.search_label({}) == "Event ?: (no name) [id=None]"


def test_repair_hint_calls_work(planner):
    import events, storage
    seed(planner)
    data = rows()
    data.append({"id": "bad1", "name": "Broken", "date": "2026-13-40", "guests": [], "costs": []})
    storage.save_events(data)
    hint = events.repair_hint(rows()[1])
    assert "update_event(event='bad1'" in hint[1]
    assert "cannot be read; see get_repair_suggestions" in call(planner, "get_event", {"event": "bad1"})
    assert call(planner, "update_event", {"event": "bad1", "fields": {"date": "2026-11-02"}}).startswith("Updated Broken")
    assert events.valid(rows()[1])


def test_junk_rows_are_ignored(planner):
    import events, storage
    r = seed(planner)
    data = rows()
    data[0]["guests"] += [5, {"name": ""}, {"name": "Odd", "rsvp": "whatever", "plus": "x"}]
    data[0]["costs"] = [7, {"date": "bad", "amount": 5}, {"date": "2026-10-01", "amount": "x"},
                        {"id": "c1", "date": "2026-10-02", "what": "Cake", "amount": 100}]
    data[0]["task_ids"] = [3, None, "nope"]
    data += [4, "x", {"id": "j1", "name": "Junk", "date": "never"}, {"id": "j2", "name": "", "date": "2026-10-20"},
             {"id": "j3", "name": "Bad time", "date": "2026-10-20", "time": 9}]
    storage.save_events(data)
    out = call(planner, "get_event", {})
    assert "Birthday party" in out and "Junk" not in out and out.endswith("3 events cannot be read; see get_repair_suggestions.")
    page = call(planner, "get_event", {"event": r["id"]})
    assert "Guests: 6 invited, headcount 2" in page and "  Odd [id=None]" in page
    assert "- 2026-10-02 Cake: 100.00 [id=c1]" in page and "To do" not in page
    assert "Budget: 5,000.00, spent 100.00, 4,900.00 left." in page
    planner.set_now(datetime(2026, 10, 20, 9, 0))
    assert events.nudges() == ["3 guests have not answered for Birthday party (in 4 days)."]
    assert len(events.week_items(7)) == 1 and events.calendar_items(date(2026, 1, 1), date(2026, 12, 31))
    assert call(planner, "set_rsvp", {"event": r["id"], "guest": "odd", "rsvp": "yes"}).startswith("Odd: yes")
    storage.save_events({"not": "a list"})
    assert call(planner, "get_event", {}) == "No events yet. Plan one with add_event."


JUNK = [None, 5, 2.5, True, [], ["x"], {}, {"a": 1}, "", "   ", float("nan")]
TOOLS = ["add_event", "add_event_guests", "set_rsvp", "add_event_task", "log_event_cost", "get_event", "update_event",
         "delete_event"]
KEYS = ["event", "name", "date", "time", "place", "budget", "notes", "guests", "guest", "rsvp", "plus", "diet", "note",
        "text", "days_before", "amount", "what", "log_expense", "fields"]


def test_junk_input_never_raises(planner):
    import events
    seed(planner)
    for tool in TOOLS:
        assert isinstance(events.run_tool(tool, None), str)
        assert isinstance(events.run_tool(tool, [1, 2]), str)
        for junk in JUNK:
            for key in KEYS:
                out = call(planner, tool, {"event": "Birthday party", key: junk}) if tool != "delete_event" else \
                    call(planner, tool, {"event": junk})
                assert isinstance(out, str) and out
    assert events.run_tool("nope", {}) == "Unknown event tool: nope"
    assert any(r.get("name") == "Birthday party" for r in rows() if isinstance(r, dict))


def test_the_only_upcoming_event_is_the_default(planner):
    planner.set_now(datetime(2026, 9, 1, 9, 0))
    call(planner, "add_event", {"name": "Picnic", "date": "2026-09-02"})
    planner.set_now(datetime(2026, 10, 13, 9, 0))
    call(planner, "add_event", {"name": "Dinner", "date": "2026-10-20"})
    assert call(planner, "add_event_guests", {"guests": "Ali"}).startswith("Added 1 guest to Dinner: Ali.")
    call(planner, "add_event", {"name": "Lunch", "date": "2026-10-21"})
    assert call(planner, "set_rsvp", {"guest": "Ali", "rsvp": "yes"}).startswith("RSVP not saved: say which event")
    assert call(planner, "get_event", {"event": "brunch"}) == ("Cannot show the event: no event matches 'brunch'. "
                                                               "Use get_event to see them.")


def test_nudge_window_is_seven_days(planner):
    import events
    call(planner, "add_event", {"name": "Dinner", "date": "2026-10-21"})
    call(planner, "add_event_guests", {"event": "dinner", "guests": ["Ali", "Can"]})
    assert events.nudges() == [] and events.agenda_lines() == []
    planner.set_now(datetime(2026, 10, 14, 9, 0))
    assert events.nudges() == ["2 guests have not answered for Dinner (in 7 days)."]
    assert events.nudges(0) == []


def test_guest_limit(planner, monkeypatch):
    import events
    monkeypatch.setattr(events, "MAX_GUESTS", 3)
    call(planner, "add_event", {"name": "Dinner", "date": "2026-10-21"})
    call(planner, "add_event_guests", {"event": "dinner", "guests": "A; B"})
    before = rows()
    assert call(planner, "add_event_guests", {"event": "dinner", "guests": "C; D"}) == \
        "Guests not added: an event can have at most 3 guests."
    assert rows() == before


def test_hooks_on_an_empty_store(planner):
    import events
    assert events.nudges() == [] and events.agenda_lines() == [] and events.week_items(7) == []
    assert events.calendar_items(date(2026, 1, 1), date(2026, 12, 31)) == [] and events.year_lines(2026) == []
    assert events.timeline_events("2000-01-01", "2100-01-01") == [] and events.events() == []
