"""
Hermes Life OS - Time Tracking and Invoices
=============================================
Time tracking and simple invoicing for freelance or client work. Add your
clients with an hourly rate, then either run a timer (start_timer /
stop_timer) or log time afterwards (log_time). get_timesheet shows the hours
per client and project, what is billable and what is not yet invoiced and
what that is worth. create_invoice collects a client's billable, not yet
invoiced time into a numbered invoice (2026-001, 2026-002, ... per year);
mark_invoice_paid closes it and, unless log_income=false, logs the payment
as income. Overdue invoices and a timer left running show in a nudge and the
agenda; due dates show in the week ahead and the calendar export.

Stored in timelog.json as dicts told apart by "kind":
clients {"id", "kind": "client", "name", "rate", "currency_note", "created"},
time entries {"id", "kind": "entry", "client_id", "project", "date",
"minutes", "note", "billable", "invoice_id"}, at most one running timer
{"id", "kind": "timer", "client_id", "project", "note", "started"} with
`started` as YYYY-MM-DDTHH:MM local time, and invoices {"id", "kind":
"invoice", "client_id", "number", "date", "due", "entry_ids", "minutes",
"amount", "status" (sent or paid), "paid_on"}. Rates and amounts are plain
numbers; `currency_note` is free text shown next to a client's amounts.
No network call is made by this module.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

MAX_ROWS = 20000
MAX_CLIENTS = 200
MAX_NAME = 60
MAX_PROJECT = 60
MAX_NOTE = 200
MAX_CURRENCY_NOTE = 20
MAX_RATE = 100_000
MAX_ENTRY_MINUTES = 1440
MAX_TIMER_MINUTES = 16 * 60
LONG_TIMER_MINUTES = 8 * 60
UNBILLED_AGENDA_MINUTES = 10 * 60
DEFAULT_DAYS = 30
MAX_DAYS = 366
DEFAULT_DUE_DAYS = 14
MAX_DUE_DAYS = 365
SHOWN_ENTRIES = 20
STAMP = "%Y-%m-%dT%H:%M"
DELETED = "deleted client"
_TRUE = ("true", "yes", "1")
_FALSE = ("false", "no", "0")


def _storage():
    import storage
    return storage


def _load() -> List[Any]:
    return kit.load_rows(lambda: _storage().load_timelog(), lambda r: _storage().save_timelog(r))


def _save(rows: List[Any]) -> None:
    _storage().save_timelog(rows)


# ------------------------------------------------------------------ reading rows

def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _day_ok(value: Any) -> bool:
    try:
        clock.parse_day(value)
    except ValueError:
        return False
    return True


def _started(value: Any) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip(), STAMP)
    except ValueError:
        return None


def _text_or_none(value: Any) -> bool:
    return value is None or isinstance(value, str)


def _id_ok(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def valid(row: Any) -> bool:
    if not isinstance(row, dict) or not _id_ok(row.get("id")):
        return False
    kind = row.get("kind")
    if kind == "client":
        return (isinstance(row.get("name"), str) and bool(row["name"].strip()) and _number(row.get("rate"))
                and row["rate"] >= 0 and _text_or_none(row.get("currency_note"))
                and (row.get("created") is None or _day_ok(row.get("created"))))
    if kind == "entry":
        return (_id_ok(row.get("client_id")) and _day_ok(row.get("date")) and _number(row.get("minutes"))
                and row["minutes"] == int(row["minutes"]) and 1 <= row["minutes"] <= MAX_ENTRY_MINUTES
                and isinstance(row.get("billable"), bool) and _text_or_none(row.get("project"))
                and _text_or_none(row.get("note"))
                and (row.get("invoice_id") is None or _id_ok(row.get("invoice_id"))))
    if kind == "timer":
        return (_id_ok(row.get("client_id")) and _started(row.get("started")) is not None
                and _text_or_none(row.get("project")) and _text_or_none(row.get("note")))
    if kind == "invoice":
        if row.get("status") not in ("sent", "paid") or (row["status"] == "paid" and not _day_ok(row.get("paid_on"))):
            return False
        return (_id_ok(row.get("client_id")) and isinstance(row.get("number"), str) and bool(row["number"].strip())
                and _day_ok(row.get("date")) and _day_ok(row.get("due")) and isinstance(row.get("entry_ids"), list)
                and _number(row.get("minutes")) and row["minutes"] >= 0
                and _number(row.get("amount")) and row["amount"] >= 0)
    return False


def _of(rows: List[Any], kind: str) -> List[Dict[str, Any]]:
    return [r for r in kit.only_dicts(rows) if r.get("kind") == kind and valid(r)]


def _clients(rows: List[Any]) -> Dict[str, Dict[str, Any]]:
    return {r["id"]: r for r in _of(rows, "client")}


def _name(cid: Any, clients: Dict[str, Dict[str, Any]]) -> str:
    c = clients.get(cid) if isinstance(cid, str) else None
    return c["name"] if c else DELETED


def _note(cid: Any, clients: Dict[str, Dict[str, Any]]) -> str:
    c = clients.get(cid) if isinstance(cid, str) else None
    return (c.get("currency_note") or "").strip() if c else ""


def _timer(rows: List[Any]) -> Optional[Dict[str, Any]]:
    timers = _of(rows, "timer")
    return min(timers, key=lambda t: t["started"]) if timers else None


def _unbilled(rows: List[Any], cid: str, first: str = "", project: str = "") -> List[Dict[str, Any]]:
    return [e for e in _of(rows, "entry") if e["client_id"] == cid and e["billable"] and not e.get("invoice_id")
            and e["date"] >= first and project.lower() in (e.get("project") or "").lower()]


# ------------------------------------------------------------------ small helpers

def hm(minutes: Any) -> str:
    """1h 30m, 2h, 45m."""
    h, m = divmod(int(minutes), 60)
    if h and m:
        return f"{h}h {m:02d}m"
    return f"{h}h" if h else f"{m}m"


def _value(minutes: Any, rate: Any) -> float:
    """minutes at an hourly rate, rounded to cents (half up)."""
    exact = Decimal(int(minutes)) * Decimal(str(rate)) / Decimal(60)
    return float(exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def money(amount: float, note: str = "") -> str:
    return f"{amount:,.2f}" + (f" {note}" if note else "")


def _totals(items: List[Tuple[float, str]]) -> str:
    """Amounts summed per currency note: "1,000.00 EUR + 250.00"."""
    sums: Dict[str, float] = {}
    for amount, note in items:
        sums[note] = sums.get(note, 0.0) + amount
    return " + ".join(money(v, k) for k, v in sorted(sums.items()))


def _since(started: datetime) -> str:
    return f"{started:%H:%M}" if started.date() == clock.now().date() else f"{started:%Y-%m-%d %H:%M}"


def _elapsed(started: datetime) -> int:
    """Whole minutes since `started`, rounded up (0 for a start in the future)."""
    return max(0, math.ceil((clock.now() - started).total_seconds() / 60))


def _work_day(started: datetime) -> str:
    """The user's day a timer started on (LIFE_OS_DAY_START_HOUR applies)."""
    return (started - timedelta(hours=clock.day_start_hour())).date().isoformat()


