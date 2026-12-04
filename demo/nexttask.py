"""
Hermes Life OS - What Should I Do Now?
========================================
One answer instead of a list: given the minutes you have and how much energy
you have, the open task (or today's priority) that is most worth doing now,
with the reasons and two alternatives. Today's priorities come first, then
overdue and soon-due work and high priority; a task whose estimate does not fit
the time is left out (30 minutes is assumed without an estimate). With low
energy short tasks are preferred, with high energy the big ones. Skills behind their weekly practice goal are
candidates too (log_practice when done).

Read-only and network-free: nothing is completed or scheduled.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

DEFAULT_MINUTES = 30            # assumed when a task has no estimate
MAX_MINUTES = 600
ENERGIES = ("low", "normal", "high")
_ENERGY_ALIASES = {"tired": "low", "drained": "low", "medium": "normal", "ok": "normal", "fresh": "high",
                   "energized": "high", "energised": "high"}


def parse_minutes(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not 5 <= value <= MAX_MINUTES:
        raise ValueError(f"minutes must be a whole number from 5 to {MAX_MINUTES}.")
    return int(value)


def parse_energy(value: Any) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return "normal"
    key = str(value).strip().lower()
    key = _ENERGY_ALIASES.get(key, key)
    if key not in ENERGIES:
        raise ValueError(f"energy must be one of {', '.join(ENERGIES)}.")
    return key


def _estimate(t: Dict[str, Any]) -> int:
    m = t.get("minutes")
    return m if isinstance(m, int) and not isinstance(m, bool) and m > 0 else DEFAULT_MINUTES


def candidates(minutes: Optional[int] = None, energy: str = "normal") -> Dict[str, Any]:
    """{"picks": [{"text", "id", "minutes", "score", "why"}], "too_long": [task]} best first."""
    import tasks
    today = clock.today()
    linked, free = set(), []
    try:
        import priorities
        for p in priorities.open_today():
            if p.get("task_id"):
                linked.add(p["task_id"])
            elif isinstance(p.get("text"), str) and p["text"].strip():
                free.append(p)
    except Exception:  # noqa: BLE001 - priorities are a bonus, never a blocker
        pass
    picks, too_long = [], []
    for t in tasks._rows(tasks._load()):
        if t.get("done") or not isinstance(t.get("text"), str):
            continue
        est = _estimate(t)
        if minutes is not None and est > minutes:
            too_long.append(t)
            continue
        score, why = 0, []
        if t.get("id") in linked:
            score += 100
            why.append("one of today's priorities")
        try:
            left = (clock.parse_day(t.get("due")) - today).days if t.get("due") else None
        except ValueError:
            left = None
        if left is not None and left < 0:
            score += 50 + min(-left, 20)
            why.append(f"overdue {kit.plural(-left, 'day')}")
        elif left == 0:
            score += 40
            why.append("due today")
        elif left is not None and left <= 3:
            score += 20
            why.append(f"due {kit.when_text(left)}")
        prio = t.get("priority")
        if prio == "high":
            score += 15
            why.append("high priority")
        elif prio == "low":
            score -= 5
        if energy == "low":
            score += 10 if est <= 20 else (-20 if est > 60 else 0)
            if est <= 20:
                why.append("short, good for low energy")
        elif energy == "high" and est >= 60:
            score += 10
            why.append("a big one, good for high energy")
        if minutes is not None and est >= minutes * 0.6:
            score += 5
            why.append(f"uses your {minutes} minutes well")
        picks.append({"text": t["text"], "id": t.get("id"), "minutes": est, "score": score,
                      "estimated": isinstance(t.get("minutes"), int) and not isinstance(t.get("minutes"), bool),
                      "due": t.get("due"), "why": why})
    try:
        import skills
        for k in skills.next_candidates():
            size = max(15, min(k["need"], minutes or 30, 60))
            if minutes is not None and size > minutes:
                continue
            score = 25 + (10 if energy == "high" else 0)
            picks.append({"text": f"Practice {k['name']}", "id": k["id"], "minutes": size, "score": score,
                          "estimated": True, "due": None, "kind": "skill",
                          "why": [f"{k['name']} is {k['need']} min behind this week's goal"]})
    except Exception:  # noqa: BLE001 - skills are a bonus, never a blocker
        pass
    for p in free:
        picks.append({"text": p["text"], "id": p.get("id"), "minutes": None, "score": 100, "estimated": False,
                      "due": None, "why": ["one of today's priorities"], "priority": True})
    picks.sort(key=lambda x: (-x["score"], str(x["due"] or "9999"), x["minutes"] or 0, x["text"].lower()))
    return {"picks": picks, "too_long": sorted(too_long, key=_estimate)}


def format_pick(data: Dict[str, Any], minutes: Optional[int], energy: str) -> str:
    picks = data["picks"]
    if not picks:
        if data["too_long"]:
            t = data["too_long"][0]
            return (f"Nothing fits in {minutes} minutes. The shortest open task is '{t.get('text')}' "
                    f"(~{_estimate(t)} min) [id={t.get('id')}]. Maybe start it, or pick a 5-minute tidy-up.")
        return "No open tasks or priorities. Add one with add_task or quick_add, or enjoy the free time."
    best = picks[0]
    size = "" if best["minutes"] is None else f" (~{best['minutes']} min{'' if best['estimated'] else ', no estimate'})"
    kind = best.get("kind") or ("priority" if best.get("priority") else "task")
    why = "; ".join(best["why"]) or "the oldest open task"
    lines = [f"Do this now: {best['text']}{size} [{kind} id={best['id']}]", f"Why: {why}."]
    if len(picks) > 1:
        lines.append("Or: " + "; ".join(f"{p['text']}" + ("" if p["minutes"] is None else f" (~{p['minutes']} min)")
                                       for p in picks[1:3]))
    ctx = []
    if minutes is not None:
        ctx.append(f"{minutes} minutes")
        if data["too_long"]:
            ctx.append(f"{kit.plural(len(data['too_long']), 'task')} too long for that")
    if energy != "normal":
        ctx.append(f"{energy} energy")
    if ctx:
        lines.append("Based on: " + ", ".join(ctx) + ".")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "suggest_next_task":
            minutes = parse_minutes(inp.get("minutes"))
            energy = parse_energy(inp.get("energy"))
            return format_pick(candidates(minutes, energy), minutes, energy)
    except (ValueError, TypeError) as e:
        return f"Cannot suggest a task: {e}"
    return f"Unknown next task tool: {name}"
