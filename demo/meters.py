"""
Hermes Life OS - Home Meters
==============================
Electricity, water and gas meters (or any counter that only goes up). Note a
reading now and then; Hermes turns the readings into use per day, an estimate
for this month with its cost (when you give a price per unit), and a warning
when the latest stretch is far above your usual (a dripping tap, a heater left
on, a new appliance).

Readings may be days or weeks apart: use between two readings is spread evenly
over the days between them. A nudge asks for a reading when a meter has not
been read for five weeks, or when use jumps.

Stored in meters.json as {"id", "name", "unit", "price", "created",
"readings"} dicts; a reading is {"id", "date", "value"}. Readings must not go
down (a new meter is a new entry). No network call is made by this module.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

MAX_METERS = 20
MAX_READINGS = 2000
MAX_NAME = 40
MAX_UNIT = 10
MAX_VALUE = 1e12
MAX_PRICE = 1e6
DEFAULT_DAYS = 90
READ_EVERY_DAYS = 35
JUMP = 1.5            # latest stretch this many times the usual use per day is a jump
MIN_STRETCHES = 3     # stretches needed before a jump is called


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_meters(), lambda r: _storage().save_meters(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _num(value: Any, what: str, low: float, high: float) -> float:
    if isinstance(value, str):
        try:
            value = float(value.strip().replace(",", ""))
        except ValueError:
            raise ValueError(f"{what} must be a number.") from None
    if not _number(value) or not low <= value <= high:
        raise ValueError(f"{what} must be a number from {low:g} to {high:g}.")
    return float(value)


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("name"), str) or not row["name"].strip() or not isinstance(row.get("unit"), str):
        return False
    if row.get("price") is not None and (not _number(row["price"]) or row["price"] < 0):
        return False
    return row.get("readings") is None or isinstance(row.get("readings"), list)


def readings(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for r in row.get("readings") if isinstance(row.get("readings"), list) else []:
        if isinstance(r, dict) and _number(r.get("value")):
            try:
                clock.parse_day(r.get("date"))
            except ValueError:
                continue
            out.append(r)
    return sorted(out, key=lambda r: (r["date"], r["value"]))


def stretches(row: Dict[str, Any]) -> List[Tuple[str, str, float]]:
    """(from, to, use per day) between consecutive readings."""
    rs = readings(row)
    out = []
    for a, b in zip(rs, rs[1:]):
        days = (clock.parse_day(b["date"]) - clock.parse_day(a["date"])).days
        if days > 0 and b["value"] >= a["value"]:
            out.append((a["date"], b["date"], (b["value"] - a["value"]) / days))
    return out


def use_between(row: Dict[str, Any], first: date, last: date) -> Tuple[float, int]:
    """Use over [first, last] from the stretches that cover it, and how many of those days are covered."""
    total, covered = 0.0, 0
    for a, b, rate in stretches(row):
        lo = max(clock.parse_day(a), first)
        hi = min(clock.parse_day(b) - timedelta(days=1), last)   # a stretch covers its start day up to the day before the next reading
        if hi >= lo:
            days = (hi - lo).days + 1
            total += rate * days
            covered += days
    return total, covered


def usual_rate(row: Dict[str, Any], days: int = DEFAULT_DAYS) -> Optional[float]:
    last = clock.today()
    total, covered = use_between(row, last - timedelta(days=days - 1), last)
    return total / covered if covered else None


def jump(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The latest stretch when its use per day is JUMP times the earlier ones (with enough history)."""
    st = stretches(row)
    if len(st) < MIN_STRETCHES + 1:
        return None
    earlier = st[:-1][-12:]
    weights = [(clock.parse_day(b) - clock.parse_day(a)).days for a, b, _r in earlier]
    base = sum(r * w for (_a, _b, r), w in zip(earlier, weights)) / sum(weights)
    a, b, rate = st[-1]
    if base > 0 and rate >= base * JUMP:
        return {"from": a, "to": b, "rate": rate, "base": base, "ratio": rate / base}
    return None


def _resolve(rows: List[Any], ref: Any) -> Dict[str, Any]:
    pool = kit.only_dicts(rows)
    if ref in (None, "") and len([r for r in pool if valid(r)]) == 1:
        return next(r for r in pool if valid(r))
    return kit.resolve(pool, ref, "meter", "name", "get_meter_report")


# ------------------------------------------------------------------ operations

