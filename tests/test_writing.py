"""Writing projects."""

from __future__ import annotations

from datetime import date, datetime

import pytest


def at(p, month, day, year=2026):
    p.set_now(datetime(year, month, day, 9, 0))


@pytest.fixture()
def w(planner):
    import writing

    def call(name, inp):
        return writing.run_tool(name, inp)
    call.planner = planner
    call.mod = writing
    return call


def rows():
    import storage
    return storage.load_writing()


def seed(w):
    """Novel: added 2026-10-01 with 2,000 words, target 50,000 by 2026-11-30."""
    p = w.planner
    at(p, 10, 1)
    w("add_writing_project", {"name": "Novel", "target": 50000, "deadline": "2026-11-30", "start_words": 2000})
    for day, words in (("2026-10-01", 1000), ("2026-10-02", 1500), ("2026-10-05", 2000), ("2026-10-10", 800),
                       ("2026-10-11", 1200), ("2026-10-12", 500)):
        at(p, 10, int(day[-2:]))
        w("log_words", {"project": "novel", "words": words})
    at(p, 10, 13)
    return w("log_words", {"words": 700})


def test_add(w):
    out = w("add_writing_project", {"name": "Novel", "target": "50,000", "deadline": "2026-11-30"})
    rid = rows()[0]["id"]
    assert out == (f"Writing project added: Novel, 0 of 50,000 words, 1,021 words a day to finish by 2026-11-30 "
                   f"[id={rid}]. Log progress with log_words.")
    assert rows()[0] == {"id": rid, "name": "Novel", "target": 50000, "deadline": "2026-11-30", "start_words": 0,
                         "status": "active", "created": "2026-10-13", "finished": None, "log": []}
    out = w("add_writing_project", {"name": "Blog", "target": 100, "start_words": 99})
    assert out.startswith("Writing project added: Blog, 99 of 100 words [id=")


ADD_REFUSALS = [
    ({"name": "Thesis", "target": 99}, "target must be a whole number from 100 to 5,000,000."),
    ({"name": "Thesis", "target": 5_000_001}, "target must be"),
    ({"name": "Thesis", "target": True}, "target must be"),
    ({"name": "Thesis", "target": 1000.5}, "target must be"),
    ({"name": "Thesis", "target": "lots"}, "target must be"),
    ({"name": "Thesis"}, "target must be"),
    ({"name": "Thesis", "target": 1000, "deadline": "2026-10-13"}, "the deadline must be after today (2026-10-13)."),
    ({"name": "Thesis", "target": 1000, "deadline": "2026-09-01"}, "after today"),
    ({"name": "Thesis", "target": 1000, "deadline": "soon"}, "not a valid date"),
    ({"name": "Thesis", "target": 1000, "deadline": 20261201}, "YYYY-MM-DD"),
    ({"name": "Thesis", "target": 1000, "start_words": 1000}, "start_words (1,000) must be below the target (1,000)."),
    ({"name": "Thesis", "target": 1000, "start_words": -1}, "start_words must be"),
    ({"name": "", "target": 1000}, "the name cannot be empty."),
    ({"name": ["x"], "target": 1000}, "the name must be text."),
    ({"name": "x" * 61, "target": 1000}, "at most 60 characters"),
    ({"name": "NOVEL", "target": 1000}, "there is already a writing project called 'NOVEL'."),
]


def test_add_refusals_change_nothing(w):
    w("add_writing_project", {"name": "Novel", "target": 50000})
    before = rows()
    for inp, why in ADD_REFUSALS:
        out = w("add_writing_project", inp)
        assert out.startswith("Writing project not added: ") and why in out, (inp, out)
        assert rows() == before


def test_log_words_reply_and_same_day_adds(w):
    w("add_writing_project", {"name": "Novel", "target": 50000, "deadline": "2026-11-30"})
    assert w("log_words", {"project": "Novel", "words": 1200}) == (
        "Logged 1,200 words for Novel today.\n"
        "Total: 1,200 of 50,000 words (2%), 48,800 to go.\n"
        "To finish by 2026-11-30: 996 words a day (49 days left).")
    out = w("log_words", {"words": "300"})
    assert out.startswith("Logged 300 words for Novel today (1,500 that day).\nTotal: 1,500 of 50,000 words (3%)")
    assert rows()[0]["log"] == [{"date": "2026-10-13", "words": 1500}]


