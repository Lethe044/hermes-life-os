"""
Hermes Life OS - Vehicle Log
==============================
A logbook for a car, motorbike or van: fuel fill-ups, services and repairs, all
with the odometer reading. From that Hermes works out the real consumption
(full tank to full tank), the cost per km (fuel and services), how far you
drive a month, and when the next service is due: by distance ("every 15000
km") or by time ("every 12 months"), whichever comes first. A service due by
distance gets a predicted date from your recent driving pace.

Fuel and service costs are also logged as your own expenses (category "car"),
unless log_expense=false. A service that is due soon shows in the agenda, the
week ahead and a nudge.

Stored in vehicles.json as {"id", "name", "unit", "odometer", "created",
"fuel", "services"} dicts. A fill-up is {"id", "date", "amount", "cost",
"odometer", "full"}; a service is {"id", "date", "what", "cost", "odometer",
"every_km", "every_months"}. `unit` is km or mi (distances are in that unit,
fuel in litres or gallons alike). No network call is made by this module.
"""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

MAX_VEHICLES = 10
MAX_ENTRIES = 3000
MAX_NAME = 40
MAX_WHAT = 60
MAX_ODOMETER = 5_000_000
MAX_AMOUNT = 1000
MAX_COST = 1_000_000
UNITS = ("km", "mi")
DEFAULT_DAYS = 365
PACE_DAYS = 90
SOON_DISTANCE = {"km": 1000, "mi": 600}
SOON_DAYS = 30
MIN_PER_KM_DISTANCE = 300


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_vehicles(), lambda r: _storage().save_vehicles(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _num(value: Any, what: str, low: float, high: float, required: bool = True) -> Optional[float]:
    if value is None or value == "":
        if required:
            raise ValueError(f"give the {what}.")
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip().replace(",", ""))
        except ValueError:
            raise ValueError(f"{what} must be a number.") from None
    if not _number(value) or not low <= value <= high:
        raise ValueError(f"{what} must be a number from {low:g} to {high:g}.")
    return float(value)


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("name"), str) or not row["name"].strip() or row.get("unit") not in UNITS:
        return False
    if not _number(row.get("odometer")) or row["odometer"] < 0:
        return False
    return all(row.get(k) is None or isinstance(row.get(k), list) for k in ("fuel", "services"))


def _entries(row: Dict[str, Any], key: str) -> List[Dict[str, Any]]:
    out = []
    for e in row.get(key) if isinstance(row.get(key), list) else []:
        if not isinstance(e, dict) or not _number(e.get("odometer")) or e["odometer"] < 0:
            continue
        try:
            clock.parse_day(e.get("date"))
        except ValueError:
            continue
        if key == "fuel" and (not _number(e.get("amount")) or e["amount"] <= 0):
            continue
        if key == "services" and (not isinstance(e.get("what"), str) or not e["what"].strip()):
            continue
        out.append(e)
    return sorted(out, key=lambda e: (e["date"], e["odometer"]))


def readings(row: Dict[str, Any]) -> List[tuple]:
    """(date, odometer) pairs from the start reading, fill-ups and services, by date."""
    pts = [(str(row.get("created")), float(row["odometer"]))]
    pts += [(e["date"], float(e["odometer"])) for e in _entries(row, "fuel") + _entries(row, "services")]
    return sorted(pts)


def current(row: Dict[str, Any]) -> float:
    return max(v for _d, v in readings(row))


def _check_odometer(row: Dict[str, Any], day: str, odo: float) -> None:
    before = [v for d, v in readings(row) if d <= day]
    after = [v for d, v in readings(row) if d > day]
    if before and odo < max(before):
        raise ValueError(f"the odometer was already at {max(before):,.0f} {row['unit']} by {day}; "
                         f"a reading cannot go down.")
    if after and odo > min(after):
        raise ValueError(f"a later entry has {min(after):,.0f} {row['unit']}; this reading cannot be higher.")


def _resolve(rows: List[Any], ref: Any) -> Dict[str, Any]:
    pool = kit.only_dicts(rows)
    if ref in (None, "") and len([r for r in pool if valid(r)]) == 1:
        return next(r for r in pool if valid(r))
    return kit.resolve(pool, ref, "vehicle", "name", "get_vehicle_report")