def add_meter(name: Any, unit: Any, price: Any = None, reading: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    u = kit.clean_text(unit, "unit", MAX_UNIT)
    p = None if price in (None, "") else round(_num(price, "price per unit", 0, MAX_PRICE), 4)
    first = None if reading in (None, "") else _num(reading, "reading", 0, MAX_VALUE)
    rows = _load()
    if len(rows) >= MAX_METERS:
        raise ValueError(f"you already track {MAX_METERS} meters.")
    if any(str(r.get("name", "")).lower() == clean.lower() for r in kit.only_dicts(rows)):
        raise ValueError(f"there is already a meter called '{clean}'.")
    row = {"id": kit.new_id(), "name": clean, "unit": u, "price": p, "created": clock.today_str(), "readings": []}
    if first is not None:
        row["readings"].append({"id": kit.new_id(), "date": clock.today_str(), "value": first})
    rows.append(row)
    _storage().save_meters(rows)
    return row


def log_reading(ref: Any, value: Any, date_: Any = None) -> Dict[str, Any]:
    v = _num(value, "reading", 0, MAX_VALUE)
    day = clock.resolve_entry_date(date_)
    rows = _load()
    row = _resolve(rows, ref)
    if not valid(row):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    rs = readings(row)
    before = [r["value"] for r in rs if r["date"] < day]
    after = [r["value"] for r in rs if r["date"] > day]
    if before and v < max(before):
        raise ValueError(f"the meter already showed {max(before):g} before {day}; readings cannot go down. "
                         f"A replaced meter is a new meter (add_meter).")
    if after and v > min(after):
        raise ValueError(f"a later reading shows {min(after):g}; this one cannot be higher.")
    if len(rs) >= MAX_READINGS:
        raise ValueError(f"{row['name']} already has {MAX_READINGS} readings.")
    same = next((r for r in row.get("readings") or [] if isinstance(r, dict) and r.get("date") == day), None)
    if same is not None:
        same["value"] = v
        item, replaced = same, True
    else:
        item = {"id": kit.new_id(), "date": day, "value": v}
        row["readings"] = [r for r in row.get("readings") or [] if isinstance(r, dict)] + [item]
        replaced = False
    _storage().save_meters(rows)
    return {"meter": row, "reading": item, "replaced": replaced}


def delete_reading(ref: Any, reading: Any = None) -> Dict[str, Any]:
    rows = _load()
    row = _resolve(rows, ref)
    rs = readings(row) if valid(row) else []
    if not rs:
        raise ValueError(f"{row.get('name')} has no readings.")
    if reading in (None, "", "last"):
        gone = rs[-1]
    else:
        key = str(reading).strip().lower()
        gone = next((r for r in rs if str(r.get("id", "")).lower() == key or r["date"] == key), None)
        if gone is None:
            raise ValueError(f"no reading '{str(reading).strip()}' for {row['name']}. get_meter_report shows them.")
    row["readings"] = [r for r in row.get("readings") or [] if r is not gone]
    _storage().save_meters(rows)
    return {"meter": row, "reading": gone}


def delete_meter(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "meter", "name", "get_meter_report")
    _storage().save_meters([r for r in rows if r is not row])
    return row


def meters() -> List[Dict[str, Any]]:
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)), key=lambda r: r["name"].lower())


# ------------------------------------------------------------------ reporting

