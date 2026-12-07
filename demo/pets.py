"""
Hermes Life OS - Pet Care
===========================
A care record for each pet: a profile (species, birthday), weight over time,
and care entries: vaccinations, deworming, flea and tick treatment, grooming,
vet visits and notes ("limping a bit on the left paw"). A care entry can repeat
("every 12 months", "every 3 months"); Hermes then knows when the next one is
due and says so in the agenda, the week ahead and a nudge. Pet birthdays show
in the week ahead too.

`prepare_vet_visit` gathers what a vet will ask about: age, the weight trend,
every note and treatment since the last vet visit, what is due, and food or
medicine supplies whose name mentions the pet (see add_supply).

Stored in pets.json as {"id", "name", "species", "birthday", "notes",
"created", "weights", "care"} dicts. A weight is {"id", "date", "kg"}; a care
entry is {"id", "date", "kind", "what", "every_months", "notes"} with `kind` one
of vaccine, treatment, vet, grooming, note. Weights are in kilograms. No
network call is made by this module.
"""

from __future__ import annotations

import math
import re
from datetime import timedelta
from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

MAX_PETS = 20
MAX_NAME = 30
MAX_SPECIES = 30
MAX_WHAT = 80
MAX_NOTES = 300
MAX_ENTRIES = 2000
MAX_KG = 1500
KINDS = ("vaccine", "treatment", "vet", "grooming", "note")
SOON_DAYS = 14
_KIND_ALIASES = {"vaccination": "vaccine", "shot": "vaccine", "jab": "vaccine", "deworming": "treatment",
                 "flea": "treatment", "tick": "treatment", "medicine": "treatment", "visit": "vet", "vet visit": "vet",
                 "checkup": "vet", "check-up": "vet", "groom": "grooming", "bath": "grooming"}


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_pets(), lambda r: _storage().save_pets(r))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def valid(row: Dict[str, Any]) -> bool:
    if not isinstance(row.get("name"), str) or not row["name"].strip():
        return False
    if row.get("birthday") not in (None, ""):
        try:
            clock.parse_day(row["birthday"])
        except ValueError:
            return False
    return all(row.get(k) is None or isinstance(row.get(k), list) for k in ("weights", "care"))


def _dated(items: Any) -> List[Dict[str, Any]]:
    out = []
    for e in items if isinstance(items, list) else []:
        if isinstance(e, dict):
            try:
                clock.parse_day(e.get("date"))
            except ValueError:
                continue
            out.append(e)
    return sorted(out, key=lambda e: (e["date"], str(e.get("id"))))


