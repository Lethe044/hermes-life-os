"""
Hermes Life OS - Stale Tasks
==============================
Open to-dos that have been sitting: added long ago and never given a date, or
overdue for a long time. Each comes with the calls that would settle it, so the
list can be cleared by deciding instead of scrolling past it. Read-only; no
network call is made.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

DEFAULT_DAYS = 30
MIN_DAYS = 7
MAX_DAYS = 730
DEFAULT_LIMIT = 10
MAX_LIMIT = 50


def _whole(value: Any, what: str, default: int, low: int, high: int) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not low <= value <= high:
        raise ValueError(f"{what} must be a whole number from {low} to {high}.")
    return int(value)


def _age(value: Any) -> Optional[int]:
    try:
        return (clock.today() - clock.parse_day(str(value)[:10])).days
    except ValueError:
        return None


def find(days: int = DEFAULT_DAYS) -> List[Dict[str, Any]]:
    """[{"task", "kind", "age"}] oldest first: kind is "overdue" (due at least `days`
    days ago, age = days overdue) or "undated" (no due date, added at least `days`
    days ago, age = days since added). Repeating and future-dated tasks are left out."""
    import tasks
    out = []
    for t in tasks._rows(tasks._load()):
        if t.get("done") or t.get("repeat"):
            continue
        kind, age = ("overdue", _age(t.get("due"))) if t.get("due") else ("undated", _age(t.get("created")))
        if age is not None and age >= days:
            out.append({"task": t, "kind": kind, "age": age})
    out.sort(key=lambda x: (-x["age"], str(x["task"].get("text", "")).lower()))
    return out


def format_stale(rows: List[Dict[str, Any]], days: int, limit: int) -> str:
    if not rows:
        return f"No stale tasks: nothing has been undated or overdue for {days} days or more."
    lines = [f"{kit.plural(len(rows), 'stale task')} ({days} days or more):"]
    for x in rows[:limit]:
        t = x["task"]
        tid = t.get("id")
        why = f"overdue {x['age']} days" if x["kind"] == "overdue" else f"no date, added {x['age']} days ago"
        lines.append(f"- {t.get('text', '?')} ({why}) [id={tid}]")
        lines.append(f"    Do it: update_task(task={tid!r}, fields={{'due': 'tomorrow'}})  "
                     f"Drop it: delete_task(task={tid!r})")
    if len(rows) > limit:
        lines.append(f"... and {len(rows) - limit} more")
    lines.append("Deleted tasks stay recoverable for 30 days (restore_deleted).")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "get_stale_tasks":
            days = _whole(inp.get("days"), "days", DEFAULT_DAYS, MIN_DAYS, MAX_DAYS)
            limit = _whole(inp.get("limit"), "limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
            return format_stale(find(days), days, limit)
    except (ValueError, TypeError) as e:
        return f"Cannot list stale tasks: {e}"
    return f"Unknown stale task tool: {name}"
