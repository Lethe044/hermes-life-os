"""Investments, events, job search, checklists, writing, time tracking and strength training
together with the shared systems; and the calendar export sections added in v1.64.0."""

from __future__ import annotations

from datetime import datetime

import pytest

STORES = ["portfolio", "events", "applications", "checklists", "writing", "timelog", "lifts"]
MODULES = ["investments", "events", "jobsearch", "checklists", "writing", "timetracking", "strength"]
NEW_TOOLS = ["add_holding", "log_trade", "update_price", "get_portfolio", "set_target_allocation", "suggest_rebalance",
             "delete_trade", "delete_holding", "add_event", "add_event_guests", "set_rsvp", "add_event_task",
             "log_event_cost", "get_event", "update_event", "delete_event", "add_application", "move_application",
             "log_application_note", "get_applications", "get_application", "update_application", "delete_application",
             "create_checklist", "start_checklist", "check_items", "get_checklist", "update_checklist",
             "abandon_checklist_run", "delete_checklist", "add_writing_project", "log_words", "get_writing_progress",
             "update_writing_project", "delete_writing_project", "add_client", "start_timer", "stop_timer", "log_time",
             "get_timesheet", "create_invoice", "mark_invoice_paid", "get_invoices", "delete_time_entry", "delete_client",
             "log_lift", "get_lift_progress", "get_personal_records", "get_training_volume", "delete_lift"]


def seed(p):
    d = p.dispatch_tool
    d("add_holding", {"name": "Harbor World Fund", "symbol": "HWF", "asset_class": "etf", "units": 10, "price": 100})
    d("add_event", {"name": "Harbor party", "date": "2026-10-16", "budget": 500})
    d("add_event_guests", {"event": "harbor", "guests": ["Ali", "Ayse +1"]})
    d("add_application", {"company": "Harbor Labs", "role": "Backend Engineer"})
    d("create_checklist", {"name": "Harbor trip", "items": ["Passport", "Tickets"], "every_days": 30})
    d("add_writing_project", {"name": "Harbor novel", "target": 50000, "deadline": "2026-12-31"})
    d("add_client", {"name": "Harbor Co", "rate": 100})
    d("log_time", {"client": "harbor", "minutes": 120, "project": "Harbor site"})
    d("log_lift", {"exercise": "Bench press", "sets": "3x5 @ 80", "note": "harbor gym"})


class TestRegistry:
    def test_registered_export_profiles_backup(self, planner):
        import backup, data_export, restore, storage
        for s in STORES:
            assert storage.data_store_path(s).name == f"{s}.json" and storage.load_store(s) == []
        seed(planner)
        payload = data_export.build_backup_payload()
        assert all(payload[s] for s in STORES)
        storage.set_active_profile("alex")
        try:
            assert all(storage.load_store(s) == [] for s in STORES)
        finally:
            storage.set_active_profile(None)
        path = backup.run_backup()
        before = {s: storage.load_store(s) for s in STORES}
        for s in STORES:
            storage.save_store(s, [])
        restore.restore_backup(path)
        assert {s: storage.load_store(s) for s in STORES} == before


class TestDispatch:
    @pytest.mark.parametrize("tool", NEW_TOOLS)
    def test_empty_and_junk_input_never_raise(self, planner, tool):
        d = planner.dispatch_tool
        seed(planner)
        assert isinstance(d(tool, {}), str)
        junk = {k: v for k, v in zip(
            ("name", "symbol", "asset_class", "units", "price", "date", "fee", "holding", "kind", "amount", "targets",
             "trade", "event", "guests", "guest", "rsvp", "plus", "diet", "note", "text", "days_before", "what",
             "log_expense", "fields", "time", "place", "budget", "notes", "company", "role", "stage", "link", "salary",
             "contact", "follow_up", "application", "filter", "items", "every_days", "checklist", "target", "deadline",
             "start_words", "project", "words", "total", "client", "rate", "currency_note", "minutes", "hours",
             "billable", "days", "due_days", "invoice", "log_income", "entry", "exercise", "sets", "lift"),
            [5, [], {}, "x", "y", 9, [], 3, {}, "z", "q", [], 7, {}, [], 4, "p", [], {}, 3, "z", [], 9, "f", [], {}, "b",
             [], 1, {}, [], 5, "s", [], {}, [], 3, 2, "e", [], "t", {}, "w", [], "x", "y", {}, [], "r", 3, "m", "h",
             [], "d", "u", [], {}, 8, 2, [], "l"])}
        assert isinstance(d(tool, junk), str)

    def test_schemas_are_wired(self, planner):
        import planner_schemas as ps
        names = [s["function"]["name"] for s in ps.PLANNER_SCHEMAS]
        assert set(NEW_TOOLS) <= set(names) and len(names) == len(set(names))
        assert {ps.TOOL_MODULES[t] for t in NEW_TOOLS} == set(MODULES)


