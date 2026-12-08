"""
Hermes Life OS - Event Planner
================================
Planning an event you host or organise: a birthday party, a wedding, a dinner,
a team offsite. Each event has a date (and optionally a time and a place), a
budget, a guest list with RSVPs (yes, no, maybe or still invited), plus-ones,
diets and notes, the costs so far and its to-dos. The to-dos are real tasks
(tagged "event", due a number of days before the event), so they show in the
task list too; the event page shows which are done.

`get_event` gives the countdown, the headcount (the yes answers with their
plus-ones, and "up to" with the maybes), the diets to cater for, the to-dos,
the costs and what is left of the budget. A cost is also logged as your own
expense (category "events") unless log_expense=false. Guests who have not
answered a week before the event show as a nudge and in the agenda.

Stored in events.json as {"id", "name", "date", "time", "place", "budget",
"notes", "created", "guests", "costs", "task_ids"} dicts. A guest is {"id",
"name", "rsvp", "plus", "diet", "note"} with `rsvp` one of invited, yes, no,
maybe; a cost is {"id", "date", "what", "amount"}; `task_ids` are ids from
tasks.json. `date` is YYYY-MM-DD, `time` HH:MM or None, `budget` a plain
number or None. No network call is made by this module.
"""

from __future__ import annotations

import math
import re
from datetime import date as _date, timedelta
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

KIND = "events"
MAX_EVENTS = 300
MAX_NAME = 60
MAX_PLACE = 80
MAX_NOTES = 500
MAX_GUESTS = 300
MAX_GUEST_NAME = 40
MAX_DIET = 60
MAX_GUEST_NOTE = 120
MAX_PLUS = 20
MAX_COSTS = 500
MAX_WHAT = 80
MAX_AMOUNT = 10_000_000
MAX_TASKS = 200
MAX_DAYS_BEFORE = 365
MAX_AHEAD_DAYS = 3660
SOON_DAYS = 7
PAST_SHOWN = 3
RSVPS = ("invited", "yes", "maybe", "no")
FIELDS = ("name", "date", "time", "place", "budget", "notes")
_RSVP_ALIASES = {"y": "yes", "accept": "yes", "accepted": "yes", "coming": "yes", "attending": "yes",
                 "n": "no", "decline": "no", "declined": "no", "not coming": "no", "pending": "invited",
                 "unknown": "invited", "no answer": "invited", "tentative": "maybe", "perhaps": "maybe"}
_GROUPS = (("yes", "Yes"), ("maybe", "Maybe"), ("invited", "No answer yet"), ("no", "No"))
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_BOOL_WORDS = {"true": True, "yes": True, "1": True, "false": False, "no": False, "0": False}


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_events(), lambda r: _storage().save_events(r))


def _save(rows: List[Any]) -> None:
    _storage().save_events(rows)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _day_ok(value: Any) -> bool:
    try:
        clock.parse_day(value)
        return True
    except (ValueError, TypeError):
        return False


def _time_ok(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value) is not None


# ------------------------------------------------------------------ reading rows

def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"].strip():
        return False
    if not _day_ok(row.get("date")):
        return False
    if row.get("time") not in (None, "") and not _time_ok(row.get("time")):
        return False
    if row.get("budget") is not None and (not _number(row["budget"]) or row["budget"] < 0):
        return False
    return all(row.get(k) is None or isinstance(row.get(k), list) for k in ("guests", "costs", "task_ids"))


