"""Job search pipeline."""

from __future__ import annotations

import re
from datetime import date, datetime
from types import SimpleNamespace

import pytest


@pytest.fixture()
def jobs(planner):
    import jobsearch
    import storage

    def at(month, day, year=2026):
        planner.set_now(datetime(year, month, day, 9, 0))

    return SimpleNamespace(d=lambda name, inp=None: jobsearch.run_tool(name, {} if inp is None else inp),
                           m=jobsearch, at=at, store=storage.load_applications, save=storage.save_applications)


def ident(out):
    return re.search(r"\[id=(\w+)\]", out).group(1)


def seed(j):
    """Acme applied 09-01 -> screening 09-10 -> interview 09-20; Globex applied 09-25 (rejected 10-05);
    Initech applied 10-01; Hooli saved 10-13."""
    d = j.d
    j.at(9, 1)
    acme = ident(d("add_application", {"company": "Acme", "role": "Backend Engineer", "salary": "85k",
                                       "contact": "Dana (recruiter)", "link": "https://acme.example/jobs/1"}))
    j.at(9, 10)
    d("move_application", {"application": "acme", "stage": "phone screen", "note": "30 minutes with Dana"})
    j.at(9, 20)
    d("move_application", {"application": acme, "stage": "interviewing"})
    j.at(9, 25)
    d("add_application", {"company": "Globex", "role": "Data Engineer"})
    j.at(10, 1)
    d("add_application", {"company": "Initech", "role": "Platform Engineer", "notes": "remote friendly"})
    j.at(10, 5)
    d("move_application", {"application": "globex", "stage": "rejected", "note": "position filled"})
    j.at(10, 13)
    d("add_application", {"company": "Hooli", "role": "SRE", "stage": "saved"})
    return acme


# ------------------------------------------------------------------ adding

def test_add_with_default_follow_up(jobs):
    out = jobs.d("add_application", {"company": " Acme  Corp ", "role": "Backend Engineer", "salary": "85,000"})
    assert re.fullmatch(r"Application added: Acme Corp - Backend Engineer \(applied\) \[id=\w{8}\]\. "
                        r"Next: follow up 2026-10-23 \(in 10 days\)\.", out)
    row = jobs.store()[0]
    assert row["created"] == row["updated"] == "2026-10-13"
    assert row["salary"] == 85000.0 and row["follow_up"] == "2026-10-23"
    assert row["history"] == [{"date": "2026-10-13", "stage": "applied", "note": ""}]


def test_add_follow_up_choices(jobs):
    d = jobs.d
    assert "Next: follow up 2026-10-16 (in 3 days)" in d("add_application", {"company": "A", "role": "R",
                                                                              "follow_up": "in 3 days"})
    assert "Next:" not in d("add_application", {"company": "B", "role": "R", "follow_up": "none"})
    assert "Next:" not in d("add_application", {"company": "C", "role": "R", "stage": "saved"})
    assert "Next: interview 2026-10-14 (tomorrow)" in d("add_application", {"company": "D", "role": "R",
                                                                             "stage": "Interview",
                                                                             "follow_up": "tomorrow"})
    assert [r["follow_up"] for r in jobs.store()] == ["2026-10-16", None, None, "2026-10-14"]


def test_same_company_and_role_refused_while_open(jobs):
    d = jobs.d
    first = ident(d("add_application", {"company": "Acme", "role": "Backend Engineer"}))
    assert d("add_application", {"company": "ACME", "role": "backend  engineer"}) == (
        f"Application not added: Acme - Backend Engineer is already in your pipeline (applied) [id={first}].")
    d("move_application", {"application": first, "stage": "declined"})
    assert d("add_application", {"company": "acme", "role": "Backend Engineer"}).startswith("Application added")
    assert len(jobs.store()) == 2


