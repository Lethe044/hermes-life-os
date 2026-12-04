"""
Hermes Life OS - Intentions for the Year
==========================================
Up to five intentions for a calendar year ("be outside every weekend", "finish
what I start"). Not goals with numbers: directions. Once a month you rate each
one from 1 (not at all) to 5 (fully lived it), with an optional note, and
`get_intentions` shows the months side by side.

In the first week of a month the check-in is for the month that just ended, so
the agenda and a nudge ask for it then; later in the month it is for the current
month. `save_year_review` sets next year's intentions in one go.

Stored in intentions.json as {"id", "year", "text", "created", "checkins"}
dicts; `checkins` maps "YYYY-MM" to {"rating", "note", "on"}. No network call
is made by this module.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, List, Tuple

import clock
import plannerkit as kit

MAX_PER_YEAR = 5
MAX_TEXT = 120
MAX_NOTE = 160
CHECK_IN_DAYS = 7     # in the first week of a month the check-in is for the month before
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_intentions(), lambda r: _storage().save_intentions(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("text"), str) or not row["text"].strip():
        return False
    year = row.get("year")
    if not _number(year) or year != int(year) or not 2000 <= year <= 9999:
        return False
    return row.get("checkins") is None or isinstance(row.get("checkins"), dict)


def checkins(row: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Readable check-ins of the intention's own year, by month."""
    raw = row.get("checkins") if isinstance(row.get("checkins"), dict) else {}
    out = {}
    for month, c in raw.items():
        m = _MONTH.match(str(month))
        if m and int(m.group(1)) == row.get("year") and 1 <= int(m.group(2)) <= 12 and isinstance(c, dict) \
                and _number(c.get("rating")) and 1 <= c["rating"] <= 5:
            out[str(month)] = c
    return out


def parse_list(value: Any) -> List[str]:
    """A list of texts, or one text with one intention per line or separated by ';'."""
    if isinstance(value, str):
        parts = [p for p in re.split(r"[;\n]", value)]
    elif isinstance(value, list):
        parts = value
    else:
        raise ValueError("intentions must be a list of short texts.")
    out = []
    for p in parts:
        if isinstance(p, str) and not p.strip():
            continue
        text = kit.clean_text(p, "intention", MAX_TEXT)
        if text.lower() not in (o.lower() for o in out):
            out.append(text)
    if not out:
        raise ValueError("give at least one intention.")
    if len(out) > MAX_PER_YEAR:
        raise ValueError(f"at most {MAX_PER_YEAR} intentions a year; fewer is better.")
    return out


def _year(value: Any) -> int:
    if value is None or value == "":
        return clock.today().year
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    this = clock.today().year
    if not _number(value) or value != int(value) or not this - 1 <= value <= this + 1:
        raise ValueError(f"year must be {this - 1}, {this} or {this + 1}.")
    return int(value)


