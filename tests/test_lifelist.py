"""The life list."""

from __future__ import annotations

import pytest


def add(p, text="See the northern lights", **kw):
    return p.dispatch_tool("add_to_life_list", {"text": text, **kw})


def test_add_and_group_by_category(planner):
    d = planner.dispatch_tool
    assert add(planner, category="Travel", by_year=2027).startswith(
        "On your life list: [ ] See the northern lights (travel), by 2027 [id=")
    add(planner, "Learn to sail", category="skills")
    add(planner, "Write a novel")
    assert "already on your life list" in add(planner, "write a NOVEL")
    out = d("get_life_list", {})
    assert out.startswith("Life list: 0 of 3 done:\nSkills:\n- [ ] Learn to sail")
    assert out.index("Travel:") < out.index("Other:")


@pytest.mark.parametrize("bad", [{"text": ""}, {"by_year": 2025}, {"by_year": 2127}, {"by_year": "soon"}, {"text": "x" * 121},
                                 {"category": "x" * 31}])
def test_bad_add(planner, bad):
    import storage
    assert planner.dispatch_tool("add_to_life_list", {"text": "Dream", **bad}).startswith("Not added")
    assert storage.load_lifelist() == []


def test_complete_with_story_logs_a_win(planner):
    import storage
    d = planner.dispatch_tool
    add(planner)
    out = d("complete_life_list_item", {"item": "northern", "story": "Tromso, -20C", "date": "2026-10-01"})
    assert out == "Ticked off: See the northern lights (2026-10-01). Added to your wins. 1 of 1 done."
    win = storage.load_wins()[0]
    assert (win["text"], win["tags"], win["date"]) == ("Life list: See the northern lights", ["lifelist"], "2026-10-01")
    assert "already ticked off" in d("complete_life_list_item", {"item": "northern"})
    assert "[x] See the northern lights, done 2026-10-01 - Tromso, -20C" in d("get_life_list", {"filter": "done"})
    assert "Ticked off the life list: See the northern lights" in d("get_life_timeline", {"kinds": "lifelist", "days": 30})


def test_complete_without_story_or_win(planner):
    import storage
    add(planner)
    out = planner.dispatch_tool("complete_life_list_item", {"item": "northern", "log_win": False})
    assert "Add the story later" in out and storage.load_wins() == []


def test_update_and_reopen(planner):
    d = planner.dispatch_tool
    add(planner)
    d("complete_life_list_item", {"item": "northern"})
    assert "Tromso" in d("update_life_list_item", {"item": "northern", "fields": {"story": "Tromso"}})
    assert d("update_life_list_item", {"item": "northern", "fields": {"done": False}}).startswith("Updated: [ ]")
    assert d("update_life_list_item", {"item": "northern", "fields": {"done": True}}).startswith("Not changed")
    assert "by 2030" in d("update_life_list_item", {"item": "northern", "fields": {"by_year": 2030}})


def test_suggest_order_and_steps(planner):
    d = planner.dispatch_tool
    assert d("suggest_life_list_item", {}).startswith("Nothing open")
    add(planner, "Write a novel")
    add(planner, "Run a marathon", by_year=2028)
    assert "Write a novel (it has waited since 2026-10-13)" in d("suggest_life_list_item", {})
    add(planner, "Learn to sail", by_year=2027)
    out = d("suggest_life_list_item", {})
    assert out.startswith("Work toward: Learn to sail (you wanted it by next year)")
    assert "add_skill(" in out and "add_savings_goal(" in out and "add_task(" in out
    add(planner, "Visit Japan", by_year=2026)
    out = d("suggest_life_list_item", {})
    assert out.startswith("Work toward: Visit Japan (you wanted it by this year)") and "add_trip(" in out


def test_year_review_lists_ticked_items(planner):
    d = planner.dispatch_tool
    add(planner)
    d("complete_life_list_item", {"item": "northern"})
    assert "- Life list ticked off: See the northern lights" in d("start_year_review", {"year": 2026})


def test_empty_and_junk(planner):
    import storage
    d = planner.dispatch_tool
    assert d("get_life_list", {"filter": "all"}).startswith("Your life list is empty")
    assert d("get_life_list", {"filter": "zz"}).startswith("Cannot show")
    storage.save_lifelist([{"id": "a", "text": ""}, 3, {"id": "b", "text": "x", "by_year": "2027"}])
    assert d("get_life_list", {}).startswith("Nothing open")


def test_the_suggested_first_step_call_works(planner):
    import re
    d = planner.dispatch_tool
    add(planner, "Write a novel")
    step = d("suggest_life_list_item", {}).split("First steps:\n- ")[1].splitlines()[0]
    m = re.match(r"add_task\(text='(.+)', due='(.+)'\)", step)
    assert m and d("add_task", {"text": m.group(1), "due": m.group(2)}).startswith("Task added")
