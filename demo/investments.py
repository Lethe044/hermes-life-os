"""
Hermes Life OS - Investment Portfolio
=======================================
A manual record of what you invest in: stocks, funds and ETFs, bonds, crypto,
gold, real estate, cash. You log each buy, sell and dividend; Hermes works out
the units you hold, the cost basis (average cost method), unrealized and
realized gains, dividends received and the allocation by asset class. Prices
are never fetched: you tell Hermes the latest price with update_price (a buy
or sell also counts as a price when it is the newest one).

With a target allocation (set_target_allocation, e.g. 60% stocks, 30% bonds,
10% gold) the portfolio shows how far each class has drifted, and
suggest_rebalance says how much to buy or sell of each class to get back on
target. A price older than 45 days and a drift over 5 points become nudges.

Stored in portfolio.json as {"id", "name", "symbol", "asset_class", "trades",
"price", "price_date", "created"} dicts, one per holding. A trade is {"id",
"date", "kind", "units", "price", "amount", "fee"} with `kind` buy, sell or
dividend (a dividend only has `amount`, the cash received). The target
allocation is one more row of the same file: {"id", "kind": "targets",
"targets": {asset_class: percent}}. No network call is made by this module.
"""

from __future__ import annotations

import json
import math
from datetime import date as _date
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

MAX_HOLDINGS = 300
MAX_TRADES = 5000
MAX_NAME = 60
MAX_SYMBOL = 15
MAX_UNITS = 1e12
MAX_PRICE = 1e12
MAX_MONEY = 1e13
CLASSES = ("stocks", "bonds", "funds", "crypto", "cash", "gold", "real_estate", "other")
KINDS = ("buy", "sell", "dividend")
OLD_PRICE_DAYS = 30          # shown as "price from N days ago"
STALE_PRICE_DAYS = 45        # nudged
ON_TARGET_POINTS = 2.0       # suggest_rebalance leaves a class alone within this
DRIFT_NUDGE_POINTS = 5.0     # nudges and the agenda speak up above this
MAX_TRADES_SHOWN = 20
EPS = 1e-9
_CLASS_ALIASES = {
    "stock": "stocks", "equity": "stocks", "equities": "stocks", "share": "stocks", "shares": "stocks",
    "bond": "bonds", "fixed income": "bonds", "treasury": "bonds", "treasuries": "bonds",
    "fund": "funds", "etf": "funds", "etfs": "funds", "index fund": "funds", "index funds": "funds",
    "mutual fund": "funds", "mutual funds": "funds",
    "cryptocurrency": "crypto", "cryptocurrencies": "crypto", "coin": "crypto", "coins": "crypto",
    "money market": "cash", "deposit": "cash", "deposits": "cash",
    "precious metals": "gold", "precious metal": "gold", "metals": "gold", "silver": "gold",
    "real estate": "real_estate", "real-estate": "real_estate", "realestate": "real_estate",
    "property": "real_estate", "reit": "real_estate", "reits": "real_estate",
}
_KIND_ALIASES = {"bought": "buy", "purchase": "buy", "sold": "sell", "div": "dividend", "dividends": "dividend",
                 "distribution": "dividend", "interest": "dividend", "coupon": "dividend"}


def _storage():
    import storage
    return storage


def _load() -> List[Any]:
    return kit.load_rows(lambda: _storage().load_portfolio(), lambda r: _storage().save_portfolio(r))


