"""
Hermes Life OS - Shared Expenses
==================================
Money spent together with a group (flatmates, a holiday, a club): who paid
what, who owes whom, and a short list of payments (never more than one fewer
than the people in the group) that settles everything. The debts
module tracks one-to-one loans; this is for a group where everyone pays now
and then and the shares are split.

Every group includes you as "me". An expense is split equally among the
members it names (all by default), or by whole-number weights ("shares"); cents
are never lost: the rounding remainder goes to the first people in the split.
When you are part of a split, your share is logged as your own expense (the
rest of what you paid is money others owe you, not spending).

Stored in groups.json as {"id", "name", "members", "created", "expenses",
"settlements"} dicts; an expense is {"id", "date", "amount", "paid_by",
"split", "note"} with `split` mapping member to share, a settlement is {"id",
"date", "from", "to", "amount"}. Amounts are in cents internally and have no
currency. No network call is made by this module.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

ME = "me"
MAX_GROUPS = 100
MAX_MEMBERS = 20
MAX_NAME = 40
MAX_MEMBER = 40
MAX_NOTE = 120
MAX_EXPENSES = 2000
MAX_AMOUNT = 10_000_000
MAX_WEIGHT = 100


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_groups(), lambda r: _storage().save_groups(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def fmt(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def _cents(value: Any, what: str = "amount") -> int:
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            raise ValueError(f"{what} must be a number above 0.") from None
    if not _number(value) or not 0 < value <= MAX_AMOUNT:
        raise ValueError(f"{what} must be a number above 0.")
    cents = int(round(value * 100))
    if cents <= 0:
        raise ValueError(f"{what} must be a number above 0.")
    return cents


def _member_list(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [v for v in value.replace(";", ",").split(",")]
    if not isinstance(value, list):
        raise ValueError("members must be a list of names.")
    out: List[str] = []
    for v in value:
        if isinstance(v, str) and not v.strip():
            continue
        name = kit.clean_text(v, "member", MAX_MEMBER)
        if name.lower() in ("me", "i", "myself", "you"):
            name = ME
        if name.lower() not in (o.lower() for o in out):
            out.append(name)
    return out


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("name"), str) or not row["name"].strip():
        return False
    members = row.get("members")
    if not isinstance(members, list) or ME not in members or not all(isinstance(m, str) and m for m in members):
        return False
    return all(row.get(k) is None or isinstance(row.get(k), list) for k in ("expenses", "settlements"))


def _member(group: Dict[str, Any], ref: Any, what: str = "member") -> str:
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError(f"say which {what}.")
    key = ref.strip().lower()
    if key in ("me", "i", "myself", "you"):
        return ME
    exact = [m for m in group["members"] if m.lower() == key]
    if exact:
        return exact[0]
    hits = [m for m in group["members"] if key in m.lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise ValueError(f"'{ref.strip()}' is not in {group['name']} ({', '.join(group['members'])}).")
    raise ValueError(f"'{ref.strip()}' matches {', '.join(hits)}. Use the full name.")


def expenses(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Readable expenses: a positive amount, a member who paid and a split
    of members whose shares add up to the amount."""
    out = []
    for e in group.get("expenses") if isinstance(group.get("expenses"), list) else []:
        if not isinstance(e, dict) or not isinstance(e.get("amount"), int) or isinstance(e.get("amount"), bool) \
                or e["amount"] <= 0 or e.get("paid_by") not in group["members"]:
            continue
        split = e.get("split")
        if not isinstance(split, dict) or not split or any(k not in group["members"] or not isinstance(v, int)
                                                           or isinstance(v, bool) or v < 0 for k, v in split.items()):
            continue
        if sum(split.values()) != e["amount"]:
            continue
        out.append(e)
    return sorted(out, key=lambda e: str(e.get("date")))   # stable: same-day expenses keep the order they were logged