def default_month() -> str:
    today = clock.today()
    if today.day <= CHECK_IN_DAYS:
        return (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    return today.strftime("%Y-%m")


def _month(value: Any) -> str:
    if value is None or value == "":
        return default_month()
    text = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        text = text[:7]
    m = _MONTH.match(text)
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("month must look like YYYY-MM.")
    if text > clock.today().strftime("%Y-%m"):
        raise ValueError("you cannot check in for a month that has not started.")
    return text


def for_year(year: int) -> List[Dict[str, Any]]:
    return [r for r in kit.only_dicts(_load()) if valid(r) and r["year"] == year]   # in the order they were set


# ------------------------------------------------------------------ operations

def add_many(texts: List[str], year: int) -> Dict[str, List[str]]:
    rows = _load()
    have = [r for r in kit.only_dicts(rows) if valid(r) and r["year"] == year]
    added, skipped = [], []
    for t in texts:
        if any(r["text"].lower() == t.lower() for r in have) or len(have) >= MAX_PER_YEAR:
            skipped.append(t)
            continue
        row = {"id": kit.new_id(), "year": year, "text": t, "created": clock.today_str(), "checkins": {}}
        rows.append(row)
        have.append(row)
        added.append(t)
    if added:
        _storage().save_intentions(rows)
    return {"added": added, "skipped": skipped}


def check_in(ref: Any, rating: Any, month: Any = None, note: Any = None) -> Dict[str, Any]:
    if isinstance(rating, str) and rating.strip().isdigit():
        rating = int(rating.strip())
    if not _number(rating) or rating != int(rating) or not 1 <= rating <= 5:
        raise ValueError("rating must be a whole number from 1 (not at all) to 5 (fully).")
    mon = _month(month)
    text = kit.clean_text(note, "note", MAX_NOTE, required=False)
    rows = _load()
    pool = [r for r in kit.only_dicts(rows) if valid(r) and r["year"] == int(mon[:4])]
    if not pool:
        raise ValueError(f"no intentions for {mon[:4]}. Set them with set_intentions.")
    row = kit.resolve(pool, ref, "intention", "text", "get_intentions")
    marks = row.get("checkins") if isinstance(row.get("checkins"), dict) else {}
    again = mon in marks
    marks[mon] = {"rating": int(rating), "note": text, "on": clock.today_str()}
    row["checkins"] = marks
    _storage().save_intentions(rows)
    return {"row": row, "month": mon, "again": again}


def delete(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "intention", "text", "get_intentions")
    _storage().save_intentions([r for r in rows if r is not row])
    return row


# ------------------------------------------------------------------ reporting

def summary(year: int) -> List[Dict[str, Any]]:
    out = []
    for r in for_year(year):
        c = checkins(r)
        ratings = [v["rating"] for v in c.values()]
        out.append({"text": r["text"], "months": len(ratings), "average": sum(ratings) / len(ratings) if ratings else 0.0})
    return out


def missing(month: str) -> List[Dict[str, Any]]:
    return [r for r in for_year(int(month[:4])) if month not in checkins(r)]


def nudges(max_items: int = 1) -> List[str]:
    if clock.today().day > CHECK_IN_DAYS:
        return []
    mon = default_month()
    left = missing(mon)
    if not left:
        return []
    name = date(int(mon[:4]), int(mon[5:]), 1).strftime("%B")
    return [f"Monthly check-in: how did {name} go for your {kit.plural(len(left), 'intention')}? (check_in_intention)"][:max_items]


def agenda_lines() -> List[str]:
    return nudges(1)


def _bar(r: Dict[str, Any], upto: int) -> str:
    c = checkins(r)
    return " ".join(str(c[f"{r['year']}-{m:02d}"]["rating"]) if f"{r['year']}-{m:02d}" in c else "." for m in range(1, upto + 1))


def format_year(year: int) -> str:
    rows = for_year(year)
    if not rows:
        return f"No intentions for {year}. Set up to {MAX_PER_YEAR} with set_intentions, or in save_year_review."
    today = clock.today()
    upto = 12 if year < today.year else (today.month if year == today.year else 0)
    head = " ".join("JFMAMJJASOND"[m] for m in range(upto))
    lines = [f"Intentions for {year}" + (f" (months: {head})" if upto else " (they start in January)") + ":"]
    for r in rows:
        c = checkins(r)
        avg = f", average {sum(v['rating'] for v in c.values()) / len(c):.1f}" if c else ""
        lines.append(f"- {r['text']}{avg} [id={r['id']}]")
        if upto:
            lines.append(f"    {_bar(r, upto)}")
        last = max(c) if c else None
        if last and c[last].get("note"):
            lines.append(f"    {last}: {c[last]['note']}")
    if upto and year == today.year:
        mon = default_month()
        left = missing(mon) if mon[:4] == str(year) else []
        if left:
            lines.append(f"Not checked in for {mon} yet: {', '.join(r['text'] for r in left)}.")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "set_intentions":
            year = _year(inp.get("year"))
            res = add_many(parse_list(inp.get("intentions")), year)
            out = f"Intentions for {year}: " + ("; ".join(res["added"]) if res["added"] else "nothing new") + "."
            if res["skipped"]:
                out += f" Not added (already there or over {MAX_PER_YEAR}): {'; '.join(res['skipped'])}."
            return out
        if name == "check_in_intention":
            res = check_in(inp.get("intention"), inp.get("rating"), inp.get("month"), inp.get("note"))
            r = res["row"]
            left = missing(res["month"])
            more = f" Still to rate for {res['month']}: {', '.join(x['text'] for x in left)}." if left else ""
            verb = "Updated" if res["again"] else "Checked in"
            return f"{verb}: '{r['text']}' {r['checkins'][res['month']]['rating']}/5 for {res['month']}.{more}"
        if name == "get_intentions":
            year = _year(inp.get("year"))
            return format_year(year)
        if name == "delete_intention":
            return f"Deleted the intention '{delete(inp.get('intention')).get('text')}'."
    except (ValueError, TypeError) as e:
        verb = {"set_intentions": "Intentions not set", "check_in_intention": "Not checked in",
                "get_intentions": "Cannot show intentions"}.get(name, "Intention not deleted")
        return f"{verb}: {e}"
    return f"Unknown intentions tool: {name}"
