"""
Hermes Life OS - Life List
============================
The things you want to do in your life, not this week: see the northern
lights, learn to sail, run a marathon, take mum to Japan. Each one can have a
category and a year you would like it to happen by. Ticking one off asks for
the story (a line or two about how it went), writes it to the wins journal and
shows it in the year review and the life timeline.

`suggest_life_list_item` picks one to work toward now: something you wanted by
this year first, then by next year, then what has waited longest, with the
first steps that would make it real (a task, a savings goal, a trip).

Stored in lifelist.json as {"id", "text", "category", "by_year", "added",
"done", "done_on", "story"} dicts. No network call is made by this module.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

MAX_ITEMS = 500
MAX_TEXT = 120
MAX_CATEGORY = 30
MAX_STORY = 500
FILTERS = ("open", "done", "all")


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_lifelist(), lambda r: _storage().save_lifelist(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("text"), str) or not row["text"].strip():
        return False
    by = row.get("by_year")
    if by is not None and (not _number(by) or by != int(by) or not 1900 <= by <= 9999):
        return False
    if row.get("done"):
        try:
            clock.parse_day(row.get("done_on"))
        except ValueError:
            return False
    return True


def _year(value: Any) -> Optional[int]:
    if value in (None, "", 0):
        return None
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    this = clock.today().year
    if not _number(value) or value != int(value) or not this <= value <= this + 100:
        raise ValueError(f"by_year must be a year from {this} to {this + 100}.")
    return int(value)


def _category(value: Any) -> str:
    return kit.clean_text(value, "category", MAX_CATEGORY, required=False).lower()


def items(which: str = "open") -> List[Dict[str, Any]]:
    rows = [r for r in kit.only_dicts(_load()) if valid(r)]
    if which == "open":
        rows = [r for r in rows if not r.get("done")]
        return sorted(rows, key=lambda r: (r.get("by_year") or 9999, str(r.get("added")), r["text"].lower()))
    if which == "done":
        return sorted((r for r in rows if r.get("done")), key=lambda r: str(r.get("done_on")), reverse=True)
    return items("open") + items("done")


# ------------------------------------------------------------------ operations

def add(text: Any, category: Any = None, by_year: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(text, "item", MAX_TEXT)
    row = {"id": kit.new_id(), "text": clean, "category": _category(category), "by_year": _year(by_year),
           "added": clock.today_str(), "done": False, "done_on": None, "story": ""}
    rows = _load()
    if len(rows) >= MAX_ITEMS:
        raise ValueError(f"your life list already holds {MAX_ITEMS} items.")
    if any(str(r.get("text", "")).lower() == clean.lower() for r in kit.only_dicts(rows)):
        raise ValueError(f"'{clean}' is already on your life list.")
    rows.append(row)
    _storage().save_lifelist(rows)
    return row


def complete(ref: Any, story: Any = None, date: Any = None, win: bool = True) -> Dict[str, Any]:
    text = kit.clean_text(story, "story", MAX_STORY, required=False)
    day = clock.resolve_entry_date(date) if date not in (None, "") else clock.today_str()
    rows = _load()
    row = kit.resolve([r for r in kit.only_dicts(rows) if not r.get("done")] or rows, ref, "life list item", "text",
                      "get_life_list")
    if row.get("done"):
        raise ValueError(f"'{row.get('text')}' is already ticked off ({row.get('done_on')}).")
    row.update(done=True, done_on=day, story=text)
    _storage().save_lifelist(rows)
    logged = None
    if win:
        try:
            import wins
            logged = wins.log_win(f"Life list: {row['text']}"[:wins.MAX_TEXT], ["lifelist"], day)["text"]
        except Exception:  # noqa: BLE001 - the wins journal is a bonus, never a reason to fail
            logged = None
    return {"row": row, "win": logged}


def update(ref: Any, fields: Any) -> Dict[str, Any]:
    kit.check_fields(fields, ("text", "category", "by_year", "story", "done"))
    rows = _load()
    row = kit.resolve(rows, ref, "life list item", "text", "get_life_list")
    changes: Dict[str, Any] = {}
    if "text" in fields:
        t = kit.clean_text(fields["text"], "item", MAX_TEXT)
        if any(r is not row and str(r.get("text", "")).lower() == t.lower() for r in kit.only_dicts(rows)):
            raise ValueError(f"'{t}' is already on your life list.")
        changes["text"] = t
    if "category" in fields:
        changes["category"] = _category(fields["category"])
    if "by_year" in fields:
        changes["by_year"] = _year(fields["by_year"])
    if "story" in fields:
        changes["story"] = kit.clean_text(fields["story"], "story", MAX_STORY, required=False)
    if "done" in fields:
        if fields["done"] is not False:
            raise ValueError("done can only be set to false here (to reopen); use complete_life_list_item to tick one off.")
        changes.update(done=False, done_on=None)
    row.update(changes)
    _storage().save_lifelist(rows)
    return row


def delete(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "life list item", "text", "get_life_list")
    _storage().save_lifelist([r for r in rows if r is not row])
    return row


# ------------------------------------------------------------------ suggestion

def suggest() -> Optional[Dict[str, Any]]:
    """The open item to work toward now: by this year, then next year, then the oldest."""
    pool = items("open")
    if not pool:
        return None
    this = clock.today().year
    for wanted in (this, this + 1):
        hit = [r for r in pool if r.get("by_year") == wanted]
        if hit:
            return hit[0]
    overdue = [r for r in pool if r.get("by_year") and r["by_year"] < this]
    if overdue:
        return overdue[0]
    undated = sorted((r for r in pool if not r.get("by_year")), key=lambda r: str(r.get("added")))
    return undated[0] if undated else pool[0]


def first_steps(r: Dict[str, Any]) -> List[str]:
    text = r["text"].lower()
    steps = [f"add_task(text='First step toward: {r['text'][:60]}', due='saturday')"]
    if any(w in text for w in ("trip", "travel", "visit", "see ", "go to", "japan", "lights", "abroad", "fly")):
        steps.append(f"add_trip(name={r['text'][:40]!r}, ...) to give it dates and a packing list")
    if any(w in text for w in ("buy", "trip", "travel", "visit", "course", "learn", "car", "house", "fly", "japan")):
        steps.append(f"add_savings_goal(name={r['text'][:40]!r}, target=...) to save for it")
    if any(w in text for w in ("learn", "play", "speak", "run", "swim", "sail", "paint", "draw", "marathon")):
        steps.append(f"add_skill(name=..., weekly_minutes=...) to practise toward it")
    return steps


# ------------------------------------------------------------------ other modules

def done_in(year: int) -> List[str]:
    return [r["text"] for r in items("done") if str(r.get("done_on", ""))[:4] == str(year)]


def timeline_events(first: str, last: str) -> List[Any]:
    return [(r["done_on"], "lifelist", f"Ticked off the life list: {r['text']}") for r in items("done")
            if first <= r["done_on"] <= last]


# ------------------------------------------------------------------ formatting

def format_item(r: Dict[str, Any]) -> str:
    cat = f" ({r['category']})" if r.get("category") else ""
    if r.get("done"):
        story = f" - {r['story']}" if r.get("story") else ""
        return f"[x] {r['text']}{cat}, done {r['done_on']}{story} [id={r.get('id')}]"
    by = ""
    if r.get("by_year"):
        this = clock.today().year
        by = f", by {r['by_year']}" + (" (this year)" if r["by_year"] == this else " (past its year)" if r["by_year"] < this else "")
    return f"[ ] {r['text']}{cat}{by} [id={r.get('id')}]"


def format_list(which: str) -> str:
    rows = items(which)
    done = len(items("done"))
    total = len(items("all"))
    if not rows:
        return {"open": "Nothing open on your life list." + ("" if done else " Add a dream with add_to_life_list."),
                "done": "Nothing ticked off yet.", "all": "Your life list is empty. Add a dream with add_to_life_list."}[which]
    head = f"Life list: {done} of {total} done"
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(r.get("category") or "", []).append(r)
    lines = [head + ":"]
    for cat in sorted(groups, key=lambda c: (c == "", c)):
        if len(groups) > 1:
            lines.append(f"{cat.capitalize() or 'Other'}:")
        lines += [f"- {format_item(r)}" for r in groups[cat]]
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "add_to_life_list":
            r = add(inp.get("text"), inp.get("category"), inp.get("by_year"))
            return f"On your life list: {format_item(r)}. {kit.plural(len(items('open')), 'dream')} open."
        if name == "get_life_list":
            which = str(inp.get("filter") or "open").strip().lower()
            if which not in FILTERS:
                raise ValueError(f"filter must be one of {', '.join(FILTERS)}.")
            return format_list(which)
        if name == "complete_life_list_item":
            win = str(inp.get("log_win", True)).strip().lower() not in ("false", "no", "0")
            res = complete(inp.get("item"), inp.get("story"), inp.get("date"), win)
            r = res["row"]
            out = f"Ticked off: {r['text']} ({r['done_on']})."
            if res["win"]:
                out += " Added to your wins."
            if not r.get("story"):
                out += " Add the story later with update_life_list_item(item, {'story': '...'})."
            return out + f" {len(items('done'))} of {len(items('all'))} done."
        if name == "update_life_list_item":
            return "Updated: " + format_item(update(inp.get("item"), inp.get("fields")))
        if name == "delete_life_list_item":
            return f"Removed from your life list: {delete(inp.get('item')).get('text')}."
        if name == "suggest_life_list_item":
            r = suggest()
            if r is None:
                return "Nothing open on your life list. Add a dream with add_to_life_list."
            why = ("you wanted it by this year" if r.get("by_year") == clock.today().year else
                   "you wanted it by next year" if r.get("by_year") == clock.today().year + 1 else
                   f"you wanted it by {r['by_year']}, which has passed" if r.get("by_year") else
                   f"it has waited since {r.get('added')}")
            steps = "\n".join(f"- {s}" for s in first_steps(r))
            return f"Work toward: {r['text']} ({why}) [id={r['id']}]\nFirst steps:\n{steps}"
    except (ValueError, TypeError) as e:
        verb = {"add_to_life_list": "Not added", "get_life_list": "Cannot show the life list",
                "complete_life_list_item": "Not ticked off", "suggest_life_list_item": "Cannot suggest"}.get(name, "Not changed")
        return f"{verb}: {e}"
    return f"Unknown life list tool: {name}"