@pytest.mark.parametrize("inp, reason", [
    ({"role": "R"}, "the company cannot be empty."),
    ({"company": "A"}, "the role cannot be empty."),
    ({"company": 5, "role": "R"}, "the company must be text."),
    ({"company": "A", "role": ["R"]}, "the role must be text."),
    ({"company": "A", "role": "R", "stage": "hired"}, "stage must be one of saved, applied, screening, interview, "
                                                      "offer, accepted, rejected, withdrawn."),
    ({"company": "A", "role": "R", "salary": "lots"}, "salary must be a number"),
    ({"company": "A", "role": "R", "salary": -5}, "salary must be a number"),
    ({"company": "A", "role": "R", "salary": "inf"}, "salary must be a number"),
    ({"company": "A", "role": "R", "follow_up": "2026-10-01"}, "the follow-up date 2026-10-01 is in the past."),
    ({"company": "A", "role": "R", "follow_up": "someday"}, "follow_up must be a date"),
    ({"company": "A", "role": "R", "follow_up": 20261020}, "follow_up must be a date"),
    ({"company": "A", "role": "R", "follow_up": {"d": 1}}, "follow_up must be a date"),
    ({"company": "A", "role": "R", "stage": "rejected", "follow_up": "tomorrow"}, "a rejected application has no"),
    ({"company": "A", "role": "R", "notes": "x" * 1001}, "the notes can be at most 1000 characters."),
    ({"company": "A", "role": "R", "contact": None, "notes": None, "link": None, "stage": None, "salary": None,
      "follow_up": None, "company2": 1}, None),
])
def test_add_validation_leaves_store_unchanged(jobs, inp, reason):
    jobs.d("add_application", {"company": "Keep", "role": "Me"})
    before = jobs.store()
    out = jobs.d("add_application", inp)
    if reason is None:
        assert out.startswith("Application added: A - R (applied)")
        return
    assert out.startswith("Application not added: ") and reason in out
    assert jobs.store() == before


def test_run_tool_never_raises_on_junk(jobs):
    jobs.d("add_application", {"company": "Acme", "role": "Dev"})
    junk = [None, 0, 1.5, True, [], ["acme"], {}, {"a": 1}, "", "   "]
    names = ["add_application", "move_application", "log_application_note", "get_applications", "get_application",
             "update_application", "delete_application"]
    for name in names:
        for value in junk:
            inp = {k: value for k in ("company", "role", "stage", "link", "salary", "contact", "notes", "follow_up",
                                      "application", "note", "filter", "fields")}
            assert isinstance(jobs.d(name, inp), str)
        assert isinstance(jobs.m.run_tool(name, None), str)
        assert isinstance(jobs.m.run_tool(name, [1, 2]), str)
    assert jobs.d("no_such_tool") == "Unknown job search tool: no_such_tool"
    assert [r["company"] for r in jobs.store()] == ["Acme"]


# ------------------------------------------------------------------ moving and notes

def test_move_records_history_and_follow_ups(jobs):
    d = jobs.d
    aid = ident(d("add_application", {"company": "Acme", "role": "Dev", "stage": "saved"}))
    assert d("move_application", {"application": "acme", "stage": "applied"}) == (
        "Acme - Dev: saved -> applied. Next: follow up 2026-10-23 (in 10 days).")
    jobs.at(10, 20)
    assert d("move_application", {"application": aid, "stage": "Phone Screen", "follow_up": "2026-10-27"}) == (
        "Acme - Dev: applied -> screening. Next: follow up 2026-10-27 (in 7 days).")
    jobs.at(10, 22)
    assert d("move_application", {"application": aid, "stage": "interview", "note": "with the CTO"}) == (
        "Acme - Dev: screening -> interview.")
    row = jobs.store()[0]
    assert row["follow_up"] is None and row["updated"] == "2026-10-22" and row["stage"] == "interview"
    assert [(h["date"], h["stage"], h["note"]) for h in row["history"]] == [
        ("2026-10-13", "saved", ""), ("2026-10-13", "applied", ""), ("2026-10-20", "screening", ""),
        ("2026-10-22", "interview", "with the CTO")]


