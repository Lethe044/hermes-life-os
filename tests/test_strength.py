"""Strength training: sets, personal records, progress and volume."""

from __future__ import annotations

from datetime import date, datetime

import pytest


def run(name, **inp):
    import strength
    return strength.run_tool(name, inp)


def lift(exercise, sets, **kw):
    return run("log_lift", exercise=exercise, sets=sets, **kw)


def seed(rows):
    import storage
    storage.save_lifts(rows)


def stored():
    import storage
    return storage.load_lifts()


def row(day, exercise, sets, rid=None, note=""):
    return {"id": rid or f"{exercise[:2]}{day[5:7]}{day[8:]}", "date": day, "exercise": exercise,
            "sets": [{"kg": kg, "reps": reps} for kg, reps in sets], "note": note}


# ------------------------------------------------------------------ log_lift

def test_first_session_reply(planner):
    out = lift("Bench", "3x5 @ 80", note="felt easy").splitlines()
    rid = stored()[0]["id"]
    assert out == [f"Logged bench press on 2026-10-13: 3x5 @ 80 kg [id={rid}].",
                   "Volume 1,200 kg, best e1RM 93.3.",
                   "First bench press session: records start here."]
    assert stored()[0] == {"id": rid, "date": "2026-10-13", "exercise": "bench press",
                           "sets": [{"kg": 80.0, "reps": 5}] * 3, "note": "felt easy"}


def test_new_records_reply(planner):
    lift("bench press", "3x5 @ 80", date="2026-10-01")
    out = lift("bench", "80x6, 82.5x5, 85x3", date="2026-10-05").splitlines()
    assert out[0].startswith("Logged bench press on 2026-10-05: 1x6 @ 80 kg, 1x5 @ 82.5 kg, 1x3 @ 85 kg [id=")
    assert out[1:] == ["Volume 1,147.5 kg, best e1RM 96.2.",
                       "New personal record: heaviest weight 85 kg (was 80), best e1RM 96.2 (was 93.3), "
                       "most reps at 80 kg: 6 (was 5)."]


def test_no_record_and_rep_record_only(planner):
    lift("squat", "100x5", date="2026-10-01")
    assert lift("squat", "90x5", date="2026-10-03").splitlines()[-1] == "No new record (best e1RM 116.7)."
    out = lift("squat", "90x7")
    assert out.splitlines()[-1] == "New personal record: most reps at 90 kg: 7 (was 5)."


def test_bodyweight_session(planner):
    out = lift("pull ups", "bw x 10, bw x 8").splitlines()
    assert out[0].startswith("Logged pull-up on 2026-10-13: 1x10 @ bodyweight, 1x8 @ bodyweight [id=")
    assert out[1] == "Bodyweight, 18 reps in all."
    assert lift("pull-up", "bw x 12").splitlines()[-1] == "New personal record: most reps at bodyweight: 12 (was 10)."


def test_names_keep_first_spelling_and_aliases(planner):
    lift("Bench Press", "80x5")
    lift("bench", "80x5")
    lift("BENCH PRESS", "80x5")
    lift("squats", "100x5")
    lift("Squat", "100x5")
    lift("dl", "140x5")
    lift("deadlifts", "140x5")
    lift("ohp", "50x5")
    lift("Lunges", "20x10")
    lift("lunge", "20x10")
    assert [r["exercise"] for r in stored()] == ["Bench Press"] * 3 + ["squat"] * 2 + ["deadlift"] * 2 + \
        ["overhead press", "Lunges", "Lunges"]


SET_FORMS = [
    ("3x5 @ 80", [(80, 5)] * 3),
    ("3 x 5 @ 80kg", [(80, 5)] * 3),
    ("80x5, 82.5x5, 85x3", [(80, 5), (82.5, 5), (85, 3)]),
    ("5x5x100", [(100, 5)] * 5),
    ("8 @ 60", [(60, 8)]),
    ("80kg x 5", [(80, 5)]),
    ("bw x 10", [(0, 10)]),
    ("2x5@100; 1x3 @ 110", [(100, 5), (100, 5), (110, 3)]),
    ("3X5 @ 80", [(80, 5)] * 3),
    ([{"kg": 80, "reps": 5}, {"kg": "82.5", "reps": "3"}], [(80, 5), (82.5, 3)]),
    ({"kg": 60, "reps": 12}, [(60, 12)]),
    ("30x1 @ 0", [(0, 1)] * 30),
    ("1000x1, 0x100", [(1000, 1), (0, 100)]),
]


