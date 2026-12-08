"""Time tracking and invoices."""

from __future__ import annotations

import copy
import re
from datetime import date, datetime

import pytest


def at(p, month, day=1, hour=9, minute=0, second=0, year=2026):
    p.set_now(datetime(year, month, day, hour, minute, second))


def tool(p):
    import timetracking

    def call(name, inp=None):
        return timetracking.run_tool(name, inp if inp is not None else {}, dispatch=p.dispatch_tool)
    return call


def rows():
    import storage
    return storage.load_timelog()


def ids(text):
    return re.findall(r"\[(?:id|entry)=(\w+)\]", text)


def seed(p):
    t = tool(p)
    t("add_client", {"name": "Acme", "rate": 80, "currency_note": "EUR"})
    t("add_client", {"name": "Globex", "rate": "45.5"})
    t("log_time", {"client": "Globex", "hours": 2.5, "project": "API", "date": "2026-10-01"})
    t("log_time", {"client": "Acme", "minutes": 90, "project": "Website", "date": "2026-10-12", "note": "header"})
    t("log_time", {"client": "Acme", "minutes": 45, "billable": "no", "note": "call"})
    return t


# ------------------------------------------------------------------ clients

def test_add_client_and_update_rate(planner):
    t = tool(planner)
    assert re.fullmatch(r"Client added: Acme, 80\.00 EUR an hour \[id=\w{8}\]\. Track time with start_timer or log_time\.",
                        t("add_client", {"name": " Acme ", "rate": "80", "currency_note": "EUR"}))
    assert t("add_client", {"name": "Hobby"}).startswith("Client added: Hobby, no hourly rate yet [id=")
    assert t("add_client", {"name": "acme"}) == ("Client not added: there is already a client called 'Acme'. "
                                                 "Give a rate or currency_note to change them.")
    assert t("add_client", {"name": "acme", "rate": 92.5}) == \
        "Client Acme updated: 92.50 EUR an hour. Invoices already sent keep their amounts."
    assert [r["rate"] for r in rows()] == [92.5, 0.0]


@pytest.mark.parametrize("inp", [
    {}, {"name": ""}, {"name": 5}, {"name": ["Acme"]}, {"name": "x" * 61}, {"name": "A", "rate": -1},
    {"name": "A", "rate": "lots"}, {"name": "A", "rate": True}, {"name": "A", "rate": 100001},
    {"name": "A", "rate": float("nan")}, {"name": "A", "currency_note": {"x": 1}}, {"name": "A", "currency_note": "y" * 21},
])
def test_add_client_refusals_change_nothing(planner, inp):
    t = tool(planner)
    t("add_client", {"name": "Acme", "rate": 80})
    before = copy.deepcopy(rows())
    assert t("add_client", inp).startswith("Client not added: ")
    assert rows() == before


def test_delete_client_keeps_entries_and_refuses_with_open_invoices(planner):
    t = seed(planner)
    t("create_invoice", {"client": "Acme"})
    before = copy.deepcopy(rows())
    assert t("delete_client", {"client": "acme"}) == ("Client not deleted: Acme has 1 open invoice (2026-001). "
                                                      "Mark them paid with mark_invoice_paid first.")
    assert rows() == before
    t("mark_invoice_paid", {"invoice": "2026-001", "log_income": False})
    assert t("delete_client", {"client": "acme"}) == \
        "Deleted client Acme. Its 2 time entries and 1 invoice stay, shown as deleted client."
    out = t("get_timesheet", {})
    assert "deleted client: 2h 15m (1h 30m billable, 45m not billable)" in out
    assert "- 2026-10-12 deleted client / Website: 1h 30m, header, invoice 2026-001 [entry=" in out
    assert t("delete_client", {"client": "Nobody"}).startswith("Client not deleted: no client matches 'Nobody'.")


# ------------------------------------------------------------------ timer