def weights(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [w for w in _dated(row.get("weights")) if _number(w.get("kg")) and w["kg"] > 0]


def care(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [c for c in _dated(row.get("care")) if c.get("kind") in KINDS and isinstance(c.get("what"), str)]


def _resolve(rows: List[Any], ref: Any) -> Dict[str, Any]:
    pool = kit.only_dicts(rows)
    if ref in (None, "") and len([r for r in pool if valid(r)]) == 1:
        return next(r for r in pool if valid(r))
    return kit.resolve(pool, ref, "pet", "name", "get_pets")


def age_text(birthday: Optional[str]) -> Optional[str]:
    if not birthday:
        return None
    born, today = clock.parse_day(birthday), clock.today()
    months = (today.year - born.year) * 12 + today.month - born.month - (1 if today.day < born.day else 0)
    if months < 0:
        return None
    if months < 24:
        return kit.plural(months, "month") + " old"
    return kit.plural(months // 12, "year") + " old"


def weight_trend(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The latest weight and the change against the reading closest to three months before it."""
    ws = weights(row)
    if not ws:
        return None
    last = ws[-1]
    target = clock.parse_day(last["date"]) - timedelta(days=90)
    older = [w for w in ws[:-1]]
    if not older:
        return {"kg": last["kg"], "date": last["date"], "change": None}
    base = min(older, key=lambda w: abs((clock.parse_day(w["date"]) - target).days))
    change = (last["kg"] - base["kg"]) / base["kg"] * 100
    return {"kg": last["kg"], "date": last["date"], "change": change, "since": base["date"], "from": base["kg"]}


def due(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The latest entry of each repeating care item with its next date and state."""
    latest: Dict[str, Dict[str, Any]] = {}
    for c in care(row):
        if _number(c.get("every_months")) and c["every_months"] > 0:
            latest[c["what"].lower()] = c
        elif c["what"].lower() in latest:
            prev = latest[c["what"].lower()]   # a repeat logged without its schedule keeps the schedule and the name
            latest[c["what"].lower()] = {**c, "every_months": prev["every_months"], "what": prev["what"]}
    out = []
    today = clock.today()
    for c in latest.values():
        nxt = clock.add_months(clock.parse_day(c["date"]), int(c["every_months"]))
        days = (nxt - today).days
        state = "overdue" if days < 0 else ("soon" if days <= SOON_DAYS else "later")
        out.append({"what": c["what"], "kind": c["kind"], "last": c["date"], "next": nxt.isoformat(), "days": days,
                    "state": state})
    return sorted(out, key=lambda x: x["next"])


def supplies_for(row: Dict[str, Any]) -> List[str]:
    try:
        import supplies
        out = []
        pattern = re.compile(r"\b" + re.escape(row["name"].lower()) + r"\b")   # whole word: "Max" is not "Maxi"
        for s in supplies._rows(supplies._load()):
            if pattern.search(str(s.get("name", "")).lower()):
                st = supplies.status(s)
                if st:
                    left = f"{st['left']:g} {s.get('unit') or ''}".strip()
                    out.append(f"{s['name']}: {left} left" + (f", runs out {st['runs_out']}" if st.get("runs_out") else ""))
        return out
    except Exception:  # noqa: BLE001 - supplies are a bonus
        return []


# ------------------------------------------------------------------ operations

def add_pet(name: Any, species: Any = None, birthday: Any = None, notes: Any = None) -> Dict[str, Any]:
    clean = kit.clean_text(name, "name", MAX_NAME)
    kind = kit.clean_text(species, "species", MAX_SPECIES, required=False).lower()
    born = None
    if birthday not in (None, ""):
        born = clock.parse_day(str(birthday)).isoformat() if isinstance(birthday, str) else None
        if born is None:
            raise ValueError("birthday must be a date (YYYY-MM-DD).")
        if born > clock.today_str():
            raise ValueError("the birthday cannot be in the future.")
    rows = _load()
    if len(rows) >= MAX_PETS:
        raise ValueError(f"you already have {MAX_PETS} pets.")
    if any(str(r.get("name", "")).lower() == clean.lower() for r in kit.only_dicts(rows)):
        raise ValueError(f"there is already a pet called '{clean}'.")
    row = {"id": kit.new_id(), "name": clean, "species": kind, "birthday": born,
           "notes": kit.clean_text(notes, "notes", MAX_NOTES, required=False), "created": clock.today_str(),
           "weights": [], "care": []}
    rows.append(row)
    _storage().save_pets(rows)
    return row


def _entries_count(row: Dict[str, Any]) -> int:
    return len(weights(row)) + len(care(row))


def log_weight(ref: Any, kg: Any, date: Any = None) -> Dict[str, Any]:
    if isinstance(kg, str):
        try:
            kg = float(kg.strip().replace(",", "."))
        except ValueError:
            raise ValueError("weight must be a number of kilograms.") from None
    if not _number(kg) or not 0 < kg <= MAX_KG:
        raise ValueError(f"weight must be a number of kilograms above 0 and up to {MAX_KG}.")
    day = clock.resolve_entry_date(date)
    rows = _load()
    row = _resolve(rows, ref)
    if not valid(row):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    if _entries_count(row) >= MAX_ENTRIES:
        raise ValueError(f"{row['name']} already has {MAX_ENTRIES} entries.")
    before = weight_trend(row)
    same = next((w for w in row.get("weights") or [] if isinstance(w, dict) and w.get("date") == day), None)
    if same is not None:
        same["kg"] = round(float(kg), 3)
        item = same
    else:
        item = {"id": kit.new_id(), "date": day, "kg": round(float(kg), 3)}
        row["weights"] = [w for w in row.get("weights") or [] if isinstance(w, dict)] + [item]
    _storage().save_pets(rows)
    return {"pet": row, "weight": item, "before": before}


def _kind(value: Any) -> str:
    key = str(value or "").strip().lower()
    key = _KIND_ALIASES.get(key, key)
    if key not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}.")
    return key


def log_care(ref: Any, what: Any, kind: Any = None, date: Any = None, every_months: Any = None,
             notes: Any = None) -> Dict[str, Any]:
    text = kit.clean_text(what, "what", MAX_WHAT)
    k = _kind(kind if kind not in (None, "") else ("note" if every_months in (None, "") else "treatment"))
    months = None
    if every_months not in (None, ""):
        if isinstance(every_months, str) and every_months.strip().isdigit():
            every_months = int(every_months.strip())
        if not _number(every_months) or every_months != int(every_months) or not 1 <= every_months <= 60:
            raise ValueError("every_months must be a whole number from 1 to 60.")
        months = int(every_months)
    day = clock.resolve_entry_date(date)
    rows = _load()
    row = _resolve(rows, ref)
    if not valid(row):
        raise ValueError(f"'{row.get('name')}' cannot be read; see get_repair_suggestions.")
    if _entries_count(row) >= MAX_ENTRIES:
        raise ValueError(f"{row['name']} already has {MAX_ENTRIES} entries.")
    item = {"id": kit.new_id(), "date": day, "kind": k, "what": text, "every_months": months,
            "notes": kit.clean_text(notes, "notes", MAX_NOTES, required=False)}
    row["care"] = [c for c in row.get("care") or [] if isinstance(c, dict)] + [item]
    _storage().save_pets(rows)
    return {"pet": row, "entry": item}


def delete_entry(ref: Any, entry: Any = None) -> Dict[str, Any]:
    rows = _load()
    row = _resolve(rows, ref)
    every = [("weights", e) for e in row.get("weights") or [] if isinstance(e, dict)] + \
            [("care", e) for e in row.get("care") or [] if isinstance(e, dict)]
    if not every:
        raise ValueError(f"{row.get('name')} has no entries.")
    if entry in (None, "", "last"):
        key, gone = max(every, key=lambda x: str(x[1].get("date")))   # the latest by date
    else:
        k = str(entry).strip().lower()
        hit = [x for x in every if str(x[1].get("id", "")).lower() == k]
        if not hit:
            raise ValueError(f"no entry '{str(entry).strip()}' for {row.get('name')}. get_pets shows the ids.")
        key, gone = hit[0]
    row[key] = [e for e in row.get(key) or [] if e is not gone]
    _storage().save_pets(rows)
    return {"pet": row, "entry": gone, "kind": key}


def delete_pet(ref: Any) -> Dict[str, Any]:
    rows = _load()
    row = kit.resolve(rows, ref, "pet", "name", "get_pets")
    _storage().save_pets([r for r in rows if r is not row])
    return row


def pets() -> List[Dict[str, Any]]:
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)), key=lambda r: r["name"].lower())