def _label(name: str, project: Any) -> str:
    return f"{name} / {project}" if project else name


def _to_number(value: Any, what: str, comma_decimal: bool = False) -> float:
    if isinstance(value, str):
        text = value.strip().replace(",", "." if comma_decimal else "")
        try:
            value = float(text)
        except ValueError:
            raise ValueError(f"{what} must be a number.") from None
    if not _number(value):
        raise ValueError(f"{what} must be a number.")
    return float(value)


def _whole(value: Any, what: str, low: int, high: int, default: Optional[int]) -> Optional[int]:
    if value is None or value == "":
        return default
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not _number(value) or value != int(value) or not low <= value <= high:
        raise ValueError(f"{what} must be a whole number from {low} to {high}.")
    return int(value)


def _flag(value: Any, what: str, default: bool) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in _TRUE + _FALSE:
        return value.strip().lower() in _TRUE
    raise ValueError(f"{what} must be true or false.")


def _resolve_client(rows: List[Any], ref: Any) -> Dict[str, Any]:
    pool = list(_clients(rows).values())
    if ref in (None, "") and len(pool) == 1:
        return pool[0]
    if not pool:
        raise ValueError("no clients yet. Add one with add_client.")
    return kit.resolve(pool, ref, "client", "name", "get_timesheet")


# ------------------------------------------------------------------ operations

def add_client(name: Any, rate: Any = None, currency_note: Any = None) -> Dict[str, Any]:
    """A new client, or new rate / currency note for an existing one with the same name."""
    clean = kit.clean_text(name, "name", MAX_NAME)
    value = None
    if rate is not None and rate != "":
        value = _to_number(rate, "rate")
        if not 0 <= value <= MAX_RATE:
            raise ValueError(f"rate must be a number from 0 to {MAX_RATE:,}.")
        value = round(value, 2)
    note = kit.clean_text(currency_note, "currency note", MAX_CURRENCY_NOTE, required=False)
    rows = _load()
    same = next((r for r in kit.only_dicts(rows) if r.get("kind") == "client"
                 and isinstance(r.get("name"), str) and r["name"].strip().lower() == clean.lower()), None)
    if same is not None:
        if value is None and not note:
            raise ValueError(f"there is already a client called '{same['name']}'. Give a rate or currency_note "
                             f"to change them.")
        if value is not None:
            same["rate"] = value
        elif not _number(same.get("rate")):
            same["rate"] = 0.0
        if note:
            same["currency_note"] = note
        _save(rows)
        return {"client": same, "updated": True}
    if len(_of(rows, "client")) >= MAX_CLIENTS:
        raise ValueError(f"you already have {MAX_CLIENTS} clients.")
    if len(rows) >= MAX_ROWS:
        raise ValueError(f"the time log already holds {MAX_ROWS} rows.")
    row = {"id": kit.new_id(), "kind": "client", "name": clean, "rate": value or 0.0, "currency_note": note,
           "created": clock.today_str()}
    rows.append(row)
    _save(rows)
    return {"client": row, "updated": False}


