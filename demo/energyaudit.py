"""
Hermes Life OS - Energy Audit
===============================
Which activities give you energy and which take it? After something (a
meeting, a run, an evening with friends, an hour of email) rate how it left
you, from -2 (drained) to +2 (charged). `get_energy_audit` ranks the
activities that were rated at least twice by their average, so the pattern
comes from your own ratings, not from a guess.

Stored in energy.json as {"id", "activity", "effect", "date", "note"} dicts;
`effect` is a whole number from -2 to 2. Activities are grouped by name in any
case. No network call is made by this module.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List

import clock
import plannerkit as kit

MAX_ITEMS = 5000
MAX_ACTIVITY = 60
MAX_NOTE = 160
DEFAULT_DAYS = 30
MIN_DAYS = 7
MAX_DAYS = 365
MIN_RATINGS = 2
_WORDS = {"drained": -2, "exhausted": -2, "very draining": -2, "draining": -1, "drain": -1, "tired": -1,
          "neutral": 0, "same": 0, "ok": 0, "okay": 0, "charging": 1, "charge": 1, "good": 1,
          "charged": 2, "energized": 2, "energised": 2, "great": 2}


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_energy(), lambda r: _storage().save_energy(r))


def parse_effect(value: Any) -> int:
    if isinstance(value, str):
        key = " ".join(value.strip().lower().split())
        if key in _WORDS:
            return _WORDS[key]
        try:
            value = float(key)
        except ValueError:
            raise ValueError("effect must be a whole number from -2 (drained) to 2 (charged), or a word such as "
                             "drained, draining, neutral, charging or charged.") from None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not -2 <= value <= 2:
        raise ValueError("effect must be a whole number from -2 (drained) to 2 (charged).")
    return int(value)


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("activity"), str) or not row["activity"].strip():
        return False
    e = row.get("effect")
    if isinstance(e, bool) or not isinstance(e, int) or not -2 <= e <= 2:
        return False
    try:
        clock.parse_day(row.get("date"))
    except ValueError:
        return False
    return True


def log(activity: Any, effect: Any, date: Any = None, note: Any = None) -> Dict[str, Any]:
    name = kit.clean_text(activity, "activity", MAX_ACTIVITY)
    score = parse_effect(effect)
    day = clock.resolve_entry_date(date)
    rows = _load()
    if len(rows) >= MAX_ITEMS:
        raise ValueError(f"you already have {MAX_ITEMS} ratings; delete some old ones first.")
    # keep one spelling per activity so the audit groups and reads well
    known = next((r["activity"] for r in kit.only_dicts(rows) if valid(r) and r["activity"].lower() == name.lower()), name)
    item = {"id": kit.new_id(), "activity": known, "effect": score, "date": day,
            "note": kit.clean_text(note, "note", MAX_NOTE, required=False)}
    rows.append(item)
    _storage().save_energy(rows)
    return item


def delete(ref: Any) -> Dict[str, Any]:
    rows = _load()
    key = ref.strip().lower() if isinstance(ref, str) else ""
    item = next((r for r in kit.only_dicts(rows) if key and str(r.get("id", "")).lower() == key), None)
    if item is None:
        hits = [r for r in kit.only_dicts(rows) if key and key in str(r.get("activity", "")).lower()]
        if len(hits) > 1:   # ratings of one activity look alike, so the id decides which one goes
            shown = "; ".join(f"{r.get('activity')} {r.get('effect')} on {r.get('date')} [id={r.get('id')}]" for r in hits[-5:])
            raise ValueError(f"'{ref.strip()}' matches {len(hits)} ratings ({shown}). Use the id.")
        item = kit.resolve(rows, ref, "energy rating", "activity", "get_energy_audit")
    _storage().save_energy([r for r in rows if r is not item])
    return item


def _days(value: Any) -> int:
    if value is None or value == "":
        return DEFAULT_DAYS
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not MIN_DAYS <= value <= MAX_DAYS:
        raise ValueError(f"days must be a whole number from {MIN_DAYS} to {MAX_DAYS}.")
    return int(value)


def audit(days: int = DEFAULT_DAYS) -> Dict[str, Any]:
    """{"chargers", "drainers", "neutral", "once", "count"}; each activity row is
    {"activity", "avg", "n", "last"}. Only activities rated MIN_RATINGS times or
    more are ranked."""
    first = (clock.today() - timedelta(days=days - 1)).isoformat()
    groups: Dict[str, List[Dict[str, Any]]] = {}
    count = 0
    for r in kit.only_dicts(_load()):
        if valid(r) and first <= r["date"] <= clock.today_str():
            groups.setdefault(r["activity"].lower(), []).append(r)
            count += 1
    ranked, once = [], []
    for rows in groups.values():
        rows.sort(key=lambda r: r["date"])
        row = {"activity": rows[-1]["activity"], "avg": sum(r["effect"] for r in rows) / len(rows), "n": len(rows),
               "last": rows[-1]["date"]}
        (ranked if len(rows) >= MIN_RATINGS else once).append(row)
    chargers = sorted((r for r in ranked if r["avg"] > 0), key=lambda r: (-r["avg"], -r["n"], r["activity"].lower()))
    drainers = sorted((r for r in ranked if r["avg"] < 0), key=lambda r: (r["avg"], -r["n"], r["activity"].lower()))
    neutral = sorted((r for r in ranked if r["avg"] == 0), key=lambda r: r["activity"].lower())
    return {"chargers": chargers, "drainers": drainers, "neutral": neutral,
            "once": sorted(once, key=lambda r: r["activity"].lower()), "count": count}


def format_audit(a: Dict[str, Any], days: int) -> str:
    if not a["count"]:
        return (f"No energy ratings in the last {kit.plural(days, 'day')}. After an activity, rate it with "
                f"log_energy_activity, for example 'the team meeting drained me (-1)'.")
    line = lambda r: f"  - {r['activity']}: {r['avg']:+.1f} over {kit.plural(r['n'], 'rating')} (last {r['last']})"
    lines = [f"Energy audit, last {kit.plural(days, 'day')} ({kit.plural(a['count'], 'rating')}):"]
    if a["chargers"]:
        lines += ["Gives you energy:"] + [line(r) for r in a["chargers"][:8]]
    if a["drainers"]:
        lines += ["Takes energy:"] + [line(r) for r in a["drainers"][:8]]
    if a["neutral"]:
        lines.append("Neutral: " + ", ".join(r["activity"] for r in a["neutral"][:8]))
    if a["once"]:
        lines.append(f"Rated once so far (needs {MIN_RATINGS}): " + ", ".join(r["activity"] for r in a["once"][:8]))
    if a["drainers"] and a["chargers"]:
        lines.append(f"Idea: after '{a['drainers'][0]['activity']}', plan some '{a['chargers'][0]['activity']}'.")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "log_energy_activity":
            r = log(inp.get("activity"), inp.get("effect"), inp.get("date"), inp.get("note"))
            word = {-2: "drained", -1: "a bit drained", 0: "neutral", 1: "a bit charged", 2: "charged"}[r["effect"]]
            when = "" if r["date"] == clock.today_str() else f" on {r['date']}"
            return f"Noted: {r['activity']}{when} left you {word} ({r['effect']:+d}) [id={r['id']}]."
        if name == "get_energy_audit":
            days = _days(inp.get("days"))
            return format_audit(audit(days), days)
        if name == "delete_energy_entry":
            r = delete(inp.get("entry"))
            return f"Deleted the rating of {r['activity']} on {r.get('date')}."
    except (ValueError, TypeError) as e:
        verb = {"log_energy_activity": "Not logged", "get_energy_audit": "Cannot run the energy audit"}.get(name, "Not deleted")
        return f"{verb}: {e}"
    return f"Unknown energy audit tool: {name}"