def test_timer_runs_past_midnight_and_is_recorded_on_its_start_date(planner):
    t = tool(planner)
    t("add_client", {"name": "Acme", "rate": 80})
    at(planner, 10, 12, 22, 30)
    out = t("start_timer", {"project": "Website", "note": "header"})     # the only client is the default
    assert re.fullmatch(r"Timer started for Acme / Website at 22:30 \[id=\w{8}\]\. Stop it with stop_timer\.", out)
    at(planner, 10, 13, 1, 10, 20)
    out = t("stop_timer", {})
    assert re.fullmatch(r"Timer stopped: 2h 41m for Acme / Website on 2026-10-12 \(from 22:30\) \[entry=\w{8}\]\.", out)
    e = [r for r in rows() if r["kind"] == "entry"]
    assert len(e) == 1 and e[0]["minutes"] == 161 and e[0]["note"] == "header" and e[0]["billable"] is True
    assert not [r for r in rows() if r["kind"] == "timer"]


def test_second_timer_is_refused_and_says_which(planner):
    t = tool(planner)
    t("add_client", {"name": "Acme", "rate": 80})
    t("add_client", {"name": "Globex", "rate": 50})
    at(planner, 10, 13, 8, 15)
    t("start_timer", {"client": "acme", "project": "Website"})
    before = copy.deepcopy(rows())
    assert t("start_timer", {"client": "Globex"}) == ("Timer not started: a timer is already running for Acme / Website "
                                                      "since 08:15. Stop it with stop_timer first.")
    at(planner, 10, 14, 7, 0)
    assert "since 2026-10-13 08:15" in t("start_timer", {"client": "Globex"})
    assert rows() == before


def test_stop_timer_minimum_one_minute_and_note_override(planner):
    t = tool(planner)
    t("add_client", {"name": "Acme", "rate": 80})
    at(planner, 10, 13, 9, 0, 0)
    t("start_timer", {"client": "Acme", "note": "first"})
    at(planner, 10, 13, 9, 0, 5)
    assert t("stop_timer", {"note": "quick fix"}).startswith("Timer stopped: 1m for Acme on 2026-10-13 (from 09:00)")
    assert rows()[-1]["note"] == "quick fix"
    assert t("stop_timer", {}) == "Timer not stopped: no timer is running. Start one with start_timer."


def test_timer_of_exactly_16_hours_is_kept_but_longer_is_refused(planner):
    t = tool(planner)
    t("add_client", {"name": "Acme", "rate": 80})
    at(planner, 10, 12, 16, 0)
    t("start_timer", {"client": "Acme"})
    tid = [r for r in rows() if r["kind"] == "timer"][0]["id"]
    at(planner, 10, 13, 8, 0, 1)
    before = copy.deepcopy(rows())
    assert t("stop_timer", {}) == (
        "Timer not stopped: the timer for Acme has run 16h 01m since 2026-10-12 16:00, more than 16 hours, so it was "
        f"kept. Log the real time with log_time(client='Acme', hours=..., date='2026-10-12') and discard the timer "
        f"with delete_time_entry(entry='{tid}').")
    assert rows() == before
    assert t("delete_time_entry", {"entry": tid}) == "Discarded the timer for Acme started 2026-10-12 16:00."
    t("start_timer", {"client": "Acme"})
    at(planner, 10, 14, 0, 0)
    assert t("stop_timer", {}).startswith("Timer stopped: 16h for Acme on 2026-10-13")


def test_timer_shows_in_timesheet_agenda_and_nudge_after_8_hours(planner):
    import timetracking as tt
    t = tool(planner)
    t("add_client", {"name": "Acme", "rate": 80})
    assert tt.nudges() == [] and tt.agenda_lines() == []
    at(planner, 10, 13, 8, 0)
    tid = ids(t("start_timer", {"client": "Acme", "project": "Website", "note": "header"}))[0]
    at(planner, 10, 13, 9, 30)
    assert t("get_timesheet", {}) == (
        f"Timer running: Acme / Website since 08:00 (1h 30m so far, header) [id={tid}]\n"
        "Timesheet for the last 30 days (2026-09-14 to 2026-10-13):\nNo time in this window.")
    assert tt.agenda_lines() == ["Timer running: Acme / Website since 08:00 (1h 30m)"]
    assert tt.nudges() == []
    at(planner, 10, 13, 16, 1)
    assert tt.nudges() == ["The timer for Acme / Website is still running since 08:00 (8h 01m). Stop it with stop_timer."]


# ------------------------------------------------------------------ log_time