def start_timer(client: Any, project: Any = None, note: Any = None) -> Dict[str, Any]:
    proj = kit.clean_text(project, "project", MAX_PROJECT, required=False)
    text = kit.clean_text(note, "note", MAX_NOTE, required=False)
    rows = _load()
    running = _timer(rows)
    if running is not None:
        clients = _clients(rows)
        raise ValueError(f"a timer is already running for {_label(_name(running['client_id'], clients), running.get('project'))} "
                         f"since {_since(_started(running['started']))}. Stop it with stop_timer first.")
    c = _resolve_client(rows, client)
    if len(rows) >= MAX_ROWS:
        raise ValueError(f"the time log already holds {MAX_ROWS} rows.")
    row = {"id": kit.new_id(), "kind": "timer", "client_id": c["id"], "project": proj, "note": text,
           "started": clock.now().strftime(STAMP)}
    rows.append(row)
    _save(rows)
    return {"timer": row, "client": c}


def stop_timer(note: Any = None) -> Dict[str, Any]:
    text = kit.clean_text(note, "note", MAX_NOTE, required=False)
    rows = _load()
    t = _timer(rows)
    if t is None:
        raise ValueError("no timer is running. Start one with start_timer.")
    clients = _clients(rows)
    started = _started(t["started"])
    minutes = max(1, _elapsed(started))
    name = _name(t["client_id"], clients)
    if minutes > MAX_TIMER_MINUTES:
        raise ValueError(f"the timer for {_label(name, t.get('project'))} has run {hm(minutes)} since "
                         f"{started:%Y-%m-%d %H:%M}, more than 16 hours, so it was kept. Log the real time with "
                         f"log_time(client='{name}', hours=..., date='{_work_day(started)}') and discard the timer "
                         f"with delete_time_entry(entry='{t['id']}').")
    entry = {"id": kit.new_id(), "kind": "entry", "client_id": t["client_id"], "project": t.get("project") or "",
             "date": _work_day(started), "minutes": minutes, "note": text or t.get("note") or "", "billable": True,
             "invoice_id": None}
    rows[:] = [r for r in rows if r is not t] + [entry]
    _save(rows)
    return {"entry": entry, "name": name, "started": started}


def _minutes(minutes: Any, hours: Any) -> int:
    has_m, has_h = minutes not in (None, ""), hours not in (None, "")
    if has_m and has_h:
        raise ValueError("give minutes or hours, not both.")
    if not has_m and not has_h:
        raise ValueError("give the time as minutes or hours.")
    limit = f"an entry must be from 1 minute to 24 hours ({MAX_ENTRY_MINUTES} minutes)."
    if has_m:
        value = _to_number(minutes, "minutes", comma_decimal=True)
        if not 1 <= value <= MAX_ENTRY_MINUTES:
            raise ValueError(limit)
        if value != int(value):
            raise ValueError("minutes must be a whole number.")
        return int(value)
    value = _to_number(hours, "hours", comma_decimal=True)
    if not 0 < value <= MAX_ENTRY_MINUTES / 60:
        raise ValueError(limit)
    out = int(round(value * 60))
    if out < 1:
        raise ValueError(limit)
    return out


def log_time(client: Any, minutes: Any = None, hours: Any = None, project: Any = None, date: Any = None,
             note: Any = None, billable: Any = None) -> Dict[str, Any]:
    mins = _minutes(minutes, hours)
    proj = kit.clean_text(project, "project", MAX_PROJECT, required=False)
    text = kit.clean_text(note, "note", MAX_NOTE, required=False)
    bill = _flag(billable, "billable", True)
    day = clock.resolve_entry_date(date)
    rows = _load()
    c = _resolve_client(rows, client)
    if len(rows) >= MAX_ROWS:
        raise ValueError(f"the time log already holds {MAX_ROWS} rows.")
    entry = {"id": kit.new_id(), "kind": "entry", "client_id": c["id"], "project": proj, "date": day,
             "minutes": mins, "note": text, "billable": bill, "invoice_id": None}
    rows.append(entry)
    _save(rows)
    return {"entry": entry, "client": c}


def _next_number(rows: List[Any], year: int) -> str:
    pattern = re.compile(rf"^{year}-(\d+)$")
    used = [int(m.group(1)) for r in kit.only_dicts(rows) if r.get("kind") == "invoice"
            for m in [pattern.match(str(r.get("number", "")).strip())] if m]
    return f"{year}-{max(used, default=0) + 1:03d}"


