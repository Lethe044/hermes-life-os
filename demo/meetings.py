"""
Hermes Life OS - Meetings & Conversations
===========================================
Notes from a meeting, a 1:1 or a coffee, and what came out of it. Each action
item becomes real work in the planner:
- "Send the slides" becomes a task of yours (tagged "meeting"),
- "Ali: send the budget" or "@Ali send the budget" (a name from the meeting)
  becomes something you are waiting for from Ali.
People in the meeting who are saved in your people list get the contact logged.

`prepare_meeting` gathers everything open with one person before you meet
again: action items from earlier meetings that are still open, what you are
waiting for from them, your open tasks that mention them, money between you
(debts and shared expense groups), your notes about them, an upcoming birthday
and how the last meetings went.

Stored in meetings.json as {"id", "title", "date", "people", "notes",
"actions", "created"} dicts; an action is {"text", "kind", "who", "ref"} with
`kind` task or waiting and `ref` the id of the task or waiting item. Deleting
a meeting keeps those tasks and waiting items. No network call is made.
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

MAX_ITEMS = 2000
MAX_TITLE = 80
MAX_NOTES = 2000
MAX_PEOPLE = 20
MAX_ACTIONS = 20
MAX_ACTION = 160
DEFAULT_DAYS = 90
MAX_DAYS = 3650
_ASSIGNED = re.compile(r"^@?([^:@]{1,40})\s*:\s*(.+)$")
_AT = re.compile(r"^@(\S+)\s+(.+)$")


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_meetings(), lambda r: _storage().save_meetings(r))


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("title"), str) or not row["title"].strip():
        return False
    if not isinstance(row.get("people"), list) or not all(isinstance(p, str) for p in row["people"]):
        return False
    if row.get("actions") is not None and not isinstance(row.get("actions"), list):
        return False
    try:
        clock.parse_day(row.get("date"))
    except ValueError:
        return False
    return True


def _names(value: Any) -> List[str]:
    if value in (None, "", []):
        return []
    if isinstance(value, str):
        value = value.replace(";", ",").replace(" and ", ",").split(",")
    if not isinstance(value, list):
        raise ValueError("people must be a list of names.")
    out: List[str] = []
    for v in value:
        if isinstance(v, str) and not v.strip():
            continue
        name = kit.clean_text(v, "person", 60)
        if name.lower() not in (o.lower() for o in out):
            out.append(name)
    if len(out) > MAX_PEOPLE:
        raise ValueError(f"at most {MAX_PEOPLE} people per meeting.")
    return out


def _actions(value: Any) -> List[str]:
    if value in (None, "", []):
        return []
    if isinstance(value, str):
        value = [v for v in value.split("\n")]
    if not isinstance(value, list):
        raise ValueError("actions must be a list of short texts.")
    out = []
    for v in value:
        if isinstance(v, str) and not v.strip(" -*\t"):
            continue
        out.append(kit.clean_text(v.strip(" -*\t") if isinstance(v, str) else v, "action", MAX_ACTION))
    if len(out) > MAX_ACTIONS:
        raise ValueError(f"at most {MAX_ACTIONS} action items per meeting.")
    return out


def split_action(text: str, people: List[str]) -> Dict[str, Any]:
    """{"who", "text"}: who is a meeting person when the action is assigned to them, else None (yours)."""
    for pattern in (_ASSIGNED, _AT):
        m = pattern.match(text)
        if m:
            name = m.group(1).strip()
            hit = [p for p in people if p.lower() == name.lower()] or \
                  [p for p in people if p.lower().split()[0] == name.lower()]
            if name.lower() in ("me", "i"):
                return {"who": None, "text": m.group(2).strip()}
            if len(hit) == 1:
                return {"who": hit[0], "text": m.group(2).strip()}
    return {"who": None, "text": text}


# ------------------------------------------------------------------ operations

def log_meeting(title: Any, people: Any = None, notes: Any = None, actions: Any = None, date: Any = None) -> Dict[str, Any]:
    import people as people_mod
    import tasks
    import waiting
    clean = kit.clean_text(title, "title", MAX_TITLE)
    names = _names(people)
    day = clock.resolve_entry_date(date)
    if not isinstance(notes, (str, type(None))):
        raise ValueError("notes must be text.")
    text = (notes or "").strip()   # line breaks are part of meeting notes
    if len(text) > MAX_NOTES:
        raise ValueError(f"notes can be at most {MAX_NOTES} characters.")
    items = _actions(actions)
    rows = _load()
    if len(rows) >= MAX_ITEMS:
        raise ValueError(f"you already have {MAX_ITEMS} meetings; delete some old ones first.")
    made: List[Dict[str, Any]] = []
    problems: List[str] = []
    for a in items:
        part = split_action(a, names)
        try:
            if part["who"]:
                w = waiting.add_item(part["text"], part["who"], None, f"From the meeting '{clean}' on {day}")
                made.append({"text": part["text"], "kind": "waiting", "who": part["who"], "ref": w["id"]})
            else:
                t = tasks.add_task(part["text"], None, None, ["meeting"], None, f"From the meeting '{clean}' on {day}")
                made.append({"text": part["text"], "kind": "task", "who": None, "ref": t.get("id")})
        except ValueError as e:
            problems.append(f"'{a}': {e}")
    contacted = []
    for n in names:
        try:
            match = [p for p in people_mod._rows(people_mod._load()) if str(p.get("name", "")).lower() == n.lower()]
            if len(match) == 1:
                people_mod.log_contact(match[0]["id"], day, f"Meeting: {clean}")
                contacted.append(match[0]["name"])
        except ValueError:
            pass
    row = {"id": kit.new_id(), "title": clean, "date": day, "people": names, "notes": text, "actions": made,
           "created": clock.today_str()}
    rows = _load()   # tasks and contacts were saved meanwhile; reload before saving
    rows.append(row)
    _storage().save_meetings(rows)
    return {"meeting": row, "contacted": contacted, "problems": problems}


def delete(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "meeting", "title", "get_meetings")
    _storage().save_meetings([r for r in rows if r is not row])
    return row


# ------------------------------------------------------------------ action state

def _task_index() -> Dict[str, Dict[str, Any]]:
    try:
        import tasks
        return {str(t.get("id")): t for t in tasks._rows(tasks._load())}
    except Exception:  # noqa: BLE001
        return {}


def _waiting_index() -> Dict[str, Dict[str, Any]]:
    try:
        import waiting
        return {str(w.get("id")): w for w in kit.only_dicts(waiting._load())}
    except Exception:  # noqa: BLE001
        return {}


def action_state(a: Dict[str, Any], tasks_by_id: Dict[str, Any], waiting_by_id: Dict[str, Any]) -> str:
    """open / done / gone (the task or waiting item was deleted)."""
    src = (tasks_by_id if a.get("kind") == "task" else waiting_by_id).get(str(a.get("ref")))
    if src is None:
        return "gone"
    return "done" if src.get("done") else "open"


def meetings(person: Optional[str] = None, query: Optional[str] = None, days: int = DEFAULT_DAYS) -> List[Dict[str, Any]]:
    first = (clock.today() - timedelta(days=days - 1)).isoformat()
    rows = [r for r in kit.only_dicts(_load()) if valid(r) and r["date"] >= first]
    if person:
        key = person.lower()
        rows = [r for r in rows if any(key == p.lower() or key == p.lower().split()[0] for p in r["people"])]
    if query:
        words = query.lower().split()
        rows = [r for r in rows if all(w in f"{r['title']} {r.get('notes') or ''} "
                                            f"{' '.join(str(a.get('text')) for a in r.get('actions') or [] if isinstance(a, dict))}".lower()
                                       for w in words)]
    return sorted(rows, key=lambda r: (r["date"], str(r.get("created"))), reverse=True)


# ------------------------------------------------------------------ prepare

def _person_name(ref: Any) -> Dict[str, Any]:
    """{"name", "person"}: a saved person when one matches, else the name as given."""
    import people as people_mod
    name = kit.clean_text(ref, "person", 60)
    try:
        p = people_mod._resolve(people_mod._load(), name)
        return {"name": p["name"], "person": p}
    except ValueError as e:
        if re.search(r"matches \d+ people", str(e)):   # an ambiguous saved name must be made precise
            raise
        # not saved: use the spelling from earlier meetings when there is one
        seen = [n for r in kit.only_dicts(_load()) if valid(r) for n in r["people"] if n.lower() == name.lower()]
        return {"name": seen[-1] if seen else name, "person": None}


def prepare(ref: Any) -> Dict[str, Any]:
    who = _person_name(ref)
    name, person = who["name"], who["person"]
    key = name.lower()
    first = key.split()[0]
    tasks_by_id, waiting_by_id = _task_index(), _waiting_index()
    past = meetings(name, days=MAX_DAYS)
    open_actions = []
    for m in past:
        for a in m.get("actions") or []:
            mine_or_theirs = a.get("kind") == "task" or str(a.get("who") or "").lower() in (key, first) \
                if isinstance(a, dict) else False
            if mine_or_theirs and action_state(a, tasks_by_id, waiting_by_id) == "open":
                open_actions.append({"meeting": m, "action": a})
    linked = {str(x["action"].get("ref")) for x in open_actions}
    waiting_more = [w for w in waiting_by_id.values() if not w.get("done") and str(w.get("id")) not in linked
                    and str(w.get("who") or "").lower() in (key, first) and isinstance(w.get("what"), str)]
    pattern = re.compile(r"\b" + re.escape(first) + r"\b", re.IGNORECASE)
    tasks_more = [t for t in tasks_by_id.values() if not t.get("done") and str(t.get("id")) not in linked
                  and isinstance(t.get("text"), str) and pattern.search(t["text"])]
    money: List[str] = []
    try:
        import debts
        for d in debts._rows(debts._load()):
            if str(d.get("who", "")).lower() in (key, first) and not d.get("settled") and debts.remaining(d) > 0:
                amt = debts.fmt(debts.remaining(d))
                money.append(f"you owe {d['who']} {amt}" if d.get("direction") == "owe" else f"{d['who']} owes you {amt}")
    except Exception:  # noqa: BLE001
        pass
    try:
        import groups
        money += groups.with_person(name) or (groups.with_person(first.capitalize()) if first != key else [])
    except Exception:  # noqa: BLE001
        pass
    birthday = None
    if person is not None:
        try:
            import people as people_mod
            nb = people_mod.next_birthday(person)
            if nb and nb.get("in_days", 99) <= 30:
                birthday = nb
        except Exception:  # noqa: BLE001
            pass
    return {"name": name, "person": person, "meetings": past, "open_actions": open_actions, "waiting": waiting_more,
            "tasks": tasks_more, "money": money, "birthday": birthday}


def format_prepare(p: Dict[str, Any]) -> str:
    name = p["name"]
    lines = [f"Before you meet {name}:"]
    person = p["person"]
    if person is not None:
        last = person.get("last_contact")
        if last:
            lines.append(f"Last in touch: {last} ({kit.when_text(-(clock.today() - clock.parse_day(last)).days)}).")
        if person.get("notes"):
            lines.append(f"Your notes: {person['notes']}")
    if p["birthday"]:
        b = p["birthday"]
        lines.append(f"Birthday {'today' if b['in_days'] == 0 else kit.when_text(b['in_days'])} ({b.get('date')})"
                     + (f", turning {b['turning']}" if b.get("turning") else "") + ".")
    if p["open_actions"]:
        lines.append("Still open from earlier meetings:")
        for x in p["open_actions"][:10]:
            a, m = x["action"], x["meeting"]
            owner = "you" if a.get("kind") == "task" else a.get("who")
            lines.append(f"- {a.get('text')} ({owner}; from '{m['title']}', {m['date']})")
    if p["waiting"]:
        lines.append(f"You are waiting for from {name}: " + "; ".join(f"{w['what']} (since {w.get('asked')})" for w in p["waiting"][:5]))
    if p["tasks"]:
        lines.append(f"Your open tasks mentioning {name.split()[0]}: " + "; ".join(t["text"] for t in p["tasks"][:5]))
    if p["money"]:
        lines.append("Money: " + "; ".join(p["money"]))
    if p["meetings"]:
        lines.append(f"Last {kit.plural(min(3, len(p['meetings'])), 'meeting')}:")
        for m in p["meetings"][:3]:
            gist = (m.get("notes") or "").replace("\n", " ")
            gist = gist if len(gist) <= 120 else gist[:117] + "..."
            lines.append(f"- {m['date']} {m['title']}" + (f": {gist}" if gist else ""))
    if len(lines) == 1:
        lines.append(f"Nothing open with {name}, and no earlier meetings. A fresh start.")
    else:
        topics = len(p["open_actions"]) + len(p["waiting"]) + len(p["tasks"]) + len(p["money"])
        if topics:
            lines.append(f"{kit.plural(topics, 'thing')} to bring up. Log the meeting afterwards with log_meeting.")
    return "\n".join(lines)


def format_meeting(r: Dict[str, Any], tasks_by_id: Dict[str, Any], waiting_by_id: Dict[str, Any], full: bool = False) -> str:
    who = f" with {', '.join(r['people'])}" if r["people"] else ""
    acts = [a for a in r.get("actions") or [] if isinstance(a, dict)]
    states = [action_state(a, tasks_by_id, waiting_by_id) for a in acts]
    progress = f", actions {states.count('done')}/{len(acts)} done" if acts else ""
    lines = [f"{r['date']} {r['title']}{who}{progress} [id={r.get('id')}]"]
    if full and r.get("notes"):
        notes = r["notes"] if len(r["notes"]) <= 300 else r["notes"][:297] + "..."
        lines.append("    " + notes.replace("\n", "\n    "))
    if full:
        for a, st in zip(acts, states):
            owner = "you" if a.get("kind") == "task" else a.get("who")
            lines.append(f"    [{'x' if st == 'done' else ' '}] {a.get('text')} ({owner}{', deleted' if st == 'gone' else ''})")
    return "\n".join(lines)


def timeline_events(first: str, last: str) -> List[Any]:
    return [(r["date"], "meetings", f"Met {', '.join(r['people']) or 'someone'}: {r['title']}")
            for r in kit.only_dicts(_load()) if valid(r) and first <= r["date"] <= last]


def week_count() -> int:
    first = (clock.today() - timedelta(days=6)).isoformat()
    return sum(1 for r in kit.only_dicts(_load()) if valid(r) and first <= r["date"] <= clock.today_str())


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "log_meeting":
            res = log_meeting(inp.get("title"), inp.get("people"), inp.get("notes"), inp.get("actions"), inp.get("date"))
            m = res["meeting"]
            out = [f"Meeting saved: {m['date']} {m['title']}" + (f" with {', '.join(m['people'])}" if m["people"] else "")
                   + f" [id={m['id']}]."]
            mine = [a for a in m["actions"] if a["kind"] == "task"]
            theirs = [a for a in m["actions"] if a["kind"] == "waiting"]
            if mine:
                out.append(f"Your tasks: {'; '.join(a['text'] for a in mine)}.")
            if theirs:
                out.append("Waiting for: " + "; ".join(f"{a['who']}: {a['text']}" for a in theirs) + ".")
            if res["contacted"]:
                out.append(f"Contact logged with {', '.join(res['contacted'])}.")
            if res["problems"]:
                out.append("Not added: " + "; ".join(res["problems"]))
            return "\n".join(out)
        if name == "get_meetings":
            days = inp.get("days")
            if days in (None, ""):
                days = DEFAULT_DAYS
            if isinstance(days, bool) or not isinstance(days, (int, float)) or days != int(days) or not 1 <= days <= MAX_DAYS:
                raise ValueError(f"days must be a whole number from 1 to {MAX_DAYS}.")
            for k in ("person", "query"):
                if inp.get(k) is not None and not isinstance(inp.get(k), str):
                    raise ValueError(f"{k} must be text.")
            person = (inp.get("person") or "").strip() or None
            rows = meetings(person, (inp.get("query") or "").strip() or None, int(days))
            if not rows:
                scope = f" with {person}" if person else ""
                return f"No meetings{scope} in the last {kit.plural(int(days), 'day')}. Log one with log_meeting."
            t, w = _task_index(), _waiting_index()
            full = len(rows) <= 5
            shown = "\n".join(format_meeting(r, t, w, full) for r in rows[:30])
            more = f"\n... and {len(rows) - 30} more" if len(rows) > 30 else ""
            return f"{kit.plural(len(rows), 'meeting')}:\n{shown}{more}"
        if name == "prepare_meeting":
            return format_prepare(prepare(inp.get("person")))
        if name == "delete_meeting":
            r = delete(inp.get("meeting"))
            return f"Deleted the meeting '{r.get('title')}'. Its tasks and waiting items stay."
    except (ValueError, TypeError) as e:
        verb = {"log_meeting": "Meeting not saved", "get_meetings": "Cannot list meetings",
                "prepare_meeting": "Cannot prepare"}.get(name, "Meeting not deleted")
        return f"{verb}: {e}"
    return f"Unknown meeting tool: {name}"
