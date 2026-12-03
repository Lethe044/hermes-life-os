"""
Hermes Life OS - Where Things Are
===================================
Remembers where you put something ("passport: blue folder, top drawer") and
who has what you lent out. Saving a new place keeps the earlier ones, so a
thing that is not where it should be can be looked for in the old spots.

Stored in belongings.json as {"id", "name", "place", "updated", "lent_to",
"lent_on", "back_by", "history"} dicts; `history` holds up to 10 earlier
places and loans as {"date", "what"}. No network call is made by this module.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

MAX_ITEMS = 1000
MAX_NAME = 60
MAX_PLACE = 120
MAX_WHO = 60
MAX_HISTORY = 10
FILTERS = ("all", "lent", "overdue")


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_belongings(), lambda r: _storage().save_belongings(r))


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("name"), str) or not row["name"].strip():
        return False
    if any(row.get(k) is not None and not isinstance(row.get(k), str) for k in ("place", "lent_to")):
        return False
    for key in ("lent_on", "back_by"):
        if row.get(key) is not None:
            try:
                clock.parse_day(row[key])
            except ValueError:
                return False
    return True


def _rows() -> List[Dict[str, Any]]:
    return [r for r in kit.only_dicts(_load()) if valid(r)]


def _exact(rows: List[Any], name: str) -> Optional[Dict[str, Any]]:
    return next((r for r in kit.only_dicts(rows) if str(r.get("name", "")).lower() == name.lower()), None)


def _remember(item: Dict[str, Any], what: str) -> None:
    history = item.get("history") if isinstance(item.get("history"), list) else []
    item["history"] = (history + [{"date": clock.today_str(), "what": what}])[-MAX_HISTORY:]


def _new(rows: List[Any], name: str) -> Dict[str, Any]:
    if len(rows) >= MAX_ITEMS:
        raise ValueError(f"you already track {MAX_ITEMS} things.")
    item = {"id": kit.new_id(), "name": name, "place": "", "updated": clock.today_str(), "lent_to": None,
            "lent_on": None, "back_by": None, "history": []}
    rows.append(item)
    return item


# ------------------------------------------------------------------ operations

def save_location(item: Any, place: Any) -> Dict[str, Any]:
    """Create or move a thing. Only an exact name (any case) updates an existing one,
    so "key" can never overwrite "car key". Saving a place ends a loan."""
    name = kit.clean_text(item, "item", MAX_NAME)
    where = kit.clean_text(place, "place", MAX_PLACE)
    rows = _load()
    row = _exact(rows, name) or next((r for r in kit.only_dicts(rows) if str(r.get("id", "")).lower() == name.lower()), None)
    created = row is None
    if row is None:
        row = _new(rows, name)
    was_with = row.get("lent_to")
    old = row.get("place")
    if old and old != where:
        _remember(row, old)
    row.update(place=where, updated=clock.today_str(), lent_to=None, lent_on=None, back_by=None)
    _storage().save_belongings(rows)
    return {"item": row, "created": created, "old": old if old != where else "", "was_with": was_with}


def lend(item: Any, to: Any, back_by: Any = None) -> Dict[str, Any]:
    who = kit.clean_text(to, "person", MAX_WHO)
    due = None
    if back_by not in (None, ""):
        import tasks
        due = tasks.parse_due(back_by)
        if due and due < clock.today_str():
            raise ValueError("back_by cannot be in the past.")
    rows = _load()
    ref = kit.clean_text(item, "item", MAX_NAME)
    row = _exact(rows, ref) or next((r for r in kit.only_dicts(rows) if str(r.get("id", "")).lower() == ref.lower()), None)
    if row is None:
        near = [str(r.get("name")) for r in kit.only_dicts(rows) if ref.lower() in str(r.get("name", "")).lower()]
        if near:
            raise ValueError(f"there is no thing called exactly '{ref}'. Did you mean {', '.join(near[:5])}? "
                             f"Use the full name or the id.")
        row = _new(rows, ref)
    if row.get("lent_to"):
        raise ValueError(f"'{row['name']}' is already with {row['lent_to']}. Use return_item first.")
    row.update(lent_to=who, lent_on=clock.today_str(), back_by=due, updated=clock.today_str())
    _storage().save_belongings(rows)
    return row


def give_back(ref: Any, place: Any = None) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "item", "name", "get_belongings")
    if not row.get("lent_to"):
        raise ValueError(f"'{row.get('name')}' is not lent to anyone.")
    where = kit.clean_text(place, "place", MAX_PLACE, required=False)
    _remember(row, f"lent to {row['lent_to']} since {row.get('lent_on') or '?'}")
    who = row["lent_to"]
    if where:
        row["place"] = where
    row.update(lent_to=None, lent_on=None, back_by=None, updated=clock.today_str())
    _storage().save_belongings(rows)
    return {"item": row, "from": who}


def delete(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "item", "name", "get_belongings")
    _storage().save_belongings([r for r in rows if r is not row])
    return row


# ------------------------------------------------------------------ reporting

def search(query: Any) -> List[Dict[str, Any]]:
    """Things whose name, place or borrower holds every word of the query."""
    words = kit.clean_text(query, "item", MAX_NAME).lower().split()
    rows = _rows()
    exact = [r for r in rows if str(r.get("id", "")).lower() == " ".join(words) or r["name"].lower() == " ".join(words)]
    if exact:
        return exact
    return [r for r in rows
            if all(w in f"{r['name']} {r.get('place') or ''} {r.get('lent_to') or ''}".lower() for w in words)]


def listing(which: str = "all") -> List[Dict[str, Any]]:
    rows = sorted(_rows(), key=lambda r: r["name"].lower())
    if which == "lent":
        return sorted((r for r in rows if r.get("lent_to")), key=lambda r: str(r.get("back_by") or "9999"))
    if which == "overdue":
        today = clock.today_str()
        return sorted((r for r in rows if r.get("lent_to") and r.get("back_by") and r["back_by"] < today),
                      key=lambda r: r["back_by"])
    return rows


def nudges(max_items: int = 1) -> List[str]:
    return [f"{r['lent_to']} still has your {r['name']} (due back {r['back_by']})." for r in listing("overdue")[:max_items]]


def agenda_lines() -> List[str]:
    today = clock.today_str()
    return [f"{r['name']} with {r['lent_to']} (due back {'today' if r['back_by'] == today else r['back_by']})"
            for r in listing("lent") if r.get("back_by") and r["back_by"] <= today][:5]


# ------------------------------------------------------------------ formatting

def format_item(r: Dict[str, Any], history: bool = False) -> str:
    if r.get("lent_to"):
        due = ""
        if r.get("back_by"):
            late = " - overdue" if r["back_by"] < clock.today_str() else ""
            due = f", back by {r['back_by']}{late}"
        text = f"{r['name']}: with {r['lent_to']} since {r.get('lent_on') or '?'}{due}"
        if r.get("place"):
            text += f" (lives in: {r['place']})"
    else:
        text = f"{r['name']}: {r.get('place') or 'place not saved'} (as of {r.get('updated', '?')})"
    text += f" [id={r.get('id', '?')}]"
    if history and isinstance(r.get("history"), list):
        past = [f"{h.get('what')} (until {h.get('date')})" for h in reversed(r["history"]) if isinstance(h, dict)][:3]
        if past:
            text += "\n  Before: " + "; ".join(past)
    return text


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "save_item_location":
            r = save_location(inp.get("item"), inp.get("place"))
            item = r["item"]
            extra = f" (was: {r['old']})" if r["old"] else ""
            if r["was_with"]:
                extra += f" - marked as back from {r['was_with']}"
            return f"{'Saved' if r['created'] else 'Updated'}: {item['name']} is in {item['place']}{extra}."
        if name == "find_item":
            hits = search(inp.get("item"))
            if not hits:
                return f"Nothing saved matches '{str(inp.get('item')).strip()}'. Save it with save_item_location."
            shown = "\n".join(f"- {format_item(r, history=True)}" for r in hits[:10])
            more = f"\n... and {len(hits) - 10} more" if len(hits) > 10 else ""
            return shown + more
        if name == "get_belongings":
            which = str(inp.get("filter") or "all").strip().lower()
            if which not in FILTERS:
                raise ValueError(f"filter must be one of {', '.join(FILTERS)}.")
            rows = listing(which)
            if not rows:
                return {"all": "No things saved yet. Use save_item_location, for example 'passport is in the blue folder'.",
                        "lent": "Nothing is lent out.", "overdue": "Nothing is overdue."}[which]
            more = f"\n... and {len(rows) - 50} more (use find_item)" if len(rows) > 50 else ""
            return f"{kit.plural(len(rows), 'thing')}:\n" + "\n".join(f"- {format_item(r)}" for r in rows[:50]) + more
        if name == "lend_item":
            return "Lent: " + format_item(lend(inp.get("item"), inp.get("to"), inp.get("back_by")))
        if name == "return_item":
            r = give_back(inp.get("item"), inp.get("place"))
            where = f" It is in {r['item']['place']}." if r["item"].get("place") else " Say where it went with save_item_location."
            return f"{r['item']['name']} is back from {r['from']}.{where}"
        if name == "delete_belonging":
            return f"Deleted {delete(inp.get('item')).get('name')} from your saved things."
    except (ValueError, TypeError) as e:
        verb = {"save_item_location": "Not saved", "find_item": "Cannot search", "get_belongings": "Cannot list",
                "lend_item": "Not lent", "return_item": "Not returned"}.get(name, "Not deleted")
        return f"{verb}: {e}"
    return f"Unknown belongings tool: {name}"
