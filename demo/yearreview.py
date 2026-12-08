"""
Hermes Life OS - Year in Review
=================================
The yearly layer above the weekly review. `start_year_review` gathers the facts
of one calendar year from everything Hermes keeps: tasks and priorities done,
projects finished, books and shows finished, trips, wins, practice hours per
skill, focus hours, decisions and experiments, weekly reviews, money not spent
on the buy waiting list, subscriptions cancelled, time capsules and how the
year's intentions went. Then it asks a few questions.

`save_year_review` keeps the answers (highlights, lessons, a word for the year
ahead, a 1-5 rating) and turns up to five intentions into next year's
intentions (intentions.py). Lessons can later be harvested into the playbook.

Stored in yearreviews.json as {"id", "year", "saved", "highlights", "lessons",
"word", "intentions", "rating"} dicts; one review per year, saving again
replaces it. No network call is made by this module.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional

import clock
import plannerkit as kit

MAX_TEXT = 1000
MAX_WORD = 30
MIN_YEAR = 2000
REVIEW_FROM_MONTH = 11    # from November the default year to review is the current one


def _storage():
    import storage
    return storage


def _load() -> List[Dict[str, Any]]:
    return kit.load_rows(lambda: _storage().load_yearreviews(), lambda r: _storage().save_yearreviews(r))


def _rows(loader: str) -> List[Dict[str, Any]]:
    try:
        return kit.only_dicts(getattr(_storage(), loader)())
    except Exception:  # noqa: BLE001 - one unreadable store must not stop the review
        return []


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def default_year() -> int:
    today = clock.today()
    return today.year if today.month >= REVIEW_FROM_MONTH else today.year - 1


def parse_year(value: Any) -> int:
    if value is None or value == "":
        return default_year()
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not _number(value) or value != int(value) or not MIN_YEAR <= value <= clock.today().year:
        raise ValueError(f"year must be a year from {MIN_YEAR} to {clock.today().year}.")
    return int(value)


def _in(day: Any, year: int) -> bool:
    if not isinstance(day, str) or day[:4] != str(year):
        return False
    try:
        clock.parse_day(day)
        return True
    except ValueError:
        return False


def valid(row: Dict[str, Any]) -> bool:
    year = row.get("year")
    if not _number(year) or year != int(year) or not MIN_YEAR <= year <= 9999:
        return False
    if row.get("rating") is not None and (not _number(row["rating"]) or not 1 <= row["rating"] <= 5):
        return False
    return all(row.get(k) is None or isinstance(row.get(k), str) for k in ("highlights", "lessons", "word"))


# ------------------------------------------------------------------ facts

def facts(year: int) -> Dict[str, Any]:
    """Everything the year left behind, as plain numbers and short lists."""
    f: Dict[str, Any] = {"year": year}
    tasks = [r for r in _rows("load_tasks") if r.get("done") and _in(r.get("done_date"), year)]
    f["tasks_done"] = len(tasks)
    months = Counter(r["done_date"][:7] for r in tasks)
    f["busiest_month"] = months.most_common(1)[0] if months else None
    f["priorities_done"] = sum(1 for r in _rows("load_priorities") if r.get("done") and _in(r.get("done_on"), year))
    f["projects_done"] = [str(r.get("name")) for r in _rows("load_projects")
                          if r.get("status") == "done" and _in(r.get("updated"), year)]
    lib = [r for r in _rows("load_library") if r.get("status") == "done" and _in(r.get("finished"), year)]
    f["library_by_kind"] = dict(Counter(str(r.get("kind") or "other") for r in lib))
    f["favourites"] = [str(r.get("title")) for r in sorted(lib, key=lambda r: -(r.get("rating") or 0))
                       if _number(r.get("rating")) and r["rating"] >= 5][:5]
    f["trips"] = [str(r.get("destination") or r.get("name")) for r in _rows("load_trips") if _in(r.get("start"), year)]
    wins = [r for r in _rows("load_wins") if _in(r.get("date"), year) and isinstance(r.get("text"), str)]
    f["wins"] = len(wins)
    f["win_samples"] = [r["text"] for r in sorted(wins, key=lambda r: r["date"])][:3]
    hours: Dict[str, float] = {}
    for s in _rows("load_skills"):
        mins = sum(x["minutes"] for x in (s.get("sessions") if isinstance(s.get("sessions"), list) else [])
                   if isinstance(x, dict) and _number(x.get("minutes")) and x["minutes"] > 0 and _in(x.get("date"), year))
        if mins:
            hours[str(s.get("name"))] = mins / 60
    f["practice_hours"] = dict(sorted(hours.items(), key=lambda kv: -kv[1]))
    f["focus_hours"] = sum(r.get("duration") for r in _rows("load_focus")
                           if _number(r.get("duration")) and r["duration"] > 0 and _in(r.get("date"), year)) / 60
    dec = _rows("load_decisions")
    f["decisions_made"] = sum(1 for r in dec if _in(r.get("created"), year))
    reviewed = [r for r in dec if r.get("status") == "reviewed" and _in(r.get("reviewed_on"), year)]
    f["decisions_reviewed"] = len(reviewed)
    ratings = [r["rating"] for r in reviewed if _number(r.get("rating"))]
    f["decision_rating"] = sum(ratings) / len(ratings) if ratings else None
    exp = [r for r in _rows("load_experiments") if r.get("status") == "done" and _in(r.get("concluded"), year)]
    f["experiments"] = [(str(r.get("name")), str(r["result"].get("verdict") or "?") if isinstance(r.get("result"), dict)
                         else "?", r.get("decision")) for r in exp]
    reviews = [r for r in _rows("load_reviews") if _in(r.get("week"), year)]
    f["weekly_reviews"] = len(reviews)
    rr = [r["rating"] for r in reviews if _number(r.get("rating"))]
    f["weekly_rating"] = sum(rr) / len(rr) if rr else None
    wishes = [r for r in _rows("load_wishes") if _in(r.get("decided"), year)]
    skipped = [r for r in wishes if r.get("status") == "skipped"]
    f["wishes_skipped"] = len(skipped)
    f["not_spent"] = sum(r["price"] for r in skipped if _number(r.get("price")))
    f["wishes_bought"] = sum(1 for r in wishes if r.get("status") == "bought")
    cancelled, saved = [], 0.0
    for r in _rows("load_subscriptions"):
        if _in(r.get("cancelled"), year):
            cancelled.append(str(r.get("name")))
            try:
                import subscriptions
                saved += subscriptions.monthly_equivalent(r.get("amount"), r.get("cycle"))
            except Exception:  # noqa: BLE001
                pass
    f["subs_cancelled"], f["subs_saved_monthly"] = cancelled, saved
    caps = _rows("load_capsules")
    f["capsules_written"] = sum(1 for r in caps if _in(r.get("created"), year))
    f["capsules_next_year"] = sum(1 for r in caps if _in(r.get("open_on"), year + 1))
    for key, module in (("vehicles", "vehicles"), ("meters", "meters"), ("investments", "investments"), ("events", "events"), ("jobsearch", "jobsearch"), ("checklists", "checklists"), ("writing", "writing"), ("timetracking", "timetracking"), ("strength", "strength")):
        try:
            f[key] = __import__(module).year_lines(year)
        except Exception:  # noqa: BLE001
            f[key] = []
    try:
        import lifelist
        f["life_list"] = lifelist.done_in(year)
    except Exception:  # noqa: BLE001
        f["life_list"] = []
    try:
        import intentions
        f["intentions"] = intentions.summary(year)
    except Exception:  # noqa: BLE001
        f["intentions"] = []
    return f


def format_facts(f: Dict[str, Any]) -> str:
    y = f["year"]
    lines = [f"Year in review: {y}", "", "What happened:"]
    add = lines.append
    if f["tasks_done"] or f["priorities_done"]:
        busy = f", busiest {clock.parse_day(f['busiest_month'][0] + '-01').strftime('%B')}" if f["busiest_month"] else ""
        prio = f", {f['priorities_done']} top priorit{'y' if f['priorities_done'] == 1 else 'ies'}" if f["priorities_done"] else ""
        add(f"- {kit.plural(f['tasks_done'], 'task')} done{prio}{busy}")
    if f.get("life_list"):
        add(f"- Life list ticked off: {'; '.join(f['life_list'][:6])}")
    if f["projects_done"]:
        add(f"- Projects finished: {', '.join(f['projects_done'][:8])}")
    if f["library_by_kind"]:
        kinds = ", ".join(f"{n} {k}{'s' if n != 1 and not k.endswith('s') else ''}" for k, n in sorted(f["library_by_kind"].items()))
        add(f"- Finished: {kinds}" + (f" (favourites: {', '.join(f['favourites'])})" if f["favourites"] else ""))
    if f["trips"]:
        add(f"- Trips: {', '.join(f['trips'][:8])}")
    if f["wins"]:
        add(f"- {kit.plural(f['wins'], 'win')} logged, such as: {'; '.join(f['win_samples'])}")
    if f["practice_hours"]:
        add("- Practice: " + ", ".join(f"{k} {v:.1f} h" for k, v in list(f["practice_hours"].items())[:6]))
    if f["focus_hours"]:
        add(f"- Focus: {f['focus_hours']:.1f} hours in focus sessions")
    if f["decisions_made"] or f["decisions_reviewed"]:
        rating = f", average outcome {f['decision_rating']:.1f}/5" if f["decision_rating"] is not None else ""
        add(f"- Decisions: {f['decisions_made']} written down, {f['decisions_reviewed']} reviewed{rating}")
    if f["experiments"]:
        add("- Experiments: " + "; ".join(f"{n} ({v}" + (f", {d})" if d else ")") for n, v, d in f["experiments"][:5]))
    if f["weekly_reviews"]:
        rating = f", average {f['weekly_rating']:.1f}/5" if f["weekly_rating"] is not None else ""
        add(f"- Weekly reviews: {f['weekly_reviews']} of 52{rating}")
    if f["wishes_skipped"] or f["wishes_bought"]:
        money = f", {f['not_spent']:.2f} not spent" if f["not_spent"] else ""
        add(f"- Buy waiting list: {f['wishes_skipped']} skipped{money}, {f['wishes_bought']} bought")
    if f.get("vehicles"):
        add(f"- On the road: {'; '.join(f['vehicles'])}")
    if f.get("meters"):
        add(f"- At home: {'; '.join(f['meters'])}")
    for key, label in (("investments", "Investments"), ("events", "Events hosted"), ("jobsearch", "Job search"), ("checklists", "Checklists"), ("writing", "Writing"), ("timetracking", "Client work"), ("strength", "Training")):
        if f.get(key):
            add(f"- {label}: {'; '.join(f[key])}")
    if f["subs_cancelled"]:
        add(f"- Subscriptions cancelled: {', '.join(f['subs_cancelled'][:6])} ({f['subs_saved_monthly']:.2f}/month less)")
    if f["capsules_written"] or f["capsules_next_year"]:
        add(f"- Time capsules: {f['capsules_written']} written, {f['capsules_next_year']} open in {y + 1}")
    if f["intentions"]:
        add(f"- Intentions for {y}: " + "; ".join(
            f"{i['text']} ({i['average']:.1f}/5 over {kit.plural(i['months'], 'month')})" if i["months"] else f"{i['text']} (no check-ins)"
            for i in f["intentions"]))
    if lines[-1] == "What happened:":
        add("- Not much was logged in Hermes this year; the questions below still work.")
    lines += ["", "Questions:",
              f"1. What were the highlights of {y}?",
              "2. What did you learn? (lessons can go to your playbook later with harvest_lessons)",
              f"3. One word for {y + 1}?",
              f"4. Up to five intentions for {y + 1}?",
              f"5. How was {y}, from 1 to 5?",
              f"Save the answers with save_year_review(year={y}, highlights, lessons, word, intentions, rating)."]
    return "\n".join(lines)


# ------------------------------------------------------------------ store

def save(year: Any, highlights: Any = None, lessons: Any = None, word: Any = None, intentions_list: Any = None,
         rating: Any = None) -> Dict[str, Any]:
    y = parse_year(year)
    h = kit.clean_text(highlights, "highlights", MAX_TEXT, required=False)
    les = kit.clean_text(lessons, "lessons", MAX_TEXT, required=False)
    w = kit.clean_text(word, "word", MAX_WORD, required=False)
    score = None
    if rating not in (None, ""):
        if isinstance(rating, str) and rating.strip().isdigit():
            rating = int(rating.strip())
        if not _number(rating) or rating != int(rating) or not 1 <= rating <= 5:
            raise ValueError("rating must be a whole number from 1 to 5.")
        score = int(rating)
    import intentions
    texts = intentions.parse_list(intentions_list) if intentions_list not in (None, "", []) else []
    if not (h or les or w or texts or score):
        raise ValueError("nothing to save: give highlights, lessons, a word, intentions or a rating.")
    rows = _load()
    row = next((r for r in kit.only_dicts(rows) if r.get("year") == y), None)
    if row is None:
        row = {"id": kit.new_id(), "year": y}
        rows.append(row)
    row.update({"saved": clock.today_str(), "highlights": h, "lessons": les, "word": w, "intentions": texts,
                "rating": score})
    _storage().save_yearreviews(rows)
    added = intentions.add_many(texts, y + 1) if texts else {"added": [], "skipped": []}
    return {"row": row, "added": added}


def reviews() -> List[Dict[str, Any]]:
    return sorted((r for r in kit.only_dicts(_load()) if valid(r)), key=lambda r: r["year"], reverse=True)


def delete(ref: Any) -> Dict[str, Any]:
    rows = _load()
    key = str(ref).strip() if isinstance(ref, (str, int)) and not isinstance(ref, bool) else ""
    row = next((r for r in kit.only_dicts(rows) if key and (str(r.get("year")) == key or str(r.get("id")) == key)), None)
    if row is None:
        raise ValueError(f"no year review for '{key or ref}'. get_year_reviews lists them.")
    _storage().save_yearreviews([r for r in rows if r is not row])
    return row


def lessons_for_harvest() -> List[Dict[str, Any]]:
    return [{"source": f"year:{r['year']}", "date": str(r.get("saved") or ""), "text": r["lessons"],
             "label": f"year review {r['year']}"} for r in reviews() if r.get("lessons")]


def format_review(r: Dict[str, Any]) -> str:
    head = f"{r['year']}" + (f" - word for {r['year'] + 1}: {r['word']}" if r.get("word") else "") + \
        (f" - rated {r['rating']}/5" if r.get("rating") else "") + f" (saved {r.get('saved')}) [id={r.get('id')}]"
    parts = [head]
    for key, label in (("highlights", "Highlights"), ("lessons", "Lessons")):
        if r.get(key):
            parts.append(f"  {label}: {r[key]}")
    if r.get("intentions"):
        parts.append(f"  Intentions for {r['year'] + 1}: " + "; ".join(str(i) for i in r["intentions"]))
    return "\n".join(parts)


def run_tool(name: str, inp: Dict[str, Any], **_ctx: Any) -> str:
    try:
        if name == "start_year_review":
            return format_facts(facts(parse_year(inp.get("year"))))
        if name == "save_year_review":
            res = save(inp.get("year"), inp.get("highlights"), inp.get("lessons"), inp.get("word"),
                       inp.get("intentions"), inp.get("rating"))
            row, added = res["row"], res["added"]
            out = f"Year review for {row['year']} saved."
            if added["added"]:
                out += f" {kit.plural(len(added['added']), 'intention')} set for {row['year'] + 1}: {'; '.join(added['added'])}."
            if added["skipped"]:
                out += f" Already there or over the limit: {'; '.join(added['skipped'])}."
            if row.get("lessons"):
                out += " Turn the lessons into principles with harvest_lessons."
            return out
        if name == "get_year_reviews":
            rows = reviews()
            if not rows:
                return "No year reviews yet. Start one with start_year_review."
            return "\n".join(format_review(r) for r in rows)
        if name == "delete_year_review":
            return f"Deleted the year review for {delete(inp.get('year'))['year']}."
    except (ValueError, TypeError) as e:
        verb = {"start_year_review": "Cannot start the year review", "save_year_review": "Year review not saved",
                "get_year_reviews": "Cannot list year reviews"}.get(name, "Year review not deleted")
        return f"{verb}: {e}"
    return f"Unknown year review tool: {name}"
