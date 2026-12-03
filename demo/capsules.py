"""
Hermes Life OS - Time Capsules
================================
Letters to your future self. A capsule has an opening date; until then Hermes
shows only its title and date. The message is not shown by lists, search,
agenda or trash.

The seal is a courtesy, not encryption: capsules.json and your backups and
exports contain the text (turn on data encryption to protect the file).

Stored in capsules.json as {"id", "title", "message", "created", "open_on",
"opened"} dicts. No network call is made by this module.
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

MAX_ITEMS = 200
MAX_TITLE = 60
MAX_MESSAGE = 4000
MAX_YEARS = 50


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_capsules(), lambda r: _storage().save_capsules(r))


def parse_open_on(value: Any) -> str:
    """YYYY-MM-DD, tomorrow, a weekday, or 'in N days / weeks / months / years'."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("say when it may be opened: YYYY-MM-DD or for example 'in 6 months'.")
    text = " ".join(value.strip().lower().split())
    today = clock.today()
    limit = clock.add_months(today, MAX_YEARS * 12)
    m = re.fullmatch(r"in (\d{1,4}) (day|week|month|year)s?", text)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        if n * {"day": 1, "week": 7, "month": 30, "year": 365}[unit] > MAX_YEARS * 366:
            raise ValueError(f"the opening date can be at most {MAX_YEARS} years away.")
        day = (today + timedelta(days=n * (7 if unit == "week" else 1)) if unit in ("day", "week")
               else clock.add_months(today, n * (12 if unit == "year" else 1)))
    else:
        import tasks
        day = clock.parse_day(tasks.parse_due(text))
    if day <= today:
        raise ValueError("the opening date must be in the future.")
    if day > limit:
        raise ValueError(f"the opening date can be at most {MAX_YEARS} years away.")
    return day.isoformat()


def valid(row: Dict[str, Any]) -> bool:
    if any(not isinstance(row.get(k), str) or not row[k].strip() for k in ("title", "message")):
        return False
    try:
        clock.parse_day(row.get("open_on"))
        clock.parse_day(row.get("created"))
    except ValueError:
        return False
    return True


def state(row: Dict[str, Any]) -> str:
    """sealed / ready / opened."""
    if row.get("open_on") > clock.today_str():
        return "sealed"
    return "opened" if row.get("opened") else "ready"


# ------------------------------------------------------------------ operations

def add(message: Any, open_on: Any, title: Any = None) -> Dict[str, Any]:
    if not isinstance(message, str) or not message.strip():
        raise ValueError("the message cannot be empty.")
    text = message.strip()   # line breaks are part of a letter, so they stay
    if len(text) > MAX_MESSAGE:
        raise ValueError(f"the message can be at most {MAX_MESSAGE} characters.")
    day = parse_open_on(open_on)
    name = kit.clean_text(title, "title", MAX_TITLE, required=False)
    rows = _load()
    if len(rows) >= MAX_ITEMS:
        raise ValueError(f"you already have {MAX_ITEMS} time capsules.")
    taken = {str(r.get("title", "")).lower() for r in kit.only_dicts(rows)}
    if name and name.lower() in taken:
        raise ValueError(f"there is already a time capsule called '{name}'.")
    if not name:   # titles are how capsules are picked, so default ones are numbered
        base = name = f"Letter from {clock.today_str()}"
        n = 2
        while name.lower() in taken:
            name, n = f"{base} ({n})", n + 1
    item = {"id": kit.new_id(), "title": name, "message": text, "created": clock.today_str(), "open_on": day,
            "opened": None}
    rows.append(item)
    _storage().save_capsules(rows)
    return item


def open_capsule(ref: Any) -> Dict[str, Any]:
    rows = _load()
    item = kit.resolve([r for r in kit.only_dicts(rows) if valid(r)], ref, "time capsule", "title", "get_time_capsules")
    if state(item) == "sealed":
        left = (clock.parse_day(item["open_on"]) - clock.today()).days
        raise ValueError(f"'{item['title']}' is sealed until {item['open_on']} ({kit.when_text(left)}).")
    if not item.get("opened"):
        item["opened"] = clock.today_str()
        _storage().save_capsules(rows)
    return item


def delete(ref: Any) -> Dict[str, Any]:
    rows = _load()
    item = kit.resolve(rows, ref, "time capsule", "title", "get_time_capsules")
    _storage().save_capsules([r for r in rows if r is not item])
    return item


# ------------------------------------------------------------------ reporting

def listing() -> List[Dict[str, Any]]:
    order = {"ready": 0, "sealed": 1, "opened": 2}
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)),
                  key=lambda r: (order[state(r)], r["open_on"], r["title"].lower()))


def nudges(max_items: int = 1) -> List[str]:
    return [f"A time capsule from {r['created']} is ready to open: '{r['title']}'."
            for r in listing() if state(r) == "ready"][:max_items]


def agenda_lines() -> List[str]:
    return [f"'{r['title']}' from {r['created']} is ready to open" for r in listing() if state(r) == "ready"][:5]


def format_capsule(r: Dict[str, Any]) -> str:
    st = state(r)
    if st == "sealed":
        left = (clock.parse_day(r["open_on"]) - clock.today()).days
        what = f"sealed until {r['open_on']} ({kit.when_text(left)})"
    elif st == "ready":
        what = f"ready to open since {r['open_on']}"
    else:
        what = f"opened {r['opened']}"
    return f"{r['title']} (written {r['created']}): {what} [id={r.get('id', '?')}]"


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "add_time_capsule":
            return "Sealed: " + format_capsule(add(inp.get("message"), inp.get("open_on"), inp.get("title")))
        if name == "get_time_capsules":
            rows = listing()
            if not rows:
                return "No time capsules yet. Write one with add_time_capsule."
            return f"{kit.plural(len(rows), 'time capsule')}:\n" + "\n".join(f"- {format_capsule(r)}" for r in rows)
        if name == "open_time_capsule":
            r = open_capsule(inp.get("capsule"))
            return f"'{r['title']}', written on {r['created']}:\n\n{r['message']}"
        if name == "delete_time_capsule":
            return f"Deleted time capsule '{delete(inp.get('capsule')).get('title')}'."
    except (ValueError, TypeError) as e:
        verb = {"add_time_capsule": "Time capsule not added", "get_time_capsules": "Cannot list",
                "open_time_capsule": "Not opened"}.get(name, "Not deleted")
        return f"{verb}: {e}"
    return f"Unknown time capsule tool: {name}"
