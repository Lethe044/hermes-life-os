"""
Hermes Life OS - Wins Journal
===============================
Small and big things that went well, written down as they happen: a shipped
feature, a hard conversation handled, a personal best. Months later they are
the raw material for a performance review, a CV or a bad day. Each win has a
date (backdating up to a year is allowed) and optional tags; `get_wins` lists
them by month with the most used tags. The weekly review shows the week's wins.

Stored in wins.json as {"id", "text", "date", "tags", "created"} dicts. No
network call is made by this module.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List

import clock
import plannerkit as kit

MAX_ITEMS = 5000
MAX_TEXT = 200
DEFAULT_DAYS = 30
MAX_DAYS = 3650
MAX_SHOWN = 60


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_wins(), lambda r: _storage().save_wins(r))


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("text"), str) or not row["text"].strip():
        return False
    tags = row.get("tags")
    if tags is not None and not (isinstance(tags, list) and all(isinstance(t, str) for t in tags)):
        return False
    try:
        clock.parse_day(row.get("date"))
    except ValueError:
        return False
    return True


def log_win(text: Any, tags: Any = None, date: Any = None) -> Dict[str, Any]:
    import tasks
    clean = kit.clean_text(text, "win", MAX_TEXT)
    tag_list = tasks.parse_tags(tags)
    day = clock.resolve_entry_date(date)
    rows = _load()
    if len(rows) >= MAX_ITEMS:
        raise ValueError(f"you already have {MAX_ITEMS} wins; delete some old ones first.")
    item = {"id": kit.new_id(), "text": clean, "date": day, "tags": tag_list, "created": clock.today_str()}
    rows.append(item)
    _storage().save_wins(rows)
    return item


def delete_win(ref: Any) -> Dict[str, Any]:
    rows = _load()
    item = kit.resolve(rows, ref, "win", "text", "get_wins")
    _storage().save_wins([r for r in rows if r is not item])
    return item


def _days(value: Any) -> int:
    if value is None or value == "":
        return DEFAULT_DAYS
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not 1 <= value <= MAX_DAYS:
        raise ValueError(f"days must be a whole number from 1 to {MAX_DAYS}.")
    return int(value)


def listing(days: int = DEFAULT_DAYS, tag: Any = None) -> List[Dict[str, Any]]:
    """Readable wins of the last `days` days (today included), newest first."""
    first = (clock.today() - timedelta(days=days - 1)).isoformat()
    key = str(tag).strip().lstrip("#").lower() if isinstance(tag, str) and tag.strip() else None
    rows = [r for r in kit.only_dicts(_load()) if valid(r) and first <= r["date"] <= clock.today_str()
            and (key is None or key in (r.get("tags") or []))]
    return sorted(rows, key=lambda r: (r["date"], str(r.get("created"))), reverse=True)


def week_texts() -> List[str]:
    """The texts of the last seven days' wins, for the weekly review."""
    return [r["text"] for r in listing(7)]


def format_all(rows: List[Dict[str, Any]], days: int, tag: Any) -> str:
    scope = f"in the last {kit.plural(days, 'day')}" + (f" tagged {str(tag).strip().lstrip('#').lower()}" if tag else "")
    if not rows:
        return f"No wins {scope}. Log one with log_win, for example 'I finally fixed the login bug'."
    counts: Dict[str, int] = {}
    for r in rows:
        for t in r.get("tags") or []:
            counts[t] = counts.get(t, 0) + 1
    lines = [f"{kit.plural(len(rows), 'win')} {scope}:"]
    month = None
    for r in rows[:MAX_SHOWN]:
        if r["date"][:7] != month:
            month = r["date"][:7]
            lines.append(clock.parse_day(r["date"]).strftime("%B %Y") + ":")
        tags = f" #{' #'.join(r['tags'])}" if r.get("tags") else ""
        lines.append(f"- {r['date']} {r['text']}{tags} [id={r.get('id', '?')}]")
    if len(rows) > MAX_SHOWN:
        lines.append(f"... and {len(rows) - MAX_SHOWN} more (narrow it with days or tag)")
    if counts and not tag:
        top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        lines.append("Most common tags: " + ", ".join(f"{t} ({n})" for t, n in top))
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "log_win":
            r = log_win(inp.get("text"), inp.get("tags"), inp.get("date"))
            when = "today" if r["date"] == clock.today_str() else r["date"]
            return f"Win logged for {when}: {r['text']} [id={r['id']}]. {kit.plural(len(listing(7)), 'win')} in the last 7 days."
        if name == "get_wins":
            days = _days(inp.get("days"))
            tag = inp.get("tag")
            if tag is not None and not isinstance(tag, str):
                raise ValueError("tag must be a word.")
            return format_all(listing(days, tag), days, tag)
        if name == "delete_win":
            return f"Deleted win: {delete_win(inp.get('win'))['text']}."
    except (ValueError, TypeError) as e:
        verb = {"log_win": "Win not logged", "get_wins": "Cannot show wins"}.get(name, "Win not deleted")
        return f"{verb}: {e}"
    return f"Unknown wins tool: {name}"