def test_move_backwards_and_to_final(jobs):
    d = jobs.d
    aid = ident(d("add_application", {"company": "Acme", "role": "Dev", "stage": "interview",
                                      "follow_up": "tomorrow"}))
    assert d("move_application", {"application": aid, "stage": "screening"}) == (
        "Acme - Dev: interview -> screening (moved back).")
    d("move_application", {"application": aid, "stage": "offer", "follow_up": "friday"})
    assert jobs.store()[0]["follow_up"] == "2026-10-16"
    assert d("move_application", {"application": aid, "stage": "accepted"}) == (
        "Acme - Dev: offer -> accepted. Congratulations!")
    row = jobs.store()[0]
    assert row["follow_up"] is None
    assert [h["stage"] for h in row["history"]] == ["interview", "screening", "offer", "accepted"]


def test_move_refusals_leave_store_unchanged(jobs):
    d = jobs.d
    aid = ident(d("add_application", {"company": "Acme", "role": "Dev"}))
    old = ident(d("add_application", {"company": "Globex", "role": "Dev", "stage": "rejected"}))
    d("add_application", {"company": "Globex", "role": "Dev"})
    before = jobs.store()
    cases = [
        ({"application": aid, "stage": "applied"}, "Acme - Dev is already at applied. Use log_application_note"),
        ({"application": aid, "stage": "hired"}, "stage must be one of"),
        ({"application": aid}, "stage must be one of"),
        ({"application": aid, "stage": "rejected", "follow_up": "tomorrow"}, "a rejected application has no follow-up."),
        ({"application": aid, "stage": "offer", "follow_up": "yesterday"}, "follow_up must be a date"),
        ({"application": aid, "stage": "offer", "note": ["x"]}, "the note must be text."),
        ({"application": "nobody", "stage": "offer"}, "no application matches 'nobody'. Use get_applications"),
        ({"stage": "offer"}, "say which application"),
        ({"application": old, "stage": "applied"}, "Globex - Dev is already in your pipeline (applied)"),
    ]
    for inp, reason in cases:
        out = d("move_application", inp)
        assert out.startswith("Application not moved: ") and reason in out, out
    assert jobs.store() == before


def test_reference_prefers_the_open_application(jobs):
    d = jobs.d
    old = ident(d("add_application", {"company": "Acme", "role": "Dev", "stage": "rejected"}))
    new = ident(d("add_application", {"company": "Acme", "role": "Dev"}))
    d("log_application_note", {"application": "Acme - Dev", "note": "called"})
    d("log_application_note", {"application": "acme", "note": "called again"})
    rows = {r["id"]: r for r in jobs.store()}
    assert len(rows[new]["history"]) == 3 and len(rows[old]["history"]) == 1
    assert d("get_application", {"application": old}).startswith(f"Acme - Dev [id={old}]\nStage: rejected")


def test_ambiguous_reference(jobs):
    d = jobs.d
    d("add_application", {"company": "Acme", "role": "Backend Dev"})
    d("add_application", {"company": "Acme", "role": "Frontend Dev"})
    out = d("get_application", {"application": "acme"})
    assert out == ("Cannot show the application: 'acme' matches 2 applications (Acme - Backend Dev; "
                   "Acme - Frontend Dev). Use the full company and role or the id.")
    assert d("get_application", {"application": "frontend"}).startswith("Acme - Frontend Dev [id=")


def test_log_note(jobs):
    d = jobs.d
    d("add_application", {"company": "Acme", "role": "Dev", "stage": "interview"})
    jobs.at(10, 15)
    assert d("log_application_note", {"application": "acme", "note": "Sent thank-you email."}) == (
        "Noted for Acme - Dev: Sent thank-you email.")
    assert d("log_application_note", {"application": "acme", "note": "ping", "follow_up": "2026-10-22"}) == (
        "Noted for Acme - Dev: ping. Next: interview 2026-10-22 (in 7 days).")
    row = jobs.store()[0]
    assert row["stage"] == "interview" and row["updated"] == "2026-10-15" and row["follow_up"] == "2026-10-22"
    assert row["history"][-2:] == [{"date": "2026-10-15", "stage": "interview", "note": "Sent thank-you email."},
                                   {"date": "2026-10-15", "stage": "interview", "note": "ping"}]
    before = jobs.store()
    for inp, reason in [({"application": "acme"}, "the note cannot be empty."),
                        ({"application": "acme", "note": 7}, "the note must be text."),
                        ({"application": "acme", "note": "x", "follow_up": "2020-01-01"}, "is in the past"),
                        ({"application": "zzz", "note": "x"}, "no application matches 'zzz'")]:
        out = d("log_application_note", inp)
        assert out.startswith("Note not logged: ") and reason in out
    d("move_application", {"application": "acme", "stage": "withdrawn"})
    before = jobs.store()
    assert d("log_application_note", {"application": "acme", "note": "x", "follow_up": "tomorrow"}) == (
        "Note not logged: Acme - Dev is withdrawn; it has no follow-up.")
    assert jobs.store() == before
    assert d("log_application_note", {"application": "acme", "note": "they wrote back"}).startswith("Noted")


