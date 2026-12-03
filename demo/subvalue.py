"""
Hermes Life OS - Subscription Value
=====================================
Is a subscription worth it? Note the days you use it (`log_subscription_use`)
and see what each day of use costs, and which paid services you have stopped
using. A subscription whose use was never logged is not judged at all, and
nothing is said before four weeks of tracking.

The use days are kept in the subscription's own entry ("uses": ["YYYY-MM-DD"]),
so they are exported, backed up and deleted with it. No network call is made.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List

import clock
import plannerkit as kit
import subscriptions

DEFAULT_DAYS = 90
MIN_DAYS = 28
MAX_DAYS = 365
MAX_USES = 730
DAYS_PER_MONTH = 365.25 / 12


def _storage():
    import storage
    return storage


def _uses(sub: Dict[str, Any]) -> List[str]:
    """The readable use days, oldest first, each once; future days are ignored."""
    raw = sub.get("uses")
    out = set()
    for value in raw if isinstance(raw, list) else []:
        try:
            day = clock.parse_day(value)
        except ValueError:
            continue
        if day <= clock.today():
            out.add(day.isoformat())
    return sorted(out)


def log_use(ref: Any, date: Any = None) -> Dict[str, Any]:
    day = clock.resolve_entry_date(date)
    subs = subscriptions._load()
    sub = subscriptions._resolve(subs, ref)
    if not sub.get("active", True):
        raise ValueError(f"'{sub.get('name')}' is cancelled.")
    uses = _uses(sub)
    already = day in uses
    if not already:
        sub["uses"] = sorted(uses + [day])[-MAX_USES:]
        _storage().save_subscriptions(subs)
    return {"sub": sub, "date": day, "already": already}


def _days(value: Any) -> int:
    if value is None or value == "":
        return DEFAULT_DAYS
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) \
            or not MIN_DAYS <= value <= MAX_DAYS:
        raise ValueError(f"days must be a whole number from {MIN_DAYS} to {MAX_DAYS}.")
    return int(value)


def report(days: Any = None) -> List[Dict[str, Any]]:
    """One row per active subscription. `state` is unused, used, early (tracked for
    less than four weeks) or untracked."""
    window = _days(days)
    today = clock.today()
    out = []
    for sub in subscriptions.active():
        monthly = subscriptions.monthly_equivalent(sub["amount"], sub["cycle"])
        uses = _uses(sub)
        row = {"sub": sub, "monthly": monthly, "uses": 0, "span": 0, "per_use": None, "last": uses[-1] if uses else None}
        if not uses:
            row["state"] = "untracked"
        else:
            # only the time since tracking began counts, so a new habit of logging is not read as no use
            span = min(window, (today - clock.parse_day(uses[0])).days + 1)
            first = (today - timedelta(days=span - 1)).isoformat()
            count = sum(1 for d in uses if d >= first)
            row.update(uses=count, span=span)
            if span < MIN_DAYS:
                row["state"] = "early"
            elif count == 0:
                row["state"] = "unused"
            else:
                row.update(state="used", per_use=monthly * span / DAYS_PER_MONTH / count)
        out.append(row)
    rank = {"unused": 0, "used": 1, "early": 2, "untracked": 3}
    out.sort(key=lambda r: (rank[r["state"]], -(r["per_use"] or 0), -r["monthly"], str(r["sub"].get("name", "")).lower()))
    return out


def format_report(rows: List[Dict[str, Any]]) -> str:
    if not rows:
        return "No active subscriptions. Add one with add_subscription."
    lines = []
    for r in rows:
        name, monthly = r["sub"].get("name", "?"), r["monthly"]
        if r["state"] == "unused":
            lines.append(f"- {name}: not used in the last {r['span']} days (last {r['last']}), {monthly:.2f}/month, "
                         f"{monthly * 12:.2f}/year")
        elif r["state"] == "used":
            lines.append(f"- {name}: {r['per_use']:.2f} per day of use ({kit.plural(r['uses'], 'day')} in {r['span']}), "
                         f"{monthly:.2f}/month")
        elif r["state"] == "early":
            lines.append(f"- {name}: tracked for {kit.plural(r['span'], 'day')}, a verdict needs {MIN_DAYS}")
        else:
            lines.append(f"- {name}: no use logged yet ({monthly:.2f}/month); use log_subscription_use")
    unused = [r for r in rows if r["state"] == "unused"]
    head = "Subscription value:"
    if unused:
        total = sum(r["monthly"] for r in unused)
        head = (f"Subscription value: {kit.plural(len(unused), 'subscription')} unused, "
                f"{total:.2f}/month ({total * 12:.2f}/year):")
    return head + "\n" + "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "log_subscription_use":
            r = log_use(inp.get("subscription"), inp.get("date"))
            if r["already"]:
                return f"{r['sub']['name']} was already marked as used on {r['date']}."
            return f"Noted: used {r['sub']['name']} on {r['date']}."
        if name == "get_subscription_value":
            return format_report(report(inp.get("days")))
    except (ValueError, TypeError) as e:
        verb = "Use not logged" if name == "log_subscription_use" else "Cannot work out the value"
        return f"{verb}: {e}"
    return f"Unknown subscription value tool: {name}"