# ------------------------------------------------------------------ other modules

def nudges(max_items: int = 1) -> List[str]:
    out = []
    for r in pets():
        for d in due(r):
            if d["state"] == "overdue":
                out.append(f"{r['name']}: {d['what']} was due {d['next']}.")
            elif d["state"] == "soon":
                out.append(f"{r['name']}: {d['what']} is due {kit.when_text(d['days'])} ({d['next']}).")
    return out[:max_items]


def agenda_lines() -> List[str]:
    return [f"{r['name']}: {d['what']} {'overdue since' if d['state'] == 'overdue' else 'due'} {d['next']}"
            for r in pets() for d in due(r) if d["state"] != "later"][:5]


def week_items(days: int) -> List[tuple]:
    today = clock.today()
    last = (today + timedelta(days=days)).isoformat()
    out = [(max(d["next"], today.isoformat()), f"{r['name']}: {d['what']} due") for r in pets() for d in due(r)
           if d["next"] <= last]
    for r in pets():
        if r.get("birthday"):
            born = clock.parse_day(r["birthday"])
            for year in (today.year, today.year + 1):
                try:
                    bday = born.replace(year=year)
                except ValueError:   # 29 February
                    bday = born.replace(year=year, day=28)
                if today <= bday <= today + timedelta(days=days):
                    out.append((bday.isoformat(), f"{r['name']}'s birthday ({year - born.year})"))
    return out


# ------------------------------------------------------------------ formatting

def _care_line(c: Dict[str, Any]) -> str:
    rep = f", every {kit.plural(c['every_months'], 'month')}" if c.get("every_months") else ""
    note = f" - {c['notes']}" if c.get("notes") else ""
    return f"{c['date']} {c['kind']}: {c['what']}{rep}{note} [entry={c.get('id')}]"


def format_pet(r: Dict[str, Any]) -> str:
    head = f"{r['name']}" + (f" ({r['species']})" if r.get("species") else "")
    age = age_text(r.get("birthday"))
    if age:
        head += f", {age}"
    lines = [head + f" [id={r['id']}]"]
    if r.get("notes"):
        lines.append(f"Notes: {r['notes']}")
    t = weight_trend(r)
    if t:
        ch = f" ({t['change']:+.1f}% since {t['since']})" if t.get("change") is not None else ""
        lines.append(f"Weight: {t['kg']:g} kg on {t['date']}{ch}.")
    for d in due(r):
        word = {"overdue": "overdue since", "soon": "due", "later": "next"}[d["state"]]
        lines.append(f"- {d['what']}: {word} {d['next']} (last {d['last']})")
    for s in supplies_for(r):
        lines.append(f"Supply: {s}")
    recent = care(r)[-3:]
    if recent:
        lines.append("Recent care:")
        lines += [f"  {_care_line(c)}" for c in reversed(recent)]
    return "\n".join(lines)


