"""
Hermes Life OS - Think Before You Buy
=======================================
A waiting list for purchases: write down the thing you want, wait a while
(14 days by default), then decide. Hermes says when the wait is over, keeps
what you decided and adds up the money you chose not to spend.

Stored in wishes.json as {"id", "name", "price", "reason", "category",
"added", "wait_days", "status", "decided", "paid"} dicts; `status` is waiting,
bought or skipped. No network call is made by this module.
"""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

MAX_ITEMS = 500
MAX_NAME = 80
MAX_REASON = 160
MAX_CATEGORY = 30
MAX_PRICE = 10_000_000
DEFAULT_WAIT = 14
MAX_WAIT = 365
STATUSES = ("waiting", "bought", "skipped")
FILTERS = ("open", "ready", "decided", "all")


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_wishes(), lambda r: _storage().save_wishes(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _price(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            raise ValueError("the price must be a number above 0.") from None
    if not _number(value) or not 0 < value <= MAX_PRICE or round(value, 2) <= 0:
        raise ValueError("the price must be a number above 0.")
    return round(float(value), 2)


def _wait(value: Any) -> int:
    if value is None or value == "":
        return DEFAULT_WAIT
    if not _number(value) or value != int(value) or not 0 <= value <= MAX_WAIT:
        raise ValueError(f"wait_days must be a whole number from 0 to {MAX_WAIT}.")
    return int(value)


def _category(value: Any) -> str:
    return kit.clean_text(value, "category", MAX_CATEGORY, required=False).lower() or "shopping"


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("name"), str) or not row["name"].strip() or row.get("status") not in STATUSES:
        return False
    wait = row.get("wait_days")
    if not _number(wait) or wait != int(wait) or not 0 <= wait <= MAX_WAIT:
        return False
    if any(row.get(k) is not None and not _number(row.get(k)) for k in ("price", "paid")):
        return False
    try:
        clock.parse_day(row.get("added"))
    except ValueError:
        return False
    return True


def ready_on(row: Dict[str, Any]) -> str:
    return (clock.parse_day(row["added"]) + timedelta(days=int(row["wait_days"]))).isoformat()


def days_left(row: Dict[str, Any]) -> int:
    return (clock.parse_day(ready_on(row)) - clock.today()).days


# ------------------------------------------------------------------ operations

def add_wish(name: Any, price: Any = None, wait_days: Any = None, reason: Any = None, category: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    item = {"id": kit.new_id(), "name": clean, "price": _price(price),
            "reason": kit.clean_text(reason, "reason", MAX_REASON, required=False), "category": _category(category),
            "added": clock.today_str(), "wait_days": _wait(wait_days), "status": "waiting", "decided": None, "paid": None}
    rows = _load()
    if len(rows) >= MAX_ITEMS:
        raise ValueError(f"you already have {MAX_ITEMS} entries; delete some old ones first.")
    if any(r.get("status") == "waiting" and str(r.get("name", "")).lower() == clean.lower() for r in kit.only_dicts(rows)):
        raise ValueError(f"'{clean}' is already on the waiting list.")
    rows.append(item)
    _storage().save_wishes(rows)
    return item


def _resolve(rows: List[Any], ref: Any) -> Dict[str, Any]:
    """An id, else a full name, else words from a name. Within each step a waiting
    entry wins over decided ones, and a full name always wins over a partial one."""
    pool = kit.only_dicts(rows)
    key = ref.strip().lower() if isinstance(ref, str) else ""
    if key:
        for r in pool:
            if str(r.get("id", "")).lower() == key:
                return r
        exact = [r for r in pool if str(r.get("name", "")).lower() == key]
        if exact:
            return next((r for r in exact if r.get("status") == "waiting"), exact[-1])
        waiting = [r for r in pool if r.get("status") == "waiting" and key in str(r.get("name", "")).lower()]
        if waiting:
            pool = waiting
    return kit.resolve(pool, ref, "item", "name", "get_wishes")


def decide_wish(ref: Any, decision: Any, price: Any = None) -> Dict[str, Any]:
    key = str(decision or "").strip().lower()
    key = {"buy": "bought", "skip": "skipped", "drop": "skipped"}.get(key, key)
    if key not in ("bought", "skipped"):
        raise ValueError("decision must be bought or skipped.")
    paid = _price(price)
    rows = _load()
    item = _resolve(rows, ref)
    if item.get("status") != "waiting":
        raise ValueError(f"'{item.get('name')}' was already decided ({item.get('status')}). "
                         f"Reopen it with update_wish(wish, {{'status': 'waiting'}}).")
    early = days_left(item) if valid(item) else 0
    item["status"] = key
    item["decided"] = clock.today_str()
    item["paid"] = (paid if paid is not None else item.get("price")) if key == "bought" else None
    _storage().save_wishes(rows)
    return {"item": item, "early": max(0, early)}


def update_wish(ref: Any, fields: Any) -> Dict[str, Any]:
    kit.check_fields(fields, ("name", "price", "wait_days", "reason", "category", "status"))
    rows = _load()
    item = _resolve(rows, ref)
    changes: Dict[str, Any] = {}
    if "name" in fields:
        changes["name"] = kit.clean_text(fields["name"], "name", MAX_NAME)
    if "price" in fields:
        changes["price"] = _price(fields["price"])
    if "wait_days" in fields:
        changes["wait_days"] = _wait(fields["wait_days"])
    if "reason" in fields:
        changes["reason"] = kit.clean_text(fields["reason"], "reason", MAX_REASON, required=False)
    if "category" in fields:
        changes["category"] = _category(fields["category"])
    if "status" in fields:
        if str(fields["status"]).strip().lower() != "waiting":
            raise ValueError("status can only be set back to waiting; use decide_wish to buy or skip.")
        changes.update(status="waiting", decided=None, paid=None)
    name = changes.get("name", item.get("name"))
    if changes.get("status", item.get("status")) == "waiting" and ("name" in changes or "status" in changes) and any(
            r is not item and r.get("status") == "waiting" and str(r.get("name", "")).lower() == str(name).lower()
            for r in kit.only_dicts(rows)):
        raise ValueError(f"'{name}' is already on the waiting list.")
    item.update(changes)
    _storage().save_wishes(rows)
    return item


def delete_wish(ref: Any) -> Dict[str, Any]:
    rows = _load()
    item = _resolve(rows, ref)
    _storage().save_wishes([r for r in rows if r is not item])
    return item


# ------------------------------------------------------------------ reporting

def listing(which: str = "open") -> List[Dict[str, Any]]:
    """Readable entries: waiting ones by the day the wait ends, decided ones newest first."""
    rows = [r for r in kit.only_dicts(_load()) if valid(r)]
    waiting = sorted((r for r in rows if r["status"] == "waiting"), key=lambda r: (ready_on(r), r["name"].lower()))
    decided = sorted((r for r in rows if r["status"] != "waiting"), key=lambda r: str(r.get("decided")), reverse=True)
    if which == "open":
        return waiting
    if which == "ready":
        return [r for r in waiting if days_left(r) <= 0]
    if which == "decided":
        return decided
    return waiting + decided


def totals() -> Dict[str, Any]:
    rows = [r for r in kit.only_dicts(_load()) if valid(r)]
    skipped = [r for r in rows if r["status"] == "skipped"]
    bought = [r for r in rows if r["status"] == "bought"]
    return {"skipped": len(skipped), "not_spent": sum(r.get("price") or 0 for r in skipped),
            "bought": len(bought), "paid": sum(r.get("paid") or 0 for r in bought),
            "waiting_value": sum(r.get("price") or 0 for r in rows if r["status"] == "waiting")}


def nudges(max_items: int = 1) -> List[str]:
    return [f"The wait is over for '{r['name']}': still want it? (decide_wish: bought or skipped)"
            for r in listing("ready")[:max_items]]


def agenda_lines() -> List[str]:
    return [f"{r['name']}" + (f" ({r['price']:.2f})" if r.get("price") else "") + " - buy or skip?"
            for r in listing("ready")[:5]]


# ------------------------------------------------------------------ formatting

def format_wish(r: Dict[str, Any]) -> str:
    price = f" ({r['price']:.2f})" if r.get("price") else ""
    if r["status"] == "waiting":
        left = days_left(r)
        state = "ready to decide" if left <= 0 else f"wait until {ready_on(r)} ({kit.when_text(left)})"
    elif r["status"] == "bought":
        state = f"bought {r.get('decided')}" + (f" for {r['paid']:.2f}" if r.get("paid") else "")
    else:
        state = f"skipped {r.get('decided')}"
    why = f" - {r['reason']}" if r.get("reason") else ""
    return f"{r['name']}{price}: {state}{why} [id={r.get('id', '?')}]"


def format_all(rows: List[Dict[str, Any]], which: str) -> str:
    t = totals()
    tail = ""
    if t["skipped"]:
        tail = f"\nSkipped so far: {kit.plural(t['skipped'], 'item')}, {t['not_spent']:.2f} not spent."
    if not rows:
        head = {"open": "Nothing is waiting. Add something you want with add_wish.", "ready": "Nothing is ready to decide.",
                "decided": "Nothing has been decided yet.", "all": "The waiting list is empty."}[which]
        return head + tail
    head = kit.plural(len(rows), "item")
    if which == "open" and t["waiting_value"]:
        head += f", {t['waiting_value']:.2f} waiting"
    return head + ":\n" + "\n".join(f"- {format_wish(r)}" for r in rows) + tail


def run_tool(name: str, inp: Dict[str, Any], dispatch=None, **_ctx: Any) -> str:
    try:
        if name == "add_wish":
            item = add_wish(inp.get("name"), inp.get("price"), inp.get("wait_days"), inp.get("reason"), inp.get("category"))
            return "Added to the waiting list: " + format_wish(item)
        if name == "get_wishes":
            which = str(inp.get("filter") or "open").strip().lower()
            if which not in FILTERS:
                raise ValueError(f"filter must be one of {', '.join(FILTERS)}.")
            return format_all(listing(which), which)
        if name == "decide_wish":
            r = decide_wish(inp.get("wish"), inp.get("decision"), inp.get("price"))
            item = r["item"]
            early = f" (decided {kit.plural(r['early'], 'day')} before the wait ended)" if r["early"] else ""
            if item["status"] == "skipped":
                saved = f" {item['price']:.2f} not spent." if item.get("price") else ""
                return f"Skipped '{item['name']}'{early}.{saved}"
            line = ""
            if dispatch is not None and item.get("paid") and str(inp.get("log_expense", True)).strip().lower() not in ("false", "no", "0"):
                out = dispatch("log_expense", {"amount": item["paid"], "category": item.get("category") or "shopping",
                                               "notes": item["name"]})
                line = "\n" + str(out).splitlines()[0]
            return f"Marked '{item['name']}' as bought{early}.{line}"
        if name == "update_wish":
            item = update_wish(inp.get("wish"), inp.get("fields"))
            return "Updated: " + (format_wish(item) if valid(item) else str(item.get("name")))
        if name == "delete_wish":
            return f"Deleted '{delete_wish(inp.get('wish')).get('name')}' from the waiting list."
    except (ValueError, TypeError) as e:
        verb = {"add_wish": "Item not added", "get_wishes": "Cannot show the waiting list",
                "decide_wish": "Not decided"}.get(name, "Item not changed")
        return f"{verb}: {e}"
    return f"Unknown waiting list tool: {name}"