def month_estimate(row: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """This calendar month's use: measured days plus the usual rate for the rest."""
    rate = usual_rate(row)
    if rate is None:
        return None
    today = clock.today()
    first = today.replace(day=1)
    nxt = clock.add_months(first, 1)
    used, covered = use_between(row, first, nxt - timedelta(days=1))
    total_days = (nxt - first).days
    return {"use": used + rate * (total_days - covered), "measured_days": covered, "days": total_days}


def format_report(row: Dict[str, Any], days: int) -> str:
    u = row["unit"]
    rs = readings(row)
    lines = [f"{row['name']} ({u}) [id={row['id']}]"]
    if not rs:
        return lines[0] + ": no readings yet. Note one with log_meter_reading."
    lines.append(f"Last reading: {rs[-1]['value']:g} on {rs[-1]['date']}.")
    rate = usual_rate(row, days)
    if rate is None:
        lines.append("Use per day: needs a second reading a few days later.")
        return "\n".join(lines)
    price = row.get("price")
    lines.append(f"Use: {rate:.2f} {u} a day over the last {kit.plural(days, 'day')}"
                 + (f", costing {rate * price:.2f} a day" if price else "") + ".")
    est = month_estimate(row)
    if est:
        cost = f", about {est['use'] * price:,.2f}" if price else ""
        lines.append(f"This month: about {est['use']:,.0f} {u}{cost} ({est['measured_days']} of {est['days']} days measured).")
    j = jump(row)
    if j:
        lines.append(f"Watch out: from {j['from']} to {j['to']} use was {j['rate']:.2f} {u} a day, "
                     f"{(j['ratio'] - 1) * 100:.0f}% above your usual {j['base']:.2f}. A leak, a heater or a new appliance?")
    since = (clock.today() - clock.parse_day(rs[-1]["date"])).days
    if since >= READ_EVERY_DAYS:
        lines.append(f"Not read for {since} days; a fresh reading keeps the numbers honest.")
    st = stretches(row)[-4:]
    if st:
        lines.append("Recent stretches:")
        lines += [f"  {a} to {b}: {r:.2f} {u}/day" for a, b, r in reversed(st)]
    return "\n".join(lines)


def format_overview() -> str:
    rows = meters()
    if not rows:
        return "No meters yet. Add one with add_meter, for example electricity in kWh with its price."
    lines = []
    for r in rows:
        rate = usual_rate(r)
        price = r.get("price")
        if rate is None:
            lines.append(f"- {r['name']}: needs two readings [id={r['id']}]")
            continue
        warn = " - use jumped, see get_meter_report" if jump(r) else ""
        lines.append(f"- {r['name']}: {rate:.2f} {r['unit']}/day" + (f", about {rate * price * 30.44:,.2f} a month" if price else "")
                     + f"{warn} [id={r['id']}]")
    return f"{kit.plural(len(rows), 'meter')}:\n" + "\n".join(lines)


def nudges(max_items: int = 1) -> List[str]:
    out = []
    for r in meters():
        j = jump(r)
        if j:
            out.append(f"{r['name']} use is {(j['ratio'] - 1) * 100:.0f}% above usual since {j['from']}. Worth a look.")
    for r in meters():
        rs = readings(r)
        if rs and (clock.today() - clock.parse_day(rs[-1]["date"])).days >= READ_EVERY_DAYS:
            out.append(f"Read the {r['name']} meter: the last reading was {rs[-1]['date']}.")
    return out[:max_items]


def year_lines(year: int) -> List[str]:
    out = []
    for r in meters():
        used, covered = use_between(r, date(year, 1, 1), date(year, 12, 31))
        if covered:
            cost = f", about {used * r['price']:,.2f}" if r.get("price") else ""
            out.append(f"{r['name']} {used:,.0f} {r['unit']}{cost}" + (f" ({covered} days measured)" if covered < 360 else ""))
    return out


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "add_meter":
            r = add_meter(inp.get("name"), inp.get("unit"), inp.get("price"), inp.get("reading"))
            price = f", {r['price']:g} per {r['unit']}" if r.get("price") else ""
            return f"Meter added: {r['name']} ({r['unit']}{price}) [id={r['id']}]. Note readings with log_meter_reading."
        if name == "log_meter_reading":
            res = log_reading(inp.get("meter"), inp.get("value"), inp.get("date"))
            r, x = res["meter"], res["reading"]
            out = f"{'Updated' if res['replaced'] else 'Noted'}: {r['name']} {x['value']:g} on {x['date']}."
            st = [s for s in stretches(r) if s[1] == x["date"]]
            if st:
                out += f" Since {st[0][0]}: {st[0][2]:.2f} {r['unit']} a day."
            j = jump(r)
            if j and j["to"] == x["date"]:
                out += f" That is {(j['ratio'] - 1) * 100:.0f}% above your usual {j['base']:.2f}: worth a look."
            return out
        if name == "get_meter_report":
            days = inp.get("days")
            days = DEFAULT_DAYS if days in (None, "") else days
            if isinstance(days, bool) or not isinstance(days, (int, float)) or days != int(days) or not 7 <= days <= 3650:
                raise ValueError("days must be a whole number from 7 to 3650.")
            if inp.get("meter") in (None, "") and len(meters()) != 1:
                return format_overview()
            r = _resolve(_load(), inp.get("meter"))
            if not valid(r):
                raise ValueError(f"'{r.get('name')}' cannot be read; see get_repair_suggestions.")
            return format_report(r, int(days))
        if name == "delete_meter_reading":
            res = delete_reading(inp.get("meter"), inp.get("reading"))
            return f"Removed the {res['meter']['name']} reading {res['reading']['value']:g} of {res['reading']['date']}."
        if name == "delete_meter":
            return f"Deleted the {delete_meter(inp.get('meter')).get('name')} meter with its readings."
    except (ValueError, TypeError) as e:
        verb = {"add_meter": "Meter not added", "log_meter_reading": "Reading not noted",
                "get_meter_report": "Cannot show the meter", "delete_meter_reading": "Reading not removed"}.get(name, "Meter not deleted")
        return f"{verb}: {e}"
    return f"Unknown meter tool: {name}"
