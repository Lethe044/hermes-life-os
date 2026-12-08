"""
Hermes Life OS - Strength Training
====================================
Strength training logged set by set, which log_workout (type and minutes only)
cannot do. Each exercise session keeps its sets (kilograms and reps), so Hermes
can show the progress per exercise, personal records (heaviest weight, best
estimated one-rep max, most reps at a weight) and the training volume (the sum
of kg x reps). The estimated one-rep max (e1RM) uses the Epley formula:
kg x (1 + reps / 30), and a single rep counts as itself.

Sets can be given as a list of {"kg", "reps"} dicts or as text: "3x5 @ 80"
(sets x reps @ kg), "80x5, 82.5x5, 85x3" (kg x reps per set), "5x5x100" (sets x
reps x kg) or "8 @ 60" (one set of reps @ kg); pieces can be mixed with commas
and "bw" means bodyweight (0 kg). Exercise names keep the first spelling used
(case-insensitive), and a few short forms are understood ("bench", "squats",
"dl", "ohp").

An exercise trained regularly but not for a while gives a nudge, and new
personal records show on the timeline.

Stored in lifts.json as {"id", "date", "exercise", "sets", "note"} dicts, one
per exercise session; a set is {"kg", "reps"}. No network call is made by this
module.
"""

from __future__ import annotations

import math
import re
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

import clock
import plannerkit as kit

MAX_SESSIONS = 20000
MAX_EXERCISE = 40
MAX_NOTE = 200
MAX_SETS = 30
MAX_KG = 1000
MAX_REPS = 100
MAX_DAYS = 3650
PROGRESS_DAYS = 180
VOLUME_DAYS = 28
STALE_DAYS = 14
RECENT_DAYS = 90
NUDGE_WINDOW = 60
NUDGE_SESSIONS = 3
NUDGE_IDLE = 10
SHOW_SESSIONS = 30
CHART_WIDTH = 20

ALIASES = {
    "bench": "bench press", "bp": "bench press", "bench presses": "bench press", "benchpress": "bench press",
    "squats": "squat", "back squats": "squat",
    "dl": "deadlift", "deadlifts": "deadlift", "dead lift": "deadlift", "dead lifts": "deadlift",
    "ohp": "overhead press", "military press": "overhead press", "shoulder press": "overhead press",
    "rdl": "romanian deadlift", "rdls": "romanian deadlift",
    "pullups": "pull-up", "pull ups": "pull-up", "pull-ups": "pull-up", "pullup": "pull-up", "pull up": "pull-up",
    "chinups": "chin-up", "chin ups": "chin-up", "chin-ups": "chin-up", "chinup": "chin-up", "chin up": "chin-up",
    "dips": "dip", "rows": "row",
}

_NUM = r"(\d+(?:\.\d+)?|bw|bodyweight)"
_X = r"\s*[x×*]\s*"
_FORMS = [   # (pattern, order of (sets, reps, kg) groups)
    (re.compile(r"^(\d+)" + _X + r"(\d+)\s*@\s*" + _NUM + r"\s*(?:kg)?$"), ("sets", "reps", "kg")),
    (re.compile(r"^(\d+)" + _X + r"(\d+)" + _X + _NUM + r"\s*(?:kg)?$"), ("sets", "reps", "kg")),
    (re.compile(r"^(\d+)\s*@\s*" + _NUM + r"\s*(?:kg)?$"), ("reps", "kg")),
    (re.compile(r"^" + _NUM + r"\s*(?:kg)?" + _X + r"(\d+)$"), ("kg", "reps")),
]
_SETS_HELP = "write them like 3x5 @ 80, 80x5, 82.5x5, 85x3 or 5x5x100 (sets x reps x kg)"


def _storage():
    import storage
    return storage