def test_log_total_and_its_refusals(w):
    w("add_writing_project", {"name": "Novel", "target": 50000, "start_words": 4000})
    w("log_words", {"words": 500, "date": "2026-10-12"})
    assert w("log_words", {"total": "5,600"}) == (
        "Logged 1,100 words for Novel today.\nTotal: 5,600 of 50,000 words (11%), 44,400 to go.")
    before = rows()
    out = w("log_words", {"total": 5000})
    assert out == ("Words not logged: Novel already counts 5,600 words, more than 5,000. If you cut text, keep "
                   "logging the new words with words=N instead of the total.")
    assert w("log_words", {"total": 5600}) == "Words not logged: Novel already counts 5,600 words; nothing new to log."
    assert rows() == before


def test_past_dates_and_no_target_line_without_deadline(w):
    w("add_writing_project", {"name": "Blog series", "target": 20000})
    assert w("log_words", {"words": 800, "date": "2026-10-10"}) == (
        "Logged 800 words for Blog series on 2026-10-10.\nTotal: 800 of 20,000 words (4%), 19,200 to go.")
    assert rows()[0]["log"] == [{"date": "2026-10-10", "words": 800}]


LOG_REFUSALS = [
    ({"words": 0}, "words must be a whole number from 1 to 50,000."),
    ({"words": 50001}, "words must be"),
    ({"words": 12.5}, "words must be"),
    ({"words": "many"}, "words must be"),
    ({"words": False}, "words must be"),
    ({"words": 10, "total": 20}, "give either words (written that day) or total"),
    ({}, "give words (written that day) or total"),
    ({"total": -5}, "total must be"),
    ({"words": 10, "date": "2026-10-14"}, "in the future"),
    ({"words": 10, "date": "2025-01-01"}, "more than 365 days ago"),
    ({"words": 10, "date": "yesterday"}, "not a valid date"),
    ({"words": 49600}, "that would make 50,100 words on 2026-10-13; a day can hold at most 50,000."),
    ({"total": 60000}, "that would make 60,000 words"),
    ({"words": 10, "project": "zzz"}, "no writing project matches 'zzz'. Use get_writing_progress to see them."),
    ({"words": 10, "project": 7}, "say which writing project"),
]


def test_log_refusals_change_nothing(w):
    w("add_writing_project", {"name": "Novel", "target": 100000})
    w("log_words", {"words": 500})
    before = rows()
    for inp, why in LOG_REFUSALS:
        out = w("log_words", inp)
        assert out.startswith("Words not logged: ") and why in out, (inp, out)
        assert rows() == before


def test_reaching_the_target_marks_done(w):
    w("add_writing_project", {"name": "Short story", "target": 1000, "deadline": "2026-10-20", "start_words": 300})
    out = w("log_words", {"words": 900})
    assert out == ("Logged 900 words for Short story today.\nTotal: 1,200 of 1,000 words (120%), 0 to go.\n"
                   "Target reached: Short story is done with 1,200 words.")
    assert rows()[0]["status"] == "done" and rows()[0]["finished"] == "2026-10-13"
    # editing past the target still counts, without saying it again
    assert "Target reached" not in w("log_words", {"words": 100})
    assert w("get_writing_progress", {}).startswith("No active writing projects.\nFinished: Short story (1,300 words) [id=")


def test_paused_refuses_and_default_and_ambiguous_refs(w):
    w("add_writing_project", {"name": "Thesis chapter 1", "target": 8000})
    w("add_writing_project", {"name": "Thesis chapter 2", "target": 8000})
    assert w("log_words", {"words": 10}).startswith("Words not logged: say which writing project")
    out = w("log_words", {"project": "thesis", "words": 10})
    assert out.startswith("Words not logged: 'thesis' matches 2 writing projects (Thesis chapter 1; Thesis chapter 2).")
    w("update_writing_project", {"project": "chapter 2", "fields": {"status": "paused"}})
    assert w("log_words", {"words": 10}).startswith("Logged 10 words for Thesis chapter 1")   # the one active project
    before = rows()
    out = w("log_words", {"project": "chapter 2", "words": 10})
    assert out == ("Words not logged: 'Thesis chapter 2' is paused. Resume it with update_writing_project"
                   "(project='Thesis chapter 2', fields={'status': 'active'}).")
    assert rows() == before


