"""The waiting list, belongings, time capsules, subscription value and stale tasks with the shared systems."""

from __future__ import annotations

import pytest

STORES = ["wishes", "belongings", "capsules", "wins", "energy"]
NEW_TOOLS = ["add_wish", "get_wishes", "decide_wish", "update_wish", "delete_wish", "save_item_location", "find_item",
             "get_belongings", "lend_item", "return_item", "delete_belonging", "add_time_capsule", "get_time_capsules",
             "open_time_capsule", "delete_time_capsule", "log_subscription_use", "get_subscription_value",
             "get_stale_tasks", "log_win", "get_wins", "delete_win", "log_energy_activity", "get_energy_audit",
             "delete_energy_entry", "suggest_next_task"]


def seed(p):
    d = p.dispatch_tool
    d("add_wish", {"name": "Espresso machine", "price": 200})
    d("save_item_location", {"item": "Espresso manual", "place": "kitchen drawer"})
    d("add_time_capsule", {"message": "hello", "open_on": "in 1 year", "title": "Espresso dreams"})
    d("log_win", {"text": "Espresso latte art", "tags": ["coffee"]})
    d("log_energy_activity", {"activity": "Espresso tasting", "effect": 2})


class TestRegistry:
    @pytest.mark.parametrize("store", STORES)
    def test_registered(self, planner, store):
        import storage
        assert storage.data_store_path(store).name == f"{store}.json"
        assert storage.load_store(store) == []

    def test_export_and_profiles(self, planner):
        import data_export, storage
        seed(planner)
        payload = data_export.build_backup_payload()
        assert all(len(payload[s]) == 1 for s in STORES)
        storage.set_active_profile("alex")
        try:
            assert all(storage.load_store(s) == [] for s in STORES)
        finally:
            storage.set_active_profile(None)
        assert all(storage.load_store(s) for s in STORES)

    def test_backup_and_restore_round_trip(self, planner):
        import backup, restore, storage
        seed(planner)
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
        junk = {k: v for k, v in zip(("name", "item", "wish", "capsule", "subscription", "place", "to", "message", "open_on",
                                      "title", "price", "decision", "fields", "days", "limit", "filter", "back_by",
                                      "wait_days", "date", "text", "tags", "activity", "effect", "entry", "win",
                                      "minutes", "energy", "note", "tag"),
                                     (5, [], {}, 3, 2.5, None, 7, [], 9, {}, "x", 1, "y", "z", [], 4, 8, "q", 6,
                                      [], {}, 3, "q", [], 2.5, "z", 9, {}, []))}
        assert isinstance(d(tool, junk), str)

    def test_schemas_are_wired(self, planner):
        import planner_schemas as ps
        names = {s["function"]["name"] for s in ps.PLANNER_SCHEMAS}
        assert set(NEW_TOOLS) <= names and all(t in ps.TOOL_MODULES for t in NEW_TOOLS)

    def test_tool_names_are_unique(self, planner):
        names = [s["function"]["name"] for s in planner.TOOLS]
        assert len(names) == len(set(names))


class TestSharedSystems:
    def test_search_finds_all_three(self, planner):
        seed(planner)
        out = planner.dispatch_tool("search_everything", {"query": "espresso"})
        assert "Espresso machine" in out and "Espresso manual" in out and "Espresso dreams" in out
        assert "Espresso latte art" in out and "Espresso tasting" in out

    def test_failures_are_isolated(self, planner, monkeypatch):
        import belongings, capsules, nudges, wishes
        for mod in (wishes, belongings, capsules):
            monkeypatch.setattr(mod, "agenda_lines", lambda: 1 / 0)
            monkeypatch.setattr(mod, "nudges", lambda n=1: 1 / 0)
        monkeypatch.setattr(wishes, "listing", lambda *a: 1 / 0)
        assert isinstance(planner.dispatch_tool("get_today_agenda", {}), str)
        assert isinstance(planner.dispatch_tool("get_week_ahead", {}), str)
        assert isinstance(nudges._planner_nudges(), list)


class TestDoctor:
    def test_clean_data_has_no_warnings(self, planner):
        import doctor
        seed(planner)
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"] == []

    @pytest.mark.parametrize("store,row", [
        ("wishes", {"id": "w1", "name": "x", "status": "maybe", "added": "2026-10-13", "wait_days": 1}),
        ("wishes", {"id": "w2", "name": "x", "status": "waiting", "added": "bad", "wait_days": 1}),
        ("belongings", {"id": "b1", "name": ""}),
        ("belongings", {"id": "b2", "name": "x", "back_by": "soon"}),
        ("capsules", {"id": "c1", "title": "x", "message": "", "created": "2026-10-13", "open_on": "2027-01-01"}),
        ("capsules", {"id": "c2", "title": "x", "message": "m", "created": "2026-10-13", "open_on": "?"}),
        ("wins", {"id": "n1", "text": "x", "date": "yesterday"}),
        ("wins", {"id": "n2", "text": "", "date": "2026-10-13"}),
        ("energy", {"id": "e1", "activity": "x", "effect": 3, "date": "2026-10-13"}),
        ("energy", {"id": "e2", "activity": "x", "effect": True, "date": "2026-10-13"}),
    ])
    def test_problems_are_reported_and_have_a_repair_hint(self, planner, store, row):
        import doctor, storage
        storage.save_store(store, [row])
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"]
        assert row["id"] in planner.dispatch_tool("get_repair_suggestions", {})