# ------------------------------------------------------------------ views

def test_pipeline_view(jobs):
    acme = seed(jobs)
    jobs.at(10, 13)
    out = jobs.d("get_applications").split("\n")
    rows = {r["company"]: r["id"] for r in jobs.store()}
    assert out == [
        "Job search: 3 active applications",
        "Saved (1):",
        f"- Hooli - SRE (since today) [id={rows['Hooli']}]",
        "Applied (1):",
        f"- Initech - Platform Engineer (since 2026-10-01, 12 days) [id={rows['Initech']}]; "
        "follow up overdue since 2026-10-11 (2 days ago)",
        "Interview (1):",
        f"- Acme - Backend Engineer (since 2026-09-20, 23 days) [id={acme}]; no news for 23 days",
        "Totals: 3 applied; response rate 33% (1 of 3); interview rate 33% (1 of 3); 0 offers.",
    ]


def test_pipeline_filters(jobs):
    seed(jobs)
    d = jobs.d
    closed = d("get_applications", {"filter": "closed"}).split("\n")
    assert closed[:3] == ["Job search: 1 closed application", "Rejected (1):",
                          closed[2]]
    assert closed[2].startswith("- Globex - Data Engineer (since 2026-10-05, 8 days) [id=")
    assert "no news" not in closed[2] and "follow up" not in closed[2]
    every = d("get_applications", {"filter": " ALL "})
    assert every.startswith("Job search: 4 applications\nSaved (1):")
    assert every.index("Interview (1):") < every.index("Rejected (1):")
    out = d("get_applications", {"filter": "open"})
    assert out == "Cannot show applications: filter must be one of active, all, closed."
    assert d("get_applications", {"filter": 3}).startswith("Cannot show applications")


def test_pipeline_empty_states(jobs):
    d = jobs.d
    assert d("get_applications") == "No applications yet. Add one with add_application."
    d("add_application", {"company": "Acme", "role": "Dev", "stage": "saved"})
    assert d("get_applications", {"filter": "closed"}) == (
        "No closed applications. Use filter=all to see every one.\nTotals: nothing applied for yet.")


def test_stale_boundary(jobs):
    d = jobs.d
    d("add_application", {"company": "Acme", "role": "Dev", "follow_up": "none"})
    jobs.at(10, 26)
    assert "no news" not in d("get_applications")
    jobs.at(10, 27)
    assert d("get_applications").split("\n")[2].endswith("; no news for 14 days")
    d("log_application_note", {"application": "acme", "note": "emailed Dana"})
    assert "no news" not in d("get_applications")


def test_detail(jobs):
    acme = seed(jobs)
    d = jobs.d
    d("log_application_note", {"application": "acme", "note": "sent thank-you email", "follow_up": "in 2 days"})
    assert d("get_application", {"application": acme}).split("\n") == [
        f"Acme - Backend Engineer [id={acme}]",
        "Stage: interview (since 2026-09-20, 23 days)",
        "Next: interview 2026-10-15 (in 2 days)",
        "Link: https://acme.example/jobs/1",
        "Salary: 85,000.00",
        "Contact: Dana (recruiter)",
        "Added 2026-09-01, last update 2026-10-13.",
        "History:",
        "- 2026-09-01 applied",
        "- 2026-09-10 screening: 30 minutes with Dana",
        "- 2026-09-20 interview",
        "- 2026-10-13 note: sent thank-you email",
    ]
    assert d("get_application", {}) == ("Cannot show the application: say which application (its id or some "
                                         "words from its company and role).")


