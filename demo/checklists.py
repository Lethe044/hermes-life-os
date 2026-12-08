"""
Hermes Life OS - Reusable Checklists
======================================
Checklists for the things you do again and again: "Before a trip", "Monthly
money close", "Leaving the house", "New laptop setup". A checklist is a
template; each time you use it you start a run that has its own ticks, so the
template stays clean. When every item of a run is ticked the run is finished
by itself. A checklist can say how often it should be run ("every 30 days");
Hermes then knows when it is due and says so in a nudge, the agenda, the week
ahead and the calendar export.

Stored in checklists.json as {"id", "name", "items", "every_days", "created",
"runs"} dicts. `items` is a list of texts; `every_days` is a whole number of
days or None. A run is {"id", "started", "finished", "done"} with `finished`
None while the run is open and `done` the ticked item texts (0-based item
indexes are read too). Only the last 50 runs of a checklist are kept. No network call is made by this module.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

MAX_CHECKLISTS = 100
MAX_NAME = 60
MAX_ITEM = 120
MAX_ITEMS = 60
MAX_RUNS = 50
MAX_EVERY = 366
LAST_RUNS_SHOWN = 5
_BULLET = re.compile(r"^\s*(?:[-*•]|\[[ xX]?\]|\d{1,2}[.)])\s+")
_RANGE = re.compile(r"^(\d{1,3})\s*-\s*(\d{1,3})$")
_FIELDS = ("name", "items", "every_days")


def _storage():
    import storage
    return storage


def _load() -> List[Any]:
    return kit.load_rows(lambda: _storage().load_checklists(), lambda r: _storage().save_checklists(r))


def _save(rows: List[Any]) -> None:
    _storage().save_checklists(rows)


def _day_ok(value: Any) -> bool:
    try:
        clock.parse_day(value)
        return True
    except (ValueError, TypeError):
        return False


def _int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _items_ok(items: Any) -> bool:
    return (isinstance(items, list) and 1 <= len(items) <= MAX_ITEMS
            and all(isinstance(i, str) and i.strip() for i in items))


def _every_ok(value: Any) -> bool:
    return value is None or (_int(value) and 1 <= value <= MAX_EVERY)


def valid(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    if not isinstance(row.get("name"), str) or not row["name"].strip():
        return False
    if not _items_ok(row.get("items")) or not _every_ok(row.get("every_days")):
        return False
    if not _day_ok(row.get("created")):
        return False
    return row.get("runs") is None or isinstance(row.get("runs"), list)


def repair_hint(row: Any) -> Optional[Tuple[str, str]]:
    if not isinstance(row, dict) or valid(row):
        return None
    ref = row.get("id")
    if not isinstance(row.get("name"), str) or not row["name"].strip():
        return ("the checklist has no name", f"update_checklist(checklist={ref!r}, fields={{'name': 'Before a trip'}})")
    if not _items_ok(row.get("items")):
        return (f"the items are not a list of 1 to {MAX_ITEMS} texts",
                f"update_checklist(checklist={ref!r}, fields={{'items': ['first item', 'second item']}})")
    if not _every_ok(row.get("every_days")):
        return (f"every_days {str(row.get('every_days'))[:20]!r} is not a whole number from 1 to {MAX_EVERY}",
                f"update_checklist(checklist={ref!r}, fields={{'every_days': ''}})")
    if not _day_ok(row.get("created")):
        return ("the created date cannot be read", f"delete_checklist(checklist={ref!r}) and create it again")
    return ("the runs are not a list", f"delete_checklist(checklist={ref!r}) and create it again")


# ------------------------------------------------------------------ runs

def runs(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The readable runs in stored order (junk entries skipped)."""
    out = []
    for r in row.get("runs") if isinstance(row.get("runs"), list) else []:
        if not isinstance(r, dict) or not _day_ok(r.get("started")):
            continue
        if r.get("finished") not in (None, "") and not _day_ok(r.get("finished")):
            continue
        out.append(r)
    return out


