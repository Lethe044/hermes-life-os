"""Year reviews, intentions and the playbook together with the shared systems."""

from __future__ import annotations

import pytest

STORES = ["yearreviews", "intentions", "principles"]
NEW_TOOLS = ["start_year_review", "save_year_review", "get_year_reviews", "delete_year_review", "set_intentions",
             "check_in_intention", "get_intentions", "delete_intention", "add_principle", "get_playbook",
             "harvest_lessons", "delete_principle"]


def seed(p):
    d = p.dispatch_tool
    d("save_year_review", {"year": 2025, "highlights": "Marathon finished", "word": "Marathon", "intentions": ["Run every week"]})
    d("set_intentions", {"intentions": ["Marathon training"]})
    d("add_principle", {"text": "Marathon pace starts slow", "tags": ["running"]})


class TestRegistry:
    @pytest.mark.parametrize("store", STORES)
    def test_registered(self, planner, store):
        import storage
        assert storage.data_store_path(store).name == f"{store}.json" and storage.load_store(store) == []

    def test_export_profiles_backup(self, planner):
        import backup, data_export, restore, storage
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
        assert isinstance(d(tool, {"year": [], "highlights": 5, "lessons": {}, "word": 3, "intentions": {}, "rating": "x",
                                   "intention": 7, "month": [], "note": 2, "text": None, "tags": 4, "source": [],
                                   "query": 1, "tag": {}, "days": "z", "principle": 9}), str)

    def test_schemas_are_wired(self, planner):
        import planner_schemas as ps
        names = {s["function"]["name"] for s in ps.PLANNER_SCHEMAS}
        assert set(NEW_TOOLS) <= names and all(t in ps.TOOL_MODULES for t in NEW_TOOLS)
        assert len(names) == len(ps.PLANNER_SCHEMAS)


class TestSharedSystems:
    def test_search_finds_all_three(self, planner):
        seed(planner)
        out = planner.dispatch_tool("search_everything", {"query": "marathon"})
        assert "2025 (Marathon)" in out and "Marathon training (2026)" in out and "Marathon pace starts slow" in out

    def test_failures_are_isolated(self, planner, monkeypatch):
        import intentions, nudges, playbook, yearreview
        seed(planner)
        monkeypatch.setattr(intentions, "agenda_lines", lambda: 1 / 0)
        monkeypatch.setattr(intentions, "nudges", lambda n=1: 1 / 0)
        monkeypatch.setattr(intentions, "summary", lambda y: 1 / 0)
        monkeypatch.setattr(playbook, "agenda_lines", lambda: 1 / 0)
        monkeypatch.setattr(yearreview, "lessons_for_harvest", lambda: 1 / 0)
        d = planner.dispatch_tool
        assert isinstance(d("get_today_agenda", {}), str)
        assert isinstance(nudges._planner_nudges(), list)
        assert d("start_year_review", {}).startswith("Year in review")
        assert isinstance(d("harvest_lessons", {}), str)

    def test_a_broken_store_does_not_stop_the_year_review(self, planner):
        import storage
        storage.save_tasks("junk")
        storage.save_skills([{"name": "x", "sessions": "no"}, 5])
        assert planner.dispatch_tool("start_year_review", {"year": 2026}).startswith("Year in review: 2026")


class TestDoctor:
    def test_clean_data_has_no_warnings(self, planner):
        import doctor
        seed(planner)
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"] == []

    @pytest.mark.parametrize("store,row", [
        ("yearreviews", {"id": "y1", "year": "2025"}),
        ("yearreviews", {"id": "y2", "year": 2025, "rating": 9}),
        ("intentions", {"id": "i1", "year": 2026, "text": ""}),
        ("intentions", {"id": "i2", "year": 2026, "text": "x", "checkins": []}),
        ("principles", {"id": "p1", "text": ""}),
        ("principles", {"id": "p2", "text": "x", "tags": "a"}),
    ])
    def test_problems_are_reported_and_have_a_repair_hint(self, planner, store, row):
        import doctor, storage
        storage.save_store(store, [row])
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"]
        hint = planner.dispatch_tool("get_repair_suggestions", {})
        assert row["id"] in hint or str(row.get("year")) in hint

    def test_the_repair_hint_for_an_intention_works(self, planner):
        import storage
        storage.save_store("intentions", [{"id": "i2", "year": 2026, "text": "x", "checkins": []}])
        assert planner.dispatch_tool("delete_intention", {"intention": "i2"}).startswith("Deleted")