def test_log_time_messages(planner):
    t = tool(planner)
    t("add_client", {"name": "Acme", "rate": 80})
    assert re.fullmatch(r"Logged 1h 15m for Acme / Site on 2026-10-10 \[entry=\w{8}\]\.",
                        t("log_time", {"client": "Acme", "hours": "1,25", "project": "Site", "date": "2026-10-10"}))
    assert t("log_time", {"client": "Acme", "minutes": 1440, "billable": False}).startswith(
        "Logged 24h for Acme on 2026-10-13, not billable [entry=")
    assert t("log_time", {"client": "acme", "minutes": "1", "billable": "YES"}).startswith("Logged 1m for Acme")


@pytest.mark.parametrize("inp", [
    {"client": "Acme"}, {"client": "Acme", "minutes": 30, "hours": 1}, {"client": "Acme", "minutes": 0},
    {"client": "Acme", "minutes": 1441}, {"client": "Acme", "minutes": 30.5}, {"client": "Acme", "hours": 24.1},
    {"client": "Acme", "hours": 0.001}, {"client": "Acme", "hours": 1e308}, {"client": "Acme", "minutes": "abc"},
    {"client": "Acme", "minutes": [30]}, {"client": "Acme", "minutes": True}, {"client": "Acme", "minutes": 30, "billable": "maybe"},
    {"client": "Acme", "minutes": 30, "billable": 1}, {"client": "Acme", "minutes": 30, "date": "2026-10-14"},
    {"client": "Acme", "minutes": 30, "date": "2025-01-01"}, {"client": "Acme", "minutes": 30, "date": 20261001},
    {"client": "Nobody", "minutes": 30}, {"client": 7, "minutes": 30}, {"minutes": 30},
    {"client": "Acme", "minutes": 30, "project": "p" * 61}, {"client": "Acme", "minutes": 30, "note": {"a": 1}},
])
def test_log_time_refusals_change_nothing(planner, inp):
    t = tool(planner)
    t("add_client", {"name": "Acme", "rate": 80})
    t("add_client", {"name": "Acme Labs", "rate": 80})
    before = copy.deepcopy(rows())
    assert t("log_time", inp).startswith("Time not logged: ")
    assert rows() == before


def test_ambiguous_and_missing_client(planner):
    t = tool(planner)
    assert t("log_time", {"client": "x", "minutes": 5}) == "Time not logged: no clients yet. Add one with add_client."
    t("add_client", {"name": "Acme", "rate": 80})
    t("add_client", {"name": "Acme Labs", "rate": 80})
    assert t("log_time", {"client": "Ac", "minutes": 5}) == \
        "Time not logged: 'Ac' matches 2 clients (Acme; Acme Labs). Use the full name or the id."
    assert t("log_time", {"client": "acme", "minutes": 5}).startswith("Logged 5m for Acme on")
    assert t("start_timer", {}).startswith("Timer not started: say which client")


# ------------------------------------------------------------------ timesheet

def test_timesheet_full(planner):
    t = seed(planner)
    out = t("get_timesheet", {})
    e = {r["note"] or r["project"]: r["id"] for r in rows() if r["kind"] == "entry"}
    assert out == (
        "Timesheet for the last 30 days (2026-09-14 to 2026-10-13):\n"
        "Acme at 80.00 EUR an hour: 2h 15m (1h 30m billable, 45m not billable)\n"
        "  - Website: 1h 30m\n"
        "  - (no project): 45m\n"
        "  Not invoiced yet: 1h 30m worth 120.00 EUR.\n"
        "Globex at 45.50 an hour: 2h 30m (2h 30m billable)\n"
        "  - API: 2h 30m\n"
        "  Not invoiced yet: 2h 30m worth 113.75.\n"
        "Total: 4h 45m, 4h billable.\n"
        "Entries:\n"
        f"- 2026-10-13 Acme: 45m, call, not billable [entry={e['call']}]\n"
        f"- 2026-10-12 Acme / Website: 1h 30m, header [entry={e['header']}]\n"
        f"- 2026-10-01 Globex / API: 2h 30m [entry={e['API']}]")