def repair_hint(row: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    if not isinstance(row, dict) or valid(row):
        return None
    rid = row.get("id")
    ref = f"event={rid!r}"
    if not isinstance(row.get("name"), str) or not row["name"].strip():
        return ("the event has no name", f"update_event({ref}, fields={{'name': '...'}}) or delete_event({ref})")
    if not _day_ok(row.get("date")):
        return (f"the date {str(row.get('date'))[:30]!r} cannot be read",
                f"update_event({ref}, fields={{'date': 'YYYY-MM-DD'}}) or delete_event({ref})")
    if row.get("time") not in (None, "") and not _time_ok(row.get("time")):
        return (f"the time {str(row.get('time'))[:30]!r} cannot be read",
                f"update_event({ref}, fields={{'time': 'HH:MM'}}) or fields={{'time': ''}} to clear it")
    if row.get("budget") is not None and (not _number(row["budget"]) or row["budget"] < 0):
        return (f"the budget {str(row.get('budget'))[:30]!r} is not a number",
                f"update_event({ref}, fields={{'budget': 1000}}) or fields={{'budget': ''}} to clear it")
    bad = next(k for k in ("guests", "costs", "task_ids") if not (row.get(k) is None or isinstance(row.get(k), list)))
    return (f"the {bad.replace('_', ' ')} list cannot be read", f"delete_event({ref})")


def guests(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The stored guest dicts that have a name (the originals, so they can be changed)."""
    items = row.get("guests")
    return [g for g in items if isinstance(g, dict) and isinstance(g.get("name"), str) and g["name"].strip()] \
        if isinstance(items, list) else []


def _rsvp(g: Dict[str, Any]) -> str:
    return g.get("rsvp") if g.get("rsvp") in RSVPS else "invited"


def _plus(g: Dict[str, Any]) -> int:
    p = g.get("plus")
    return int(p) if _number(p) and 0 <= p <= MAX_PLUS and p == int(p) else 0


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def costs(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    items = row.get("costs")
    out = [c for c in (items if isinstance(items, list) else [])
           if isinstance(c, dict) and _day_ok(c.get("date")) and _number(c.get("amount")) and c["amount"] >= 0]
    return sorted(out, key=lambda c: (c["date"], str(c.get("id"))))


def spent(row: Dict[str, Any]) -> float:
    return sum(c["amount"] for c in costs(row))


def task_ids(row: Dict[str, Any]) -> List[str]:
    items = row.get("task_ids")
    return [t for t in items if isinstance(t, str) and t] if isinstance(items, list) else []


def counts(row: Dict[str, Any]) -> Dict[str, int]:
    """How many guests gave each answer, the headcount (yes with plus-ones) and
    the most that may come (yes and maybe with plus-ones)."""
    out = {k: 0 for k in RSVPS}
    head = upto = 0
    for g in guests(row):
        r = _rsvp(g)
        out[r] += 1
        if r == "yes":
            head += 1 + _plus(g)
        if r in ("yes", "maybe"):
            upto += 1 + _plus(g)
    out["head"], out["upto"], out["total"] = head, upto, len(guests(row))
    return out


def attendance(row: Dict[str, Any]) -> int:
    """For a held event: the yes headcount, or the guest list (without the noes)
    when nobody's answer was recorded as yes."""
    c = counts(row)
    if c["yes"]:
        return c["head"]
    return sum(1 + _plus(g) for g in guests(row) if _rsvp(g) != "no")


def _days(row: Dict[str, Any]) -> int:
    return (clock.parse_day(row["date"]) - clock.today()).days


def events() -> List[Dict[str, Any]]:
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)),
                  key=lambda r: (r["date"], r.get("time") or "", r["name"].lower()))


def _resolve(rows: List[Any], ref: Any, default_one: bool = True) -> Dict[str, Any]:
    """The event meant by an id or words from its name. Upcoming events are
    tried first, so "birthday" means this year's party over last year's."""
    today = clock.today_str()
    pool = kit.only_dicts(rows)
    good = [r for r in pool if valid(r)]
    upcoming = sorted((r for r in good if r["date"] >= today), key=lambda r: r["date"])
    if default_one and ref in (None, "") and len(upcoming) == 1:
        return upcoming[0]
    past = sorted((r for r in good if r["date"] < today), key=lambda r: r["date"], reverse=True)
    rest = [r for r in pool if not valid(r)]
    ordered = upcoming + past + rest
    try:
        return kit.resolve(ordered, ref, "event", "name", "get_event")
    except ValueError:
        if isinstance(ref, str) and ref.strip():
            key = ref.strip().lower()
            hits = [r for r in upcoming if key in r["name"].lower()]
            if len(hits) == 1:
                return hits[0]
        raise


