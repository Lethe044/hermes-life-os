"""
Hermes Life OS - Skills & Practice
====================================
Getting better at something (guitar, Spanish, drawing, chess, a programming
language) is mostly hours of practice. A skill has a target number of hours
(100 by default) and an optional weekly goal in minutes; every practice session
is logged with its length and, optionally, how it went (1-5) and a note.

From that Hermes works out the level (from "Starting" to "Master", by hours),
the streak of practice days, this week against the weekly goal, the pace of the
last four weeks and when the target will be reached at that pace. Crossing an
hour milestone (1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000 hours)
or the target is written to the wins journal.

It is tied into the rest of the planner:
- `plan_practice` proposes (or with apply=true creates) time blocks in this
  week's free gaps for skills behind their weekly goal; finishing such a block
  with finish_time_block logs the practice by itself.
- a skill can name a flashcard deck; its due cards show with the skill.
- the agenda, nudges, weekly review, life timeline and suggest_next_task show
  skills that fall behind.

Stored in skills.json as {"id", "name", "why", "target_hours", "weekly_minutes",
"deck", "status", "created", "sessions"} dicts; `status` is active or paused and
`sessions` the practice log as {"id", "date", "minutes", "quality", "note",
"block"} dicts (`block` is the id of the time block it came from). No network
call is made by this module.
"""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

MAX_SKILLS = 50
MAX_NAME = 40
MAX_WHY = 160
MAX_NOTE = 160
MAX_SESSIONS = 3000
MAX_SESSION_MINUTES = 720
DEFAULT_TARGET = 100
MAX_TARGET = 20000
MAX_WEEKLY = 3000
STATUSES = ("active", "paused")
PACE_DAYS = 28
NUDGE_AFTER_DAYS = 7
AGENDA_FROM_WEEKDAY = 3          # Thursday: from then on a skill behind its weekly goal shows in the agenda
PLAN_CHUNK = 60
PLAN_MIN = 15
PLAN_ROUND = 15
BLOCK_CATEGORY = "practice"
LEVELS: List[Tuple[float, str]] = [(0, "Starting"), (5, "Getting going"), (20, "Novice"), (50, "Developing"),
                                   (100, "Capable"), (250, "Skilled"), (500, "Advanced"), (1000, "Expert"),
                                   (2500, "Master")]
