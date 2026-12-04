"""Skills and practice."""

from __future__ import annotations

from datetime import datetime

import pytest


def add(p, **kw):
    return p.dispatch_tool("add_skill", {"name": "Guitar", **kw})


def practise(p, minutes, **kw):
    return p.dispatch_tool("log_practice", {"skill": "guitar", "minutes": minutes, **kw})


def test_add_and_list(planner):
    assert add(planner, weekly_minutes=120).startswith("Skill added: Guitar (100 h target, 2h00 a week) [id=")
    assert "already a skill called" in add(planner)
    out = planner.dispatch_tool("get_skills", {})
    assert "Guitar: 0m of 100 h (0%), level 1 Starting, week 0m/2h00, no practice yet" in out
    assert "Behind this week's goal: Guitar (2h00)" in out


def test_empty_list(planner):
    assert planner.dispatch_tool("get_skills", {}).startswith("No skills yet")


@pytest.mark.parametrize("bad", [{"name": ""}, {"target_hours": 0}, {"target_hours": 20001}, {"target_hours": "x"},
                                 {"weekly_minutes": -1}, {"weekly_minutes": 3001}, {"weekly_minutes": 1.5},
                                 {"target_hours": float("nan")}, {"name": "x" * 41}])
def test_bad_skill_adds_nothing(planner, bad):
    import storage
    assert planner.dispatch_tool("add_skill", {"name": "Guitar", **bad}).startswith("Skill not added")
    assert storage.load_skills() == []


def test_log_streak_week_and_level(planner):
    add(planner, weekly_minutes=120)
    practise(planner, 50, date="2026-10-12", quality=3)
    out = practise(planner, 20, note="barre chords")
    assert out.startswith("Practice logged: 20m of Guitar. Total 1h10, level 1 (Starting), this week 1h10 of 2h00.")
    assert "Milestone: 1 hour! Added to your wins." in out
    assert "2-day streak, last today" in planner.dispatch_tool("get_skills", {})


def test_last_week_does_not_count_this_week(planner):
    add(planner, weekly_minutes=60)
    practise(planner, 60, date="2026-10-11")   # Sunday of last week
    assert "week 0m/1h00" in planner.dispatch_tool("get_skills", {})


def test_milestones_and_target_go_to_the_wins_journal(planner):
    import storage
    add(planner, target_hours=2)
    out = practise(planner, 130)
    assert "Milestone: 1 hour, the 2 hour target!" in out
    assert [w["text"] for w in storage.load_wins()] == ["Guitar: reached the 2 hour target of practice"]
    out = practise(planner, 300)
    assert "5 hours" in out and "New level: Getting going." in out


def test_target_on_a_milestone_is_marked(planner):
    add(planner, target_hours=1)
    assert "Milestone: 1 hour (your target)!" in practise(planner, 60)


def test_no_win_when_asked(planner):
    import storage
    add(planner)
    practise(planner, 70, log_win=False)
    assert storage.load_wins() == []


@pytest.mark.parametrize("bad", [{"minutes": 0}, {"minutes": 721}, {"minutes": "x"}, {"minutes": True},
                                 {"minutes": 10, "date": "2026-10-20"}, {"minutes": 10, "quality": 6},
                                 {"minutes": 10, "quality": 0}, {"minutes": 10, "note": "x" * 161}])
def test_bad_practice_logs_nothing(planner, bad):
    import storage
    add(planner)
    assert planner.dispatch_tool("log_practice", {"skill": "guitar", **bad}).startswith("Practice not logged")
    assert storage.load_skills()[0]["sessions"] == []


def test_paused_skill_refuses_practice_and_resumes(planner):
    d = planner.dispatch_tool
    add(planner)
    assert "paused" in d("update_skill", {"skill": "guitar", "fields": {"status": "pause"}})
    assert "is paused" in practise(planner, 10)
    d("update_skill", {"skill": "guitar", "fields": {"status": "resume"}})
    assert practise(planner, 10).startswith("Practice logged")


def test_delete_last_or_by_id(planner):
    import storage
    add(planner)
    practise(planner, 10, date="2026-10-12")
    practise(planner, 20)
    assert planner.dispatch_tool("delete_practice", {"skill": "guitar"}) == "Removed 20m of Guitar practice on 2026-10-13."
    sid = storage.load_skills()[0]["sessions"][0]["id"]
    assert "10m" in planner.dispatch_tool("delete_practice", {"skill": "guitar", "session": sid})
    assert "no practice logged" in planner.dispatch_tool("delete_practice", {"skill": "guitar"})
    practise(planner, 5)
    assert "no session 'zz'" in planner.dispatch_tool("delete_practice", {"skill": "guitar", "session": "zz"})


def test_detail_with_pace_eta_bars_and_flashcards(planner):
    d = planner.dispatch_tool
    add(planner, target_hours=10, weekly_minutes=60, why="play at the wedding", deck="Chords")
    d("add_flashcards", {"cards": [{"front": "C", "back": "x32010"}], "deck": "chords"})
    for day in ("2026-09-29", "2026-10-06", "2026-10-13"):
        practise(planner, 60, date=day, quality=4)
    out = d("get_skill", {"skill": "guitar"})
    assert out.startswith("Guitar - play at the wedding [id=")
    assert "Practised 3h00 in 3 sessions of a 10 h target (30%)." in out
    # 180 minutes over 15 days = 12 a day; 420 minutes left = 35 days
    assert "Pace: 84 min a week over the last 15 days; at this pace you reach the target on 2026-11-17." in out
    assert "This week: 1h00 of 1h00, on track." in out
    assert "Flashcards (chords deck): 1 card due - review_flashcards." in out
    assert "  10-12 #################### 1h00" in out and "[session=" in out


