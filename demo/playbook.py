"""
Hermes Life OS - Personal Playbook
====================================
Principles you have learned the hard way ("never decide on a bad night's
sleep", "say no to meetings without an agenda"), kept short and searchable. A
lesson written once in a decision review or a weekly review is easily
forgotten; `harvest_lessons` collects the lessons from decisions you reviewed,
weekly reviews, year reviews and experiments you concluded, and shows the ones
not yet in the playbook with the call that adds each. The agenda shows one
principle a day, in turn.

Stored in principles.json as {"id", "text", "tags", "source", "created"}
dicts; `source` is where it came from ("decision:<id>", "week:<monday>",
"year:<year>", "experiment:<id>") or empty. No network call is made.
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any, Dict, List

import clock
import plannerkit as kit

MAX_ITEMS = 500
MAX_TEXT = 300
MAX_SOURCE = 40
DEFAULT_DAYS = 365
MIN_DAYS = 7
MAX_DAYS = 3650
MAX_SHOWN = 15


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_principles(), lambda r: _storage().save_principles(r))


def _norm(text: Any) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", str(text).lower()).split())


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("text"), str) or not row["text"].strip():
        return False
    tags = row.get("tags")
    return tags is None or (isinstance(tags, list) and all(isinstance(t, str) for t in tags))


def principles() -> List[Dict[str, Any]]:
    return [r for r in kit.only_dicts(_load()) if valid(r)]   # in the order they were added


def add(text: Any, tags: Any = None, source: Any = None) -> Dict[str, Any]:
    import tasks
    clean = kit.clean_text(text, "principle", MAX_TEXT)
    src = kit.clean_text(source, "source", MAX_SOURCE, required=False)
    rows = _load()
    if len(rows) >= MAX_ITEMS:
        raise ValueError(f"your playbook already holds {MAX_ITEMS} principles.")
    if any(_norm(r.get("text")) == _norm(clean) for r in kit.only_dicts(rows)):
        raise ValueError("that principle is already in your playbook.")
    row = {"id": kit.new_id(), "text": clean, "tags": tasks.parse_tags(tags), "source": src, "created": clock.today_str()}
    rows.append(row)
    _storage().save_principles(rows)
    return row


def delete(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "principle", "text", "get_playbook")
    _storage().save_principles([r for r in rows if r is not row])
    return row


def search(query: Any = None, tag: Any = None) -> List[Dict[str, Any]]:
    rows = principles()
    if isinstance(tag, str) and tag.strip():
        key = tag.strip().lstrip("#").lower()
        rows = [r for r in rows if key in (r.get("tags") or [])]
    if isinstance(query, str) and query.strip():
        words = _norm(query).split()
        rows = [r for r in rows if all(w in _norm(r["text"] + " " + " ".join(r.get("tags") or [])) for w in words)]
    return rows


def of_the_day() -> Dict[str, Any] | None:
    rows = principles()
    return rows[clock.today().toordinal() % len(rows)] if rows else None


def agenda_lines() -> List[str]:
    p = of_the_day()
    return [p["text"]] if p else []


# ------------------------------------------------------------------ harvest

def _rows(loader: str) -> List[Dict[str, Any]]:
    try:
        return kit.only_dicts(getattr(_storage(), loader)())
    except Exception:  # noqa: BLE001
        return []


def lessons(days: int = DEFAULT_DAYS) -> List[Dict[str, Any]]:
    """[{"source", "date", "text", "label"}] newest first, from the last `days` days."""
    first = (clock.today() - timedelta(days=days - 1)).isoformat()
    found: List[Dict[str, Any]] = []
    for r in _rows("load_decisions"):
        if isinstance(r.get("lessons"), str) and r["lessons"].strip():
            found.append({"source": f"decision:{r.get('id')}", "date": str(r.get("reviewed_on") or r.get("created") or ""),
                          "text": r["lessons"].strip(), "label": f"decision '{r.get('title', '?')}'"})
    for r in _rows("load_reviews"):
        if isinstance(r.get("lessons"), str) and r["lessons"].strip():
            found.append({"source": f"week:{r.get('week')}", "date": str(r.get("saved") or r.get("week") or ""),
                          "text": r["lessons"].strip(), "label": f"weekly review of {r.get('week')}"})
    for r in _rows("load_experiments"):
        res = r.get("result") if isinstance(r.get("result"), dict) else {}
        if r.get("status") == "done" and res.get("verdict") in ("better", "worse"):
            change = str(r.get("change") or r.get("name") or "the change")
            verb = "helps" if res["verdict"] == "better" else "does not help"
            found.append({"source": f"experiment:{r.get('id')}", "date": str(r.get("concluded") or ""),
                          "text": f"{change} {verb} my {r.get('metric', '?')}.",
                          "label": f"experiment '{r.get('name', '?')}' ({res['verdict']})"})
    try:
        import yearreview
        found += yearreview.lessons_for_harvest()
    except Exception:  # noqa: BLE001
        pass
    kept = principles()
    sources = {str(r.get("source")) for r in kept if r.get("source")}
    texts = {_norm(r["text"]) for r in kept}
    out = [x for x in found if x["date"][:10] >= first and x["source"] not in sources and _norm(x["text"]) not in texts]
    return sorted(out, key=lambda x: x["date"], reverse=True)


def format_harvest(rows: List[Dict[str, Any]], days: int) -> str:
    if not rows:
        return (f"No new lessons in the last {kit.plural(days, 'day')}. Lessons come from reviewed decisions, weekly and "
                f"year reviews and concluded experiments; anything already in your playbook is left out.")
    lines = [f"{kit.plural(len(rows), 'lesson')} not yet in your playbook (last {kit.plural(days, 'day')}):"]
    for x in rows[:MAX_SHOWN]:
        short = x["text"] if len(x["text"]) <= MAX_TEXT else x["text"][:MAX_TEXT - 3] + "..."
        lines.append(f"- {short} ({x['label']}, {x['date'][:10]})")
        lines.append(f"    Keep it: add_principle(text=<your wording>, source={x['source']!r})")
    if len(rows) > MAX_SHOWN:
        lines.append(f"... and {len(rows) - MAX_SHOWN} more")
    lines.append("A principle is best short and in your own words; one lesson can become one principle or none.")
    return "\n".join(lines)


def format_playbook(rows: List[Dict[str, Any]], filtered: bool) -> str:
    if not rows:
        return ("Nothing in your playbook matches." if filtered else
                "Your playbook is empty. Add a principle with add_principle, or find lessons with harvest_lessons.")
    lines = [f"Your playbook ({kit.plural(len(rows), 'principle')}):"]
    for i, r in enumerate(rows, 1):
        tags = f" #{' #'.join(r['tags'])}" if r.get("tags") else ""
        lines.append(f"{i}. {r['text']}{tags} [id={r.get('id')}]")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "add_principle":
            r = add(inp.get("text"), inp.get("tags"), inp.get("source"))
            return f"Added to your playbook: {r['text']} [id={r['id']}]. It now holds {kit.plural(len(principles()), 'principle')}."
        if name == "get_playbook":
            q, tag = inp.get("query"), inp.get("tag")
            for v, what in ((q, "query"), (tag, "tag")):
                if v is not None and not isinstance(v, str):
                    raise ValueError(f"{what} must be text.")
            return format_playbook(search(q, tag), bool((q or "").strip() or (tag or "").strip()))
        if name == "harvest_lessons":
            days = inp.get("days")
            if days in (None, ""):
                days = DEFAULT_DAYS
            if isinstance(days, bool) or not isinstance(days, (int, float)) or days != int(days) or not MIN_DAYS <= days <= MAX_DAYS:
                raise ValueError(f"days must be a whole number from {MIN_DAYS} to {MAX_DAYS}.")
            return format_harvest(lessons(int(days)), int(days))
        if name == "delete_principle":
            return f"Removed from your playbook: {delete(inp.get('principle'))['text']}."
    except (ValueError, TypeError) as e:
        verb = {"add_principle": "Principle not added", "get_playbook": "Cannot show the playbook",
                "harvest_lessons": "Cannot harvest lessons"}.get(name, "Principle not removed")
        return f"{verb}: {e}"
    return f"Unknown playbook tool: {name}"