MILESTONES = (1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000)


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_skills(), lambda r: _storage().save_skills(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _whole(value: Any, what: str, low: int, high: int) -> int:
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        value = int(value.strip())
    if not _number(value) or value != int(value) or not low <= value <= high:
        raise ValueError(f"{what} must be a whole number from {low} to {high}.")
    return int(value)


def _target(value: Any) -> float:
    if value is None or value == "":
        return float(DEFAULT_TARGET)
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            raise ValueError(f"target_hours must be a number from 1 to {MAX_TARGET}.") from None
    if not _number(value) or not 1 <= value <= MAX_TARGET:
        raise ValueError(f"target_hours must be a number from 1 to {MAX_TARGET}.")
    return round(float(value), 1)


def _weekly(value: Any) -> int:
    if value is None or value == "":
        return 0
    return _whole(value, "weekly_minutes", 0, MAX_WEEKLY)


def _deck(value: Any) -> Optional[str]:
    text = kit.clean_text(value, "deck", 40, required=False).lower()
    return text or None


def sessions_of(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The readable sessions, oldest first."""
    out = []
    for s in row.get("sessions") if isinstance(row.get("sessions"), list) else []:
        if not isinstance(s, dict) or not _number(s.get("minutes")) or s["minutes"] <= 0:
            continue
        try:
            clock.parse_day(s.get("date"))
        except ValueError:
            continue
        out.append(s)
    return sorted(out, key=lambda s: (s["date"], str(s.get("id"))))


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("name"), str) or not row["name"].strip() or row.get("status") not in STATUSES:
        return False
    if not _number(row.get("target_hours")) or row["target_hours"] <= 0:
        return False
    w = row.get("weekly_minutes")
    if not _number(w) or w < 0:
        return False
    return row.get("sessions") is None or isinstance(row.get("sessions"), list)


def _resolve(rows: List[Any], ref: Any) -> Dict[str, Any]:
    return kit.resolve(rows, ref, "skill", "name", "get_skills")


# ------------------------------------------------------------------ numbers

def level(hours: float) -> Dict[str, Any]:
    """{"number", "name", "next_name", "next_at"} for this many hours."""
    idx = max(i for i, (at, _n) in enumerate(LEVELS) if hours >= at)
    nxt = LEVELS[idx + 1] if idx + 1 < len(LEVELS) else None
    return {"number": idx + 1, "name": LEVELS[idx][1], "next_name": nxt[1] if nxt else None,
            "next_at": nxt[0] if nxt else None}


def week_start() -> str:
    today = clock.today()
    return (today - timedelta(days=today.weekday())).isoformat()


def planned_blocks(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """This skill's practice blocks from today to Sunday that are not done yet."""
    import timeblocks
    today = clock.today()
    sunday = (today + timedelta(days=6 - today.weekday())).isoformat()
    return [b for b in kit.only_dicts(timeblocks._load()) if b.get("skill_id") == row.get("id") and not b.get("done")
            and today.isoformat() <= str(b.get("date") or "") <= sunday and timeblocks.span(b)]


def stats(row: Dict[str, Any]) -> Dict[str, Any]:
    today = clock.today()
    ss = sessions_of(row)
    total = sum(s["minutes"] for s in ss)
    monday = week_start()
    week = sum(s["minutes"] for s in ss if monday <= s["date"] <= today.isoformat())
    days = {s["date"] for s in ss}
    streak, cursor = 0, today if today.isoformat() in days else today - timedelta(days=1)
    while cursor.isoformat() in days:
        streak += 1
        cursor -= timedelta(days=1)
    last = ss[-1]["date"] if ss else None
    pace = None
    eta = None
    span = 0
    if ss:
        span = min(PACE_DAYS, (today - clock.parse_day(ss[0]["date"])).days + 1)
        first = (today - timedelta(days=span - 1)).isoformat()
        recent = sum(s["minutes"] for s in ss if s["date"] >= first)
        pace = recent / span   # minutes a day
        left = row["target_hours"] * 60 - total
        if left > 0 and pace > 0 and span >= 7:
            eta = (today + timedelta(days=math.ceil(left / pace))).isoformat()
    qualities = [s["quality"] for s in ss if _number(s.get("quality"))]
    trend = None
    if len(qualities) >= 6:
        half = min(5, len(qualities) // 2)
        trend = sum(qualities[-half:]) / half - sum(qualities[-2 * half:-half]) / half
    return {"total": total, "hours": total / 60, "week": week, "streak": streak, "last": last,
            "since": (today - clock.parse_day(last)).days if last else None, "pace": pace, "eta": eta,
            "sessions": len(ss), "pace_days": span, "quality_trend": trend, "level": level(total / 60)}


def behind(row: Dict[str, Any]) -> Optional[int]:
    """Minutes still missing this week (done plus planned blocks counted), or None
    when the skill has no weekly goal, is paused or is on track."""
    import timeblocks
    if row.get("status") != "active" or not row.get("weekly_minutes"):
        return None
    planned = 0
    try:
        planned = sum(timeblocks.span(b)[1] - timeblocks.span(b)[0] for b in planned_blocks(row))
    except Exception:  # noqa: BLE001 - an unreadable plan only means nothing is counted as planned
        planned = 0
    need = int(row["weekly_minutes"]) - stats(row)["week"] - planned
    return need if need > 0 else None


def _hm(minutes: float) -> str:
    minutes = int(round(minutes))
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h{minutes % 60:02d}"


# ------------------------------------------------------------------ operations

def add_skill(name: Any, target_hours: Any = None, weekly_minutes: Any = None, why: Any = None,
              deck: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    row = {"id": kit.new_id(), "name": clean, "why": kit.clean_text(why, "why", MAX_WHY, required=False),
           "target_hours": _target(target_hours), "weekly_minutes": _weekly(weekly_minutes), "deck": _deck(deck),
           "status": "active", "created": clock.today_str(), "sessions": []}
    rows = _load()
    if len(rows) >= MAX_SKILLS:
        raise ValueError(f"you already track {MAX_SKILLS} skills.")
    if any(str(r.get("name", "")).lower() == clean.lower() for r in kit.only_dicts(rows)):
        raise ValueError(f"there is already a skill called '{clean}'.")
    rows.append(row)
    _storage().save_skills(rows)
    return row


def _crossed(before_h: float, after_h: float, target: float) -> List[str]:
    out = [f"{m} hour{'s' if m != 1 else ''}" for m in MILESTONES if before_h < m <= after_h]
    if before_h < target <= after_h and target not in MILESTONES:
        out.append(f"the {target:g} hour target")
    elif before_h < target <= after_h:
        out[-1] += " (your target)"
    return out


def log_practice(ref: Any, minutes: Any, date: Any = None, quality: Any = None, note: Any = None,
                 block: Optional[str] = None, win: bool = True) -> Dict[str, Any]:
    mins = _whole(minutes, "minutes", 1, MAX_SESSION_MINUTES)
    day = clock.resolve_entry_date(date)
    q = None if quality in (None, "") else _whole(quality, "quality", 1, 5)
    text = kit.clean_text(note, "note", MAX_NOTE, required=False)
    rows = _load()
    row = _resolve(rows, ref)
    if not valid(row):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    if row["status"] != "active":
        raise ValueError(f"'{row['name']}' is paused. Resume it with update_skill(skill, {{'status': 'active'}}).")
    before = stats(row)
    session = {"id": kit.new_id(), "date": day, "minutes": mins, "quality": q, "note": text, "block": block}
    row["sessions"] = (sessions_of(row) + [session])[-MAX_SESSIONS:]
    _storage().save_skills(rows)
    after = stats(row)
    crossed = _crossed(before["hours"], after["hours"], row["target_hours"])
    won = None
    if crossed and win:
        try:
            import wins
            won = wins.log_win(f"{row['name']}: reached {crossed[-1]} of practice", ["skill"], day)["text"]
        except Exception:  # noqa: BLE001 - the wins journal is a bonus, never a reason to fail
            won = None
    return {"skill": row, "session": session, "stats": after, "crossed": crossed,
            "level_up": after["level"]["number"] > before["level"]["number"], "win": won}


def delete_practice(ref: Any, session: Any = None) -> Dict[str, Any]:
    """Removes one session (its id, or the latest one when none is given)."""
    rows = _load()
    row = _resolve(rows, ref)
    ss = sessions_of(row)
    if not ss:
        raise ValueError(f"'{row.get('name')}' has no practice logged.")
    if session in (None, "", "last"):
        gone = ss[-1]
    else:
        key = str(session).strip().lower()
        gone = next((s for s in ss if str(s.get("id", "")).lower() == key), None)
        if gone is None:
            raise ValueError(f"no session '{str(session).strip()}' for {row['name']}. get_skill shows the ids.")
    row["sessions"] = [s for s in ss if s is not gone]
    _storage().save_skills(rows)
    return {"skill": row, "session": gone}


def update_skill(ref: Any, fields: Any) -> Dict[str, Any]:
    kit.check_fields(fields, ("name", "target_hours", "weekly_minutes", "why", "deck", "status"))
    rows = _load()
    row = _resolve(rows, ref)
    changes: Dict[str, Any] = {}
    if "name" in fields:
        n = kit.clean_text(fields["name"], "name", MAX_NAME)
        if any(r is not row and str(r.get("name", "")).lower() == n.lower() for r in kit.only_dicts(rows)):
            raise ValueError(f"there is already a skill called '{n}'.")
        changes["name"] = n
    if "target_hours" in fields:
        changes["target_hours"] = _target(fields["target_hours"])
    if "weekly_minutes" in fields:
        changes["weekly_minutes"] = _weekly(fields["weekly_minutes"])
    if "why" in fields:
        changes["why"] = kit.clean_text(fields["why"], "why", MAX_WHY, required=False)
    if "deck" in fields:
        changes["deck"] = _deck(fields["deck"])
    if "status" in fields:
        st = str(fields["status"]).strip().lower()
        st = {"pause": "paused", "resume": "active", "resumed": "active"}.get(st, st)
        if st not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}.")
        changes["status"] = st
    row.update(changes)
    _storage().save_skills(rows)
    return row


def delete_skill(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = _resolve(rows, ref)
    _storage().save_skills([r for r in rows if r is not row])
    return row


def skills(include_paused: bool = True) -> List[Dict[str, Any]]:
    rows = [r for r in kit.only_dicts(_load()) if valid(r) and (include_paused or r["status"] == "active")]
    return sorted(rows, key=lambda r: (r["status"] != "active", r["name"].lower()))


# ------------------------------------------------------------------ time blocks

def plan(ref: Any = None) -> Dict[str, Any]:
    """{"proposals": [{"skill", "skill_id", "date", "start", "end", "minutes"}],
    "uncovered": {name: minutes}, "considered": n}: at most one block (up to an
    hour) per day and skill in this week's free gaps, overloaded days skipped."""
    import timebudgets
    import timeblocks
    import workload
    pool = skills(include_paused=False)
    if ref not in (None, ""):
        pool = [_resolve(pool, ref)] if pool else []
        if not pool:
            raise ValueError("no active skill to plan.")
    today = clock.today()
    days = [(today + timedelta(days=i)).isoformat() for i in range(7 - today.weekday())]
    try:
        status = {r["date"]: r["status"] for r in workload.forecast(len(days))["days"]}
    except Exception:  # noqa: BLE001
        status = {}
    gaps = {d: timebudgets._free_gaps(d) for d in days if status.get(d) != "overloaded"}
    proposals, uncovered, considered = [], {}, 0
    for row in pool:
        need = behind(row)
        if not need:
            continue
        considered += 1
        for d in days:
            if need <= 0:
                break
            for g in gaps.get(d, []):
                want = -(-need // PLAN_ROUND) * PLAN_ROUND   # rounded up, so no 5-minute rest is left behind
                take = min(PLAN_CHUNK, g[1] - g[0], max(want, PLAN_MIN))
                take -= take % PLAN_ROUND
                if take < PLAN_MIN:
                    continue
                proposals.append({"skill": row["name"], "skill_id": row["id"], "date": d,
                                  "start": timeblocks.fmt_time(g[0]), "end": timeblocks.fmt_time(g[0] + take),
                                  "minutes": take})
                g[0] += take + 5
                need -= take
                break
        if need > 0:
            uncovered[row["name"]] = need
    return {"proposals": proposals, "uncovered": uncovered, "considered": considered}


def apply_plan(p: Dict[str, Any]) -> int:
    import timeblocks
    made = 0
    for x in p["proposals"]:
        block = timeblocks.add_time_block(title=f"Practice: {x['skill']}"[:timeblocks.MAX_TITLE], start=x["start"],
                                          end=x["end"], date=x["date"], category=BLOCK_CATEGORY)
        rows = timeblocks._load()
        for b in kit.only_dicts(rows):
            if b.get("id") == block.get("id"):
                b["skill_id"] = x["skill_id"]
        _storage().save_timeblocks(rows)
        made += 1
    return made


def log_from_block(block: Dict[str, Any]) -> Optional[str]:
    """Called when a practice block is finished: logs its length as practice once.
    Returns a line for the user, or None when the block is not a practice block."""
    import timeblocks
    sid = block.get("skill_id")
    if not sid:
        return None
    rows = _load()
    row = next((r for r in kit.only_dicts(rows) if r.get("id") == sid), None)
    if row is None:
        return "The skill of this practice block no longer exists, so no practice was logged."
    if any(s.get("block") == block.get("id") for s in sessions_of(row)):
        return None
    if str(block.get("date") or "") > clock.today_str():
        return f"Practice is logged when the day comes; use log_practice for {row.get('name')} then."
    a, b = timeblocks.span(block) or (0, 0)
    try:
        res = log_practice(sid, b - a, block.get("date"), note="from a time block", block=block.get("id"))
    except ValueError as e:
        return f"Practice not logged: {e}"
    return "Logged " + _session_line(res)


# ------------------------------------------------------------------ other modules

def nudges(max_items: int = 1) -> List[str]:
    out = []
    for r in skills(include_paused=False):
        if not r.get("weekly_minutes"):
            continue
        st = stats(r)
        idle = st["since"]
        if idle is None:   # never practised: count from the day the skill was added
            try:
                idle = (clock.today() - clock.parse_day(r.get("created"))).days
            except ValueError:
                idle = None
        if idle is not None and idle >= NUDGE_AFTER_DAYS:
            out.append(f"No {r['name']} practice for {kit.plural(idle, 'day')}. Even 15 minutes keeps it alive.")
    return out[:max_items]


def agenda_lines() -> List[str]:
    if clock.today().weekday() < AGENDA_FROM_WEEKDAY:
        return []
    out = []
    for r in skills(include_paused=False):
        need = behind(r)
        if need:
            out.append(f"{r['name']}: {_hm(stats(r)['week'])} of {_hm(r['weekly_minutes'])} this week "
                       f"({_hm(need)} to go, plan_practice can block it)")
    return out[:5]


def week_lines() -> List[str]:
    """Practice of the last seven days per skill, for the weekly review."""
    first = (clock.today() - timedelta(days=6)).isoformat()
    out = []
    for r in skills():
        mins = sum(s["minutes"] for s in sessions_of(r) if s["date"] >= first)
        if mins:
            out.append(f"{r['name']} {_hm(mins)}")
    return out


def timeline_events(first: str, last: str) -> List[Tuple[str, str, str]]:
    out = []
    for r in skills():
        by_day: Dict[str, int] = {}
        for s in sessions_of(r):
            if first <= s["date"] <= last:
                by_day[s["date"]] = by_day.get(s["date"], 0) + int(s["minutes"])
        out += [(d, "practice", f"Practised {r['name']} for {_hm(m)}") for d, m in by_day.items()]
    return out


def next_candidates() -> List[Dict[str, Any]]:
    """Skills behind their weekly goal, for suggest_next_task."""
    return [{"name": r["name"], "id": r["id"], "need": behind(r)} for r in skills(include_paused=False) if behind(r)]


# ------------------------------------------------------------------ formatting

def _session_line(res: Dict[str, Any]) -> str:
    row, s, st = res["skill"], res["session"], res["stats"]
    when = "" if s["date"] == clock.today_str() else f" on {s['date']}"
    line = (f"{_hm(s['minutes'])} of {row['name']}{when}. Total {_hm(st['total'])}, level {st['level']['number']} "
            f"({st['level']['name']})")
    if row.get("weekly_minutes"):
        line += f", this week {_hm(st['week'])} of {_hm(row['weekly_minutes'])}"
    line += "."
    if res["crossed"]:
        line += f"\nMilestone: {', '.join(res['crossed'])}!"
        if res["level_up"]:
            line += f" New level: {st['level']['name']}."
        if res["win"]:
            line += " Added to your wins."
    return line


def format_skill_line(r: Dict[str, Any]) -> str:
    st = stats(r)
    pct = min(100, round(st["hours"] / r["target_hours"] * 100))
    parts = [f"{r['name']}: {_hm(st['total'])} of {r['target_hours']:g} h ({pct}%), level {st['level']['number']} "
             f"{st['level']['name']}"]
    if r.get("weekly_minutes"):
        parts.append(f"week {_hm(st['week'])}/{_hm(r['weekly_minutes'])}")
    if st["streak"] >= 2:
        parts.append(f"{st['streak']}-day streak")
    if st["last"]:
        parts.append(f"last {kit.when_text(-st['since'])}")
    else:
        parts.append("no practice yet")
    if r["status"] != "active":
        parts.append("paused")
    return ", ".join(parts) + f" [id={r.get('id', '?')}]"


def format_all() -> str:
    rows = skills()
    if not rows:
        return "No skills yet. Add one with add_skill, for example 'guitar, 100 hours, 2 hours a week'."
    lines = [f"{kit.plural(len(rows), 'skill')}:"] + [f"- {format_skill_line(r)}" for r in rows]
    behind_rows = [(r, behind(r)) for r in rows]
    late = [f"{r['name']} ({_hm(n)})" for r, n in behind_rows if n]
    if late:
        lines.append("Behind this week's goal: " + ", ".join(late) + ". plan_practice puts it in your calendar.")
    return "\n".join(lines)


def format_detail(r: Dict[str, Any]) -> str:
    st = stats(r)
    lv = st["level"]
    lines = [f"{r['name']}" + (f" - {r['why']}" if r.get("why") else "") + f" [id={r['id']}]"]
    lines.append(f"Practised {_hm(st['total'])} in {kit.plural(st['sessions'], 'session')} of a {r['target_hours']:g} h target "
                 f"({min(100, round(st['hours'] / r['target_hours'] * 100))}%).")
    nxt = f"; {lv['next_at'] - st['hours']:.1f} h to {lv['next_name']}" if lv["next_name"] else ""
    lines.append(f"Level {lv['number']}: {lv['name']}{nxt}.")
    if st["pace"] is not None and st["pace_days"] < 7:
        lines.append("Pace: shown after a week of practice.")
    elif st["pace"] is not None:
        eta = f"; at this pace you reach the target on {st['eta']}" if st["eta"] else (
            "; target reached" if st["hours"] >= r["target_hours"] else "")
        lines.append(f"Pace: {st['pace'] * 7:.0f} min a week over the last {kit.plural(st['pace_days'], 'day')}{eta}.")
    if r.get("weekly_minutes"):
        need = behind(r)
        lines.append(f"This week: {_hm(st['week'])} of {_hm(r['weekly_minutes'])}"
                     + (f", {_hm(need)} still open" if need else ", on track") + ".")
    if st["streak"] >= 2:
        lines.append(f"Streak: {st['streak']} days.")
    if st["quality_trend"] is not None and abs(st["quality_trend"]) >= 0.5:
        lines.append("Sessions have been going " + ("better" if st["quality_trend"] > 0 else "worse") + " lately.")
    # weekly bars, oldest first
    monday = clock.parse_day(week_start())
    weeks = []
    for k in range(7, -1, -1):
        a = (monday - timedelta(days=7 * k)).isoformat()
        b = (monday - timedelta(days=7 * k - 6)).isoformat()
        weeks.append((a, sum(s["minutes"] for s in sessions_of(r) if a <= s["date"] <= b)))
    if any(m for _a, m in weeks):
        top = max(m for _a, m in weeks)
        lines.append("Last 8 weeks:")
        lines += [f"  {a[5:]} {'#' * max(1 if m else 0, round(m / top * 20))} {_hm(m)}" for a, m in weeks]
    planned = planned_blocks(r)
    if planned:
        lines.append("Planned: " + ", ".join(f"{b['date']} {b['start']}-{b['end']}" for b in planned[:4]))
    if r.get("deck"):
        try:
            import flashcards
            due = len(flashcards.due_cards(r["deck"]))
            lines.append(f"Flashcards ({r['deck']} deck): {kit.plural(due, 'card')} due" + (" - review_flashcards" if due else "") + ".")
        except Exception:  # noqa: BLE001
            pass
    recent = sessions_of(r)[-5:]
    if recent:
        lines.append("Recent sessions:")
        for s in reversed(recent):
            q = f", {s['quality']}/5" if _number(s.get("quality")) else ""
            n = f" - {s['note']}" if s.get("note") else ""
            lines.append(f"  {s['date']} {_hm(s['minutes'])}{q}{n} [session={s.get('id')}]")
    return "\n".join(lines)


def format_plan(p: Dict[str, Any], applied: bool) -> str:
    if not p["considered"]:
        return "Every active skill with a weekly goal is on track this week (done plus planned), so nothing to plan."
    lines = ["Practice blocks created:" if applied else "Proposed practice blocks (nothing saved yet):"]
    for x in p["proposals"]:
        lines.append(f"- {clock.parse_day(x['date']).strftime('%a %d %b')} {x['start']}-{x['end']} {x['skill']} ({_hm(x['minutes'])})")
    if not p["proposals"]:
        lines = ["No free gap left this week for practice."]
    for name, mins in p["uncovered"].items():
        lines.append(f"Still {_hm(mins)} short for {name}: no more room this week.")
    if p["proposals"]:
        lines.append("Finishing a practice block (finish_time_block) logs the practice for you."
                     if applied else "Run plan_practice again with apply=true to save these as time blocks.")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "add_skill":
            r = add_skill(inp.get("name"), inp.get("target_hours"), inp.get("weekly_minutes"), inp.get("why"), inp.get("deck"))
            goal = f", {_hm(r['weekly_minutes'])} a week" if r["weekly_minutes"] else ""
            return f"Skill added: {r['name']} ({r['target_hours']:g} h target{goal}) [id={r['id']}]. Log practice with log_practice."
        if name == "get_skills":
            return format_all()
        if name == "get_skill":
            rows = _load()
            r = _resolve(rows, inp.get("skill"))
            if not valid(r):
                raise ValueError(f"'{r.get('name')}' cannot be read; see get_repair_suggestions.")
            return format_detail(r)
        if name == "log_practice":
            win = str(inp.get("log_win", True)).strip().lower() not in ("false", "no", "0")
            res = log_practice(inp.get("skill"), inp.get("minutes"), inp.get("date"), inp.get("quality"), inp.get("note"),
                               win=win)
            return "Practice logged: " + _session_line(res) + f" [session={res['session']['id']}]"
        if name == "delete_practice":
            res = delete_practice(inp.get("skill"), inp.get("session"))
            s = res["session"]
            return f"Removed {_hm(s['minutes'])} of {res['skill']['name']} practice on {s['date']}."
        if name == "update_skill":
            return "Skill updated: " + format_skill_line(update_skill(inp.get("skill"), inp.get("fields")))
        if name == "delete_skill":
            r = delete_skill(inp.get("skill"))
            return f"Deleted skill {r.get('name')} with its practice log."
        if name == "plan_practice":
            apply = inp.get("apply", False)
            if not isinstance(apply, bool):
                raise ValueError("apply must be true or false.")
            p = plan(inp.get("skill"))
            if apply and p["proposals"]:
                apply_plan(p)
            return format_plan(p, apply and bool(p["proposals"]))
    except (ValueError, TypeError) as e:
        verb = {"add_skill": "Skill not added", "get_skills": "Cannot list skills", "get_skill": "Cannot show the skill",
                "log_practice": "Practice not logged", "delete_practice": "Practice not removed",
                "plan_practice": "Cannot plan practice"}.get(name, "Skill not changed")
        return f"{verb}: {e}"
    return f"Unknown skills tool: {name}"