def _usable(rows: List[Any], ref: Any) -> Dict[str, Any]:
    row = _resolve(rows, ref)
    if not valid(row):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    return row


# ------------------------------------------------------------------ parsing input

def _event_date(value: Any, future_only: bool) -> str:
    import tasks
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError("give the date (YYYY-MM-DD, or words like friday or in 3 weeks).")
    try:
        day = tasks.parse_due(value)
    except ValueError:
        raise ValueError("the date must be YYYY-MM-DD, today, tomorrow, in 3 days, in 2 weeks or a weekday "
                         "name.") from None
    today = clock.today()
    if future_only and day < today.isoformat():
        raise ValueError(f"{day} has passed (today is {today.isoformat()}); an event is planned for today or later.")
    if day > (today + timedelta(days=MAX_AHEAD_DAYS)).isoformat():
        raise ValueError("the date is more than 10 years ahead.")
    return day


def _time(value: Any) -> Optional[str]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise ValueError("time must be HH:MM, for example 19:30.")
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", value.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"'{value.strip()[:20]}' is not a time; write it as HH:MM, for example 19:30.")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _money(value: Any, what: str, required: bool, low: float = 0.0) -> Optional[float]:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValueError(f"give the {what}.")
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip().replace(",", ""))
        except ValueError:
            raise ValueError(f"the {what} must be a number.") from None
    if not _number(value) or not low <= value <= MAX_AMOUNT or (low > 0 and value == 0):
        raise ValueError(f"the {what} must be a number {'above' if low else 'from'} 0 up to {MAX_AMOUNT:,}.")
    return round(float(value), 2)


def _whole(value: Any, what: str, low: int, high: int, default: int) -> int:
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not _number(value) or value != int(value) or not low <= value <= high:
        raise ValueError(f"{what} must be a whole number from {low} to {high}.")
    return int(value)