def settlements(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for s in group.get("settlements") if isinstance(group.get("settlements"), list) else []:
        if isinstance(s, dict) and s.get("from") in group["members"] and s.get("to") in group["members"] \
                and s["from"] != s["to"] and isinstance(s.get("amount"), int) and not isinstance(s["amount"], bool) \
                and s["amount"] > 0:
            out.append(s)
    return out


def split_amount(cents: int, members: List[str], weights: Optional[Dict[str, int]] = None) -> Dict[str, int]:
    """Shares that add up to exactly `cents`; the remainder goes to the first members."""
    w = {m: (weights or {}).get(m, 1) for m in members}
    total = sum(w.values())
    shares = {m: cents * w[m] // total for m in members}
    rest = cents - sum(shares.values())
    for m in [m for m in members if w[m] > 0][:rest] if rest else []:
        shares[m] += 1
    return shares


def balances(group: Dict[str, Any]) -> Dict[str, int]:
    """Net cents per member: above 0 = others owe them, below 0 = they owe."""
    net = {m: 0 for m in group["members"]}
    for e in expenses(group):
        net[e["paid_by"]] += e["amount"]
        for m, share in e["split"].items():
            net[m] -= share
    for s in settlements(group):
        net[s["from"]] += s["amount"]
        net[s["to"]] -= s["amount"]
    return net


def transfers(net: Dict[str, int]) -> List[Tuple[str, str, int]]:
    """Payments that bring everyone to 0: the largest debtor pays the largest creditor first,
    so there are never more than len(net) - 1 of them."""
    debtors = sorted(([m, -v] for m, v in net.items() if v < 0), key=lambda x: (-x[1], x[0]))
    creditors = sorted(([m, v] for m, v in net.items() if v > 0), key=lambda x: (-x[1], x[0]))
    out = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        pay = min(debtors[i][1], creditors[j][1])
        out.append((debtors[i][0], creditors[j][0], pay))
        debtors[i][1] -= pay
        creditors[j][1] -= pay
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return out


def _resolve(rows: List[Any], ref: Any) -> Dict[str, Any]:
    pool = kit.only_dicts(rows)
    if ref in (None, "") and len([r for r in pool if valid(r)]) == 1:
        return next(r for r in pool if valid(r))
    return kit.resolve(pool, ref, "group", "name", "get_group_balances")


def _who(m: str) -> str:
    return "you" if m == ME else m


# ------------------------------------------------------------------ operations

def add_group(name: Any, members: Any) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    people = _member_list(members)
    people = [ME] + [m for m in people if m != ME]   # you always come first
    if len(people) < 2:
        raise ValueError("a group needs at least one other member besides you.")
    if len(people) > MAX_MEMBERS:
        raise ValueError(f"a group can have at most {MAX_MEMBERS} members.")
    rows = _load()
    if len(rows) >= MAX_GROUPS:
        raise ValueError(f"you already have {MAX_GROUPS} groups.")
    if any(str(r.get("name", "")).lower() == clean.lower() for r in kit.only_dicts(rows)):
        raise ValueError(f"there is already a group called '{clean}'.")
    row = {"id": kit.new_id(), "name": clean, "members": people, "created": clock.today_str(), "expenses": [],
           "settlements": []}
    rows.append(row)
    _storage().save_groups(rows)
    return row


def log_expense(ref: Any, amount: Any, paid_by: Any = None, split_among: Any = None, shares: Any = None,
                note: Any = None, date: Any = None) -> Dict[str, Any]:
    cents = _cents(amount)
    day = clock.resolve_entry_date(date)
    text = kit.clean_text(note, "note", MAX_NOTE, required=False)
    rows = _load()
    group = _resolve(rows, ref)
    if not valid(group):
        raise ValueError(f"'{group.get('name')}' cannot be read; see get_repair_suggestions.")
    payer = _member(group, paid_by if paid_by not in (None, "") else ME, "payer")
    if split_among in (None, "", []):
        # with shares and no split_among, only the members given a share take part
        among = [] if shares not in (None, {}, "") else list(group["members"])
    else:
        among = []
        for ref_m in _member_list(split_among):
            m = _member(group, ref_m)
            if m not in among:
                among.append(m)
    weights = None
    if shares not in (None, {}, ""):
        if not isinstance(shares, dict):
            raise ValueError("shares must map members to whole-number weights, for example {'Ali': 2, 'me': 1}.")
        weights = {}
        for k, v in shares.items():
            m = _member(group, k)
            if not _number(v) or v != int(v) or not 0 <= v <= MAX_WEIGHT:
                raise ValueError(f"the share of {k} must be a whole number from 0 to {MAX_WEIGHT}.")
            weights[m] = int(v)
            if m not in among:
                among.append(m)
        if sum(weights.get(m, 1) for m in among) == 0:
            raise ValueError("at least one share must be above 0.")
    split = {m: c for m, c in split_amount(cents, among, weights).items() if c > 0}
    if len(expenses(group)) >= MAX_EXPENSES:
        raise ValueError(f"{group['name']} already has {MAX_EXPENSES} expenses.")
    item = {"id": kit.new_id(), "date": day, "amount": cents, "paid_by": payer, "split": split, "note": text}
    group["expenses"] = [e for e in (group.get("expenses") or []) if isinstance(e, dict)] + [item]
    _storage().save_groups(rows)
    return {"group": group, "expense": item}


def settle(ref: Any, payer: Any, payee: Any = None, amount: Any = None, date: Any = None) -> Dict[str, Any]:
    day = clock.resolve_entry_date(date)
    rows = _load()
    group = _resolve(rows, ref)
    if not valid(group):
        raise ValueError(f"'{group.get('name')}' cannot be read; see get_repair_suggestions.")
    frm = _member(group, payer, "payer")
    plan = transfers(balances(group))
    if payee in (None, ""):
        mine = [t for t in plan if t[0] == frm]
        if len(mine) != 1:
            raise ValueError(f"say who {_who(frm)} paid" + ("." if mine else f": {_who(frm)} owes nothing in {group['name']}."))
        to = mine[0][1]
    else:
        to = _member(group, payee, "payee")
    if frm == to:
        raise ValueError("someone cannot pay themselves.")
    if amount in (None, ""):
        due = next((t[2] for t in plan if t[0] == frm and t[1] == to), 0)
        if not due:
            raise ValueError(f"the suggested payments do not include {_who(frm)} to {_who(to)}; give the amount.")
        cents = due
    else:
        cents = _cents(amount)
    s = {"id": kit.new_id(), "date": day, "from": frm, "to": to, "amount": cents}
    group["settlements"] = [x for x in (group.get("settlements") or []) if isinstance(x, dict)] + [s]
    _storage().save_groups(rows)
    return {"group": group, "settlement": s}


def delete_expense(ref: Any, expense: Any = None) -> Dict[str, Any]:
    rows = _load()
    group = _resolve(rows, ref)
    items = expenses(group) if valid(group) else []
    if not items:
        raise ValueError(f"{group.get('name')} has no expenses.")
    if expense in (None, "", "last"):
        gone = items[-1]
    else:
        key = str(expense).strip().lower()
        gone = next((e for e in items if str(e.get("id", "")).lower() == key), None)
        if gone is None:
            raise ValueError(f"no expense '{str(expense).strip()}' in {group['name']}. get_group_balances shows the ids.")
    group["expenses"] = [e for e in group.get("expenses") or [] if e is not gone]
    _storage().save_groups(rows)
    return {"group": group, "expense": gone}


def delete_group(ref: Any) -> Dict[str, Any]:
    rows = _load()
    group = kit.resolve(rows, ref, "group", "name", "get_group_balances")
    _storage().save_groups([r for r in rows if r is not group])
    return group


def groups() -> List[Dict[str, Any]]:
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)), key=lambda r: r["name"].lower())