class TestSharedSystems:
    def test_search_finds_every_module(self, planner):
        seed(planner)
        out = planner.dispatch_tool("search_everything", {"query": "harbor"})
        for needle in ("Harbor World Fund", "Harbor party", "Harbor Labs", "Harbor trip", "Harbor novel", "Harbor Co",
                       "Bench press"):
            assert needle in out, needle

    def test_week_ahead_and_agenda(self, planner):
        d = planner.dispatch_tool
        seed(planner)
        assert "Harbor party" in d("get_week_ahead", {})
        planner.set_now(datetime(2026, 10, 15, 9, 0))
        assert "Harbor party" in d("get_today_agenda", {})

    def test_calendar_export_has_the_new_sections(self, planner):
        import calendar_export
        d = planner.dispatch_tool
        seed(planner)
        d("add_vehicle", {"name": "Van", "odometer": 100})
        d("log_vehicle_service", {"what": "Inspection", "odometer": 100, "every_months": 1, "log_expense": False})
        d("add_pet", {"name": "Luna", "birthday": "2023-10-20"})
        d("lend_item", {"item": "Drill", "to": "Sam", "back_by": "2026-10-20"})
        d("add_time_capsule", {"message": "hi", "open_on": "2026-12-01"})
        d("add_wish", {"name": "Camera", "wait_days": 5})
        d("create_invoice", {"client": "harbor"})
        r = calendar_export.build(120)
        for section in ("services", "pets", "loans", "capsules", "wishes", "events", "jobs", "checklists", "writing", "invoices"):
            assert r["counts"][section] >= 1, section
        assert "SUMMARY:Van: Inspection due" in r["text"] and "SUMMARY:Luna's birthday (3)" in r["text"]
        again = calendar_export.build(120)
        uids = lambda t: sorted(line for line in t.splitlines() if line.startswith("UID:"))
        assert uids(r["text"]) == uids(again["text"])   # stable ids, so a re-import updates instead of duplicating

    def test_timeline_and_year_review(self, planner):
        d = planner.dispatch_tool
        planner.set_now(datetime(2026, 9, 1, 9, 0))
        d("log_lift", {"exercise": "Squat", "sets": "3x5 @ 100"})
        planner.set_now(datetime(2026, 10, 1, 9, 0))
        d("log_lift", {"exercise": "Squat", "sets": "3x5 @ 110"})
        d("add_holding", {"name": "Fund", "units": 10, "price": 100})
        d("log_trade", {"holding": "fund", "kind": "sell", "units": 5, "price": 120})
        planner.set_now(datetime(2026, 10, 13, 9, 0))
        timeline = d("get_life_timeline", {"kinds": "lifts,investments", "days": 60})
        assert "Squat" in timeline and "Fund" in timeline
        review = d("start_year_review", {"year": 2026})
        assert "- Training:" in review and "- Investments:" in review

    def test_failures_are_isolated(self, planner, monkeypatch):
        import importlib
        import nudges
        seed(planner)
        for m in MODULES:
            mod = importlib.import_module(m)
            for hook in ("nudges", "agenda_lines", "week_items", "calendar_items", "year_lines", "timeline_events"):
                monkeypatch.setattr(mod, hook, lambda *a, **k: 1 / 0)
        d = planner.dispatch_tool
        assert isinstance(d("get_today_agenda", {}), str) and isinstance(d("get_week_ahead", {}), str)
        assert isinstance(nudges._planner_nudges(), list)
        assert d("start_year_review", {"year": 2026}).startswith("Year in review")
        assert isinstance(d("get_life_timeline", {}), str)
        assert "calendar" in d("export_calendar", {}).lower()

    def test_trash_keeps_a_time_entry(self, planner):
        import storage
        d = planner.dispatch_tool
        seed(planner)
        d("delete_time_entry", {})
        assert [r for r in storage.load_timelog() if r.get("kind") == "entry"] == []
        assert d("restore_deleted", {"item": "harbor site"}).startswith("Restored")
        assert "Harbor site" in d("get_timesheet", {})


class TestDoctor:
    def test_clean_data_has_no_warnings(self, planner):
        import doctor
        seed(planner)
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"] == []

    @pytest.mark.parametrize("store,row", [
        ("portfolio", {"id": "h1", "name": "", "trades": []}),
        ("events", {"id": "e1", "name": "x", "date": "soon"}),
        ("applications", {"id": "a1", "company": "x", "role": "y", "stage": "dreaming"}),
        ("checklists", {"id": "c1", "name": "x", "items": "not a list"}),
        ("writing", {"id": "w1", "name": "x", "target": -5, "status": "active"}),
        ("timelog", {"id": "t1", "kind": "entry", "minutes": "lots"}),
        ("lifts", {"id": "l1", "date": "?", "exercise": "x", "sets": []}),
    ])
    def test_problems_are_reported_and_have_a_repair_hint(self, planner, store, row):
        import doctor, storage
        storage.save_store(store, [row])
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"]
        assert row["id"] in planner.dispatch_tool("get_repair_suggestions", {})