def test_totals_count_rejections_as_applied(jobs):
    d = jobs.d
    d("add_application", {"company": "A", "role": "R", "stage": "rejected"})
    d("add_application", {"company": "B", "role": "R", "stage": "withdrawn"})
    d("add_application", {"company": "C", "role": "R", "stage": "offer"})
    d("add_application", {"company": "D", "role": "R", "stage": "saved"})
    assert d("get_applications").split("\n")[-1] == (
        "Totals: 2 applied; response rate 50% (1 of 2); interview rate 50% (1 of 2); 1 offer.")


# ------------------------------------------------------------------ update and delete

def test_update(jobs):
    d = jobs.d
    aid = ident(d("add_application", {"company": "Acme", "role": "Dev", "salary": 50000, "notes": "n"}))
    jobs.at(10, 20)
    assert d("update_application", {"application": aid, "fields": {"role": "Senior Dev", "salary": "60k",
                                                                    "notes": "", "follow_up": "2026-10-30"}}) == (
        f"Updated Acme - Senior Dev [id={aid}]: role, salary, notes, follow_up.")
    row = jobs.store()[0]
    assert (row["role"], row["salary"], row["notes"], row["follow_up"]) == ("Senior Dev", 60000.0, "", "2026-10-30")
    assert row["updated"] == "2026-10-13"   # an edit is not news
    d("update_application", {"application": aid, "fields": {"follow_up": "", "salary": None}})
    assert jobs.store()[0]["follow_up"] is None and jobs.store()[0]["salary"] is None


def test_update_refusals_leave_store_unchanged(jobs):
    d = jobs.d
    aid = ident(d("add_application", {"company": "Acme", "role": "Dev"}))
    d("add_application", {"company": "Globex", "role": "Ops"})
    done = ident(d("add_application", {"company": "Initech", "role": "QA", "stage": "accepted"}))
    before = jobs.store()
    cases = [
        ({"application": aid, "fields": {"stage": "offer"}}, "cannot change stage. You can change company, role"),
        ({"application": aid, "fields": {}}, "nothing to change"),
        ({"application": aid, "fields": "role=x"}, "nothing to change"),
        ({"application": aid, "fields": {"company": ""}}, "the company cannot be empty."),
        ({"application": aid, "fields": {"company": "globex", "role": "OPS"}},
         "Globex - Ops is already in your pipeline (applied)"),
        ({"application": aid, "fields": {"role": "Dev2", "salary": "x"}}, "salary must be a number"),
        ({"application": aid, "fields": {"follow_up": "last week"}}, "follow_up must be a date"),
        ({"application": done, "fields": {"follow_up": "tomorrow"}}, "Initech - QA is accepted; it has no follow-up."),
        ({"application": aid, "fields": {1: "x", "y": 2}}, "cannot change 1, y."),
    ]
    for inp, reason in cases:
        out = d("update_application", inp)
        assert out.startswith("Application not updated: ") and reason in out, out
    assert jobs.store() == before


def test_delete(jobs):
    d = jobs.d
    aid = ident(d("add_application", {"company": "Acme", "role": "Dev"}))
    d("add_application", {"company": "Globex", "role": "Ops"})
    assert d("delete_application", {"application": "zzz"}) == (
        "Application not deleted: no application matches 'zzz'. Use get_applications to see them.")
    assert d("delete_application", {"application": aid}) == "Deleted Acme - Dev."
    assert [r["company"] for r in jobs.store()] == ["Globex"]


# ------------------------------------------------------------------ junk rows and repair