def test_set_forms(planner):
    for sets, expected in SET_FORMS:
        seed([])
        assert lift("row", sets).startswith("Logged row"), sets
        assert [(s["kg"], s["reps"]) for s in stored()[0]["sets"]] == expected, sets


LOG_REFUSALS = [
    ({"exercise": "", "sets": "80x5"}, "the exercise cannot be empty"),
    ({"exercise": 5, "sets": "80x5"}, "the exercise must be text"),
    ({"exercise": "x" * 41, "sets": "80x5"}, "at most 40 characters"),
    ({"exercise": "squat", "sets": None}, "give the sets"),
    ({"exercise": "squat", "sets": ""}, "give the sets"),
    ({"exercise": "squat", "sets": []}, "give the sets"),
    ({"exercise": "squat", "sets": 5}, "give the sets"),
    ({"exercise": "squat", "sets": "3x5"}, None),   # 3 kg x 5 is fine: control case
    ({"exercise": "squat", "sets": "heavy"}, "cannot read the sets 'heavy'"),
    ({"exercise": "squat", "sets": "31x5 @ 80"}, "1 to 30 sets"),
    ({"exercise": "squat", "sets": "16x5 @ 80, 15x5 @ 80"}, "1 to 30 sets"),
    ({"exercise": "squat", "sets": "1000.5x1"}, "kg must be from 0"),
    ({"exercise": "squat", "sets": "80x0"}, "reps must be a whole number from 1 to 100"),
    ({"exercise": "squat", "sets": "80x101"}, "reps must be a whole number"),
    ({"exercise": "squat", "sets": [{"kg": 80, "reps": 2.5}]}, "reps must be a whole number"),
    ({"exercise": "squat", "sets": [{"kg": True, "reps": 1}]}, "kg must be a number"),
    ({"exercise": "squat", "sets": [{"kg": -1, "reps": 1}]}, "kg must be from 0"),
    ({"exercise": "squat", "sets": [{"kg": float("nan"), "reps": 1}]}, "kg must be a number"),
    ({"exercise": "squat", "sets": [{"kg": "nan", "reps": 1}]}, "kg must be a number"),
    ({"exercise": "squat", "sets": [{"kg": 80}]}, 'each set must be {"kg"'),
    ({"exercise": "squat", "sets": [[80, 5]]}, 'each set must be {"kg"'),
    ({"exercise": "squat", "sets": "80x5", "date": "2026-10-14"}, "in the future"),
    ({"exercise": "squat", "sets": "80x5", "date": "2025-10-01"}, "more than 365 days ago"),
    ({"exercise": "squat", "sets": "80x5", "date": "13/10/2026"}, "is not a valid date"),
    ({"exercise": "squat", "sets": "80x5", "date": 20261013}, "YYYY-MM-DD"),
    ({"exercise": "squat", "sets": "80x5", "note": "n" * 201}, "at most 200 characters"),
    ({"exercise": "squat", "sets": "80x5", "note": ["x"]}, "the note must be text"),
]


def test_refused_logs_change_nothing(planner):
    for inp, why in LOG_REFUSALS:
        seed([row("2026-10-01", "squat", [(100, 5)], rid="keep1")])
        before = stored()
        out = run("log_lift", **inp)
        if why is None:
            assert out.startswith("Logged squat"), out
            continue
        assert out.startswith("Lift not logged: ") and why in out, out
        assert stored() == before, inp


def test_backdated_session_compares_with_earlier_ones_only(planner):
    lift("squat", "120x5", date="2026-10-10")
    out = lift("squat", "100x5", date="2026-10-01").splitlines()
    assert len(out) == 2 and out[1] == "Volume 500 kg, best e1RM 116.7."
    out = lift("squat", "110x5", date="2026-10-05")
    assert out.splitlines()[-1] == "New personal record: heaviest weight 110 kg (was 100), best e1RM 128.3 (was 116.7)."


def test_e1rm_formula(planner):
    import strength
    assert strength.e1rm(100, 1) == 100
    assert strength.e1rm(100, 3) == pytest.approx(110)
    assert strength.e1rm(0, 20) == 0