# ------------------------------------------------------------------ numbers

def pace(row: Dict[str, Any]) -> Optional[float]:
    """Distance a day over the last ~90 days of readings (None with less than a week of data)."""
    pts = readings(row)
    first_day = (clock.today() - timedelta(days=PACE_DAYS)).isoformat()
    recent = [p for p in pts if p[0] >= first_day]
    older = [p for p in pts if p[0] < first_day]
    if older:
        recent = [older[-1]] + recent
    if len(recent) < 2:
        return None
    days = (clock.parse_day(recent[-1][0]) - clock.parse_day(recent[0][0])).days
    if days < 7:
        return None
    return (recent[-1][1] - recent[0][1]) / days


def consumption(row: Dict[str, Any], first: str = "0000") -> Optional[Dict[str, float]]:
    """Full-to-full: the fuel put in after one full tank up to the next, over the distance between.
    {"per100", "fuel", "distance"} or None without two full tanks."""
    fills = sorted(_entries(row, "fuel"), key=lambda e: e["odometer"])
    fuel = distance = 0.0
    last_full = None
    pending = 0.0
    for e in fills:
        if last_full is None:
            if e.get("full", True):
                last_full = e
            continue
        pending += e["amount"]
        if e.get("full", True):
            if e["date"] >= first and e["odometer"] > last_full["odometer"]:
                fuel += pending
                distance += e["odometer"] - last_full["odometer"]
            pending = 0.0
            last_full = e
    if distance <= 0:
        return None
    return {"per100": fuel / distance * 100, "fuel": fuel, "distance": distance}


