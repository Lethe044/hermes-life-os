"""
Hermes Life OS - Writing Projects
===================================
Writing projects with a word target: a novel, a thesis, a blog series, a
NaNoWriMo month. Log the words written each day (or the manuscript's current
total word count) and Hermes works out how far along you are, how fast you
write lately, your streak of writing days, the daily pace that still finishes
on time, whether you are on track against a straight line to the deadline and
when you will finish at your recent pace. Reaching the target marks the project
done.

A project behind schedule or without words for a few days shows as a nudge;
the daily pace shows in the agenda, deadlines in the week ahead and the
calendar export, words written in the year review, and starting and finishing
a project on the life timeline.

Stored in writing.json as {"id", "name", "target", "deadline", "start_words",
"status", "created", "finished", "log"} dicts. `status` is active, paused or
done; `deadline` is YYYY-MM-DD or None; `start_words` the words already written
when the project was added; `finished` the day it was done (None otherwise);
`log` holds one {"date", "words"} dict per day with the words written that
day. No network call is made by this module.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

MAX_PROJECTS = 50
MAX_NAME = 60
MIN_TARGET = 100
MAX_TARGET = 5_000_000
MAX_DAY_WORDS = 50_000
MAX_TOTAL = 10_000_000
STATUSES = ("active", "paused", "done")
IDLE_DAYS = 3
CHART_DAYS = 14
CHART_WIDTH = 20
MIN_PROJECTION_DAYS = 3
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_LIST_TOOL = "get_writing_progress"


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_writing(), lambda r: _storage().save_writing(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _whole_value(value: Any) -> bool:
    return _number(value) and value == int(value)


def _whole(value: Any, what: str, low: int, high: int) -> int:
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("_", "")
        if text.isdigit():
            value = int(text)
    if not _whole_value(value) or not low <= value <= high:
        raise ValueError(f"{what} must be a whole number from {low:,} to {high:,}.")
    return int(value)


def _day(value: Any) -> Optional[date]:
    try:
        return clock.parse_day(value)
    except ValueError:
        return None


def _deadline(value: Any) -> Optional[str]:
    """A deadline after today as YYYY-MM-DD, or None for an empty value."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    day = clock.parse_day(value)
    if day <= clock.today():
        raise ValueError(f"the deadline must be after today ({clock.today_str()}).")
    return day.isoformat()


def _status(value: Any) -> str:
    st = str(value).strip().lower() if isinstance(value, str) else ""
    st = {"pause": "paused", "resume": "active", "finished": "done", "complete": "done", "completed": "done"}.get(st, st)
    if st not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}.")
    return st


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"].strip():
        return False
    if row.get("status") not in STATUSES:
        return False
    if not _whole_value(row.get("target")) or not MIN_TARGET <= row["target"] <= MAX_TARGET:
        return False
    sw = row.get("start_words", 0)
    if sw is not None and (not _whole_value(sw) or sw < 0):
        return False
    if _day(row.get("created")) is None:
        return False
    if row.get("deadline") not in (None, "") and _day(row["deadline"]) is None:
        return False
    return row.get("log") is None or isinstance(row.get("log"), list)


