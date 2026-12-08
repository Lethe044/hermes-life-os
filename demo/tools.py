"""
Hermes Life OS - Tool Implementations
========================================
The dispatch_tool() function and TOOLS schema list that the LLM agent
calls into: logging meals/sleep/workouts/stress/meditation/focus/dreams,
updating habits and goals, running pattern detection, building health
dashboards, and delivering briefings.

Extracted from the original monolithic demo_life_os.py.
"""

from __future__ import annotations

import json
import uuid
import time

import clock
from datetime import datetime, timedelta
from typing import Any, Dict, List

from rich.console import Console
from rich.panel import Panel
import shutil

from storage import (
    load_nutrition, save_nutrition,
    load_sleep, save_sleep,
    load_hydration, save_hydration,
    load_fitness, save_fitness,
    load_focus, save_focus,
    load_mental, save_mental,
    load_spending, save_spending,
    load_social, save_social,
    load_substance, save_substance,
    load_reading, save_reading,
    load_medication, save_medication,
    load_habits, save_habits,
    load_goals, save_goals,
    load_profile, save_profile,
    write_memory, search_memory, get_recent_memory, memory_count,
    edit_memory_entry, delete_memory_entry, get_memory_window, get_all_memory,
    get_memory_by_date_range,
)
import plugins as _plugins
from planner_schemas import PLANNER_SCHEMAS, ENTRY_DATE_PROP, TOOL_MODULES as _PLANNER_MODULES
from patterns import detect_patterns
from analytics import (
    compute_goal_progress, compute_habit_goal_progress, compare_periods, compare_before_after,
    detect_anomalies, daily_averages, TRACKABLE_METRICS,
    compute_correlations, format_correlation_insights,
    compute_lagged_correlations_multi, format_lagged_insights,
)

console = Console(width=min(110, shutil.get_terminal_size().columns))

# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

_TRACKER_NAMES = ["meals", "sleep", "workouts", "stress", "meditation", "gratitude", "focus",
                  "social", "substances", "reading", "hydration", "body", "symptoms", "income", "medication"]

MAX_BATCH = 50

_BATCHABLE = frozenset({
    "log_meal", "log_sleep", "log_hydration", "log_workout", "log_stress", "log_meditation",
    "log_gratitude", "log_focus_session", "log_expense", "log_social_interaction",
    "log_substance", "log_reading", "log_medication", "log_dream", "log_body_metric", "log_symptom", "log_income",
})

_BACKDATABLE = frozenset({
    "log_meal", "log_sleep", "log_hydration", "log_workout", "log_stress", "log_meditation",
    "log_gratitude", "log_focus_session", "log_expense", "log_social_interaction",
    "log_substance", "log_reading", "log_medication", "log_dream", "update_habit", "log_body_metric", "log_symptom", "log_income",
})

_ENTRY_DATE_PROP = dict(ENTRY_DATE_PROP)


def _memory_stamp(date: str) -> Dict[str, str]:
    """Extra fields for the memory-journal entry of a log. Entries for today keep the
    real "now" timestamp; a backdated one is stamped at noon UTC of its day so the
    journal-based analytics (life score, heatmap, on this day) file it under that day."""
    if date == clock.today_str():
        return {}
    return {"timestamp": f"{date}T12:00:00Z"}


