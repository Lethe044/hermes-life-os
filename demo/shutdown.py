"""
Hermes Life OS - Close the Day
================================
The evening counterpart of plan_my_day. `start_shutdown` shows what today
brought (tasks, priorities and time blocks done, focus and practice time, wins,
money spent), what is still open (unfinished priorities, tasks due today or
overdue, blocks not done) and what tomorrow holds. Read-only.

`close_day` then does the closing in one call: it moves today's unfinished
priorities and the open tasks due today to tomorrow, sets up to three
priorities for tomorrow, logs a win and a note, and remembers that the day was
closed. `get_shutdowns` shows the streak of closed days and the tasks that keep
being pushed to tomorrow, which usually need to be split up or dropped.

Stored in shutdowns.json as {"id", "date", "done", "rolled", "note", "closed_at"}
dicts, one per day; `done` is the number of tasks finished that day and `rolled`
the ids of the tasks moved to the next day. No network call is made.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List

import clock
import plannerkit as kit

MAX_NOTE = 300
KEEP_DAYS = 400
NUDGE_FROM_HOUR = 19        # the "close your day" nudge starts in the evening
SLIPPING_AFTER = 3          # a task moved this many times is called out
DEFAULT_DAYS = 30
MAX_DAYS = 365


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_shutdowns(), lambda r: _storage().save_shutdowns(r))


def _rows(loader: str) -> List[Dict[str, Any]]:
    try:
        return kit.only_dicts(getattr(_storage(), loader)())
    except Exception:  # noqa: BLE001 - one unreadable store must not stop the shutdown
        return []


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def valid(row: Dict[str, Any]) -> bool:
    try:
        clock.parse_day(row.get("date"))
    except ValueError:
        return False
    if not _number(row.get("done")) or row["done"] < 0:
        return False
    rolled = row.get("rolled")
    return rolled is None or (isinstance(rolled, list) and all(isinstance(x, str) for x in rolled))


def _tomorrow() -> str:
    return (clock.today() + timedelta(days=1)).isoformat()


def _open_tasks() -> List[Dict[str, Any]]:
    try:
        import tasks
        return [t for t in tasks._rows(tasks._load()) if not t.get("done") and isinstance(t.get("text"), str)]
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------ the day

def today_facts() -> Dict[str, Any]:
    today = clock.today_str()
    f: Dict[str, Any] = {"date": today}
    f["tasks_done"] = [str(t.get("text")) for t in _rows("load_tasks") if t.get("done") and t.get("done_date") == today]
    prio = [p for p in _rows("load_priorities") if p.get("date") == today]
    f["priorities_done"] = [str(p.get("text")) for p in prio if p.get("done")]
    f["priorities_open"] = [p for p in prio if not p.get("done")]
    blocks = [b for b in _rows("load_timeblocks") if b.get("date") == today]
    f["blocks_done"] = [str(b.get("title")) for b in blocks if b.get("done")]
    f["blocks_open"] = [str(b.get("title")) for b in blocks if not b.get("done")]
    f["focus_min"] = sum(r["duration"] for r in _rows("load_focus") if r.get("date") == today and _number(r.get("duration")))
    practice = 0
    for s in _rows("load_skills"):
        for x in s.get("sessions") if isinstance(s.get("sessions"), list) else []:
            if isinstance(x, dict) and x.get("date") == today and _number(x.get("minutes")):
                practice += x["minutes"]
    f["practice_min"] = practice
    f["wins"] = [str(w.get("text")) for w in _rows("load_wins") if w.get("date") == today]
    f["spent"] = sum(e["amount"] for e in _rows("load_spending") if e.get("date") == today and _number(e.get("amount")))
    linked = {p.get("task_id") for p in f["priorities_open"] if p.get("task_id")}
    f["due"] = [t for t in _open_tasks() if t.get("due") and t["due"] <= today and t.get("id") not in linked]
    f["closed"] = next((r for r in _load() if isinstance(r, dict) and r.get("date") == today), None)
    return f


def tomorrow_items() -> List[str]:
    """What has a date tomorrow, from the same sources as the week ahead."""
    day = _tomorrow()
    out: List[str] = []
    try:
        import weekahead
        for source in weekahead.SOURCES:
            try:
                out += [text for when, text in source(2) if when == day]
            except Exception:  # noqa: BLE001 - one broken source must not hide the rest
                continue
    except Exception:  # noqa: BLE001
        pass
    try:
        import priorities
        out = [f"Priority: {p['text']}" for p in priorities.day_rows(day)] + out
    except Exception:  # noqa: BLE001
        pass
    return out


def format_start(f: Dict[str, Any], tomorrow: List[str]) -> str:
    lines = [f"Closing {f['date']}" + (" (already closed once today)" if f["closed"] else ""), "", "Done today:"]
    add = lines.append
    if f["tasks_done"]:
        add(f"- {kit.plural(len(f['tasks_done']), 'task')}: {'; '.join(f['tasks_done'][:8])}")
    if f["priorities_done"]:
        add(f"- Priorities: {'; '.join(f['priorities_done'])}")
    if f["blocks_done"]:
        add(f"- Time blocks: {'; '.join(f['blocks_done'][:6])}")
    if f["focus_min"] or f["practice_min"]:
        bits = ([f"{int(f['focus_min'])} min focus"] if f["focus_min"] else []) + \
               ([f"{int(f['practice_min'])} min practice"] if f["practice_min"] else [])
        add(f"- {', '.join(bits)}")
    if f["wins"]:
        add(f"- Wins: {'; '.join(f['wins'])}")
    if f["spent"]:
        add(f"- Spent: {f['spent']:.2f}")
    if lines[-1] == "Done today:":
        add("- Nothing logged as done. Rest days count too.")
    lines += ["", "Still open:"]
    if f["priorities_open"]:
        add(f"- Priorities: {'; '.join(str(p.get('text')) for p in f['priorities_open'])}")
    due_today = [str(t["text"]) for t in f["due"] if t["due"] == f["date"]]
    late = [t for t in f["due"] if t["due"] < f["date"]]
    if due_today:
        add(f"- Due today: {'; '.join(due_today[:8])}")
    if late:
        add(f"- Overdue: {kit.plural(len(late), 'task')} (include_overdue=true moves them to tomorrow too)")
    if f["blocks_open"]:
        add(f"- Time blocks not done: {'; '.join(f['blocks_open'][:6])}")
    if lines[-1] == "Still open:":
        add("- Nothing. A clean finish.")
    lines += ["", "Tomorrow:"]
    lines += [f"- {t}" for t in tomorrow[:10]] or ["- Nothing with a date yet."]
    if len(tomorrow) > 10:
        add(f"- ... and {len(tomorrow) - 10} more (get_week_ahead)")
    movable = len(f["priorities_open"]) + sum(1 for t in f["due"] if t["due"] == f["date"])
    lines += ["", "To close: close_day(" + ("roll_over=true moves the " + kit.plural(movable, "open item") + " to tomorrow, "
                                             if movable else "") +
              "tomorrow_priorities=[up to 3], win='...', note='...')."]
    return "\n".join(lines)


# ------------------------------------------------------------------ closing

def close(roll_over: Any = True, tomorrow_priorities: Any = None, win: Any = None, note: Any = None,
          include_overdue: Any = False) -> Dict[str, Any]:
    import priorities
    import tasks
    for v, what in ((roll_over, "roll_over"), (include_overdue, "include_overdue")):
        if not isinstance(v, bool):
            raise ValueError(f"{what} must be true or false.")
    text = kit.clean_text(note, "note", MAX_NOTE, required=False)
    wanted: List[str] = []
    if tomorrow_priorities not in (None, "", []):
        if isinstance(tomorrow_priorities, str):
            tomorrow_priorities = [p for p in tomorrow_priorities.split(";")]
        if not isinstance(tomorrow_priorities, list):
            raise ValueError("tomorrow_priorities must be a list of up to three short texts.")
        wanted = [kit.clean_text(p, "priority", priorities.MAX_TEXT) for p in tomorrow_priorities
                  if not (isinstance(p, str) and not p.strip())]
        if len(wanted) > priorities.MAX_PER_DAY:
            raise ValueError(f"at most {priorities.MAX_PER_DAY} priorities a day.")
    win_text = None
    if win not in (None, ""):
        import wins
        win_text = kit.clean_text(win, "win", wins.MAX_TEXT)
    today, tomorrow = clock.today_str(), _tomorrow()
    moved_tasks: List[Dict[str, Any]] = []
    carried: Dict[str, Any] = {"moved": [], "skipped": []}
    if roll_over:
        linked = {p.get("task_id") for p in priorities.day_rows(today) if not p.get("done") and p.get("task_id")}
        for t in _open_tasks():
            due = t.get("due")
            if not due or t.get("repeat") or t.get("id") in linked:
                continue
            if due == today or (include_overdue and due < today):
                try:
                    tasks.update_task(t["id"], {"due": tomorrow})
                    moved_tasks.append(t)
                except ValueError:   # an odd task must not stop the rest of the closing
                    continue
        carried = priorities.carry_over(today, tomorrow)
        for p in carried["moved"]:   # a carried priority's task belongs to tomorrow too
            if p.get("task_id"):
                try:
                    tasks.update_task(p["task_id"], {"due": tomorrow})
                    moved_tasks.append({"id": p["task_id"], "text": p.get("text")})
                except ValueError:
                    pass
    added, refused = [], []
    for p in wanted:
        try:
            added.append(priorities.add_priority(text=p, date=tomorrow)["text"])
        except ValueError as e:
            refused.append(f"{p} ({e})")
    if win_text:
        import wins
        wins.log_win(win_text, ["day"])
    done = sum(1 for t in _rows("load_tasks") if t.get("done") and t.get("done_date") == today)
    rows = _load()
    row = next((r for r in kit.only_dicts(rows) if r.get("date") == today), None)
    if row is None:
        row = {"id": kit.new_id(), "date": today, "rolled": []}
        rows.append(row)
    ids = [str(t.get("id")) for t in moved_tasks if t.get("id")]
    row.update({"done": done, "rolled": sorted(set((row.get("rolled") or []) + ids)) if isinstance(row.get("rolled"), list) else ids,
                "note": text or row.get("note") or "", "closed_at": clock.now().strftime("%H:%M")})
    cutoff = (clock.today() - timedelta(days=KEEP_DAYS)).isoformat()
    rows = [r for r in rows if not (isinstance(r, dict) and str(r.get("date", "9999")) < cutoff)]
    _storage().save_shutdowns(rows)
    return {"moved_tasks": moved_tasks, "carried": carried, "added": added, "refused": refused, "win": win_text,
            "row": row}


# ------------------------------------------------------------------ history

def history(days: int = DEFAULT_DAYS) -> Dict[str, Any]:
    first = (clock.today() - timedelta(days=days - 1)).isoformat()
    rows = sorted((r for r in kit.only_dicts(_load()) if valid(r) and r["date"] >= first), key=lambda r: r["date"])
    closed = {r["date"] for r in kit.only_dicts(_load()) if valid(r)}
    streak, cursor = 0, clock.today()
    if cursor.isoformat() not in closed:
        cursor -= timedelta(days=1)
    while cursor.isoformat() in closed:
        streak += 1
        cursor -= timedelta(days=1)
    counts: Dict[str, int] = {}
    for r in rows:
        for tid in r.get("rolled") or []:
            counts[tid] = counts.get(tid, 0) + 1
    open_by_id = {str(t.get("id")): t for t in _open_tasks()}
    slipping = sorted(((open_by_id[i], n) for i, n in counts.items() if n >= SLIPPING_AFTER and i in open_by_id),
                      key=lambda x: (-x[1], str(x[0].get("text")).lower()))
    return {"days": days, "rows": rows, "streak": streak, "slipping": slipping,
            "average_done": sum(r["done"] for r in rows) / len(rows) if rows else 0.0}


def format_history(h: Dict[str, Any]) -> str:
    if not h["rows"]:
        return f"No closed days in the last {kit.plural(h['days'], 'day')}. Close today with start_shutdown and close_day."
    lines = [f"Closed {len(h['rows'])} of the last {kit.plural(h['days'], 'day')}"
             + (f", {h['streak']}-day streak" if h["streak"] >= 2 else "")
             + f"; {h['average_done']:.1f} tasks done on a closed day."]
    if h["slipping"]:
        lines.append("Keeps slipping (moved to tomorrow again and again):")
        for t, n in h["slipping"][:8]:
            lines.append(f"- {t.get('text')} (moved {n} times) [id={t.get('id')}]: split it into a first step, "
                         f"give it a time block, or drop it.")
    notes = [r for r in h["rows"] if r.get("note")][-3:]
    if notes:
        lines.append("Recent notes:")
        lines += [f"- {r['date']}: {r['note']}" for r in reversed(notes)]
    return "\n".join(lines)


def nudges(max_items: int = 1) -> List[str]:
    now = clock.now()
    if now.hour < NUDGE_FROM_HOUR:
        return []
    today = clock.today_str()
    if any(isinstance(r, dict) and r.get("date") == today for r in _load()):
        return []
    open_prio = [p for p in _rows("load_priorities") if p.get("date") == today and not p.get("done")]
    if not open_prio and not any(t.get("due") == today for t in _open_tasks()):
        return []
    return ["Time to close the day: start_shutdown shows what is done and what moves to tomorrow."][:max_items]


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "start_shutdown":
            return format_start(today_facts(), tomorrow_items())
        if name == "close_day":
            res = close(inp.get("roll_over", True), inp.get("tomorrow_priorities"), inp.get("win"), inp.get("note"),
                        inp.get("include_overdue", False))
            out = [f"Day closed ({res['row']['date']})."]
            if res["moved_tasks"]:
                out.append(f"Moved to tomorrow: {'; '.join(str(t.get('text')) for t in res['moved_tasks'])}.")
            if res["carried"]["moved"]:
                out.append(f"Priorities carried over: {'; '.join(p['text'] for p in res['carried']['moved'])}.")
            if res["carried"]["skipped"]:
                out.append(f"No room for: {'; '.join(res['carried']['skipped'])} (3 priorities a day).")
            if res["added"]:
                out.append(f"Tomorrow's priorities: {'; '.join(res['added'])}.")
            if res["refused"]:
                out.append(f"Not added: {'; '.join(res['refused'])}.")
            if res["win"]:
                out.append(f"Win logged: {res['win']}.")
            out.append("Good night.")
            return "\n".join(out)
        if name == "get_shutdowns":
            days = inp.get("days")
            if days in (None, ""):
                days = DEFAULT_DAYS
            if isinstance(days, bool) or not isinstance(days, (int, float)) or days != int(days) or not 1 <= days <= MAX_DAYS:
                raise ValueError(f"days must be a whole number from 1 to {MAX_DAYS}.")
            return format_history(history(int(days)))
    except (ValueError, TypeError) as e:
        verb = {"start_shutdown": "Cannot start the shutdown", "close_day": "Day not closed"}.get(name, "Cannot show shutdowns")
        return f"{verb}: {e}"
    return f"Unknown shutdown tool: {name}"