def services_due(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The latest service of each kind that has a next one, with when it is due."""
    latest: Dict[str, Dict[str, Any]] = {}
    for s in _entries(row, "services"):
        if s.get("every_km") or s.get("every_months"):
            latest[s["what"].lower()] = s
    now_odo, speed, today = current(row), pace(row), clock.today()
    out = []
    for s in latest.values():
        item: Dict[str, Any] = {"what": s["what"], "last": s["date"], "left": None, "date": None, "by": None}
        if _number(s.get("every_km")) and s["every_km"] > 0:
            item["left"] = s["odometer"] + s["every_km"] - now_odo
            if speed and speed > 0:
                item["date"] = (today + timedelta(days=max(0, math.ceil(item["left"] / speed)))).isoformat()
                item["by"] = "distance"
        if _number(s.get("every_months")) and s["every_months"] > 0:
            by_time = clock.add_months(clock.parse_day(s["date"]), int(s["every_months"])).isoformat()
            if item["date"] is None or by_time < item["date"]:
                item["date"], item["by"] = by_time, "time"
        days = (clock.parse_day(item["date"]) - today).days if item["date"] else None
        overdue = (item["left"] is not None and item["left"] <= 0) or (days is not None and days < 0)
        soon = (item["left"] is not None and item["left"] <= SOON_DISTANCE[row["unit"]]) or \
               (days is not None and days <= SOON_DAYS)
        item["state"] = "overdue" if overdue else ("soon" if soon else "later")
        out.append(item)
    return sorted(out, key=lambda x: (["overdue", "soon", "later"].index(x["state"]), x["date"] or "9999"))


def costs(row: Dict[str, Any], first: str) -> Dict[str, float]:
    fuel = sum(e["cost"] for e in _entries(row, "fuel") if e["date"] >= first and _number(e.get("cost")))
    service = sum(e["cost"] for e in _entries(row, "services") if e["date"] >= first and _number(e.get("cost")))
    return {"fuel": fuel, "service": service}


def driven(row: Dict[str, Any], first: str, last: str = "9999") -> float:
    pts = readings(row)
    inside = [v for d, v in pts if first <= d <= last]
    before = [v for d, v in pts if d < first]
    if not inside:
        return 0.0
    return max(inside) - (before[-1] if before else min(inside))


# ------------------------------------------------------------------ operations

def add_vehicle(name: Any, odometer: Any = 0, unit: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    u = str(unit or "km").strip().lower()
    u = {"miles": "mi", "mile": "mi", "kilometres": "km", "kilometers": "km"}.get(u, u)
    if u not in UNITS:
        raise ValueError("unit must be km or mi.")
    odo = _num(odometer if odometer not in (None, "") else 0, "odometer", 0, MAX_ODOMETER)
    rows = _load()
    if len(rows) >= MAX_VEHICLES:
        raise ValueError(f"you already track {MAX_VEHICLES} vehicles.")
    if any(str(r.get("name", "")).lower() == clean.lower() for r in kit.only_dicts(rows)):
        raise ValueError(f"there is already a vehicle called '{clean}'.")
    row = {"id": kit.new_id(), "name": clean, "unit": u, "odometer": odo, "created": clock.today_str(),
           "fuel": [], "services": []}
    rows.append(row)
    _storage().save_vehicles(rows)
    return row


def _prepare(ref: Any, date: Any, odometer: Any):
    day = clock.resolve_entry_date(date)
    rows = _load()
    row = _resolve(rows, ref)
    if not valid(row):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    if day < str(row.get("created")):
        raise ValueError(f"{row['name']} was added on {row['created']}; entries cannot be older.")
    odo = _num(odometer, "odometer", 0, MAX_ODOMETER)
    _check_odometer(row, day, odo)
    if len(_entries(row, "fuel")) + len(_entries(row, "services")) >= MAX_ENTRIES:
        raise ValueError(f"{row['name']} already has {MAX_ENTRIES} entries.")
    return rows, row, day, odo


def log_fuel(ref: Any, amount: Any, cost: Any = None, odometer: Any = None, full: Any = True,
             date: Any = None) -> Dict[str, Any]:
    qty = _num(amount, "amount of fuel", 0.01, MAX_AMOUNT)
    price = _num(cost, "cost", 0, MAX_COST, required=False)
    if not isinstance(full, bool):
        raise ValueError("full must be true or false.")
    rows, row, day, odo = _prepare(ref, date, odometer)
    e = {"id": kit.new_id(), "date": day, "amount": round(qty, 2), "cost": round(price, 2) if price is not None else None,
         "odometer": odo, "full": full}
    row["fuel"] = [x for x in row.get("fuel") or [] if isinstance(x, dict)] + [e]
    _storage().save_vehicles(rows)
    return {"vehicle": row, "entry": e}


def log_service(ref: Any, what: Any, cost: Any = None, odometer: Any = None, every_km: Any = None,
                every_months: Any = None, date: Any = None) -> Dict[str, Any]:
    text = kit.clean_text(what, "service", MAX_WHAT)
    price = _num(cost, "cost", 0, MAX_COST, required=False)
    km = _num(every_km, "every_km", 100, 1_000_000, required=False)
    months = _num(every_months, "every_months", 1, 120, required=False)
    if months is not None and months != int(months):
        raise ValueError("every_months must be a whole number.")
    rows, row, day, odo = _prepare(ref, date, odometer)
    e = {"id": kit.new_id(), "date": day, "what": text, "cost": round(price, 2) if price is not None else None,
         "odometer": odo, "every_km": km, "every_months": int(months) if months else None}
    row["services"] = [x for x in row.get("services") or [] if isinstance(x, dict)] + [e]
    _storage().save_vehicles(rows)
    return {"vehicle": row, "entry": e}


def delete_entry(ref: Any, entry: Any = None) -> Dict[str, Any]:
    rows = _load()
    row = _resolve(rows, ref)
    every = [("fuel", e) for e in row.get("fuel") or [] if isinstance(e, dict)] + \
            [("services", e) for e in row.get("services") or [] if isinstance(e, dict)]
    if not every:
        raise ValueError(f"{row.get('name')} has no entries.")
    if entry in (None, "", "last"):
        # the latest by date, then by odometer
        key, gone = max(every, key=lambda x: (str(x[1].get("date")), x[1].get("odometer") if _number(x[1].get("odometer")) else -1))
    else:
        k = str(entry).strip().lower()
        hit = [x for x in every if str(x[1].get("id", "")).lower() == k]
        if not hit:
            raise ValueError(f"no entry '{str(entry).strip()}' for {row.get('name')}. get_vehicle_report shows the ids.")
        key, gone = hit[0]
    row[key] = [e for e in row.get(key) or [] if e is not gone]
    _storage().save_vehicles(rows)
    return {"vehicle": row, "entry": gone, "kind": key}


def delete_vehicle(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "vehicle", "name", "get_vehicle_report")
    _storage().save_vehicles([r for r in rows if r is not row])
    return row


def vehicles() -> List[Dict[str, Any]]:
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)), key=lambda r: r["name"].lower())


# ------------------------------------------------------------------ other modules

def nudges(max_items: int = 1) -> List[str]:
    out = []
    for r in vehicles():
        for s in services_due(r):
            if s["state"] == "overdue":
                out.append(f"{r['name']}: {s['what']} is overdue" + _when(s, r) + ".")
            elif s["state"] == "soon":
                out.append(f"{r['name']}: {s['what']} is due soon" + _when(s, r) + ".")
    return out[:max_items]


def agenda_lines() -> List[str]:
    return [f"{r['name']}: {s['what']} {s['state']}{_when(s, r)}" for r in vehicles() for s in services_due(r)
            if s["state"] != "later"][:5]


def week_items(days: int) -> List[tuple]:
    last = (clock.today() + timedelta(days=days)).isoformat()
    return [(max(s["date"], clock.today_str()), f"{r['name']}: {s['what']} due") for r in vehicles()
            for s in services_due(r) if s["date"] and s["date"] <= last]


def year_lines(year: int) -> List[str]:
    out = []
    for r in vehicles():
        first, last = f"{year}-01-01", f"{year}-12-31"
        dist = driven(r, first, last)
        spent = sum(e["cost"] for e in _entries(r, "fuel") + _entries(r, "services")
                    if first <= e["date"] <= last and _number(e.get("cost")))
        if dist or spent:
            out.append(f"{r['name']} {dist:,.0f} {r['unit']}" + (f", {spent:,.2f} on fuel and services" if spent else ""))
    return out


# ------------------------------------------------------------------ formatting

def _when(s: Dict[str, Any], r: Dict[str, Any]) -> str:
    bits = []
    if s["left"] is not None:
        bits.append(f"{abs(s['left']):,.0f} {r['unit']} {'ago' if s['left'] <= 0 else 'to go'}")
    if s["date"]:
        bits.append(("around " if s["by"] == "distance" else "") + s["date"])
    return f" ({', '.join(bits)})" if bits else ""


def format_report(r: Dict[str, Any], days: int) -> str:
    first = (clock.today() - timedelta(days=days - 1)).isoformat()
    u = r["unit"]
    lines = [f"{r['name']} [id={r['id']}]: odometer {current(r):,.0f} {u}"]
    speed = pace(r)
    if speed is not None:
        lines.append(f"Driving: about {speed * 30.44:,.0f} {u} a month lately.")
    c = consumption(r, first)
    if c:
        per = f"{c['per100']:.1f} per 100 {u}"
        lines.append(f"Consumption: {per} (full tank to full tank, {c['distance']:,.0f} {u} in the last {kit.plural(days, 'day')}).")
    else:
        lines.append("Consumption: needs two full tanks with odometer readings.")
    money = costs(r, first)
    dist = driven(r, first)
    if money["fuel"] or money["service"]:
        # a cost per km over a few km means nothing, so it waits for some distance
        per_km = f", {(money['fuel'] + money['service']) / dist:.2f} per {u}" if dist >= MIN_PER_KM_DISTANCE else ""
        lines.append(f"Spent in the last {kit.plural(days, 'day')}: fuel {money['fuel']:,.2f}, services {money['service']:,.2f}"
                     f" over {dist:,.0f} {u}{per_km}.")
    due = services_due(r)
    if due:
        lines.append("Services:")
        lines += [f"- {s['what']}: {s['state']}{_when(s, r)}, last {s['last']}" for s in due]
    recent = sorted([("fuel", e) for e in _entries(r, "fuel")] + [("service", e) for e in _entries(r, "services")],
                    key=lambda x: (x[1]["date"], x[1]["odometer"]))[-5:]
    if recent:
        lines.append("Recent entries:")
        for kind, e in reversed(recent):
            cost = f", {e['cost']:,.2f}" if _number(e.get("cost")) else ""
            if kind == "fuel":
                lines.append(f"  {e['date']} fuel {e['amount']:g}{'' if e.get('full', True) else ' (not full)'}{cost} at "
                             f"{e['odometer']:,.0f} {u} [entry={e['id']}]")
            else:
                lines.append(f"  {e['date']} {e['what']}{cost} at {e['odometer']:,.0f} {u} [entry={e['id']}]")
    return "\n".join(lines)


def _expense(dispatch, inp: Dict[str, Any], amount: Optional[float], category: str, note: str, day: str) -> str:
    if dispatch is None or not amount or str(inp.get("log_expense", True)).strip().lower() in ("false", "no", "0"):
        return ""
    out = dispatch("log_expense", {"amount": amount, "category": category, "notes": note, "date": day})
    return "\n" + str(out).splitlines()[0]


def run_tool(name: str, inp: Dict[str, Any], dispatch=None, **_ctx: Any) -> str:
    try:
        if name == "add_vehicle":
            r = add_vehicle(inp.get("name"), inp.get("odometer"), inp.get("unit"))
            return (f"Vehicle added: {r['name']} at {r['odometer']:,.0f} {r['unit']} [id={r['id']}]. "
                    f"Log fill-ups with log_fuel and services with log_vehicle_service.")
        if name == "log_fuel":
            full = inp.get("full", True)
            if isinstance(full, str):
                key = full.strip().lower()
                if key not in ("true", "yes", "1", "false", "no", "0"):
                    raise ValueError("full must be true or false.")
                full = key in ("true", "yes", "1")
            res = log_fuel(inp.get("vehicle"), inp.get("amount"), inp.get("cost"), inp.get("odometer"), full, inp.get("date"))
            r, e = res["vehicle"], res["entry"]
            out = f"Fuel logged for {r['name']}: {e['amount']:g} at {e['odometer']:,.0f} {r['unit']} [entry={e['id']}]."
            c = consumption(r)
            if c and e.get("full", True):
                out += f" Consumption so far: {c['per100']:.1f} per 100 {r['unit']}."
            return out + _expense(dispatch, inp, e.get("cost"), "car", f"{r['name']}: fuel", e["date"])
        if name == "log_vehicle_service":
            res = log_service(inp.get("vehicle"), inp.get("what"), inp.get("cost"), inp.get("odometer"),
                              inp.get("every_km"), inp.get("every_months"), inp.get("date"))
            r, e = res["vehicle"], res["entry"]
            out = f"Service logged for {r['name']}: {e['what']} at {e['odometer']:,.0f} {r['unit']} [entry={e['id']}]."
            nxt = next((s for s in services_due(r) if s["what"].lower() == e["what"].lower()), None)
            if nxt:
                out += f" Next one{_when(nxt, r)}."
            return out + _expense(dispatch, inp, e.get("cost"), "car", f"{r['name']}: {e['what']}", e["date"])
        if name == "get_vehicle_report":
            days = inp.get("days")
            days = DEFAULT_DAYS if days in (None, "") else days
            if isinstance(days, bool) or not isinstance(days, (int, float)) or days != int(days) or not 30 <= days <= 3650:
                raise ValueError("days must be a whole number from 30 to 3650.")
            rows = vehicles()
            if not rows:
                return "No vehicles yet. Add one with add_vehicle."
            if inp.get("vehicle") in (None, "") and len(rows) > 1:
                return "\n\n".join(format_report(r, int(days)) for r in rows)
            r = _resolve(_load(), inp.get("vehicle"))
            if not valid(r):
                raise ValueError(f"'{r.get('name')}' cannot be read; see get_repair_suggestions.")
            return format_report(r, int(days))
        if name == "delete_vehicle_entry":
            res = delete_entry(inp.get("vehicle"), inp.get("entry"))
            e = res["entry"]
            what = "fuel" if res["kind"] == "fuel" else e.get("what")
            return (f"Removed {what} of {e.get('date')} from {res['vehicle']['name']}. "
                    f"If its cost was logged as an expense, delete that one too.")
        if name == "delete_vehicle":
            return f"Deleted {delete_vehicle(inp.get('vehicle')).get('name')} with its log."
    except (ValueError, TypeError) as e:
        verb = {"add_vehicle": "Vehicle not added", "log_fuel": "Fuel not logged", "log_vehicle_service": "Service not logged",
                "get_vehicle_report": "Cannot show the vehicle", "delete_vehicle_entry": "Entry not removed"}.get(name, "Vehicle not deleted")
        return f"{verb}: {e}"
    return f"Unknown vehicle tool: {name}"
