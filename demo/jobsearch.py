"""
Hermes Life OS - Job Search Pipeline
======================================
Keeps track of the jobs you are going for: where each application stands
(saved, applied, screening, interview, offer, accepted, rejected, withdrawn),
when to follow up and what happened along the way. `get_applications` shows the
pipeline by stage with how long each one has been waiting, flags the ones with
no news for two weeks and works out your response and interview rates.

A new application in stage applied gets a follow-up 10 days later unless you
give another date (or "none"). In stage interview the follow-up date is the
interview itself until it has passed; after that it is a reminder to follow up.
Follow-ups that are due show in the agenda, the week ahead, a nudge and the
calendar export; stage changes show in the timeline and the year review.

Stored in applications.json as {"id", "company", "role", "stage", "link",
"salary", "contact", "notes", "created", "updated", "follow_up", "history"}
dicts; a history entry is {"date", "stage", "note"} (a note keeps the stage it
was written in). Salary is a plain number. No network call is made by this
module.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

STAGES = ("saved", "applied", "screening", "interview", "offer", "accepted", "rejected", "withdrawn")
FINAL = ("accepted", "rejected", "withdrawn")
_ALIASES = {"phone screen": "screening", "phone-screen": "screening", "interviewing": "interview",
            "declined": "withdrawn"}
# how far an application got: a rejection means you had applied, a withdrawal says nothing
_LEVEL = {"saved": 0, "applied": 1, "screening": 2, "interview": 3, "offer": 4, "accepted": 5, "rejected": 1,
          "withdrawn": 0}
_TIMELINE = {"applied": "Applied to", "interview": "Interview at", "offer": "Offer from", "accepted": "Started at"}
FILTERS = ("active", "all", "closed")
KIND = "jobs"
LABEL = "company and role"
FIELDS = ("company", "role", "link", "salary", "contact", "notes", "follow_up")
MAX_ROWS = 2000
MAX_HISTORY = 300
MAX_COMPANY = 80
MAX_ROLE = 80
MAX_LINK = 300
MAX_CONTACT = 80
MAX_NOTES = 1000
MAX_NOTE = 300
MAX_SALARY = 1_000_000_000
FOLLOW_UP_DAYS = 10
STALE_DAYS = 14
_NO_DATE = ("none", "no", "never")


def _storage():
    import storage
    return storage


def _load() -> List[Any]:
    return kit.load_rows(lambda: _storage().load_applications(), lambda r: _storage().save_applications(r))


def _save(rows: List[Any]) -> None:
    _storage().save_applications(rows)


def _day_ok(value: Any) -> bool:
    try:
        clock.parse_day(value)
    except ValueError:
        return False
    return True


def _text_ok(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def valid(row: Any) -> bool:
    if not isinstance(row, dict) or not _text_ok(row.get("company")) or not _text_ok(row.get("role")):
        return False
    if row.get("stage") not in STAGES or not _day_ok(row.get("created")) or not _day_ok(row.get("updated")):
        return False
    if row.get("follow_up") not in (None, "") and not _day_ok(row.get("follow_up")):
        return False
    if row.get("salary") is not None and not _number(row.get("salary")):
        return False
    return row.get("history") is None or isinstance(row.get("history"), list)


def repair_hint(row: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    if valid(row):
        return None
    rid = row.get("id") if isinstance(row, dict) else None
    probe = dict(row, follow_up=None) if isinstance(row, dict) else {}
    if valid(probe):
        return ("an unreadable follow-up date", f"update_application(application={rid!r}, fields={{'follow_up': ''}})")
    probe["salary"] = None
    if valid(probe):
        return ("an unusable salary", f"update_application(application={rid!r}, fields={{'salary': ''}})")
    return ("no company or role, an unknown stage or an unreadable date",
            f"delete_application(application={rid!r}) and add it again with add_application")


def _label(row: Dict[str, Any]) -> str:
    return f"{row.get('company', '?')} - {row.get('role', '?')}"


def _key(company: str, role: str) -> Tuple[str, str]:
    return (" ".join(company.lower().split()), " ".join(role.lower().split()))


def rows() -> List[Dict[str, Any]]:
    return [r for r in kit.only_dicts(_load()) if valid(r)]


def _resolve(stored: List[Any], ref: Any) -> Dict[str, Any]:
    """By id or words from "Company - Role"; an open application wins over a closed one with the same name."""
    pool = kit.only_dicts(stored)
    active = [r for r in pool if r.get("stage") not in FINAL]
    ordered = active + [r for r in pool if r.get("stage") in FINAL]

    def shadow(items):
        return [{"id": r.get("id"), LABEL: _label(r), "_row": r} for r in items]

    try:
        return kit.resolve(shadow(ordered), ref, "application", LABEL, "get_applications")["_row"]
    except ValueError as e:
        try:
            return kit.resolve(shadow(active), ref, "application", LABEL, "get_applications")["_row"]
        except ValueError:
            raise e from None


def _readable(row: Dict[str, Any]) -> Dict[str, Any]:
    if not valid(row):
        raise ValueError(f"'{_label(row)}' cannot be read; see get_repair_suggestions.")
    return row


# ------------------------------------------------------------------ parsing

def parse_stage(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"stage must be one of {', '.join(STAGES)}.")
    key = " ".join(value.strip().lower().split())
    key = _ALIASES.get(key, key)
    if key not in STAGES:
        raise ValueError(f"stage must be one of {', '.join(STAGES)}.")
    return key


def parse_follow_up(value: Any) -> Tuple[bool, Optional[str]]:
    """(given, date). Not given for None or blank; ("none", "no") is given as no date. A date must not
    be in the past."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return False, None
    if isinstance(value, str) and value.strip().lower() in _NO_DATE:
        return True, None
    import tasks
    try:
        day = tasks.parse_due(value) if isinstance(value, str) else None
    except ValueError:
        day = None
    if day is None:
        raise ValueError("follow_up must be a date: YYYY-MM-DD, today, tomorrow, in 3 days, a weekday or none.")
    if day < clock.today_str():
        raise ValueError(f"the follow-up date {day} is in the past.")
    return True, day


