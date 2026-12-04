"""Skills and practice together with the shared systems."""

from __future__ import annotations

import pytest

NEW_TOOLS = ["add_skill", "get_skills", "get_skill", "log_practice", "delete_practice", "update_skill", "delete_skill",
             "plan_practice"]


def seed(p):
    p.dispatch_tool("add_skill", {"name": "Violin", "weekly_minutes": 60, "why": "orchestra audition"})
    p.dispatch_tool("log_practice", {"skill": "violin", "minutes": 30, "note": "scales in thirds"})


class TestRegistry:
    def test_registered(self, planner):
        import storage
        assert storage.data_store_path("skills").name == "skills.json" and storage.load_store("skills") == []

    def test_export_and_profiles(self, planner):
        import data_export, storage
        seed(planner)
        assert data_export.build_backup_payload()["skills"][0]["sessions"][0]["minutes"] == 30
        storage.set_active_profile("alex")
        try:
            assert planner.dispatch_tool("get_skills", {}).startswith("No skills yet")
        finally:
            storage.set_active_profile(None)
        assert "Violin" in planner.dispatch_tool("get_skills", {})

    def test_backup_and_restore_round_trip(self, planner):
        import backup, restore, storage
        seed(planner)
        path = backup.run_backup()
        before = storage.load_store("skills")
        storage.save_store("skills", [])
        restore.restore_backup(path)
        assert storage.load_store("skills") == before and before


class TestDispatch:
    @pytest.mark.parametrize("tool", NEW_TOOLS)
    def test_empty_and_junk_input_never_raise(self, planner, tool):
        d = planner.dispatch_tool
        seed(planner)
        assert isinstance(d(tool, {}), str)
        assert isinstance(d(tool, {"skill": 5, "name": [], "minutes": "x", "date": 3, "quality": {}, "note": 7,
                                   "session": [], "fields": "z", "apply": "q", "target_hours": [], "weekly_minutes": {},
                                   "deck": 9, "why": 2, "log_win": []}), str)

    def test_schemas_are_wired(self, planner):
        import planner_schemas as ps
        names = {s["function"]["name"] for s in ps.PLANNER_SCHEMAS}
        assert set(NEW_TOOLS) <= names and all(ps.TOOL_MODULES[t] == "skills" for t in NEW_TOOLS)

    def test_delete_is_recoverable_with_the_log(self, planner):
        d = planner.dispatch_tool
        seed(planner)
        d("delete_skill", {"skill": "violin"})
        assert "Violin" in d("get_trash", {})
        assert d("restore_deleted", {"item": "violin"}).startswith("Restored")
        assert "30m of 100 h" in d("get_skills", {})


class TestSharedSystems:
    def test_search_finds_name_and_notes(self, planner):
        seed(planner)
        assert "Violin" in planner.dispatch_tool("search_everything", {"query": "thirds"})
        assert "Violin" in planner.dispatch_tool("search_everything", {"query": "audition"})

    def test_failures_are_isolated(self, planner, monkeypatch):
        import nudges, skills
        seed(planner)
        monkeypatch.setattr(skills, "agenda_lines", lambda: 1 / 0)
        monkeypatch.setattr(skills, "nudges", lambda n=1: 1 / 0)
        monkeypatch.setattr(skills, "week_lines", lambda: 1 / 0)
        monkeypatch.setattr(skills, "timeline_events", lambda a, b: 1 / 0)
        monkeypatch.setattr(skills, "next_candidates", lambda: 1 / 0)
        monkeypatch.setattr(skills, "log_from_block", lambda b: 1 / 0)
        d = planner.dispatch_tool
        assert isinstance(d("get_today_agenda", {}), str)
        assert isinstance(nudges._planner_nudges(), list)
        assert d("start_weekly_review", {}).startswith("Weekly review")
        assert isinstance(d("get_life_timeline", {}), str)
        assert isinstance(d("suggest_next_task", {}), str)
        d("add_time_block", {"title": "Practice: Violin", "start": "10:00", "end": "10:30"})
        assert d("finish_time_block", {"block": "practice"}).startswith("Done:")

    def test_normal_blocks_are_untouched(self, planner):
        d = planner.dispatch_tool
        seed(planner)
        d("add_time_block", {"title": "Practice: Violin", "start": "10:00", "end": "10:30"})
        assert "Logged" not in d("finish_time_block", {"block": "practice"})


class TestDoctor:
    def test_clean_data_has_no_warnings(self, planner):
        import doctor
        seed(planner)
        planner.dispatch_tool("plan_practice", {"apply": True})
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"] == []

    @pytest.mark.parametrize("row", [
        {"id": "s1", "name": "", "status": "active", "target_hours": 5, "weekly_minutes": 0},
        {"id": "s2", "name": "x", "status": "done", "target_hours": 5, "weekly_minutes": 0},
        {"id": "s3", "name": "x", "status": "active", "target_hours": "5", "weekly_minutes": 0},
        {"id": "s4", "name": "x", "status": "active", "target_hours": 5, "weekly_minutes": 0, "sessions": "no"},
    ])
    def test_problems_are_reported_and_have_a_repair_hint(self, planner, row):
        import doctor, storage
        storage.save_store("skills", [row])
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"]
        assert row["id"] in planner.dispatch_tool("get_repair_suggestions", {})