def test_junk_rows_are_skipped(jobs):
    jobs.save(["junk", 5, None, {"id": "nocomp", "role": "R", "stage": "applied", "created": "2026-10-01",
                                 "updated": "2026-10-01"},
               {"id": "badstage", "company": "X", "role": "R", "stage": "hired", "created": "2026-10-01",
                "updated": "2026-10-01"},
               {"id": "baddate", "company": "Y", "role": "R", "stage": "applied", "created": "2026-10-01",
                "updated": "2026-10-01", "follow_up": "soon"},
               {"id": "badhist", "company": "Z", "role": "R", "stage": "applied", "created": "2026-10-01",
                "updated": "2026-10-01", "follow_up": "2026-10-13",
                "history": ["x", {"date": "bad", "stage": "applied"}, {"date": "2026-10-01", "stage": "nope"}]}])
    d, m = jobs.d, jobs.m
    out = d("get_applications")
    assert out.split("\n")[:3] == ["Job search: 1 active application", "Applied (1):",
                                   "- Z - R (since 2026-10-01, 12 days) [id=badhist]; follow up 2026-10-13 (today)"]
    assert m.nudges() == ["Follow up with Z about R."]
    assert d("get_application", {"application": "baddate"}) == (
        "Cannot show the application: 'Y - R' cannot be read; see get_repair_suggestions.")
    assert d("move_application", {"application": "badstage", "stage": "offer"}).startswith("Application not moved")
    assert m.year_lines(2026) == ["Job search: 1 application sent, 0 interviews reached, 0 offers."]
    assert m.timeline_events("2026-01-01", "2026-12-31") == []
    d("log_application_note", {"application": "badhist", "note": "hi"})
    assert [h["stage"] for h in jobs.store()[-1]["history"]] == ["applied"]


def test_repair_hint(jobs):
    m = jobs.m
    good = {"id": "g", "company": "A", "role": "R", "stage": "applied", "created": "2026-10-01",
            "updated": "2026-10-01", "follow_up": None, "history": []}
    assert m.valid(good) and m.repair_hint(good) is None
    assert m.repair_hint(dict(good, follow_up="soon")) == (
        "an unreadable follow-up date", "update_application(application='g', fields={'follow_up': ''})")
    assert m.repair_hint(dict(good, salary="lots")) == (
        "an unusable salary", "update_application(application='g', fields={'salary': ''})")
    assert m.repair_hint(dict(good, stage="hired")) == (
        "no company or role, an unknown stage or an unreadable date",
        "delete_application(application='g') and add it again with add_application")
    for bad in (dict(good, company=""), dict(good, created="x"), dict(good, history="x"), dict(good, salary=True)):
        assert not m.valid(bad)
    jobs.save([dict(good, follow_up="soon")])
    assert jobs.d("update_application", {"application": "g", "fields": {"follow_up": ""}}).startswith("Updated")
    assert m.valid(jobs.store()[0])


# ------------------------------------------------------------------ hooks

def test_nudges_and_agenda(jobs):
    d, m = jobs.d, jobs.m
    assert m.nudges() == [] and m.agenda_lines() == []
    jobs.at(10, 1)
    d("add_application", {"company": "Initech", "role": "QA"})          # follow up 10-11
    jobs.at(10, 13)
    d("add_application", {"company": "Acme", "role": "Dev", "stage": "interview", "follow_up": "today"})
    d("add_application", {"company": "Globex", "role": "Ops", "follow_up": "today"})
    d("add_application", {"company": "Hooli", "role": "SRE", "follow_up": "tomorrow"})
    assert m.nudges() == ["Follow up with Initech about QA (overdue since 2026-10-11)."]
    assert m.nudges(5) == ["Follow up with Initech about QA (overdue since 2026-10-11).",
                           "Interview at Acme (Dev) today.", "Follow up with Globex about Ops."]
    assert m.agenda_lines() == ["Follow up with Initech about QA (overdue since 2026-10-11)",
                                "Interview at Acme (Dev) today", "Follow up with Globex about Ops"]
    jobs.at(10, 14)
    assert "Follow up with Acme about Dev (overdue since 2026-10-13)" in m.agenda_lines()
    d("move_application", {"application": "initech", "stage": "rejected"})
    assert not any("Initech" in line for line in m.agenda_lines())


def test_agenda_is_capped_at_five(jobs):
    for i in range(7):
        jobs.d("add_application", {"company": f"C{i}", "role": "R", "follow_up": "today"})
    assert len(jobs.m.agenda_lines()) == 5