def create_invoice(client: Any, days: Any = None, due_days: Any = None) -> Dict[str, Any]:
    window = _whole(days, "days", 1, MAX_DAYS, None)
    due_in = _whole(due_days, "due_days", 0, MAX_DUE_DAYS, DEFAULT_DUE_DAYS)
    rows = _load()
    c = _resolve_client(rows, client)
    first = (clock.today() - timedelta(days=window - 1)).isoformat() if window else ""
    todo = sorted(_unbilled(rows, c["id"], first), key=lambda e: e["date"])
    if not todo:
        span = f" in the last {kit.plural(window, 'day')}" if window else ""
        raise ValueError(f"nothing to bill for {c['name']}{span}: no billable time that is not invoiced yet.")
    if not c["rate"]:
        raise ValueError(f"{c['name']} has no hourly rate. Set one with add_client(name='{c['name']}', rate=...).")
    if len(rows) >= MAX_ROWS:
        raise ValueError(f"the time log already holds {MAX_ROWS} rows.")
    mins = sum(int(e["minutes"]) for e in todo)
    today = clock.today()
    inv = {"id": kit.new_id(), "kind": "invoice", "client_id": c["id"], "number": _next_number(rows, today.year),
           "date": today.isoformat(), "due": (today + timedelta(days=due_in)).isoformat(),
           "entry_ids": [e["id"] for e in todo], "minutes": mins, "amount": _value(mins, c["rate"]),
           "status": "sent", "paid_on": None}
    for e in todo:
        e["invoice_id"] = inv["id"]
    rows.append(inv)
    _save(rows)
    return {"invoice": inv, "client": c, "entries": todo}


def _resolve_invoice(rows: List[Any], ref: Any) -> Dict[str, Any]:
    pool = _of(rows, "invoice")
    if not pool:
        raise ValueError("no invoices yet. Create one with create_invoice.")
    return kit.resolve(pool, ref, "invoice", "number", "get_invoices")


def mark_paid(invoice: Any, date: Any = None) -> Dict[str, Any]:
    day = clock.resolve_entry_date(date)
    rows = _load()
    inv = _resolve_invoice(rows, invoice)
    if inv["status"] == "paid":
        raise ValueError(f"invoice {inv['number']} was already paid on {inv['paid_on']}.")
    if day < clock.parse_day(inv["date"]).isoformat():
        raise ValueError(f"invoice {inv['number']} was sent on {inv['date']}; it cannot be paid before that.")
    inv["status"], inv["paid_on"] = "paid", day
    _save(rows)
    clients = _clients(rows)
    return {"invoice": inv, "name": _name(inv["client_id"], clients), "note": _note(inv["client_id"], clients)}


def delete_entry(entry: Any = None) -> Dict[str, Any]:
    """The latest added time entry, or the row with id `entry`: a time entry, the running timer or a row that
    cannot be read (see repair_hint)."""
    rows = _load()
    if entry in (None, "", "last"):
        entries = _of(rows, "entry")
        if not entries:
            raise ValueError("there are no time entries yet.")
        gone = entries[-1]
    else:
        if not isinstance(entry, str):
            raise ValueError("entry must be an entry id from get_timesheet.")
        key = entry.strip().lower()
        gone = next((r for r in kit.only_dicts(rows) if str(r.get("id", "")).lower() == key), None)
        if gone is None:
            raise ValueError(f"no entry '{entry.strip()}'. get_timesheet shows the ids.")
        if gone.get("kind") == "client":
            raise ValueError("that is a client; use delete_client.")
        if gone.get("kind") == "invoice" and valid(gone):
            raise ValueError(f"that is invoice {gone['number']}; invoices are kept.")
    if gone.get("kind") == "entry" and valid(gone) and gone.get("invoice_id"):
        inv = next((r for r in kit.only_dicts(rows) if r.get("id") == gone["invoice_id"]), {})
        raise ValueError(f"that entry is on invoice {inv.get('number', gone['invoice_id'])}, so it stays.")
    freed = 0
    if gone.get("kind") == "invoice":   # an unreadable invoice: its entries become billable again
        for r in kit.only_dicts(rows):
            if r.get("kind") == "entry" and r.get("invoice_id") is not None and r.get("invoice_id") == gone.get("id"):
                r["invoice_id"] = None
                freed += 1
    rows[:] = [r for r in rows if r is not gone]
    _save(rows)
    return {"row": gone, "name": _name(gone.get("client_id"), _clients(rows)), "freed": freed}