def _save(rows: List[Any]) -> None:
    _storage().save_portfolio(rows)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _num(value: Any, what: str, high: float, required: bool = True, positive: bool = True) -> Optional[float]:
    """A number above 0 (or 0 and up when not `positive`) and up to `high`; text like "1,250.5" is read too."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValueError(f"give the {what}.")
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip().replace(",", ""))
        except ValueError:
            raise ValueError(f"{what} must be a number.") from None
    low_ok = _number(value) and (value > 0 if positive else value >= 0)
    if not low_ok or value > high:
        raise ValueError(f"{what} must be a number {'above 0' if positive else 'from 0'} and up to {high:,.0f}.")
    return float(value)


def _day_ok(value: Any) -> bool:
    try:
        clock.parse_day(value)
        return True
    except ValueError:
        return False


def _is_targets(row: Any) -> bool:
    return isinstance(row, dict) and row.get("kind") == "targets"


def _asset_class(value: Any) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return "other"
    if not isinstance(value, str):
        raise ValueError(f"asset_class must be one of {', '.join(CLASSES)}.")
    key = " ".join(value.strip().lower().split())
    key = _CLASS_ALIASES.get(key, key)
    if key not in CLASSES:
        raise ValueError(f"asset_class must be one of {', '.join(CLASSES)}.")
    return key


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row, dict):
        return False
    if _is_targets(row):
        t = row.get("targets")
        return isinstance(t, dict) and bool(t) and all(
            k in CLASSES and _number(v) and 0 <= v <= 100 for k, v in t.items())
    if not isinstance(row.get("name"), str) or not row["name"].strip() or row.get("asset_class") not in CLASSES:
        return False
    if row.get("symbol") is not None and not isinstance(row.get("symbol"), str):
        return False
    if row.get("trades") is not None and not isinstance(row.get("trades"), list):
        return False
    if row.get("price") is not None and (not _number(row["price"]) or row["price"] < 0):
        return False
    return row.get("price_date") in (None, "") or _day_ok(row.get("price_date"))


def repair_hint(row: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    if valid(row):
        return None
    rid = row.get("id") if isinstance(row, dict) else None
    if _is_targets(row):
        return ("an unusable target allocation",
                "set_target_allocation(targets={'stocks': 60, 'bonds': 40}) to replace it")
    return ("no name, an unknown asset class, or an unusable price or trade list",
            f"delete_holding(holding={rid!r}) and add it again with add_holding")


def trades(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The usable trades of a holding, oldest first (same-day trades keep the order they were logged in)."""
    out = []
    for t in row.get("trades") if isinstance(row.get("trades"), list) else []:
        if not isinstance(t, dict) or t.get("kind") not in KINDS or not _day_ok(t.get("date")):
            continue
        if t["kind"] == "dividend":
            if not _number(t.get("amount")) or t["amount"] <= 0:
                continue
        elif not (_number(t.get("units")) and t["units"] > 0 and _number(t.get("price")) and t["price"] >= 0):
            continue
        out.append(t)
    return sorted(out, key=lambda t: clock.parse_day(t["date"]))


def _fee(t: Dict[str, Any]) -> float:
    return float(t["fee"]) if _number(t.get("fee")) and t["fee"] > 0 else 0.0


def position(row: Dict[str, Any]) -> Dict[str, Any]:
    """Units held, cost basis, realized gains [(date, gain)] and dividends [(date, amount)].
    Average cost: a sale takes its share of the cost basis with it. A sale of more units than
    held (only possible in hand-edited data) counts as selling what there was."""
    units = cost = 0.0
    realized: List[Tuple[str, float]] = []
    dividends: List[Tuple[str, float]] = []
    for t in trades(row):
        day = clock.parse_day(t["date"]).isoformat()
        if t["kind"] == "buy":
            units += t["units"]
            cost += t["units"] * t["price"] + _fee(t)
        elif t["kind"] == "sell":
            sold = min(float(t["units"]), units)
            if sold <= EPS:
                continue
            part = cost * sold / units
            realized.append((day, sold * t["price"] - _fee(t) - part))
            units -= sold
            cost -= part
            if units <= EPS:
                units = cost = 0.0
        else:
            dividends.append((day, float(t["amount"])))
    return {"units": units, "cost": cost, "realized": realized, "dividends": dividends}


def _sell_problem(row: Dict[str, Any], items: List[Dict[str, Any]], since: str) -> Optional[str]:
    """Why the trade list `items` (in log order) sells more than held on or after `since`, or None."""
    units = 0.0
    for t in trades({"trades": items}):
        if t["kind"] == "buy":
            units += t["units"]
        elif t["kind"] == "sell":
            if t["units"] > units + EPS and clock.parse_day(t["date"]).isoformat() >= since:
                return (f"you hold only {_units(units)} {_unit_word(units)} of {_label(row)} on {t['date']}, "
                        f"so {_units(t['units'])} cannot be sold then")
            units = max(0.0, units - t["units"])
    return None