def test_timesheet_filters_window_and_unbilled_outside_window(planner):
    t = seed(planner)
    out = t("get_timesheet", {"client": "glob", "days": "5"})
    assert out == ("Timesheet for the last 5 days (2026-10-09 to 2026-10-13), Globex:\n"
                   "Globex at 45.50 an hour: 0m (0m billable)\n"
                   "  Not invoiced yet: 2h 30m worth 113.75.")
    out = t("get_timesheet", {"project": "web"})
    assert "Acme at 80.00 EUR an hour: 1h 30m (1h 30m billable)\n  - Website: 1h 30m\n" in out and "Globex" not in out
    assert t("get_timesheet", {"days": 1, "client": "Acme"}).endswith("Entries:\n- 2026-10-13 Acme: 45m, call, not billable "
                                                                       f"[entry={rows()[-1]['id']}]")


def test_timesheet_limits_entries_to_20(planner):
    t = tool(planner)
    t("add_client", {"name": "Acme", "rate": 60})
    for day in range(1, 26):
        t("log_time", {"client": "Acme", "minutes": 10, "date": f"2026-09-{day + 5:02d}"})
    out = t("get_timesheet", {"days": 60})
    assert "Entries (20 most recent of 25):" in out
    assert out.count("[entry=") == 20 and "2026-09-30" in out and "2026-09-10" not in out
    assert "Not invoiced yet: 4h 10m worth 250.00." in out


def test_timesheet_empty_and_bad_input(planner):
    t = tool(planner)
    assert t("get_timesheet", {}) == "No time tracked yet. Add a client with add_client, then use start_timer or log_time."
    t("add_client", {"name": "Acme", "rate": 60})
    assert t("get_timesheet", {}) == ("Timesheet for the last 30 days (2026-09-14 to 2026-10-13):\n"
                                      "No time in this window.")
    for days in (0, 367, "x", 2.5, True, [1]):
        assert t("get_timesheet", {"days": days}) == "Cannot show the timesheet: days must be a whole number from 1 to 366."
    assert t("get_timesheet", {"client": "Zed"}).startswith("Cannot show the timesheet: no client matches 'Zed'.")


# ------------------------------------------------------------------ invoices

def test_create_invoice_numbers_rounding_and_marks_entries(planner):
    t = seed(planner)
    t("log_time", {"client": "Globex", "minutes": 7, "date": "2026-10-02"})
    out = t("create_invoice", {"client": "glob"})
    inv = [r for r in rows() if r["kind"] == "invoice"][0]
    assert out == (f"Invoice 2026-001 for Globex: 2h 37m (2 entries, 2026-10-01 to 2026-10-02) at 45.50 an hour = "
                   f"119.06, due 2026-10-27 [id={inv['id']}].")
    assert inv["amount"] == 119.06 and inv["minutes"] == 157 and inv["status"] == "sent" and inv["paid_on"] is None
    assert all(r["invoice_id"] == inv["id"] for r in rows() if r["kind"] == "entry" and r["client_id"] == inv["client_id"])
    assert t("create_invoice", {"client": "Acme", "due_days": 0}).startswith(
        "Invoice 2026-002 for Acme: 1h 30m (1 entry, 2026-10-12) at 80.00 EUR an hour = 120.00 EUR, due 2026-10-13 [id=")
    before = copy.deepcopy(rows())
    assert t("create_invoice", {"client": "Acme"}) == \
        "Invoice not created: nothing to bill for Acme: no billable time that is not invoiced yet."
    assert rows() == before
    at(planner, 1, 5, year=2027)
    t("log_time", {"client": "Acme", "minutes": 60})
    assert t("create_invoice", {"client": "Acme"}).startswith("Invoice 2027-001 for Acme")


def test_create_invoice_days_window_and_refusals(planner):
    t = seed(planner)
    assert t("create_invoice", {"client": "Globex", "days": 7}) == \
        "Invoice not created: nothing to bill for Globex in the last 7 days: no billable time that is not invoiced yet."
    t("add_client", {"name": "Hobby"})
    t("log_time", {"client": "Hobby", "minutes": 30})
    before = copy.deepcopy(rows())
    assert t("create_invoice", {"client": "Hobby"}) == ("Invoice not created: Hobby has no hourly rate. "
                                                        "Set one with add_client(name='Hobby', rate=...).")
    for bad in ({"client": "Acme", "days": 0}, {"client": "Acme", "due_days": -1}, {"client": "Acme", "due_days": 366},
                {"client": "Acme", "due_days": "soon"}, {"client": None}, {"client": ["Acme"]}):
        assert t("create_invoice", bad).startswith("Invoice not created: ")
    assert rows() == before
    out = t("create_invoice", {"client": "Acme", "days": 2})
    assert "1h 30m (1 entry, 2026-10-12)" in out