# ------------------------------------------------------------------ progress

def test_progress_lines_and_chart(planner):
    seed([row("2026-08-01", "Squat", [(100, 5)] * 3, rid="s1"),
          row("2026-09-01", "Squat", [(105, 5), (110, 3)], rid="s2"),
          row("2026-10-01", "Squat", [(120, 1)], rid="s3"), row("2026-03-01", "Squat", [(60, 5)], rid="old")])
    assert run("get_lift_progress", exercise="squats").splitlines() == [
        "Squat, last 180 days: 3 sessions.",
        "2026-08-01 top 100 kg x 5, e1RM 116.7, volume 1,500 kg [id=s1]",
        "2026-09-01 top 110 kg x 3, e1RM 122.5, volume 855 kg [id=s2]",
        "2026-10-01 top 120 kg x 1, e1RM 120.0, volume 120 kg [id=s3]",
        "e1RM 116.7 -> 120.0 (+2.9%) from 2026-08-01 to 2026-10-01.",
        "e1RM per session:",
        "2026-08-01 ###################  116.7",
        "2026-09-01 #################### 122.5",
        "2026-10-01 #################### 120.0",
        "Last session 12 days ago (2026-10-01).",
    ]


def test_progress_window_and_single_session(planner):
    seed([row("2026-08-01", "squat", [(100, 5)]), row("2026-10-13", "squat", [(100, 6)], rid="today")])
    out = run("get_lift_progress", exercise="squat", days=30)
    assert "1 session." in out and "One session in this window, so no change yet." in out
    assert out.endswith("Last session today (2026-10-13).")
    seed([row("2026-08-01", "squat", [(100, 5)])])
    assert run("get_lift_progress", exercise="squat", days="30") == \
        "No squat sessions in the last 30 days. Last session 73 days ago (2026-08-01)."


def test_progress_shows_the_last_30(planner):
    seed([row(f"2026-09-{d:02d}", "squat", [(100 + d, 5)], rid=f"r{d}") for d in range(1, 31)] +
         [row("2026-10-01", "squat", [(140, 5)], rid="r31"), row("2026-10-02", "squat", [(141, 5)], rid="r32")])
    out = run("get_lift_progress", exercise="squat")
    assert "32 sessions." in out and "(showing the last 30)" in out
    assert "[id=r1]" not in out and "[id=r2]" not in out and "[id=r3]" in out
    assert "from 2026-09-01 to 2026-10-02" in out   # the change still spans the whole window


def test_bodyweight_progress_has_no_chart(planner):
    seed([row("2026-10-01", "pull-up", [(0, 10)]), row("2026-10-05", "pull-up", [(0, 12)])])
    out = run("get_lift_progress", exercise="pull")
    assert "top bodyweight x 12, e1RM 0.0, volume 0 kg" in out
    assert "#" not in out and "->" not in out


PROGRESS_REFUSALS = [
    ({"exercise": "squat", "days": 0}, "days must be a whole number from 1 to 3650"),
    ({"exercise": "squat", "days": 3651}, "days must be"),
    ({"exercise": "squat", "days": 2.5}, "days must be"),
    ({"exercise": "squat", "days": True}, "days must be"),
    ({"exercise": "squat", "days": "a week"}, "days must be"),
    ({"exercise": None}, "say which exercise"),
    ({"exercise": ["squat"]}, "say which exercise"),
    ({"exercise": "curl"}, "no exercise matches 'curl'. Use get_personal_records to see them."),
    ({"exercise": "press"}, "'press' matches 2 exercises (bench press; overhead press). Use the full name."),
]


def test_progress_refusals(planner):
    seed([row("2026-10-01", "squat", [(100, 5)]), row("2026-10-01", "bench press", [(80, 5)]),
          row("2026-10-01", "overhead press", [(50, 5)])])
    for inp, why in PROGRESS_REFUSALS:
        out = run("get_lift_progress", **inp)
        assert out.startswith("Cannot show progress: ") and why in out, out
        if why.endswith("."):
            assert out == f"Cannot show progress: {why}"


def test_progress_without_lifts(planner):
    assert run("get_lift_progress", exercise="squat") == \
        "Cannot show progress: no lifts logged yet. Log one with log_lift."