def price_age(row: Dict[str, Any]) -> Optional[int]:
    if not _number(row.get("price")) or not _day_ok(row.get("price_date")):
        return None
    return (clock.today() - clock.parse_day(row["price_date"])).days


def holdings() -> List[Dict[str, Any]]:
    return sorted((r for r in kit.only_dicts(_load()) if not _is_targets(r) and valid(r)),
                  key=lambda r: r["name"].lower())


def targets() -> Optional[Dict[str, float]]:
    rows = [r for r in kit.only_dicts(_load()) if _is_targets(r) and valid(r)]
    return {k: float(v) for k, v in rows[-1]["targets"].items() if v > 0} if rows else None


def _resolve(rows: List[Any], ref: Any) -> Dict[str, Any]:
    pool = [r for r in kit.only_dicts(rows) if not _is_targets(r)]
    usable = [r for r in pool if valid(r)]
    if ref in (None, "") and len(usable) == 1:
        return usable[0]
    if isinstance(ref, str) and ref.strip():
        key = ref.strip().lower()
        by_symbol = [r for r in pool if isinstance(r.get("symbol"), str) and r["symbol"].lower() == key]
        if len(by_symbol) == 1:
            return by_symbol[0]
    return kit.resolve(pool, ref, "holding", "name", "get_portfolio")


def _usable(rows: List[Any], ref: Any) -> Dict[str, Any]:
    row = _resolve(rows, ref)
    if not valid(row):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    return row


# ------------------------------------------------------------------ numbers

def snapshot() -> Dict[str, Any]:
    """Every holding with its numbers, the totals and the allocation by asset class."""
    items = []
    for r in holdings():
        pos = position(r)
        priced = _number(r.get("price"))
        value = pos["units"] * r["price"] if priced else None
        items.append({"row": r, **pos, "value": value})
    total = sum(i["value"] for i in items if i["value"] is not None)
    by_class: Dict[str, float] = {}
    for i in items:
        if i["value"]:
            by_class[i["row"]["asset_class"]] = by_class.get(i["row"]["asset_class"], 0.0) + i["value"]
    goal = targets()
    classes = [c for c in CLASSES if c in by_class or (goal and c in goal)]
    alloc = []
    for c in classes:
        pct = by_class.get(c, 0.0) / total * 100 if total > 0 else 0.0
        target = (goal or {}).get(c, 0.0) if goal else None
        alloc.append({"class": c, "value": by_class.get(c, 0.0), "pct": pct, "target": target,
                      "drift": pct - target if target is not None else None})
    alloc.sort(key=lambda a: -a["value"])
    return {"items": items, "total": total, "alloc": alloc, "targets": goal}


def _year_sums(year: int) -> Dict[str, Any]:
    first, last = f"{year}-01-01", f"{year}-12-31"
    gains = [g for r in holdings() for d, g in position(r)["realized"] if first <= d <= last]
    divs = [a for r in holdings() for d, a in position(r)["dividends"] if first <= d <= last]
    return {"sells": len(gains), "realized": sum(gains), "dividends": sum(divs), "dividend_count": len(divs)}