def delete_client(client: Any) -> Dict[str, Any]:
    rows = _load()
    pool = [r for r in kit.only_dicts(rows) if r.get("kind") == "client"]
    if not pool:
        raise ValueError("no clients yet.")
    c = kit.resolve(pool, client, "client", "name", "get_timesheet")
    open_inv = [i for i in _of(rows, "invoice") if i["client_id"] == c.get("id") and i["status"] == "sent"]
    if open_inv:
        raise ValueError(f"{c.get('name')} has {kit.plural(len(open_inv), 'open invoice')} "
                         f"({', '.join(i['number'] for i in open_inv)}). Mark them paid with mark_invoice_paid first.")
    entries = [e for e in _of(rows, "entry") if e["client_id"] == c.get("id")]
    invoices = [i for i in _of(rows, "invoice") if i["client_id"] == c.get("id")]
    rows[:] = [r for r in rows if r is not c]
    _save(rows)
    return {"client": c, "entries": len(entries), "invoices": len(invoices)}


# ------------------------------------------------------------------ reports

def _overdue(inv: Dict[str, Any]) -> bool:
    return inv["status"] == "sent" and inv["due"] < clock.today_str()


def _due_text(inv: Dict[str, Any]) -> str:
    if inv["status"] == "paid":
        return f"paid {inv['paid_on']}"
    days = (clock.parse_day(inv["due"]) - clock.today()).days
    if days < 0:
        return f"OVERDUE since {inv['due']} ({kit.plural(-days, 'day')})"
    return "due today" if days == 0 else f"due {inv['due']}"


def _timer_line(t: Dict[str, Any], clients: Dict[str, Dict[str, Any]]) -> str:
    started = _started(t["started"])
    note = f", {t['note']}" if t.get("note") else ""
    return (f"Timer running: {_label(_name(t['client_id'], clients), t.get('project'))} since {_since(started)} "
            f"({hm(_elapsed(started))} so far{note}) [id={t['id']}]")


def _entry_line(e: Dict[str, Any], clients: Dict[str, Dict[str, Any]], numbers: Dict[str, str]) -> str:
    bits = [f"{e['date']} {_label(_name(e['client_id'], clients), e.get('project'))}: {hm(e['minutes'])}"]
    if e.get("note"):
        bits.append(e["note"])
    if not e["billable"]:
        bits.append("not billable")
    if e.get("invoice_id"):
        bits.append(f"invoice {numbers.get(e['invoice_id'], '?')}")
    return "- " + ", ".join(bits) + f" [entry={e['id']}]"


def timesheet(client: Any = None, days: Any = None, project: Any = None) -> str:
    window = _whole(days, "days", 1, MAX_DAYS, DEFAULT_DAYS)
    proj = kit.clean_text(project, "project", MAX_PROJECT, required=False)
    rows = _load()
    clients = _clients(rows)
    only = _resolve_client(rows, client)["id"] if client not in (None, "") else None
    t = _timer(rows)
    all_entries = _of(rows, "entry")
    if not clients and not all_entries and t is None:
        return "No time tracked yet. Add a client with add_client, then use start_timer or log_time."
    first = (clock.today() - timedelta(days=window - 1)).isoformat()
    numbers = {i["id"]: i["number"] for i in _of(rows, "invoice")}

    def keep(e: Dict[str, Any]) -> bool:
        return (only is None or e["client_id"] == only) and proj.lower() in (e.get("project") or "").lower()

    inside = [(n, e) for n, e in enumerate(all_entries) if keep(e) and e["date"] >= first]
    lines = [_timer_line(t, clients)] if t is not None and (only is None or t["client_id"] == only) else []
    head = f"Timesheet for the last {kit.plural(window, 'day')} ({first} to {clock.today_str()})"
    if only:
        head += f", {clients[only]['name']}"
    if proj:
        head += f", project '{proj}'"
    lines.append(head + ":")
    cids = {e["client_id"] for _n, e in inside}
    cids |= {cid for cid in clients if (only is None or cid == only) and _unbilled(rows, cid, "", proj)}
    if not cids:
        lines.append("No time in this window.")
        return "\n".join(lines)
    total = billable = 0
    for cid in sorted(cids, key=lambda x: (_name(x, clients) == DELETED, _name(x, clients).lower(), x)):
        mine = [e for _n, e in inside if e["client_id"] == cid]
        mins = sum(int(e["minutes"]) for e in mine)
        bill = sum(int(e["minutes"]) for e in mine if e["billable"])
        total, billable = total + mins, billable + bill
        c = clients.get(cid)
        rate = f" at {money(c['rate'], _note(cid, clients))} an hour" if c and c["rate"] else ""
        split = f"{hm(bill)} billable" + (f", {hm(mins - bill)} not billable" if mins - bill else "")
        lines.append(f"{_name(cid, clients)}{rate}: {hm(mins)} ({split})")
        projects: Dict[str, int] = {}
        for e in mine:
            projects[e.get("project") or ""] = projects.get(e.get("project") or "", 0) + int(e["minutes"])
        if len(projects) > 1 or (projects and "" not in projects):
            for p in sorted(projects, key=lambda x: (x == "", x.lower())):
                lines.append(f"  - {p or '(no project)'}: {hm(projects[p])}")
        if c:
            todo = sum(int(e["minutes"]) for e in _unbilled(rows, cid, "", proj))
            if todo:
                worth = f" worth {money(_value(todo, c['rate']), _note(cid, clients))}" if c["rate"] else " (no rate set)"
                lines.append(f"  Not invoiced yet: {hm(todo)}{worth}.")
    if len(cids) > 1:
        lines.append(f"Total: {hm(total)}, {hm(billable)} billable.")
    if inside:
        shown = sorted(inside, key=lambda x: (x[1]["date"], x[0]), reverse=True)[:SHOWN_ENTRIES]
        lines.append(f"Entries ({len(shown)} most recent of {len(inside)}):" if len(inside) > SHOWN_ENTRIES else "Entries:")
        lines += [_entry_line(e, clients, numbers) for _n, e in shown]
    return "\n".join(lines)