def test_short_history_has_no_pace(planner):
    add(planner)
    practise(planner, 30)
    assert "Pace: shown after a week of practice." in planner.dispatch_tool("get_skill", {"skill": "guitar"})


def test_quality_trend(planner):
    add(planner)
    for i, q in enumerate((1, 1, 1, 5, 5, 5)):
        practise(planner, 10, date=f"2026-10-0{i + 1}", quality=q)
    assert "going better lately" in planner.dispatch_tool("get_skill", {"skill": "guitar"})


def test_plan_apply_and_finish_logs_practice(planner):
    import storage
    d = planner.dispatch_tool
    add(planner, weekly_minutes=90)
    out = d("plan_practice", {})
    assert out == ("Proposed practice blocks (nothing saved yet):\n- Tue 13 Oct 09:00-10:00 Guitar (1h00)\n"
                   "- Wed 14 Oct 07:00-07:30 Guitar (30m)\nRun plan_practice again with apply=true to save these as time blocks.")
    assert storage.load_timeblocks() == []
    assert "Practice blocks created:" in d("plan_practice", {"apply": True})
    assert d("plan_practice", {}).startswith("Every active skill with a weekly goal is on track")
    assert "Planned: 2026-10-13 09:00-10:00, 2026-10-14 07:00-07:30" in d("get_skill", {"skill": "guitar"})
    out = d("finish_time_block", {"block": "Practice", "date": "2026-10-13"})
    assert "Logged 1h00 of Guitar." in out
    assert "Logged" not in d("finish_time_block", {"block": "Practice", "date": "2026-10-13"})
    assert len(storage.load_skills()[0]["sessions"]) == 1
    assert "from a time block" in d("get_skill", {"skill": "guitar"})


def test_finishing_a_future_block_does_not_log(planner):
    d = planner.dispatch_tool
    add(planner, weekly_minutes=90)
    d("plan_practice", {"apply": True})
    assert "when the day comes" in d("finish_time_block", {"block": "Practice", "date": "2026-10-14"})


def test_finishing_a_block_of_a_deleted_skill(planner):
    d = planner.dispatch_tool
    add(planner, weekly_minutes=60)
    d("plan_practice", {"apply": True})
    d("delete_skill", {"skill": "guitar"})
    assert "no longer exists" in d("finish_time_block", {"block": "Practice"})


def test_plan_with_no_room(planner, monkeypatch):
    import timebudgets
    add(planner, weekly_minutes=60)
    monkeypatch.setattr(timebudgets, "_free_gaps", lambda day: [])
    out = planner.dispatch_tool("plan_practice", {})
    assert out == "No free gap left this week for practice.\nStill 1h00 short for Guitar: no more room this week."


def test_plan_one_skill_and_bad_apply(planner):
    d = planner.dispatch_tool
    add(planner, weekly_minutes=30)
    d("add_skill", {"name": "Spanish", "weekly_minutes": 30})
    out = d("plan_practice", {"skill": "spanish"})
    assert "Spanish" in out and "Guitar" not in out
    assert d("plan_practice", {"apply": "yes"}).startswith("Cannot plan practice")
    assert d("plan_practice", {"skill": "zzz"}).startswith("Cannot plan practice")


def test_agenda_from_thursday_and_nudges(planner):
    import nudges
    d = planner.dispatch_tool
    add(planner, weekly_minutes=60)
    assert "Practice behind:" not in d("get_today_agenda", {})
    planner.set_now(datetime(2026, 10, 15, 9, 0))
    assert "Guitar: 0m of 1h00 this week (1h00 to go" in d("get_today_agenda", {})
    assert not any("Guitar" in n for n in nudges._planner_nudges())
    planner.set_now(datetime(2026, 10, 20, 9, 0))
    assert any("No Guitar practice for 7 days" in n for n in nudges._planner_nudges())


def test_suggest_next_task_offers_practice(planner):
    d = planner.dispatch_tool
    add(planner, weekly_minutes=120)
    out = d("suggest_next_task", {"minutes": 45})
    assert out.startswith("Do this now: Practice Guitar (~45 min) [skill id=")
    assert "2 hours" not in out and "120 min behind" in out
    assert "Practice Guitar" not in d("suggest_next_task", {"minutes": 10})


def test_timeline_and_weekly_review(planner):
    d = planner.dispatch_tool
    add(planner)
    practise(planner, 30, date="2026-10-12")
    practise(planner, 15, date="2026-10-12")
    assert "Practised Guitar for 45m" in d("get_life_timeline", {"kinds": "practice"})
    assert "- Practice: Guitar 45m" in d("start_weekly_review", {})


def test_update_and_junk(planner):
    import storage
    d = planner.dispatch_tool
    add(planner)
    d("add_skill", {"name": "Chess"})
    assert "already a skill" in d("update_skill", {"skill": "chess", "fields": {"name": "guitar"}})
    assert "200 h" in d("update_skill", {"skill": "chess", "fields": {"target_hours": 200}})
    assert d("update_skill", {"skill": "chess", "fields": {"status": "done"}}).startswith("Skill not changed")
    storage.save_skills([{"id": "a", "name": "x", "status": "active", "target_hours": 5, "weekly_minutes": 0,
                          "sessions": [5, {"date": "bad", "minutes": 3}, {"date": "2026-10-13", "minutes": -1},
                                       {"date": "2026-10-13", "minutes": 30}]}, "junk"])
    assert "x: 30m of 5 h" in d("get_skills", {})