# ------------------------------------------------------------------ records

def test_personal_records(planner):
    seed([row("2026-09-01", "Bench press", [(100, 1)]), row("2026-09-10", "Bench press", [(95, 5)]),
          row("2026-10-01", "Bench press", [(100, 3), (90, 8)]), row("2026-10-02", "squat", [(140, 3)]),
          row("2026-10-03", "pull-up", [(0, 10), (0, 12)])])
    assert run("get_personal_records", exercise="bench").splitlines() == [
        "Bench press: heaviest 100 kg x 1 (2026-09-01), best e1RM 114.0 (2026-10-01), most reps at 100 kg: 3 "
        "(2026-10-01); 3 sessions."]
    assert run("get_personal_records").splitlines() == [
        "Personal records (3 exercises):",
        "Bench press: heaviest 100 kg x 1 (2026-09-01), best e1RM 114.0 (2026-10-01), most reps at 100 kg: 3 "
        "(2026-10-01); 3 sessions.",
        "Pull-up: most reps at bodyweight: 12 (2026-10-03); 1 session.",
        "Squat: heaviest 140 kg x 3 (2026-10-02), best e1RM 154.0 (2026-10-02), most reps at 140 kg: 3 (2026-10-02); "
        "1 session.",
    ]


def test_records_empty_and_unknown(planner):
    assert run("get_personal_records") == "No lifts logged yet. Log one with log_lift."
    assert run("get_personal_records", exercise="squat") == \
        "Cannot show records: no lifts logged yet. Log one with log_lift."
    seed([row("2026-10-01", "squat", [(100, 5)])])
    assert run("get_personal_records", exercise="curl").startswith("Cannot show records: no exercise matches 'curl'")


# ------------------------------------------------------------------ volume

def test_training_volume(planner):
    seed([row("2026-10-12", "squat", [(100, 5)] * 3), row("2026-10-08", "squat", [(100, 5)]),
          row("2026-10-01", "Bench press", [(80, 5)] * 5), row("2026-09-20", "deadlift", [(150, 5)]),
          row("2026-09-10", "deadlift", [(140, 5)]), row("2026-05-01", "curl", [(20, 10)])])
    assert run("get_training_volume").splitlines() == [
        "Lifting, last 28 days: 4 sessions, volume 4,750 kg, 1.0 sessions a week.",
        "- Bench press: 1 session, volume 2,000 kg",
        "- Squat: 2 sessions, volume 2,000 kg",
        "- Deadlift: 1 session, volume 750 kg",
        "Not trained for 14+ days: Deadlift (last 2026-09-20, 23 days ago).",
    ]
    assert run("get_training_volume", days=7).splitlines()[0] == \
        "Lifting, last 7 days: 2 sessions, volume 2,000 kg, 2.0 sessions a week."


def test_volume_empty_window_and_refusals(planner):
    assert run("get_training_volume") == "No lifts logged yet. Log one with log_lift."
    seed([row("2026-09-01", "squat", [(100, 5)])])
    assert run("get_training_volume", days=14).splitlines() == [
        "No lifts in the last 14 days.", "Not trained for 14+ days: Squat (last 2026-09-01, 42 days ago)."]
    assert run("get_training_volume", days=-1) == "Cannot show volume: days must be a whole number from 1 to 3650."


# ------------------------------------------------------------------ delete

def test_delete_latest_by_id_and_by_exercise(planner):
    seed([row("2026-10-01", "squat", [(100, 5)], rid="a"), row("2026-10-05", "squat", [(105, 5)], rid="b"),
          row("2026-10-03", "bench press", [(80, 5)], rid="c"), row("2026-10-02", "bench press", [(75, 5)], rid="d")])
    assert run("delete_lift") == "Deleted the squat session of 2026-10-05 (1x5 @ 105 kg)."
    assert run("delete_lift", lift="D") == "Deleted the bench press session of 2026-10-02 (1x5 @ 75 kg)."
    assert run("delete_lift", lift="bench") == "Deleted the bench press session of 2026-10-03 (1x5 @ 80 kg)."
    assert [r["id"] for r in stored()] == ["a"]