def prepare(ref: Any) -> str:
    rows = _load()
    r = _resolve(rows, ref)
    if not valid(r):
        raise ValueError(f"'{r.get('name')}' cannot be read; see get_repair_suggestions.")
    entries = care(r)
    last_vet = next((c for c in reversed(entries) if c["kind"] == "vet"), None)
    since = last_vet["date"] if last_vet else (clock.today() - timedelta(days=365)).isoformat()
    lines = [f"For the vet: {r['name']}" + (f" ({r['species']})" if r.get("species") else "")
             + (f", {age_text(r.get('birthday'))}" if age_text(r.get("birthday")) else "")]
    lines.append(f"Last vet visit: {last_vet['date']} ({last_vet['what']})." if last_vet else
                 "No vet visit logged; showing the last 12 months.")
    ws = [w for w in weights(r) if w["date"] >= since]
    t = weight_trend(r)
    if ws:
        lines.append("Weight: " + ", ".join(f"{w['kg']:g} kg ({w['date']})" for w in ws[-5:]))
    elif t:
        lines.append(f"Weight: {t['kg']:g} kg on {t['date']} (no weighing since the last visit).")
    if t and t.get("change") is not None and abs(t["change"]) >= 5:
        lines.append(f"Worth mentioning: weight {'up' if t['change'] > 0 else 'down'} {abs(t['change']):.0f}% "
                     f"since {t['since']}.")
    notes = [c for c in entries if c["date"] > since and c["kind"] == "note"]
    if notes:
        lines.append("Things you noticed:")
        lines += [f"- {c['date']}: {c['what']}" + (f" ({c['notes']})" if c.get("notes") else "") for c in notes]
    done = [c for c in entries if c["date"] > since and c["kind"] in ("vaccine", "treatment", "grooming")]
    if done:
        lines.append("Care since then: " + "; ".join(f"{c['what']} ({c['date']})" for c in done))
    todo = [d for d in due(r) if d["state"] != "later" or d["days"] <= 60]
    if todo:
        lines.append("Due around now: " + "; ".join(f"{d['what']} ({d['next']})" for d in todo))
    for s in supplies_for(r):
        lines.append(f"Supply: {s}")
    lines.append(f"Afterwards: log_pet_care(pet={r['name']!r}, kind='vet', what='...', notes='what the vet said').")
    return "\n".join(lines)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "add_pet":
            r = add_pet(inp.get("name"), inp.get("species"), inp.get("birthday"), inp.get("notes"))
            return f"Pet added: {r['name']}" + (f" ({r['species']})" if r["species"] else "") + f" [id={r['id']}]."
        if name == "log_pet_weight":
            res = log_weight(inp.get("pet"), inp.get("kg"), inp.get("date"))
            r, w, b = res["pet"], res["weight"], res["before"]
            out = f"{r['name']} weighs {w['kg']:g} kg on {w['date']}."
            if b and b["date"] != w["date"]:
                out += f" Last time {b['kg']:g} kg ({b['date']})."
            return out
        if name == "log_pet_care":
            res = log_care(inp.get("pet"), inp.get("what"), inp.get("kind"), inp.get("date"), inp.get("every_months"),
                           inp.get("notes"))
            r, e = res["pet"], res["entry"]
            out = f"Logged for {r['name']}: {_care_line(e)}."
            nxt = next((d for d in due(r) if d["what"].lower() == e["what"].lower()), None)
            if nxt:
                out += f" Next one: {nxt['next']}."
            return out
        if name == "get_pets":
            rows = pets()
            if not rows:
                return "No pets yet. Add one with add_pet."
            if inp.get("pet") in (None, ""):
                return "\n\n".join(format_pet(r) for r in rows)
            r = _resolve(_load(), inp.get("pet"))
            if not valid(r):
                raise ValueError(f"'{r.get('name')}' cannot be read; see get_repair_suggestions.")
            return format_pet(r)
        if name == "prepare_vet_visit":
            return prepare(inp.get("pet"))
        if name == "delete_pet_entry":
            res = delete_entry(inp.get("pet"), inp.get("entry"))
            e = res["entry"]
            what = f"{e.get('kg')} kg" if res["kind"] == "weights" else str(e.get("what"))
            return f"Removed {what} of {e.get('date')} from {res['pet']['name']}."
        if name == "delete_pet":
            return f"Deleted {delete_pet(inp.get('pet')).get('name')} with the care record."
    except (ValueError, TypeError) as e:
        verb = {"add_pet": "Pet not added", "log_pet_weight": "Weight not logged", "log_pet_care": "Care not logged",
                "get_pets": "Cannot show pets", "prepare_vet_visit": "Cannot prepare",
                "delete_pet_entry": "Entry not removed"}.get(name, "Pet not deleted")
        return f"{verb}: {e}"
    return f"Unknown pet tool: {name}"