def test_mark_paid_logs_income_through_dispatch(planner):
    t = seed(planner)
    t("create_invoice", {"client": "Acme"})
    at(planner, 10, 20)
    out = t("mark_invoice_paid", {"invoice": "001", "date": "2026-10-19"})
    lines = out.splitlines()
    assert lines[0] == "Invoice 2026-001 (Acme, 120.00 EUR) marked paid on 2026-10-19."
    assert lines[1].startswith("Logged: Income 120 (Invoice 2026-001 Acme) on 2026-10-19")
    import storage
    assert [(r["amount"], r["source"], r["date"]) for r in storage.load_income()] == \
        [(120.0, "Invoice 2026-001 Acme", "2026-10-19")]
    before = copy.deepcopy(rows())
    assert t("mark_invoice_paid", {"invoice": "2026-001"}) == \
        "Invoice not marked paid: invoice 2026-001 was already paid on 2026-10-19."
    assert rows() == before


def test_mark_paid_without_income_and_refusals(planner):
    import storage
    import timetracking as tt
    t = seed(planner)
    t("create_invoice", {"client": "Acme"})
    before = copy.deepcopy(rows())
    for bad in ({"invoice": "2026-001", "date": "2026-10-12"}, {"invoice": "2026-001", "date": "2026-10-14"},
                {"invoice": "2026-001", "log_income": "perhaps"}, {"invoice": "2099"}, {"invoice": 1}, {}):
        assert t("mark_invoice_paid", bad).startswith("Invoice not marked paid: ")
    assert rows() == before
    assert t("mark_invoice_paid", {"invoice": "2026-001", "log_income": "no"}) == \
        "Invoice 2026-001 (Acme, 120.00 EUR) marked paid on 2026-10-13."
    assert storage.load_income() == []
    t("create_invoice", {"client": "Globex"})
    assert tt.run_tool("mark_invoice_paid", {"invoice": "2026-002"}) == \
        "Invoice 2026-002 (Globex, 113.75) marked paid on 2026-10-13."     # no dispatch: no income line


def test_get_invoices_filters_and_overdue(planner):
    t = seed(planner)
    assert t("get_invoices", {}) == "No invoices yet. Create one with create_invoice."
    a = ids(t("create_invoice", {"client": "Acme", "due_days": 3}))[0]
    g = ids(t("create_invoice", {"client": "Globex"}))[0]
    at(planner, 10, 20)
    assert t("get_invoices", {}) == (
        "Open invoices: 2, outstanding 113.75 + 120.00 EUR (1 overdue).\n"
        f"- 2026-001 Acme: 120.00 EUR for 1h 30m, sent 2026-10-13, OVERDUE since 2026-10-16 (4 days) [id={a}]\n"
        f"- 2026-002 Globex: 113.75 for 2h 30m, sent 2026-10-13, due 2026-10-27 [id={g}]")
    t("mark_invoice_paid", {"invoice": "2026-001", "log_income": False})
    assert t("get_invoices", {"filter": "PAID"}) == (
        "Paid invoices: 1, received 120.00 EUR.\n"
        f"- 2026-001 Acme: 120.00 EUR for 1h 30m, sent 2026-10-13, paid 2026-10-20 [id={a}]")
    assert t("get_invoices", {"filter": "all"}).startswith("All invoices: 2 (1 open, 1 paid), 113.75 + 120.00 EUR in all.")
    at(planner, 10, 27)
    assert "due today" in t("get_invoices", {"filter": "open"})
    t("mark_invoice_paid", {"invoice": "2026-002", "log_income": False})
    assert t("get_invoices", {}) == "No open invoices."
    assert t("get_invoices", {"filter": "late"}) == "Cannot show invoices: filter must be open, paid or all."
    assert t("get_invoices", {"filter": 3}) == "Cannot show invoices: filter must be open, paid or all."