def test_delete_refusals_and_junk_by_id(planner):
    assert run("delete_lift") == "Lift not deleted: no lifts logged yet."
    seed([row("2026-10-01", "squat", [(100, 5)], rid="a"), {"id": "junk", "exercise": "", "sets": "x"}])
    before = stored()
    assert run("delete_lift", lift="zzz") == "Lift not deleted: no lift session 'zzz'. get_lift_progress shows the ids."
    assert run("delete_lift", lift=5).startswith("Lift not deleted: give the session's id")
    assert stored() == before
    assert run("delete_lift", lift="junk") == "Deleted the unreadable lift entry junk."
    assert [r["id"] for r in stored()] == ["a"]


# ------------------------------------------------------------------ junk and repairs

JUNK = ["text", 5, None, ["a"], {"id": "j1", "date": "2026-10-01", "sets": [{"kg": 80, "reps": 5}]},
        {"id": "j2", "date": "someday", "exercise": "squat", "sets": [{"kg": 80, "reps": 5}]},
        {"id": "j3", "date": "2026-10-01", "exercise": "squat", "sets": []},
        {"id": "j4", "date": "2026-10-01", "exercise": "squat", "sets": "3x5"},
        {"id": "j5", "date": "2026-10-01", "exercise": "squat", "sets": [{"kg": 2000, "reps": 5}]},
        {"id": "j6", "date": "2026-10-01", "exercise": "squat", "sets": [{"kg": 80, "reps": 0}]},
        {"id": "j7", "date": "2026-10-01", "exercise": "squat", "sets": [{"kg": "80", "reps": 5}]},
        {"id": "j8", "date": 20261001, "exercise": "squat", "sets": [{"kg": 80, "reps": 5}]}]


def test_junk_rows_are_skipped(planner):
    import strength
    seed(JUNK + [row("2026-10-01", "squat", [(100, 5)], rid="ok")])
    assert run("get_personal_records") == ("Personal records (1 exercise):\n"
                                           "Squat: heaviest 100 kg x 5 (2026-10-01), best e1RM 116.7 (2026-10-01), "
                                           "most reps at 100 kg: 5 (2026-10-01); 1 session.")
    assert "1 session." in run("get_lift_progress", exercise="squat")
    assert run("get_training_volume").startswith("Lifting, last 28 days: 1 session, volume 500 kg")
    assert lift("squat", "105x5").splitlines()[-1].startswith("New personal record: heaviest weight 105 kg (was 100)")
    assert len(strength.timeline_events("2026-01-01", "2026-12-31")) == 1
    assert strength.nudges() == [] and strength.year_lines(2026)
    assert [strength.valid(r) for r in JUNK] == [False] * len(JUNK)
    assert run("delete_lift").startswith("Deleted the squat session of 2026-10-13")


def test_store_that_is_not_a_list_reads_as_empty(planner):
    seed({"oops": 1})
    assert run("get_personal_records") == "No lifts logged yet. Log one with log_lift."


def test_rows_without_id_get_one(planner):
    seed([{"date": "2026-10-01", "exercise": "squat", "sets": [{"kg": 100, "reps": 5}], "note": ""}])
    run("get_personal_records")
    assert len(stored()[0]["id"]) == 8


def test_repair_hint(planner):
    import strength
    assert strength.repair_hint(row("2026-10-01", "squat", [(100, 5)], rid="ok")) is None
    assert strength.repair_hint(JUNK[4]) == ("no exercise name",
                                             "delete_lift(lift='j1') and log it again with log_lift")
    assert strength.repair_hint(JUNK[5])[0] == "a date that cannot be read"
    assert strength.repair_hint(JUNK[11])[0] == "a date that cannot be read"
    for junk in JUNK[6:11]:
        assert strength.repair_hint(junk) == ("no usable sets (kg 0-1000, reps 1-100)",
                                              f"delete_lift(lift={junk['id']!r}) and log it again with log_lift")


TOOLS = ["log_lift", "get_lift_progress", "get_personal_records", "get_training_volume", "delete_lift"]


def test_junk_input_never_raises(planner):
    import strength
    keys = ("exercise", "sets", "date", "note", "days", "lift")
    for name in TOOLS:
        for value in [None, 5, -1.5, True, [], ["x"], {}, {"a": 1}, "", "zzz", float("inf")]:
            seed([row("2026-10-01", "squat", [(100, 5)], rid="a")])
            out = run(name, **{k: value for k in keys})
            assert isinstance(out, str) and out, (name, value)
            assert isinstance(strength.run_tool(name, value), str)