def test_week_items(jobs):
    d, m = jobs.d, jobs.m
    jobs.at(10, 1)
    d("add_application", {"company": "Initech", "role": "QA"})                          # 10-11, overdue
    jobs.at(10, 13)
    d("add_application", {"company": "Acme", "role": "Dev", "stage": "interview", "follow_up": "2026-10-15"})
    d("add_application", {"company": "Globex", "role": "Ops", "follow_up": "2026-10-20"})
    d("add_application", {"company": "Hooli", "role": "SRE", "follow_up": "2026-10-21"})
    d("add_application", {"company": "Done", "role": "X", "stage": "offer", "follow_up": "2026-10-14"})
    d("move_application", {"application": "done", "stage": "accepted"})
    assert m.week_items(7) == [("2026-10-13", "Follow up with Initech about QA"),
                               ("2026-10-15", "Interview at Acme (Dev)"),
                               ("2026-10-20", "Follow up with Globex about Ops")]
    assert m.week_items(0) == [("2026-10-13", "Follow up with Initech about QA")]


def test_calendar_items(jobs):
    d, m = jobs.d, jobs.m
    a = ident(d("add_application", {"company": "Acme", "role": "Dev", "stage": "interview",
                                    "follow_up": "2026-10-15"}))
    g = ident(d("add_application", {"company": "Globex", "role": "Ops"}))
    d("add_application", {"company": "Hooli", "role": "SRE", "follow_up": "2026-12-01"})
    assert m.calendar_items(date(2026, 10, 1), date(2026, 10, 31)) == [
        (f"job-{a}-2026-10-15", date(2026, 10, 15), "Interview at Acme (Dev)", "job search"),
        (f"job-{g}-2026-10-23", date(2026, 10, 23), "Follow up with Globex about Ops", "job search")]
    assert m.calendar_items(date(2026, 10, 16), date(2026, 10, 22)) == []


def test_year_lines(jobs):
    seed(jobs)
    m = jobs.m
    assert m.year_lines(2026) == ["Job search: 3 applications sent, 1 interview reached, 0 offers."]
    assert m.year_lines(2025) == []
    jobs.at(12, 30)
    jobs.d("move_application", {"application": "acme", "stage": "offer"})
    jobs.at(1, 4, 2027)
    jobs.d("move_application", {"application": "acme", "stage": "accepted"})
    assert m.year_lines(2026) == ["Job search: 3 applications sent, 1 interview reached, 1 offer."]
    assert m.year_lines(2027) == []


def test_timeline_events(jobs):
    seed(jobs)
    jobs.at(10, 20)
    jobs.d("move_application", {"application": "acme", "stage": "offer"})
    jobs.d("log_application_note", {"application": "acme", "note": "negotiating"})
    jobs.at(10, 22)
    jobs.d("move_application", {"application": "acme", "stage": "accepted"})
    assert jobs.m.timeline_events("2026-09-15", "2026-10-31") == [
        ("2026-09-20", "jobs", "Interview at Acme (Backend Engineer)"),
        ("2026-09-25", "jobs", "Applied to Globex (Data Engineer)"),
        ("2026-10-01", "jobs", "Applied to Initech (Platform Engineer)"),
        ("2026-10-20", "jobs", "Offer from Acme (Backend Engineer)"),
        ("2026-10-22", "jobs", "Started at Acme (Backend Engineer)"),
    ]
    assert jobs.m.timeline_events("2027-01-01", "2027-12-31") == []


def test_search_text_and_label(jobs):
    seed(jobs)
    m = jobs.m
    by = {r["company"]: r for r in jobs.store()}
    assert m.search_text(by["Acme"]) == "Acme Backend Engineer Dana (recruiter)"
    assert m.search_text(by["Initech"]) == "Initech Platform Engineer remote friendly"
    assert m.search_text({"company": 5, "notes": None}) == ""
    assert m.search_label(by["Globex"]) == "Globex - Data Engineer (rejected)"


def test_empty_store_hooks(jobs):
    m = jobs.m
    assert m.nudges() == [] and m.agenda_lines() == [] and m.week_items(7) == []
    assert m.calendar_items(date(2026, 1, 1), date(2026, 12, 31)) == []
    assert m.year_lines(2026) == [] and m.timeline_events("2026-01-01", "2026-12-31") == []
    jobs.save({"not": "a list"})
    assert jobs.d("get_applications") == "No applications yet. Add one with add_application."