# ------------------------------------------------------------------ deleting entries

def test_delete_time_entry_latest_by_id_and_invoiced(planner):
    t = seed(planner)
    assert t("delete_time_entry", {}) == "Removed 45m for Acme on 2026-10-13."
    t("create_invoice", {"client": "Acme"})
    before = copy.deepcopy(rows())
    assert t("delete_time_entry", {}) == "Entry not removed: that entry is on invoice 2026-001, so it stays."
    inv = [r for r in rows() if r["kind"] == "invoice"][0]
    client = [r for r in rows() if r["kind"] == "client"][0]
    assert t("delete_time_entry", {"entry": inv["id"]}) == "Entry not removed: that is invoice 2026-001; invoices are kept."
    assert t("delete_time_entry", {"entry": client["id"]}) == "Entry not removed: that is a client; use delete_client."
    assert t("delete_time_entry", {"entry": "nope"}) == "Entry not removed: no entry 'nope'. get_timesheet shows the ids."
    assert t("delete_time_entry", {"entry": 12}) == "Entry not removed: entry must be an entry id from get_timesheet."
    assert rows() == before
    gid = [r for r in rows() if r["kind"] == "entry" and r["project"] == "API"][0]["id"]
    assert t("delete_time_entry", {"entry": gid.upper()}) == "Removed 2h 30m for Globex / API on 2026-10-01."


def test_delete_time_entry_with_nothing(planner):
    assert tool(planner)("delete_time_entry", {}) == "Entry not removed: there are no time entries yet."


# ------------------------------------------------------------------ junk and repair

def test_junk_rows_are_ignored_and_have_repair_hints(planner):
    import storage
    import timetracking as tt
    t = seed(planner)
    good = copy.deepcopy(rows())
    cid = good[0]["id"]
    junk = [
        "text", 5, None, ["x"],
        {"id": "j1", "kind": "entry", "client_id": cid, "date": "soon", "minutes": 30, "billable": True},
        {"id": "j2", "kind": "entry", "client_id": cid, "date": "2026-10-10", "minutes": "30", "billable": True},
        {"id": "j3", "kind": "timer", "client_id": cid, "started": "yesterday"},
        {"id": "j4", "kind": "invoice", "client_id": cid, "number": "2026-005", "date": "2026-10-01", "status": "sent"},
        {"id": "j5", "kind": "client", "name": "Broken", "rate": "lots"},
        {"id": "j6", "kind": "client", "name": None, "rate": 5},
        {"id": "j7", "kind": "mystery"},
        {"id": "j8", "kind": "entry", "client_id": cid, "date": "2026-10-10", "minutes": 20, "billable": True,
         "invoice_id": "j4"},
    ]
    storage.save_timelog(good + junk)
    out = t("get_timesheet", {})
    # j8 is a readable entry: it counts, and its missing invoice shows as "?"
    assert "Acme at 80.00 EUR an hour: 2h 35m (1h 50m billable, 45m not billable)" in out and "Broken" not in out
    assert "  Not invoiced yet: 1h 30m worth 120.00 EUR." in out and "- 2026-10-10 Acme: 20m, invoice ? [entry=j8]" in out
    assert t("start_timer", {"client": "Acme"}).startswith("Timer started")      # the junk timer does not block
    t("stop_timer", {})
    assert t("create_invoice", {"client": "Globex"}).startswith("Invoice 2026-006 for Globex")   # numbers skip junk ones
    assert tt.nudges(5) == [] and tt.week_items(30)[0][1].startswith("Invoice 2026-006 Globex due")
    hints = {r["id"]: tt.repair_hint(r) for r in rows() if isinstance(r, dict)}
    assert hints[cid] is None
    assert hints["j1"] == ("time entry with an unreadable client, date, minutes or billable flag",
                           "delete_time_entry(entry='j1')")
    assert hints["j3"] == ("timer with an unreadable start time", "delete_time_entry(entry='j3')")
    assert hints["j4"][1] == "delete_time_entry(entry='j4')" and "billable again" in hints["j4"][0]
    assert hints["j5"] == ("client 'Broken' has no readable hourly rate", "add_client(name='Broken', rate=0)")
    assert hints["j6"] == ("client with an unreadable name, rate or date", "delete_client(client='j6')")
    assert hints["j7"] == ("time log row of an unknown kind", "delete_time_entry(entry='j7')")
    assert tt.repair_hint("text") is None
    # the fixes work
    assert t("add_client", {"name": "broken", "rate": 0}).startswith("Client Broken updated")
    assert tt.valid([r for r in rows() if isinstance(r, dict) and r["id"] == "j5"][0])
    assert t("delete_time_entry", {"entry": "j4"}) == "Removed the unreadable row j4. 1 time entry can be invoiced again."
    assert t("delete_time_entry", {"entry": "j3"}) == "Removed the unreadable row j3."
    assert t("delete_client", {"client": "j6"}) == "Deleted client None."
    assert [r for r in rows() if isinstance(r, dict) and r["id"] == "j8"][0]["invoice_id"] is None