def open_run(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    live = [r for r in runs(row) if r.get("finished") in (None, "")]
    return live[-1] if live else None


def finished_runs(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    return sorted((r for r in runs(row) if r.get("finished") not in (None, "")),
                  key=lambda r: (str(r["finished"]), str(r["started"])))


def ticked(row: Dict[str, Any], run: Optional[Dict[str, Any]]) -> List[int]:
    """The 0-based positions of the template items ticked in `run`."""
    if not run:
        return []
    items = row["items"]
    lower = [i.lower() for i in items]
    hit = set()
    for d in run.get("done") if isinstance(run.get("done"), list) else []:
        if _int(d) and 0 <= d < len(items):
            hit.add(d)
        elif isinstance(d, str) and d.strip().lower() in lower:
            hit.add(lower.index(d.strip().lower()))
    return sorted(hit)


def _took(run: Dict[str, Any]) -> int:
    return max(0, (clock.parse_day(run["finished"]) - clock.parse_day(run["started"])).days)


def due_info(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """{"date", "days"} for a recurring checklist: the last finished run (or the
    day it was created) plus every_days; None without every_days."""
    if not row.get("every_days"):
        return None
    done = finished_runs(row)
    base = clock.parse_day(done[-1]["finished"] if done else row["created"])
    nxt = base + timedelta(days=row["every_days"])
    return {"date": nxt, "days": (nxt - clock.today()).days}


def due_text(days: int) -> str:
    if days == 0:
        return "due"
    if days > 0:
        return f"due in {kit.plural(days, 'day')}"
    return f"overdue {kit.plural(-days, 'day')}"


def checklists() -> List[Dict[str, Any]]:
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)), key=lambda r: r["name"].lower())


def _resolve(rows: List[Any], ref: Any) -> Dict[str, Any]:
    pool = kit.only_dicts(rows)
    if ref in (None, "") and len([r for r in pool if valid(r)]) == 1:
        return next(r for r in pool if valid(r))
    return kit.resolve(pool, ref, "checklist", "name", "get_checklist")


def _usable(rows: List[Any], ref: Any) -> Dict[str, Any]:
    row = _resolve(rows, ref)
    if not valid(row):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    return row


# ------------------------------------------------------------------ input

def _clean_items(value: Any) -> List[str]:
    if isinstance(value, str):
        raw = re.split(r"[\n;]", value)
    elif isinstance(value, list):
        raw = value
    else:
        raise ValueError("give the items as a list, or as one text with one item per line or separated by ';'.")
    out: List[str] = []
    seen = set()
    for piece in raw:
        if not isinstance(piece, str):
            raise ValueError("each item must be text.")
        text = " ".join(_BULLET.sub("", piece).split())
        if not text:
            continue
        if len(text) > MAX_ITEM:
            raise ValueError(f"an item can be at most {MAX_ITEM} characters ('{text[:30]}...').")
        if text.lower() not in seen:
            seen.add(text.lower())
            out.append(text)
    if not out:
        raise ValueError("give at least one item.")
    if len(out) > MAX_ITEMS:
        raise ValueError(f"a checklist can have at most {MAX_ITEMS} items (got {len(out)}).")
    return out


def _clean_every(value: Any, clearable: bool) -> Optional[int]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text.isdigit():
            raise ValueError(f"every_days must be a whole number from 1 to {MAX_EVERY}.")
        value = int(text)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if not _int(value):
        raise ValueError(f"every_days must be a whole number from 1 to {MAX_EVERY}.")
    if value == 0 and clearable:
        return None
    if not 1 <= value <= MAX_EVERY:
        raise ValueError(f"every_days must be a whole number from 1 to {MAX_EVERY}"
                         + (" (or '' / 0 to clear it)." if clearable else "."))
    return value


def _name_taken(rows: List[Any], name: str, skip: Any = None) -> bool:
    return any(r is not skip and str(r.get("name", "")).strip().lower() == name.lower() for r in kit.only_dicts(rows))