def parse_salary(value: Any) -> Optional[float]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str):
        text = value.strip().lower().replace(",", "").replace(" ", "")
        factor = 1000 if text.endswith("k") else 1
        try:
            value = float(text[:-1] if factor > 1 else text) * factor
        except ValueError:
            raise ValueError("salary must be a number, for example 85000 or 85k.") from None
    if not _number(value) or not 0 <= value <= MAX_SALARY:
        raise ValueError("salary must be a number, for example 85000 or 85k.")
    return round(float(value), 2)


# ------------------------------------------------------------------ reading

def history(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for h in row.get("history") if isinstance(row.get("history"), list) else []:
        if isinstance(h, dict) and h.get("stage") in STAGES and _day_ok(h.get("date")):
            out.append(h)
    return out


def changes(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """History entries where the stage changed (the first entry counts as one)."""
    out, prev = [], None
    for h in history(row):
        if h["stage"] != prev:
            out.append(h)
        prev = h["stage"]
    return out


def since(row: Dict[str, Any]) -> str:
    """The day the application reached its current stage."""
    moves = changes(row)
    if moves and moves[-1]["stage"] == row["stage"]:
        return clock.parse_day(moves[-1]["date"]).isoformat()
    return clock.parse_day(row["created"]).isoformat()


def level(row: Dict[str, Any]) -> int:
    return max([_LEVEL[h["stage"]] for h in history(row)] + [_LEVEL[row["stage"]]])


def _reached(row: Dict[str, Any], lvl: int) -> Optional[str]:
    """The first day the application got to `lvl` (None if it never did)."""
    for h in history(row):
        if _LEVEL[h["stage"]] >= lvl:
            return clock.parse_day(h["date"]).isoformat()
    # no readable history entry got there: the current stage does, from the day it was added
    return clock.parse_day(row["created"]).isoformat() if _LEVEL[row["stage"]] >= lvl else None


def follow_up(row: Dict[str, Any]) -> Optional[str]:
    if row.get("stage") in FINAL or row.get("follow_up") in (None, ""):
        return None
    return clock.parse_day(row["follow_up"]).isoformat()


def _days(day: str) -> int:
    return (clock.parse_day(day) - clock.today()).days


def _what(row: Dict[str, Any], day: str) -> str:
    """An interview-stage date not yet passed is the interview; any other date is a follow-up."""
    if row["stage"] == "interview" and day >= clock.today_str():
        return f"Interview at {row['company']} ({row['role']})"
    return f"Follow up with {row['company']} about {row['role']}"


def stale_days(row: Dict[str, Any]) -> Optional[int]:
    if row["stage"] in FINAL:
        return None
    n = (clock.today() - clock.parse_day(row["updated"])).days
    return n if n >= STALE_DAYS else None


def totals(items: List[Dict[str, Any]]) -> str:
    levels = [level(r) for r in items]
    applied = sum(1 for v in levels if v >= 1)
    if not applied:
        return "Totals: nothing applied for yet."
    replied = sum(1 for v in levels if v >= 2)
    talks = sum(1 for v in levels if v >= 3)
    offers = sum(1 for v in levels if v >= 4)
    return (f"Totals: {applied} applied; response rate {replied / applied * 100:.0f}% ({replied} of {applied}); "
            f"interview rate {talks / applied * 100:.0f}% ({talks} of {applied}); {kit.plural(offers, 'offer')}.")


# ------------------------------------------------------------------ operations

def _duplicate(stored: List[Any], company: str, role: str, skip: Any = None) -> None:
    key = _key(company, role)
    for r in kit.only_dicts(stored):
        if r is skip or r.get("stage") in FINAL or not _text_ok(r.get("company")) or not _text_ok(r.get("role")):
            continue
        if _key(r["company"], r["role"]) == key:
            raise ValueError(f"{_label(r)} is already in your pipeline ({r.get('stage')}) [id={r.get('id')}].")


def add_application(company: Any, role: Any, stage: Any = None, link: Any = None, salary: Any = None,
                    contact: Any = None, notes: Any = None, follow_up: Any = None) -> Dict[str, Any]:
    name = kit.clean_text(company, "company", MAX_COMPANY)
    job = kit.clean_text(role, "role", MAX_ROLE)
    st = "applied" if stage is None or (isinstance(stage, str) and not stage.strip()) else parse_stage(stage)
    url = kit.clean_text(link, "link", MAX_LINK, required=False)
    pay = parse_salary(salary)
    who = kit.clean_text(contact, "contact", MAX_CONTACT, required=False)
    text = kit.clean_text(notes, "notes", MAX_NOTES, required=False)
    given, day = parse_follow_up(follow_up)
    if st in FINAL and day:
        raise ValueError(f"a {st} application has no follow-up.")
    if not given and st == "applied":
        day = (clock.today() + timedelta(days=FOLLOW_UP_DAYS)).isoformat()
    stored = _load()
    if len(stored) >= MAX_ROWS:
        raise ValueError(f"you already track {MAX_ROWS} applications.")
    _duplicate(stored, name, job)
    today = clock.today_str()
    row = {"id": kit.new_id(), "company": name, "role": job, "stage": st, "link": url, "salary": pay,
           "contact": who, "notes": text, "created": today, "updated": today, "follow_up": day,
           "history": [{"date": today, "stage": st, "note": ""}]}
    stored.append(row)
    _save(stored)
    return row


def _history_room(row: Dict[str, Any]) -> None:
    if len(history(row)) >= MAX_HISTORY:
        raise ValueError(f"{_label(row)} already has {MAX_HISTORY} history entries.")


def move_application(ref: Any, stage: Any, note: Any = None, follow_up: Any = None) -> Dict[str, Any]:
    st = parse_stage(stage)
    text = kit.clean_text(note, "note", MAX_NOTE, required=False)
    given, day = parse_follow_up(follow_up)
    if st in FINAL and day:
        raise ValueError(f"a {st} application has no follow-up.")
    stored = _load()
    row = _readable(_resolve(stored, ref))
    old = row["stage"]
    if st == old:
        raise ValueError(f"{_label(row)} is already at {st}. Use log_application_note to add a note.")
    if old in FINAL and st not in FINAL:
        _duplicate(stored, row["company"], row["role"], skip=row)
    _history_room(row)
    if not given:
        day = (clock.today() + timedelta(days=FOLLOW_UP_DAYS)).isoformat() if st == "applied" else None
    today = clock.today_str()
    row["history"] = history(row) + [{"date": today, "stage": st, "note": text}]
    row["stage"], row["updated"], row["follow_up"] = st, today, day
    _save(stored)
    return {"row": row, "from": old, "back": STAGES.index(st) < STAGES.index(old)}


def log_application_note(ref: Any, note: Any, follow_up: Any = None) -> Dict[str, Any]:
    text = kit.clean_text(note, "note", MAX_NOTE)
    given, day = parse_follow_up(follow_up)
    stored = _load()
    row = _readable(_resolve(stored, ref))
    if given and day and row["stage"] in FINAL:
        raise ValueError(f"{_label(row)} is {row['stage']}; it has no follow-up.")
    _history_room(row)
    today = clock.today_str()
    row["history"] = history(row) + [{"date": today, "stage": row["stage"], "note": text}]
    row["updated"] = today
    if given:
        row["follow_up"] = day
    _save(stored)
    return row


def update_application(ref: Any, fields: Any) -> Dict[str, Any]:
    """Works on a row that cannot be read too, so a bad follow-up date or salary can be fixed."""
    if isinstance(fields, dict) and any(not isinstance(k, str) for k in fields):
        fields = {str(k): v for k, v in fields.items()}
    kit.check_fields(fields, FIELDS)
    stored = _load()
    row = _resolve(stored, ref)
    new: Dict[str, Any] = {}
    if "company" in fields:
        new["company"] = kit.clean_text(fields["company"], "company", MAX_COMPANY)
    if "role" in fields:
        new["role"] = kit.clean_text(fields["role"], "role", MAX_ROLE)
    if "link" in fields:
        new["link"] = kit.clean_text(fields["link"], "link", MAX_LINK, required=False)
    if "contact" in fields:
        new["contact"] = kit.clean_text(fields["contact"], "contact", MAX_CONTACT, required=False)
    if "notes" in fields:
        new["notes"] = kit.clean_text(fields["notes"], "notes", MAX_NOTES, required=False)
    if "salary" in fields:
        new["salary"] = parse_salary(fields["salary"])
    if "follow_up" in fields:
        new["follow_up"] = parse_follow_up(fields["follow_up"])[1]
        if new["follow_up"] and row.get("stage") in FINAL:
            raise ValueError(f"{_label(row)} is {row.get('stage')}; it has no follow-up.")
    if ("company" in new or "role" in new) and row.get("stage") not in FINAL:
        company = new.get("company", row.get("company"))
        role = new.get("role", row.get("role"))
        if _text_ok(company) and _text_ok(role):
            _duplicate(stored, company, role, skip=row)
    row.update(new)
    _save(stored)
    return row


def delete_application(ref: Any) -> Dict[str, Any]:
    stored = _load()
    row = _resolve(stored, ref)
    _save([r for r in stored if r is not row])
    return row


# ------------------------------------------------------------------ other modules

def _due_now() -> List[Tuple[str, Dict[str, Any]]]:
    today = clock.today_str()
    out = [(follow_up(r), r) for r in rows() if follow_up(r) and follow_up(r) <= today]
    return sorted(out, key=lambda x: (x[0], x[1]["company"].lower()))


def _due_line(day: str, row: Dict[str, Any]) -> str:
    if day < clock.today_str():
        return f"{_what(row, day)} (overdue since {day})"
    return _what(row, day) + (" today" if row["stage"] == "interview" else "")


def nudges(max_items: int = 1) -> List[str]:
    return [_due_line(day, r) + "." for day, r in _due_now()][:max_items]


def agenda_lines() -> List[str]:
    return [_due_line(day, r) for day, r in _due_now()][:5]


def week_items(days: int) -> List[Tuple[str, str]]:
    today = clock.today_str()
    last = (clock.today() + timedelta(days=days)).isoformat()
    out = [(max(follow_up(r), today), _what(r, follow_up(r))) for r in rows()
           if follow_up(r) and follow_up(r) <= last]
    return sorted(out)


def calendar_items(lo: date, hi: date) -> List[Tuple[str, date, str, str]]:
    out = []
    for r in rows():
        day = follow_up(r)
        if day and lo <= clock.parse_day(day) <= hi:
            out.append((f"job-{r['id']}-{day}", clock.parse_day(day), _what(r, day), "job search"))
    return sorted(out, key=lambda x: (x[1], x[0]))


def year_lines(year: int) -> List[str]:
    first, last = f"{year}-01-01", f"{year}-12-31"
    counts = []
    for lvl in (1, 3, 4):
        counts.append(sum(1 for r in rows() if first <= (_reached(r, lvl) or "") <= last))
    if not any(counts):
        return []
    sent, talks, offers = counts
    return [f"Job search: {kit.plural(sent, 'application')} sent, {kit.plural(talks, 'interview')} reached, "
            f"{kit.plural(offers, 'offer')}."]


def timeline_events(first: str, last: str) -> List[Tuple[str, str, str]]:
    out = []
    for r in rows():
        for h in changes(r):
            day = clock.parse_day(h["date"]).isoformat()
            if h["stage"] in _TIMELINE and first <= day <= last:
                out.append((day, KIND, f"{_TIMELINE[h['stage']]} {r['company']} ({r['role']})"))
    return sorted(out)


def search_text(row: Dict[str, Any]) -> str:
    return " ".join(str(row.get(k)) for k in ("company", "role", "contact", "notes")
                    if isinstance(row.get(k), str) and row.get(k))


def search_label(row: Dict[str, Any]) -> str:
    return f"{_label(row)} ({row.get('stage', '?')})"


# ------------------------------------------------------------------ formatting

def _date_text(row: Dict[str, Any], day: str) -> str:
    n = _days(day)
    word = "interview" if row["stage"] == "interview" and n >= 0 else "follow up"
    if n < 0:
        return f"{word} overdue since {day} ({kit.when_text(n)})"
    return f"{word} {day} ({kit.when_text(n)})"


def _since_text(row: Dict[str, Any]) -> str:
    start = since(row)
    n = (clock.today() - clock.parse_day(start)).days
    return "since today" if n <= 0 else f"since {start}, {kit.plural(n, 'day')}"


def format_line(row: Dict[str, Any]) -> str:
    line = f"- {_label(row)} ({_since_text(row)}) [id={row['id']}]"
    if follow_up(row):
        line += f"; {_date_text(row, follow_up(row))}"
    stale = stale_days(row)
    if stale:
        line += f"; no news for {stale} days"
    return line


def format_pipeline(which: Any = None) -> str:
    key = "active" if which is None or (isinstance(which, str) and not which.strip()) else which
    if not isinstance(key, str) or key.strip().lower() not in FILTERS:
        raise ValueError(f"filter must be one of {', '.join(FILTERS)}.")
    key = key.strip().lower()
    every = rows()
    if not every:
        return "No applications yet. Add one with add_application."
    shown = [r for r in every if key == "all" or (r["stage"] in FINAL) == (key == "closed")]
    if not shown:
        return f"No {key} applications. Use filter=all to see every one.\n{totals(every)}"
    word = "" if key == "all" else f"{key} "
    lines = [f"Job search: {kit.plural(len(shown), word + 'application')}"]
    for st in STAGES:
        group = sorted((r for r in shown if r["stage"] == st), key=lambda r: (since(r), r["company"].lower()))
        if group:
            lines.append(f"{st.capitalize()} ({len(group)}):")
            lines += [format_line(r) for r in group]
    lines.append(totals(every))
    return "\n".join(lines)


def format_detail(row: Dict[str, Any]) -> str:
    lines = [f"{_label(row)} [id={row['id']}]", f"Stage: {row['stage']} ({_since_text(row)})"]
    if follow_up(row):
        lines.append(f"Next: {_date_text(row, follow_up(row))}")
    stale = stale_days(row)
    if stale:
        lines.append(f"No news for {stale} days.")
    if row.get("link"):
        lines.append(f"Link: {row['link']}")
    if _number(row.get("salary")):
        lines.append(f"Salary: {row['salary']:,.2f}")
    if row.get("contact"):
        lines.append(f"Contact: {row['contact']}")
    if row.get("notes"):
        lines.append(f"Notes: {row['notes']}")
    lines.append(f"Added {row['created']}, last update {row['updated']}.")
    hist = history(row)
    if hist:
        lines.append("History:")
        prev = None
        for h in hist:
            note = h.get("note") if isinstance(h.get("note"), str) else ""
            if h["stage"] == prev:
                lines.append(f"- {h['date']} note: {note}")
            else:
                lines.append(f"- {h['date']} {h['stage']}" + (f": {note}" if note else ""))
            prev = h["stage"]
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    if not isinstance(inp, dict):
        inp = {}
    try:
        if name == "add_application":
            r = add_application(inp.get("company"), inp.get("role"), inp.get("stage"), inp.get("link"),
                                inp.get("salary"), inp.get("contact"), inp.get("notes"), inp.get("follow_up"))
            out = f"Application added: {_label(r)} ({r['stage']}) [id={r['id']}]."
            if follow_up(r):
                out += f" Next: {_date_text(r, follow_up(r))}."
            return out
        if name == "move_application":
            res = move_application(inp.get("application"), inp.get("stage"), inp.get("note"), inp.get("follow_up"))
            r = res["row"]
            out = f"{_label(r)}: {res['from']} -> {r['stage']}" + (" (moved back)" if res["back"] else "") + "."
            if follow_up(r):
                out += f" Next: {_date_text(r, follow_up(r))}."
            if r["stage"] == "accepted":
                out += " Congratulations!"
            return out
        if name == "log_application_note":
            r = log_application_note(inp.get("application"), inp.get("note"), inp.get("follow_up"))
            out = f"Noted for {_label(r)}: {r['history'][-1]['note'].rstrip('.')}."
            if follow_up(r):
                out += f" Next: {_date_text(r, follow_up(r))}."
            return out
        if name == "get_applications":
            return format_pipeline(inp.get("filter"))
        if name == "get_application":
            return format_detail(_readable(_resolve(_load(), inp.get("application"))))
        if name == "update_application":
            r = update_application(inp.get("application"), inp.get("fields"))
            return f"Updated {_label(r)} [id={r.get('id')}]: {', '.join(k for k in FIELDS if k in inp['fields'])}."
        if name == "delete_application":
            return f"Deleted {_label(delete_application(inp.get('application')))}."
    except (ValueError, TypeError) as e:
        verb = {"add_application": "Application not added", "move_application": "Application not moved",
                "log_application_note": "Note not logged", "get_applications": "Cannot show applications",
                "get_application": "Cannot show the application",
                "update_application": "Application not updated"}.get(name, "Application not deleted")
        return f"{verb}: {e}"
    return f"Unknown job search tool: {name}"