def _invoice_line(inv: Dict[str, Any], clients: Dict[str, Dict[str, Any]]) -> str:
    return (f"- {inv['number']} {_name(inv['client_id'], clients)}: "
            f"{money(inv['amount'], _note(inv['client_id'], clients))} for {hm(inv['minutes'])}, sent {inv['date']}, "
            f"{_due_text(inv)} [id={inv['id']}]")


def invoices_text(which: Any = None) -> str:
    key = "open" if which in (None, "") else (which.strip().lower() if isinstance(which, str) else "")
    if key not in ("open", "paid", "all"):
        raise ValueError("filter must be open, paid or all.")
    rows = _load()
    clients = _clients(rows)
    every = sorted(_of(rows, "invoice"), key=lambda i: (i["date"], i["number"]))
    if not every:
        return "No invoices yet. Create one with create_invoice."
    pick = [i for i in every if key == "all" or (i["status"] == "sent") == (key == "open")]
    if not pick:
        return f"No {key} invoices."
    sums = _totals([(i["amount"], _note(i["client_id"], clients)) for i in pick])
    if key == "open":
        late = sum(1 for i in pick if _overdue(i))
        head = f"Open invoices: {len(pick)}, outstanding {sums}" + (f" ({late} overdue)" if late else "") + "."
    elif key == "paid":
        head = f"Paid invoices: {len(pick)}, received {sums}."
    else:
        opened = sum(1 for i in pick if i["status"] == "sent")
        head = f"All invoices: {len(pick)} ({opened} open, {len(pick) - opened} paid), {sums} in all."
    return "\n".join([head] + [_invoice_line(i, clients) for i in pick])


# ------------------------------------------------------------------ other modules

def repair_hint(row: Any) -> Optional[Tuple[str, str]]:
    if not isinstance(row, dict) or valid(row):
        return None
    rid = row.get("id")
    kind = row.get("kind")
    if kind == "client":
        name = row.get("name")
        if isinstance(name, str) and name.strip() and not (_number(row.get("rate")) and row["rate"] >= 0):
            return (f"client '{name}' has no readable hourly rate", f"add_client(name='{name}', rate=0)")
        return ("client with an unreadable name, rate or date", f"delete_client(client='{rid}')")
    problem = {"entry": "time entry with an unreadable client, date, minutes or billable flag",
               "timer": "timer with an unreadable start time",
               "invoice": "invoice with unreadable fields (its time entries become billable again when it is removed)"
               }.get(kind, "time log row of an unknown kind")
    return (problem, f"delete_time_entry(entry='{rid}')")


def nudges(max_items: int = 1) -> List[str]:
    rows = _load()
    clients = _clients(rows)
    out = []
    late = sorted((i for i in _of(rows, "invoice") if _overdue(i)), key=lambda i: i["due"])
    if late:
        names = ", ".join(f"{i['number']} {_name(i['client_id'], clients)} (due {i['due']})" for i in late[:3])
        more = f" and {len(late) - 3} more" if len(late) > 3 else ""
        out.append(f"{kit.plural(len(late), 'invoice')} overdue: {names}{more}. "
                   f"Record payments with mark_invoice_paid.")
    t = _timer(rows)
    if t is not None:
        started = _started(t["started"])
        if _elapsed(started) > LONG_TIMER_MINUTES:
            out.append(f"The timer for {_label(_name(t['client_id'], clients), t.get('project'))} is still running "
                       f"since {_since(started)} ({hm(_elapsed(started))}). Stop it with stop_timer.")
    return out[:max(0, max_items)]