def _pick(row: Dict[str, Any], value: Any) -> List[int]:
    """0-based positions named by `value`: "all", numbers (1-based), ranges
    ("2-4") or words from an item, as one text (split on , ; and new lines) or
    a list."""
    items = row["items"]
    lower = [i.lower() for i in items]

    def words(text: str) -> int:
        key = " ".join(text.split()).lower()
        if key in lower:
            return lower.index(key)
        hits = [n for n, i in enumerate(lower) if key in i]
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise ValueError(f"no item matches '{text.strip()}'. get_checklist shows them numbered.")
        names = "; ".join(f"{n + 1}. {items[n]}" for n in hits[:5])
        raise ValueError(f"'{text.strip()}' matches {len(hits)} items ({names}). Use the number.")

    def number(n: int) -> int:
        if not 1 <= n <= len(items):
            raise ValueError(f"there is no item {n}: the items are numbered 1 to {len(items)}.")
        return n - 1

    def token(tok: Any) -> List[int]:
        if _int(tok):
            return [number(tok)]
        if isinstance(tok, float) and tok.is_integer():
            return [number(int(tok))]
        if not isinstance(tok, str):
            raise ValueError("name the items by number or by some words from them.")
        text = tok.strip()
        if not text:
            return []
        if text.isdigit():
            return [number(int(text))]
        m = _RANGE.match(text)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > b:
                raise ValueError(f"the range {text} runs backwards.")
            return [number(n) for n in range(a, b + 1)]
        return [words(text)]

    if isinstance(value, str) and value.strip().lower() == "all":
        return list(range(len(items)))
    if isinstance(value, str):
        key = " ".join(value.split()).lower()
        if key in lower:   # a whole item text may itself contain a comma
            return [lower.index(key)]
        parts: List[Any] = []
        for p in re.split(r"[,;\n]", value):
            nums = p.split()
            parts += nums if len(nums) > 1 and all(n.isdigit() for n in nums) else [p]   # "1 3 5"
    elif isinstance(value, list):
        if any(isinstance(v, str) and v.strip().lower() == "all" for v in value):
            return list(range(len(items)))
        parts = value
    else:
        parts = [value]
    out: List[int] = []
    for p in parts:
        for n in token(p):
            if n not in out:
                out.append(n)
    if not out:
        raise ValueError("say which items to tick: numbers, words from them, or all.")
    return out


# ------------------------------------------------------------------ operations