def with_person(name: str) -> List[str]:
    """Lines about what is open between you and `name` in your groups, for prepare_meeting."""
    out = []
    for g in groups():
        m = next((x for x in g["members"] if x.lower() == name.lower()), None)
        if m is None:
            continue
        for frm, to, c in transfers(balances(g)):
            if {frm, to} == {ME, m}:
                out.append(f"{g['name']}: " + (f"you owe {m} {fmt(c)}" if frm == ME else f"{m} owes you {fmt(c)}"))
    return out


# ------------------------------------------------------------------ formatting

def _expense_line(e: Dict[str, Any]) -> str:
    among = ", ".join(_who(m) for m in e["split"])
    note = f" {e['note']}" if e.get("note") else ""
    return f"{e['date']}{note}: {fmt(e['amount'])} paid by {_who(e['paid_by'])}, split {among} [expense={e['id']}]"


def format_group(g: Dict[str, Any]) -> str:
    net = balances(g)
    items = expenses(g)
    total = sum(e["amount"] for e in items)
    mine = sum(e["split"].get(ME, 0) for e in items)
    lines = [f"{g['name']} ({', '.join(_who(m) for m in g['members'])}) [id={g['id']}]",
             f"Spent together: {fmt(total)} in {kit.plural(len(items), 'expense')}; your share {fmt(mine)}."]
    lines.append("Balances: " + ", ".join(
        f"{_who(m)} {'+' if v > 0 else ''}{fmt(v)}" if v else f"{_who(m)} 0.00" for m, v in net.items()))
    plan = transfers(net)
    if plan:
        lines.append("To settle up:")
        lines += [f"- {'You pay' if a == ME else a + ' pays'} {_who(b)} {fmt(c)}" for a, b, c in plan]
    else:
        lines.append("Everyone is settled up.")
    if items:
        lines.append("Recent expenses:")
        lines += [f"- {_expense_line(e)}" for e in items[-5:][::-1]]
    return "\n".join(lines)