def _load() -> List[Any]:
    return kit.load_rows(lambda: _storage().load_lifts(), lambda r: _storage().save_lifts(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _set_ok(s: Any) -> bool:
    return (isinstance(s, dict) and _number(s.get("kg")) and 0 <= s["kg"] <= MAX_KG and _number(s.get("reps"))
            and s["reps"] == int(s["reps"]) and 1 <= s["reps"] <= MAX_REPS)


def valid(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    if not isinstance(row.get("exercise"), str) or not row["exercise"].strip():
        return False
    try:
        clock.parse_day(row.get("date"))
    except ValueError:
        return False
    sets = row.get("sets")
    return isinstance(sets, list) and bool(sets) and all(_set_ok(s) for s in sets)


def repair_hint(row: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    if valid(row):
        return None
    if not isinstance(row.get("exercise"), str) or not row["exercise"].strip():
        problem = "no exercise name"
    elif not _day_ok(row.get("date")):
        problem = "a date that cannot be read"
    else:
        problem = "no usable sets (kg 0-1000, reps 1-100)"
    return problem, f"delete_lift(lift={row.get('id')!r}) and log it again with log_lift"


def _day_ok(value: Any) -> bool:
    try:
        clock.parse_day(value)
        return True
    except ValueError:
        return False


def sessions() -> List[Dict[str, Any]]:
    """Every usable session, oldest first (same-day sessions in the order they were logged)."""
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)), key=lambda r: r["date"])


def _names(rows: List[Dict[str, Any]]) -> Dict[str, str]:
    """lowercase name -> the first spelling stored."""
    out: Dict[str, str] = {}
    for r in kit.only_dicts(rows):
        if isinstance(r.get("exercise"), str) and r["exercise"].strip():
            out.setdefault(r["exercise"].strip().lower(), r["exercise"].strip())
    return out


def _by_exercise(rows: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r["exercise"].strip().lower(), []).append(r)
    return out


def _key(text: str) -> str:
    key = " ".join(text.lower().split())
    return ALIASES.get(key, key)


def _match(key: str, names: Dict[str, str]) -> Optional[str]:
    for k in (key, key + "s", key[:-1] if key.endswith("s") else None):
        if k and k in names:
            return names[k]
    return None


def canonical(text: str, names: Dict[str, str]) -> str:
    """The name to store: an existing spelling when one matches, else the alias or the text as given."""
    key = _key(text)
    hit = _match(key, names)
    if hit:
        return hit
    return key if key != " ".join(text.lower().split()) else text


def _find_exercise(ref: Any, names: Dict[str, str]) -> str:
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError("say which exercise, for example squat.")
    if not names:
        raise ValueError("no lifts logged yet. Log one with log_lift.")
    hit = _match(_key(ref), names)
    if hit:
        return hit
    low = " ".join(ref.lower().split())
    hits = [n for k, n in sorted(names.items()) if low in k]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise ValueError(f"no exercise matches '{ref.strip()}'. Use get_personal_records to see them.")
    raise ValueError(f"'{ref.strip()}' matches {len(hits)} exercises ({'; '.join(hits[:5])}). Use the full name.")


# ------------------------------------------------------------------ numbers

def e1rm(kg: float, reps: int) -> float:
    return float(kg) if reps == 1 else kg * (1 + reps / 30)


def stats(row: Dict[str, Any]) -> Dict[str, Any]:
    sets = row["sets"]
    top = max(sets, key=lambda s: (s["kg"], s["reps"]))
    best = max(sets, key=lambda s: (e1rm(s["kg"], int(s["reps"])), s["kg"]))
    return {"volume": sum(s["kg"] * s["reps"] for s in sets), "top": top, "best": best,
            "e1rm": round(e1rm(best["kg"], int(best["reps"])), 2)}


def _records(prev: List[Dict[str, Any]], row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The personal records `row` sets against the sessions in `prev` (none for a first session)."""
    if not prev:
        return []
    max_kg = max(s["kg"] for r in prev for s in r["sets"])
    best = max(stats(r)["e1rm"] for r in prev)
    reps_at: Dict[float, int] = {}
    for r in prev:
        for s in r["sets"]:
            reps_at[s["kg"]] = max(reps_at.get(s["kg"], 0), int(s["reps"]))
    st = stats(row)
    out = []
    if st["top"]["kg"] > max_kg and st["top"]["kg"] > 0:
        out.append({"kind": "weight", "set": st["top"], "was": max_kg})
    if st["e1rm"] > best and st["e1rm"] > 0:
        out.append({"kind": "e1rm", "set": st["best"], "value": st["e1rm"], "was": best})
    reps = [s for s in row["sets"] if s["kg"] in reps_at and s["reps"] > reps_at[s["kg"]]]
    if reps:
        s = max(reps, key=lambda s: (s["kg"], s["reps"]))
        out.append({"kind": "reps", "set": s, "was": reps_at[s["kg"]]})
    return out


def _history(rows: List[Dict[str, Any]]):
    """(exercise name, session, records) for every session, in date order per exercise."""
    names = _names(rows)
    for key, items in _by_exercise(rows).items():
        for i, r in enumerate(items):
            yield names[key], r, _records(items[:i], r)


def _days_since(day: str) -> int:
    return (clock.today() - clock.parse_day(day)).days


def _n(value: float) -> str:
    v = round(value, 1)
    return f"{int(v):,}" if v == int(v) else f"{v:,.1f}"


def _kg(kg: float) -> str:
    return "bodyweight" if kg == 0 else f"{kg:g} kg"


def _set_text(s: Dict[str, Any]) -> str:
    return f"{_kg(s['kg'])} x {int(s['reps'])}"


def sets_text(sets: List[Dict[str, Any]]) -> str:
    """"3x5 @ 80 kg, 1x3 @ 85 kg": runs of identical sets grouped."""
    parts: List[List[Any]] = []
    for s in sets:
        if parts and parts[-1][1] == s["kg"] and parts[-1][2] == s["reps"]:
            parts[-1][0] += 1
        else:
            parts.append([1, s["kg"], s["reps"]])
    return ", ".join(f"{n}x{int(reps)} @ {_kg(kg)}" for n, kg, reps in parts)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _record_set_text(recs: List[Dict[str, Any]]) -> str:
    rec = next((r for r in recs if r["kind"] == "e1rm"), None) or next(r for r in recs)
    s = rec["set"]
    if s["kg"] == 0:
        return _set_text(s)
    return f"{_set_text(s)} (e1RM {e1rm(s['kg'], int(s['reps'])):.1f})"


# ------------------------------------------------------------------ input

def _to_number(value: Any, what: str) -> float:
    if isinstance(value, str):
        text = value.strip().lower()
        if text.endswith("kg"):
            text = text[:-2].strip()
        if text in ("bw", "bodyweight"):
            return 0.0
        try:
            value = float(text)
        except ValueError:
            raise ValueError(f"{what} must be a number.") from None
    if not _number(value):
        raise ValueError(f"{what} must be a number.")
    return float(value)


def _make_set(kg: Any, reps: Any) -> Dict[str, Any]:
    k = _to_number(kg, "kg")
    if not 0 <= k <= MAX_KG:
        raise ValueError(f"kg must be from 0 (bodyweight) to {MAX_KG}.")
    r = _to_number(reps, "reps")
    if r != int(r) or not 1 <= r <= MAX_REPS:
        raise ValueError(f"reps must be a whole number from 1 to {MAX_REPS}.")
    return {"kg": round(k, 2), "reps": int(r)}


def _parse_piece(piece: str) -> List[Dict[str, Any]]:
    text = piece.strip().lower()
    for pattern, order in _FORMS:
        m = pattern.match(text)
        if m:
            got = dict(zip(order, m.groups()))
            n = int(got.get("sets", 1))
            if not 1 <= n <= MAX_SETS:
                raise ValueError(f"a session has 1 to {MAX_SETS} sets.")
            return [_make_set(got["kg"], got["reps"])] * n
    raise ValueError(f"cannot read the sets '{piece.strip()}': {_SETS_HELP}.")


def parse_sets(value: Any) -> List[Dict[str, Any]]:
    """The sets as [{"kg", "reps"}], from a list of dicts or the text forms. Raises ValueError."""
    if isinstance(value, dict):
        value = [value]
    if isinstance(value, str):
        pieces = [p for p in re.split(r"[,;]", value) if p.strip()]
        if not pieces:
            raise ValueError(f"give the sets: {_SETS_HELP}.")
        out: List[Dict[str, Any]] = []
        for p in pieces:
            out += _parse_piece(p)
            if len(out) > MAX_SETS:
                break
    elif isinstance(value, list):
        if not value:
            raise ValueError(f"give the sets: {_SETS_HELP}.")
        out = []
        for s in value:
            if not isinstance(s, dict) or "kg" not in s or "reps" not in s:
                raise ValueError('each set must be {"kg": ..., "reps": ...}.')
            out.append(_make_set(s["kg"], s["reps"]))
    else:
        raise ValueError(f"give the sets: {_SETS_HELP}.")
    if not 1 <= len(out) <= MAX_SETS:
        raise ValueError(f"a session has 1 to {MAX_SETS} sets.")
    return [dict(s) for s in out]


def _days(value: Any, default: int) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not _number(value) or value != int(value) or not 1 <= value <= MAX_DAYS:
        raise ValueError(f"days must be a whole number from 1 to {MAX_DAYS}.")
    return int(value)


# ------------------------------------------------------------------ operations

def log_lift(exercise: Any, sets: Any, date: Any = None, note: Any = None) -> Dict[str, Any]:
    name = kit.clean_text(exercise, "exercise", MAX_EXERCISE)
    parsed = parse_sets(sets)
    day = clock.resolve_entry_date(date)
    text = kit.clean_text(note, "note", MAX_NOTE, required=False)
    rows = _load()
    if len(rows) >= MAX_SESSIONS:
        raise ValueError(f"you already have {MAX_SESSIONS} lift sessions.")
    name = canonical(name, _names([r for r in kit.only_dicts(rows) if valid(r)]))
    row = {"id": kit.new_id(), "date": day, "exercise": name, "sets": parsed, "note": text}
    same = [r for r in kit.only_dicts(rows) if valid(r) and r["exercise"].strip().lower() == name.lower()]
    prev = [r for r in same if r["date"] <= day]
    records = _records(sorted(prev, key=lambda r: r["date"]), row)
    rows.append(row)
    _storage().save_lifts(rows)
    return {"row": row, "records": records, "first": not same, "prev": prev}


def delete_lift(ref: Any = None) -> Dict[str, Any]:
    rows = _load()
    pool = kit.only_dicts(rows)
    if ref is None or (isinstance(ref, str) and ref.strip().lower() in ("", "last", "latest")):
        good = sorted((r for r in pool if valid(r)), key=lambda r: r["date"])
        if not good:
            raise ValueError("no lifts logged yet.")
        gone = good[-1]
    else:
        if not isinstance(ref, str):
            raise ValueError("give the session's id (get_lift_progress shows them) or nothing for the latest.")
        key = ref.strip().lower()
        gone = next((r for r in pool if str(r.get("id", "")).lower() == key), None)
        if gone is None:
            good = [r for r in pool if valid(r)]
            name = _match(_key(ref), _names(good))
            mine = sorted((r for r in good if name and r["exercise"].strip().lower() == name.lower()),
                          key=lambda r: r["date"])
            if not mine:
                raise ValueError(f"no lift session '{ref.strip()}'. get_lift_progress shows the ids.")
            gone = mine[-1]
    _storage().save_lifts([r for r in rows if r is not gone])
    return gone


def progress(exercise: Any, days: Any = None) -> str:
    n_days = _days(days, PROGRESS_DAYS)
    good = sessions()
    name = _find_exercise(exercise, _names(good))
    mine = [r for r in good if r["exercise"].strip().lower() == name.lower()]
    first = (clock.today() - timedelta(days=n_days - 1)).isoformat()
    window = [r for r in mine if r["date"] >= first]
    last = mine[-1]["date"]
    since = f"Last session {kit.when_text(-_days_since(last))} ({last})."
    if not window:
        return f"No {name} sessions in the last {kit.plural(n_days, 'day')}. {since}"
    lines = [f"{_cap(name)}, last {kit.plural(n_days, 'day')}: {kit.plural(len(window), 'session')}."]
    shown = window[-SHOW_SESSIONS:]
    if len(shown) < len(window):
        lines.append(f"(showing the last {SHOW_SESSIONS})")
    for r in shown:
        st = stats(r)
        lines.append(f"{r['date']} top {_set_text(st['top'])}, e1RM {st['e1rm']:.1f}, volume {_n(st['volume'])} kg "
                     f"[id={r['id']}]")
    a, b = stats(window[0])["e1rm"], stats(window[-1])["e1rm"]
    if len(window) == 1:
        lines.append("One session in this window, so no change yet.")
    elif a > 0:
        lines.append(f"e1RM {a:.1f} -> {b:.1f} ({(b - a) / a * 100:+.1f}%) from {window[0]['date']} to "
                     f"{window[-1]['date']}.")
    top = max(stats(r)["e1rm"] for r in shown)
    if top > 0:
        lines.append("e1RM per session:")
        for r in shown:
            e = stats(r)["e1rm"]
            bar = max(1, round(e / top * CHART_WIDTH)) if e > 0 else 0
            lines.append(f"{r['date']} {'#' * bar:<{CHART_WIDTH}} {e:.1f}")
    lines.append(since)
    return "\n".join(lines)


def personal_records(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Heaviest weight (first time), most reps at it, best e1RM (first time) of the sessions of one exercise."""
    heavy = max(s["kg"] for r in rows for s in r["sets"])
    first_heavy = next((r, s) for r in rows for s in r["sets"] if s["kg"] == heavy)
    most = max(int(s["reps"]) for r in rows for s in r["sets"] if s["kg"] == heavy)
    most_day = next(r["date"] for r in rows for s in r["sets"] if s["kg"] == heavy and s["reps"] == most)
    best = max(stats(r)["e1rm"] for r in rows)
    best_row = next(r for r in rows if stats(r)["e1rm"] == best)
    return {"heavy": first_heavy[1], "heavy_date": first_heavy[0]["date"], "most": most, "most_date": most_day,
            "e1rm": best, "e1rm_date": best_row["date"], "sessions": len(rows)}


def format_records(name: str, rows: List[Dict[str, Any]]) -> str:
    pr = personal_records(rows)
    parts = []
    if pr["heavy"]["kg"] > 0:
        parts.append(f"heaviest {_set_text(pr['heavy'])} ({pr['heavy_date']})")
        parts.append(f"best e1RM {pr['e1rm']:.1f} ({pr['e1rm_date']})")
    parts.append(f"most reps at {_kg(pr['heavy']['kg'])}: {pr['most']} ({pr['most_date']})")
    return f"{_cap(name)}: {', '.join(parts)}; {kit.plural(pr['sessions'], 'session')}."


def records_text(exercise: Any = None) -> str:
    good = sessions()
    names = _names(good)
    groups = _by_exercise(good)
    if exercise is not None and exercise != "":
        name = _find_exercise(exercise, names)
        return format_records(name, groups[name.lower()])
    if not good:
        return "No lifts logged yet. Log one with log_lift."
    keys = sorted(groups, key=lambda k: names[k].lower())
    return "\n".join([f"Personal records ({kit.plural(len(keys), 'exercise')}):"]
                     + [format_records(names[k], groups[k]) for k in keys])


def _stale(good: List[Dict[str, Any]]) -> List[Tuple[str, str, int]]:
    names = _names(good)
    recent = (clock.today() - timedelta(days=RECENT_DAYS)).isoformat()
    out = []
    for key, items in _by_exercise(good).items():
        last = items[-1]["date"]
        if last >= recent and _days_since(last) >= STALE_DAYS:
            out.append((names[key], last, _days_since(last)))
    return sorted(out, key=lambda x: (-x[2], x[0].lower()))


def volume_text(days: Any = None) -> str:
    n_days = _days(days, VOLUME_DAYS)
    good = sessions()
    first = (clock.today() - timedelta(days=n_days - 1)).isoformat()
    window = [r for r in good if r["date"] >= first]
    names = _names(good)
    lines = []
    if not window:
        lines.append(f"No lifts in the last {kit.plural(n_days, 'day')}." if good
                     else "No lifts logged yet. Log one with log_lift.")
    else:
        total = sum(stats(r)["volume"] for r in window)
        per_week = len(window) / (n_days / 7)
        lines.append(f"Lifting, last {kit.plural(n_days, 'day')}: {kit.plural(len(window), 'session')}, "
                     f"volume {_n(total)} kg, {per_week:.1f} sessions a week.")
        rows = [(names[k], len(v), sum(stats(r)["volume"] for r in v)) for k, v in _by_exercise(window).items()]
        for name, count, vol in sorted(rows, key=lambda x: (-x[2], x[0].lower())):
            lines.append(f"- {_cap(name)}: {kit.plural(count, 'session')}, volume {_n(vol)} kg")
    stale = _stale(good)
    if stale:
        lines.append(f"Not trained for {STALE_DAYS}+ days: "
                     + "; ".join(f"{_cap(n)} (last {d}, {kit.plural(k, 'day')} ago)" for n, d, k in stale) + ".")
    return "\n".join(lines)


# ------------------------------------------------------------------ other modules

def nudges(max_items: int = 1) -> List[str]:
    good = sessions()
    names = _names(good)
    since = (clock.today() - timedelta(days=NUDGE_WINDOW)).isoformat()
    out = []
    for key, items in _by_exercise(good).items():
        count = sum(1 for r in items if r["date"] >= since)
        idle = _days_since(items[-1]["date"])
        if count >= NUDGE_SESSIONS and idle >= NUDGE_IDLE:
            out.append((idle, names[key], count))
    out.sort(key=lambda x: (-x[0], x[1].lower()))
    return [f"No {n} for {kit.plural(i, 'day')}, after {kit.plural(c, 'session')} in the last {NUDGE_WINDOW} days."
            for i, n, c in out][:max_items]


def agenda_lines() -> List[str]:
    return []


def week_items(days: int) -> List[Tuple[str, str]]:
    return []


def calendar_items(lo, hi) -> List[Tuple[str, Any, str, str]]:
    return []


def year_lines(year: int) -> List[str]:
    first, last = f"{year}-01-01", f"{year}-12-31"
    good = [r for r in sessions() if first <= r["date"] <= last]
    if not good:
        return []
    lines = [f"Strength: {kit.plural(len(good), 'lift session')}."]
    names = _names(sessions())
    best = None
    for key, items in _by_exercise(good).items():
        start = stats(items[0])["e1rm"]
        top = max(stats(r)["e1rm"] for r in items[1:]) if len(items) > 1 else 0
        if start > 0 and top > start and (best is None or top - start > best[0]):
            best = (top - start, names[key], start, top)
    if best:
        lines.append(f"Biggest strength gain: {best[1]} e1RM {best[2]:.1f} -> {best[3]:.1f} kg.")
    return lines


def timeline_events(first: str, last: str) -> List[Tuple[str, str, str]]:
    return [(r["date"], "lifts", f"New {name} record: {_record_set_text(recs)}")
            for name, r, recs in _history(sessions()) if recs and first <= r["date"] <= last]


def search_text(row: Dict[str, Any]) -> str:
    return " ".join(str(row.get(k) or "") for k in ("exercise", "note")).strip()


def search_label(row: Dict[str, Any]) -> str:
    if not valid(row):
        return f"Lift session {row.get('date', '?')}: {row.get('exercise', '?')} [id={row.get('id')}]"
    return f"Lift {row['date']}: {row['exercise']} {sets_text(row['sets'])} [id={row.get('id')}]"


# ------------------------------------------------------------------ formatting

def _record_line(rec: Dict[str, Any]) -> str:
    s = rec["set"]
    if rec["kind"] == "weight":
        return f"heaviest weight {s['kg']:g} kg (was {rec['was']:g})"
    if rec["kind"] == "e1rm":
        return f"best e1RM {rec['value']:.1f} (was {rec['was']:.1f})"
    return f"most reps at {_kg(s['kg'])}: {int(s['reps'])} (was {rec['was']})"


def format_logged(res: Dict[str, Any]) -> str:
    r = res["row"]
    st = stats(r)
    lines = [f"Logged {r['exercise']} on {r['date']}: {sets_text(r['sets'])} [id={r['id']}]."]
    if st["e1rm"] > 0:
        lines.append(f"Volume {_n(st['volume'])} kg, best e1RM {st['e1rm']:.1f}.")
    else:
        lines.append(f"Bodyweight, {kit.plural(sum(int(x['reps']) for x in r['sets']), 'rep')} in all.")
    if res["first"]:
        lines.append(f"First {r['exercise']} session: records start here.")
    elif res["records"]:
        lines.append("New personal record: " + ", ".join(_record_line(x) for x in res["records"]) + ".")
    elif res["prev"]:
        best = max(stats(x)["e1rm"] for x in res["prev"])
        lines.append(f"No new record (best e1RM {best:.1f})." if best > 0 else "No new record.")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    if not isinstance(inp, dict):
        inp = {}
    try:
        if name == "log_lift":
            return format_logged(log_lift(inp.get("exercise"), inp.get("sets"), inp.get("date"), inp.get("note")))
        if name == "get_lift_progress":
            return progress(inp.get("exercise"), inp.get("days"))
        if name == "get_personal_records":
            return records_text(inp.get("exercise"))
        if name == "get_training_volume":
            return volume_text(inp.get("days"))
        if name == "delete_lift":
            r = delete_lift(inp.get("lift"))
            if not valid(r):
                return f"Deleted the unreadable lift entry {r.get('id')}."
            return f"Deleted the {r['exercise']} session of {r['date']} ({sets_text(r['sets'])})."
    except (ValueError, TypeError) as e:
        verb = {"log_lift": "Lift not logged", "get_lift_progress": "Cannot show progress",
                "get_personal_records": "Cannot show records", "get_training_volume": "Cannot show volume",
                "delete_lift": "Lift not deleted"}.get(name, "Lift tool failed")
        return f"{verb}: {e}"
    return f"Unknown strength tool: {name}"