def test_full_progress(w):
    seed(w)
    rid = rows()[0]["id"]
    out = w("get_writing_progress", {"project": "Novel"})
    assert out == "\n".join([
        f"Novel [id={rid}]: 9,700 of 50,000 words (19%), 40,300 to go. Status: active.",
        "Last 7 days: 3,200 words; last 30 days: 7,700 words.",
        "Average per writing day: 1,100 words over 7 writing days. Best day: 2,000 words on 2026-10-05.",
        "Streak: 4 days in a row.",
        "Deadline 2026-11-30: 49 days left, 823 words a day needed.",
        "Schedule: behind by 1,743 words (straight line from 2026-10-01 to 2026-11-30).",
        "Projected finish at the 30-day average (592 words a day): 2026-12-21.",
        "Last 14 days:",
        "  09-30 Wed 0",
        "  10-01 Thu ########## 1,000",
        "  10-02 Fri ############### 1,500",
        "  10-03 Sat 0",
        "  10-04 Sun 0",
        "  10-05 Mon #################### 2,000",
        "  10-06 Tue 0",
        "  10-07 Wed 0",
        "  10-08 Thu 0",
        "  10-09 Fri 0",
        "  10-10 Sat ######## 800",
        "  10-11 Sun ############ 1,200",
        "  10-12 Mon ##### 500",
        "  10-13 Tue ####### 700",
    ])


def test_log_reply_in_seed_and_on_track(w):
    assert seed(w) == ("Logged 700 words for Novel today.\nTotal: 9,700 of 50,000 words (19%), 40,300 to go.\n"
                       "To finish by 2026-11-30: 823 words a day (49 days left).")
    w("log_words", {"words": 3000})
    out = w("get_writing_progress", {"project": "novel"})
    assert "Schedule: on track (1,257 words ahead) (straight line from 2026-10-01 to 2026-11-30)." in out


def test_progress_list_and_streak_from_yesterday(w):
    seed(w)
    w("add_writing_project", {"name": "Poems", "target": 5000})
    w("update_writing_project", {"project": "poems", "fields": {"status": "paused"}})
    w.planner.set_now(datetime(2026, 10, 14, 9, 0))
    ids = {r["name"]: r["id"] for r in rows()}
    assert w("get_writing_progress", {}) == (
        f"Novel [id={ids['Novel']}]: 9,700/50,000 words (19%), streak 4 days, 840 a day to finish by 2026-11-30\n"
        f"Poems (paused) [id={ids['Poems']}]: 0/5,000 words (0%), streak 0 days")


def test_progress_without_data(w):
    w("add_writing_project", {"name": "Memoir", "target": 80000, "start_words": 1000})
    out = w("get_writing_progress", {"project": "memoir"})
    assert "Projected finish: not enough data." in out and out.endswith("Last 14 days: no words.")
    assert "Deadline" not in out and "Average per writing day" not in out and "Streak: 0 days in a row." in out
    assert w("get_writing_progress", {"project": "nope"}).startswith("Cannot show writing progress: no writing project")


def test_empty_store(w):
    assert w("get_writing_progress", {}) == "No writing projects yet. Add one with add_writing_project."
    m = w.mod
    assert m.nudges(5) == [] and m.agenda_lines() == [] and m.week_items(7) == [] and m.year_lines(2026) == []
    assert m.calendar_items(date(2026, 1, 1), date(2027, 12, 31)) == [] and m.timeline_events("2000", "2999") == []
    assert w("delete_writing_project", {"project": "x"}).startswith("Writing project not deleted: no writing project")