def test_store_that_is_not_a_list_reads_as_empty(planner):
    import storage
    import timetracking as tt
    storage.save_timelog({"oops": 1})
    t = tool(planner)
    assert t("get_timesheet", {}).startswith("No time tracked yet.")
    assert tt.nudges() == [] and tt.agenda_lines() == [] and tt.week_items(7) == [] and tt.year_lines(2026) == []
    assert tt.calendar_items(date(2026, 1, 1), date(2026, 12, 31)) == [] and tt.timeline_events("2026", "2027") == []


@pytest.mark.parametrize("name", ["add_client", "start_timer", "stop_timer", "log_time", "get_timesheet", "create_invoice",
                                  "mark_invoice_paid", "get_invoices", "delete_time_entry", "delete_client"])
def test_run_tool_never_raises_on_junk_input(planner, name):
    import timetracking as tt
    seed(planner)
    for junk in (None, 0, 3.5, [], [1, 2], {}, {"a": 1}, "x", True, float("inf")):
        inp = {k: junk for k in ("name", "rate", "currency_note", "client", "project", "note", "minutes", "hours",
                                 "date", "billable", "days", "due_days", "invoice", "log_income", "filter", "entry")}
        assert isinstance(tt.run_tool(name, inp, dispatch=planner.dispatch_tool), str)
    assert isinstance(tt.run_tool(name, None), str) and isinstance(tt.run_tool(name, [1]), str)
    assert tt.run_tool("start_the_clock", {}) == "Unknown time tracking tool: start_the_clock"


# ------------------------------------------------------------------ hooks

def test_nudges_agenda_and_week_for_invoices(planner):
    import timetracking as tt
    t = seed(planner)
    t("log_time", {"client": "Globex", "hours": 9, "date": "2026-10-05"})
    assert tt.agenda_lines() == ["Globex: 11h 30m not invoiced yet (create_invoice)"]
    t("create_invoice", {"client": "Acme", "due_days": 0})
    t("create_invoice", {"client": "Globex", "due_days": 5})
    assert tt.agenda_lines() == ["Invoice 2026-001 Acme due today (120.00 EUR)"]
    assert tt.week_items(7) == [("2026-10-13", "Invoice 2026-001 Acme due (120.00 EUR)"),
                                ("2026-10-18", "Invoice 2026-002 Globex due (523.25)")]
    assert tt.week_items(3) == [("2026-10-13", "Invoice 2026-001 Acme due (120.00 EUR)")]
    assert tt.nudges() == []
    at(planner, 10, 20)
    assert tt.nudges() == ["2 invoices overdue: 2026-001 Acme (due 2026-10-13), 2026-002 Globex (due 2026-10-18). "
                           "Record payments with mark_invoice_paid."]
    assert tt.agenda_lines() == ["Invoice 2026-001 Acme overdue since 2026-10-13 (120.00 EUR)",
                                 "Invoice 2026-002 Globex overdue since 2026-10-18 (523.25)"]
    assert tt.week_items(7)[0] == ("2026-10-20", "Invoice 2026-001 Acme overdue (120.00 EUR)")
    t("mark_invoice_paid", {"invoice": "2026-001", "log_income": False})
    t("mark_invoice_paid", {"invoice": "2026-002", "log_income": False})
    assert tt.nudges() == [] and tt.agenda_lines() == [] and tt.week_items(7) == []