def agenda_lines() -> List[str]:
    rows = _load()
    clients = _clients(rows)
    out = []
    t = _timer(rows)
    if t is not None:
        started = _started(t["started"])
        out.append(f"Timer running: {_label(_name(t['client_id'], clients), t.get('project'))} "
                   f"since {_since(started)} ({hm(_elapsed(started))})")
    today = clock.today_str()
    for i in sorted(_of(rows, "invoice"), key=lambda i: (i["due"], i["number"])):
        if i["status"] == "sent" and i["due"] <= today:
            amount = money(i["amount"], _note(i["client_id"], clients))
            word = "due today" if i["due"] == today else f"overdue since {i['due']}"
            out.append(f"Invoice {i['number']} {_name(i['client_id'], clients)} {word} ({amount})")
    for cid, c in sorted(clients.items(), key=lambda x: x[1]["name"].lower()):
        todo = sum(int(e["minutes"]) for e in _unbilled(rows, cid))
        if todo > UNBILLED_AGENDA_MINUTES:
            out.append(f"{c['name']}: {hm(todo)} not invoiced yet (create_invoice)")
    return out[:5]


def week_items(days: int) -> List[Tuple[str, str]]:
    rows = _load()
    clients = _clients(rows)
    today = clock.today()
    last = (today + timedelta(days=days)).isoformat()
    out = []
    for i in _of(rows, "invoice"):
        if i["status"] == "sent" and i["due"] <= last:
            word = "overdue" if i["due"] < today.isoformat() else "due"
            out.append((max(i["due"], today.isoformat()),
                        f"Invoice {i['number']} {_name(i['client_id'], clients)} {word} "
                        f"({money(i['amount'], _note(i['client_id'], clients))})"))
    return sorted(out)


def calendar_items(lo: date, hi: date) -> List[Tuple[str, date, str, str]]:
    rows = _load()
    clients = _clients(rows)
    out = []
    for i in _of(rows, "invoice"):
        day = clock.parse_day(i["due"])
        if i["status"] == "sent" and lo <= day <= hi:
            out.append((f"invoice-{i['id']}", day, f"Invoice {i['number']} due: {_name(i['client_id'], clients)} "
                        f"{money(i['amount'], _note(i['client_id'], clients))}", "invoice"))
    return sorted(out, key=lambda x: (x[1], x[0]))


def year_lines(year: int) -> List[str]:
    rows = _load()
    clients = _clients(rows)
    first, last = f"{year}-01-01", f"{year}-12-31"
    out = []
    entries = [e for e in _of(rows, "entry") if first <= e["date"] <= last]
    if entries:
        mins = sum(int(e["minutes"]) for e in entries)
        bill = sum(int(e["minutes"]) for e in entries if e["billable"])
        who = len({e["client_id"] for e in entries})
        out.append(f"Time tracked: {hm(mins)} ({hm(bill)} billable) for {kit.plural(who, 'client')}")
    invs = _of(rows, "invoice")
    sent = [i for i in invs if first <= i["date"] <= last]
    paid = [i for i in invs if i["status"] == "paid" and first <= i["paid_on"] <= last]
    parts = []
    if sent:
        parts.append(f"invoiced {_totals([(i['amount'], _note(i['client_id'], clients)) for i in sent])} "
                     f"in {kit.plural(len(sent), 'invoice')}")
    if paid:
        parts.append(f"{_totals([(i['amount'], _note(i['client_id'], clients)) for i in paid])} paid")
    if parts:
        text = ", ".join(parts)
        out.append(text[0].upper() + text[1:])
    return out


def timeline_events(first: str, last: str) -> List[Tuple[str, str, str]]:
    rows = _load()
    clients = _clients(rows)
    return sorted((i["paid_on"], "invoices", f"Invoice {i['number']} paid by {_name(i['client_id'], clients)}")
                  for i in _of(rows, "invoice") if i["status"] == "paid" and first <= i["paid_on"] <= last)


def search_text(row: Any) -> str:
    if not isinstance(row, dict) or not valid(row):
        return ""
    kind = row["kind"]
    if kind == "client":
        return row["name"]
    if kind in ("entry", "timer"):
        return " ".join(x for x in (row.get("project"), row.get("note")) if x)
    return f"{row['number']} {_name(row['client_id'], _clients(_load()))}"


def search_label(row: Any) -> str:
    if not isinstance(row, dict) or not valid(row):
        return "Time log row"
    clients = _clients(_load())
    kind = row["kind"]
    if kind == "client":
        return f"Client {row['name']} ({money(row['rate'], (row.get('currency_note') or '').strip())} an hour)"
    if kind == "entry":
        return f"Time {row['date']} {_label(_name(row['client_id'], clients), row.get('project'))}: {hm(row['minutes'])}"
    if kind == "timer":
        return f"Timer {_label(_name(row['client_id'], clients), row.get('project'))} since {row['started'].replace('T', ' ')}"
    return (f"Invoice {row['number']} {_name(row['client_id'], clients)} "
            f"{money(row['amount'], _note(row['client_id'], clients))} ({'paid' if row['status'] == 'paid' else 'open'})")


# ------------------------------------------------------------------ tool entry point

def _income(dispatch, inv: Dict[str, Any], name: str) -> str:
    try:
        out = dispatch("log_income", {"amount": inv["amount"], "source": f"Invoice {inv['number']} {name}",
                                      "date": inv["paid_on"]})
    except Exception as e:  # noqa: BLE001 - the invoice is paid either way
        return f"\nIncome not logged: {e}"
    return "\n" + str(out).splitlines()[0] if str(out).strip() else ""