def create_checklist(name: Any, items: Any, every_days: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    texts = _clean_items(items)
    every = _clean_every(every_days, clearable=False)
    rows = _load()
    if len(kit.only_dicts(rows)) >= MAX_CHECKLISTS:
        raise ValueError(f"you already have {MAX_CHECKLISTS} checklists.")
    if _name_taken(rows, clean):
        raise ValueError(f"there is already a checklist called '{clean}'.")
    row = {"id": kit.new_id(), "name": clean, "items": texts, "every_days": every, "created": clock.today_str(),
           "runs": []}
    rows.append(row)
    _save(rows)
    return row


def start_checklist(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = _usable(rows, ref)
    live = open_run(row)
    if live:
        raise ValueError(f"{row['name']} already has an open run (started {live['started']}, "
                           f"{len(ticked(row, live))} of {len(row['items'])} done):\n"
                           + _numbered(row, live)
                           + "\nTick items with check_items or drop the run with abandon_checklist_run.")
    run = {"id": kit.new_id(), "started": clock.today_str(), "finished": None, "done": []}
    kept = [r for r in row.get("runs") or [] if isinstance(r, dict)] + [run]
    row["runs"] = kept[-MAX_RUNS:]
    _save(rows)
    return {"checklist": row, "run": run}


def check_items(ref: Any, value: Any) -> Dict[str, Any]:
    rows = _load()
    row = _usable(rows, ref)
    run = open_run(row)
    if not run:
        raise ValueError(f"{row['name']} has no open run. Start one with start_checklist.")
    if value is None or (isinstance(value, (str, list)) and not value):
        raise ValueError("say which items to tick: numbers, words from them, or all.")
    picked = _pick(row, value)
    before = set(ticked(row, run))
    new = [n for n in picked if n not in before]
    if new:
        run["done"] = [row["items"][n] for n in sorted(before | set(new))]
        if len(before) + len(new) >= len(row["items"]):
            run["finished"] = clock.today_str()
        _save(rows)
    return {"checklist": row, "run": run, "new": new, "already": [n for n in picked if n in before]}


def update_checklist(ref: Any, fields: Any) -> Dict[str, Any]:
    fields = kit.check_fields(fields, _FIELDS)
    rows = _load()
    row = _resolve(rows, ref)
    new = dict(row)
    if "name" in fields:
        new["name"] = kit.clean_text(fields["name"], "name", MAX_NAME)
        if _name_taken(rows, new["name"], skip=row):
            raise ValueError(f"there is already a checklist called '{new['name']}'.")
    if "every_days" in fields:
        new["every_days"] = _clean_every(fields["every_days"], clearable=True)
    kept, finished = None, False
    if "items" in fields:
        new["items"] = _clean_items(fields["items"])
        if isinstance(row.get("runs"), list):
            live = open_run(row) if valid(row) else None
            new_runs = []
            for r in row["runs"]:
                if r is live:
                    old = ticked(row, r)
                    texts = {row["items"][n].lower() for n in old}
                    r = dict(r, done=[i for i in new["items"] if i.lower() in texts])
                    kept = len(r["done"])
                    if kept >= len(new["items"]):
                        r["finished"], finished = clock.today_str(), True
                new_runs.append(r)
            new["runs"] = new_runs
    if not valid(new):
        problem = repair_hint(new)
        raise ValueError(f"the checklist would still not be readable ({problem[0] if problem else 'unknown problem'}).")
    rows[next(n for n, x in enumerate(rows) if x is row)] = new
    _save(rows)
    return {"checklist": new, "kept": kept, "finished": finished}


def abandon_run(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = _usable(rows, ref)
    run = open_run(row)
    if not run:
        raise ValueError(f"{row['name']} has no open run.")
    count = len(ticked(row, run))
    row["runs"] = [r for r in row.get("runs") or [] if r is not run]
    _save(rows)
    return {"checklist": row, "run": run, "ticked": count}


def delete_checklist(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "checklist", "name", "get_checklist")
    _save([r for r in rows if r is not row])
    return row


# ------------------------------------------------------------------ other modules

def _due_now() -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    out = []
    for r in checklists():
        info = due_info(r)
        if info and info["days"] <= 0 and not open_run(r):
            out.append((r, info))
    return sorted(out, key=lambda x: (x[1]["days"], x[0]["name"].lower()))


def nudges(max_items: int = 1) -> List[str]:
    return [f"Time for {r['name']} (every {kit.plural(r['every_days'], 'day')})" for r, _i in _due_now()][:max_items]


def agenda_lines() -> List[str]:
    out = []
    for r in checklists():
        run = open_run(r)
        if run:
            out.append(f"{r['name']}: {len(ticked(r, run))} of {len(r['items'])} done")
    out += [f"{r['name']}: {due_text(i['days'])}" for r, i in _due_now()]
    return out[:5]


def week_items(days: int) -> List[Tuple[str, str]]:
    today = clock.today()
    last = today + timedelta(days=days)
    out = []
    for r in checklists():
        info = due_info(r)
        if not info:
            continue
        day = max(info["date"], today)
        while day <= last:
            out.append((day.isoformat(), f"Checklist due: {r['name']}"))
            day += timedelta(days=r["every_days"])
    return sorted(out)


def calendar_items(lo: date, hi: date) -> List[Tuple[str, date, str, str]]:
    out = []
    for r in checklists():
        info = due_info(r)
        if info and lo <= info["date"] <= hi:
            day = info["date"]
            out.append((f"checklist-{r['id']}-{day.isoformat()}", day, f"Checklist: {r['name']}", "checklist"))
    return out


def year_lines(year: int) -> List[str]:
    first, last = f"{year}-01-01", f"{year}-12-31"
    counts = []
    for r in checklists():
        n = sum(1 for x in finished_runs(r) if first <= str(x["finished"]) <= last)
        if n:
            counts.append((n, r["name"]))
    if not counts:
        return []
    counts.sort(key=lambda x: (-x[0], x[1].lower()))
    return ["Checklists completed: " + ", ".join(f"{name} {kit.plural(n, 'time')}" for n, name in counts[:5])]


def timeline_events(first: str, last: str) -> List[Tuple[str, str, str]]:
    return [(str(x["finished"]), "checklists", f"Completed {r['name']}") for r in checklists()
            for x in finished_runs(r) if first <= str(x["finished"]) <= last]


def search_text(row: Any) -> str:
    if not isinstance(row, dict):
        return ""
    items = row.get("items") if isinstance(row.get("items"), list) else []
    return " ".join([str(row.get("name") or "")] + [i for i in items if isinstance(i, str)]).strip()


def search_label(row: Any) -> str:
    if not isinstance(row, dict):
        return "Checklist"
    return f"Checklist: {row.get('name') or '(no name)'} [id={row.get('id')}]"


# ------------------------------------------------------------------ formatting

def _numbered(row: Dict[str, Any], run: Optional[Dict[str, Any]]) -> str:
    if run is None:
        return "\n".join(f"{n}. {text}" for n, text in enumerate(row["items"], 1))
    done = set(ticked(row, run))
    return "\n".join(f"{n}. [{'x' if n - 1 in done else ' '}] {text}" for n, text in enumerate(row["items"], 1))


def summary_line(r: Dict[str, Any]) -> str:
    bits = [kit.plural(len(r["items"]), "item")]
    if r.get("every_days"):
        bits.append(f"every {kit.plural(r['every_days'], 'day')}")
    done = finished_runs(r)
    bits.append(f"last done {done[-1]['finished']}" if done else "never done")
    run = open_run(r)
    if run:
        bits.append(f"open run {len(ticked(r, run))}/{len(r['items'])}")
    info = due_info(r)
    if info:
        bits.append(due_text(info["days"]))
    return f"{r['name']} [id={r['id']}]: {', '.join(bits)}"


def format_checklist(r: Dict[str, Any]) -> str:
    lines = [summary_line(r)]
    run = open_run(r)
    if run:
        lines.append(f"Open run since {run['started']}: {len(ticked(r, run))} of {len(r['items'])} done "
                     f"[run={run.get('id')}]")
    else:
        lines.append("Template (no open run):")
    lines.append(_numbered(r, run))
    done = finished_runs(r)
    if done:
        lines.append(f"Last runs ({kit.plural(len(done), 'run')} finished in all):")
        lines += [f"- {x['started']} to {x['finished']}, took {kit.plural(_took(x), 'day')}"
                  for x in reversed(done[-LAST_RUNS_SHOWN:])]
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    if not isinstance(inp, dict):
        inp = {}
    try:
        if name == "create_checklist":
            r = create_checklist(inp.get("name"), inp.get("items"), inp.get("every_days"))
            every = f", every {kit.plural(r['every_days'], 'day')}" if r["every_days"] else ""
            return (f"Checklist created: {r['name']} ({kit.plural(len(r['items']), 'item')}{every}) [id={r['id']}]. "
                    f"Use it with start_checklist.")
        if name == "start_checklist":
            res = start_checklist(inp.get("checklist"))
            r, run = res["checklist"], res["run"]
            return (f"Started {r['name']} ({kit.plural(len(r['items']), 'item')}) [run={run['id']}]:\n"
                    f"{_numbered(r, None)}\nTick them with check_items (numbers, words or all).")
        if name == "check_items":
            res = check_items(inp.get("checklist"), inp.get("items"))
            r, run, total = res["checklist"], res["run"], len(res["checklist"]["items"])
            if not res["new"]:
                return f"Already ticked. {r['name']}: {len(ticked(r, run))} of {total} done."
            if run.get("finished"):
                return (f"Ticked {kit.plural(len(res['new']), 'item')}. All {total} done: {r['name']} finished on "
                        f"{run['finished']}, took {kit.plural(_took(run), 'day')}.")
            left = [r["items"][n] for n in range(total) if n not in set(ticked(r, run))]
            more = f" Still to do: {'; '.join(left[:5])}" + ("; ..." if len(left) > 5 else "") + "."
            return f"Ticked {kit.plural(len(res['new']), 'item')}. {r['name']}: {total - len(left)} of {total} done.{more}"
        if name == "get_checklist":
            if inp.get("checklist") in (None, ""):
                rows = checklists()
                if not rows:
                    return "No checklists yet. Create one with create_checklist."
                return "\n".join(summary_line(r) for r in rows)
            return format_checklist(_usable(_load(), inp.get("checklist")))
        if name == "update_checklist":
            res = update_checklist(inp.get("checklist"), inp.get("fields"))
            r = res["checklist"]
            out = f"Updated {r['name']}: {', '.join(k for k in _FIELDS if k in inp['fields'])}."
            if res["finished"]:
                out += " Every item of the open run is now ticked, so it is finished."
            elif res["kept"] is not None:
                out += f" The open run keeps {kit.plural(res['kept'], 'tick')}: {res['kept']} of {len(r['items'])} done."
            return out
        if name == "abandon_checklist_run":
            res = abandon_run(inp.get("checklist"))
            return (f"Dropped the open run of {res['checklist']['name']} (started {res['run']['started']}, "
                    f"{res['ticked']} of {len(res['checklist']['items'])} were ticked).")
        if name == "delete_checklist":
            r = delete_checklist(inp.get("checklist"))
            n = len(finished_runs(r)) if valid(r) else 0
            return f"Deleted checklist {r.get('name')}" + (f" with {kit.plural(n, 'finished run')}." if n else ".")
    except (ValueError, TypeError) as e:
        verb = {"create_checklist": "Checklist not created", "start_checklist": "Checklist not started",
                "check_items": "Nothing ticked", "get_checklist": "Cannot show the checklist",
                "update_checklist": "Checklist not updated", "abandon_checklist_run": "Run not dropped"
                }.get(name, "Checklist not deleted")
        return f"{verb}: {e}"
    return f"Unknown checklist tool: {name}"
