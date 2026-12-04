"""Closing the day and the life list with the shared systems."""

from __future__ import annotations

import pytest

STORES = ["shutdowns", "lifelist"]
NEW_TOOLS = ["start_shutdown", "close_day", "get_shutdowns", "add_to_life_list", "get_life_list",
             "complete_life_list_item", "update_life_list_item", "delete_life_list_item", "suggest_life_list_item"]


def seed(p):
    d = p.dispatch_tool
    d("add_to_life_list", {"text": "Kayak the fjords", "story": ""})
    d("close_day", {"note": "fjords documentary tonight"})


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
        assert isinstance(d(tool, {"roll_over": [], "include_overdue": {}, "tomorrow_priorities": {}, "win": 3, "note": [],
                                   "days": "x", "text": 5, "category": [], "by_year": {}, "filter": 3, "item": [],
                                   "story": 7, "date": 9, "log_win": [], "fields": "z"}), str)

    def test_schemas_are_wired(self, planner):
        import planner_schemas as ps
        names = [s["function"]["name"] for s in ps.PLANNER_SCHEMAS]
        assert set(NEW_TOOLS) <= set(names) and len(names) == len(set(names))


class TestSharedSystems:
    def test_search(self, planner):
        seed(planner)
        out = planner.dispatch_tool("search_everything", {"query": "fjords"})
        assert "Kayak the fjords (life list)" in out and "2026-10-13: fjords documentary tonight" in out

    def test_broken_neighbours_do_not_stop_the_shutdown(self, planner, monkeypatch):
        import storage, weekahead, wins
        seed(planner)
        storage.save_tasks("junk")
        storage.save_skills([{"sessions": "x"}, 4])
        monkeypatch.setattr(weekahead, "SOURCES", [lambda days: 1 / 0])
        assert planner.dispatch_tool("start_shutdown", {}).startswith("Closing 2026-10-13")
        monkeypatch.setattr(wins, "log_win", lambda *a, **k: 1 / 0)
        assert planner.dispatch_tool("complete_life_list_item", {"item": "kayak"}).startswith("Ticked off")

    def test_trash(self, planner):
        d = planner.dispatch_tool
        seed(planner)
        d("delete_life_list_item", {"item": "kayak"})
        d("restore_deleted", {"item": "kayak"})
        assert "Kayak the fjords" in d("get_life_list", {})


class TestDoctor:
    def test_clean_data_has_no_warnings(self, planner):
        import doctor
        seed(planner)
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"] == []

    @pytest.mark.parametrize("store,row", [
        ("shutdowns", {"id": "s1", "date": "nope", "done": 1}),
        ("shutdowns", {"id": "s2", "date": "2026-10-13", "done": "x"}),
        ("lifelist", {"id": "l1", "text": ""}),
        ("lifelist", {"id": "l2", "text": "x", "done": True, "done_on": "soon"}),
    ])
    def test_problems_are_reported_and_have_a_repair_hint(self, planner, store, row):
        import doctor, storage
        storage.save_store(store, [row])
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"]
        assert row["id"] in planner.dispatch_tool("get_repair_suggestions", {})