def format_overview() -> str:
    rows = groups()
    if not rows:
        return "No shared expense groups yet. Start one with add_expense_group, for example a flat or a trip."
    lines = [f"{kit.plural(len(rows), 'group')}:"]
    for g in rows:
        v = balances(g)[ME]
        state = "settled" if v == 0 else (f"you are owed {fmt(v)}" if v > 0 else f"you owe {fmt(-v)}")
        lines.append(f"- {g['name']}: {state} ({kit.plural(len(g['members']) - 1, 'other')}) [id={g['id']}]")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], dispatch=None, **_ctx: Any) -> str:
    try:
        if name == "add_expense_group":
            g = add_group(inp.get("name"), inp.get("members"))
            return (f"Group {g['name']} created with {', '.join(_who(m) for m in g['members'])} [id={g['id']}]. "
                    f"Log what someone paid with log_group_expense.")
        if name == "log_group_expense":
            res = log_expense(inp.get("group"), inp.get("amount"), inp.get("paid_by"), inp.get("split_among"),
                              inp.get("shares"), inp.get("note"), inp.get("date"))
            g, e = res["group"], res["expense"]
            out = f"Logged in {g['name']}: {_expense_line(e)}."
            mine = e["split"].get(ME, 0)
            want = str(inp.get("log_expense", True)).strip().lower() not in ("false", "no", "0")
            if mine and want and dispatch is not None:
                line = dispatch("log_expense", {"amount": mine / 100, "category": inp.get("category") or "shared",
                                                "notes": f"{g['name']}: {e.get('note') or 'shared expense'}",
                                                "date": e["date"]})
                out += f"\nYour share: {str(line).splitlines()[0]}"
            v = balances(g)[ME]
            out += "\n" + ("You are settled up." if v == 0 else (f"Others owe you {fmt(v)} in {g['name']}." if v > 0
                                                                else f"You owe {fmt(-v)} in {g['name']}."))
            return out
        if name == "get_group_balances":
            if inp.get("group") in (None, ""):
                rows = groups()
                return format_group(rows[0]) if len(rows) == 1 else format_overview()
            g = _resolve(_load(), inp.get("group"))
            if not valid(g):
                raise ValueError(f"'{g.get('name')}' cannot be read; see get_repair_suggestions.")
            return format_group(g)
        if name == "settle_group_debt":
            res = settle(inp.get("group"), inp.get("from"), inp.get("to"), inp.get("amount"), inp.get("date"))
            s, g = res["settlement"], res["group"]
            left = transfers(balances(g))
            tail = "Everyone is settled up." if not left else f"{kit.plural(len(left), 'payment')} still open."
            return f"Recorded: {_who(s['from'])} paid {_who(s['to'])} {fmt(s['amount'])} in {g['name']}. {tail}"
        if name == "delete_group_expense":
            res = delete_expense(inp.get("group"), inp.get("expense"))
            e = res["expense"]
            return (f"Removed {fmt(e['amount'])} ({e.get('note') or 'no note'}, {e['date']}) from {res['group']['name']}. "
                    f"If your share was logged as an expense, delete that one too.")
        if name == "delete_expense_group":
            return f"Deleted the group {delete_group(inp.get('group')).get('name')} with its expenses."
    except (ValueError, TypeError) as e:
        verb = {"add_expense_group": "Group not created", "log_group_expense": "Expense not logged",
                "get_group_balances": "Cannot show the group", "settle_group_debt": "Payment not recorded",
                "delete_group_expense": "Expense not removed"}.get(name, "Group not deleted")
        return f"{verb}: {e}"
    return f"Unknown shared expense tool: {name}"