def _worst_drift(snap: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not snap["targets"] or snap["total"] <= 0:
        return None
    worst = max(snap["alloc"], key=lambda a: abs(a["drift"]), default=None)
    return worst if worst and abs(worst["drift"]) > DRIFT_NUDGE_POINTS else None


# ------------------------------------------------------------------ operations

def _check_room(row: Dict[str, Any]) -> None:
    if len([t for t in row.get("trades") or [] if isinstance(t, dict)]) >= MAX_TRADES:
        raise ValueError(f"{row['name']} already has {MAX_TRADES} trades.")


def add_holding(name: Any, symbol: Any = None, asset_class: Any = None, units: Any = None, price: Any = None,
                date: Any = None, fee: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    sym = kit.clean_text(symbol, "symbol", MAX_SYMBOL, required=False).upper().replace(" ", "")
    cls = _asset_class(asset_class)
    qty = _num(units, "units", MAX_UNITS, required=False)
    cost = _num(price, "price", MAX_PRICE, required=False)
    paid = _num(fee, "fee", MAX_MONEY, required=False, positive=False)
    if qty is not None and cost is None:
        raise ValueError("give the price paid with the units (or neither).")
    if paid is not None and qty is None:
        raise ValueError("a fee needs a first buy: give units and price too.")
    day = clock.resolve_entry_date(date)
    rows = _load()
    pool = [r for r in kit.only_dicts(rows) if not _is_targets(r)]
    if len(pool) >= MAX_HOLDINGS:
        raise ValueError(f"you already track {MAX_HOLDINGS} holdings.")
    if any(str(r.get("name", "")).lower() == clean.lower() for r in pool):
        raise ValueError(f"there is already a holding called '{clean}'.")
    if sym and any(str(r.get("symbol") or "").upper() == sym for r in pool):
        raise ValueError(f"there is already a holding with the symbol {sym}.")
    row = {"id": kit.new_id(), "name": clean, "symbol": sym or None, "asset_class": cls, "trades": [],
           "price": round(cost, 6) if cost is not None else None, "price_date": day if cost is not None else None,
           "created": clock.today_str()}
    if qty is not None:
        row["trades"].append({"id": kit.new_id(), "date": day, "kind": "buy", "units": round(qty, 8),
                              "price": round(cost, 6), "amount": round(qty * cost, 2), "fee": round(paid or 0.0, 2)})
    rows.append(row)
    _save(rows)
    return row


def _kind(value: Any) -> str:
    key = str(value).strip().lower() if isinstance(value, str) else ""
    key = _KIND_ALIASES.get(key, key)
    if key not in KINDS:
        raise ValueError("kind must be buy, sell or dividend.")
    return key


def log_trade(ref: Any, kind: Any, units: Any = None, price: Any = None, amount: Any = None, fee: Any = None,
              date: Any = None) -> Dict[str, Any]:
    k = _kind(kind)
    if k == "dividend":
        if units not in (None, "") or price not in (None, "") or fee not in (None, ""):
            raise ValueError("a dividend takes only the amount of cash received.")
        cash = _num(amount, "amount", MAX_MONEY)
        qty = cost = None
        paid = 0.0
    else:
        if amount not in (None, ""):
            raise ValueError(f"a {k} takes units and price (amount is for dividends).")
        qty = _num(units, "units", MAX_UNITS)
        cost = _num(price, "price", MAX_PRICE)
        paid = _num(fee, "fee", MAX_MONEY, required=False, positive=False) or 0.0
        cash = qty * cost
    day = clock.resolve_entry_date(date)
    rows = _load()
    row = _usable(rows, ref)
    _check_room(row)
    item = {"id": kit.new_id(), "date": day, "kind": k, "units": round(qty, 8) if qty is not None else None,
            "price": round(cost, 6) if cost is not None else None, "amount": round(cash, 2), "fee": round(paid, 2)}
    kept = [t for t in row.get("trades") or [] if isinstance(t, dict)]
    if k == "sell":
        problem = _sell_problem(row, kept + [item], day)
        if problem:
            raise ValueError(problem + ".")
    before = position(row)
    row["trades"] = kept + [item]
    newest = not _day_ok(row.get("price_date")) or day >= clock.parse_day(row["price_date"]).isoformat()
    if cost is not None and newest:
        row["price"], row["price_date"] = item["price"], day
    _save(rows)
    after = position(row)
    gain = after["realized"][-1][1] if k == "sell" and len(after["realized"]) > len(before["realized"]) else None
    return {"holding": row, "trade": item, "position": after, "gain": gain}


def update_price(ref: Any, price: Any, date: Any = None) -> Dict[str, Any]:
    cost = _num(price, "price", MAX_PRICE, positive=False)
    day = clock.resolve_entry_date(date)
    rows = _load()
    row = _usable(rows, ref)
    if _day_ok(row.get("price_date")) and _number(row.get("price")) and \
            clock.parse_day(row["price_date"]).isoformat() > day:
        raise ValueError(f"{_label(row)} already has a newer price ({_price(row['price'])} on {row['price_date']}).")
    row["price"], row["price_date"] = round(cost, 6), day
    _save(rows)
    return row


def _target_map(value: Any) -> Dict[str, float]:
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError("targets must be a mapping like {\"stocks\": 60, \"bonds\": 40}.") from None
    if not isinstance(value, dict) or not value:
        raise ValueError("targets must be a mapping like {\"stocks\": 60, \"bonds\": 40}.")
    out: Dict[str, float] = {}
    for key, pct in value.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"each target needs an asset class: one of {', '.join(CLASSES)}.")
        cls = _asset_class(key)
        if isinstance(pct, str):
            pct = pct.strip().rstrip("%")
        num = _num(pct, f"the target for {cls}", 100, positive=False)
        if cls in out:
            raise ValueError(f"{cls} is given twice.")
        out[cls] = num
    total = sum(out.values())
    if abs(total - 1) <= 0.005 and all(v <= 1 for v in out.values()):
        out = {k: v * 100 for k, v in out.items()}          # fractions: 0.6, 0.3, 0.1
        total = sum(out.values())
    if abs(total - 100) > 0.5:
        raise ValueError(f"the targets add up to {total:g}%, not 100%.")
    out = {k: round(v, 2) for k, v in out.items() if v > 0}
    return dict(sorted(out.items(), key=lambda kv: CLASSES.index(kv[0])))


def set_target_allocation(value: Any) -> Dict[str, float]:
    goal = _target_map(value)
    rows = _load()
    old = [r for r in kit.only_dicts(rows) if _is_targets(r)]
    row = {"id": (old[0].get("id") or kit.new_id()) if old else kit.new_id(), "kind": "targets", "targets": goal}
    _save([r for r in rows if not _is_targets(r)] + [row])
    return goal


def delete_trade(ref: Any, trade: Any = None) -> Dict[str, Any]:
    rows = _load()
    row = _resolve(rows, ref)
    every = [t for t in row.get("trades") or [] if isinstance(t, dict)] if isinstance(row.get("trades"), list) else []
    if not every:
        raise ValueError(f"{row.get('name')} has no trades.")
    if trade in (None, "", "last"):
        dated = [t for t in every if _day_ok(t.get("date"))]
        if dated:
            gone = sorted(dated, key=lambda t: clock.parse_day(t["date"]))[-1]   # the latest; same day: logged last
        else:
            gone = every[-1]
    else:
        key = str(trade).strip().lower()
        hit = [t for t in every if str(t.get("id", "")).lower() == key]
        if not hit:
            raise ValueError(f"no trade '{str(trade).strip()}' for {row.get('name')}. get_portfolio(holding=...) shows the ids.")
        gone = hit[0]
    left = [t for t in every if t is not gone]
    if gone.get("kind") == "buy" and _day_ok(gone.get("date")):
        problem = _sell_problem(row, left, clock.parse_day(gone["date"]).isoformat())
        if problem:
            raise ValueError(f"without that buy {problem}. Delete the later sell first.")
    row["trades"] = left
    _save(rows)
    return {"holding": row, "trade": gone}


def delete_holding(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = _resolve(rows, ref)
    _save([r for r in rows if r is not row])
    return row


# ------------------------------------------------------------------ other modules

def nudges(max_items: int = 1) -> List[str]:
    out = []
    for r in holdings():
        if position(r)["units"] <= EPS:
            continue
        age = price_age(r)
        if age is None:
            out.append(f"{_label(r)} has no price yet: update its price with update_price.")
        elif age > STALE_PRICE_DAYS:
            out.append(f"{_label(r)}: the price is from {age} days ago, update its price with update_price.")
    line = _drift_line(snapshot())
    if line:
        out.append(line)
    return out[:max_items]


def _drift_line(snap: Dict[str, Any]) -> Optional[str]:
    worst = _worst_drift(snap)
    if not worst:
        return None
    word = "over" if worst["drift"] > 0 else "under"
    return (f"Portfolio off target: {worst['class']} is {abs(worst['drift']):.1f} points {word} "
            f"(see suggest_rebalance).")


def agenda_lines() -> List[str]:
    line = _drift_line(snapshot())
    return [line] if line else []


def week_items(days: int) -> List[Tuple[str, str]]:
    return []


def calendar_items(lo: _date, hi: _date) -> List[Tuple[str, _date, str, str]]:
    return []


def _year_bits(year: int) -> List[str]:
    sums = _year_sums(year)
    bits = []
    if sums["sells"]:
        bits.append(f"realized {'gains' if sums['realized'] >= 0 else 'losses'} {sums['realized']:+,.2f}")
    if sums["dividend_count"]:
        bits.append(f"dividends {sums['dividends']:,.2f}")
    return bits


def year_lines(year: int) -> List[str]:
    bits = _year_bits(year)
    return [f"Investments: {', '.join(bits)}."] if bits else []


def timeline_events(first: str, last: str) -> List[Tuple[str, str, str]]:
    out = []
    for r in holdings():
        for t in trades(r):
            day = clock.parse_day(t["date"]).isoformat()
            if t["kind"] != "dividend" and first <= day <= last:
                verb = "Bought" if t["kind"] == "buy" else "Sold"
                out.append((day, "investments", f"{verb} {_units(t['units'])} {_label(r)} at {_price(t['price'])}"))
    return sorted(out)


def search_text(row: Dict[str, Any]) -> str:
    if not isinstance(row, dict) or _is_targets(row):
        return ""
    return " ".join(str(row[k]) for k in ("name", "symbol", "asset_class") if row.get(k)).replace("_", " ")


def search_label(row: Dict[str, Any]) -> str:
    if _is_targets(row):
        return "target allocation (portfolio)"
    sym = row.get("symbol")
    return f"{row.get('name')}" + (f" ({sym})" if sym else "") + " (investment)"


# ------------------------------------------------------------------ formatting

def _label(r: Dict[str, Any]) -> str:
    return r.get("symbol") or r.get("name") or "?"


def _units(x: float) -> str:
    return f"{x:,.8f}".rstrip("0").rstrip(".")


def _unit_word(x: float) -> str:
    return "unit" if abs(x - 1) < EPS else "units"


def _price(x: float) -> str:
    if x == 0 or abs(x) >= 1:
        return f"{x:,.2f}"
    text = f"{x:.8f}".rstrip("0")
    return text if len(text.split(".")[1]) >= 2 else f"{x:.2f}"


def _pct(gain: float, cost: float) -> str:
    return f" ({gain / cost * 100:+.1f}%)" if cost > EPS else ""


def _class_name(c: str) -> str:
    return c.replace("_", " ")


def _head(r: Dict[str, Any]) -> str:
    sym = f"{r['symbol']}, " if r.get("symbol") else ""
    return f"{r['name']} ({sym}{_class_name(r['asset_class'])})"


def _age_note(r: Dict[str, Any]) -> str:
    age = price_age(r)
    return f", price from {age} days ago" if age is not None and age > OLD_PRICE_DAYS else ""


def _holding_line(i: Dict[str, Any], total: float) -> str:
    r = i["row"]
    if i["units"] <= EPS:
        return f"- {_head(r)}: no units held [id={r['id']}]"
    held = f"{_units(i['units'])} {_unit_word(i['units'])}"
    if i["value"] is None:
        return f"- {_head(r)}: {held}, no price yet; cost {i['cost']:,.2f} [id={r['id']}]"
    share = f", {i['value'] / total * 100:.1f}% of total" if total > 0 else ""
    gain = i["value"] - i["cost"]
    return (f"- {_head(r)}: {held} at {_price(r['price'])} = {i['value']:,.2f}{share}; cost {i['cost']:,.2f}, "
            f"gain {gain:+,.2f}{_pct(gain, i['cost'])}{_age_note(r)} [id={r['id']}]")


def _alloc_line(a: Dict[str, Any]) -> str:
    line = f"- {_class_name(a['class'])}: {a['value']:,.2f} = {a['pct']:.1f}%"
    if a["target"] is not None:
        line += f" (target {a['target']:g}%, drift {a['drift']:+.1f} points)"
    return line


def format_portfolio() -> str:
    snap = snapshot()
    if not snap["items"]:
        return "No holdings yet. Add one with add_holding."
    priced = [i for i in snap["items"] if i["value"] is not None]
    cost = sum(i["cost"] for i in priced)
    gain = snap["total"] - cost
    lines = [f"Portfolio: {kit.plural(len(snap['items']), 'holding')}, value {snap['total']:,.2f}, cost {cost:,.2f}, "
             f"unrealized gain {gain:+,.2f}{_pct(gain, cost)}."]
    open_items = sorted([i for i in snap["items"] if i["units"] > EPS], key=lambda i: -(i["value"] or 0))
    lines += [_holding_line(i, snap["total"]) for i in open_items]
    lines += [_holding_line(i, snap["total"]) for i in snap["items"] if i["units"] <= EPS]
    bits = _year_bits(clock.today().year)
    if bits:
        lines.append(f"This year: {', '.join(bits)}.")
    if snap["total"] > 0:
        lines.append("Allocation:" if not snap["targets"] else "Allocation (target vs actual):")
        lines += [_alloc_line(a) for a in snap["alloc"]]
    if not snap["targets"]:
        lines.append("No target allocation: set one with set_target_allocation.")
    return "\n".join(lines)


def _trade_line(t: Dict[str, Any]) -> str:
    fee = f", fee {_fee(t):,.2f}" if _fee(t) else ""
    if t["kind"] == "dividend":
        return f"  {t['date']} dividend {t['amount']:,.2f} [trade={t.get('id')}]"
    return f"  {t['date']} {t['kind']} {_units(t['units'])} at {_price(t['price'])}{fee} [trade={t.get('id')}]"


def format_holding(r: Dict[str, Any]) -> str:
    pos = position(r)
    lines = [f"{_head(r)} [id={r['id']}]"]
    if pos["units"] > EPS:
        lines.append(f"Units: {_units(pos['units'])}, average cost {_price(pos['cost'] / pos['units'])}, "
                     f"cost basis {pos['cost']:,.2f}")
    else:
        lines.append("Units: none held")
    if _number(r.get("price")):
        line = f"Price: {_price(r['price'])} on {r.get('price_date')}"
        if pos["units"] > EPS:
            value = pos["units"] * r["price"]
            gain = value - pos["cost"]
            line += f"; value {value:,.2f}, unrealized gain {gain:+,.2f}{_pct(gain, pos['cost'])}"
        lines.append(line + _age_note(r))
    else:
        lines.append("Price: none yet (update_price)")
    if pos["realized"] or pos["dividends"]:
        lines.append(f"All time: realized gains {sum(g for _d, g in pos['realized']):+,.2f}, "
                     f"dividends {sum(a for _d, a in pos['dividends']):,.2f}")
    every = trades(r)
    if every:
        lines.append("Trades:")
        if len(every) > MAX_TRADES_SHOWN:
            lines.append(f"  ({len(every) - MAX_TRADES_SHOWN} older not shown)")
        lines += [_trade_line(t) for t in every[-MAX_TRADES_SHOWN:]]
    else:
        lines.append("No trades yet: log one with log_trade.")
    return "\n".join(lines)


def format_rebalance() -> str:
    snap = snapshot()
    if not snap["targets"]:
        return ("No target allocation yet. Set one with set_target_allocation, for example "
                "{\"stocks\": 60, \"bonds\": 30, \"gold\": 10}.")
    total = snap["total"]
    if total <= 0:
        return "Nothing to rebalance yet: no holding has a value (log buys and prices first)."
    lines = [f"Rebalance toward your targets (total {total:,.2f}):"]
    moves = 0
    for a in sorted(snap["alloc"], key=lambda a: CLASSES.index(a["class"])):
        head = f"- {_class_name(a['class'])}: {a['pct']:.1f}% now, target {a['target']:g}%"
        if abs(a["drift"]) <= ON_TARGET_POINTS:
            lines.append(f"{head}: on target")
            continue
        moves += 1
        diff = a["target"] / 100 * total - a["value"]
        lines.append(f"{head}: {'buy' if diff > 0 else 'sell'} {abs(diff):,.2f}")
    if not moves:
        lines.append(f"Every class is within {ON_TARGET_POINTS:g} points of its target: nothing to do.")
    else:
        lines.append("Nothing is traded for you: log what you do with log_trade.")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    if not isinstance(inp, dict):
        inp = {}
    try:
        if name == "add_holding":
            r = add_holding(inp.get("name"), inp.get("symbol"), inp.get("asset_class"), inp.get("units"),
                            inp.get("price"), inp.get("date"), inp.get("fee"))
            out = f"Holding added: {_head(r)} [id={r['id']}]."
            if r["trades"]:
                t = r["trades"][0]
                out += f" Bought {_units(t['units'])} at {_price(t['price'])} on {t['date']} [trade={t['id']}]."
            elif r["price"] is not None:
                out += f" Price {_price(r['price'])} on {r['price_date']}. Log buys with log_trade."
            else:
                out += " Log buys with log_trade."
            return out
        if name == "log_trade":
            res = log_trade(inp.get("holding"), inp.get("kind"), inp.get("units"), inp.get("price"), inp.get("amount"),
                            inp.get("fee"), inp.get("date"))
            r, t, pos = res["holding"], res["trade"], res["position"]
            if t["kind"] == "dividend":
                return f"Dividend of {t['amount']:,.2f} from {_label(r)} on {t['date']} [trade={t['id']}]."
            fee = f", fee {t['fee']:,.2f}" if t["fee"] else ""
            verb = "Bought" if t["kind"] == "buy" else "Sold"
            out = f"{verb} {_units(t['units'])} {_label(r)} at {_price(t['price'])}{fee} on {t['date']} [trade={t['id']}]."
            if res["gain"] is not None:
                out += f" Realized {'gain' if res['gain'] >= 0 else 'loss'} {res['gain']:+,.2f}."
            if pos["units"] > EPS:
                out += (f" Now {_units(pos['units'])} {_unit_word(pos['units'])}, "
                        f"average cost {_price(pos['cost'] / pos['units'])}.")
            else:
                out += " No units left."
            return out
        if name == "update_price":
            r = update_price(inp.get("holding"), inp.get("price"), inp.get("date"))
            out = f"{_label(r)} price set to {_price(r['price'])} on {r['price_date']}."
            pos = position(r)
            if pos["units"] > EPS:
                value = pos["units"] * r["price"]
                gain = value - pos["cost"]
                out += f" Value {value:,.2f}, unrealized gain {gain:+,.2f}{_pct(gain, pos['cost'])}."
            return out
        if name == "get_portfolio":
            if inp.get("holding") in (None, ""):
                return format_portfolio()
            if not holdings():
                return "No holdings yet. Add one with add_holding."
            return format_holding(_usable(_load(), inp.get("holding")))
        if name == "set_target_allocation":
            goal = set_target_allocation(inp.get("targets"))
            out = "Target allocation set: " + ", ".join(f"{_class_name(k)} {v:g}%" for k, v in goal.items()) + "."
            line = _drift_line(snapshot())
            return out + (f" {line}" if line else "")
        if name == "suggest_rebalance":
            return format_rebalance()
        if name == "delete_trade":
            res = delete_trade(inp.get("holding"), inp.get("trade"))
            t, r = res["trade"], res["holding"]
            if t.get("kind") == "dividend" and _number(t.get("amount")):
                what = f"dividend of {t['amount']:,.2f} from {_label(r)}"
            elif t.get("kind") in ("buy", "sell") and _number(t.get("units")):
                what = f"{t['kind']} of {_units(t['units'])} {_label(r)}"
            else:
                what = f"trade of {r.get('name')}"
            return f"Removed the {what} on {t.get('date')} [trade={t.get('id')}]."
        if name == "delete_holding":
            r = delete_holding(inp.get("holding"))
            n = len([t for t in r.get("trades") or [] if isinstance(t, dict)]) if isinstance(r.get("trades"), list) else 0
            return f"Deleted {r.get('name')} with {kit.plural(n, 'trade')}."
    except (ValueError, TypeError) as e:
        verb = {"add_holding": "Holding not added", "log_trade": "Trade not logged", "update_price": "Price not updated",
                "get_portfolio": "Cannot show the portfolio", "set_target_allocation": "Targets not set",
                "suggest_rebalance": "Cannot suggest a rebalance", "delete_trade": "Trade not removed"}.get(
                    name, "Holding not deleted")
        return f"{verb}: {e}"
    return f"Unknown investment tool: {name}"