def test_update(w):
    seed(w)
    out = w("update_writing_project", {"project": "novel", "fields": {"name": "The Novel", "target": "60000",
                                                                       "deadline": "2026-12-31"}})
    assert out == "Updated The Novel: name The Novel, target 60,000 words, deadline 2026-12-31."
    assert w("update_writing_project", {"project": "novel", "fields": {"deadline": ""}}) == \
        "Updated The Novel: deadline none."
    assert rows()[0]["deadline"] is None
    out = w("update_writing_project", {"project": "novel", "fields": {"target": 9000}})
    assert out == ("Updated The Novel: target 9,000 words. With 9,700 words the new target is reached, so it is "
                   "marked done.")
    assert rows()[0]["status"] == "done" and rows()[0]["finished"] == "2026-10-13"
    out = w("update_writing_project", {"project": "novel", "fields": {"target": 12000}})
    assert out.endswith("With 9,700 words the new target is not reached yet, so it is active again.")
    assert rows()[0]["status"] == "active" and rows()[0]["finished"] is None
    assert w("update_writing_project", {"project": "novel", "fields": {"status": "Finished"}}) == \
        "Updated The Novel: status done."


UPDATE_REFUSALS = [
    ({}, "nothing to change"),
    ("status", "nothing to change"),
    ({"words": 5}, "cannot change words. You can change name, target, deadline, status."),
    ({"target": 50}, "target must be"),
    ({"deadline": "2026-10-01"}, "after today"),
    ({"deadline": 5}, "YYYY-MM-DD"),
    ({"status": "abandoned"}, "status must be one of active, paused, done."),
    ({"status": None}, "status must be one of"),
    ({"name": "Poems"}, "there is already a writing project called 'Poems'."),
    ({"name": ""}, "the name cannot be empty."),
    ({"name": "Ok", "target": "x"}, "target must be"),
]


def test_update_refusals_change_nothing(w):
    seed(w)
    w("add_writing_project", {"name": "Poems", "target": 5000})
    before = rows()
    for fields, why in UPDATE_REFUSALS:
        out = w("update_writing_project", {"project": "novel", "fields": fields})
        assert out.startswith("Writing project not changed: ") and why in out, (fields, out)
        assert rows() == before


def test_delete(w):
    seed(w)
    w("add_writing_project", {"name": "Poems", "target": 5000})
    assert w("delete_writing_project", {"project": rows()[0]["id"]}) == "Deleted writing project Novel."
    assert [r["name"] for r in rows()] == ["Poems"]


def test_nudge_behind_schedule(w):
    seed(w)
    assert w.mod.nudges() == ["Novel is 1,743 words behind schedule: 823 words a day now finishes it by 2026-11-30."]


def test_nudge_idle_and_not_when_paused(w):
    p = w.planner
    at(p, 10, 5)
    w("add_writing_project", {"name": "Essays", "target": 10000})
    w("add_writing_project", {"name": "Fresh", "target": 10000})
    at(p, 10, 9)
    w("log_words", {"project": "essays", "words": 400})
    at(p, 10, 13)
    assert w.mod.nudges(5) == [
        "Essays: no words for 4 days (last on 2026-10-09). A short session keeps it moving.",
        "Fresh: no words for 8 days (added 2026-10-05). A short session keeps it moving."]
    assert len(w.mod.nudges()) == 1
    w("update_writing_project", {"project": "essays", "fields": {"status": "paused"}})
    at(p, 10, 6)
    assert w.mod.nudges(5) == []    # Fresh was added yesterday; Essays is paused


def test_deadline_passed(w):
    p = w.planner
    w("add_writing_project", {"name": "Zine", "target": 3000, "deadline": "2026-10-20"})
    w("log_words", {"words": 1000})
    at(p, 10, 21)
    assert w.mod.nudges() == ["Zine: the deadline 2026-10-20 has passed with 2,000 words to go. Set a new one with "
                              "update_writing_project."]
    assert w.mod.agenda_lines() == ["Zine: deadline 2026-10-20 passed, 2,000 words to go"]
    assert w.mod.week_items(7) == [("2026-10-21", "Zine: writing deadline (2,000 words to go)")]
    assert w("log_words", {"words": 10}).endswith(
        "The deadline 2026-10-20 has passed; set a new one with update_writing_project.")
    assert "Deadline 2026-10-20 has passed with 1,990 words to go." in w("get_writing_progress", {"project": "zine"})