def test_nudges_put_overdue_invoices_before_a_long_timer(planner):
    import timetracking as tt
    t = seed(planner)
    t("create_invoice", {"client": "Acme", "due_days": 0})
    t("start_timer", {"client": "Globex"})
    at(planner, 10, 14, 9, 0)
    out = tt.nudges(2)
    assert out[0].startswith("1 invoice overdue: 2026-001 Acme (due 2026-10-13).")
    assert out[1] == "The timer for Globex is still running since 2026-10-13 09:00 (24h). Stop it with stop_timer."
    assert tt.nudges() == out[:1] and tt.nudges(0) == []


def test_calendar_items_open_invoices_only(planner):
    import timetracking as tt
    t = seed(planner)
    a = ids(t("create_invoice", {"client": "Acme"}))[0]
    g = ids(t("create_invoice", {"client": "Globex", "due_days": 30}))[0]
    assert tt.calendar_items(date(2026, 10, 1), date(2026, 11, 30)) == [
        (f"invoice-{a}", date(2026, 10, 27), "Invoice 2026-001 due: Acme 120.00 EUR", "invoice"),
        (f"invoice-{g}", date(2026, 11, 12), "Invoice 2026-002 due: Globex 113.75", "invoice")]
    assert tt.calendar_items(date(2026, 10, 28), date(2026, 11, 12)) == [
        (f"invoice-{g}", date(2026, 11, 12), "Invoice 2026-002 due: Globex 113.75", "invoice")]
    t("mark_invoice_paid", {"invoice": "2026-002", "log_income": False})
    assert [x[0] for x in tt.calendar_items(date(2026, 1, 1), date(2026, 12, 31))] == [f"invoice-{a}"]


def test_year_lines_and_timeline(planner):
    import timetracking as tt
    t = seed(planner)
    assert tt.year_lines(2026) == ["Time tracked: 4h 45m (4h billable) for 2 clients"]
    t("create_invoice", {"client": "Acme"})
    t("create_invoice", {"client": "Globex"})
    at(planner, 1, 10, year=2027)
    t("mark_invoice_paid", {"invoice": "2026-002", "log_income": False})
    assert tt.year_lines(2026) == ["Time tracked: 4h 45m (4h billable) for 2 clients",
                                   "Invoiced 113.75 + 120.00 EUR in 2 invoices"]
    assert tt.year_lines(2027) == ["113.75 paid"]
    assert tt.year_lines(2025) == []
    assert tt.timeline_events("2027-01-01", "2027-12-31") == [("2027-01-10", "invoices", "Invoice 2026-002 paid by Globex")]
    assert tt.timeline_events("2026-01-01", "2026-12-31") == []


def test_search_text_and_label(planner):
    import timetracking as tt
    t = seed(planner)
    t("create_invoice", {"client": "Acme"})
    t("start_timer", {"client": "Globex", "project": "Mobile", "note": "login screen"})
    by_kind = {}
    for r in rows():
        by_kind.setdefault(r["kind"], []).append(r)
    acme = by_kind["client"][0]
    assert tt.search_text(acme) == "Acme" and tt.search_label(acme) == "Client Acme (80.00 EUR an hour)"
    web = [e for e in by_kind["entry"] if e["project"] == "Website"][0]
    assert tt.search_text(web) == "Website header"
    assert tt.search_label(web) == "Time 2026-10-12 Acme / Website: 1h 30m"
    inv = by_kind["invoice"][0]
    assert tt.search_text(inv) == "2026-001 Acme" and tt.search_label(inv) == "Invoice 2026-001 Acme 120.00 EUR (open)"
    timer = by_kind["timer"][0]
    assert tt.search_text(timer) == "Mobile login screen"
    assert tt.search_label(timer) == "Timer Globex / Mobile since 2026-10-13 09:00"
    assert tt.search_text({"kind": "entry"}) == "" and tt.search_text("x") == ""
    assert tt.search_label({"kind": "mystery"}) == "Time log row"


def test_no_em_dash_in_module():
    from pathlib import Path
    root = Path(__file__).parent.parent
    for path in (root / "demo" / "timetracking.py", Path(__file__)):
        assert chr(0x2014) not in path.read_text(encoding="utf-8")
