"""
Hermes Life OS - Home Inventory
=================================
What you own that is worth something, room by room: the TV, the laptop, the
bike, the ring. With its value, when it was bought, the serial number and where
the receipt is. After a theft, a fire or a flood an insurer asks for exactly
this list, and nobody can write it from memory.

`get_inventory` totals the value by room and, in its insurance view, lists the
gaps an insurer would ask about: items with no value, no serial number or no
receipt. An item with a warranty is also added to your expiry dates
(category warranty), so the end of the warranty is reminded like any other.

Stored in inventory.json as {"id", "name", "room", "value", "purchased",
"serial", "receipt", "notes", "expiry_id", "created"} dicts. Values have no
currency. No network call is made by this module.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

MAX_ITEMS = 2000
MAX_NAME = 60
MAX_ROOM = 30
MAX_SERIAL = 60
MAX_RECEIPT = 120
MAX_NOTES = 200
MAX_VALUE = 100_000_000
MAX_WARRANTY_MONTHS = 240
SERIAL_FROM = 200          # a serial number is worth asking for from this value up
VIEWS = ("rooms", "insurance")


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_inventory(), lambda r: _storage().save_inventory(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("name"), str) or not row["name"].strip() or not isinstance(row.get("room"), str):
        return False
    if row.get("value") is not None and (not _number(row["value"]) or row["value"] < 0):
        return False
    if row.get("purchased") not in (None, ""):
        try:
            clock.parse_day(row["purchased"])
        except ValueError:
            return False
    return True


def _value(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip().replace(",", ""))
        except ValueError:
            raise ValueError("value must be a number.") from None
    if not _number(value) or not 0 <= value <= MAX_VALUE:
        raise ValueError("value must be a number of 0 or more.")
    return round(float(value), 2)


def _purchased(value: Any) -> Optional[str]:
    if value in (None, ""):
        return None
    day = clock.parse_day(str(value)).isoformat()
    if day > clock.today_str():
        raise ValueError("the purchase date cannot be in the future.")
    return day


def _room(value: Any) -> str:
    return kit.clean_text(value, "room", MAX_ROOM, required=False).lower() or "other"


def _warranty(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not _number(value) or value != int(value) or not 1 <= value <= MAX_WARRANTY_MONTHS:
        raise ValueError(f"warranty_months must be a whole number from 1 to {MAX_WARRANTY_MONTHS}.")
    return int(value)


def items() -> List[Dict[str, Any]]:
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)), key=lambda r: (r["room"], r["name"].lower()))


# ------------------------------------------------------------------ operations

def _add_warranty(name: str, purchased: Optional[str], months: int) -> Dict[str, Any]:
    import expiries
    start = clock.parse_day(purchased) if purchased else clock.today()
    end = clock.add_months(start, months)
    if end <= clock.today():
        raise ValueError(f"a {months}-month warranty from {start.isoformat()} has already ended.")
    return expiries.add_expiry(f"{name} warranty"[:expiries.MAX_NAME], end.isoformat(), None, "warranty",
                               "From the home inventory")


def add_item(name: Any, room: Any = None, value: Any = None, purchased: Any = None, serial: Any = None,
             receipt: Any = None, warranty_months: Any = None, notes: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    row = {"id": kit.new_id(), "name": clean, "room": _room(room), "value": _value(value),
           "purchased": _purchased(purchased), "serial": kit.clean_text(serial, "serial", MAX_SERIAL, required=False),
           "receipt": kit.clean_text(receipt, "receipt", MAX_RECEIPT, required=False),
           "notes": kit.clean_text(notes, "notes", MAX_NOTES, required=False), "expiry_id": None,
           "created": clock.today_str()}
    months = _warranty(warranty_months)
    rows = _load()
    if len(rows) >= MAX_ITEMS:
        raise ValueError(f"your inventory already holds {MAX_ITEMS} items.")
    if any(str(r.get("name", "")).lower() == clean.lower() and r.get("room") == row["room"] for r in kit.only_dicts(rows)):
        raise ValueError(f"'{clean}' is already in the {row['room']}. Give it a distinct name, for example with the model.")
    warranty = _add_warranty(clean, row["purchased"], months) if months else None
    if warranty:
        row["expiry_id"] = warranty.get("id")
    rows = _load()
    rows.append(row)
    _storage().save_inventory(rows)
    return {"item": row, "warranty": warranty}


def update_item(ref: Any, fields: Any) -> Dict[str, Any]:
    kit.check_fields(fields, ("name", "room", "value", "purchased", "serial", "receipt", "notes"))
    rows = _load()
    row = kit.resolve(rows, ref, "item", "name", "get_inventory")
    changes: Dict[str, Any] = {}
    if "name" in fields:
        changes["name"] = kit.clean_text(fields["name"], "name", MAX_NAME)
    if "room" in fields:
        changes["room"] = _room(fields["room"])
    if "value" in fields:
        changes["value"] = _value(fields["value"])
    if "purchased" in fields:
        changes["purchased"] = _purchased(fields["purchased"])
    for key, limit in (("serial", MAX_SERIAL), ("receipt", MAX_RECEIPT), ("notes", MAX_NOTES)):
        if key in fields:
            changes[key] = kit.clean_text(fields[key], key, limit, required=False)
    row.update(changes)
    _storage().save_inventory(rows)
    return row


def delete_item(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "item", "name", "get_inventory")
    _storage().save_inventory([r for r in rows if r is not row])
    return row


# ------------------------------------------------------------------ reporting

def gaps(row: Dict[str, Any]) -> List[str]:
    out = []
    if row.get("value") is None:
        out.append("no value")
    elif row["value"] >= SERIAL_FROM and not row.get("serial"):
        out.append("no serial number")
    if not row.get("receipt") and (row.get("value") or 0) >= SERIAL_FROM:
        out.append("no receipt")
    return out


def _fmt_item(r: Dict[str, Any], show_room: bool = False) -> str:
    value = f"{r['value']:,.2f}" if r.get("value") is not None else "no value"
    bits = [value]
    if r.get("purchased"):
        bits.append(f"bought {r['purchased']}")
    if r.get("serial"):
        bits.append(f"serial {r['serial']}")
    if r.get("receipt"):
        bits.append(f"receipt: {r['receipt']}")
    room = f" ({r['room']})" if show_room else ""
    return f"{r['name']}{room}: {', '.join(bits)} [id={r.get('id')}]"


def format_rooms(rows: List[Dict[str, Any]]) -> str:
    total = sum(r.get("value") or 0 for r in rows)
    by: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(r["room"], []).append(r)
    lines = [f"Home inventory: {kit.plural(len(rows), 'item')}, {total:,.2f} in total."]
    for room in sorted(by, key=lambda k: -sum(x.get("value") or 0 for x in by[k])):
        sub = sum(x.get("value") or 0 for x in by[room])
        lines.append(f"{room.capitalize()} ({sub:,.2f}):")
        lines += [f"- {_fmt_item(r)}" for r in by[room]]
    return "\n".join(lines)


def format_insurance(rows: List[Dict[str, Any]]) -> str:
    total = sum(r.get("value") or 0 for r in rows)
    lines = [f"For your insurer: {kit.plural(len(rows), 'item')} worth {total:,.2f}."]
    by_room: Dict[str, float] = {}
    for r in rows:
        by_room[r["room"]] = by_room.get(r["room"], 0) + (r.get("value") or 0)
    lines.append("By room: " + ", ".join(f"{k} {v:,.2f}" for k, v in sorted(by_room.items(), key=lambda kv: -kv[1])))
    top = sorted((r for r in rows if r.get("value")), key=lambda r: -r["value"])[:10]
    if top:
        lines.append("Most valuable:")
        lines += [f"- {_fmt_item(r, True)}" for r in top]
    missing = [(r, gaps(r)) for r in rows if gaps(r)]
    if missing:
        lines.append(f"Gaps to fill ({len(missing)}):")
        lines += [f"- {r['name']} ({r['room']}): {', '.join(g)}" for r, g in missing[:20]]
        if len(missing) > 20:
            lines.append(f"... and {len(missing) - 20} more")
        lines.append("Fill them with update_inventory_item; a photo of the item next to its receipt helps too.")
    else:
        lines.append("No gaps: every item has a value, and the valuable ones a serial number and a receipt.")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "add_inventory_item":
            res = add_item(inp.get("name"), inp.get("room"), inp.get("value"), inp.get("purchased"), inp.get("serial"),
                           inp.get("receipt"), inp.get("warranty_months"), inp.get("notes"))
            r = res["item"]
            out = f"Added to the {r['room']}: {_fmt_item(r)}."
            if res["warranty"]:
                out += f" Warranty until {res['warranty']['date']} added to your expiry dates."
            g = gaps(r)
            if g:
                out += f" Missing for insurance: {', '.join(g)}."
            return out
        if name == "get_inventory":
            view = str(inp.get("view") or "rooms").strip().lower()
            if view not in VIEWS:
                raise ValueError(f"view must be one of {', '.join(VIEWS)}.")
            rows = items()
            for key in ("room", "query"):
                if inp.get(key) is not None and not isinstance(inp.get(key), str):
                    raise ValueError(f"{key} must be text.")
            if (inp.get("room") or "").strip():
                rows = [r for r in rows if r["room"] == inp["room"].strip().lower()]
            if (inp.get("query") or "").strip():
                words = inp["query"].lower().split()
                rows = [r for r in rows if all(w in f"{r['name']} {r.get('serial') or ''} {r.get('notes') or ''}".lower()
                                               for w in words)]
            if not rows:
                return ("Nothing matches." if (inp.get("room") or inp.get("query")) else
                        "Your home inventory is empty. Add what is worth something with add_inventory_item.")
            return format_insurance(rows) if view == "insurance" else format_rooms(rows)
        if name == "update_inventory_item":
            return "Updated: " + _fmt_item(update_item(inp.get("item"), inp.get("fields")), True)
        if name == "delete_inventory_item":
            r = delete_item(inp.get("item"))
            tail = " Its warranty stays in your expiry dates." if r.get("expiry_id") else ""
            return f"Removed {r.get('name')} from the inventory.{tail}"
    except (ValueError, TypeError) as e:
        verb = {"add_inventory_item": "Item not added", "get_inventory": "Cannot show the inventory"}.get(name, "Item not changed")
        return f"{verb}: {e}"
    return f"Unknown inventory tool: {name}"