def test_agenda_week_and_calendar(w):
    seed(w)
    w("add_writing_project", {"name": "NaNoWriMo", "target": 50000, "deadline": "2026-10-18"})
    w("add_writing_project", {"name": "Notes", "target": 1000})
    w("add_writing_project", {"name": "Paused one", "target": 1000, "deadline": "2026-10-15"})
    w("update_writing_project", {"project": "paused one", "fields": {"status": "paused"}})
    m = w.mod
    assert m.agenda_lines() == ["NaNoWriMo: 8,334 words a day to finish by 2026-10-18",
                                "Novel: 823 words a day to finish by 2026-11-30"]
    assert sorted(m.week_items(7)) == [("2026-10-15", "Paused one: writing deadline (1,000 words to go)"),
                                       ("2026-10-18", "NaNoWriMo: writing deadline (50,000 words to go)")]
    ids = {r["name"]: r["id"] for r in rows()}
    assert m.calendar_items(date(2026, 11, 1), date(2026, 11, 30)) == [
        (f"writing-{ids['Novel']}", date(2026, 11, 30), "Writing deadline: Novel (50,000 words)", "writing")]
    assert m.calendar_items(date(2026, 12, 1), date(2026, 12, 31)) == []


def test_year_lines_and_timeline(w):
    p = w.planner
    at(p, 12, 20, 2025)
    w("add_writing_project", {"name": "Old draft", "target": 2000})
    w("log_words", {"words": 500})
    at(p, 10, 13)
    w("log_words", {"words": 1600, "project": "old"})
    seed(w)
    m = w.mod
    assert m.year_lines(2026) == ["Wrote 9,300 words: Novel 7,700, Old draft 1,600"]
    assert m.year_lines(2025) == ["Wrote 500 words: Old draft 500"]
    assert m.year_lines(2024) == []
    assert sorted(m.timeline_events("2025-01-01", "2026-12-31")) == [
        ("2025-12-20", "writing", "Started writing Old draft (2,000 words)"),
        ("2026-10-01", "writing", "Started writing Novel (50,000 words)"),
        ("2026-10-13", "writing", "Finished writing Old draft (2,100 words)")]
    assert m.timeline_events("2026-10-02", "2026-10-12") == []


def test_search_hooks(w):
    seed(w)
    r = rows()[0]
    m = w.mod
    assert m.search_text(r) == "Novel"
    assert m.search_label(r) == f"Novel (writing, 9,700 of 50,000 words, active) [id={r['id']}]"
    assert m.search_text({"name": 5}) == "" and m.search_text("junk") == ""
    assert m.search_label({"id": "x1", "name": "Bad", "target": "?"}) == "Bad (writing project) [id=x1]"


def test_valid_and_repair_hints(w):
    m = w.mod
    ok = {"id": "a1", "name": "Novel", "target": 5000, "deadline": None, "start_words": 0, "status": "active",
          "created": "2026-10-01", "log": []}
    assert m.valid(ok) and m.repair_hint(ok) is None
    assert m.repair_hint({**ok, "name": " "}) == ("no name", "delete_writing_project(project='a1')")
    assert m.repair_hint({**ok, "status": "lost"}) == (
        "an unknown status", "update_writing_project(project='a1', fields={'status': 'active'})")
    assert m.repair_hint({**ok, "target": "big"}) == (
        "a word target that cannot be used", "update_writing_project(project='a1', fields={'target': 50000})")
    assert m.repair_hint({**ok, "deadline": "someday"}) == (
        "an unreadable deadline", "update_writing_project(project='a1', fields={'deadline': ''})")
    for bad in ({"created": "x"}, {"start_words": -3}, {"log": "lots"}):
        assert m.repair_hint({**ok, **bad}) == ("an unreadable start date, start word count or word log",
                                                "delete_writing_project(project='a1') and add it again with "
                                                "add_writing_project")


