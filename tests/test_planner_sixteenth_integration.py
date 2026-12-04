"""Shared expense groups and meetings with the shared systems."""

from __future__ import annotations

import pytest

STORES = ["groups", "meetings"]
NEW_TOOLS = ["add_expense_group", "log_group_expense", "get_group_balances", "settle_group_debt",
             "delete_group_expense", "delete_expense_group", "log_meeting", "get_meetings", "prepare_meeting",
             "delete_meeting"]


def seed(p):
    d = p.dispatch_tool
    d("add_expense_group", {"name": "Harbor flat", "members": ["Ali"]})
    d("log_group_expense", {"amount": 40, "note": "harbor groceries"})
    d("log_meeting", {"title": "Harbor plans", "people": ["Ali"], "notes": "harbor walk", "actions": ["Ali: map"]})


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
        assert isinstance(d(tool, {"name": 5, "members": {}, "group": [], "amount": "x", "paid_by": 3, "split_among": 7,
                                   "shares": [], "note": {}, "date": 9, "category": [], "log_expense": [], "from": {},
                                   "to": 4, "expense": [], "title": 3, "people": {}, "notes": [], "actions": {},
                                   "person": 7, "query": [], "days": "z", "meeting": 2}), str)

    def test_schemas_are_wired(self, planner):
        import planner_schemas as ps
        names = [s["function"]["name"] for s in ps.PLANNER_SCHEMAS]
        assert set(NEW_TOOLS) <= set(names) and len(names) == len(set(names))
        assert all(t in ps.TOOL_MODULES for t in NEW_TOOLS)


class TestSharedSystems:
    def test_search(self, planner):
        seed(planner)
        out = planner.dispatch_tool("search_everything", {"query": "harbor"})
        assert "Harbor flat (shared expenses)" in out and "Harbor plans" in out

    def test_timeline_and_weekly_review(self, planner):
        seed(planner)
        assert "Met Ali: Harbor plans" in planner.dispatch_tool("get_life_timeline", {"kinds": "meetings"})
        assert "- Meetings logged: 1" in planner.dispatch_tool("start_weekly_review", {})

    def test_failures_are_isolated(self, planner, monkeypatch):
        import meetings
        seed(planner)
        monkeypatch.setattr(meetings, "timeline_events", lambda a, b: 1 / 0)
        monkeypatch.setattr(meetings, "week_count", lambda: 1 / 0)
        assert isinstance(planner.dispatch_tool("get_life_timeline", {}), str)
        assert planner.dispatch_tool("start_weekly_review", {}).startswith("Weekly review")

    def test_prepare_survives_broken_neighbours(self, planner, monkeypatch):
        import debts, groups
        seed(planner)
        monkeypatch.setattr(debts, "_load", lambda: 1 / 0)
        monkeypatch.setattr(groups, "with_person", lambda n: 1 / 0)
        assert planner.dispatch_tool("prepare_meeting", {"person": "ali"}).startswith("Before you meet Ali")

    def test_trash_restores_a_group_with_its_balances(self, planner):
        d = planner.dispatch_tool
        seed(planner)
        d("delete_expense_group", {"group": "harbor"})
        d("restore_deleted", {"item": "harbor flat"})
        assert "Ali pays you 20.00" in d("get_group_balances", {})


class TestDoctor:
    def test_clean_data_has_no_warnings(self, planner):
        import doctor
        seed(planner)
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"] == []

    @pytest.mark.parametrize("store,row", [
        ("groups", {"id": "g1", "name": "x", "members": ["Ali"]}),
        ("groups", {"id": "g2", "name": "x", "members": ["me", "Ali"], "expenses": [{"id": "e1", "amount": 5, "paid_by": "zed", "split": {}}]}),
        ("meetings", {"id": "m1", "title": "x", "people": "Ali", "date": "2026-10-13"}),
        ("meetings", {"id": "m2", "title": "x", "people": [], "date": "soon"}),
    ])
    def test_problems_are_reported_and_have_a_repair_hint(self, planner, store, row):
        import doctor, storage
        storage.save_store(store, [row])
        assert [f for f in doctor.check_planner_data() if f["level"] == "warn"]
        assert row["id"] in planner.dispatch_tool("get_repair_suggestions", {})


def test_the_code_never_calls_the_deprecated_utcnow():
    """datetime.utcnow() is deprecated since Python 3.12; clock.utcnow() gives the same value."""
    from pathlib import Path
    demo = Path(__file__).resolve().parent.parent / "demo"
    offenders = [p.name for p in demo.glob("*.py") if "datetime.utcnow()" in p.read_text(encoding="utf-8")
                 and p.name != "clock.py"]
    assert offenders == []


def test_clock_utcnow_is_naive_utc():
    from datetime import datetime, timezone
    import clock
    value = clock.utcnow()
    assert value.tzinfo is None
    assert abs((datetime.now(timezone.utc).replace(tzinfo=None) - value).total_seconds()) < 5


@pytest.mark.parametrize("n,word,out", [(1, "priority", "1 priority"), (2, "priority", "2 priorities"), (3, "day", "3 days"),
                                        (2, "batch", "2 batches"), (2, "expiry date", "2 expiry dates"),
                                        (0, "task", "0 tasks"), (2, "box", "2 boxes"), (2, "check-in", "2 check-ins")])
def test_plural_handles_irregular_endings(n, word, out):
    import plannerkit
    assert plannerkit.plural(n, word) == out