def repair_hint(row: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    if valid(row):
        return None
    ref = repr(str(row.get("id")))
    if not isinstance(row.get("name"), str) or not row["name"].strip():
        return ("no name", f"delete_writing_project(project={ref})")
    if row.get("status") not in STATUSES:
        return ("an unknown status", f"update_writing_project(project={ref}, fields={{'status': 'active'}})")
    if not _whole_value(row.get("target")) or not MIN_TARGET <= row["target"] <= MAX_TARGET:
        return ("a word target that cannot be used",
                f"update_writing_project(project={ref}, fields={{'target': 50000}})")
    if row.get("deadline") not in (None, "") and _day(row["deadline"]) is None:
        return ("an unreadable deadline", f"update_writing_project(project={ref}, fields={{'deadline': ''}})")
    return ("an unreadable start date, start word count or word log",
            f"delete_writing_project(project={ref}) and add it again with add_writing_project")


def by_day(row: Dict[str, Any]) -> Dict[str, int]:
    """Words written per day (readable log entries only), oldest first."""
    out: Dict[str, int] = {}
    for e in row.get("log") if isinstance(row.get("log"), list) else []:
        if not isinstance(e, dict) or not _whole_value(e.get("words")) or e["words"] <= 0:
            continue
        d = _day(e.get("date"))
        if d is None:
            continue
        out[d.isoformat()] = out.get(d.isoformat(), 0) + int(e["words"])
    return dict(sorted(out.items()))


def total(row: Dict[str, Any]) -> int:
    return int(row.get("start_words") or 0) + sum(by_day(row).values())


def projects(include_done: bool = True) -> List[Dict[str, Any]]:
    rows = [r for r in kit.only_dicts(_load()) if valid(r) and (include_done or r["status"] != "done")]
    return sorted(rows, key=lambda r: (STATUSES.index(r["status"]), r["name"].lower()))


def _resolve(rows: List[Any], ref: Any, default_active: bool = False) -> Dict[str, Any]:
    pool = kit.only_dicts(rows)
    if default_active and ref in (None, ""):
        usable = [r for r in pool if valid(r)]
        active = [r for r in usable if r["status"] == "active"]
        if len(active) == 1:
            return active[0]
        if not active and len(usable) == 1:
            return usable[0]
    return kit.resolve(pool, ref, "writing project", "name", _LIST_TOOL)


def _readable(row: Dict[str, Any]) -> Dict[str, Any]:
    if not valid(row):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    return row


# ------------------------------------------------------------------ numbers

def _start(row: Dict[str, Any], days: Dict[str, int]) -> date:
    created = clock.parse_day(row["created"])
    if days:
        created = min(created, clock.parse_day(next(iter(days))))
    return created


def days_left(row: Dict[str, Any]) -> Optional[int]:
    """Days from today to the deadline, both counted; 0 or less once it has passed."""
    if not row.get("deadline"):
        return None
    return (clock.parse_day(row["deadline"]) - clock.today()).days + 1


def pace_needed(row: Dict[str, Any]) -> Optional[int]:
    """Words a day from today that finish on the deadline (None without a deadline,
    once it has passed or when the target is reached)."""
    left = row["target"] - total(row)
    dl = days_left(row)
    if dl is None or dl <= 0 or left <= 0:
        return None
    return math.ceil(left / dl)


def behind(row: Dict[str, Any]) -> Optional[int]:
    """Words behind (positive) or ahead (negative) of a straight line from the
    start (start words on the first day) to the target at the end of the
    deadline day, counting the days before today. None without a deadline."""
    if not row.get("deadline"):
        return None
    days = by_day(row)
    start = _start(row, days)
    span = (clock.parse_day(row["deadline"]) - start).days + 1
    done_days = (clock.today() - start).days
    base = int(row.get("start_words") or 0)
    frac = 1.0 if span <= 0 else min(1.0, max(0.0, done_days / span))
    expected = base + (row["target"] - base) * frac
    return int(round(expected)) - total(row)


def streak(days: Dict[str, int]) -> int:
    today = clock.today()
    cursor = today if today.isoformat() in days else today - timedelta(days=1)
    n = 0
    while cursor.isoformat() in days:
        n += 1
        cursor -= timedelta(days=1)
    return n


def _since(days: Dict[str, int], n: int) -> int:
    first = (clock.today() - timedelta(days=n - 1)).isoformat()
    return sum(w for d, w in days.items() if d >= first)


def stats(row: Dict[str, Any]) -> Dict[str, Any]:
    days = by_day(row)
    today = clock.today()
    tot = total(row)
    left = max(0, row["target"] - tot)
    start = _start(row, days)
    window = max(1, min(30, (today - start).days + 1))
    first30 = (today - timedelta(days=29)).isoformat()
    recent_days = [d for d in days if d >= first30]
    w30 = _since(days, 30)
    avg30 = w30 / window if w30 else 0.0
    projected = None
    if left > 0 and len(recent_days) >= MIN_PROJECTION_DAYS and avg30 > 0:
        projected = (today + timedelta(days=math.ceil(left / avg30))).isoformat()
    best = max(days.items(), key=lambda x: (x[1], -clock.parse_day(x[0]).toordinal())) if days else None
    last = next(reversed(days)) if days else None
    return {"total": tot, "left": left, "pct": int(tot * 100 // row["target"]), "days": days,
            "w7": _since(days, 7), "w30": w30, "writing_days": len(days),
            "avg_day": (sum(days.values()) / len(days)) if days else 0.0, "streak": streak(days),
            "best": best, "last": last, "days_left": days_left(row), "pace": pace_needed(row),
            "behind": behind(row), "avg30": avg30, "projected": projected, "start": start.isoformat()}


def idle_days(row: Dict[str, Any]) -> int:
    days = by_day(row)
    last = clock.parse_day(next(reversed(days))) if days else clock.parse_day(row["created"])
    return (clock.today() - last).days


# ------------------------------------------------------------------ operations

def add_project(name: Any, target: Any, deadline: Any = None, start_words: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    goal = _whole(target, "target", MIN_TARGET, MAX_TARGET)
    due = _deadline(deadline)
    have = 0 if start_words in (None, "") else _whole(start_words, "start_words", 0, MAX_TARGET)
    if have >= goal:
        raise ValueError(f"start_words ({have:,}) must be below the target ({goal:,}).")
    rows = _load()
    if len(kit.only_dicts(rows)) >= MAX_PROJECTS:
        raise ValueError(f"you already have {MAX_PROJECTS} writing projects.")
    if any(str(r.get("name", "")).lower() == clean.lower() for r in kit.only_dicts(rows)):
        raise ValueError(f"there is already a writing project called '{clean}'.")
    row = {"id": kit.new_id(), "name": clean, "target": goal, "deadline": due, "start_words": have,
           "status": "active", "created": clock.today_str(), "finished": None, "log": []}
    rows.append(row)
    _storage().save_writing(rows)
    return row


def log_words(ref: Any, words: Any = None, total_now: Any = None, date: Any = None) -> Dict[str, Any]:
    has_words, has_total = words not in (None, ""), total_now not in (None, "")
    if has_words and has_total:
        raise ValueError("give either words (written that day) or total (the manuscript's word count now), not both.")
    if not has_words and not has_total:
        raise ValueError("give words (written that day) or total (the manuscript's word count now).")
    count = _whole(words, "words", 1, MAX_DAY_WORDS) if has_words else None
    manuscript = _whole(total_now, "total", 0, MAX_TOTAL) if has_total else None
    day = clock.resolve_entry_date(date)
    rows = _load()
    row = _readable(_resolve(rows, ref, default_active=True))
    if row["status"] == "paused":
        raise ValueError(f"'{row['name']}' is paused. Resume it with update_writing_project"
                         f"(project={row['name']!r}, fields={{'status': 'active'}}).")
    before = total(row)
    if manuscript is not None:
        if manuscript < before:
            raise ValueError(f"{row['name']} already counts {before:,} words, more than {manuscript:,}. If you cut "
                             f"text, keep logging the new words with words=N instead of the total.")
        if manuscript == before:
            raise ValueError(f"{row['name']} already counts {before:,} words; nothing new to log.")
        count = manuscript - before
    days = by_day(row)
    day_words = days.get(day, 0) + count
    if day_words > MAX_DAY_WORDS:
        raise ValueError(f"that would make {day_words:,} words on {day}; a day can hold at most {MAX_DAY_WORDS:,}.")
    days[day] = day_words
    row["log"] = [{"date": d, "words": w} for d, w in sorted(days.items())]
    after = before + count
    reached = row["status"] == "active" and before < row["target"] <= after
    if reached:
        row["status"] = "done"
        row["finished"] = day
    _storage().save_writing(rows)
    return {"project": row, "words": count, "day": day, "day_words": day_words, "reached": reached}


def update_project(ref: Any, fields: Any) -> Dict[str, Any]:
    kit.check_fields(fields, ("name", "target", "deadline", "status"))
    rows = _load()
    row = _resolve(rows, ref)
    changes: Dict[str, Any] = {}
    if "name" in fields:
        n = kit.clean_text(fields["name"], "name", MAX_NAME)
        if any(r is not row and str(r.get("name", "")).lower() == n.lower() for r in kit.only_dicts(rows)):
            raise ValueError(f"there is already a writing project called '{n}'.")
        changes["name"] = n
    if "target" in fields:
        changes["target"] = _whole(fields["target"], "target", MIN_TARGET, MAX_TARGET)
    if "deadline" in fields:
        changes["deadline"] = _deadline(fields["deadline"])
    if "status" in fields:
        changes["status"] = _status(fields["status"])
    merged = {**row, **changes}
    if not valid(merged):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    note = ""
    if "target" in changes and "status" not in changes:
        tot = total(merged)
        if merged["status"] == "active" and tot >= merged["target"]:
            changes["status"] = "done"
            note = f"With {tot:,} words the new target is reached, so it is marked done."
        elif merged["status"] == "done" and tot < merged["target"]:
            changes["status"] = "active"
            note = f"With {tot:,} words the new target is not reached yet, so it is active again."
    if "status" in changes and changes["status"] != row.get("status"):
        changes["finished"] = clock.today_str() if changes["status"] == "done" else None
    row.update(changes)
    _storage().save_writing(rows)
    return {"project": row, "changed": [k for k in ("name", "target", "deadline", "status") if k in fields],
            "note": note}


def delete_project(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = _resolve(rows, ref)
    _storage().save_writing([r for r in rows if r is not row])
    return row


# ------------------------------------------------------------------ other modules

def nudges(max_items: int = 1) -> List[str]:
    out = []
    for r in projects(include_done=False):
        if r["status"] != "active":
            continue
        dl = days_left(r)
        late = behind(r)
        pace = pace_needed(r)
        if dl is not None and dl <= 0:
            out.append(f"{r['name']}: the deadline {r['deadline']} has passed with {r['target'] - total(r):,} words "
                       f"to go. Set a new one with update_writing_project.")
            continue
        if late is not None and pace is not None and late > pace:
            out.append(f"{r['name']} is {late:,} words behind schedule: {pace:,} words a day now finishes it by "
                       f"{r['deadline']}.")
            continue
        idle = idle_days(r)
        if idle >= IDLE_DAYS:
            days = by_day(r)
            since = f"last on {next(reversed(days))}" if days else f"added {r['created']}"
            out.append(f"{r['name']}: no words for {kit.plural(idle, 'day')} ({since}). A short session keeps it moving.")
    return out[:max_items]


def agenda_lines() -> List[str]:
    out = []
    for r in projects(include_done=False):
        if r["status"] != "active" or not r.get("deadline"):
            continue
        pace = pace_needed(r)
        if pace is not None:
            out.append(f"{r['name']}: {pace:,} words a day to finish by {r['deadline']}")
        elif (days_left(r) or 0) <= 0:
            out.append(f"{r['name']}: deadline {r['deadline']} passed, {r['target'] - total(r):,} words to go")
    return out[:5]


def week_items(days: int) -> List[Tuple[str, str]]:
    today = clock.today_str()
    last = (clock.today() + timedelta(days=days)).isoformat()
    out = []
    for r in projects(include_done=False):
        due = _day(r.get("deadline")) if r.get("deadline") else None
        if due is not None and due.isoformat() <= last:
            out.append((max(due.isoformat(), today),
                        f"{r['name']}: writing deadline ({max(0, r['target'] - total(r)):,} words to go)"))
    return out


def calendar_items(lo: date, hi: date) -> List[Tuple[str, date, str, str]]:
    out = []
    for r in projects(include_done=False):
        d = _day(r.get("deadline")) if r.get("deadline") else None
        if d is not None and lo <= d <= hi:
            out.append((f"writing-{r['id']}", d, f"Writing deadline: {r['name']} ({r['target']:,} words)", "writing"))
    return out


def year_lines(year: int) -> List[str]:
    prefix = f"{year:04d}-" if isinstance(year, int) else str(year) + "-"
    parts = []
    for r in projects():
        words = sum(w for d, w in by_day(r).items() if d.startswith(prefix))
        if words:
            parts.append((words, r["name"]))
    if not parts:
        return []
    parts.sort(key=lambda x: (-x[0], x[1].lower()))
    shown = ", ".join(f"{n} {w:,}" for w, n in parts[:4])
    more = f" and {len(parts) - 4} more" if len(parts) > 4 else ""
    return [f"Wrote {sum(w for w, _n in parts):,} words: {shown}{more}"]


def timeline_events(first: str, last: str) -> List[Tuple[str, str, str]]:
    out = []
    for r in projects():
        started = clock.parse_day(r["created"]).isoformat()
        if first <= started <= last:
            out.append((started, "writing", f"Started writing {r['name']} ({r['target']:,} words)"))
        fin = _day(r.get("finished")) if r["status"] == "done" else None
        if fin is not None and first <= fin.isoformat() <= last:
            out.append((fin.isoformat(), "writing", f"Finished writing {r['name']} ({total(r):,} words)"))
    return out


def search_text(row: Dict[str, Any]) -> str:
    return row.get("name") if isinstance(row, dict) and isinstance(row.get("name"), str) else ""


def search_label(row: Dict[str, Any]) -> str:
    if not isinstance(row, dict):
        return "writing project"
    if valid(row):
        return f"{row['name']} (writing, {total(row):,} of {row['target']:,} words, {row['status']}) [id={row.get('id')}]"
    return f"{search_text(row) or '?'} (writing project) [id={row.get('id')}]"


# ------------------------------------------------------------------ formatting

def _pace_text(r: Dict[str, Any], st: Dict[str, Any]) -> str:
    if not r.get("deadline") or r["status"] == "done" or st["left"] <= 0:
        return ""
    if st["pace"] is None:
        return f"deadline {r['deadline']} passed"
    return f"{st['pace']:,} a day to finish by {r['deadline']}"


def format_line(r: Dict[str, Any]) -> str:
    st = stats(r)
    bits = [f"{st['total']:,}/{r['target']:,} words ({st['pct']}%)", f"streak {kit.plural(st['streak'], 'day')}"]
    pace = _pace_text(r, st)
    if pace:
        bits.append(pace)
    paused = " (paused)" if r["status"] == "paused" else ""
    return f"{r['name']}{paused} [id={r['id']}]: " + ", ".join(bits)


def chart(days: Dict[str, int]) -> List[str]:
    today = clock.today()
    span = [today - timedelta(days=i) for i in range(CHART_DAYS - 1, -1, -1)]
    values = [days.get(d.isoformat(), 0) for d in span]
    top = max(values)
    if not top:
        return [f"Last {CHART_DAYS} days: no words."]
    lines = [f"Last {CHART_DAYS} days:"]
    for d, w in zip(span, values):
        n = max(1, round(w / top * CHART_WIDTH)) if w else 0
        lines.append(f"  {d.strftime('%m-%d')} {_WEEKDAYS[d.weekday()]} " + ("#" * n + " " if n else "") + f"{w:,}")
    return lines


def format_progress(r: Dict[str, Any]) -> str:
    st = stats(r)
    lines = [f"{r['name']} [id={r['id']}]: {st['total']:,} of {r['target']:,} words ({st['pct']}%), "
             f"{st['left']:,} to go. Status: {r['status']}."]
    lines.append(f"Last 7 days: {st['w7']:,} words; last 30 days: {st['w30']:,} words.")
    if st["writing_days"]:
        best_day, best_words = st["best"]
        lines.append(f"Average per writing day: {round(st['avg_day']):,} words over "
                     f"{kit.plural(st['writing_days'], 'writing day')}. Best day: {best_words:,} words on {best_day}.")
    lines.append(f"Streak: {kit.plural(st['streak'], 'day')} in a row.")
    if r["status"] == "done":
        fin = r.get("finished") if _day(r.get("finished")) else None
        lines.append("Finished" + (f" on {fin}." if fin else "."))
    else:
        if r.get("deadline"):
            if st["pace"] is not None:
                lines.append(f"Deadline {r['deadline']}: {kit.plural(st['days_left'], 'day')} left, "
                             f"{st['pace']:,} words a day needed.")
            elif st["left"] > 0:
                lines.append(f"Deadline {r['deadline']} has passed with {st['left']:,} words to go.")
            late = st["behind"]
            if late is not None and st["left"] > 0:
                where = f"behind by {late:,} words" if late > 0 else "on track" + (
                    f" ({-late:,} words ahead)" if late < 0 else "")
                lines.append(f"Schedule: {where} (straight line from {st['start']} to {r['deadline']}).")
        if st["left"] > 0:
            if st["projected"]:
                lines.append(f"Projected finish at the 30-day average ({round(st['avg30']):,} words a day): "
                             f"{st['projected']}.")
            else:
                lines.append("Projected finish: not enough data.")
    lines += chart(st["days"])
    return "\n".join(lines)


def format_log(res: Dict[str, Any]) -> str:
    r = res["project"]
    st = stats(r)
    when = "today" if res["day"] == clock.today_str() else f"on {res['day']}"
    head = f"Logged {res['words']:,} words for {r['name']} {when}"
    if res["day_words"] != res["words"]:
        head += f" ({res['day_words']:,} that day)"
    lines = [head + "."]
    lines.append(f"Total: {st['total']:,} of {r['target']:,} words ({st['pct']}%), {st['left']:,} to go.")
    if res["reached"]:
        lines.append(f"Target reached: {r['name']} is done with {st['total']:,} words.")
    elif r["status"] != "done" and r.get("deadline") and st["left"] > 0:
        if st["pace"] is not None:
            lines.append(f"To finish by {r['deadline']}: {st['pace']:,} words a day "
                         f"({kit.plural(st['days_left'], 'day')} left).")
        else:
            lines.append(f"The deadline {r['deadline']} has passed; set a new one with update_writing_project.")
    return "\n".join(lines)


def _progress(inp: Dict[str, Any]) -> str:
    ref = inp.get("project")
    if ref in (None, ""):
        rows = projects()
        if not rows:
            return "No writing projects yet. Add one with add_writing_project."
        open_rows = [r for r in rows if r["status"] != "done"]
        done = [r for r in rows if r["status"] == "done"]
        lines = [format_line(r) for r in open_rows] or ["No active writing projects."]
        if done:
            lines.append("Finished: " + "; ".join(f"{r['name']} ({total(r):,} words) [id={r['id']}]" for r in done))
        return "\n".join(lines)
    return format_progress(_readable(_resolve(_load(), ref)))


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if not isinstance(inp, dict):
            raise ValueError("the input must be an object of named fields.")
        if name == "add_writing_project":
            r = add_project(inp.get("name"), inp.get("target"), inp.get("deadline"), inp.get("start_words"))
            out = f"Writing project added: {r['name']}, {r['start_words']:,} of {r['target']:,} words"
            if r["deadline"]:
                out += f", {pace_needed(r):,} words a day to finish by {r['deadline']}"
            return out + f" [id={r['id']}]. Log progress with log_words."
        if name == "log_words":
            return format_log(log_words(inp.get("project"), inp.get("words"), inp.get("total"), inp.get("date")))
        if name == "get_writing_progress":
            return _progress(inp)
        if name == "update_writing_project":
            res = update_project(inp.get("project"), inp.get("fields"))
            r = res["project"]
            shown = {"name": lambda: r["name"], "target": lambda: f"{r['target']:,} words",
                     "deadline": lambda: r["deadline"] or "none", "status": lambda: r["status"]}
            out = f"Updated {r['name']}: " + ", ".join(f"{k} {shown[k]()}" for k in res["changed"]) + "."
            return out + (f" {res['note']}" if res["note"] else "")
        if name == "delete_writing_project":
            r = delete_project(inp.get("project"))
            return f"Deleted writing project {r.get('name')}."
    except (ValueError, TypeError) as e:
        verb = {"add_writing_project": "Writing project not added", "log_words": "Words not logged",
                "get_writing_progress": "Cannot show writing progress",
                "update_writing_project": "Writing project not changed"}.get(name, "Writing project not deleted")
        return f"{verb}: {e}"
    return f"Unknown writing tool: {name}"