def run_tool(name: str, inp: Dict[str, Any], dispatch=None, **_ctx: Any) -> str:
    if not isinstance(inp, dict):
        inp = {}
    try:
        if name == "add_client":
            res = add_client(inp.get("name"), inp.get("rate"), inp.get("currency_note"))
            c = res["client"]
            rate = f"{money(c['rate'], c.get('currency_note') or '')} an hour" if c["rate"] else "no hourly rate yet"
            if res["updated"]:
                return f"Client {c['name']} updated: {rate}. Invoices already sent keep their amounts."
            return f"Client added: {c['name']}, {rate} [id={c['id']}]. Track time with start_timer or log_time."
        if name == "start_timer":
            res = start_timer(inp.get("client"), inp.get("project"), inp.get("note"))
            t = res["timer"]
            return (f"Timer started for {_label(res['client']['name'], t['project'])} at {t['started'][11:]} "
                    f"[id={t['id']}]. Stop it with stop_timer.")
        if name == "stop_timer":
            res = stop_timer(inp.get("note"))
            e = res["entry"]
            return (f"Timer stopped: {hm(e['minutes'])} for {_label(res['name'], e['project'])} on {e['date']} "
                    f"(from {res['started']:%H:%M}) [entry={e['id']}].")
        if name == "log_time":
            res = log_time(inp.get("client"), inp.get("minutes"), inp.get("hours"), inp.get("project"),
                           inp.get("date"), inp.get("note"), inp.get("billable"))
            e = res["entry"]
            extra = "" if e["billable"] else ", not billable"
            return (f"Logged {hm(e['minutes'])} for {_label(res['client']['name'], e['project'])} on {e['date']}"
                    f"{extra} [entry={e['id']}].")
        if name == "get_timesheet":
            return timesheet(inp.get("client"), inp.get("days"), inp.get("project"))
        if name == "create_invoice":
            res = create_invoice(inp.get("client"), inp.get("days"), inp.get("due_days"))
            inv, c, es = res["invoice"], res["client"], res["entries"]
            span = es[0]["date"] if es[0]["date"] == es[-1]["date"] else f"{es[0]['date']} to {es[-1]['date']}"
            note = (c.get("currency_note") or "").strip()
            return (f"Invoice {inv['number']} for {c['name']}: {hm(inv['minutes'])} "
                    f"({kit.plural(len(es), 'entry')}, {span}) at {money(c['rate'], note)} an hour = "
                    f"{money(inv['amount'], note)}, due {inv['due']} [id={inv['id']}].")
        if name == "mark_invoice_paid":
            log = _flag(inp.get("log_income"), "log_income", True)
            res = mark_paid(inp.get("invoice"), inp.get("date"))
            inv = res["invoice"]
            out = f"Invoice {inv['number']} ({res['name']}, {money(inv['amount'], res['note'])}) marked paid on {inv['paid_on']}."
            if dispatch is not None and log:
                out += _income(dispatch, inv, res["name"])
            return out
        if name == "get_invoices":
            return invoices_text(inp.get("filter"))
        if name == "delete_time_entry":
            res = delete_entry(inp.get("entry"))
            r = res["row"]
            if r.get("kind") == "entry" and valid(r):
                return f"Removed {hm(r['minutes'])} for {_label(res['name'], r.get('project'))} on {r['date']}."
            if r.get("kind") == "timer" and valid(r):
                return (f"Discarded the timer for {_label(res['name'], r.get('project'))} started "
                        f"{r['started'].replace('T', ' ')}.")
            freed = f" {kit.plural(res['freed'], 'time entry')} can be invoiced again." if res["freed"] else ""
            return f"Removed the unreadable row {r.get('id')}.{freed}"
        if name == "delete_client":
            res = delete_client(inp.get("client"))
            kept = []
            if res["entries"]:
                kept.append(kit.plural(res["entries"], "time entry"))
            if res["invoices"]:
                kept.append(kit.plural(res["invoices"], "invoice"))
            tail = f" Its {' and '.join(kept)} stay, shown as {DELETED}." if kept else ""
            return f"Deleted client {res['client'].get('name')}.{tail}"
    except (ValueError, TypeError) as e:
        verb = {"add_client": "Client not added", "start_timer": "Timer not started", "stop_timer": "Timer not stopped",
                "log_time": "Time not logged", "get_timesheet": "Cannot show the timesheet",
                "create_invoice": "Invoice not created", "mark_invoice_paid": "Invoice not marked paid",
                "get_invoices": "Cannot show invoices", "delete_time_entry": "Entry not removed",
                "delete_client": "Client not deleted"}.get(name, "Time tracking error")
        return f"{verb}: {e}"
    return f"Unknown time tracking tool: {name}"
