"""The vehicle log and home meters with the shared systems."""

from __future__ import annotations

import pytest

STORES = ["vehicles", "meters"]
NEW_TOOLS = ["add_vehicle", "log_fuel", "log_vehicle_service", "get_vehicle_report", "delete_vehicle_entry",
             "delete_vehicle", "add_meter", "log_meter_reading", "get_meter_report", "delete_meter_reading", "delete_meter"]


def seed(p):
    d = p.dispatch_tool
    d("add_vehicle", {"name": "Tesla Volt", "odometer": 100})
    d("log_vehicle_service", {"what": "Volt battery check", "odometer": 100, "log_expense": False})
    d("add_meter", {"name": "Volt solar", "unit": "kWh", "reading": 10})


class TestRegistry:
    def test_registered_export_profiles_backup(self, planner):
        import backup, data_export, restore, storage
        for s in STORES:
            assert storage.data_store_path(s).name == f"{s}.json" and storage.load_store(s) == []
        seed(planner)
        assert all(data_export.build_backup_payload()[s] for s in STORES)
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
        assert isinstance(d(tool, {"name": 5, "odometer": [], "unit": {}, "vehicle": 3, "amount": "x", "cost": [], "full": {},
                                   "date": 9, "log_expense": [], "what": 7, "every_km": "z", "every_months": [],
                                   "days": "q", "entry": {}, "meter": [], "price": "p", "reading": {}, "value": []}), str)

    def test_schemas_are_wired(self, planner):
        import planner_schemas as ps
        names = [s["function"]["name"] for s in ps.PLANNER_SCHEMAS]
        assert set(NEW_TOOLS) <= set(names) and len(names) == len(set(names))


class TestSharedSystems:
    def test_search(self, planner):
        seed(planner)
        out = planner.dispatch_tool("search_everything", {"query": "volt"})
        assert "Tesla Volt (vehicle)" in out and "Volt solar meter (kWh)" in out

    def test_failures_are_isolated(self, planner, monkeypatch):
        import meters, nudges, vehicles
        seed(planner)
        for mod in (vehicles, meters):
            monkeypatch.setattr(mod, "nudges", lambda n=1: 1 / 0)
            monkeypatch.setattr(mod, "year_lines", lambda y: 1 / 0)
        monkeypatch.setattr(vehicles, "agenda_lines", lambda: 1 / 0)
        monkeypatch.setattr(vehicles, "week_items", lambda days: 1 / 0)
        d = planner.dispatch_tool
        assert isinstance(d("get_today_agenda", {}), str) and isinstance(d("get_week_ahead", {}), str)
        assert isinstance(nudges._planner_nudges(), list)
        assert d("start_year_review", {"year": 2026}).startswith("Year in review")

    def test_trash_keeps_the_log(self, planner):
        d = planner.dispatch_tool
        seed(planner)
        d("delete_vehicle", {"vehicle": "tesla"})
        d("restore_deleted", {"item": "tesla volt"})
        assert "Volt battery check" in d("get_vehicle_report", {})


class TestDoctor:
    def test_clean_data_has_no_warnings(self, planner):
        import doctor
        seed(planner)
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"] == []

    @pytest.mark.parametrize("store,row", [
        ("vehicles", {"id": "v1", "name": "x", "unit": "furlong", "odometer": 1}),
        ("vehicles", {"id": "v2", "name": "x", "unit": "km", "odometer": "lots"}),
        ("meters", {"id": "m1", "name": "x", "unit": None}),
        ("meters", {"id": "m2", "name": "x", "unit": "kWh", "price": "cheap"}),
    ])
    def test_problems_are_reported_and_have_a_repair_hint(self, planner, store, row):
        import doctor, storage
        storage.save_store(store, [row])
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"]
        assert row["id"] in planner.dispatch_tool("get_repair_suggestions", {})
