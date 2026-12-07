"""Pet care and the home inventory with the shared systems."""

from __future__ import annotations

import pytest

STORES = ["pets", "inventory"]
NEW_TOOLS = ["add_pet", "log_pet_weight", "log_pet_care", "get_pets", "prepare_vet_visit", "delete_pet_entry",
             "delete_pet", "add_inventory_item", "get_inventory", "update_inventory_item", "delete_inventory_item"]


def seed(p):
    d = p.dispatch_tool
    d("add_pet", {"name": "Pixel", "species": "dog"})
    d("log_pet_care", {"what": "Pixel ate a sock", "notes": "vet said wait"})
    d("add_inventory_item", {"name": "Pixel camera", "room": "office", "value": 500})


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
        assert isinstance(d(tool, {"name": 5, "species": [], "birthday": {}, "notes": 3, "pet": [], "kg": "x", "date": 9,
                                   "what": {}, "kind": 7, "every_months": "z", "entry": [], "room": 4, "value": [],
                                   "purchased": 8, "serial": {}, "receipt": [], "warranty_months": "q", "view": 1,
                                   "query": [], "item": {}, "fields": "f"}), str)

    def test_schemas_are_wired(self, planner):
        import planner_schemas as ps
        names = [s["function"]["name"] for s in ps.PLANNER_SCHEMAS]
        assert set(NEW_TOOLS) <= set(names) and len(names) == len(set(names))


class TestSharedSystems:
    def test_search(self, planner):
        seed(planner)
        out = planner.dispatch_tool("search_everything", {"query": "pixel"})
        assert "Pixel (pet, dog)" in out and "Pixel camera (office)" in out
        assert "Pixel (pet, dog)" in planner.dispatch_tool("search_everything", {"query": "sock"})

    def test_failures_are_isolated(self, planner, monkeypatch):
        import nudges, pets, supplies
        seed(planner)
        monkeypatch.setattr(pets, "nudges", lambda n=1: 1 / 0)
        monkeypatch.setattr(pets, "agenda_lines", lambda: 1 / 0)
        monkeypatch.setattr(pets, "week_items", lambda days: 1 / 0)
        monkeypatch.setattr(supplies, "_load", lambda: 1 / 0)
        d = planner.dispatch_tool
        assert isinstance(d("get_today_agenda", {}), str) and isinstance(d("get_week_ahead", {}), str)
        assert isinstance(nudges._planner_nudges(), list)
        assert d("get_pets", {}).startswith("Pixel (dog)")

    def test_trash_keeps_the_record(self, planner):
        d = planner.dispatch_tool
        seed(planner)
        d("delete_pet", {"pet": "pixel"})
        d("restore_deleted", {"item": "pixel"})
        assert "Pixel ate a sock" in d("get_pets", {})


class TestDoctor:
    def test_clean_data_has_no_warnings(self, planner):
        import doctor
        seed(planner)
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"] == []

    @pytest.mark.parametrize("store,row", [
        ("pets", {"id": "p1", "name": ""}),
        ("pets", {"id": "p2", "name": "x", "birthday": "soon"}),
        ("inventory", {"id": "i1", "name": "x", "room": None}),
        ("inventory", {"id": "i2", "name": "x", "room": "hall", "value": "lots"}),
    ])
    def test_problems_are_reported_and_have_a_repair_hint(self, planner, store, row):
        import doctor, storage
        storage.save_store(store, [row])
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"]
        assert row["id"] in planner.dispatch_tool("get_repair_suggestions", {})

    def test_the_inventory_repair_hint_works(self, planner):
        import storage
        storage.save_store("inventory", [{"id": "i2", "name": "x", "room": None, "value": "lots", "purchased": "?"}])
        out = planner.dispatch_tool("update_inventory_item", {"item": "i2", "fields": {"room": "other", "value": "", "purchased": ""}})
        assert out.startswith("Updated: x (other)")