def _flag(value: Any, what: str, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in _BOOL_WORDS:
        return _BOOL_WORDS[value.strip().lower()]
    raise ValueError(f"{what} must be true or false.")


def _rsvp_word(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("rsvp must be one of yes, no, maybe, invited.")
    key = " ".join(value.strip().lower().split())
    key = _RSVP_ALIASES.get(key, key)
    if key not in RSVPS:
        raise ValueError("rsvp must be one of yes, no, maybe, invited.")
    return key


def _fold(text: str) -> str:
    return " ".join(text.split()).casefold()


def _guest_specs(value: Any) -> List[Tuple[str, int]]:
    """(name, plus-ones) from a list of names or a text like "Ali; Ayse +1"."""
    if isinstance(value, str):
        parts = re.split(r"[;,\n]", value)
    elif isinstance(value, list):
        if not all(isinstance(v, str) for v in value):
            raise ValueError("guests must be names (text), for example [\"Ali\", \"Ayse +1\"].")
        parts = list(value)
    else:
        raise ValueError("guests must be a list of names, for example [\"Ali\", \"Ayse +1\"].")
    out = []
    for part in parts:
        text = " ".join(part.split())
        if not text:
            continue
        plus = 0
        m = re.fullmatch(r"(.*?)\s*\+\s*(\d+)", text)
        if m:
            text, plus = m.group(1).strip(), int(m.group(2))
            if plus > MAX_PLUS:
                raise ValueError(f"at most {MAX_PLUS} plus-ones per guest.")
        out.append((kit.clean_text(text, "guest name", MAX_GUEST_NAME), plus))
    if not out:
        raise ValueError("give at least one guest name.")
    return out


def _find_guest(row: Dict[str, Any], ref: Any) -> Dict[str, Any]:
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError("say which guest (their name or id).")
    key = _fold(ref)
    pool = guests(row)
    for g in pool:
        if str(g.get("id", "")).casefold() == key or _fold(g["name"]) == key:
            return g
    words = key.split()
    hits = [g for g in pool if all(w in _fold(g["name"]) for w in words)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise ValueError(f"no guest of {row['name']} matches '{ref.strip()}'. Add them with add_event_guests.")
    names = ", ".join(g["name"] for g in hits[:6])
    raise ValueError(f"'{ref.strip()}' matches {len(hits)} guests of {row['name']} ({names}). "
                     f"Use the full name or the id.")


# ------------------------------------------------------------------ operations

def add_event(name: Any, date: Any, time: Any = None, place: Any = None, budget: Any = None,
              notes: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    day = _event_date(date, future_only=True)
    at = _time(time)
    where = kit.clean_text(place, "place", MAX_PLACE, required=False)
    money = _money(budget, "budget", required=False)
    text = kit.clean_text(notes, "notes", MAX_NOTES, required=False)
    rows = _load()
    if len(kit.only_dicts(rows)) >= MAX_EVENTS:
        raise ValueError(f"you already have {MAX_EVENTS} events; delete some old ones first.")
    twin = next((r for r in kit.only_dicts(rows) if str(r.get("name", "")).lower() == clean.lower()
                 and r.get("date") == day), None)
    if twin is not None:
        raise ValueError(f"there is already an event called '{twin['name']}' on {day}.")
    row = {"id": kit.new_id(), "name": clean, "date": day, "time": at, "place": where, "budget": money,
           "notes": text, "created": clock.today_str(), "guests": [], "costs": [], "task_ids": []}
    rows.append(row)
    _save(rows)
    return row


def add_guests(ref: Any, names: Any) -> Dict[str, Any]:
    specs = _guest_specs(names)
    rows = _load()
    row = _usable(rows, ref)
    have = {_fold(g["name"]) for g in guests(row)}
    added, skipped = [], []
    for name, plus in specs:
        if _fold(name) in have:
            skipped.append(name)
            continue
        have.add(_fold(name))
        added.append({"id": kit.new_id(), "name": name, "rsvp": "invited", "plus": plus, "diet": "", "note": ""})
    if len(guests(row)) + len(added) > MAX_GUESTS:
        raise ValueError(f"an event can have at most {MAX_GUESTS} guests.")
    if added:
        kept = [g for g in row.get("guests") if isinstance(g, dict)] if isinstance(row.get("guests"), list) else []
        row["guests"] = kept + added
        _save(rows)
    return {"event": row, "added": added, "skipped": skipped}


def set_rsvp(ref: Any, guest: Any, rsvp: Any, plus: Any = None, diet: Any = None, note: Any = None) -> Dict[str, Any]:
    answer = _rsvp_word(rsvp)
    extra = None if plus is None or plus == "" else _whole(plus, "plus", 0, MAX_PLUS, 0)
    food = None if diet is None else kit.clean_text(diet, "diet", MAX_DIET, required=False)
    words = None if note is None else kit.clean_text(note, "note", MAX_GUEST_NOTE, required=False)
    rows = _load()
    row = _usable(rows, ref)
    g = _find_guest(row, guest)
    g["rsvp"] = answer
    if extra is not None:
        g["plus"] = extra
    elif not _number(g.get("plus")):
        g["plus"] = 0
    if food is not None:
        g["diet"] = food
    if words is not None:
        g["note"] = words
    _save(rows)
    return {"event": row, "guest": g}


def add_task(ref: Any, text: Any, days_before: Any = None) -> Dict[str, Any]:
    import tasks
    before = _whole(days_before, "days_before", 0, MAX_DAYS_BEFORE, 0)
    rows = _load()
    row = _usable(rows, ref)
    if len(task_ids(row)) >= MAX_TASKS:
        raise ValueError(f"{row['name']} already has {MAX_TASKS} tasks.")
    wanted = clock.parse_day(row["date"]) - timedelta(days=before)
    due = max(wanted, clock.today())
    task = tasks.add_task(text, due.isoformat(), None, ["event"], None, f"For {row['name']}")
    row["task_ids"] = task_ids(row) + [task["id"]]
    _save(rows)
    return {"event": row, "task": task, "clamped": wanted < due, "days_before": before}


def log_cost(ref: Any, amount: Any, what: Any, date: Any = None) -> Dict[str, Any]:
    money = _money(amount, "amount", required=True, low=0.01)
    text = kit.clean_text(what, "what", MAX_WHAT)
    day = clock.resolve_entry_date(date)
    rows = _load()
    row = _usable(rows, ref)
    if len(costs(row)) >= MAX_COSTS:
        raise ValueError(f"{row['name']} already has {MAX_COSTS} costs.")
    item = {"id": kit.new_id(), "date": day, "what": text, "amount": money}
    kept = [c for c in row.get("costs") if isinstance(c, dict)] if isinstance(row.get("costs"), list) else []
    row["costs"] = kept + [item]
    _save(rows)
    return {"event": row, "cost": item}


def update_event(ref: Any, fields: Any) -> Dict[str, Any]:
    if isinstance(fields, dict) and not all(isinstance(k, str) for k in fields):
        raise ValueError(f"fields must be named: {', '.join(FIELDS)}.")
    kit.check_fields(fields, FIELDS)
    changes: Dict[str, Any] = {}
    if "name" in fields:
        changes["name"] = kit.clean_text(fields["name"], "name", MAX_NAME)
    if "date" in fields:
        changes["date"] = _event_date(fields["date"], future_only=False)
    if "time" in fields:
        changes["time"] = _time(fields["time"])
    if "place" in fields:
        changes["place"] = kit.clean_text(fields["place"], "place", MAX_PLACE, required=False)
    if "budget" in fields:
        changes["budget"] = _money(fields["budget"], "budget", required=False)
    if "notes" in fields:
        changes["notes"] = kit.clean_text(fields["notes"], "notes", MAX_NOTES, required=False)
    rows = _load()
    row = _resolve(rows, ref)
    name = changes.get("name", row.get("name"))
    day = changes.get("date", row.get("date"))
    if any(r is not row and str(r.get("name", "")).lower() == str(name).lower() and r.get("date") == day
           for r in kit.only_dicts(rows)):
        raise ValueError(f"there is already an event called '{name}' on {day}.")
    row.update(changes)
    _save(rows)
    return {"event": row, "changed": list(changes)}


def delete_event(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = _resolve(rows, ref, default_one=False)
    _save([r for r in rows if r is not row])
    return row


# ------------------------------------------------------------------ other modules

def _unanswered_soon() -> List[Tuple[Dict[str, Any], int, int]]:
    out = []
    for r in events():
        days = _days(r)
        n = counts(r)["invited"]
        if 0 <= days <= SOON_DAYS and n:
            out.append((r, days, n))
    return out


def _not_answered(n: int) -> str:
    return f"{kit.plural(n, 'guest')} {'has' if n == 1 else 'have'} not answered"


def nudges(max_items: int = 1) -> List[str]:
    return [f"{_not_answered(n)} for {r['name']} ({kit.when_text(days)})." for r, days, n in _unanswered_soon()][:max_items]


def _at(r: Dict[str, Any]) -> str:
    bits = [b for b in (r.get("time"), r.get("place")) if b]
    return f" ({', '.join(bits)})" if bits else ""


def agenda_lines() -> List[str]:
    out = []
    for r in events():
        days = _days(r)
        n = counts(r)["invited"]
        if days in (0, 1):
            line = f"Event {kit.when_text(days)}: {r['name']}{_at(r)}"
            if n:
                line += f", {_not_answered(n)}"
            out.append(line)
        elif 1 < days <= SOON_DAYS and n:
            out.append(f"{r['name']} {kit.when_text(days)}: {_not_answered(n)}")
    return out[:5]


def week_items(days: int) -> List[Tuple[str, str]]:
    first = clock.today_str()
    last = (clock.today() + timedelta(days=days)).isoformat()
    return [(r["date"], f"Event: {r['name']}" + (f" at {r['time']}" if r.get("time") else ""))
            for r in events() if first <= r["date"] <= last]


def calendar_items(lo: _date, hi: _date) -> List[Tuple[str, _date, str, str]]:
    out = []
    for r in events():
        day = clock.parse_day(r["date"])
        if lo <= day <= hi:
            out.append((f"event-{r['id']}", day, f"Event: {r['name']}{_at(r)}", "event"))
    return out


def _held(first: str, last: str) -> List[Dict[str, Any]]:
    today = clock.today_str()
    return [r for r in events() if first <= r["date"] <= last and r["date"] < today]


def year_lines(year: int) -> List[str]:
    held = _held(f"{year}-01-01", f"{year}-12-31")
    if not held:
        return []
    shown = [f"{r['name']} ({kit.plural(attendance(r), 'guest')})" for r in held[:5]]
    more = f" and {len(held) - 5} more" if len(held) > 5 else ""
    return [f"Hosted {kit.plural(len(held), 'event')}: {', '.join(shown)}{more}"]


def timeline_events(first: str, last: str) -> List[Tuple[str, str, str]]:
    out = []
    for r in _held(first, last):
        n = attendance(r)
        out.append((r["date"], KIND, f"Hosted {r['name']}" + (f" with {kit.plural(n, 'guest')}" if n else "")))
    return out


def search_text(row: Dict[str, Any]) -> str:
    if not isinstance(row, dict):
        return ""
    parts = [_text(row.get(k)) for k in ("name", "place", "notes")] + [g["name"] for g in guests(row)]
    return " ".join(p for p in parts if p)


def search_label(row: Dict[str, Any]) -> str:
    if not isinstance(row, dict):
        return "Event"
    return f"Event {row.get('date') or '?'}: {_text(row.get('name')) or '(no name)'} [id={row.get('id')}]"


# ------------------------------------------------------------------ formatting

def _budget_text(r: Dict[str, Any]) -> str:
    used = spent(r)
    if r.get("budget") is None:
        return f"spent {used:,.2f}" if used else ""
    return f"budget {used:,.2f} of {r['budget']:,.2f} used"


def _summary_line(r: Dict[str, Any]) -> str:
    when = r["date"] + (f" {r['time']}" if r.get("time") else "")
    c = counts(r)
    bits = [kit.when_text(_days(r))]
    if c["total"]:
        rsvp = f"{c['yes']} yes"
        if c["maybe"]:
            rsvp += f", {c['maybe']} maybe"
        if c["invited"]:
            rsvp += f", {c['invited']} not answered"
        if c["no"]:
            rsvp += f", {c['no']} no"
        bits.append(rsvp)
    money = _budget_text(r)
    if money:
        bits.append(money)
    place = f" at {r['place']}" if r.get("place") else ""
    return f"- {when} {r['name']}{place}: {'; '.join(bits)} [id={r['id']}]"


def format_list() -> str:
    rows = events()
    bad = len([r for r in kit.only_dicts(_load()) if not valid(r)])
    note = f"\n{kit.plural(bad, 'event')} cannot be read; see get_repair_suggestions." if bad else ""
    if not rows:
        return "No events yet. Plan one with add_event." + note
    today = clock.today_str()
    upcoming = [r for r in rows if r["date"] >= today]
    past = [r for r in rows if r["date"] < today][::-1][:PAST_SHOWN]
    if upcoming:
        lines = ["Upcoming events:"] + [_summary_line(r) for r in upcoming]
    else:
        lines = ["No upcoming events. Plan one with add_event."]
    if past:
        lines += ["Past events:"] + [_summary_line(r) for r in past]
    return "\n".join(lines) + note


def _guest_line(g: Dict[str, Any]) -> str:
    extra = [f"+{_plus(g)}"] if _plus(g) else []
    if _text(g.get("diet")):
        extra.append(_text(g.get("diet")))
    if _text(g.get("note")):
        extra.append(_text(g.get("note")))
    return f"  {g['name']}" + (f" ({', '.join(extra)})" if extra else "") + f" [id={g.get('id')}]"


def _task_lines(r: Dict[str, Any]) -> List[str]:
    import tasks
    wanted = task_ids(r)
    if not wanted:
        return []
    by_id = {t.get("id"): t for t in tasks._rows(tasks._load())}
    found = [by_id[i] for i in wanted if i in by_id]
    if not found:
        return []
    found.sort(key=lambda t: (bool(t.get("done")), str(t.get("due") or "9999")))
    done = sum(1 for t in found if t.get("done"))
    lines = [f"To do ({done} of {len(found)} done):"]
    for t in found:
        due = f", due {t['due']}" if t.get("due") and not t.get("done") else ""
        lines.append(f"- [{'x' if t.get('done') else ' '}] {t.get('text', '?')}{due} [id={t.get('id')}]")
    return lines


def format_event(r: Dict[str, Any]) -> str:
    day = clock.parse_day(r["date"])
    when = f"{_WEEKDAYS[day.weekday()]} {r['date']}" + (f" at {r['time']}" if r.get("time") else "")
    lines = [f"{r['name']} [id={r['id']}]", f"When: {when}, {kit.when_text(_days(r))}"]
    if r.get("place"):
        lines.append(f"Where: {r['place']}")
    if _text(r.get("notes")):
        lines.append(f"Notes: {_text(r.get('notes'))}")
    c = counts(r)
    gs = guests(r)
    if gs:
        head = f"Guests: {c['total']} invited, headcount {c['head']}"
        if c["maybe"]:
            head += f" (up to {c['upto']} with the maybes)"
        lines.append(head + ".")
        for key, title in _GROUPS:
            group = sorted((g for g in gs if _rsvp(g) == key), key=lambda g: _fold(g["name"]))
            if group:
                lines.append(f"{title} ({len(group)}):")
                lines += [_guest_line(g) for g in group]
        diets = [f"{g['name']}: {_text(g.get('diet'))}" for g in gs if _text(g.get("diet")) and _rsvp(g) != "no"]
        if diets:
            lines.append("Diets: " + "; ".join(diets))
    else:
        lines.append("No guests yet. Add them with add_event_guests.")
    lines += _task_lines(r)
    cs = costs(r)
    if cs:
        lines.append(f"Costs ({len(cs)}):")
        lines += [f"- {x['date']} {_text(x.get('what')) or '?'}: {x['amount']:,.2f} [id={x.get('id')}]" for x in cs]
    used = spent(r)
    if r.get("budget") is not None:
        left = r["budget"] - used
        state = f"{left:,.2f} left" if left >= 0 else f"{-left:,.2f} over"
        lines.append(f"Budget: {r['budget']:,.2f}, spent {used:,.2f}, {state}.")
    elif used:
        lines.append(f"Spent: {used:,.2f} (no budget set).")
    return "\n".join(lines)


def _budget_after(r: Dict[str, Any]) -> str:
    if r.get("budget") is None:
        return f" Spent so far: {spent(r):,.2f}."
    left = r["budget"] - spent(r)
    return f" Budget {r['budget']:,.2f}: " + (f"{left:,.2f} left." if left >= 0 else f"{-left:,.2f} over.")


def _headcount(r: Dict[str, Any]) -> str:
    c = counts(r)
    out = f"Headcount {c['head']}"
    if c["maybe"]:
        out += f" (up to {c['upto']})"
    if c["invited"]:
        out += f", {c['invited']} not answered"
    return out + "."


def run_tool(name: str, inp: Dict[str, Any], dispatch=None, **_ctx: Any) -> str:
    if not isinstance(inp, dict):
        inp = {}
    try:
        if name == "add_event":
            r = add_event(inp.get("name"), inp.get("date"), inp.get("time"), inp.get("place"), inp.get("budget"),
                          inp.get("notes"))
            when = r["date"] + (f" at {r['time']}" if r["time"] else "")
            return (f"Event added: {r['name']} on {when}, {kit.when_text(_days(r))} [id={r['id']}]. "
                    f"Add guests with add_event_guests and to-dos with add_event_task.")
        if name == "add_event_guests":
            res = add_guests(inp.get("event"), inp.get("guests"))
            r, added, skipped = res["event"], res["added"], res["skipped"]
            names = ", ".join(g["name"] + (f" (+{g['plus']})" if g["plus"] else "") for g in added)
            out = (f"Added {kit.plural(len(added), 'guest')} to {r['name']}: {names}." if added else
                   f"No guests added to {r['name']}.")
            if skipped:
                out += f" Already on the list: {', '.join(skipped)}."
            return out + f" {kit.plural(counts(r)['total'], 'guest')} in all."
        if name == "set_rsvp":
            res = set_rsvp(inp.get("event"), inp.get("guest"), inp.get("rsvp"), inp.get("plus"), inp.get("diet"),
                           inp.get("note"))
            r, g = res["event"], res["guest"]
            extra = f" (+{_plus(g)})" if _plus(g) else ""
            return f"{g['name']}{extra}: {g['rsvp']} for {r['name']}. {_headcount(r)}"
        if name == "add_event_task":
            res = add_task(inp.get("event"), inp.get("text"), inp.get("days_before"))
            r, t = res["event"], res["task"]
            if res["clamped"]:
                when = f"due today ({kit.plural(res['days_before'], 'day')} before has passed)"
            elif res["days_before"]:
                when = f"due {t['due']} ({kit.plural(res['days_before'], 'day')} before)"
            else:
                when = f"due {t['due']} (the day itself)"
            return f"Task added for {r['name']}: {t['text']}, {when} [id={t['id']}]."
        if name == "log_event_cost":
            also = _flag(inp.get("log_expense"), "log_expense", True)
            res = log_cost(inp.get("event"), inp.get("amount"), inp.get("what"), inp.get("date"))
            r, c = res["event"], res["cost"]
            out = f"Cost logged for {r['name']}: {c['what']} {c['amount']:,.2f} [id={c['id']}]." + _budget_after(r)
            if dispatch is not None and also:
                said = dispatch("log_expense", {"amount": c["amount"], "category": "events",
                                                "notes": f"{r['name']}: {c['what']}", "date": c["date"]})
                first = str(said).splitlines()
                if first:
                    out += "\n" + first[0]
            return out
        if name == "get_event":
            if inp.get("event") in (None, ""):
                return format_list()
            return format_event(_usable(_load(), inp.get("event")))
        if name == "update_event":
            res = update_event(inp.get("event"), inp.get("fields"))
            r = res["event"]
            shown = []
            for k in res["changed"]:
                v = r.get(k)
                if k == "budget" and v is not None:
                    v = f"{v:,.2f}"
                shown.append(f"{k} {v}" if v not in (None, "") else f"{k} cleared")
            out = f"Updated {r.get('name')}: {', '.join(shown)}."
            if "date" in res["changed"] and task_ids(r):
                out += " Its tasks keep their due dates (change them with update_task)."
            return out
        if name == "delete_event":
            r = delete_event(inp.get("event"))
            out = f"Deleted {r.get('name')} ({r.get('date')})"
            n_g, n_c, n_t = len(guests(r)), len(costs(r)), len(task_ids(r))
            if n_g or n_c:
                out += f" with {kit.plural(n_g, 'guest')} and {kit.plural(n_c, 'cost')}"
            out += "."
            if n_t:
                out += " Its task stays" if n_t == 1 else f" Its {n_t} tasks stay"
                out += " in your task list."
            if n_c:
                out += " Costs logged as expenses stay there too."
            return out
    except (ValueError, TypeError) as e:
        verb = {"add_event": "Event not added", "add_event_guests": "Guests not added", "set_rsvp": "RSVP not saved",
                "add_event_task": "Task not added", "log_event_cost": "Cost not logged",
                "get_event": "Cannot show the event", "update_event": "Event not updated"}.get(name, "Event not deleted")
        return f"{verb}: {e}"
    return f"Unknown event tool: {name}"