def test_repair_hint_calls_work(w):
    import storage
    storage.save_writing([{"id": "a1", "name": "Novel", "target": 5000, "start_words": 0, "status": "lost",
                           "created": "2026-10-01", "log": []}])
    assert w("log_words", {"project": "a1", "words": 5}) == \
        "Words not logged: 'Novel' cannot be read; see get_repair_suggestions."
    assert w("update_writing_project", {"project": "a1", "fields": {"target": 6000}}).startswith(
        "Writing project not changed: 'Novel' cannot be read")
    assert w("update_writing_project", {"project": "a1", "fields": {"status": "active"}}) == \
        "Updated Novel: status active."
    assert w.mod.valid(rows()[0])


def test_junk_rows_and_entries_are_skipped(w):
    import storage
    seed(w)
    good = rows()[0]
    good["log"] += ["junk", {"date": "bad", "words": 5}, {"date": "2026-10-13", "words": -4},
                    {"date": "2026-10-13", "words": "7"}, {"date": "2026-10-13", "words": True}, None]
    storage.save_writing([good, "junk", 5, None, {"name": "No target", "status": "active", "created": "2026-10-01"},
                          {"name": "Bad date", "target": 1000, "status": "active", "created": "soon"},
                          {"name": "Bad deadline", "target": 1000, "status": "active", "created": "2026-10-01",
                           "deadline": "13/10"}])
    assert w("get_writing_progress", {}).count("\n") == 0       # only Novel is listed
    assert w("get_writing_progress", {"project": "Novel"}).startswith(f"Novel [id={good['id']}]: 9,700 of 50,000")
    m = w.mod
    assert len(m.nudges(9)) == 1 and len(m.agenda_lines()) == 1 and len(m.week_items(60)) == 1
    assert m.year_lines(2026) == ["Wrote 7,700 words: Novel 7,700"]
    assert len(m.timeline_events("2026-01-01", "2026-12-31")) == 1
    assert len(m.calendar_items(date(2026, 1, 1), date(2026, 12, 31))) == 1
    # logging again cleans the junk entries out of the log
    w("log_words", {"project": "Novel", "words": 100})
    assert rows()[0]["log"][-1] == {"date": "2026-10-13", "words": 800}
    assert all(isinstance(e, dict) for e in rows()[0]["log"])


def test_non_list_store(w):
    import storage
    storage.save_writing({"not": "a list"})
    assert w("get_writing_progress", {}) == "No writing projects yet. Add one with add_writing_project."


JUNK = [None, 0, -1, 1.5, True, "", "  ", "x", [], ["a"], {}, {"a": 1}, float("nan"), float("inf"), 10 ** 12]


def test_run_tool_never_raises(w):
    seed(w)
    tools = {"add_writing_project": ("name", "target", "deadline", "start_words"),
             "log_words": ("project", "words", "total", "date"),
             "get_writing_progress": ("project",),
             "update_writing_project": ("project", "fields"),
             "delete_writing_project": ("project",)}
    for name, keys in tools.items():
        for junk in JUNK:
            for key in keys:
                assert isinstance(w(name, {key: junk}), str)
            assert isinstance(w(name, {k: junk for k in keys}), str)
        assert isinstance(w(name, None), str) and isinstance(w(name, ["x"]), str)
    for junk in JUNK:
        assert isinstance(w("update_writing_project", {"project": "novel", "fields": {"target": junk}}), str)
        assert isinstance(w("update_writing_project", {"project": "novel", "fields": {"deadline": junk}}), str)
        assert isinstance(w("update_writing_project", {"project": "novel", "fields": {"name": junk}}), str)
    assert w("write_poem", {}) == "Unknown writing tool: write_poem"



def test_progress_of_a_finished_project(w):
    w("add_writing_project", {"name": "Short story", "target": 1000, "deadline": "2026-10-20"})
    w("log_words", {"words": 400, "date": "2026-10-12"})
    w("log_words", {"words": 700})
    out = w("get_writing_progress", {"project": "short"})
    assert out.splitlines()[0].endswith("1,100 of 1,000 words (110%), 0 to go. Status: done.")
    assert "Finished on 2026-10-13." in out and "Streak: 2 days in a row." in out
    assert "Deadline" not in out and "Projected" not in out and "Schedule" not in out
    assert out.endswith("  10-12 Mon ########### 400\n  10-13 Tue #################### 700")