def test_unknown_tool(planner):
    assert run("lift_things") == "Unknown strength tool: lift_things"


# ------------------------------------------------------------------ hooks

def test_nudges(planner):
    import strength
    seed([row("2026-09-01", "squat", [(100, 5)]), row("2026-09-20", "squat", [(100, 5)]),
          row("2026-10-03", "squat", [(100, 5)]), row("2026-09-25", "Bench press", [(80, 5)]),
          row("2026-09-28", "Bench press", [(80, 5)]), row("2026-09-30", "Bench press", [(80, 5)]),
          row("2026-10-01", "deadlift", [(140, 5)]), row("2026-09-01", "deadlift", [(140, 5)]),
          row("2026-07-01", "deadlift", [(140, 5)])])
    assert strength.nudges() == ["No Bench press for 13 days, after 3 sessions in the last 60 days."]
    assert strength.nudges(5) == ["No Bench press for 13 days, after 3 sessions in the last 60 days.",
                                  "No squat for 10 days, after 3 sessions in the last 60 days."]
    planner.set_now(datetime(2026, 10, 12, 9, 0))   # squat 9 days idle: no nudge yet
    assert strength.nudges(5) == ["No Bench press for 12 days, after 3 sessions in the last 60 days."]


def test_empty_hooks(planner):
    import strength
    assert strength.nudges() == [] and strength.year_lines(2026) == []
    assert strength.timeline_events("2026-01-01", "2026-12-31") == []
    seed([row("2026-10-13", "squat", [(100, 5)])])
    assert strength.agenda_lines() == []
    assert strength.week_items(7) == []
    assert strength.calendar_items(date(2026, 1, 1), date(2026, 12, 31)) == []


def test_year_lines(planner):
    import strength
    seed([row("2025-12-01", "squat", [(150, 5)]), row("2026-01-10", "squat", [(100, 5)]),
          row("2026-06-01", "squat", [(120, 5)]), row("2026-09-01", "squat", [(115, 5)]),
          row("2026-02-01", "bench press", [(80, 5)]), row("2026-03-01", "bench press", [(90, 5)]),
          row("2026-04-01", "pull-up", [(0, 5)]), row("2026-05-01", "pull-up", [(0, 9)])])
    assert strength.year_lines(2026) == ["Strength: 7 lift sessions.",
                                         "Biggest strength gain: squat e1RM 116.7 -> 140.0 kg."]
    assert strength.year_lines(2025) == ["Strength: 1 lift session."]
    assert strength.year_lines(2024) == []


def test_timeline_events(planner):
    import strength
    seed([row("2026-09-01", "bench press", [(90, 5)]), row("2026-09-05", "bench press", [(100, 3), (90, 5)]),
          row("2026-09-08", "bench press", [(95, 3)]), row("2026-09-10", "bench press", [(90, 7)]),
          row("2026-10-01", "pull-up", [(0, 10)]), row("2026-10-03", "pull-up", [(0, 12)])])
    assert sorted(strength.timeline_events("2026-09-01", "2026-12-31")) == [
        ("2026-09-05", "lifts", "New bench press record: 100 kg x 3 (e1RM 110.0)"),
        ("2026-09-10", "lifts", "New bench press record: 90 kg x 7 (e1RM 111.0)"),
        ("2026-10-03", "lifts", "New pull-up record: bodyweight x 12"),
    ]
    assert strength.timeline_events("2026-09-06", "2026-09-30") == [
        ("2026-09-10", "lifts", "New bench press record: 90 kg x 7 (e1RM 111.0)")]


def test_search_text_and_label(planner):
    import strength
    r = row("2026-10-01", "squat", [(100, 5), (100, 5), (110, 3)], rid="s1", note="new belt")
    assert strength.search_text(r) == "squat new belt"
    assert strength.search_label(r) == "Lift 2026-10-01: squat 2x5 @ 100 kg, 1x3 @ 110 kg [id=s1]"
    assert strength.search_text({"id": "x"}) == ""
    assert strength.search_label({"id": "x", "exercise": "squat"}) == "Lift session ?: squat [id=x]"