def dispatch_tool(name: str, inp: Dict[str, Any]) -> str:

    log_date = None
    log_id = None
    log_stamp: Dict[str, str] = {}
    if name in _BACKDATABLE:
        try:
            log_date = clock.resolve_entry_date(inp.get("date"))
        except ValueError as e:
            return f"Not logged: {e}"
        log_stamp = _memory_stamp(log_date)
        log_id = uuid.uuid4().hex[:8]

    # ── remember ──────────────────────────────────────────────────────────────
    if name == "remember":
        entry = {k: v for k, v in inp.items()}
        write_memory(entry)
        return (f"Remembered [id={entry['id']}]: [{inp.get('type','note')}] "
                f"{str(inp.get('content', inp.get('description','')))[:80]}")

    # ── recall ────────────────────────────────────────────────────────────────
    elif name == "recall":
        results = search_memory(inp.get("query", ""), limit=8)
        if not results:
            return f"Nothing found for '{inp.get('query','')}'."
        return "\n".join(
            f"[id={r.get('id','?')}] [{r.get('type','?')}] "
            f"{str(r.get('content', r.get('description','')))[:100]}"
            for r in results[-5:]
        )

    # ── semantic_recall ──────────────────────────────────────────────────────
    elif name == "semantic_recall":
        try:
            from semantic_search import (
                resolve_embedding_provider, get_embedding_client,
                default_embedding_model, semantic_search as run_semantic_search,
                EmbeddingProviderError,
            )
            provider = resolve_embedding_provider()
            embed_client = get_embedding_client(provider)
            model = default_embedding_model(provider)
            entries = get_all_memory()
            results = run_semantic_search(embed_client, model, inp.get("query", ""), entries, top_k=5)
        except EmbeddingProviderError as e:
            return f"Semantic search unavailable: {e}"
        except Exception as e:
            return (f"Semantic search failed ({e}). If you're using Ollama, make sure it's "
                    f"running and you've pulled an embedding model (ollama pull nomic-embed-text).")

        if not results:
            return f"Nothing found (by meaning) for '{inp.get('query', '')}'."
        return "\n".join(
            f"[id={r.get('id', '?')}] [{r.get('type', '?')}] "
            f"{str(r.get('content', r.get('description', '')))[:100]} (similarity={round(score, 2)})"
            for r, score in results
        )

    # ── correct_entry ────────────────────────────────────────────────────────
    elif name == "correct_entry":
        entry_id = inp.get("entry_id", "")
        updates = inp.get("updates", {})
        if not isinstance(updates, dict) or not updates:
            return "No updates provided - specify at least one field to change."
        if edit_memory_entry(entry_id, updates):
            return f"Updated entry [id={entry_id}] with {updates}."
        return (f"No entry found with id '{entry_id}'. Use recall first to find "
                f"the id of the entry you want to correct.")

    # ── delete_entry ─────────────────────────────────────────────────────────
    elif name == "delete_entry":
        entry_id = inp.get("entry_id", "")
        target = next((m for m in get_all_memory() if m.get("id") == entry_id), None)
        if delete_memory_entry(entry_id):
            note = ""
            if target and (target.get("expense_id") or target.get("log_id")):
                from entries import delete_linked_row
                linked = delete_linked_row(target)
                if linked:
                    note = f" The linked {linked[0]} entry was removed too."
            return f"Deleted entry [id={entry_id}].{note} This can't be undone."
        return (f"No entry found with id '{entry_id}'. Use recall first to find "
                f"the id of the entry you want to delete.")

    # ── log_meal ──────────────────────────────────────────────────────────────
    elif name == "log_meal":
        meal = {
            "id": log_id, "date":     log_date,
            "time":     inp.get("meal_time", "unknown"),
            "food":     inp.get("food", ""),
            "calories": inp.get("calories", 0),
            "protein":  inp.get("protein_g", 0),
            "carbs":    inp.get("carbs_g", 0),
            "fat":      inp.get("fat_g", 0),
            "notes":    inp.get("notes", ""),
        }
        nutrition = load_nutrition()
        nutrition.append(meal)
        save_nutrition(nutrition)
        write_memory({**log_stamp, "log_id": log_id, "type": "meal", "content": inp.get("food", ""),
                      "calories": inp.get("calories", 0), "meal_time": inp.get("meal_time", "")})
        today_meals = [m for m in nutrition if m["date"] == log_date]
        total_cal = sum(m.get("calories", 0) for m in today_meals)
        day_total = "Today's total" if log_date == clock.today_str() else f"Total for {log_date}"
        return (f"Meal logged: {inp.get('food','')} ({inp.get('calories',0)} cal)\n"
                f"{day_total}: {total_cal} calories across {len(today_meals)} meals.")

    # ── log_sleep ─────────────────────────────────────────────────────────────
    elif name == "log_sleep":
        entry = {
            "id": log_id, "date":      log_date,
            "bedtime":   inp.get("bedtime", ""),
            "wake_time": inp.get("wake_time", ""),
            "hours":     inp.get("hours", 0),
            "quality":   inp.get("quality", 5),
            "notes":     inp.get("notes", ""),
        }
        sleep_log = load_sleep()
        sleep_log.append(entry)
        save_sleep(sleep_log)
        write_memory({**log_stamp, "log_id": log_id, "type": "sleep", "content": f"{inp.get('hours',0)}h sleep",
                      "hours": inp.get("hours", 0), "quality": inp.get("quality", 5)})
        avg_quality = sum(s.get("quality", 5) for s in sleep_log[-7:]) / min(7, len(sleep_log))
        avg_hours   = sum(s.get("hours", 0) for s in sleep_log[-7:]) / min(7, len(sleep_log))
        return (f"Sleep logged: {inp.get('hours',0)}h (quality: {inp.get('quality',5)}/10)\n"
                f"7-day average: {avg_hours:.1f}h at quality {avg_quality:.1f}/10")

    # ── log_hydration ─────────────────────────────────────────────────────────
    elif name == "log_hydration":
        glasses = inp.get("glasses", 1)
        hydration = load_hydration()
        is_today = log_date == clock.today_str()
        if is_today and hydration.get("last_date") != log_date:
            hydration["today"] = 0
            hydration["last_date"] = log_date
        hydration.setdefault("log", []).append({"id": log_id, "date": log_date, "glasses": glasses,
                                                  "time": time.strftime("%H:%M")})
        if is_today:
            hydration["today"] = hydration.get("today", 0) + glasses
            total = hydration["today"]
        else:
            # A backdated entry only joins the log; the running "today" counter is left alone.
            total = sum(h.get("glasses", 0) for h in hydration["log"] if h.get("date") == log_date)
        save_hydration(hydration)
        write_memory({**log_stamp, "log_id": log_id, "type": "hydration", "content": f"{glasses} glasses water",
                      "glasses": total})
        goal   = hydration.get("goal", 8)
        pct    = min(100, int(total / goal * 100))
        bar    = "█" * (pct // 10) + "░" * (10 - pct // 10)
        day    = "Today" if is_today else log_date
        return (f"Logged {glasses} glass(es). {day}: {total}/{goal} glasses\n"
                f"Progress: [{bar}] {pct}%")

    # ── log_workout ───────────────────────────────────────────────────────────
    elif name == "log_workout":
        entry = {
            "id": log_id, "date":      log_date,
            "type":      inp.get("workout_type", ""),
            "duration":  inp.get("duration_min", 0),
            "intensity": inp.get("intensity", "medium"),
            "calories":  inp.get("calories_burned", 0),
            "notes":     inp.get("notes", ""),
        }
        fitness = load_fitness()
        fitness.append(entry)
        save_fitness(fitness)
        write_memory({**log_stamp, "log_id": log_id, "type": "workout", "content": f"{inp.get('workout_type','')} {inp.get('duration_min',0)}min",
                      "workout_type": inp.get("workout_type", ""), "duration": inp.get("duration_min", 0)})
        this_week = [f for f in fitness if
                     datetime.strptime(f["date"], "%Y-%m-%d") >=
                     datetime.strptime(clock.days_ago_str(7), "%Y-%m-%d")]
        return (f"Workout logged: {inp.get('workout_type','')} for {inp.get('duration_min',0)} min\n"
                f"This week: {len(this_week)} workout(s)")

    # ── log_stress ────────────────────────────────────────────────────────────
    elif name == "log_stress":
        entry = {
            "id": log_id, "date":    log_date,
            "score":   inp.get("score", 5),
            "trigger": inp.get("trigger", ""),
            "notes":   inp.get("notes", ""),
        }
        mental = load_mental()
        mental.append(entry)
        save_mental(mental)
        write_memory({**log_stamp, "log_id": log_id, "type": "stress", "content": inp.get("trigger", "stress logged"),
                      "score": inp.get("score", 5)})
        recent_stress = [m for m in mental[-7:] if m.get("score")]
        avg = sum(m["score"] for m in recent_stress) / len(recent_stress) if recent_stress else 0
        return (f"Stress logged: {inp.get('score',5)}/10 - trigger: {inp.get('trigger','')}\n"
                f"7-day stress average: {avg:.1f}/10")

    # ── log_meditation ────────────────────────────────────────────────────────
    elif name == "log_meditation":
        duration = inp.get("duration_min", 10)
        mental   = load_mental()
        entry = {"id": log_id, "date": log_date, "type": "meditation",
                 "duration": duration, "notes": inp.get("notes", "")}
        mental.append(entry)
        save_mental(mental)
        write_memory({**log_stamp, "log_id": log_id, "type": "meditation", "content": f"{duration}min meditation",
                      "duration": duration})
        total_sessions = sum(1 for m in mental if m.get("type") == "meditation")
        return f"Meditation logged: {duration} minutes. Total sessions: {total_sessions}"

    # ── log_gratitude ─────────────────────────────────────────────────────────
    elif name == "log_gratitude":
        items = inp.get("items", [])
        mental = load_mental()
        entry = {"id": log_id, "date": log_date, "type": "gratitude",
                 "items": items, "notes": inp.get("notes", "")}
        mental.append(entry)
        save_mental(mental)
        write_memory({**log_stamp, "log_id": log_id, "type": "gratitude", "content": ", ".join(items[:3])})
        return f"Gratitude logged: {', '.join(items[:3])}"

    # ── log_focus_session ─────────────────────────────────────────────────────
    elif name == "log_focus_session":
        entry = {
            "id": log_id, "date":        log_date,
            "duration":    inp.get("duration_min", 25),
            "task":        inp.get("task", ""),
            "completed":   inp.get("completed", True),
            "distractions": inp.get("distractions", 0),
            "quality":     inp.get("quality", 7),
        }
        focus = load_focus()
        focus.append(entry)
        save_focus(focus)
        write_memory({**log_stamp, "log_id": log_id, "type": "focus", "content": inp.get("task", "focus session"),
                      "duration": inp.get("duration_min", 25),
                      "quality": inp.get("quality", 7)})
        today_focus = [f for f in focus if f["date"] == log_date]
        total_min   = sum(f.get("duration", 0) for f in today_focus)
        deep_label  = "Today's deep work" if log_date == clock.today_str() else f"Deep work on {log_date}"
        return (f"Focus session logged: {inp.get('duration_min',25)} min on '{inp.get('task','')}'\n"
                f"{deep_label}: {total_min} minutes across {len(today_focus)} sessions")

    # ── log_expense ───────────────────────────────────────────────────────────
    elif name == "log_expense":
        amount = float(inp.get("amount", 0))
        from expenses import new_expense_id
        entry = {
            "id":       new_expense_id(),
            "date":     log_date,
            "amount":   amount,
            "category": inp.get("category", "uncategorized"),
            "notes":    inp.get("notes", ""),
        }
        spending = load_spending()
        spending.append(entry)
        save_spending(spending)
        write_memory({**log_stamp, "type": "expense", "content": f"{inp.get('category','uncategorized')}: {amount}",
                      "amount": amount, "category": inp.get("category", "uncategorized"),
                      "expense_id": entry["id"]})
        today_total = sum(s.get("amount", 0) for s in spending if s.get("date") == entry["date"])
        total_label = "Today's total" if log_date == clock.today_str() else f"Total for {log_date}"
        return f"Expense logged: {amount} ({inp.get('category','uncategorized')}) [id={entry['id']}]\n{total_label}: {today_total}"

    # ── list_expenses ─────────────────────────────────────────────────────────
    elif name == "list_expenses":
        from expenses import list_expenses, format_expense_list
        days = inp.get("days", 30)
        try:
            rows = list_expenses(days=days, category=inp.get("category"), limit=inp.get("limit", 20))
        except (TypeError, ValueError):
            return "days and limit must be whole numbers."
        return format_expense_list(rows, days)

    # ── update_expense ────────────────────────────────────────────────────────
    elif name == "update_expense":
        from expenses import update_expense
        expense_id = inp.get("expense_id", "")
        fields = {k: inp[k] for k in ("amount", "category", "notes", "date") if k in inp}
        if not fields:
            return "Nothing to change - give at least one of amount, category, notes or date."
        try:
            row = update_expense(expense_id, **fields)
        except ValueError as e:
            return f"Expense not changed: {e}"
        if row is None:
            return f"No expense found with id '{expense_id}'. Use list_expenses to find the id."
        return (f"Expense [id={expense_id}] updated: {row['date']}, {float(row['amount']):.2f}, "
                f"{row['category']}")

    # ── delete_expense ────────────────────────────────────────────────────────
    elif name == "delete_expense":
        from expenses import delete_expense
        expense_id = inp.get("expense_id", "")
        row = delete_expense(expense_id)
        if row is None:
            return f"No expense found with id '{expense_id}'. Use list_expenses to find the id."
        return (f"Deleted expense [id={expense_id}]: {row.get('date', '?')}, "
                f"{float(row.get('amount', 0)):.2f}, {row.get('category', 'uncategorized')}. "
                f"This can't be undone.")

    # ── list_logs ─────────────────────────────────────────────────────────────
    elif name == "list_logs":
        from entries import list_logs, format_log_list
        days = inp.get("days", 7)
        try:
            rows = list_logs(inp.get("tracker", ""), days=days, limit=inp.get("limit", 20))
        except (TypeError, ValueError) as e:
            return str(e) if "tracker" in str(e).lower() else "days and limit must be whole numbers."
        return format_log_list(inp.get("tracker", ""), rows, days)

    # ── edit_log ──────────────────────────────────────────────────────────────
    elif name == "edit_log":
        from entries import edit_log, describe
        tracker = inp.get("tracker", "")
        log_ref = inp.get("log_id", "")
        try:
            row = edit_log(tracker, log_ref, inp.get("fields"))
        except ValueError as e:
            return f"Not changed: {e}"
        if row is None:
            return f"No {str(tracker).strip().lower()} entry found with id '{log_ref}'. Use list_logs to find the id."
        return f"Updated [id={log_ref}]: {row.get('date', '?')}  {describe(tracker, row)}"

    # ── delete_log ────────────────────────────────────────────────────────────
    elif name == "delete_log":
        from entries import delete_log, describe
        tracker = inp.get("tracker", "")
        log_ref = inp.get("log_id", "")
        try:
            row = delete_log(tracker, log_ref)
        except ValueError as e:
            return f"Not deleted: {e}"
        if row is None:
            return f"No {str(tracker).strip().lower()} entry found with id '{log_ref}'. Use list_logs to find the id."
        return (f"Deleted [id={log_ref}]: {row.get('date', '?')}  {describe(tracker, row)}. "
                f"This can't be undone.")

    # ── undo_last_log ─────────────────────────────────────────────────────────
    elif name == "undo_last_log":
        from entries import undo_last_log
        try:
            result = undo_last_log(inp.get("tracker"))
        except ValueError as e:
            return f"Nothing undone: {e}"
        if result is None:
            which = f" {str(inp.get('tracker')).strip().lower()}" if inp.get("tracker") else ""
            return f"Nothing to undo - no{which} entries found."
        tracker, row, text = result
        return f"Undid the last {tracker} entry: {row.get('date', '?')}  {text}. This can't be undone."

    # ── get_logging_gaps ──────────────────────────────────────────────────────
    elif name == "get_logging_gaps":
        from entries import missing_days, format_missing_days, gaps_overview
        tracker = inp.get("tracker") or ""
        days = inp.get("days", 7)
        if not str(tracker).strip() or str(tracker).strip().lower() == "all":
            try:
                return gaps_overview(days)
            except (TypeError, ValueError):
                return "days must be a whole number."
        try:
            missing = missing_days(tracker, days)
        except ValueError as e:
            return str(e) if "tracker" in str(e).lower() else "days must be a whole number."
        except TypeError:
            return "days must be a whole number."
        return format_missing_days(tracker, missing, days)

    # ── planner modules: tasks, body, subscriptions, people, agenda, lists, savings, symptoms, notes,
    #    income, debts, countdowns, supplies, timeblocks, okrs, recipes, trips, finder, closing, repair_hints, chores, expiries, routines, gifts, decisions, weekahead, trash, recledger, backup (pins), priorities, planday, wheel, library, calendar_export, inbox, weekly_review, flashcards, networth, projects, waiting, experiments, tripwires, workload, timeline, estimates, timebudgets, quickadd, batching, wishes, belongings, capsules, subvalue, staletasks, wins, energyaudit, nexttask, skills, yearreview, intentions, playbook, groups, meetings, shutdown, lifelist, vehicles, meters, pets, inventory, investments, events, jobsearch, checklists, writing, timetracking, strength ──
    elif name in _PLANNER_MODULES:
        import importlib
        planner_mod = importlib.import_module(_PLANNER_MODULES[name])

        def _run_planner_tool():
            return planner_mod.run_tool(name, inp, log_date=log_date, log_stamp=log_stamp,
                                        log_id=log_id, dispatch=dispatch_tool)
        import trash as _trash
        if name in _trash.WATCHED:  # deleting tools: what they remove is kept for 30 days (trash.py)
            return _trash.capture(name, _run_planner_tool)
        return _run_planner_tool()

    # ── get_day_log ───────────────────────────────────────────────────────────
    elif name == "get_day_log":
        from entries import day_view
        try:
            return day_view(inp.get("date"))
        except ValueError as e:
            return str(e)

    # ── search_logs ───────────────────────────────────────────────────────────
    elif name == "search_logs":
        from entries import search_logs
        try:
            return search_logs(inp.get("query"), days=inp.get("days", 30), limit=inp.get("limit", 20))
        except (TypeError, ValueError) as e:
            return str(e) if "search for" in str(e) else "days and limit must be whole numbers."

    # ── find_duplicate_logs ───────────────────────────────────────────────────
    elif name == "find_duplicate_logs":
        from entries import find_duplicates
        try:
            return find_duplicates(inp.get("days", 30))
        except (TypeError, ValueError):
            return "days must be a whole number."

    # ── log_many ──────────────────────────────────────────────────────────────
    elif name == "log_many":
        batch_items = inp.get("entries")
        if not isinstance(batch_items, list) or not batch_items:
            return "Nothing logged: give a non-empty list of entries, each {tool, args}."
        if len(batch_items) > MAX_BATCH:
            return f"Nothing logged: at most {MAX_BATCH} entries per call (got {len(batch_items)})."
        for n, item in enumerate(batch_items, 1):
            if (not isinstance(item, dict) or item.get("tool") not in _BATCHABLE
                    or not isinstance(item.get("args", {}), dict)):
                return (f"Nothing logged: entry {n} must be {{tool, args}} with tool one of: "
                        f"{', '.join(sorted(_BATCHABLE))}.")
            try:
                clock.resolve_entry_date(item.get("args", {}).get("date"))
            except ValueError as e:
                return f"Nothing logged: entry {n} ({item['tool']}): {e}"
        batch_lines = []
        batch_ok = 0
        for n, item in enumerate(batch_items, 1):
            try:
                reply = dispatch_tool(item["tool"], dict(item.get("args", {})))
            except Exception as e:  # noqa: BLE001 - one bad entry must not stop the rest
                reply = f"Not logged: {type(e).__name__}: {e}"
            first = str(reply).splitlines()[0] if str(reply) else ""
            if not first.startswith(("Not logged", "Expense not")):
                batch_ok += 1
            batch_lines.append(f"{n}. {item['tool']}: {first}")
        return f"Logged {batch_ok} of {len(batch_items)} entries.\n" + "\n".join(batch_lines)

    # ── get_spending_summary ─────────────────────────────────────────────────
    elif name == "get_spending_summary":
        days = inp.get("days", 30)
        cutoff = clock.days_ago_str(days)
        spending = [s for s in load_spending() if s.get("date", "") >= cutoff]
        if not spending:
            return f"No spending logged in the last {days} days."
        total = sum(s.get("amount", 0) for s in spending)
        by_category: Dict[str, float] = {}
        for s in spending:
            by_category[s.get("category", "uncategorized")] = (
                by_category.get(s.get("category", "uncategorized"), 0) + s.get("amount", 0)
            )
        n_days = len({s["date"] for s in spending}) or 1
        top_categories = sorted(by_category.items(), key=lambda x: -x[1])[:5]
        lines = [f"Spending over last {days} days: {total:.2f} total, {total/n_days:.2f}/day average"]
        lines.append("By category: " + ", ".join(f"{c}: {a:.2f}" for c, a in top_categories))
        return "\n".join(lines)

    # ── log_social_interaction ───────────────────────────────────────────────
    elif name == "log_social_interaction":
        quality = inp.get("quality", 5)
        entry = {
            "id": log_id, "date":        log_date,
            "with_who":    inp.get("with_who", ""),
            "quality":     quality,
            "duration_min": inp.get("duration_min", 0),
            "notes":       inp.get("notes", ""),
        }
        social = load_social()
        social.append(entry)
        save_social(social)
        write_memory({**log_stamp, "log_id": log_id, "type": "social", "content": f"Time with {inp.get('with_who','')}",
                      "quality": quality, "duration_min": inp.get("duration_min", 0)})
        return f"Social time logged: {inp.get('with_who','')}, quality {quality}/10"

    # ── get_social_summary ───────────────────────────────────────────────────
    elif name == "get_social_summary":
        days = inp.get("days", 30)
        cutoff = clock.days_ago_str(days)
        social = [s for s in load_social() if s.get("date", "") >= cutoff]
        if not social:
            return f"No social interactions logged in the last {days} days."
        total_min = sum(s.get("duration_min", 0) for s in social)
        avg_quality = sum(s.get("quality", 0) for s in social) / len(social)
        half = len(social) // 2
        trend = ""
        if half >= 2:
            first_half_avg = sum(s.get("quality", 0) for s in social[:half]) / half
            second_half_avg = sum(s.get("quality", 0) for s in social[half:]) / (len(social) - half)
            if second_half_avg - first_half_avg >= 1:
                trend = " (trending up)"
            elif first_half_avg - second_half_avg >= 1:
                trend = " (trending down)"
        return (f"Social connection over last {days} days: {len(social)} interaction(s), "
                f"{total_min} total minutes, average quality {avg_quality:.1f}/10{trend}")

    # ── log_substance ─────────────────────────────────────────────────────────
    elif name == "log_substance":
        substance = inp.get("substance", "").strip().lower()
        amount = float(inp.get("amount", 0))
        entry = {
            "id": log_id, "date":      log_date,
            "substance": substance,
            "amount":    amount,
            "unit":      inp.get("unit", ""),
            "notes":     inp.get("notes", ""),
        }
        substances = load_substance()
        substances.append(entry)
        save_substance(substances)
        write_memory({**log_stamp, "log_id": log_id, "type": "substance", "content": f"{substance}: {amount} {inp.get('unit','')}".strip(),
                      "substance": substance, "amount": amount})
        return f"Logged: {amount} {inp.get('unit','')} {substance}".strip()

    # ── get_substance_summary ────────────────────────────────────────────────
    elif name == "get_substance_summary":
        days = inp.get("days", 30)
        cutoff = clock.days_ago_str(days)
        entries = [s for s in load_substance() if s.get("date", "") >= cutoff]
        if not entries:
            return f"No substance use logged in the last {days} days."
        by_substance: Dict[str, List[float]] = {}
        for e in entries:
            by_substance.setdefault(e.get("substance", "unknown"), []).append(e.get("amount", 0))
        n_days = len({e["date"] for e in entries}) or 1
        lines = [f"Substance use over last {days} days ({n_days} logged day(s)):"]
        for substance, amounts in sorted(by_substance.items()):
            lines.append(f"  {substance}: {sum(amounts):.1f} total, {sum(amounts)/n_days:.1f}/day average")
        return "\n".join(lines)

    # ── log_reading ───────────────────────────────────────────────────────────
    elif name == "log_reading":
        entry = {
            "id": log_id, "date":    log_date,
            "title":   inp.get("title", ""),
            "minutes": inp.get("minutes", 0),
            "pages":   inp.get("pages", 0),
            "total_pages": inp.get("total_pages"),
            "notes":   inp.get("notes", ""),
        }
        reading = load_reading()
        reading.append(entry)
        save_reading(reading)
        write_memory({**log_stamp, "log_id": log_id, "type": "reading", "content": inp.get("title", ""),
                      "minutes": inp.get("minutes", 0), "pages": inp.get("pages", 0)})
        return f"Reading logged: '{inp.get('title','')}'" + (
            f" ({inp.get('minutes')} min)" if inp.get("minutes") else "")

    # ── get_reading_summary ──────────────────────────────────────────────────
    elif name == "get_reading_summary":
        days = inp.get("days", 30)
        cutoff = clock.days_ago_str(days)
        entries = [r for r in load_reading() if r.get("date", "") >= cutoff]
        if not entries:
            return f"No reading logged in the last {days} days."
        total_min = sum(r.get("minutes", 0) for r in entries)
        total_pages = sum(r.get("pages", 0) for r in entries)
        return (f"Reading over last {days} days: {len(entries)} session(s), "
                f"{total_min} total minutes, {total_pages} total pages")

    # ── log_medication ───────────────────────────────────────────────────────
    elif name == "log_medication":
        taken = inp.get("taken", True)
        entry = {
            "id": log_id, "date":  log_date,
            "name":  inp.get("name", ""),
            "taken": taken,
            "notes": inp.get("notes", ""),
        }
        meds = load_medication()
        meds.append(entry)
        save_medication(meds)
        status = "taken" if taken else "SKIPPED"
        return f"{inp.get('name','')}: {status}"

    # ── get_medication_adherence ─────────────────────────────────────────────
    elif name == "get_medication_adherence":
        days = inp.get("days", 30)
        cutoff = clock.days_ago_str(days)
        entries = [m for m in load_medication() if m.get("date", "") >= cutoff]
        if not entries:
            return f"No medication/supplement logs in the last {days} days."
        by_med: Dict[str, List[bool]] = {}
        for e in entries:
            by_med.setdefault(e.get("name", "unknown"), []).append(bool(e.get("taken", True)))
        lines = [f"Adherence over last {days} days:"]
        for med, taken_list in sorted(by_med.items()):
            pct = 100 * sum(taken_list) / len(taken_list)
            lines.append(f"  {med}: {pct:.0f}% ({sum(taken_list)}/{len(taken_list)} doses)")
        return "\n".join(lines)

    # ── get_recommendations ──────────────────────────────────────────────────
    elif name == "get_recommendations":
        from recommendations import get_recommendations as _get_recommendations
        days = inp.get("days", 14)
        suggestions = _get_recommendations(days)
        try:  # every suggestion given is filed in the recommendation ledger (recledger.py)
            import recledger
            recledger.record(suggestions)
        except Exception:  # noqa: BLE001 - the ledger never changes what the user is told
            pass
        if not suggestions:
            return "No specific suggestions right now - not enough recent data, or everything looks steady."
        return "\n".join(f"- {s['message']}" for s in suggestions)

    # ── get_weather_correlation ──────────────────────────────────────────────
    elif name == "get_weather_correlation":
        from weather import compute_weather_correlation, format_weather_insights, WeatherError
        location = inp.get("location", "")
        days = inp.get("days", 30)
        if not location:
            return "Please provide a location (city/place name) to check weather correlations."
        try:
            result = compute_weather_correlation(location, days=days)
        except WeatherError as e:
            return str(e)
        insights = format_weather_insights(result)
        if not insights:
            return (f"No significant weather correlations found for {result['location'].get('name', location)} "
                     f"over the last {days} days (either not enough overlapping data, or no strong pattern).")
        return "\n".join(insights)

    # ── get_moon_correlation ─────────────────────────────────────────────────
    elif name == "get_moon_correlation":
        from moon import compute_moon_correlation, format_moon_insights
        days = inp.get("days", 90)
        result = compute_moon_correlation(days)
        insights = format_moon_insights(result)
        header = f"Today: {result['today_phase']} ({result['today_illumination_pct']}% illuminated)."
        if not insights:
            return (f"{header} No significant correlation found between moon phase and tracked "
                     f"metrics over the last {days} days.")
        return header + "\n" + "\n".join(insights)

    # ── get_sleep_debt ───────────────────────────────────────────────────────
    elif name == "get_sleep_debt":
        from sleep_debt import compute_sleep_debt, format_sleep_debt_summary
        days = inp.get("days", 14)
        target_hours = inp.get("target_hours", 8.0)
        result = compute_sleep_debt(days, target_hours)
        return format_sleep_debt_summary(result)

    # ── get_suggested_bedtime ────────────────────────────────────────────────
    elif name == "get_suggested_bedtime":
        from sleep_debt import compute_sleep_debt, suggested_bedtime
        wake_time = inp.get("wake_time", "")
        target_hours = inp.get("target_hours", 8.0)
        if not wake_time:
            return "Please provide a wake-up time (HH:MM) to suggest a bedtime."
        try:
            debt_result = compute_sleep_debt(14, target_hours)
            bedtime = suggested_bedtime(wake_time, target_hours, debt_result["total_debt_hours"])
        except ValueError:
            return "Please provide the wake-up time in 24-hour HH:MM format, e.g. '07:00'."
        return f"Suggested bedtime tonight: {bedtime} (targets {target_hours}h, waking at {wake_time})"

    # ── get_day_of_week_insights ─────────────────────────────────────────────
    elif name == "get_day_of_week_insights":
        from day_of_week import compute_day_of_week_patterns, format_day_of_week_insights
        days = inp.get("days", 90)
        metric = inp.get("metric")
        result = compute_day_of_week_patterns(days, metric)
        insights = format_day_of_week_insights(result)
        if not insights:
            return (f"Not enough logged days across different weekdays yet in the last "
                     f"{days} days to spot a day-of-week pattern.")
        return "\n".join(insights)

    # ── get_habit_milestones ─────────────────────────────────────────────────
    elif name == "get_habit_milestones":
        from habit_milestones import compute_habit_milestones, format_habit_milestones
        results = compute_habit_milestones()
        return format_habit_milestones(results)

    # ── get_goal_deadlines ────────────────────────────────────────────────────
    elif name == "get_goal_deadlines":
        from goal_deadlines import compute_goal_deadlines, format_goal_deadlines
        results = compute_goal_deadlines()
        return format_goal_deadlines(results)

    # ── get_logging_consistency ──────────────────────────────────────────────
    elif name == "get_logging_consistency":
        from consistency import compute_logging_consistency, format_logging_consistency
        days = inp.get("days", 30)
        result = compute_logging_consistency(days)
        return format_logging_consistency(result)

    # ── get_time_of_day_insights ─────────────────────────────────────────────
    elif name == "get_time_of_day_insights":
        from time_of_day import compute_time_of_day_patterns, format_time_of_day_insights
        days = inp.get("days", 90)
        metric = inp.get("metric")
        result = compute_time_of_day_patterns(days, metric)
        insights = format_time_of_day_insights(result)
        if not insights:
            return (f"Not enough logged entries across different times of day yet in the last "
                     f"{days} days to spot a time-of-day pattern.")
        return "\n".join(insights)

    # ── get_monthly_comparison ────────────────────────────────────────────────
    elif name == "get_monthly_comparison":
        from monthly_summary import compute_monthly_comparison, format_monthly_comparison
        result = compute_monthly_comparison()
        return format_monthly_comparison(result)

    # ── get_habit_pb_progress ─────────────────────────────────────────────────
    elif name == "get_habit_pb_progress":
        from habit_pb import compute_habit_pb_progress, format_habit_pb_progress
        results = compute_habit_pb_progress()
        return format_habit_pb_progress(results)

    # ── get_workout_summary ───────────────────────────────────────────────────
    elif name == "get_workout_summary":
        from workout_summary import compute_workout_summary, format_workout_summary
        days = inp.get("days", 30)
        result = compute_workout_summary(days)
        return format_workout_summary(result)

    # ── get_meditation_summary ────────────────────────────────────────────────
    elif name == "get_meditation_summary":
        from meditation_summary import compute_meditation_summary, format_meditation_summary
        days = inp.get("days", 30)
        result = compute_meditation_summary(days)
        return format_meditation_summary(result)

    # ── get_gratitude_recap ───────────────────────────────────────────────────
    elif name == "get_gratitude_recap":
        from gratitude_recap import compute_gratitude_recap, format_gratitude_recap
        days = inp.get("days", 30)
        result = compute_gratitude_recap(days)
        return format_gratitude_recap(result)

    # ── get_meal_summary ──────────────────────────────────────────────────────
    elif name == "get_meal_summary":
        from meal_summary import compute_meal_summary, format_meal_summary
        days = inp.get("days", 30)
        result = compute_meal_summary(days)
        return format_meal_summary(result)

    # ── get_hydration_summary ─────────────────────────────────────────────────
    elif name == "get_hydration_summary":
        from hydration_summary import compute_hydration_summary, format_hydration_summary
        days = inp.get("days", 30)
        result = compute_hydration_summary(days)
        return format_hydration_summary(result)

    # ── get_focus_summary ─────────────────────────────────────────────────────
    elif name == "get_focus_summary":
        from focus_summary import compute_focus_summary, format_focus_summary
        days = inp.get("days", 30)
        result = compute_focus_summary(days)
        return format_focus_summary(result)

    # ── get_dream_recap ───────────────────────────────────────────────────────
    elif name == "get_dream_recap":
        from dream_recap import compute_dream_recap, format_dream_recap
        days = inp.get("days", 30)
        result = compute_dream_recap(days)
        return format_dream_recap(result)

    # ── get_stress_summary ────────────────────────────────────────────────────
    elif name == "get_stress_summary":
        from stress_summary import compute_stress_summary, format_stress_summary
        days = inp.get("days", 30)
        result = compute_stress_summary(days)
        return format_stress_summary(result)

    # ── get_habit_consistency ─────────────────────────────────────────────────
    elif name == "get_habit_consistency":
        from habit_consistency import compute_habit_consistency, format_habit_consistency
        days = inp.get("days", 90)
        results = compute_habit_consistency(days)
        return format_habit_consistency(results)

    # ── get_habit_mood_impact ─────────────────────────────────────────────────
    elif name == "get_habit_mood_impact":
        from habit_correlation import compute_habit_mood_impact, format_habit_mood_impact
        habit_name = inp.get("habit_name", "")
        days = inp.get("days", 90)
        if not habit_name:
            return "Please specify a habit_name to check its mood impact."
        result = compute_habit_mood_impact(habit_name, days)
        return format_habit_mood_impact(result)

    # ── get_habit_overview ────────────────────────────────────────────────────
    elif name == "get_habit_overview":
        from habit_overview import compute_habit_overview, format_habit_overview
        days = inp.get("days", 90)
        result = compute_habit_overview(days)
        return format_habit_overview(result)

    # ── get_reading_pace ──────────────────────────────────────────────────────
    elif name == "get_reading_pace":
        from reading_pace import compute_reading_pace, format_reading_pace
        title = inp.get("title", "")
        if not title:
            return "Please specify a title to check its reading pace."
        result = compute_reading_pace(title)
        return format_reading_pace(result)

    # ── get_spending_trends ───────────────────────────────────────────────────
    elif name == "get_spending_trends":
        from spending_trends import compute_spending_trends, format_spending_trends
        days = inp.get("days", 30)
        result = compute_spending_trends(days)
        return format_spending_trends(result)

    # ── get_substance_sleep_impact ────────────────────────────────────────────
    elif name == "get_substance_sleep_impact":
        from substance_correlation import compute_substance_sleep_impact, format_substance_sleep_impact
        substance = inp.get("substance", "")
        days = inp.get("days", 90)
        if not substance:
            return "Please specify a substance to check its sleep impact."
        result = compute_substance_sleep_impact(substance, days)
        return format_substance_sleep_impact(result)

    # ── get_social_insights ───────────────────────────────────────────────────
    elif name == "get_social_insights":
        from social_insights import compute_social_insights, format_social_insights
        days = inp.get("days", 30)
        result = compute_social_insights(days)
        return format_social_insights(result)

    # ── get_social_mood_impact ────────────────────────────────────────────────
    elif name == "get_social_mood_impact":
        from social_correlation import compute_social_mood_impact, format_social_mood_impact
        days = inp.get("days", 90)
        result = compute_social_mood_impact(days)
        return format_social_mood_impact(result)

    # ── get_medication_streak ─────────────────────────────────────────────────
    elif name == "get_medication_streak":
        from medication_streak import compute_medication_streak, format_medication_streak
        med_name = inp.get("med_name", "")
        if not med_name:
            return "Please specify a med_name to check its streak."
        result = compute_medication_streak(med_name)
        return format_medication_streak(result)

    # ── get_workout_mood_impact ───────────────────────────────────────────────
    elif name == "get_workout_mood_impact":
        from workout_correlation import compute_workout_mood_impact, format_workout_mood_impact
        days = inp.get("days", 90)
        result = compute_workout_mood_impact(days)
        return format_workout_mood_impact(result)

    # ── export_data ───────────────────────────────────────────────────────────
    elif name == "export_data":
        from export_tool import run_export, format_export_result
        export_format = inp.get("format", "json")
        days = inp.get("days")
        try:
            result = run_export(export_format, days)
        except ValueError as e:
            return str(e)
        return format_export_result(result)

    # ── backup_now ────────────────────────────────────────────────────────────
    elif name == "backup_now":
        from backup import run_backup
        try:
            keep = int(inp.get("keep", 7))
        except (TypeError, ValueError):
            keep = 7
        keep = max(1, keep)  # never rotate away the backup we just wrote
        out_path = run_backup(keep=keep)
        return f"Backup written: {out_path} (keeping the {keep} most recent)."

    # ── get_backup_status ─────────────────────────────────────────────────────
    elif name == "get_backup_status":
        from backup import format_backup_status
        return format_backup_status()

    # ── get_reading_mood_impact ───────────────────────────────────────────────
    elif name == "get_reading_mood_impact":
        from reading_correlation import compute_reading_mood_impact, format_reading_mood_impact
        days = inp.get("days", 90)
        result = compute_reading_mood_impact(days)
        return format_reading_mood_impact(result)

    # ── get_insights_digest ───────────────────────────────────────────────────
    elif name == "get_insights_digest":
        from insights_digest import compute_insights_digest, format_insights_digest
        days = inp.get("days", 90)
        threshold = inp.get("threshold", 1.0)
        result = compute_insights_digest(days, threshold)
        return format_insights_digest(result)

    # ── get_nudges ────────────────────────────────────────────────────────────
    elif name == "get_nudges":
        from nudges import generate_nudges
        window_days = inp.get("window_days", 7)
        nudges = generate_nudges(window_days)
        if not nudges:
            return "Nothing worth flagging right now - no anomalies or off-track goals found."
        return "\n".join(f"- {n}" for n in nudges)

    # ── get_wrapped ───────────────────────────────────────────────────────────
    elif name == "get_wrapped":
        from wrapped import build_wrapped_stats, format_wrapped_summary
        days = inp.get("days", 30)
        stats = build_wrapped_stats(days)
        return format_wrapped_summary(stats)

    # ── get_life_review ───────────────────────────────────────────────────────
    elif name == "get_life_review":
        from life_review import build_life_review_data, format_life_review_summary
        days = inp.get("days", 90)
        compare_days = inp.get("compare_days")
        data = build_life_review_data(days, compare_days)
        return format_life_review_summary(data)

    # ── save_log_template ─────────────────────────────────────────────────────
    elif name == "save_log_template":
        from templates import save_template
        template_name = inp.get("template_name", "")
        tool_name = inp.get("tool_name", "")
        params = inp.get("params", {})
        if not template_name or not tool_name:
            return "Please specify both a template_name and a tool_name."
        if not tool_name.startswith("log_"):
            return "Templates can only be saved for log_* tools (e.g. log_meal, log_workout)."
        if tool_name not in {t["function"]["name"] for t in TOOLS}:
            return f"'{tool_name}' isn't a known tool."
        save_template(template_name, tool_name, params)
        return f"Template '{template_name}' saved: {tool_name}({params})."

    # ── use_log_template ──────────────────────────────────────────────────────
    elif name == "use_log_template":
        from templates import get_template
        template_name = inp.get("template_name", "")
        template = get_template(template_name)
        if template is None:
            return f"No template named '{template_name}' found."
        result = dispatch_tool(template["tool_name"], template["params"])
        return f"[from template '{template_name}'] {result}"

    # ── list_log_templates ────────────────────────────────────────────────────
    elif name == "list_log_templates":
        from templates import list_templates, format_template_list
        return format_template_list(list_templates())

    # ── delete_log_template ───────────────────────────────────────────────────
    elif name == "delete_log_template":
        from templates import delete_template
        template_name = inp.get("template_name", "")
        deleted = delete_template(template_name)
        if deleted:
            return f"Template '{template_name}' deleted."
        return f"No template named '{template_name}' found."

    # ── set_budget ────────────────────────────────────────────────────────────
    elif name == "set_budget":
        from budgets import set_budget
        category = inp.get("category", "")
        limit = inp.get("limit")
        if not category or limit is None:
            return "Please specify both a category and a limit."
        try:
            entry = set_budget(category, limit, inp.get("alert_pct"))
        except ValueError as e:
            return str(e)
        alert = f" (alerts at {entry['alert_pct']}% used)" if entry.get("alert_pct") else ""
        return f"Budget set: {entry['category']} -> {entry['limit']} / month{alert}."

    # ── get_budget_status ─────────────────────────────────────────────────────
    elif name == "get_budget_status":
        from budgets import compute_budget_status, format_budget_status
        category = inp.get("category")
        return format_budget_status(compute_budget_status(category))

    # ── list_budgets ──────────────────────────────────────────────────────────
    elif name == "list_budgets":
        from budgets import list_budgets, format_budget_list
        return format_budget_list(list_budgets())

    # ── delete_budget ─────────────────────────────────────────────────────────
    elif name == "delete_budget":
        from budgets import delete_budget
        category = inp.get("category", "")
        deleted = delete_budget(category)
        if deleted:
            return f"Budget for '{category}' deleted."
        return f"No budget set for '{category}'."

    # ── create_reminder ───────────────────────────────────────────────────────
    elif name == "create_reminder":
        from reminders import create_reminder, normalize_time
        text = inp.get("text", "")
        if not text:
            return "Please specify what to be reminded about."
        try:
            entry = create_reminder(text, inp.get("time"), inp.get("days"), inp.get("date"))
        except ValueError as e:
            return str(e)
        msg = f"Reminder saved [id={entry['id']}]: {entry['text']}."
        valid_time = bool(entry.get("time")) and normalize_time(entry["time"]) is not None
        if entry.get("time") and not valid_time:
            msg += (f" Note: '{entry['time']}' isn't a clock time I can schedule (use e.g. "
                    f"'09:00' or '9am'), so this reminder won't fire on its own.")
        elif entry.get("date") and valid_time:
            msg += f" One-off: it will be delivered on {entry['date']} at {entry['time']} when the scheduler is running."
        elif entry.get("date"):
            msg += (f" One-off for {entry['date']}: with no time it only shows up in "
                    f"get_todays_reminders on that day.")
        elif valid_time:
            msg += f" It will be delivered at {entry['time']} when the scheduler is running."
        return msg

    # ── list_reminders ────────────────────────────────────────────────────────
    elif name == "list_reminders":
        from reminders import list_reminders, format_reminder_list
        return format_reminder_list(list_reminders())

    # ── delete_reminder ───────────────────────────────────────────────────────
    elif name == "delete_reminder":
        from reminders import delete_reminder
        reminder_id = inp.get("reminder_id", "")
        deleted = delete_reminder(reminder_id)
        if deleted:
            return f"Reminder '{reminder_id}' deleted."
        return f"No reminder with id '{reminder_id}' found."

    # ── update_reminder ───────────────────────────────────────────────────────
    elif name == "update_reminder":
        from reminders import update_reminder
        reminder_id = inp.get("reminder_id", "")
        new_text, new_time, new_days = inp.get("text"), inp.get("time"), inp.get("days")
        new_date = inp.get("date")
        if new_text is None and new_time is None and new_days is None and new_date is None:
            return "Nothing to change - give a new text, time, days and/or date."
        try:
            entry = update_reminder(reminder_id, text=new_text, time_str=new_time,
                                    days=new_days, date=new_date)
        except ValueError as e:
            return str(e)
        if entry is None:
            return f"No reminder with id '{reminder_id}' found."
        return f"Reminder [id={entry['id']}] updated: {entry['text']}."

    # ── pause_reminder ────────────────────────────────────────────────────────
    elif name == "pause_reminder":
        from reminders import set_reminder_enabled
        reminder_id = inp.get("reminder_id", "")
        entry = set_reminder_enabled(reminder_id, False)
        if entry is None:
            return f"No reminder with id '{reminder_id}' found."
        return f"Reminder [id={reminder_id}] paused. Use resume_reminder to turn it back on."

    # ── resume_reminder ───────────────────────────────────────────────────────
    elif name == "resume_reminder":
        from reminders import set_reminder_enabled
        reminder_id = inp.get("reminder_id", "")
        entry = set_reminder_enabled(reminder_id, True)
        if entry is None:
            return f"No reminder with id '{reminder_id}' found."
        return f"Reminder [id={reminder_id}] resumed."

    # ── remind_me_in ──────────────────────────────────────────────────────────
    elif name == "remind_me_in":
        from reminders import remind_me_in
        try:
            entry = remind_me_in(inp.get("text", ""), inp.get("minutes"))
        except ValueError as e:
            return str(e)
        return (f"Okay - I'll remind you at {entry['time']} on {entry['date']} [id={entry['id']}]: "
                f"{entry['text']}. It is delivered while the scheduler is running.")

    # ── snooze_reminder ───────────────────────────────────────────────────────
    elif name == "snooze_reminder":
        from reminders import snooze_reminder
        reminder_id = inp.get("reminder_id", "")
        minutes = inp.get("minutes")
        if minutes is None:
            minutes = 10
        try:
            entry = snooze_reminder(reminder_id, minutes)
        except ValueError as e:
            return str(e)
        if entry is None:
            return f"No reminder with id '{reminder_id}' found."
        return f"Reminder [id={reminder_id}] snoozed until {entry['snoozed_until'].replace('T', ' ')}."

    # ── clear_past_reminders ──────────────────────────────────────────────────
    elif name == "clear_past_reminders":
        from reminders import clear_past_reminders
        removed = clear_past_reminders()
        if not removed:
            return "No past one-off reminders to clear."
        return f"Removed {removed} past one-off reminder(s)."

    # ── get_todays_reminders ──────────────────────────────────────────────────
    elif name == "get_todays_reminders":
        from reminders import get_todays_reminders, format_todays_reminders
        return format_todays_reminders(get_todays_reminders())

    # ── get_budget_forecast ───────────────────────────────────────────────────
    elif name == "get_budget_forecast":
        from budgets import compute_budget_forecast, format_budget_forecast
        return format_budget_forecast(compute_budget_forecast(inp.get("category")))

    # ── get_budget_history ────────────────────────────────────────────────────
    elif name == "get_budget_history":
        from budgets import compute_budget_history, format_budget_history
        try:
            months = int(inp.get("months", 3))
        except (TypeError, ValueError):
            months = 3
        return format_budget_history(compute_budget_history(months))

    # ── run_health_check ──────────────────────────────────────────────────────
    elif name == "run_health_check":
        from doctor import run_checks, format_report
        return format_report(run_checks())

    # ── suggest_budgets ───────────────────────────────────────────────────────
    elif name == "suggest_budgets":
        from budgets import (compute_budget_suggestions, format_budget_suggestions,
                             DEFAULT_SUGGESTION_BUFFER_PCT)
        try:
            months = int(inp.get("months", 3))
        except (TypeError, ValueError):
            months = 3
        buffer_pct = inp.get("buffer_pct")
        if buffer_pct is None:
            buffer_pct = DEFAULT_SUGGESTION_BUFFER_PCT
        try:
            return format_budget_suggestions(compute_budget_suggestions(months, buffer_pct))
        except ValueError as e:
            return str(e)

    # ── get_unbudgeted_spending ───────────────────────────────────────────────
    elif name == "get_unbudgeted_spending":
        from budgets import compute_unbudgeted_spending, format_unbudgeted_spending
        return format_unbudgeted_spending(compute_unbudgeted_spending())

    # ── get_on_this_day ──────────────────────────────────────────────────────
    elif name == "get_on_this_day":
        today = clock.utcnow()
        matches = []
        for e in get_all_memory():
            ts = e.get("timestamp", "")
            if len(ts) < 10:
                continue
            try:
                entry_date = datetime.strptime(ts[:10], "%Y-%m-%d")
            except ValueError:
                continue
            if entry_date.month == today.month and entry_date.day == today.day and entry_date.year != today.year:
                matches.append((today.year - entry_date.year, entry_date, e))
        if not matches:
            return "No entries found from this day in a previous year."
        matches.sort(key=lambda m: m[0])
        lines = []
        for years_ago, entry_date, e in matches[:10]:
            year_word = "year" if years_ago == 1 else "years"
            lines.append(f"{years_ago} {year_word} ago ({entry_date.strftime('%Y-%m-%d')}): "
                         f"[{e.get('type', '')}] {e.get('content', '')}")
        return "\n".join(lines)

    # ── get_daily_prompt ─────────────────────────────────────────────────────
    elif name == "get_daily_prompt":
        from prompts import get_daily_prompt as _get_daily_prompt
        return _get_daily_prompt()

    elif name == "join_leaderboard":
        from leaderboard import set_opt_in
        set_opt_in(True)
        return "Joined the leaderboard - your Life Score, streak, and achievement count are now visible to other opted-in profiles on this install."

    elif name == "leave_leaderboard":
        from leaderboard import set_opt_in
        set_opt_in(False)
        return "Left the leaderboard."

    elif name == "get_leaderboard":
        from leaderboard import get_leaderboard as _get_leaderboard, format_leaderboard
        days = inp.get("days", 7)
        entries = _get_leaderboard(days)
        return format_leaderboard(entries)
    elif name == "get_life_score":
        from life_score import compute_life_score, compute_life_score_trend
        days = inp.get("days", 7)
        today = compute_life_score()
        trend = compute_life_score_trend(days)
        if today is None:
            return "Not enough data logged yet to compute a Life Score - log a mood, sleep, or a few other metrics first."
        lines = [f"Today's Life Score: {today['score']}/100 ({today['label']})"]
        lines.append("Contributing: " + ", ".join(f"{k}={v}" for k, v in today["components"].items()))
        if trend:
            lines.append(f"{len(trend)}-day trend: " + " -> ".join(str(t["score"]) for t in trend))
        return "\n".join(lines)

    # ── get_achievements ──────────────────────────────────────────────────────
    elif name == "get_achievements":
        from achievements import evaluate_achievements
        result = evaluate_achievements()
        earned = [a for a in result if a["earned"]]
        in_progress = [a for a in result if not a["earned"] and a.get("progress", 0) > 0]
        if not earned and not in_progress:
            return "No achievements yet - start logging to earn your first badge!"
        lines = []
        if earned:
            lines.append("Earned: " + ", ".join(f"{a['icon']} {a['name']}" for a in earned))
        if in_progress:
            top = sorted(in_progress, key=lambda a: -a.get("progress_pct", 0))[:3]
            lines.append("Closest to earning: " + ", ".join(
                f"{a['name']} ({a['progress_pct']:.0f}%)" for a in top))
        return "\n".join(lines)

    # ── list_habits ───────────────────────────────────────────────────────────
    elif name == "list_habits":
        habits = load_habits()
        if not habits:
            return "No habits created yet."
        lines = ["All habits:"]
        for h in habits:
            freezes = h.get("freezes_available", 0)
            freeze_suffix = f", {freezes} freeze(s) available" if freezes else ""
            lines.append(
                f"- {h.get('name', '?')}: streak {h.get('streak', 0)} days "
                f"(best: {h.get('best_streak', 0)}){freeze_suffix}"
            )
        return "\n".join(lines)

    # ── delete_habit ──────────────────────────────────────────────────────────
    elif name == "delete_habit":
        habit_name = inp.get("habit_name", "")
        habits = load_habits()
        remaining = [h for h in habits if h.get("name", "").lower() != habit_name.lower()]
        if len(remaining) == len(habits):
            return f"No habit named '{habit_name}' found."
        save_habits(remaining)
        return f"Habit '{habit_name}' deleted. This can't be undone."

    # ── update_habit ──────────────────────────────────────────────────────────
    elif name == "update_habit":
        name_h     = inp.get("habit_name", "")
        completed  = inp.get("completed", True)
        use_freeze = inp.get("use_freeze", False)
        habits     = load_habits()
        today_s    = clock.today_str()
        is_today   = log_date == today_s
        found      = False
        freeze_used = False
        freeze_earned = False
        already_done = False
        counters_untouched = False
        for h in habits:
            if h["name"].lower() == name_h.lower():
                found = True
                last_done = h.get("last_done")
                if not is_today:
                    # A check-in for another day is recorded in the journal (so consistency
                    # analytics see it) but never moves the running streak counters, which
                    # describe "up to today".
                    counters_untouched = True
                elif completed:
                    if last_done == log_date:
                        # Checked in already today: counting it again would inflate the streak.
                        already_done = True
                        break
                    if last_done and (datetime.strptime(log_date, "%Y-%m-%d")
                                      - datetime.strptime(last_done, "%Y-%m-%d")).days > 1:
                        h["streak"] = 0  # a day was missed in between: start over
                    h["streak"]    = h.get("streak", 0) + 1
                    h["last_done"] = log_date
                    h["best_streak"] = max(h.get("best_streak", 0), h["streak"])
                    # Earn a streak freeze every 7 days of streak, capped at
                    # 3 banked at once - a small forgiveness mechanic so one
                    # missed day doesn't erase a long streak.
                    if h["streak"] % 7 == 0 and h.get("freezes_available", 0) < 3:
                        h["freezes_available"] = h.get("freezes_available", 0) + 1
                        freeze_earned = True
                elif use_freeze and h.get("freezes_available", 0) > 0:
                    h["freezes_available"] -= 1
                    h["last_done"] = log_date
                    freeze_used = True
                    # streak is deliberately left unchanged
                else:
                    h["streak"] = 0
                break
        if not found:
            habits.append({
                "name": name_h,
                "streak": 1 if (completed and is_today) else 0,
                "best_streak": 1 if (completed and is_today) else 0,
                "last_done": log_date if (completed and is_today) else None,
                "created": log_date,
                "freezes_available": 0,
            })
            counters_untouched = not is_today
        save_habits(habits)
        streak  = next((h["streak"] for h in habits if h["name"].lower() == name_h.lower()), 0)
        best    = next((h.get("best_streak", 0) for h in habits if h["name"].lower() == name_h.lower()), 0)
        freezes = next((h.get("freezes_available", 0) for h in habits if h["name"].lower() == name_h.lower()), 0)

        if already_done:
            return (f"Habit '{name_h}': already checked in today - streak stays at {streak} days "
                    f"(best: {best}).")

        # Record this check-in in the shared memory log so later analytics
        # (habit_consistency.py, habit_correlation.py) can look at a real
        # per-day completion history instead of just the current streak
        # counters, which only capture the latest state. "completed" here
        # means the habit was maintained one way or another - either done
        # outright or protected with a freeze - as opposed to a missed day
        # that reset the streak.
        completed_effective = bool(completed) or freeze_used
        write_memory({**log_stamp, "type": "habit_completion", "content": name_h,
                      "habit": name_h, "completed": completed_effective,
                      "used_freeze": freeze_used, "streak": streak})

        if counters_untouched:
            return (f"Habit '{name_h}': recorded for {log_date} ({'done' if completed else 'missed'}). "
                    f"The current streak ({streak} days, best: {best}) is unchanged.")
        if freeze_used:
            return (f"Habit '{name_h}': streak protected with a freeze! Still at {streak} days "
                     f"(best: {best}). {freezes} freeze(s) left.")
        result = f"Habit '{name_h}': streak {streak} days (best: {best})"
        if freeze_earned:
            result += f" - earned a streak freeze! ({freezes} available)"
        return result

    # ── update_goal ───────────────────────────────────────────────────────────
    elif name == "update_goal":
        goal_name = inp.get("goal_name", "")
        progress  = inp.get("progress", None)
        note      = inp.get("note", "")
        metric    = inp.get("metric")
        target    = inp.get("target")
        direction = inp.get("direction", "at_least")
        window_days = inp.get("window_days", 7)
        deadline  = inp.get("deadline")
        linked_habit  = inp.get("linked_habit")
        target_streak = inp.get("target_streak")

        goals     = load_goals()
        found     = False
        goal_ref  = None
        for g in goals:
            if g["name"].lower() == goal_name.lower():
                if metric:
                    g["metric"] = metric
                    g["target"] = target
                    g["direction"] = direction
                    g["window_days"] = window_days
                if linked_habit:
                    g["linked_habit"] = linked_habit
                    g["target_streak"] = target_streak
                if progress is not None and "metric" not in g and "linked_habit" not in g:
                    g["progress"] = progress
                if deadline:
                    g["deadline"] = deadline
                g["last_updated"] = clock.today_str()
                if note:
                    g["last_note"] = note
                found = True
                goal_ref = g
                break
        if not found:
            goal_ref = {"name": goal_name, "progress": progress or 0,
                        "created": clock.today_str(),
                        "last_updated": clock.today_str(), "last_note": note}
            if metric:
                goal_ref["metric"] = metric
                goal_ref["target"] = target
                goal_ref["direction"] = direction
                goal_ref["window_days"] = window_days
            if linked_habit:
                goal_ref["linked_habit"] = linked_habit
                goal_ref["target_streak"] = target_streak
            if deadline:
                goal_ref["deadline"] = deadline
            goals.append(goal_ref)

        if goal_ref.get("linked_habit"):
            computed = compute_habit_goal_progress(goal_ref, load_habits())
            if computed is not None:
                goal_ref["progress"] = computed
        elif goal_ref.get("metric"):
            entries = get_recent_memory(days=goal_ref.get("window_days", 7))
            computed = compute_goal_progress(goal_ref, entries)
            if computed is not None:
                goal_ref["progress"] = computed

        save_goals(goals)
        deadline_suffix = f" (deadline {goal_ref['deadline']})" if goal_ref.get("deadline") else ""
        if goal_ref.get("linked_habit"):
            return (f"Goal '{goal_name}' now auto-tracks the '{goal_ref['linked_habit']}' habit "
                    f"streak (target: {goal_ref['target_streak']} days): "
                    f"{goal_ref['progress']}% - {note}{deadline_suffix}")
        if goal_ref.get("metric"):
            return (f"Goal '{goal_name}' now auto-tracks {goal_ref['metric']} "
                    f"({direction.replace('_', ' ')} {target}): {goal_ref['progress']}% - {note}{deadline_suffix}")
        return f"Goal '{goal_name}': {goal_ref['progress']}% - {note}{deadline_suffix}"

    # ── check_goal_progress ──────────────────────────────────────────────────
    elif name == "check_goal_progress":
        goals = load_goals()
        if not goals:
            return "No goals set yet."
        habits_cache = load_habits()
        lines = []
        for g in goals:
            if g.get("linked_habit"):
                computed = compute_habit_goal_progress(g, habits_cache)
                if computed is not None:
                    g["progress"] = computed
                lines.append(
                    f"{g['name']}: {g.get('progress', 0)}% "
                    f"(auto-tracked: '{g['linked_habit']}' habit streak, "
                    f"target {g.get('target_streak')} days)"
                )
            elif g.get("metric"):
                entries = get_recent_memory(days=g.get("window_days", 7))
                computed = compute_goal_progress(g, entries)
                if computed is not None:
                    g["progress"] = computed
                lines.append(
                    f"{g['name']}: {g.get('progress', 0)}% "
                    f"(auto-tracked: {g['metric']} {g.get('direction','at_least').replace('_',' ')} "
                    f"{g.get('target')}, last {g.get('window_days',7)} days)"
                )
            else:
                lines.append(f"{g['name']}: {g.get('progress', 0)}% (manually tracked)")
        save_goals(goals)
        return "\n".join(lines)

    # ── delete_goal ───────────────────────────────────────────────────────────
    elif name == "delete_goal":
        goal_name = inp.get("goal_name", "")
        goals = load_goals()
        remaining = [g for g in goals if g.get("name", "").lower() != goal_name.lower()]
        if len(remaining) == len(goals):
            return f"No goal named '{goal_name}' found."
        save_goals(remaining)
        return f"Goal '{goal_name}' deleted. This can't be undone."

    # ── compare_periods ──────────────────────────────────────────────────────
    elif name == "compare_periods":
        window = inp.get("window_days", 7)
        current = get_recent_memory(days=window)
        previous = get_memory_window(window * 2, window)
        comparison = compare_periods(current, previous)
        if not comparison:
            return (f"Not enough data yet to compare the last {window} days to the "
                    f"{window} before that - need overlapping days of the same metric "
                    f"in both periods.")
        lines = []
        for metric, stats in comparison.items():
            arrow = "up" if stats["delta"] > 0 else ("down" if stats["delta"] < 0 else "flat")
            lines.append(
                f"{metric}: {stats['previous']} -> {stats['current']} "
                f"({arrow} {abs(stats['pct_change'])}%)"
            )
        return "\n".join(lines)

    # ── compare_before_after ─────────────────────────────────────────────────
    elif name == "compare_before_after":
        changepoint = inp.get("date", "")
        entries = get_all_memory()
        comparison = compare_before_after(entries, changepoint)
        if not comparison:
            return (f"Not enough data around {changepoint} to compare before/after - "
                    f"need logged entries on both sides of that date, and a valid "
                    f"YYYY-MM-DD date.")
        lines = []
        for metric, stats in comparison.items():
            arrow = "up" if stats["delta"] > 0 else ("down" if stats["delta"] < 0 else "flat")
            lines.append(
                f"{metric}: {stats['previous']} (before {changepoint}) -> "
                f"{stats['current']} (since {changepoint}) ({arrow} {abs(stats['pct_change'])}%)"
            )
        return "\n".join(lines)

    # ── check_anomalies ──────────────────────────────────────────────────────
    elif name == "check_anomalies":
        window = inp.get("window_days", 30)
        entries = get_recent_memory(days=window)
        anomalies = detect_anomalies(entries)
        if not anomalies:
            return f"No unusual days detected in the last {window} days."
        lines = []
        for a in anomalies[:5]:
            lines.append(
                f"{a['date']}: {a['metric']} was {a['value']} - unusually {a['direction']} "
                f"your recent average of {a['mean']} (z={a['z_score']})"
            )
        return "\n".join(lines)

    # ── get_period_summary ───────────────────────────────────────────────────
    elif name == "get_period_summary":
        start = inp.get("start_date", "")
        end = inp.get("end_date", "")
        entries = get_memory_by_date_range(start, end)
        if not entries:
            return (f"No logged data found between {start} and {end}. Double-check "
                     f"the dates are valid YYYY-MM-DD and that period was actually logged.")

        daily = daily_averages(entries)
        lines = [f"Period {start} to {end}: {len(entries)} entries across {len(daily)} logged days."]

        for metric in TRACKABLE_METRICS:
            values = [d[metric] for d in daily.values() if metric in d]
            if values:
                lines.append(f"  avg {metric}: {round(sum(values) / len(values), 2)}")

        notable = [
            e for e in entries
            if e.get("type") in ("gratitude", "dream") or e.get("note") or e.get("content")
        ]
        if notable:
            lines.append("Notable entries:")
            for e in notable[:5]:
                text = e.get("content") or e.get("note") or e.get("description") or ""
                date = e.get("timestamp", "")[:10]
                lines.append(f"  [{date}] {e.get('type', '?')}: {str(text)[:100]}")

        return "\n".join(lines)

    # ── detect_patterns ───────────────────────────────────────────────────────
    elif name == "detect_patterns":
        p = detect_patterns()
        parts = []
        for key in ["mood_trend", "energy_trend", "sleep_trend",
                    "hydration_trend", "stress_trend", "nutrition_trend"]:
            if p.get(key):
                parts.append(f"{key.replace('_trend','').title()} trend: {p[key]}")
        if p["wins"]:
            parts.append(f"Recent wins: {', '.join(p['wins'][:3])}")
        if p["struggles"]:
            parts.append(f"Open struggles: {', '.join(p['struggles'][:2])}")
        if p["correlations"]:
            parts.extend(p["correlations"])
        for insight in p["insights"]:
            parts.append(f"Insight: {insight}")
        return "\n".join(parts) if parts else "Not enough data yet for pattern detection."

    # ── get_correlation_insights ────────────────────────────────────────────
    elif name == "get_correlation_insights":
        window = inp.get("days", 30)
        entries = get_recent_memory(days=window)

        same_day = compute_correlations(entries)
        lagged = compute_lagged_correlations_multi(entries)

        if not same_day and not lagged:
            return (f"No strong correlations found in the last {window} days yet - "
                    f"this usually just means not enough overlapping days of data across "
                    f"metrics. Keep logging and check back in a week or two.")

        parts = [f"Correlation analysis over the last {window} days "
                 f"({len(entries)} entries):"]

        if same_day:
            parts.append("\nSame-day relationships:")
            for insight in format_correlation_insights(same_day, limit=5):
                parts.append(f"  - {insight}")

        if lagged:
            parts.append("\nForward-looking (lagged) patterns:")
            for insight in format_lagged_insights(lagged, limit=5):
                parts.append(f"  - {insight}")

        return "\n".join(parts)

    # ── get_health_dashboard ──────────────────────────────────────────────────
    elif name == "get_health_dashboard":
        today      = clock.today_str()
        nutrition  = load_nutrition()
        sleep_log  = load_sleep()
        hydration  = load_hydration()
        fitness    = load_fitness()
        focus_log  = load_focus()
        mental     = load_mental()
        habits     = load_habits()
        goals      = load_goals()

        today_meals    = [m for m in nutrition if m.get("date") == today]
        today_cal      = sum(m.get("calories", 0) for m in today_meals)
        today_water    = hydration.get("today", 0)
        last_sleep     = sleep_log[-1] if sleep_log else {}
        today_workouts = [f for f in fitness if f.get("date") == today]
        today_focus    = [f for f in focus_log if f.get("date") == today]
        today_focus_min = sum(f.get("duration", 0) for f in today_focus)
        active_habits  = [h for h in habits if h.get("streak", 0) > 0]
        active_goals   = [g for g in goals if g.get("progress", 0) < 100]

        dashboard = {
            "today": today,
            "nutrition": {
                "meals_today": len(today_meals),
                "calories_today": today_cal,
                "foods": [m.get("food", "") for m in today_meals],
            },
            "hydration": {
                "glasses_today": today_water,
                "goal": hydration.get("goal", 8),
                "pct": min(100, int(today_water / hydration.get("goal", 8) * 100)),
            },
            "sleep": {
                "last_night_hours": last_sleep.get("hours", 0),
                "last_night_quality": last_sleep.get("quality", 0),
            },
            "fitness": {
                "workouts_today": len(today_workouts),
                "types": [w.get("type", "") for w in today_workouts],
            },
            "focus": {
                "deep_work_minutes": today_focus_min,
                "sessions": len(today_focus),
            },
            "habits": {
                "active_count": len(active_habits),
                "top_streaks": sorted(
                    [(h["name"], h.get("streak", 0)) for h in active_habits],
                    key=lambda x: -x[1]
                )[:3],
            },
            "goals": {
                "active_count": len(active_goals),
                "list": [(g["name"], g.get("progress", 0)) for g in active_goals[:3]],
            },
        }
        return json.dumps(dashboard, indent=2, ensure_ascii=False)

    # ── get_weekly_health_report ──────────────────────────────────────────────
    elif name == "get_weekly_health_report":
        cutoff     = clock.days_ago_str(7)
        nutrition  = [m for m in load_nutrition()  if m.get("date", "") >= cutoff]
        sleep_log  = [s for s in load_sleep()       if s.get("date", "") >= cutoff]
        fitness    = [f for f in load_fitness()     if f.get("date", "") >= cutoff]
        focus_log  = [f for f in load_focus()       if f.get("date", "") >= cutoff]
        mental     = [m for m in load_mental()      if m.get("date", "") >= cutoff]

        avg_sleep    = (sum(s.get("hours", 0) for s in sleep_log) / len(sleep_log)) if sleep_log else 0
        avg_sleep_q  = (sum(s.get("quality", 0) for s in sleep_log) / len(sleep_log)) if sleep_log else 0
        total_cal    = sum(m.get("calories", 0) for m in nutrition)
        total_workout = len(fitness)
        total_focus  = sum(f.get("duration", 0) for f in focus_log)
        stress_scores = [m.get("score", 0) for m in mental if m.get("type") == "stress" and m.get("score")]
        avg_stress   = (sum(stress_scores) / len(stress_scores)) if stress_scores else 0
        meditations  = [m for m in mental if m.get("type") == "meditation"]

        report = {
            "period": f"Last 7 days (since {cutoff})",
            "sleep":  {"avg_hours": round(avg_sleep, 1), "avg_quality": round(avg_sleep_q, 1), "nights_logged": len(sleep_log)},
            "nutrition": {"total_calories": total_cal, "meals_logged": len(nutrition),
                          "avg_daily_cal": round(total_cal / 7, 0)},
            "fitness": {"workouts": total_workout,
                        "types": list(set(f.get("type", "") for f in fitness))},
            "focus":   {"total_minutes": total_focus, "sessions": len(focus_log),
                        "avg_session_min": round(total_focus / len(focus_log), 1) if focus_log else 0},
            "mental":  {"avg_stress": round(avg_stress, 1), "meditation_sessions": len(meditations),
                        "total_meditation_min": sum(m.get("duration", 0) for m in meditations)},
        }
        return json.dumps(report, indent=2, ensure_ascii=False)

    # ── send_briefing ─────────────────────────────────────────────────────────
    elif name == "send_briefing":
        content       = inp.get("content", "").replace("\\n", "\n").replace("\\\\n", "\n")
        briefing_type = inp.get("type", "morning")
        titles = {
            "morning":   "🌅 Morning Briefing",
            "midday":    "☀️  Midday Check-in",
            "evening":   "🌙 Evening Reflection",
            "weekly":    "📋 Weekly Review",
            "nutrition": "🥗 Nutrition Insight",
            "sleep":     "😴 Sleep Analysis",
            "health":    "❤️  Health Dashboard",
            "fitness":   "💪 Fitness Summary",
            "mental":    "🧘 Mental Wellness",
            "focus":     "🎯 Focus Report",
        }
        console.print(Panel(
            content,
            title=f"[bold cyan]{titles.get(briefing_type, '📋 Briefing')}[/]",
            border_style="cyan",
            padding=(1, 2),
            width=min(100, console.width - 4),
        ))
        write_memory({"type": "briefing", "briefing_type": briefing_type,
                      "content": content[:200]})
        return f"Briefing delivered: {briefing_type}"

    # ── save_profile ──────────────────────────────────────────────────────────
    elif name == "save_profile":
        profile = load_profile()
        for k, v in inp.items():
            profile[k] = v
        profile["onboarded"] = True
        save_profile(profile)
        return f"Profile saved."

    # ── get_profile ───────────────────────────────────────────────────────────
    elif name == "get_profile":
        profile   = load_profile()
        habits    = load_habits()
        goals     = load_goals()
        return json.dumps({
            "profile": profile,
            "habits":  habits,
            "goals":   goals,
            "memory_entries": memory_count(),
        }, indent=2, ensure_ascii=False)

    # ── log_dream ──────────────────────────────────────────────────────────────
    elif name == "log_dream":
        entry = {
            "date":      log_date,
            "content":   inp.get("content", ""),
            "emotions":  inp.get("emotions", []),
            "symbols":   inp.get("symbols", []),
            "tone":      inp.get("tone", "neutral"),
            "vividness": inp.get("vividness", 5),
        }
        write_memory({**log_stamp, "type": "dream", **entry})
        # Check for recurring symbols
        recent = get_recent_memory(days=30)
        dream_entries = [r for r in recent if r.get("type") == "dream"]
        all_symbols = []
        for d in dream_entries:
            all_symbols.extend(d.get("symbols", []))
        recurring = []
        for s in set(all_symbols):
            if all_symbols.count(s) >= 2:
                recurring.append(f"{s} ({all_symbols.count(s)}x)")
        result = f"Dream logged. Vividness: {entry['vividness']}/10, Tone: {entry['tone']}"
        if recurring:
            result += f"\nRecurring symbols this month: {', '.join(recurring)}"
        return result

    # ── plugins (see demo/plugins.py) ───────────────────────────────────────
    # Anything not matched by a built-in tool above falls through to any
    # installed plugins before finally reporting "Unknown tool". This also
    # fixes a previously unreachable fallback: the old final
    # `return f"Unknown tool: {name}"` sat after an earlier `return`
    # inside the log_dream branch, so it could never actually run.
    else:
        plugin_result = _plugins.dispatch_plugin_tool(name, inp, PLUGIN_DISPATCHERS)
        if plugin_result is not None:
            return plugin_result
        return f"Unknown tool: {name}"

# ---------------------------------------------------------------------------
# Tool schemas
# ---------------------------------------------------------------------------

TOOLS = [
    {"type": "function", "function": {"name": "remember",
        "description": "Store to long-term memory. Types: mood, energy, win, struggle, note.",
        "parameters": {"type": "object", "properties": {
            "type":        {"type": "string"},
            "content":     {"type": "string"},
            "score":       {"type": "number"},
            "level":       {"type": "string"},
            "description": {"type": "string"},
            "resolved":    {"type": "boolean"},
        }, "required": ["type", "content"]}}},

    {"type": "function", "function": {"name": "recall",
        "description": "Search long-term memory by exact keyword/substring match.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
        }, "required": ["query"]}}},

    {"type": "function", "function": {"name": "semantic_recall",
        "description": "Search long-term memory by *meaning* rather than exact words - use "
                       "this when recall (keyword search) comes up empty but the user's "
                       "phrasing suggests related entries might exist under different words "
                       "(e.g. 'overwhelmed' should find an entry that said 'stressed').",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
        }, "required": ["query"]}}},

    {"type": "function", "function": {"name": "correct_entry",
        "description": "Fix a mistake in a previously logged memory entry (e.g. wrong "
                       "sleep hours, wrong mood score). Always call recall first to find "
                       "the entry's id - never guess an id.",
        "parameters": {"type": "object", "properties": {
            "entry_id": {"type": "string", "description": "The id shown by recall, e.g. 'a1b2c3d4'."},
            "updates":  {"type": "object", "description": "Fields to change, e.g. {\"score\": 7} or {\"hours\": 6.5}."},
        }, "required": ["entry_id", "updates"]}}},

    {"type": "function", "function": {"name": "delete_entry",
        "description": "Permanently delete a previously logged memory entry. Always call "
                       "recall first to find the entry's id, and confirm with the user "
                       "before deleting - this can't be undone.",
        "parameters": {"type": "object", "properties": {
            "entry_id": {"type": "string", "description": "The id shown by recall, e.g. 'a1b2c3d4'."},
        }, "required": ["entry_id"]}}},

    {"type": "function", "function": {"name": "log_meal",
        "description": "Log a meal with nutritional info.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "meal_time":  {"type": "string", "description": "breakfast/lunch/dinner/snack"},
            "food":       {"type": "string"},
            "calories":   {"type": "integer"},
            "protein_g":  {"type": "number"},
            "carbs_g":    {"type": "number"},
            "fat_g":      {"type": "number"},
            "notes":      {"type": "string"},
        }, "required": ["meal_time", "food"]}}},

    {"type": "function", "function": {"name": "log_sleep",
        "description": "Log sleep duration and quality.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "bedtime":   {"type": "string"},
            "wake_time": {"type": "string"},
            "hours":     {"type": "number"},
            "quality":   {"type": "integer", "description": "1-10"},
            "notes":     {"type": "string"},
        }, "required": ["hours", "quality"]}}},

    {"type": "function", "function": {"name": "log_hydration",
        "description": "Log water intake.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "glasses": {"type": "integer", "description": "Number of glasses (250ml each)"},
        }, "required": ["glasses"]}}},

    {"type": "function", "function": {"name": "log_workout",
        "description": "Log a workout session.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "workout_type":    {"type": "string", "description": "running/gym/yoga/cycling/etc"},
            "duration_min":    {"type": "integer"},
            "intensity":       {"type": "string", "description": "low/medium/high"},
            "calories_burned": {"type": "integer"},
            "notes":           {"type": "string"},
        }, "required": ["workout_type", "duration_min"]}}},

    {"type": "function", "function": {"name": "log_stress",
        "description": "Log stress level and trigger.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "score":   {"type": "integer", "description": "1-10"},
            "trigger": {"type": "string"},
            "notes":   {"type": "string"},
        }, "required": ["score"]}}},

    {"type": "function", "function": {"name": "log_meditation",
        "description": "Log a meditation or mindfulness session.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "duration_min": {"type": "integer"},
            "notes":        {"type": "string"},
        }, "required": ["duration_min"]}}},

    {"type": "function", "function": {"name": "log_gratitude",
        "description": "Log daily gratitude items.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "items": {"type": "array", "items": {"type": "string"}},
            "notes": {"type": "string"},
        }, "required": ["items"]}}},

    {"type": "function", "function": {"name": "log_focus_session",
        "description": "Log a deep work / focus session.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "duration_min":  {"type": "integer"},
            "task":          {"type": "string"},
            "completed":     {"type": "boolean"},
            "distractions":  {"type": "integer", "description": "Number of interruptions"},
            "quality":       {"type": "integer", "description": "1-10"},
        }, "required": ["duration_min", "task"]}}},

    {"type": "function", "function": {"name": "log_expense",
        "description": "Log a spending/expense entry - for tracking money habits and their "
                        "relationship to mood/stress (e.g. stress-spending patterns).",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "amount":   {"type": "number"},
            "category": {"type": "string", "description": "e.g. food, entertainment, shopping, bills"},
            "notes":    {"type": "string"},
        }, "required": ["amount"]}}},

    {"type": "function", "function": {"name": "list_expenses",
        "description": "List individual expenses (newest first) with their ids, so one can be "
                        "corrected or deleted. Use before update_expense / delete_expense.",
        "parameters": {"type": "object", "properties": {
            "days":     {"type": "integer", "description": "Look back this many days. Default 30."},
            "category": {"type": "string", "description": "Only this category."},
            "limit":    {"type": "integer", "description": "Max rows, default 20, at most 200."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "update_expense",
        "description": "Correct a logged expense (wrong amount, category, note or date). "
                        "Get the expense_id from list_expenses.",
        "parameters": {"type": "object", "properties": {
            "expense_id": {"type": "string"},
            "amount":     {"type": "number", "description": "New amount, above 0."},
            "category":   {"type": "string"},
            "notes":      {"type": "string"},
            "date":       {"type": "string", "description": "Move the expense to this day (YYYY-MM-DD). "
                                                             "Not in the future, at most 365 days back."},
        }, "required": ["expense_id"]}}},

    {"type": "function", "function": {"name": "delete_expense",
        "description": "Permanently delete a logged expense (e.g. a duplicate). "
                        "Get the expense_id from list_expenses.",
        "parameters": {"type": "object", "properties": {
            "expense_id": {"type": "string"},
        }, "required": ["expense_id"]}}},

    {"type": "function", "function": {"name": "list_logs",
        "description": "List recent entries of a tracker (newest first) with their ids, so one can be "
                        "corrected or deleted. Use before edit_log / delete_log. For expenses use list_expenses.",
        "parameters": {"type": "object", "properties": {
            "tracker": {"type": "string", "enum": _TRACKER_NAMES},
            "days":    {"type": "integer", "description": "Look back this many days. Default 7."},
            "limit":   {"type": "integer", "description": "Max rows, default 20, at most 200."},
        }, "required": ["tracker"]}}},

    {"type": "function", "function": {"name": "edit_log",
        "description": "Correct a logged entry (wrong calories, hours, score, date...). `fields` uses the "
                        "same argument names as the matching log tool, plus date (YYYY-MM-DD). "
                        "Get log_id from list_logs. Example: tracker meals, fields {calories: 450}.",
        "parameters": {"type": "object", "properties": {
            "tracker": {"type": "string", "enum": _TRACKER_NAMES},
            "log_id":  {"type": "string"},
            "fields":  {"type": "object", "description": "Only the fields to change."},
        }, "required": ["tracker", "log_id", "fields"]}}},

    {"type": "function", "function": {"name": "delete_log",
        "description": "Permanently delete one logged entry (e.g. a duplicate). Get log_id from list_logs.",
        "parameters": {"type": "object", "properties": {
            "tracker": {"type": "string", "enum": _TRACKER_NAMES},
            "log_id":  {"type": "string"},
        }, "required": ["tracker", "log_id"]}}},

    {"type": "function", "function": {"name": "undo_last_log",
        "description": "Undo the most recent log entry (\"oops, that was a mistake\"). With no tracker it "
                        "undoes whatever was logged last (not medication); with a tracker (or "
                        "expenses) it removes that tracker's newest entry.",
        "parameters": {"type": "object", "properties": {
            "tracker": {"type": "string", "enum": _TRACKER_NAMES + ["expenses"]},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_logging_gaps",
        "description": "Find days with nothing logged for a tracker among the last complete days, so they "
                        "can be filled in afterwards with the log tool's date argument. Use when the user "
                        "asks what they forgot to log or wants to catch up.",
        "parameters": {"type": "object", "properties": {
            "tracker": {"type": "string", "enum": _TRACKER_NAMES + ["expenses", "all"],
                        "description": "Omit or use all for an overview of every tracker you use."},
            "days":    {"type": "integer", "description": "How many complete days back. Default 7, at most 366."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_day_log",
        "description": "Show everything logged on one day (default today), grouped by tracker, with ids. "
                        "Use to review a day, or before correcting entries.",
        "parameters": {"type": "object", "properties": {
            "date": {"type": "string", "description": "YYYY-MM-DD. Default today."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "search_logs",
        "description": "Search tracker entries (food, notes, titles, names, triggers, categories) for some "
                        "text, e.g. when did I last have pizza, or everything about a person.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
            "days":  {"type": "integer", "description": "Look back this many days. Default 30."},
            "limit": {"type": "integer", "description": "Max results, default 20, at most 100."},
        }, "required": ["query"]}}},

    {"type": "function", "function": {"name": "find_duplicate_logs",
        "description": "Report entries that look logged twice (identical entries on the same day). "
                        "Only reports; remove extras with delete_log / delete_expense.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "log_many",
        "description": "Log several entries in one call, e.g. to catch up on a day. Each entry is "
                        "{tool, args} with tool one of the log tools (log_meal, log_sleep, ...) and args "
                        "exactly as for that tool, including an optional date. All dates are checked "
                        "first: one bad date or shape and nothing is logged. At most 50 entries.",
        "parameters": {"type": "object", "properties": {
            "entries": {"type": "array", "items": {"type": "object", "properties": {
                "tool": {"type": "string", "enum": sorted(_BATCHABLE)},
                "args": {"type": "object"},
            }, "required": ["tool"]}},
        }, "required": ["entries"]}}},

    {"type": "function", "function": {"name": "get_spending_summary",
        "description": "Get a spending summary (total, by category, daily average) over a recent window.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "log_social_interaction",
        "description": "Log time spent connecting with other people - friends, family, partner, "
                        "colleagues - and how it felt, for tracking social wellbeing.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "with_who":     {"type": "string", "description": "e.g. 'best friend', 'family', 'coworkers'"},
            "quality":      {"type": "integer", "description": "1-10, how connecting/fulfilling it felt"},
            "duration_min": {"type": "integer"},
            "notes":        {"type": "string"},
        }, "required": ["with_who", "quality"]}}},

    {"type": "function", "function": {"name": "get_social_summary",
        "description": "Get a summary of social connection over a recent window - total time, "
                        "average quality, and whether it's trending up or down.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "log_substance",
        "description": "Log caffeine, alcohol, or another tracked substance - for spotting its "
                        "relationship to sleep, mood, and energy.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "substance": {"type": "string", "description": "e.g. caffeine, alcohol, nicotine"},
            "amount":    {"type": "number", "description": "e.g. cups, drinks, mg - whatever unit makes sense"},
            "unit":      {"type": "string", "description": "e.g. 'cups', 'drinks', 'mg'"},
            "notes":     {"type": "string"},
        }, "required": ["substance", "amount"]}}},

    {"type": "function", "function": {"name": "get_substance_summary",
        "description": "Get a summary of tracked substance use over a recent window, broken down "
                        "by substance, with daily averages.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_life_score",
        "description": "Get today's (or a recent day's) composite Life Score - a single 0-100 number "
                        "blending mood, sleep, hydration, stress (inverted), energy, and focus into "
                        "one at-a-glance health indicator, plus the trend over the last week.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Trend window in days. Default 7."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_achievements",
        "description": "Get earned and in-progress achievement badges (logging streaks, milestones "
                        "like '50 workouts logged') - use when the user asks about their streaks, "
                        "badges, achievements, or progress/milestones.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "log_reading",
        "description": "Log a reading/learning session - book, article, course, etc.",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "title":       {"type": "string", "description": "What was read/studied."},
            "minutes":     {"type": "integer"},
            "pages":       {"type": "integer"},
            "total_pages": {"type": "integer", "description": "Optional. The book's total page "
                                                                "count, if known - enables an "
                                                                "estimated finish date via "
                                                                "get_reading_pace."},
            "notes":       {"type": "string"},
        }, "required": ["title"]}}},

    {"type": "function", "function": {"name": "get_reading_summary",
        "description": "Get a reading/learning summary over a recent window - total time, pages, "
                        "and sessions.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "log_medication",
        "description": "Log that a medication or supplement dose was taken (or skipped).",
        "parameters": {"type": "object", "properties": {
            "date": dict(_ENTRY_DATE_PROP),
            "name":   {"type": "string"},
            "taken":  {"type": "boolean", "description": "Default true - set false to log a skipped/missed dose."},
            "notes":  {"type": "string"},
        }, "required": ["name"]}}},

    {"type": "function", "function": {"name": "get_medication_adherence",
        "description": "Get medication/supplement adherence (% of logged doses actually taken) over "
                        "a recent window, broken down by medication.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_recommendations",
        "description": "Get personalized, data-driven suggestions based on recent tracked patterns - "
                        "e.g. low-sleep or high-stress nudges, correlation-based insights, and "
                        "near-milestone habit streaks. Use when the user asks what they should do, "
                        "for advice, or for suggestions/recommendations based on their data.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 14."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_weather_correlation",
        "description": "Fetch historical weather for a location (via a free, keyless weather API) "
                        "and correlate temperature/precipitation against tracked metrics like mood, "
                        "energy, and sleep. Requires internet access. Use when the user asks whether "
                        "weather affects their mood/energy, or about seasonal patterns.",
        "parameters": {"type": "object", "properties": {
            "location": {"type": "string", "description": "City/place name, e.g. 'Istanbul' or 'Austin, TX'."},
            "days":     {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": ["location"]}}},

    {"type": "function", "function": {"name": "get_moon_correlation",
        "description": "Correlate lunar phase (computed locally, no network needed) against tracked "
                        "metrics like mood, energy, and sleep. Use when the user jokingly or "
                        "seriously asks if the moon/full moon affects their mood or sleep.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 90."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_sleep_debt",
        "description": "Get cumulative sleep debt - the shortfall between a target sleep duration "
                        "and what's actually been logged over a recent window. Use when the user "
                        "asks about sleep debt, whether they're behind on sleep, or how much extra "
                        "sleep they need.",
        "parameters": {"type": "object", "properties": {
            "days":         {"type": "integer", "description": "Lookback window. Default 14."},
            "target_hours": {"type": "number", "description": "Target nightly sleep. Default 8."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_suggested_bedtime",
        "description": "Suggest tonight's bedtime given a wake-up time, factoring in current sleep "
                        "debt (nudged earlier, gradually). Use when the user asks what time they "
                        "should go to bed, or for a bedtime recommendation.",
        "parameters": {"type": "object", "properties": {
            "wake_time":    {"type": "string", "description": "24h HH:MM, e.g. '07:00'."},
            "target_hours": {"type": "number", "description": "Target nightly sleep. Default 8."},
        }, "required": ["wake_time"]}}},

    {"type": "function", "function": {"name": "get_day_of_week_insights",
        "description": "Find which day of the week is best/worst for mood, energy, stress, "
                        "sleep, hydration, meeting_hours, or readiness. Use when the user asks "
                        "if certain days are better or worse for them, or 'what's my best day "
                        "of the week'.",
        "parameters": {"type": "object", "properties": {
            "days":   {"type": "integer", "description": "Lookback window. Default 90."},
            "metric": {"type": "string", "enum": ["mood", "energy", "stress", "sleep", "hydration",
                                                    "meeting_hours", "readiness"],
                       "description": "Limit to one metric. Omit to check all tracked metrics."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_habit_milestones",
        "description": "Show how many days remain until each active habit streak reaches its "
                        "next round-number milestone (7, 14, 30, 50, 100 days, etc.). Use when "
                        "the user asks how close they are to a habit milestone or streak goal.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_goal_deadlines",
        "description": "Show every goal that has a deadline set, sorted by urgency, including "
                        "overdue goals. Use when the user asks about upcoming or overdue goal "
                        "deadlines.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_logging_consistency",
        "description": "Show what percentage of recent days had at least one entry logged, "
                        "overall and per tracked metric. Use when the user asks how consistent "
                        "they've been with logging, or which trackers they've been neglecting.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_time_of_day_insights",
        "description": "Find which time of day (Morning, Afternoon, Evening, Night) is best/worst "
                        "for mood, energy, stress, sleep, hydration, meeting_hours, or readiness. "
                        "Use when the user asks if they feel different at certain times of day.",
        "parameters": {"type": "object", "properties": {
            "days":   {"type": "integer", "description": "Lookback window. Default 90."},
            "metric": {"type": "string", "enum": ["mood", "energy", "stress", "sleep", "hydration",
                                                    "meeting_hours", "readiness"],
                       "description": "Limit to one metric. Omit to check all tracked metrics."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_monthly_comparison",
        "description": "Compare this calendar month so far against the same span of days last "
                        "calendar month, for every tracked metric. Use when the user asks how "
                        "this month compares to last month.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_habit_pb_progress",
        "description": "Show how each habit's current streak compares to its personal-best "
                        "streak - new best, tied, or how many days away from tying it. Use when "
                        "the user asks about beating or tying a past habit streak record.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_workout_summary",
        "description": "Summarize recent workouts: total count, total/average duration, "
                        "breakdown by workout type, and the current daily workout streak. Use "
                        "when the user asks for a fitness recap or workout stats.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_meditation_summary",
        "description": "Summarize recent meditation sessions: total count, total/average "
                        "duration, and what percentage of days had a session. Use when the user "
                        "asks for a meditation recap or how consistent their practice has been.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_gratitude_recap",
        "description": "Summarize recent gratitude entries: total entries/items, the most "
                        "recurring words across them, and the most recent items. Use when the "
                        "user asks what they've been grateful for lately.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_meal_summary",
        "description": "Summarize recent meals: total count, average calories per meal and per "
                        "logged day, breakdown by meal time, and the most frequently logged "
                        "foods. Use when the user asks for a nutrition or eating recap.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_hydration_summary",
        "description": "Summarize recent hydration logging: average daily intake vs. goal, "
                        "how many logged days met the goal, and the current goal-met streak. "
                        "Use when the user asks how well they've been hitting their water goal.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_focus_summary",
        "description": "Summarize recent focus sessions: total count, total/average duration, "
                        "average quality, completion rate, total distractions, and the most "
                        "common task. Use when the user asks for a deep-work or productivity recap.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_dream_recap",
        "description": "Summarize recent dreams: total count, average vividness, the most common "
                        "tone, and any symbols or emotions that recur across multiple dreams. Use "
                        "when the user asks about recurring dream themes or patterns.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_stress_summary",
        "description": "Summarize recent stress logging: average score, whether stress is "
                        "trending better or worse within the window, high-stress day count, and "
                        "the most common triggers. Use when the user asks for a stress recap.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_habit_consistency",
        "description": "Show what percentage of check-ins for each habit were successful "
                        "(done outright or protected with a streak freeze), based on actual "
                        "per-check-in history rather than just the current streak counter. Use "
                        "when the user asks how consistent they've really been with a habit.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 90."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_habit_mood_impact",
        "description": "Compare average mood on days a given habit was completed versus days "
                        "it was missed. Use when the user asks whether a habit actually affects "
                        "their mood. Requires mood to have been logged on both completed and "
                        "missed check-in days to say anything meaningful.",
        "parameters": {"type": "object", "properties": {
            "habit_name": {"type": "string", "description": "The habit to check, e.g. 'meditation'."},
            "days":       {"type": "integer", "description": "Lookback window. Default 90."},
        }, "required": ["habit_name"]}}},

    {"type": "function", "function": {"name": "get_habit_overview",
        "description": "A single combined dashboard of habit milestones, personal bests, and "
                        "consistency - use when the user asks a general 'how are my habits "
                        "doing' question rather than one specific angle.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window for the consistency "
                                                          "section. Default 90."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_reading_pace",
        "description": "Show reading pace (pages/day) for a specific book, and an estimated "
                        "finish date if a total page count was ever logged for it. Use when the "
                        "user asks how fast they're reading a book or when they'll finish it.",
        "parameters": {"type": "object", "properties": {
            "title": {"type": "string", "description": "The book title, matching what was used "
                                                          "in log_reading."},
        }, "required": ["title"]}}},

    {"type": "function", "function": {"name": "get_spending_trends",
        "description": "Compare spending per category over a recent window against the equal-"
                        "length window before it - which categories are trending up or down. Use "
                        "when the user asks how their spending habits are changing.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_substance_sleep_impact",
        "description": "Compare average sleep hours on days a given substance was logged versus "
                        "days it wasn't. Use when the user asks whether something (caffeine, "
                        "alcohol, etc.) affects their sleep.",
        "parameters": {"type": "object", "properties": {
            "substance": {"type": "string", "description": "The substance to check, e.g. 'caffeine'."},
            "days":      {"type": "integer", "description": "Lookback window. Default 90."},
        }, "required": ["substance"]}}},

    {"type": "function", "function": {"name": "get_social_insights",
        "description": "Break down recent social interactions by who they were with: time spent, "
                        "average quality, and the most frequent contact. Use when the user asks "
                        "who they've been spending time with lately.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_social_mood_impact",
        "description": "Compare average mood on days with a logged social interaction versus "
                        "days without one. Use when the user asks whether socializing affects "
                        "their mood.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 90."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_medication_streak",
        "description": "Show the current and longest consecutive-day streak of taking a "
                        "specific medication or supplement. Use when the user asks how "
                        "consistently they've been taking something, beyond the overall "
                        "adherence percentage.",
        "parameters": {"type": "object", "properties": {
            "med_name": {"type": "string", "description": "The medication/supplement name, "
                                                             "matching what was used in "
                                                             "log_medication."},
        }, "required": ["med_name"]}}},

    {"type": "function", "function": {"name": "get_workout_mood_impact",
        "description": "Compare average mood on days a workout was logged versus days without "
                        "one. Use when the user asks whether exercising affects their mood.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 90."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "export_data",
        "description": "Export all logged data to a file - json (a complete backup of every "
                        "tracker and memory entry), csv (one row per day with core metrics, "
                        "spreadsheet-friendly), or markdown (one daily note per day, Obsidian/"
                        "Notion-compatible). Use when the user asks to export, download, or back "
                        "up their data.",
        "parameters": {"type": "object", "properties": {
            "format": {"type": "string", "enum": ["json", "csv", "markdown"],
                       "description": "Export format. Default 'json'."},
            "days":   {"type": "integer", "description": "For markdown only: limit to a recent "
                                                            "window instead of full history."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "backup_now",
        "description": "Write an immediate timestamped JSON backup of all data and rotate out "
                        "old backups beyond the keep count. Use when the user asks to back up "
                        "their data right now, distinct from export_data which is for taking "
                        "data elsewhere (e.g. a spreadsheet or Obsidian) rather than safekeeping.",
        "parameters": {"type": "object", "properties": {
            "keep": {"type": "integer", "description": "How many recent backups to retain. "
                                                          "Default 7."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_backup_status",
        "description": "Show the state of the user's backups: how many exist, when the newest was "
                        "taken, its size, and whether it is complete. Use when the user asks if their "
                        "data is backed up or when the last backup was. Restoring a backup is only "
                        "available from the command line, not from chat.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_reading_mood_impact",
        "description": "Compare average mood on days a reading session was logged versus days "
                        "without one. Use when the user asks whether reading affects their mood.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window. Default 90."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_insights_digest",
        "description": "Run every available same-day correlation check at once (workout, "
                        "social, and reading vs mood; each substance vs sleep; each habit vs "
                        "mood) and surface only the ones with a meaningful difference. Use when "
                        "the user asks a broad 'what stands out in my data' or 'tell me "
                        "something interesting' question, instead of calling each correlation "
                        "tool separately.",
        "parameters": {"type": "object", "properties": {
            "days":      {"type": "integer", "description": "Lookback window. Default 90."},
            "threshold": {"type": "number", "description": "Minimum absolute difference to "
                                                              "surface a finding. Default 1.0."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_nudges",
        "description": "Run the same deterministic anomaly and off-track-goal check the "
                        "scheduler uses for proactive notifications, on demand. Use when the "
                        "user asks if there's anything they should know about, or wants a "
                        "quick 'anything unusual lately' check without waiting for a scheduled "
                        "nudge.",
        "parameters": {"type": "object", "properties": {
            "window_days": {"type": "integer", "description": "Lookback window. Default 7."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_wrapped",
        "description": "A shareable-style recap of a period - average life score, mood, sleep, "
                        "stress, best day, and badges earned - the text version of the "
                        "hermes-life-os-wrapped image card. Use when the user asks for a "
                        "'wrapped', a recap, or a highlight reel of a week/month/year.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Period length in days. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_life_review",
        "description": "A deeper period review than get_wrapped - life score trend, best/"
                        "toughest day, correlation insights, a retrospective comparison against "
                        "the prior period, and badges earned - the text version of the "
                        "hermes-life-os-review HTML/PDF report. Use when the user asks for a "
                        "fuller review or retrospective, not just a quick recap.",
        "parameters": {"type": "object", "properties": {
            "days":         {"type": "integer", "description": "Period length in days. Default 90."},
            "compare_days": {"type": "integer", "description": "Retrospective comparison window. "
                                                                  "Default: same as days."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "save_log_template",
        "description": "Save a reusable shortcut for a specific log_* tool call with fixed "
                        "parameters, e.g. save 'usual breakfast' as log_meal with particular "
                        "food/calories, so it can be replayed later with use_log_template "
                        "instead of re-typing the same details. Only log_* tools can be saved "
                        "as templates.",
        "parameters": {"type": "object", "properties": {
            "template_name": {"type": "string", "description": "A short name for the template, "
                                                                  "e.g. 'usual breakfast'."},
            "tool_name":     {"type": "string", "description": "The log_* tool to save, e.g. 'log_meal'."},
            "params":        {"type": "object", "description": "The exact parameters to replay for "
                                                                  "that tool."},
        }, "required": ["template_name", "tool_name", "params"]}}},

    {"type": "function", "function": {"name": "use_log_template",
        "description": "Replay a previously saved log template by name - runs the saved log_* "
                        "tool call with its saved parameters. Use when the user references a "
                        "saved shortcut, e.g. 'log my usual breakfast'.",
        "parameters": {"type": "object", "properties": {
            "template_name": {"type": "string"},
        }, "required": ["template_name"]}}},

    {"type": "function", "function": {"name": "list_log_templates",
        "description": "List every saved log template and what it replays. Use when the user "
                        "asks what shortcuts they have saved.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "delete_log_template",
        "description": "Delete a saved log template by name.",
        "parameters": {"type": "object", "properties": {
            "template_name": {"type": "string"},
        }, "required": ["template_name"]}}},

    {"type": "function", "function": {"name": "get_on_this_day",
        "description": "Find memory entries logged on this same calendar day (month/day) in "
                        "previous years - a nostalgia lookup. Use when the user asks what they "
                        "were doing 'on this day', 'a year ago', 'last year around now', etc.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_daily_prompt",
        "description": "Get today's reflection/journaling prompt - a rotating daily question meant "
                        "to encourage deeper journaling beyond routine logging. Use when the user "
                        "asks for a reflection prompt, journal prompt, or something to think about.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "join_leaderboard",
        "description": "Opt the current profile into the household/team leaderboard (shares only "
                        "Life Score, logging streak, and achievement count with other profiles on "
                        "this install - nothing else). Use when the user asks to join, enable, or "
                        "opt into the leaderboard.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "leave_leaderboard",
        "description": "Opt the current profile out of the household/team leaderboard.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_leaderboard",
        "description": "Show the household/team leaderboard - ranked by average Life Score, with "
                        "logging streak and achievement count, for every profile that has opted in.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "Lookback window for Life Score. Default 7."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "list_habits",
        "description": "List every habit that's ever been created, regardless of current "
                        "streak - including brand-new habits with a 0-day streak, which don't "
                        "show up in get_habit_milestones/get_habit_pb_progress/the health "
                        "dashboard since those only cover habits with an active or past streak. "
                        "Use when the user asks what habits they have set up.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "delete_habit",
        "description": "Permanently delete a habit and its streak history. Use when the user "
                        "asks to remove, delete, or stop tracking a habit.",
        "parameters": {"type": "object", "properties": {
            "habit_name": {"type": "string"},
        }, "required": ["habit_name"]}}},

    {"type": "function", "function": {"name": "update_habit",
        "description": "Update habit streak (one check-in per day: repeating it the same day does not "
                        "add to the streak; a missed day in between restarts it; a date other than "
                        "today is only recorded, the streak is unchanged). Habits earn a 'streak freeze' every 7 days of streak "
                        "(banked, up to 3) - if a day is missed, set completed=false and "
                        "use_freeze=true to spend one and protect the streak instead of resetting it.",
        "parameters": {"type": "object", "properties": {
            "habit_name": {"type": "string"},
            "completed":  {"type": "boolean"},
            "use_freeze": {"type": "boolean", "description": "Only relevant when completed=false - "
                           "spend a banked streak freeze instead of resetting the streak to 0."},
            "date":       dict(_ENTRY_DATE_PROP),
        }, "required": ["habit_name", "completed"]}}},

    {"type": "function", "function": {"name": "update_goal",
        "description": "Create or update a goal. For goals that should track themselves "
                       "automatically from logged data (e.g. 'sleep 7+ hours', 'keep stress "
                       "under 4'), set metric/target/direction instead of a manual progress "
                       "number - progress will be computed from real logged averages. For "
                       "goals tied to a habit streak (e.g. 'meditate for a 30-day streak'), "
                       "set linked_habit/target_streak instead - progress will be computed "
                       "from that habit's actual current streak. A goal can be metric-linked, "
                       "habit-linked, or manually tracked, but not more than one of those at "
                       "once.",
        "parameters": {"type": "object", "properties": {
            "goal_name":   {"type": "string"},
            "progress":    {"type": "number", "description": "Manual progress 0-100. Ignored if metric or linked_habit is set."},
            "note":        {"type": "string"},
            "metric":      {"type": "string", "enum": ["mood", "energy", "stress", "sleep", "hydration"],
                            "description": "Set this to make the goal auto-track from logged data."},
            "target":      {"type": "number", "description": "Target value for the metric, e.g. 7 for '7 hours of sleep'."},
            "direction":   {"type": "string", "enum": ["at_least", "at_most"],
                            "description": "'at_least' for goals like sleep/mood/hydration, 'at_most' for goals like stress."},
            "window_days": {"type": "integer", "description": "How many recent days to average. Default 7."},
            "deadline":    {"type": "string", "description": "Optional deadline in YYYY-MM-DD format."},
            "linked_habit":  {"type": "string", "description": "Set this to make the goal auto-track a "
                                                                  "habit's streak, e.g. 'meditation'."},
            "target_streak": {"type": "integer", "description": "Streak length (days) that counts as "
                                                                   "100% for a habit-linked goal."},
        }, "required": ["goal_name"]}}},

    {"type": "function", "function": {"name": "check_goal_progress",
        "description": "Show current progress on every goal, refreshing auto-tracked goals from the latest logged data.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "delete_goal",
        "description": "Permanently delete a goal. Use when the user asks to remove, delete, "
                        "or abandon a goal.",
        "parameters": {"type": "object", "properties": {
            "goal_name": {"type": "string"},
        }, "required": ["goal_name"]}}},

    {"type": "function", "function": {"name": "compare_periods",
        "description": "Compare average mood/energy/stress/sleep/hydration between the last "
                       "N days and the N days before that (e.g. this week vs last week).",
        "parameters": {"type": "object", "properties": {
            "window_days": {"type": "integer", "description": "Size of each period in days. Default 7 (week vs week)."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "compare_before_after",
        "description": "Compare average mood/energy/stress/sleep/hydration before vs. after "
                       "a specific date - use this when the user asks whether something "
                       "(a new habit, a life change) actually made a difference, and they "
                       "give or imply a start date.",
        "parameters": {"type": "object", "properties": {
            "date": {"type": "string", "description": "The changepoint date, YYYY-MM-DD. Counted as part of the 'after' period."},
        }, "required": ["date"]}}},

    {"type": "function", "function": {"name": "check_anomalies",
        "description": "Find unusually high or low days (statistical outliers) in recent "
                       "mood/energy/stress/sleep/hydration data - e.g. 'today's stress was "
                       "way above your normal range'.",
        "parameters": {"type": "object", "properties": {
            "window_days": {"type": "integer", "description": "How many recent days to scan. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_period_summary",
        "description": "Summarize a specific past calendar period (e.g. 'how was I in "
                       "March?', 'summarize last month') - resolve the user's phrase to "
                       "concrete YYYY-MM-DD start/end dates yourself, then call this. "
                       "Returns average metrics for the period plus notable entries "
                       "(gratitude, dreams, notes).",
        "parameters": {"type": "object", "properties": {
            "start_date": {"type": "string", "description": "YYYY-MM-DD, inclusive."},
            "end_date":   {"type": "string", "description": "YYYY-MM-DD, inclusive."},
        }, "required": ["start_date", "end_date"]}}},

    {"type": "function", "function": {"name": "detect_patterns",
        "description": "Analyze all memory for trends across mood, energy, sleep, nutrition, stress, habits.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_correlation_insights",
        "description": "Deep-dive statistical correlation analysis (same-day AND lagged/predictive) "
                        "across tracked metrics (mood, energy, stress, sleep, hydration, etc.) over a "
                        "given window. Use this when the user explicitly asks about patterns, "
                        "correlations, or 'what predicts my mood/energy/sleep' - it's more detailed "
                        "than detect_patterns, which only summarizes the last 14 days at a high level.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "How many days of history to analyze. Default 30."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_health_dashboard",
        "description": "Get a full health dashboard for today.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_weekly_health_report",
        "description": "Get a comprehensive weekly health report.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "send_briefing",
        "description": "Deliver a formatted briefing to the user.",
        "parameters": {"type": "object", "properties": {
            "content": {"type": "string"},
            "type":    {"type": "string"},
        }, "required": ["content", "type"]}}},

    {"type": "function", "function": {"name": "save_profile",
        "description": "Save user profile.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string"}, "timezone": {"type": "string"},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_profile",
        "description": "Load full profile, habits, goals, memory stats.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {
        "name": "log_dream",
        "description": "Log a dream from this morning. Include content, emotions, symbols, tone and vividness.",
        "parameters": {"type": "object", "properties": {
            "date":      dict(_ENTRY_DATE_PROP),
            "content":   {"type": "string", "description": "What happened in the dream"},
            "emotions":  {"type": "array",  "items": {"type": "string"}, "description": "Emotions felt: anxiety, joy, fear, peace, etc."},
            "symbols":   {"type": "array",  "items": {"type": "string"}, "description": "Key symbols: flying, water, exam, chasing, etc."},
            "tone":      {"type": "string", "description": "Overall tone: positive/negative/neutral/mixed"},
            "vividness": {"type": "integer","description": "How vivid was it 1-10"},
        }, "required": ["content"]}}},

    {"type": "function", "function": {"name": "set_budget",
        "description": "Set (or update) a monthly spending limit for a category, e.g. groceries: 400. "
                        "Use get_budget_status to see progress against it later.",
        "parameters": {"type": "object", "properties": {
            "category": {"type": "string", "description": "Spending category, e.g. groceries, dining, transport."},
            "limit":    {"type": "number", "description": "Monthly limit for this category."},
            "alert_pct": {"type": "number",
                          "description": "Optional 1-100: warn in the proactive nudges once this much "
                                         "of the limit is used (default 80). 0 removes a custom value."},
        }, "required": ["category", "limit"]}}},

    {"type": "function", "function": {"name": "get_budget_status",
        "description": "Show how much of each monthly budget has been spent so far this calendar month, "
                        "compared against the limit set with set_budget. Flags categories that are over budget.",
        "parameters": {"type": "object", "properties": {
            "category": {"type": "string", "description": "Optional - limit to just this category."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "list_budgets",
        "description": "List every saved monthly budget and its limit (without spending data).",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "delete_budget",
        "description": "Delete the monthly budget set for a category.",
        "parameters": {"type": "object", "properties": {
            "category": {"type": "string"},
        }, "required": ["category"]}}},

    {"type": "function", "function": {"name": "create_reminder",
        "description": "Save a reminder the user wants, e.g. 'stretch' at '09:00' on certain days. "
                        "Timed reminders (a clock time like '09:00' or '9am') are delivered through the "
                        "notification channel while the scheduler is running; a reminder with no time is a "
                        "day-level note shown by get_todays_reminders.",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string", "description": "What to be reminded about."},
            "time": {"type": "string", "description": "Optional time hint, e.g. '09:00'."},
            "days": {"type": "array", "items": {"type": "string"},
                     "description": "Optional list of days (mon, tue, wed, thu, fri, sat, sun). "
                                    "Omit or leave empty for every day."},
            "date": {"type": "string",
                     "description": "Optional YYYY-MM-DD for a one-off reminder on that date only "
                                    "(days is then ignored)."},
        }, "required": ["text"]}}},

    {"type": "function", "function": {"name": "list_reminders",
        "description": "List every saved reminder.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "delete_reminder",
        "description": "Delete a saved reminder by its id (shown in list_reminders / create_reminder output).",
        "parameters": {"type": "object", "properties": {
            "reminder_id": {"type": "string"},
        }, "required": ["reminder_id"]}}},

    {"type": "function", "function": {"name": "update_reminder",
        "description": "Change an existing reminder's text, time and/or days (find the id with list_reminders). "
                        "Only the fields you pass are changed. Pass time as an empty string to remove the time, "
                        "or days as an empty list to make it every day.",
        "parameters": {"type": "object", "properties": {
            "reminder_id": {"type": "string"},
            "text": {"type": "string", "description": "New reminder text."},
            "time": {"type": "string", "description": "New time, e.g. '18:30' or '6:30pm'. Empty string clears it."},
            "days": {"type": "array", "items": {"type": "string"},
                     "description": "New days (mon..sun). Empty list means every day."},
            "date": {"type": "string",
                     "description": "New YYYY-MM-DD to make it a one-off on that date. Empty string "
                                    "removes the date so it recurs again."},
        }, "required": ["reminder_id"]}}},

    {"type": "function", "function": {"name": "pause_reminder",
        "description": "Temporarily stop a reminder from firing without deleting it (e.g. while on holiday).",
        "parameters": {"type": "object", "properties": {
            "reminder_id": {"type": "string"},
        }, "required": ["reminder_id"]}}},

    {"type": "function", "function": {"name": "resume_reminder",
        "description": "Turn a paused reminder back on.",
        "parameters": {"type": "object", "properties": {
            "reminder_id": {"type": "string"},
        }, "required": ["reminder_id"]}}},

    {"type": "function", "function": {"name": "remind_me_in",
        "description": "Set a one-off reminder for a number of minutes from now, e.g. 'remind me in 20 "
                        "minutes to check the oven'. Delivered through the notification channel while "
                        "the scheduler is running. Use create_reminder for recurring or dated reminders.",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string", "description": "What to be reminded about."},
            "minutes": {"type": "integer", "description": "Minutes from now, 1 to 1440 (24 hours)."},
        }, "required": ["text", "minutes"]}}},

    {"type": "function", "function": {"name": "snooze_reminder",
        "description": "Delay a reminder so it fires again in a few minutes (default 10) instead of "
                        "at its normal time. Find the id with list_reminders or get_todays_reminders.",
        "parameters": {"type": "object", "properties": {
            "reminder_id": {"type": "string"},
            "minutes": {"type": "integer", "description": "Minutes from now, 1 to 1440. Default 10."},
        }, "required": ["reminder_id"]}}},

    {"type": "function", "function": {"name": "clear_past_reminders",
        "description": "Delete one-off (dated) reminders whose date has already passed. Recurring and "
                        "upcoming reminders are kept.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_todays_reminders",
        "description": "List the active reminders that apply today, in time order (timed ones first, then "
                        "day-level notes). Paused reminders are left out.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "get_budget_forecast",
        "description": "Forecast month-end spending for each budget from this month's pace so far, and say how "
                        "much can still be spent per remaining day to stay within the limit. Flags budgets "
                        "already over or on pace to be exceeded.",
        "parameters": {"type": "object", "properties": {
            "category": {"type": "string", "description": "Optional - limit to just this category."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_budget_history",
        "description": "Show how each budgeted category did over the last few completed months (spent per "
                        "month, how many months went over), measured against the current limits.",
        "parameters": {"type": "object", "properties": {
            "months": {"type": "integer", "description": "How many completed months to look back (default 3, max 24)."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "run_health_check",
        "description": "Run a read-only health check of the user's data: unreadable or corrupt files, "
                        "wrong encryption passphrase, damaged memory entries, backup freshness, and "
                        "reminders or budgets that are misconfigured. Use when the user asks whether "
                        "their data is OK, or when something seems to be missing.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},

    {"type": "function", "function": {"name": "suggest_budgets",
        "description": "Suggest a monthly limit for each spending category that has no budget yet, based on "
                        "the average of the last few completed months plus a small buffer. Use when the user "
                        "asks what their budgets should be or wants help getting started with budgets.",
        "parameters": {"type": "object", "properties": {
            "months": {"type": "integer", "description": "How many completed months to average (default 3, max 24)."},
            "buffer_pct": {"type": "number", "description": "Extra headroom added to the average, 0-100 (default 10)."},
        }, "required": []}}},

    {"type": "function", "function": {"name": "get_unbudgeted_spending",
        "description": "Show this month's spending in categories that have no budget set, so money going "
                        "outside the plan is visible.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
]

# ---------------------------------------------------------------------------
# Plugins - merged into TOOLS at import time. See demo/plugins.py for the
# plugin API and docs/PLUGINS.md for a walkthrough. A broken plugin is
# skipped (never crashes startup) and reported in PLUGIN_LOAD_ERRORS, which
# demo_life_os.py surfaces once at startup.
# ---------------------------------------------------------------------------
TOOLS = TOOLS + PLANNER_SCHEMAS  # tasks, body, subscriptions, people, agenda, lists, savings, symptoms, notes, income, debts, countdowns, supplies, time blocks, okrs, recipes, trips, search, closing, repair hints, chores, expiry dates, routines, gift ideas, decisions, week ahead, trash, recommendation ledger, backup pins, priorities, plan my day, life wheel, library, calendar export, inbox, weekly review, flashcards, net worth, projects, waiting for, experiments, tripwires, workload forecast, life timeline, estimate accuracy, time budgets, quick add, task batching, buy waiting list, belongings, time capsules, subscription value, stale tasks, wins journal, energy audit, what to do now, skills and practice, year in review, intentions, playbook, shared expenses, meetings, close the day, life list, vehicle log, home meters, pet care, home inventory, investments, event planning, job search, checklists, writing projects, time tracking and invoices, strength training
_BUILT_IN_TOOL_NAMES = {t["function"]["name"] for t in TOOLS}
PLUGIN_TOOLS, PLUGIN_DISPATCHERS, PLUGIN_LOAD_ERRORS = _plugins.load_plugins(
    built_in_names=_BUILT_IN_TOOL_NAMES
)
TOOLS = TOOLS + PLUGIN_TOOLS


def reload_plugins() -> None:
    """Re-scans the plugins directory and rebuilds TOOLS/PLUGIN_DISPATCHERS
    in place - mainly for tests and for long-running processes (bots, the
    local API, the scheduler) that want to pick up a newly-dropped plugin
    file without a full restart. Safe to call at any time; a failed reload
    leaves the previous plugin set in place... actually, to keep this
    simple and predictable it always fully replaces the plugin set (even
    with zero plugins) so `python demo/plugins.py` output and the running
    process never disagree about what's currently loaded."""
    global TOOLS, PLUGIN_TOOLS, PLUGIN_DISPATCHERS, PLUGIN_LOAD_ERRORS
    core_tools = [t for t in TOOLS if t["function"]["name"] in _BUILT_IN_TOOL_NAMES]
    PLUGIN_TOOLS, PLUGIN_DISPATCHERS, PLUGIN_LOAD_ERRORS = _plugins.load_plugins(
        built_in_names=_BUILT_IN_TOOL_NAMES
    )
    TOOLS = core_tools + PLUGIN_TOOLS
