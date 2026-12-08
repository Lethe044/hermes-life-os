"""
Hermes Life OS - tool schemas for the planner modules
=======================================================
Pure data: the schemas of the tools that live in tasks.py, body.py,
subscriptions.py, people.py, agenda.py, lists.py, savings.py,
symptoms.py, notes.py, income.py, debts.py, countdowns.py,
supplies.py, timeblocks.py, okrs.py, recipes.py, trips.py, finder.py, closing.py,
repair_hints.py, chores.py, expiries.py, routines.py, gifts.py, decisions.py, weekahead.py,
trash.py, recledger.py, priorities.py, planday.py, wheel.py, library.py, calendar_export.py, inbox.py, weekly_review.py, flashcards.py, networth.py, projects.py, waiting.py, experiments.py, tripwires.py, workload.py, timeline.py, estimates.py, timebudgets.py, quickadd.py, batching.py,
wishes.py, belongings.py, capsules.py, subvalue.py, staletasks.py,
wins.py, energyaudit.py, nexttask.py, skills.py,
yearreview.py, intentions.py, playbook.py, groups.py, meetings.py,
shutdown.py, lifelist.py, vehicles.py, meters.py,
pets.py, inventory.py,
investments.py, events.py, jobsearch.py, checklists.py, writing.py, timetracking.py, strength.py and (the pin tools) backup.py, plus the tool name -> module map
tools.py uses to dispatch them. Kept apart from those modules so that
importing tools.py never imports (and never binds to) the storage layer of
modules that only matter when one of their tools is actually called.
"""

from __future__ import annotations

from typing import Any, Dict, List

# The `date` property of every tool that can log for a past day (tools.py uses the same text).
ENTRY_DATE_PROP = {
    "type": "string",
    "description": "Optional. The day this happened as YYYY-MM-DD, to log something afterwards "
                   "(e.g. yesterday's lunch). Defaults to today. Future dates and dates more than "
                   "365 days back are rejected.",
}


def _tool(name: str, description: str, properties: Dict[str, Any], required: List[str]) -> Dict[str, Any]:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}}


_TASK_REF = {"type": "string", "description": "The task's id (from list_tasks) or some words from its text."}

TASK_SCHEMAS = [
    _tool("add_task", "Add a to-do. Due can be YYYY-MM-DD, today, tomorrow, in 3 days or a weekday name. "
                      "A repeating task (daily, weekdays, weekly, monthly) creates its next occurrence when completed.",
          {"text": {"type": "string"},
           "due": {"type": "string", "description": "Optional due date."},
           "priority": {"type": "string", "enum": ["high", "normal", "low"]},
           "tags": {"type": "array", "items": {"type": "string"}},
           "repeat": {"type": "string", "enum": ["daily", "weekdays", "weekly", "monthly"]},
           "notes": {"type": "string"},
           "minutes": {"type": "integer", "description": "Optional effort estimate, 5-480 minutes; plan_my_day uses it."}},
          ["text"]),
    _tool("list_tasks", "List to-dos, most urgent first (overdue, then by due date and priority).",
          {"status": {"type": "string", "enum": ["open", "done", "all"], "description": "Default open."},
           "tag": {"type": "string"},
           "due_within": {"type": "integer", "description": "Only open tasks due within this many days (overdue included)."},
           "limit": {"type": "integer", "description": "Default 30, at most 200."}}, []),
    _tool("complete_task", "Mark a to-do done (by id or words from its text).", {"task": _TASK_REF}, ["task"]),
    _tool("update_task", "Change a to-do: text, due ('' clears), priority, tags, repeat ('' clears), notes, "
                         "minutes (effort estimate) or done=false to reopen it.",
          {"task": _TASK_REF, "fields": {"type": "object", "description": "Only the fields to change."}},
          ["task", "fields"]),
    _tool("delete_task", "Delete a to-do.", {"task": _TASK_REF}, ["task"]),
    _tool("get_task_summary", "Counts of open, overdue, due today and due this week tasks, and how many "
                              "were finished recently.", {}, []),
    _tool("clear_done_tasks", "Delete finished to-dos (all, or only those finished more than N days ago).",
          {"older_than_days": {"type": "integer", "description": "Default 0 = all finished tasks."}}, []),
]

BODY_SCHEMAS = [
    _tool("log_body_metric", "Log a body measurement: weight, body_fat, waist, hips, resting_hr, blood_pressure "
                             "(value = systolic, diastolic = the bottom number), blood_glucose, temperature, spo2. "
                             "Units such as lb, in, mmol/L or F are converted for analysis.",
          {"metric": {"type": "string", "enum": ["weight", "body_fat", "waist", "hips", "resting_hr",
                                                 "blood_pressure", "blood_glucose", "temperature", "spo2"]},
           "value": {"type": "number"},
           "unit": {"type": "string", "description": "Optional, e.g. lb, kg, in, cm, mmol/L, F."},
           "diastolic": {"type": "number", "description": "Blood pressure only."},
           "notes": {"type": "string"},
           "date": dict(ENTRY_DATE_PROP)}, ["metric", "value"]),
    _tool("get_body_trend", "Trend of a body metric over recent days (latest, average, range, change, rate per "
                            "week, progress to a target). With no metric, shows the latest reading of each.",
          {"metric": {"type": "string"}, "days": {"type": "integer", "description": "Default 30."}}, []),
    _tool("set_body_goal", "Set (or clear) a target for a body metric, e.g. weight 75 kg. Progress and an estimated "
                           "date are shown by get_body_trend.",
          {"metric": {"type": "string"}, "target": {"type": "number"}, "unit": {"type": "string"},
           "clear": {"type": "boolean", "description": "true removes the target."}}, ["metric"]),
]

_SUB_REF = {"type": "string", "description": "The subscription's id or name."}

SUBSCRIPTION_SCHEMAS = [
    _tool("add_subscription", "Track a recurring payment (streaming, gym, insurance...). next_date defaults to one "
                              "cycle from today.",
          {"name": {"type": "string"}, "amount": {"type": "number"},
           "cycle": {"type": "string", "enum": ["weekly", "monthly", "quarterly", "yearly"]},
           "next_date": {"type": "string", "description": "Next renewal, YYYY-MM-DD."},
           "category": {"type": "string"}, "notes": {"type": "string"}}, ["name", "amount"]),
    _tool("list_subscriptions", "List subscriptions with their monthly cost and next renewal.",
          {"include_cancelled": {"type": "boolean"}}, []),
    _tool("update_subscription", "Change a subscription: name, amount, cycle, next_date, category, notes.",
          {"subscription": _SUB_REF, "fields": {"type": "object"}}, ["subscription", "fields"]),
    _tool("cancel_subscription", "Mark a subscription cancelled (kept for history, dropped from totals).",
          {"subscription": _SUB_REF}, ["subscription"]),
    _tool("resume_subscription", "Reactivate a cancelled subscription.",
          {"subscription": _SUB_REF, "next_date": {"type": "string"}}, ["subscription"]),
    _tool("delete_subscription", "Delete a subscription entirely.", {"subscription": _SUB_REF}, ["subscription"]),
    _tool("get_subscription_summary", "Total subscription cost per month and per year, by category, the biggest "
                                      "ones, and renewals coming up.",
          {"days": {"type": "integer", "description": "Renewal window, default 14."}}, []),
    _tool("pay_subscription", "Record that a subscription was just paid: logs an expense in its category and moves "
                              "the next renewal one cycle on.",
          {"subscription": _SUB_REF,
           "log_expense": {"type": "boolean", "description": "Default true. false only moves the date."}},
          ["subscription"]),
]

_PERSON_REF = {"type": "string", "description": "The person's name (or part of it) or id."}

PEOPLE_SCHEMAS = [
    _tool("add_person", "Save someone you want to stay in touch with: optional birthday (MM-DD or YYYY-MM-DD) and "
                        "how often to be in touch (days).",
          {"name": {"type": "string"}, "birthday": {"type": "string"},
           "keep_in_touch_days": {"type": "integer"}, "notes": {"type": "string"}}, ["name"]),
    _tool("list_people", "List saved people with last contact and upcoming birthdays.", {}, []),
    _tool("get_person", "Details and recent contact history of one person.", {"person": _PERSON_REF}, ["person"]),
    _tool("update_person", "Change a person: name, birthday ('' clears), keep_in_touch_days (0 clears), notes.",
          {"person": _PERSON_REF, "fields": {"type": "object"}}, ["person", "fields"]),
    _tool("delete_person", "Remove a person and their contact history.", {"person": _PERSON_REF}, ["person"]),
    _tool("log_contact", "Record that you were in touch with someone (call, message, visit).",
          {"person": _PERSON_REF, "date": {"type": "string", "description": "YYYY-MM-DD, default today."},
           "note": {"type": "string"}}, ["person"]),
    _tool("get_people_due", "Who you are overdue to contact, and birthdays coming up.",
          {"days": {"type": "integer", "description": "Birthday window, default 30."}}, []),
]

AGENDA_SCHEMAS = [
    _tool("get_today_agenda", "Everything that needs attention today in one place: tasks due or overdue, "
                              "reminders, subscription renewals, birthdays and overdue contacts, habit streaks "
                              "that need a check-in, and budget alerts. Use for 'what do I have today?' or "
                              "'plan my day'.", {}, []),
]

_LIST_PROP = {"type": "string", "description": "List name, default 'shopping'."}
_ITEM_REF = {"type": "string", "description": "An item's id or some words from its text."}
_ITEMS_REF = {"type": "array", "items": {"type": "string"}, "description": "Several item names or ids."}

LIST_SCHEMAS = [
    _tool("add_list_items", "Add one or more items to a named checklist (default 'shopping'): items can be a "
                            "comma-separated text or a list. Items already open on the list are skipped.",
          {"items": {"type": "array", "items": {"type": "string"},
                     "description": "Items to add (a comma-separated string also works)."},
           "list": _LIST_PROP,
           "quantity": {"type": "string", "description": "Only when adding a single item, e.g. '2 kg'."}},
          ["items"]),
    _tool("get_list", "Show one checklist: what is still to get and what is ticked.", {"list": _LIST_PROP}, []),
    _tool("get_lists", "Overview of all checklists with their open and ticked counts.", {}, []),
    _tool("check_list_item", "Tick off (or untick with checked=false) one or more list items.",
          {"item": _ITEM_REF, "items": _ITEMS_REF, "list": _LIST_PROP,
           "checked": {"type": "boolean", "description": "Default true."}}, []),
    _tool("remove_list_items", "Remove one or more items from a list.",
          {"item": _ITEM_REF, "items": _ITEMS_REF, "list": _LIST_PROP}, []),
    _tool("clear_checked_items", "Remove all ticked items from a list (or from every list if none is named).",
          {"list": {"type": "string"}}, []),
    _tool("delete_list", "Delete a whole checklist with all its items.", {"list": {"type": "string"}}, ["list"]),
]

_GOAL_REF = {"type": "string", "description": "The savings goal's name (or part of it) or id."}

SAVINGS_SCHEMAS = [
    _tool("add_savings_goal", "Start a savings goal with a target amount and an optional deadline and starting "
                              "balance. Amounts have no currency.",
          {"name": {"type": "string"}, "target": {"type": "number"},
           "deadline": {"type": "string", "description": "Optional, YYYY-MM-DD."},
           "saved": {"type": "number", "description": "Optional amount already saved."},
           "notes": {"type": "string"}}, ["name", "target"]),
    _tool("contribute_to_savings", "Add money to a savings goal, or take some out with a negative amount.",
          {"goal": _GOAL_REF, "amount": {"type": "number"}, "note": {"type": "string"},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today. Not in the future."}}, ["goal", "amount"]),
    _tool("get_savings", "Progress of all savings goals, or one in detail (pace, estimated finish, what to put "
                         "aside per month to meet the deadline).", {"goal": _GOAL_REF}, []),
    _tool("update_savings_goal", "Change a savings goal: name, target, deadline ('' clears) or notes.",
          {"goal": _GOAL_REF, "fields": {"type": "object"}}, ["goal", "fields"]),
    _tool("delete_savings_goal", "Delete a savings goal and its history.", {"goal": _GOAL_REF}, ["goal"]),
]

SYMPTOM_SCHEMAS = [
    _tool("log_symptom", "Log a recurring symptom such as a headache, back pain or heartburn with a severity "
                         "from 1 to 10, optional duration, suspected triggers and notes. A personal log, not a "
                         "diagnosis.",
          {"symptom": {"type": "string"}, "severity": {"type": "integer", "description": "1 (mild) to 10 (worst)."},
           "duration_minutes": {"type": "integer"},
           "triggers": {"type": "array", "items": {"type": "string"},
                        "description": "Suspected triggers, e.g. stress, coffee, bad sleep."},
           "time": {"type": "string", "description": "Optional HH:MM."}, "notes": {"type": "string"},
           "date": dict(ENTRY_DATE_PROP)}, ["symptom", "severity"]),
    _tool("get_symptom_summary", "How often and how badly symptoms occurred: counts, average severity, days since "
                                 "the last one, common triggers, trend, worst weekday and sleep before symptom days.",
          {"days": {"type": "integer", "description": "Window, 1-365, default 30."},
           "symptom": {"type": "string", "description": "Only this symptom."}}, []),
    _tool("get_symptom_triggers", "Compare the days a symptom happened with the days it did not, using what was "
                                  "logged elsewhere: the sleep and stress before it, water, caffeine, alcohol, "
                                  "workouts and the weekday, and how often each suspected trigger you named came "
                                  "up. Shows patterns in your own data, not causes or medical advice.",
          {"symptom": {"type": "string", "description": "The symptom, e.g. migraine. Default: the most frequent."},
           "days": {"type": "integer", "description": "Window, 14-365, default 90."}}, []),
]

_NOTE_REF = {"type": "string", "description": "The note's id or some words from its text."}

NOTE_SCHEMAS = [
    _tool("add_note", "Save a quick note or idea with optional tags, and optionally pin it.",
          {"text": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}},
           "pinned": {"type": "boolean"}}, ["text"]),
    _tool("list_notes", "List notes, pinned first then newest, optionally for one tag or only pinned ones.",
          {"tag": {"type": "string"}, "pinned": {"type": "boolean"},
           "limit": {"type": "integer", "description": "Default 20, at most 100."}}, []),
    _tool("search_notes", "Find notes containing all the given words in their text or tags.",
          {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
    _tool("update_note", "Change a note: text, tags or pinned.",
          {"note": _NOTE_REF, "fields": {"type": "object"}}, ["note", "fields"]),
    _tool("delete_note", "Delete a note.", {"note": _NOTE_REF}, ["note"]),
]

INCOME_SCHEMAS = [
    _tool("log_income", "Log money coming in (salary, refund, side job). Amounts have no currency. Mirrors "
                        "log_expense; can be backdated.",
          {"amount": {"type": "number"}, "source": {"type": "string", "description": "e.g. salary, freelance."},
           "notes": {"type": "string"}, "date": dict(ENTRY_DATE_PROP)}, ["amount"]),
    _tool("get_cash_flow", "Income vs spending per month: net, share of income kept (savings rate), average "
                           "net and income sources.",
          {"months": {"type": "integer", "description": "Calendar months including this one, 1-24, default 3."}}, []),
]

_DEBT_REF = {"type": "string", "description": "The debt's id or the other person's name."}

DEBT_SCHEMAS = [
    _tool("add_debt", "Record money you owe someone (direction 'owe') or that someone owes you (direction 'owed').",
          {"who": {"type": "string"}, "amount": {"type": "number"},
           "direction": {"type": "string", "enum": ["owe", "owed"],
                         "description": "'owe' = you owe them, 'owed' = they owe you."},
           "due": {"type": "string", "description": "Optional, YYYY-MM-DD."}, "notes": {"type": "string"}},
          ["who", "amount", "direction"]),
    _tool("record_debt_payment", "Record a (partial) payment on a debt. Cannot exceed what is still open.",
          {"debt": _DEBT_REF, "amount": {"type": "number"}, "note": {"type": "string"},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today. Not in the future."}},
          ["debt", "amount"]),
    _tool("get_debts", "What you owe and what you are owed, with due dates and overdue flags.",
          {"include_settled": {"type": "boolean", "description": "Also show fully paid debts. Default false."}}, []),
    _tool("update_debt", "Change a debt: who, amount, due ('' clears) or notes.",
          {"debt": _DEBT_REF, "fields": {"type": "object"}}, ["debt", "fields"]),
    _tool("delete_debt", "Delete a debt and its payments.", {"debt": _DEBT_REF}, ["debt"]),
]

_COUNTDOWN_REF = {"type": "string", "description": "The countdown's name (or part of it) or id."}

COUNTDOWN_SCHEMAS = [
    _tool("add_countdown", "Count the days until (or since) an event, e.g. a holiday, an exam or quitting "
                           "something. A yearly countdown always points at its next anniversary.",
          {"name": {"type": "string"}, "date": {"type": "string", "description": "YYYY-MM-DD, past dates allowed."},
           "repeat": {"type": "string", "enum": ["yearly"]}, "notes": {"type": "string"}}, ["name", "date"]),
    _tool("get_countdowns", "All countdowns: upcoming first, then days since for past ones.",
          {"include_past": {"type": "boolean", "description": "Default true."}}, []),
    _tool("update_countdown", "Change a countdown: name, date, repeat ('' clears) or notes.",
          {"countdown": _COUNTDOWN_REF, "fields": {"type": "object"}}, ["countdown", "fields"]),
    _tool("delete_countdown", "Delete a countdown.", {"countdown": _COUNTDOWN_REF}, ["countdown"]),
]

_SUPPLY_REF = {"type": "string", "description": "The supply's name (or part of it) or id."}

SUPPLY_SCHEMAS = [
    _tool("add_supply", "Track something that runs out (pills, contact lenses, pet food): how many you have and "
                        "how many you use per day. Hermes works out how many are left and when it runs out.",
          {"name": {"type": "string"}, "quantity": {"type": "number", "description": "How many you have."},
           "per_day": {"type": "number", "description": "How many you use per day."},
           "unit": {"type": "string", "description": "e.g. pills."},
           "as_of": {"type": "string", "description": "Day of the count, YYYY-MM-DD, default today."},
           "notes": {"type": "string"}}, ["name", "quantity", "per_day"]),
    _tool("refill_supply", "Record a refill: adds to what is left (mode 'add', default) or sets the count today "
                           "(mode 'set').",
          {"supply": _SUPPLY_REF, "quantity": {"type": "number"},
           "mode": {"type": "string", "enum": ["add", "set"]}}, ["supply", "quantity"]),
    _tool("get_supplies", "How many of each supply are left and when each runs out, soonest first.", {}, []),
    _tool("update_supply", "Change a supply: name, per_day, unit or notes (use refill_supply for the count).",
          {"supply": _SUPPLY_REF, "fields": {"type": "object"}}, ["supply", "fields"]),
    _tool("delete_supply", "Stop tracking a supply.", {"supply": _SUPPLY_REF}, ["supply"]),
]

_BLOCK_REF = {"type": "string", "description": "The block's id or some words from its title."}
_BLOCK_DATE = {"type": "string", "description": "Optional day (YYYY-MM-DD, today, tomorrow or a weekday) to narrow "
                                                 "down a title that repeats on several days."}

TIMEBLOCK_SCHEMAS = [
    _tool("add_time_block", "Plan a block of time in a day (for example deep work 09:00-10:30). Blocks on one day "
                            "cannot overlap. Give an end time or duration_minutes. A task can be linked, which "
                            "also supplies the title.",
          {"title": {"type": "string"}, "start": {"type": "string", "description": "HH:MM or 2:30pm."},
           "end": {"type": "string", "description": "HH:MM (24:00 allowed)."},
           "duration_minutes": {"type": "integer", "description": "Instead of end, 5 to 960."},
           "date": {"type": "string", "description": "YYYY-MM-DD, today, tomorrow, in 3 days or a weekday; default today."},
           "category": {"type": "string", "description": "e.g. work, study, exercise. Default general."},
           "task": {"type": "string", "description": "Optional open task (id or words) to link."},
           "notes": {"type": "string"}}, ["start"]),
    _tool("get_day_plan", "The plan of one day in time order with the free gaps between blocks, how much is planned "
                          "and done, and what is happening now or next.",
          {"date": {"type": "string", "description": "Default today."}}, []),
    _tool("update_time_block", "Change a block: title, date, start, end, category, notes or done.",
          {"block": _BLOCK_REF, "fields": {"type": "object", "description": "Only the fields to change."},
           "date": _BLOCK_DATE}, ["block", "fields"]),
    _tool("delete_time_block", "Delete a time block.", {"block": _BLOCK_REF, "date": _BLOCK_DATE}, ["block"]),
    _tool("finish_time_block", "Mark a block done, and optionally complete the task it is linked to.",
          {"block": _BLOCK_REF, "complete_task": {"type": "boolean"}, "date": _BLOCK_DATE}, ["block"]),
    _tool("find_free_time", "Find free slots of a given length between 07:00 and 22:00 (up to five, soonest first), "
                            "today onwards or on a given day, optionally over several days.",
          {"duration_minutes": {"type": "integer"}, "date": {"type": "string", "description": "First day, default today."},
           "days": {"type": "integer", "description": "How many days to search, 1-14, default 1."},
           "earliest": {"type": "string", "description": "HH:MM, default 07:00."},
           "latest": {"type": "string", "description": "HH:MM, default 22:00."}}, ["duration_minutes"]),
    _tool("schedule_task", "Put an open task into the first free slot (on a given day, or in the next 7 days) as a "
                           "time block linked to the task.",
          {"task": {"type": "string", "description": "The task's id or some words from its text."},
           "duration_minutes": {"type": "integer", "description": "Default 60."},
           "date": {"type": "string", "description": "Only this day; default: the next 7 days."},
           "earliest": {"type": "string"}, "latest": {"type": "string"}, "category": {"type": "string"}}, ["task"]),
    _tool("get_time_allocation", "Where the planned time went over the last days: hours per category, how much of it "
                                 "was marked done.",
          {"days": {"type": "integer", "description": "1-90, default 7."}}, []),
]

_OBJECTIVE_REF = {"type": "string", "description": "The objective's id or some words from its name."}
_KR_REF = {"type": "string", "description": "The key result's id or some words from its name."}

OKR_SCHEMAS = [
    _tool("add_objective", "Set an objective for a period with measurable key results, e.g. 'Get fit' for this "
                           "quarter with 'run 100 km' and 'weight 85 -> 80'. Progress is compared with the time "
                           "that has passed.",
          {"name": {"type": "string"},
           "period": {"type": "string", "description": "week, month, quarter (default), year, 2026-Q4, 2026-10 or 2026."},
           "start": {"type": "string", "description": "YYYY-MM-DD, instead of period (needs end)."},
           "end": {"type": "string", "description": "YYYY-MM-DD."}, "notes": {"type": "string"},
           "key_results": {"type": "array", "description": "Up to 8: {name, target, start_value, unit}.",
                           "items": {"type": "object", "properties": {
                               "name": {"type": "string"}, "target": {"type": "number"},
                               "start_value": {"type": "number", "description": "Default 0."},
                               "unit": {"type": "string"}}, "required": ["name", "target"]}}}, ["name"]),
    _tool("add_key_result", "Add a measurable key result to an objective (a target below the start means 'go down').",
          {"objective": _OBJECTIVE_REF, "name": {"type": "string"}, "target": {"type": "number"},
           "start_value": {"type": "number", "description": "Default 0."}, "unit": {"type": "string"}},
          ["objective", "name", "target"]),
    _tool("record_key_result", "Record progress on a key result: the new total (value) or the change (add, may be "
                               "negative). The key result may be left out when the objective has only one.",
          {"objective": _OBJECTIVE_REF, "key_result": _KR_REF, "value": {"type": "number"},
           "add": {"type": "number"}}, ["objective"]),
    _tool("get_okrs", "Objectives with progress, expected progress and whether you are on track. With an objective, "
                      "its key results and their history.",
          {"status": {"type": "string", "enum": ["active", "done", "dropped", "all"], "description": "Default active."},
           "objective": _OBJECTIVE_REF}, []),
    _tool("update_okr", "Change an objective (name, notes, start, end, status active/done/dropped) or, with "
                        "key_result, one of its key results (name, target, start_value, unit, current).",
          {"objective": _OBJECTIVE_REF, "key_result": _KR_REF, "fields": {"type": "object"}}, ["objective", "fields"]),
    _tool("delete_okr", "Delete an objective with its key results, or only one key result.",
          {"objective": _OBJECTIVE_REF, "key_result": _KR_REF}, ["objective"]),
]

_RECIPE_REF = {"type": "string", "description": "The recipe's id or some words from its name."}
_SLOT = {"type": "string", "enum": ["breakfast", "lunch", "dinner", "snack"]}

RECIPE_SCHEMAS = [
    _tool("add_recipe", "Save a recipe: ingredients like '200 g flour' or '2 eggs', steps, servings, tags, calories "
                        "per serving and minutes.",
          {"name": {"type": "string"},
           "ingredients": {"type": "array", "items": {"type": "string"},
                           "description": "e.g. ['200 g flour', '2 eggs', 'salt'] (or objects {name, quantity, unit})."},
           "steps": {"type": "array", "items": {"type": "string"}},
           "servings": {"type": "integer", "description": "How many it makes, default 2."},
           "tags": {"type": "array", "items": {"type": "string"}},
           "calories_per_serving": {"type": "integer"}, "minutes": {"type": "integer"}, "notes": {"type": "string"}},
          ["name", "ingredients"]),
    _tool("get_recipes", "List recipes, optionally for one tag or words in the name or ingredients.",
          {"tag": {"type": "string"}, "query": {"type": "string"}, "limit": {"type": "integer"}}, []),
    _tool("get_recipe", "Show a recipe, optionally scaled to a number of servings.",
          {"recipe": _RECIPE_REF, "servings": {"type": "integer"}}, ["recipe"]),
    _tool("update_recipe", "Change a recipe: name, servings, ingredients (replaces them), steps, tags, calories, "
                           "minutes or notes.",
          {"recipe": _RECIPE_REF, "fields": {"type": "object"}}, ["recipe", "fields"]),
    _tool("delete_recipe", "Delete a recipe (planned meals that used it stay as plain text).",
          {"recipe": _RECIPE_REF}, ["recipe"]),
    _tool("suggest_recipes", "Suggest what to cook next: recipes never cooked or cooked longest ago, optionally for "
                             "one tag or within a time limit.",
          {"tag": {"type": "string"}, "max_minutes": {"type": "integer"}, "limit": {"type": "integer"}}, []),
    _tool("plan_meal", "Plan a meal for a slot of a day: a recipe or plain text such as 'leftovers', optionally "
                       "repeated on following days (meal prep).",
          {"slot": _SLOT, "date": {"type": "string", "description": "YYYY-MM-DD, today, tomorrow or a weekday; default today."},
           "recipe": _RECIPE_REF, "text": {"type": "string", "description": "Instead of a recipe."},
           "servings": {"type": "integer", "description": "Default: the recipe's servings."},
           "repeat_days": {"type": "integer", "description": "Plan it on this many consecutive days, 1-14."}},
          ["slot"]),
    _tool("get_meal_plan", "The meal plan for the coming days, with calories where known.",
          {"date": {"type": "string", "description": "First day, default today."},
           "days": {"type": "integer", "description": "1-31, default 7."}}, []),
    _tool("clear_meals", "Remove planned meals: one by id, or every meal of a day (optionally one slot).",
          {"meal": {"type": "string", "description": "A planned meal's id."},
           "date": {"type": "string"}, "slot": _SLOT}, []),
    _tool("log_planned_meal", "Log a planned meal as eaten in the nutrition log (and count its recipe as cooked). "
                              "Only for meals of today or earlier.",
          {"meal": {"type": "string", "description": "The planned meal's id or words from its name or slot."},
           "date": {"type": "string", "description": "The day of the meal, default today."},
           "portions": {"type": "number", "description": "How many servings YOU ate, default 1 (0.25 to 20)."}},
          ["meal"]),
    _tool("shopping_from_plan", "Add everything the planned recipes need to a list (default: shopping). Quantities "
                                "are added up and scaled to the planned servings; items already on the list stay as "
                                "they are.",
          {"date": {"type": "string", "description": "First day, default today."},
           "days": {"type": "integer", "description": "1-31, default 7."},
           "list": {"type": "string", "description": "List name, default 'shopping'."},
           "include_eaten": {"type": "boolean"},
           "skip": {"type": "array", "items": {"type": "string"},
                    "description": "Ingredients you already have, e.g. salt, water."}}, []),
]

_TRIP_REF = {"type": "string", "description": "The trip's id or some words from its name or destination."}

TRIP_SCHEMAS = [
    _tool("add_trip", "Plan a trip with dates, destination, an optional budget and a packing list that can start "
                      "from templates (basic, documents, flight, city, beach, hiking, winter, business).",
          {"name": {"type": "string"}, "start": {"type": "string", "description": "YYYY-MM-DD, tomorrow, in 3 weeks or a weekday."},
           "end": {"type": "string", "description": "Last day; default: a one-day trip."},
           "destination": {"type": "string"}, "budget": {"type": "number"}, "notes": {"type": "string"},
           "template": {"type": "array", "items": {"type": "string"}, "description": "Packing templates to start from."}},
          ["name", "start"]),
    _tool("get_trips", "Ongoing and upcoming trips with the countdown and packing progress.",
          {"include_past": {"type": "boolean"}}, []),
    _tool("get_trip", "One trip in full: dates, budget per day, what is still to pack and the itinerary.",
          {"trip": _TRIP_REF}, ["trip"]),
    _tool("update_trip", "Change a trip: name, destination, start, end, budget ('' clears) or notes.",
          {"trip": _TRIP_REF, "fields": {"type": "object"}}, ["trip", "fields"]),
    _tool("delete_trip", "Delete a trip with its packing list and itinerary.", {"trip": _TRIP_REF}, ["trip"]),
    _tool("add_packing_items", "Add items to a trip's packing list: your own and/or a template.",
          {"trip": _TRIP_REF, "items": {"type": "array", "items": {"type": "string"}},
           "template": {"type": "array", "items": {"type": "string"},
                        "description": "basic, documents, flight, city, beach, hiking, winter, business."}}, ["trip"]),
    _tool("pack_items", "Tick items as packed (or untick with packed=false), by id or words; 'all' for every item.",
          {"trip": _TRIP_REF, "items": {"type": "array", "items": {"type": "string"}},
           "packed": {"type": "boolean", "description": "Default true."}}, ["trip", "items"]),
    _tool("remove_packing_items", "Remove items from a trip's packing list ('all' for every item).",
          {"trip": _TRIP_REF, "items": {"type": "array", "items": {"type": "string"}}}, ["trip", "items"]),
    _tool("add_itinerary_item", "Add something to a trip's day-by-day plan (a flight, a booking, a visit).",
          {"trip": _TRIP_REF, "text": {"type": "string"}, "date": {"type": "string", "description": "A day of the trip."},
           "time": {"type": "string", "description": "Optional HH:MM."}}, ["trip", "text", "date"]),
    _tool("remove_itinerary_item", "Remove an itinerary item (its id or words from its text).",
          {"trip": _TRIP_REF, "item": {"type": "string"}}, ["trip", "item"]),
]

_CHORE_REF = {"type": "string", "description": "The chore's name (or part of it) or id."}

CHORE_SCHEMAS = [
    _tool("add_chore", "Add something that repeats on a schedule: watering plants, changing a filter, a car service. "
                       "The next due date counts from the day it was last done.",
          {"name": {"type": "string"},
           "every": {"type": "string", "description": "daily, weekly, biweekly, monthly, quarterly, yearly, 'every 10 days', "
                                                       "'every 3 months' (a number alone means days)."},
           "start": {"type": "string", "description": "First due date, default today. YYYY-MM-DD, tomorrow, in 3 days or a weekday."},
           "notes": {"type": "string"}}, ["name", "every"]),
    _tool("complete_chore", "Mark a chore done (today unless a date is given); the next one is due one interval later.",
          {"chore": _CHORE_REF, "date": {"type": "string", "description": "YYYY-MM-DD, yesterday or today. Not in the future."}},
          ["chore"]),
    _tool("get_chores", "Chores with their next due date, overdue ones first.",
          {"filter": {"type": "string", "enum": ["all", "due"], "description": "due = overdue or due within 7 days."}}, []),
    _tool("update_chore", "Change a chore: name, every, start, last_done ('' clears) or notes.",
          {"chore": _CHORE_REF, "fields": {"type": "object"}}, ["chore", "fields"]),
    _tool("delete_chore", "Delete a chore.", {"chore": _CHORE_REF}, ["chore"]),
]

_EXPIRY_REF = {"type": "string", "description": "The item's name (or part of it) or id."}

EXPIRY_SCHEMAS = [
    _tool("add_expiry", "Track something that expires on a date (passport, driving licence, insurance, warranty, "
                        "membership) so you are reminded in time.",
          {"name": {"type": "string"}, "date": {"type": "string", "description": "Last valid day, YYYY-MM-DD."},
           "remind_days": {"type": "integer", "description": "Start reminding this many days before, 1-365, default 30."},
           "category": {"type": "string", "enum": ["document", "insurance", "license", "warranty", "membership", "other"]},
           "notes": {"type": "string"}}, ["name", "date"]),
    _tool("get_expiries", "Everything with an expiry date, earliest first, with what is expired or expiring soon.",
          {"filter": {"type": "string", "enum": ["all", "soon"], "description": "soon = expired or inside its reminder window."}}, []),
    _tool("renew_expiry", "Record a renewal: give the new expiry date, or a number of months to add to the current one "
                          "(counted from today when it already expired).",
          {"item": _EXPIRY_REF, "new_date": {"type": "string", "description": "YYYY-MM-DD."},
           "extend_months": {"type": "integer", "description": "1-120."}}, ["item"]),
    _tool("update_expiry", "Change an expiry date entry: name, date, remind_days, category or notes.",
          {"item": _EXPIRY_REF, "fields": {"type": "object"}}, ["item", "fields"]),
    _tool("delete_expiry", "Delete an expiry date entry.", {"item": _EXPIRY_REF}, ["item"]),
]

_ROUTINE_REF = {"type": "string", "description": "The routine's name (or part of it) or id."}

ROUTINE_SCHEMAS = [
    _tool("add_routine", "Create a routine: a named checklist you repeat (morning routine, evening shutdown). Steps are "
                         "ticked per day and the streak of fully done days is tracked.",
          {"name": {"type": "string"}, "steps": {"type": "array", "items": {"type": "string"}},
           "days": {"type": "string", "description": "daily (default), weekdays, weekends or names such as 'mon, wed, fri'."}},
          ["name", "steps"]),
    _tool("get_routines", "All routines with today's progress and streak; give a routine to see its steps.",
          {"routine": _ROUTINE_REF}, []),
    _tool("check_routine_step", "Tick (or untick with undo) one step of a routine for today, or 'all' steps. A date up "
                                "to 7 days back is allowed.",
          {"routine": _ROUTINE_REF, "step": {"type": "string", "description": "The step's id, some words from it, or 'all'."},
           "undo": {"type": "boolean"}, "date": {"type": "string", "description": "YYYY-MM-DD, default today."}},
          ["routine", "step"]),
    _tool("update_routine", "Change a routine: name, days or steps (the full new list; unchanged steps keep their ticks).",
          {"routine": _ROUTINE_REF, "fields": {"type": "object"}}, ["routine", "fields"]),
    _tool("delete_routine", "Delete a routine and its history.", {"routine": _ROUTINE_REF}, ["routine"]),
]

_GIFT_REF = {"type": "string", "description": "The gift idea's id or some words from it."}

GIFT_SCHEMAS = [
    _tool("add_gift_idea", "Save a gift idea for a person (a name from your people list gets their birthday linked).",
          {"person": {"type": "string"}, "idea": {"type": "string"}, "price": {"type": "number"},
           "occasion": {"type": "string", "description": "e.g. birthday, wedding."},
           "status": {"type": "string", "enum": ["idea", "bought", "given"]}, "notes": {"type": "string"}},
          ["person", "idea"]),
    _tool("get_gift_ideas", "Gift ideas grouped by person, with what was bought or given and the birthdays coming up "
                            "with no gift bought yet.",
          {"person": {"type": "string"}, "status": {"type": "string", "enum": ["idea", "bought", "given"]}}, []),
    _tool("update_gift_idea", "Change a gift idea: person, idea, price, occasion, status (idea, bought, given) or notes.",
          {"gift": _GIFT_REF, "fields": {"type": "object"}}, ["gift", "fields"]),
    _tool("delete_gift_idea", "Delete a gift idea.", {"gift": _GIFT_REF}, ["gift"]),
]

_DECISION_REF = {"type": "string", "description": "The decision's id or some words from its title."}

DECISION_SCHEMAS = [
    _tool("add_decision", "Write down a decision: the options, what you chose and why, what you expect and how "
                          "confident you are. A review date (default in 30 days) is set so you can check how it went.",
          {"title": {"type": "string"}, "options": {"type": "array", "items": {"type": "string"}},
           "choice": {"type": "string"}, "reasoning": {"type": "string"}, "expected": {"type": "string"},
           "confidence": {"type": "integer", "description": "1-10."},
           "review": {"type": "string", "description": "YYYY-MM-DD, in 3 weeks or a weekday. Default in 30 days."}},
          ["title"]),
    _tool("get_decisions", "Decisions: open (default), due for review, reviewed (with how confidence compared with "
                           "outcomes) or all.",
          {"status": {"type": "string", "enum": ["open", "due", "reviewed", "all"]}}, []),
    _tool("review_decision", "Record how a decision turned out, rated 1 (bad) to 5 (great), and what you learned.",
          {"decision": _DECISION_REF, "outcome": {"type": "string"}, "rating": {"type": "integer", "description": "1-5."},
           "lessons": {"type": "string"}}, ["decision", "outcome", "rating"]),
    _tool("update_decision", "Change a decision: title, options, choice, reasoning, expected, confidence, review, "
                             "outcome or lessons.",
          {"decision": _DECISION_REF, "fields": {"type": "object"}}, ["decision", "fields"]),
    _tool("delete_decision", "Delete a decision.", {"decision": _DECISION_REF}, ["decision"]),
]

WEEKAHEAD_SCHEMAS = [
    _tool("get_week_ahead", "One calendar of everything with a date in the coming days: due tasks, time blocks, planned "
                            "meals, birthdays, renewals, debts, countdowns, chores, expiry dates, trips and decisions to "
                            "review. Overdue items first. Use for 'what is coming up this week'.",
          {"days": {"type": "integer", "description": "1-14, default 7."}}, []),
]

_TRASH_REF = {"type": "string", "description": "The deleted item's id (from get_trash) or some words from its name."}

TRASH_SCHEMAS = [
    _tool("get_trash", "What was deleted from the planner in the last 30 days (tasks, notes, people, subscriptions, "
                       "savings goals, debts, countdowns, supplies, time blocks, objectives, recipes, planned meals, trips, "
                       "chores, expiry dates, routines, gift ideas, decisions and list items), newest first. Use when "
                       "something was deleted by mistake.",
          {"kind": {"type": "string", "description": "Only one kind, e.g. task, note, person, recipe."}}, []),
    _tool("restore_deleted", "Put a deleted item back where it was (all items of a clear or list deletion come back "
                             "together). Does not undo a recipe's unlinking from the meal plan.",
          {"item": _TRASH_REF}, ["item"]),
    _tool("empty_trash", "Permanently remove deleted items: one item, everything older than N days, or the whole trash. "
                         "This cannot be undone, so only use it when the user asked for it.",
          {"item": _TRASH_REF, "older_than_days": {"type": "integer", "description": "0-30."}}, []),
]

RECLEDGER_SCHEMAS = [
    _tool("get_recommendation_history", "The ledger of recommendations given so far: when each first appeared, how often, "
                                        "and whether it was followed or skipped, with how sleep, hydration or stress moved "
                                        "after a followed one.",
          {"status": {"type": "string", "enum": ["open", "followed", "skipped", "expired", "all"], "description": "Default open."}}, []),
    _tool("mark_recommendation", "Record what you did about a recommendation: followed, skipped or open again, with an optional note.",
          {"recommendation": {"type": "string", "description": "Its id or some words from its text."},
           "status": {"type": "string", "enum": ["followed", "skipped", "open"]}, "note": {"type": "string"}},
          ["recommendation", "status"]),
]

BACKUP_PIN_SCHEMAS = [
    _tool("pin_backup", "Keep a backup for good: rotation never deletes a pinned backup and it does not count towards the "
                        "keep limit. At most 10 can be pinned. Use before a big clean-up.",
          {"backup": {"type": "string", "description": "'latest' (default) or part of a backup file name."}}, []),
    _tool("unpin_backup", "Let a pinned backup rotate away again like the others.",
          {"backup": {"type": "string", "description": "'latest' (default) or part of a backup file name."}}, []),
]

SEARCH_SCHEMAS = [
    _tool("search_everything", "Search all your planner data at once (tasks, notes, lists, people, subscriptions, "
                               "savings, debts, countdowns, supplies, symptoms, recipes, meal plan, trips, objectives, "
                               "time blocks, chores, expiry dates, routines, gift ideas, decisions, priorities, library, inbox, weekly reviews, flashcards, accounts, projects, waiting items, experiments, tripwires, time budgets, the buy waiting list, belongings, time capsule titles, wins, energy ratings, skills, year reviews, intentions, principles, shared expense groups, meetings, the life list, day notes, vehicles, meters, pets, the home inventory, investments, events, job applications, checklists, writing projects, clients and invoices, lift sessions, reminders, habits, goals) for some words. Results are grouped by area "
                               "with ids you can use in the matching tools. For things you logged, use search_logs.",
          {"query": {"type": "string"},
           "areas": {"type": "array", "items": {"type": "string"}, "description": "Only these areas, e.g. notes, tasks."},
           "limit": {"type": "integer", "description": "Per area, 1-20, default 5."}}, ["query"]),
]

CLOSING_SCHEMAS = [
    _tool("get_closing_summary", "A wrap-up of the day (or the week): what got done, what was logged, spending and "
                                 "income, habits and what is left open, then a preview of tomorrow (or next week). "
                                 "Use for 'close my day' or 'weekly review'.",
          {"period": {"type": "string", "enum": ["day", "week"], "description": "Default day."}}, []),
]

_PRIORITY_REF = {"type": "string", "description": "The priority's id or some words from it."}

PRIORITY_SCHEMAS = [
    _tool("add_priority", "Pick one of today's (at most three) priorities: free text, or an open task whose completion "
                          "then follows the priority.",
          {"text": {"type": "string"}, "task": {"type": "string", "description": "An open task's id or words."},
           "date": {"type": "string", "description": "Default today."}}, []),
    _tool("get_priorities", "The day's priorities, how many are done and the streak of days with all of them done.",
          {"date": {"type": "string", "description": "Default today."}}, []),
    _tool("complete_priority", "Mark a priority done (its linked task is completed too).", {"priority": _PRIORITY_REF},
          ["priority"]),
    _tool("carry_over_priorities", "Copy the unfinished priorities of an earlier day (yesterday by default) to today.",
          {"from_date": {"type": "string"}, "date": {"type": "string", "description": "Target day, default today."}}, []),
    _tool("delete_priority", "Delete a priority.", {"priority": _PRIORITY_REF}, ["priority"]),
]

PLANDAY_SCHEMAS = [
    _tool("plan_my_day", "Fit the day's priorities and overdue or due tasks into the free gaps of the day plan, using each "
                         "task's minutes estimate. Shows a proposal by default; apply=true saves it as time blocks.",
          {"date": {"type": "string", "description": "Default today."},
           "apply": {"type": "boolean", "description": "Save the proposal as time blocks. Default false."},
           "max_tasks": {"type": "integer", "description": "1-10, default 5."},
           "default_minutes": {"type": "integer", "description": "Length for tasks without an estimate, default 30."}}, []),
]

WHEEL_SCHEMAS = [
    _tool("log_life_wheel", "Rate areas of your life from 1 to 10 (health, career, money, relationships, growth, fun, "
                            "environment, purpose). Logging again on the same day merges into that day's check-in.",
          {"scores": {"type": "object", "description": "For example {\"health\": 7, \"money\": 4}."},
           "note": {"type": "string"}}, ["scores"]),
    _tool("get_life_wheel", "The latest life wheel as bars, the change since the previous check-in and the lowest areas.",
          {"history": {"type": "boolean", "description": "Also list earlier check-ins."}}, []),
    _tool("delete_wheel_checkin", "Delete a life wheel check-in by id or date.",
          {"checkin": {"type": "string", "description": "The check-in's id or YYYY-MM-DD date."}}, ["checkin"]),
]

_LIBRARY_REF = {"type": "string", "description": "The item's id or some words from its title."}
_LIBRARY_KINDS = ["book", "movie", "show", "game", "podcast", "course", "other"]
_LIBRARY_STATUSES = ["want", "doing", "done", "dropped"]

LIBRARY_SCHEMAS = [
    _tool("add_library_item", "Add something to read, watch, play or learn to your library backlog.",
          {"title": {"type": "string"}, "kind": {"type": "string", "enum": _LIBRARY_KINDS, "description": "Default book."},
           "creator": {"type": "string", "description": "Author, director, studio or host."},
           "status": {"type": "string", "enum": _LIBRARY_STATUSES, "description": "Default want."},
           "notes": {"type": "string"}}, ["title"]),
    _tool("get_library", "List the library, items in progress first. Filter by status and kind.",
          {"status": {"type": "string", "enum": _LIBRARY_STATUSES}, "kind": {"type": "string", "enum": _LIBRARY_KINDS}}, []),
    _tool("update_library_item", "Change an item: title, kind, creator, status, progress (0-100), rating (1-5) or notes.",
          {"item": _LIBRARY_REF, "fields": {"type": "object"}}, ["item", "fields"]),
    _tool("finish_library_item", "Mark an item done, optionally with a 1-5 rating and a note.",
          {"item": _LIBRARY_REF, "rating": {"type": "integer", "description": "1-5."}, "notes": {"type": "string"}},
          ["item"]),
    _tool("suggest_library_item", "What to pick up next: something already in progress, else what has waited longest.",
          {"kind": {"type": "string", "enum": _LIBRARY_KINDS}}, []),
    _tool("get_library_stats", "Counts by status, what you finished this year by kind, average rating and favourites.",
          {"year": {"type": "integer"}}, []),
    _tool("delete_library_item", "Delete a library item.", {"item": _LIBRARY_REF}, ["item"]),
]

CALENDAR_SCHEMAS = [
    _tool("export_calendar", "Write an .ics calendar file (time blocks, task due dates, birthdays, countdowns, trips, expiry "
                             "dates, chores, renewals, decision reviews, vehicle services, pet care, loans due back, time "
                             "capsules, waiting list decisions, events, job follow-ups, checklists, writing deadlines, "
                             "invoices) that Google, Apple and Outlook calendars can import.",
          {"days": {"type": "integer", "description": "How far ahead, 1-1100, default 365."},
           "sections": {"type": "array", "items": {"type": "string", "enum": ["blocks", "tasks", "birthdays", "countdowns",
                                                                                "trips", "expiries", "chores", "renewals",
                                                                                "decisions", "services", "pets", "loans", "capsules", "wishes",
                                                                                "events", "jobs", "checklists", "writing", "invoices"]},
                        "description": "Default: all."}}, []),
]

_INBOX_REF = {"type": "string", "description": "The inbox item's id or some words from it."}

INBOX_SCHEMAS = [
    _tool("add_to_inbox", "Capture anything that crossed your mind without deciding what it is. Sort it later with "
                          "process_inbox_item.", {"text": {"type": "string"}, "source": {"type": "string"}}, ["text"]),
    _tool("get_inbox", "Everything waiting in the inbox, oldest first, with its age.", {}, []),
    _tool("process_inbox_item", "Turn an inbox item into a task, note, library item or today's priority (it then leaves "
                                "the inbox).",
          {"item": _INBOX_REF, "as": {"type": "string", "enum": ["task", "note", "library", "priority"]},
           "due": {"type": "string", "description": "Task due date, or the day of a priority."},
           "priority": {"type": "string", "enum": ["high", "normal", "low"]},
           "tags": {"type": "array", "items": {"type": "string"}},
           "minutes": {"type": "integer", "description": "Task effort estimate."},
           "kind": {"type": "string", "enum": ["book", "movie", "show", "game", "podcast", "course", "other"]}},
          ["item", "as"]),
    _tool("delete_inbox_item", "Drop an inbox item without keeping it.", {"item": _INBOX_REF}, ["item"]),
]

REVIEW_SCHEMAS = [
    _tool("start_weekly_review", "Begin the weekly review: the facts of the last seven days (tasks, priorities, time "
                                 "blocks, overdue, inbox, life wheel) and three questions to answer.", {}, []),
    _tool("save_weekly_review", "Save this week's review: wins, lessons, up to five focus items for next week and a 1-5 "
                                "rating. create_tasks=true turns the focus items into tasks due next Monday.",
          {"wins": {"type": "string"}, "lessons": {"type": "string"},
           "focus": {"type": "array", "items": {"type": "string"}},
           "rating": {"type": "integer", "description": "1-5."}, "create_tasks": {"type": "boolean"}}, []),
    _tool("get_weekly_reviews", "Past weekly reviews, newest first.",
          {"limit": {"type": "integer", "description": "1-52, default 5."}}, []),
    _tool("delete_weekly_review", "Delete a weekly review by id or the Monday date of its week.",
          {"review": {"type": "string"}}, ["review"]),
]

FLASHCARD_SCHEMAS = [
    _tool("add_flashcards", "Add one or more flashcards (spaced repetition, Leitner boxes) to a deck.",
          {"cards": {"type": "array", "items": {"type": "object", "properties": {"front": {"type": "string"},
                                                                                  "back": {"type": "string"}}},
                     "description": "Up to 50 cards as {front, back}."},
           "deck": {"type": "string", "description": "Default general."}}, ["cards"]),
    _tool("review_flashcards", "Show the next due flashcard (front only). Think of the answer, then reveal_flashcard.",
          {"deck": {"type": "string"}}, []),
    _tool("reveal_flashcard", "Show the back of a flashcard.", {"card": {"type": "string", "description": "Card id."}},
          ["card"]),
    _tool("answer_flashcard", "Record whether you knew a due card: correct moves it up a box (back after 1, 3, 7, 16, 35 "
                              "days), wrong sends it to box 1 for tomorrow.",
          {"card": {"type": "string", "description": "Card id."}, "correct": {"type": "boolean"}}, ["card", "correct"]),
    _tool("get_flashcard_stats", "Cards per deck and box, how many are due, mastered and your accuracy.", {}, []),
    _tool("delete_flashcard", "Delete a flashcard.", {"card": {"type": "string", "description": "Card id or front."}},
          ["card"]),
]

NETWORTH_SCHEMAS = [
    _tool("set_account_balance", "Record the balance of an account you own (asset) or owe (liability). A new name creates "
                                 "the account and needs a kind; liabilities are entered as positive amounts.",
          {"name": {"type": "string"}, "balance": {"type": "number"},
           "kind": {"type": "string", "enum": ["asset", "liability"]},
           "category": {"type": "string", "description": "For example cash, savings, investments, property, loan."}},
          ["name", "balance"]),
    _tool("get_net_worth", "Net worth today (assets minus liabilities), the change since the previous update and every "
                           "account.", {}, []),
    _tool("get_net_worth_trend", "Net worth at the end of each of the last months, as a small bar chart.",
          {"months": {"type": "integer", "description": "2-36, default 6."}}, []),
    _tool("delete_account", "Delete an account and its history.", {"account": {"type": "string"}}, ["account"]),
]

_PROJECT_REF = {"type": "string", "description": "The project's id or some words from its name."}
_WAIT_REF = {"type": "string", "description": "The waiting item's id or some words from it."}

PROJECT_SCHEMAS = [
    _tool("add_project", "Create a project: an outcome that needs several tasks. The tasks that carry its tag belong to it.",
          {"name": {"type": "string"}, "outcome": {"type": "string", "description": "What done looks like."},
           "due": {"type": "string"}, "tag": {"type": "string", "description": "One word, default from the name."},
           "notes": {"type": "string"}}, ["name"]),
    _tool("get_projects", "Projects with progress, next action flags (overdue, no next action). Filter by status.",
          {"status": {"type": "string", "enum": ["active", "paused", "done"]}}, []),
    _tool("get_project", "One project in detail: outcome, progress and the next action.", {"project": _PROJECT_REF},
          ["project"]),
    _tool("update_project", "Change a project: name, outcome, status (active, paused, done), due or notes.",
          {"project": _PROJECT_REF, "fields": {"type": "object"}}, ["project", "fields"]),
    _tool("add_project_task", "Add a task to a project (it gets the project's tag).",
          {"project": _PROJECT_REF, "text": {"type": "string"}, "due": {"type": "string"},
           "priority": {"type": "string", "enum": ["high", "normal", "low"]}, "minutes": {"type": "integer"}},
          ["project", "text"]),
    _tool("delete_project", "Delete a project (its tasks stay).", {"project": _PROJECT_REF}, ["project"]),
]

WAITING_SCHEMAS = [
    _tool("add_waiting", "Track something you are waiting for from someone, with a follow-up date (a week out by default).",
          {"what": {"type": "string"}, "who": {"type": "string"}, "follow_up": {"type": "string"},
           "notes": {"type": "string"}}, ["what"]),
    _tool("get_waiting", "Everything you are still waiting for, the earliest follow-up first.", {}, []),
    _tool("chase_waiting", "Record that you followed up and set the next follow-up date.",
          {"item": _WAIT_REF, "days": {"type": "integer", "description": "Days until the next follow-up, default 7."}},
          ["item"]),
    _tool("resolve_waiting", "Mark a waiting item as received.", {"item": _WAIT_REF}, ["item"]),
    _tool("delete_waiting", "Delete a waiting item.", {"item": _WAIT_REF}, ["item"]),
]

_EXP_REF = {"type": "string", "description": "The experiment's id or some words from its name."}
_METRIC_ENUM = ["mood", "energy", "stress", "sleep", "hydration", "meeting_hours", "readiness", "spending",
                "social_quality", "caffeine", "reading_min"]

EXPERIMENT_SCHEMAS = [
    _tool("start_experiment", "Start a personal experiment: change one thing for some days and see whether a logged metric "
                              "moves compared with the days before. Only one running experiment per metric.",
          {"name": {"type": "string"}, "metric": {"type": "string", "enum": _METRIC_ENUM},
           "change": {"type": "string", "description": "What you will do differently."},
           "days": {"type": "integer", "description": "Length, 3 to 60, default 14."},
           "baseline_days": {"type": "integer", "description": "Days before the start to compare with, default 14."},
           "start": {"type": "string", "description": "Default today; YYYY-MM-DD, tomorrow or a weekday."}},
          ["name", "metric"]),
    _tool("get_experiments", "All experiments with their current verdict. Filter by status.",
          {"status": {"type": "string", "enum": ["running", "done"]}}, []),
    _tool("get_experiment", "One experiment in detail: averages before and during, the change, effect size and verdict.",
          {"experiment": _EXP_REF}, ["experiment"]),
    _tool("conclude_experiment", "Close an experiment and keep its result, optionally with a decision (keep, drop, unsure).",
          {"experiment": _EXP_REF, "decision": {"type": "string", "enum": ["keep", "drop", "unsure"]}}, ["experiment"]),
    _tool("delete_experiment", "Delete an experiment.", {"experiment": _EXP_REF}, ["experiment"]),
    _tool("suggest_experiment", "Suggest experiments worth running, from the correlations in your own logged data "
                                "(only changes you can act on, in the direction that should help).",
          {"limit": {"type": "integer", "description": "1 to 10, default 3."}}, []),
]

TRIPWIRE_SCHEMAS = [
    _tool("add_tripwire", "A rule that speaks up in the agenda and nudges when a metric holds above or below a threshold "
                          "for some days in a row. Metrics: logged ones (mood, sleep, stress, ...) or live counts "
                          "(overdue_tasks, open_tasks, inbox_items, overdue_follow_ups).",
          {"name": {"type": "string"},
           "metric": {"type": "string", "enum": _METRIC_ENUM + ["overdue_tasks", "open_tasks", "inbox_items", "overdue_follow_ups", "overloaded_days"]},
           "condition": {"type": "string", "enum": ["above", "below"]}, "threshold": {"type": "number"},
           "days": {"type": "integer", "description": "Days in a row, 1 to 30, default 3 (live counts use the current value)."},
           "message": {"type": "string", "description": "What to tell yourself when it trips."},
           "task": {"type": "string", "description": "A task for act_on_tripwires to create once when it trips."}},
          ["name", "metric", "condition", "threshold"]),
    _tool("get_tripwires", "Every tripwire with its state: tripped, ok or no data.", {}, []),
    _tool("act_on_tripwires", "Create the follow-up tasks of tripped tripwires (due today, skipped when an open task with the "
                              "same text exists). apply=false only shows what would be created.",
          {"apply": {"type": "boolean", "description": "Default true."}}, []),
    _tool("delete_tripwire", "Delete a tripwire.", {"tripwire": {"type": "string", "description": "Its id or some words from its name."}},
          ["tripwire"]),
]

QUICKADD_SCHEMAS = [
    _tool("quick_add", "Add a task from one line typed naturally: 'call Sam tomorrow #work !high ~30m', 'water plants every "
                       "week', 'send invoice by fri ~15m'. Picks out the due date, #tags, !priority, ~estimate and repeat.",
          {"line": {"type": "string"}, "preview": {"type": "boolean", "description": "Show how it is understood without saving."}},
          ["line"]),
]

BATCH_SCHEMAS = [
    _tool("batch_tasks", "Group open tasks by tag into batches (two or more tasks sharing a tag) with the time they would "
                         "take together. With tag and apply=true, block one time slot for the whole batch.",
          {"tag": {"type": "string"}, "apply": {"type": "boolean"}, "date": {"type": "string", "description": "Default today."}},
          []),
]

WORKLOAD_SCHEMAS = [
    _tool("get_workload_forecast", "Look ahead: minutes of work due each day against the free time in the day plan. "
                                   "Marks overloaded days and suggests which tasks to move. Read-only.",
          {"days": {"type": "integer", "description": "How many days ahead, 1 to 30, default 14."},
           "calibrate": {"type": "boolean", "description": "Scale estimates by how long finished tasks really took "
                                                          "(default: automatic once enough focus sessions match finished tasks)."}}, []),
    _tool("check_capacity", "Does a new piece of work fit? Checks the room left before a deadline after the work already due.",
          {"minutes": {"type": "integer", "description": "How long it will take, 5 to 2400."},
           "by": {"type": "string", "description": "Deadline: YYYY-MM-DD, today, tomorrow or a weekday."},
           "calibrate": {"type": "boolean"}}, ["minutes", "by"]),
    _tool("rebalance_workload", "Move lower priority tasks from overloaded days to the next day with room. Proposes by "
                                "default; apply=true changes the due dates. High priority tasks are never moved.",
          {"days": {"type": "integer", "description": "Window, 1 to 30, default 14."}, "apply": {"type": "boolean"}}, []),
]

TIMELINE_SCHEMAS = [
    _tool("get_life_timeline", "A chronological timeline of what happened: finished tasks and priorities, completed time "
                               "blocks, library items, trips, reviews, wheel check-ins, decisions, things received, "
                               "experiments, daily health logs, skill practice, meetings and the life list.",
          {"days": {"type": "integer", "description": "How many days back, 1 to 90, default 7."},
           "kinds": {"type": "string", "description": "Comma separated filter: tasks, priorities, blocks, library, trips, "
                                                      "reviews, wheel, decisions, waiting, experiments, health, focus, practice, meetings, lifelist, "
                                                 "investments, events, jobs, checklists, writing, invoices, lifts."}}, []),
]

ESTIMATE_SCHEMAS = [
    _tool("get_estimate_accuracy", "How long finished tasks really took (from logged focus sessions with the same task "
                                   "name) compared with their minutes estimate, and the factor the workload forecast uses.",
          {}, []),
]

TIMEBUDGET_SCHEMAS = [
    _tool("set_time_budget", "Set (or change) a weekly hour budget for a time block category: at least (min) or at most (max).",
          {"category": {"type": "string"}, "hours": {"type": "number", "description": "0.5 to 80 hours a week."},
           "kind": {"type": "string", "enum": ["min", "max"], "description": "Default min."}}, ["category", "hours"]),
    _tool("get_time_budget", "This week's time budgets against the time blocks done and still planned.", {}, []),
    _tool("fill_time_budget", "Propose (or with apply=true create) time blocks in the free gaps of this week that would close "
                              "the shortfall of the minimum budgets. Overloaded days are skipped.",
          {"category": {"type": "string", "description": "Only this budget; default all short ones."},
           "apply": {"type": "boolean"}}, []),
    _tool("delete_time_budget", "Delete a time budget.", {"category": {"type": "string", "description": "Its category."}},
          ["category"]),
]

REPAIR_SCHEMAS = [
    _tool("get_repair_suggestions", "For every problem the data check finds in the planner data, the exact entry and "
                                    "the tool call that would fix it. Read-only: nothing is changed.",
          {}, []),
]

_WISH_REF = {"type": "string", "description": "The item's name (or part of it) or id, from get_wishes."}

WISH_SCHEMAS = [
    _tool("add_wish", "Put something you want to buy on a waiting list instead of buying it now. After the wait "
                      "(14 days by default) Hermes asks whether you still want it.",
          {"name": {"type": "string"}, "price": {"type": "number"},
           "wait_days": {"type": "integer", "description": "0 to 365, default 14."},
           "reason": {"type": "string", "description": "Why you want it."},
           "category": {"type": "string", "description": "Spending category used if bought, default shopping."}},
          ["name"]),
    _tool("get_wishes", "The buy waiting list: what is waiting, ready or decided, and how much was not spent.",
          {"filter": {"type": "string", "enum": ["open", "ready", "decided", "all"], "description": "Default open."}}, []),
    _tool("decide_wish", "Decide about a waiting list item: bought (logs the expense when a price is known) or skipped.",
          {"wish": _WISH_REF, "decision": {"type": "string", "enum": ["bought", "skipped"]},
           "price": {"type": "number", "description": "What was really paid, if different."},
           "log_expense": {"type": "boolean", "description": "Default true. false if the expense is already logged."}},
          ["wish", "decision"]),
    _tool("update_wish", "Change a waiting list item: name, price, wait_days, reason, category, or status='waiting' to reopen.",
          {"wish": _WISH_REF, "fields": {"type": "object"}}, ["wish", "fields"]),
    _tool("delete_wish", "Remove a waiting list item.", {"wish": _WISH_REF}, ["wish"]),
]

_THING_REF = {"type": "string", "description": "The thing's name (or part of it) or id."}

BELONGING_SCHEMAS = [
    _tool("save_item_location", "Remember where something is ('passport is in the blue folder'). Saving an exact "
                                "existing name moves it and keeps the old place in its history.",
          {"item": {"type": "string"}, "place": {"type": "string"}}, ["item", "place"]),
    _tool("find_item", "Where is it? Looks up a saved thing by words from its name, place or borrower.",
          {"item": {"type": "string"}}, ["item"]),
    _tool("get_belongings", "All saved things, or only the lent or overdue ones.",
          {"filter": {"type": "string", "enum": ["all", "lent", "overdue"]}}, []),
    _tool("lend_item", "Note that you lent something to someone, optionally with a date it should be back.",
          {"item": {"type": "string", "description": "Exact name or id; a new name is added."},
           "to": {"type": "string"},
           "back_by": {"type": "string", "description": "YYYY-MM-DD, tomorrow, in 2 weeks or a weekday."}},
          ["item", "to"]),
    _tool("return_item", "A lent thing came back, optionally saying where you put it.",
          {"item": _THING_REF, "place": {"type": "string"}}, ["item"]),
    _tool("delete_belonging", "Stop tracking a thing.", {"item": _THING_REF}, ["item"]),
]

_CAPSULE_REF = {"type": "string", "description": "The capsule's title (or part of it) or id."}

CAPSULE_SCHEMAS = [
    _tool("add_time_capsule", "Write a letter to your future self that stays sealed until a date.",
          {"message": {"type": "string"},
           "open_on": {"type": "string", "description": "YYYY-MM-DD or for example 'in 6 months', 'in 1 year'."},
           "title": {"type": "string"}},
          ["message", "open_on"]),
    _tool("get_time_capsules", "Time capsules with their opening dates (never the message).", {}, []),
    _tool("open_time_capsule", "Read a time capsule whose opening date has arrived.", {"capsule": _CAPSULE_REF}, ["capsule"]),
    _tool("delete_time_capsule", "Delete a time capsule.", {"capsule": _CAPSULE_REF}, ["capsule"]),
]

SUBVALUE_SCHEMAS = [
    _tool("log_subscription_use", "Note that you used a subscription today (or on a past date), to judge its value.",
          {"subscription": {"type": "string", "description": "The subscription's name or id."},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today."}},
          ["subscription"]),
    _tool("get_subscription_value", "Cost per day of use of each subscription, and the paid ones you stopped using.",
          {"days": {"type": "integer", "description": "Window of 28 to 365 days, default 90."}}, []),
]

STALE_TASK_SCHEMAS = [
    _tool("get_stale_tasks", "Open tasks that have been undated or overdue for a long time, with the calls to do or drop each. "
                             "Read-only.",
          {"days": {"type": "integer", "description": "Age from 7 to 730 days, default 30."},
           "limit": {"type": "integer", "description": "Default 10, at most 50."}}, []),
]

WIN_SCHEMAS = [
    _tool("log_win", "Write down something that went well (a win, big or small) for later reviews, a CV or a bad day.",
          {"text": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today; up to a year back."}},
          ["text"]),
    _tool("get_wins", "Wins of the last days (default 30, up to 3650), grouped by month, with the most common tags.",
          {"days": {"type": "integer"}, "tag": {"type": "string"}}, []),
    _tool("delete_win", "Delete a win.", {"win": {"type": "string", "description": "Its id or words from it."}}, ["win"]),
]

ENERGY_SCHEMAS = [
    _tool("log_energy_activity", "Rate how an activity left you, from -2 (drained) to 2 (charged), to find what gives and takes energy.",
          {"activity": {"type": "string"},
           "effect": {"type": "integer", "description": "-2 drained, -1, 0 neutral, 1, 2 charged."},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today."},
           "note": {"type": "string"}},
          ["activity", "effect"]),
    _tool("get_energy_audit", "Activities ranked by how they leave you (rated at least twice): what charges and what drains you.",
          {"days": {"type": "integer", "description": "7 to 365, default 30."}}, []),
    _tool("delete_energy_entry", "Delete one energy rating.",
          {"entry": {"type": "string", "description": "Its id (or the activity when it has only one rating)."}}, ["entry"]),
]

NEXT_TASK_SCHEMAS = [
    _tool("suggest_next_task", "What to do right now: the one open task or priority most worth doing in the time and energy you "
                               "have, with the reasons and two alternatives. Read-only.",
          {"minutes": {"type": "integer", "description": "Minutes available, 5 to 600."},
           "energy": {"type": "string", "enum": ["low", "normal", "high"]}}, []),
]

_SKILL_REF = {"type": "string", "description": "The skill's name (or part of it) or id."}

SKILL_SCHEMAS = [
    _tool("add_skill", "Start tracking a skill you practise (guitar, Spanish, drawing): a target in hours and an optional "
                       "weekly goal in minutes.",
          {"name": {"type": "string"},
           "target_hours": {"type": "number", "description": "1 to 20000, default 100."},
           "weekly_minutes": {"type": "integer", "description": "Weekly practice goal, 0 to 3000 (0 = none)."},
           "why": {"type": "string"},
           "deck": {"type": "string", "description": "A flashcard deck that belongs to this skill."}},
          ["name"]),
    _tool("get_skills", "Every skill with hours practised, level, this week against the goal, streak and last practice.", {}, []),
    _tool("get_skill", "One skill in detail: level, pace, when the target is reached, last 8 weeks, planned blocks, due "
                       "flashcards and recent sessions.", {"skill": _SKILL_REF}, ["skill"]),
    _tool("log_practice", "Log a practice session. Crossing an hour milestone or the target is added to the wins journal.",
          {"skill": _SKILL_REF, "minutes": {"type": "integer", "description": "1 to 720."},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today."},
           "quality": {"type": "integer", "description": "How it went, 1 to 5."},
           "note": {"type": "string"},
           "log_win": {"type": "boolean", "description": "Default true: milestones go to the wins journal."}},
          ["skill", "minutes"]),
    _tool("delete_practice", "Remove a practice session logged by mistake (the latest one unless a session id is given).",
          {"skill": _SKILL_REF, "session": {"type": "string", "description": "The session id from get_skill, or 'last'."}},
          ["skill"]),
    _tool("update_skill", "Change a skill: name, target_hours, weekly_minutes, why, deck or status (active, paused).",
          {"skill": _SKILL_REF, "fields": {"type": "object"}}, ["skill", "fields"]),
    _tool("delete_skill", "Delete a skill and its practice log.", {"skill": _SKILL_REF}, ["skill"]),
    _tool("plan_practice", "Propose (or with apply=true create) practice time blocks in this week's free gaps for skills "
                           "behind their weekly goal. Finishing such a block logs the practice.",
          {"skill": _SKILL_REF, "apply": {"type": "boolean", "description": "Default false: only show the proposal."}}, []),
]

_YEAR = {"type": "integer", "description": "The calendar year; by default the current one from November, else the last one."}

YEAR_REVIEW_SCHEMAS = [
    _tool("start_year_review", "Begin a year review: the facts of one calendar year from all your planner data (tasks, "
                               "projects, books, trips, wins, practice, focus, decisions, experiments, money not spent, "
                               "intentions) and the questions to answer.", {"year": _YEAR}, []),
    _tool("save_year_review", "Save a year review: highlights, lessons, one word for the next year, up to five intentions "
                              "for the next year (set as its intentions) and a 1-5 rating. Saving again replaces it.",
          {"year": _YEAR, "highlights": {"type": "string"}, "lessons": {"type": "string"},
           "word": {"type": "string"}, "intentions": {"type": "array", "items": {"type": "string"}},
           "rating": {"type": "integer", "description": "1 to 5."}}, []),
    _tool("get_year_reviews", "Saved year reviews, newest first.", {}, []),
    _tool("delete_year_review", "Delete the year review of a year.",
          {"year": {"type": "string", "description": "The year or the review id."}}, ["year"]),
]

_INTENTION_REF = {"type": "string", "description": "The intention's words or id."}

INTENTION_SCHEMAS = [
    _tool("set_intentions", "Set up to five intentions (directions, not numeric goals) for a year.",
          {"intentions": {"type": "array", "items": {"type": "string"}},
           "year": {"type": "integer", "description": "Last, this or next year; default this year."}}, ["intentions"]),
    _tool("check_in_intention", "Monthly check-in: rate how you lived an intention, 1 (not at all) to 5 (fully). In the "
                                "first week of a month it is for the month before.",
          {"intention": _INTENTION_REF, "rating": {"type": "integer"},
           "month": {"type": "string", "description": "YYYY-MM, default as described."},
           "note": {"type": "string"}}, ["intention", "rating"]),
    _tool("get_intentions", "A year's intentions with their monthly ratings side by side.",
          {"year": {"type": "integer", "description": "Default this year."}}, []),
    _tool("delete_intention", "Delete an intention and its check-ins.", {"intention": _INTENTION_REF}, ["intention"]),
]

PLAYBOOK_SCHEMAS = [
    _tool("add_principle", "Add a principle to your personal playbook: a short rule you learned and want to keep.",
          {"text": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}},
           "source": {"type": "string", "description": "Where it came from, as harvest_lessons shows it."}}, ["text"]),
    _tool("get_playbook", "Your principles, optionally only those with some words or a tag.",
          {"query": {"type": "string"}, "tag": {"type": "string"}}, []),
    _tool("harvest_lessons", "Lessons from reviewed decisions, weekly and year reviews and concluded experiments that are "
                             "not yet in your playbook, each with the call that adds it. Read-only.",
          {"days": {"type": "integer", "description": "7 to 3650, default 365."}}, []),
    _tool("delete_principle", "Remove a principle from your playbook.",
          {"principle": {"type": "string", "description": "Its words or id."}}, ["principle"]),
]

_GROUP_REF = {"type": "string", "description": "The group's name (or part of it) or id; optional when you have one group."}

GROUP_SCHEMAS = [
    _tool("add_expense_group", "Start a shared expense group (flatmates, a holiday, a club). You are always in it as 'me'.",
          {"name": {"type": "string"}, "members": {"type": "array", "items": {"type": "string"},
                                                   "description": "The other people's names."}}, ["name", "members"]),
    _tool("log_group_expense", "Log what someone in a group paid and how it is split (equally among all by default, or by "
                               "whole-number shares). Your share is also logged as your own expense.",
          {"group": _GROUP_REF, "amount": {"type": "number"},
           "paid_by": {"type": "string", "description": "A member, default me."},
           "split_among": {"type": "array", "items": {"type": "string"}, "description": "Default everyone."},
           "shares": {"type": "object", "description": "Weights per member, for example {'Ali': 2, 'me': 1}."},
           "note": {"type": "string"}, "date": {"type": "string", "description": "YYYY-MM-DD, default today."},
           "category": {"type": "string", "description": "Category for your share, default shared."},
           "log_expense": {"type": "boolean", "description": "Default true: log your share as an expense."}},
          ["amount"]),
    _tool("get_group_balances", "Who owes whom in a shared expense group and a short list of payments that settles it; without "
                                "a group, where you stand in each.", {"group": _GROUP_REF}, []),
    _tool("settle_group_debt", "Record a payment between two members (by default the amount the settle-up plan suggests).",
          {"group": _GROUP_REF, "from": {"type": "string", "description": "Who paid, for example me."},
           "to": {"type": "string", "description": "Who received it; optional when the plan names one person."},
           "amount": {"type": "number"}, "date": {"type": "string"}}, ["from"]),
    _tool("delete_group_expense", "Remove an expense logged by mistake (the latest unless an expense id is given).",
          {"group": _GROUP_REF, "expense": {"type": "string"}}, []),
    _tool("delete_expense_group", "Delete a shared expense group with its expenses.", {"group": _GROUP_REF}, ["group"]),
]

MEETING_SCHEMAS = [
    _tool("log_meeting", "Save notes from a meeting or conversation. Action items become your tasks, or things you wait "
                         "for when they start with a person from the meeting ('Ali: send the budget'). Logs contact "
                         "with saved people.",
          {"title": {"type": "string"}, "people": {"type": "array", "items": {"type": "string"}},
           "notes": {"type": "string"}, "actions": {"type": "array", "items": {"type": "string"}},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today."}}, ["title"]),
    _tool("get_meetings", "Meetings of the last days, optionally with one person or about some words, with how many of "
                          "their action items are done.",
          {"person": {"type": "string"}, "query": {"type": "string"},
           "days": {"type": "integer", "description": "1 to 3650, default 90."}}, []),
    _tool("prepare_meeting", "Everything open with a person before you meet: open action items, what you wait for from "
                             "them, tasks that mention them, money between you, notes, birthday and recent meetings.",
          {"person": {"type": "string"}}, ["person"]),
    _tool("delete_meeting", "Delete a meeting's notes (its tasks and waiting items stay).",
          {"meeting": {"type": "string", "description": "Its title words or id."}}, ["meeting"]),
]

SHUTDOWN_SCHEMAS = [
    _tool("start_shutdown", "Close the day, step one: what got done today, what is still open and what tomorrow holds. "
                            "Read-only.", {}, []),
    _tool("close_day", "Close the day: move today's unfinished priorities and tasks due today to tomorrow, set "
                       "tomorrow's priorities, log a win and a note.",
          {"roll_over": {"type": "boolean", "description": "Default true."},
           "include_overdue": {"type": "boolean", "description": "Also move older overdue tasks. Default false."},
           "tomorrow_priorities": {"type": "array", "items": {"type": "string"}, "description": "Up to 3."},
           "win": {"type": "string"}, "note": {"type": "string"}}, []),
    _tool("get_shutdowns", "Closed days: the streak, tasks done on a closed day, notes, and the tasks that keep being "
                           "moved to tomorrow.", {"days": {"type": "integer", "description": "1 to 365, default 30."}}, []),
]

_LIFE_REF = {"type": "string", "description": "The item's words or id."}

LIFELIST_SCHEMAS = [
    _tool("add_to_life_list", "Add something you want to do in your life (a bucket list item), optionally with a category "
                              "and a year you would like it by.",
          {"text": {"type": "string"}, "category": {"type": "string"}, "by_year": {"type": "integer"}}, ["text"]),
    _tool("get_life_list", "Your life list by category: open (default), done or all.",
          {"filter": {"type": "string", "enum": ["open", "done", "all"]}}, []),
    _tool("complete_life_list_item", "Tick off a life list item with the story of how it went; it goes to the wins journal.",
          {"item": _LIFE_REF, "story": {"type": "string"},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today."},
           "log_win": {"type": "boolean", "description": "Default true."}}, ["item"]),
    _tool("update_life_list_item", "Change a life list item: text, category, by_year, story, or done=false to reopen.",
          {"item": _LIFE_REF, "fields": {"type": "object"}}, ["item", "fields"]),
    _tool("delete_life_list_item", "Remove a life list item.", {"item": _LIFE_REF}, ["item"]),
    _tool("suggest_life_list_item", "Which life list item to work toward now, with first steps (a task, a trip, a savings "
                                    "goal, a skill).", {}, []),
]

_VEHICLE_REF = {"type": "string", "description": "The vehicle's name or id; optional with one vehicle."}

VEHICLE_SCHEMAS = [
    _tool("add_vehicle", "Start a logbook for a car, motorbike or van with its current odometer reading.",
          {"name": {"type": "string"}, "odometer": {"type": "number"},
           "unit": {"type": "string", "enum": ["km", "mi"], "description": "Default km."}}, ["name"]),
    _tool("log_fuel", "Log a fill-up with the odometer reading; the cost is also logged as an expense.",
          {"vehicle": _VEHICLE_REF, "amount": {"type": "number", "description": "Litres (or gallons)."},
           "cost": {"type": "number"}, "odometer": {"type": "number"},
           "full": {"type": "boolean", "description": "Filled to the top (default true); needed for the consumption."},
           "date": {"type": "string"}, "log_expense": {"type": "boolean", "description": "Default true."}},
          ["amount", "odometer"]),
    _tool("log_vehicle_service", "Log a service or repair with the odometer reading and, for a recurring one, when the next "
                                 "is due (every_km and/or every_months).",
          {"vehicle": _VEHICLE_REF, "what": {"type": "string"}, "cost": {"type": "number"}, "odometer": {"type": "number"},
           "every_km": {"type": "number", "description": "Distance between services, in the vehicle's unit."},
           "every_months": {"type": "integer"}, "date": {"type": "string"},
           "log_expense": {"type": "boolean", "description": "Default true."}}, ["what", "odometer"]),
    _tool("get_vehicle_report", "Consumption (full tank to full tank), cost per km, distance a month, services due with a "
                                "predicted date, and recent entries.",
          {"vehicle": _VEHICLE_REF, "days": {"type": "integer", "description": "30 to 3650, default 365."}}, []),
    _tool("delete_vehicle_entry", "Remove a fill-up or service logged by mistake (the latest unless an entry id is given).",
          {"vehicle": _VEHICLE_REF, "entry": {"type": "string"}}, []),
    _tool("delete_vehicle", "Delete a vehicle with its whole log.", {"vehicle": _VEHICLE_REF}, ["vehicle"]),
]

_METER_REF = {"type": "string", "description": "The meter's name or id; optional with one meter."}

METER_SCHEMAS = [
    _tool("add_meter", "Track a home meter (electricity, water, gas) with its unit, an optional price per unit and a first "
                       "reading.",
          {"name": {"type": "string"}, "unit": {"type": "string", "description": "For example kWh or m3."},
           "price": {"type": "number"}, "reading": {"type": "number"}}, ["name", "unit"]),
    _tool("log_meter_reading", "Note a meter reading (it cannot go down). Says the use per day since the last reading and "
                               "warns about a jump.",
          {"meter": _METER_REF, "value": {"type": "number"}, "date": {"type": "string"}}, ["value"]),
    _tool("get_meter_report", "Use per day, this month's estimate with its cost, a jump warning and recent stretches; "
                              "without a meter, an overview of all.",
          {"meter": _METER_REF, "days": {"type": "integer", "description": "7 to 3650, default 90."}}, []),
    _tool("delete_meter_reading", "Remove a wrong reading (the latest unless a reading id or date is given).",
          {"meter": _METER_REF, "reading": {"type": "string"}}, []),
    _tool("delete_meter", "Delete a meter with its readings.", {"meter": _METER_REF}, ["meter"]),
]

_PET_REF = {"type": "string", "description": "The pet's name or id; optional with one pet."}

PET_SCHEMAS = [
    _tool("add_pet", "Start a care record for a pet.",
          {"name": {"type": "string"}, "species": {"type": "string", "description": "For example cat or dog."},
           "birthday": {"type": "string", "description": "YYYY-MM-DD."}, "notes": {"type": "string"}}, ["name"]),
    _tool("log_pet_weight", "Note a pet's weight in kilograms (one per day; a second one that day replaces it).",
          {"pet": _PET_REF, "kg": {"type": "number"}, "date": {"type": "string"}}, ["kg"]),
    _tool("log_pet_care", "Log a vaccination, treatment, vet visit, grooming or a note about a pet; with every_months the "
                          "next one is reminded.",
          {"pet": _PET_REF, "what": {"type": "string"},
           "kind": {"type": "string", "enum": ["vaccine", "treatment", "vet", "grooming", "note"]},
           "every_months": {"type": "integer"}, "date": {"type": "string"}, "notes": {"type": "string"}}, ["what"]),
    _tool("get_pets", "Each pet (or one) with age, weight trend, what care is due, supplies and recent care.",
          {"pet": _PET_REF}, []),
    _tool("prepare_vet_visit", "What to tell the vet: weight trend, notes and care since the last visit, what is due.",
          {"pet": _PET_REF}, []),
    _tool("delete_pet_entry", "Remove a weight or care entry logged by mistake (the latest unless an entry id is given).",
          {"pet": _PET_REF, "entry": {"type": "string"}}, []),
    _tool("delete_pet", "Delete a pet's care record.", {"pet": _PET_REF}, ["pet"]),
]

_INVENTORY_REF = {"type": "string", "description": "The item's name or id."}

INVENTORY_SCHEMAS = [
    _tool("add_inventory_item", "Add something of value to the home inventory, with its room, value, purchase date, serial "
                                "number and where the receipt is; a warranty is added to your expiry dates.",
          {"name": {"type": "string"}, "room": {"type": "string"}, "value": {"type": "number"},
           "purchased": {"type": "string", "description": "YYYY-MM-DD."}, "serial": {"type": "string"},
           "receipt": {"type": "string", "description": "Where the receipt is (a folder, an email, a photo)."},
           "warranty_months": {"type": "integer"}, "notes": {"type": "string"}}, ["name"]),
    _tool("get_inventory", "The home inventory by room with totals, or the insurance view: totals, most valuable items "
                           "and what is missing (value, serial, receipt).",
          {"view": {"type": "string", "enum": ["rooms", "insurance"]}, "room": {"type": "string"},
           "query": {"type": "string"}}, []),
    _tool("update_inventory_item", "Change an inventory item: name, room, value, purchased, serial, receipt or notes.",
          {"item": _INVENTORY_REF, "fields": {"type": "object"}}, ["item", "fields"]),
    _tool("delete_inventory_item", "Remove an item from the home inventory.", {"item": _INVENTORY_REF}, ["item"]),
]

INVESTMENT_SCHEMAS = [
    _tool("add_holding", "Add a holding to the investment portfolio (a stock, fund or ETF, bond, crypto, gold...); with "
                         "units and price it also records the first buy. Prices are never fetched: you enter them.",
          {"name": {"type": "string"}, "symbol": {"type": "string", "description": "Ticker, for example VWCE."},
           "asset_class": {"type": "string",
                           "enum": ["stocks", "bonds", "funds", "crypto", "cash", "gold", "real_estate", "other"],
                           "description": "Default other; etf means funds, equity means stocks."},
           "units": {"type": "number", "description": "Units bought (needs price)."},
           "price": {"type": "number", "description": "Price per unit paid; also the current price."},
           "date": {"type": "string", "description": "YYYY-MM-DD of the first buy, default today."},
           "fee": {"type": "number", "description": "Fee paid on the first buy."}}, ["name"]),
    _tool("log_trade", "Log a buy, sell or dividend for a holding (average cost method; a sale reports its realized "
                       "gain). Selling more units than held is refused.",
          {"holding": {"type": "string", "description": "The holding's name, symbol or id."},
           "kind": {"type": "string", "enum": ["buy", "sell", "dividend"]},
           "units": {"type": "number", "description": "For a buy or sell."},
           "price": {"type": "number", "description": "Price per unit, for a buy or sell."},
           "amount": {"type": "number", "description": "Cash received, for a dividend."},
           "fee": {"type": "number", "description": "Fee on a buy or sell."},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today (past dates allowed)."}}, ["kind"]),
    _tool("update_price", "Set the latest price of a holding (you enter it; nothing is fetched).",
          {"holding": {"type": "string", "description": "The holding's name, symbol or id."},
           "price": {"type": "number"}, "date": {"type": "string", "description": "YYYY-MM-DD, default today."}},
          ["price"]),
    _tool("get_portfolio", "The portfolio: each holding's units, value, cost basis, unrealized gain and share, totals, "
                           "this year's realized gains and dividends, and the allocation (against the targets when set). "
                           "With holding: its detail and trades.",
          {"holding": {"type": "string", "description": "The holding's name, symbol or id."}}, []),
    _tool("set_target_allocation", "Set the target share of each asset class; the percentages must add up to 100.",
          {"targets": {"type": "object", "description": "Asset class to percent, for example "
                                                        "{\"stocks\": 60, \"bonds\": 30, \"gold\": 10}."}},
          ["targets"]),
    _tool("suggest_rebalance", "How much to buy or sell of each asset class to get back to the target allocation "
                               "(classes within 2 points are on target). Changes nothing.", {}, []),
    _tool("delete_trade", "Remove a trade logged by mistake (the latest by date unless a trade id is given).",
          {"holding": {"type": "string", "description": "The holding's name, symbol or id."},
           "trade": {"type": "string", "description": "The trade id from get_portfolio(holding=...)."}}, []),
    _tool("delete_holding", "Delete a holding with all its trades.",
          {"holding": {"type": "string", "description": "The holding's name, symbol or id."}}, ["holding"]),
]

EVENT_SCHEMAS = [
    _tool("add_event", "Plan an event you host or organise (a party, a wedding, a dinner, an offsite) for today or "
                       "later.",
          {"name": {"type": "string"},
           "date": {"type": "string", "description": "YYYY-MM-DD, today, tomorrow, in 3 weeks or a weekday name."},
           "time": {"type": "string", "description": "HH:MM."}, "place": {"type": "string"},
           "budget": {"type": "number", "description": "The total budget, a plain number."},
           "notes": {"type": "string"}}, ["name", "date"]),
    _tool("add_event_guests", "Invite guests to an event; 'Ayse +1' gives a plus-one. Names already on the list are "
                              "skipped and reported.",
          {"event": {"type": "string", "description": "The event's id or some words from its name (may be left out "
                                                      "when only one event is upcoming)."},
           "guests": {"type": "array", "items": {"type": "string"},
                      "description": "Names, each optionally with +N plus-ones; text like 'Ali; Ayse +1' works too."}},
          ["guests"]),
    _tool("set_rsvp", "Record a guest's answer, with plus-ones, a diet and a note.",
          {"event": {"type": "string", "description": "The event's id or some words from its name (may be left out "
                                                      "when only one event is upcoming)."},
           "guest": {"type": "string", "description": "The guest's name (some words of it) or id."},
           "rsvp": {"type": "string", "enum": ["yes", "no", "maybe", "invited"]},
           "plus": {"type": "integer", "description": "Plus-ones coming along (0 to 20)."},
           "diet": {"type": "string", "description": "For example vegetarian or no nuts; '' clears it."},
           "note": {"type": "string"}}, ["guest", "rsvp"]),
    _tool("add_event_task", "Add a to-do for an event as a real task (tag event), due a number of days before it "
                            "(today if that day has passed).",
          {"event": {"type": "string", "description": "The event's id or some words from its name (may be left out "
                                                      "when only one event is upcoming)."},
           "text": {"type": "string"},
           "days_before": {"type": "integer", "description": "0 (the day itself, default) to 365."}}, ["text"]),
    _tool("log_event_cost", "Record a cost of an event against its budget; also logged as an expense (category events) "
                            "unless log_expense is false.",
          {"event": {"type": "string", "description": "The event's id or some words from its name (may be left out "
                                                      "when only one event is upcoming)."},
           "amount": {"type": "number"}, "what": {"type": "string"},
           "date": {"type": "string", "description": "YYYY-MM-DD, today or earlier (default today)."},
           "log_expense": {"type": "boolean", "description": "Default true."}}, ["amount", "what"]),
    _tool("get_event", "Without an event: upcoming events and the last 3 past ones with countdown, RSVPs and budget. "
                       "With one: guests by answer, headcount, diets, to-dos, costs and budget left.",
          {"event": {"type": "string", "description": "The event's id or some words from its name."}}, []),
    _tool("update_event", "Change an event's name, date, time ('' clears), place, budget ('' clears) or notes.",
          {"event": {"type": "string", "description": "The event's id or some words from its name (may be left out "
                                                      "when only one event is upcoming)."},
           "fields": {"type": "object", "description": "Any of name, date, time, place, budget, notes."}}, ["fields"]),
    _tool("delete_event", "Delete an event with its guest list and costs; its tasks and logged expenses stay.",
          {"event": {"type": "string", "description": "The event's id or some words from its name."}}, ["event"]),
]

JOB_SCHEMAS = [
    _tool("add_application", "Track a job application. An application in stage applied gets a follow-up 10 days later "
                             "unless follow_up says otherwise; the same company and role cannot be open twice.",
          {"company": {"type": "string"}, "role": {"type": "string"},
           "stage": {"type": "string", "enum": ["saved", "applied", "screening", "interview", "offer", "accepted",
                                                "rejected", "withdrawn"], "description": "Default applied."},
           "link": {"type": "string"}, "salary": {"type": "number", "description": "A plain number, for example 85000."},
           "contact": {"type": "string", "description": "Recruiter or referrer."}, "notes": {"type": "string"},
           "follow_up": {"type": "string", "description": "YYYY-MM-DD, today, tomorrow, in 3 days, a weekday name, or none. In stage interview it is the interview date."}}, ["company", "role"]),
    _tool("move_application", "Move an application to another stage (history keeps every move, backwards too). Moving to "
                              "applied sets a follow-up in 10 days; other stages have none unless follow_up is given.",
          {"application": {"type": "string", "description": "The application's id (from get_applications) or words from its company and role."},
           "stage": {"type": "string", "description": "saved, applied, screening (phone screen), interview, offer, "
                                                      "accepted, rejected or withdrawn (declined)."},
           "note": {"type": "string"}, "follow_up": {"type": "string", "description": "YYYY-MM-DD, today, tomorrow, in 3 days, a weekday name, or none. In stage interview it is the interview date."}}, ["application", "stage"]),
    _tool("log_application_note", "Add a note to an application's history without changing its stage, for example "
                                  "'sent thank-you email'; optionally set the next follow-up.",
          {"application": {"type": "string", "description": "The application's id (from get_applications) or words from its company and role."}, "note": {"type": "string"}, "follow_up": {"type": "string", "description": "YYYY-MM-DD, today, tomorrow, in 3 days, a weekday name, or none. In stage interview it is the interview date."}},
          ["application", "note"]),
    _tool("get_applications", "The job search pipeline by stage with days in stage, follow-ups, applications with no news "
                              "for 14 days, and response, interview and offer totals.",
          {"filter": {"type": "string", "enum": ["active", "all", "closed"], "description": "Default active."}}, []),
    _tool("get_application", "One application in full with its history.", {"application": {"type": "string", "description": "The application's id (from get_applications) or words from its company and role."}},
          ["application"]),
    _tool("update_application", "Change an application's company, role, link, salary, contact, notes or follow_up "
                                "(a blank value clears it).",
          {"application": {"type": "string", "description": "The application's id (from get_applications) or words from its company and role."},
           "fields": {"type": "object", "description": "Any of company, role, link, salary, contact, notes, follow_up."}},
          ["application", "fields"]),
    _tool("delete_application", "Delete an application and its history.", {"application": {"type": "string", "description": "The application's id (from get_applications) or words from its company and role."}},
          ["application"]),
]

CHECKLIST_SCHEMAS = [
    _tool("create_checklist", "Create a reusable checklist (a template such as 'Before a trip' or 'Monthly money close'); "
                              "each use is a separate run with its own ticks.",
          {"name": {"type": "string"},
           "items": {"type": "array", "items": {"type": "string"},
                     "description": "1 to 60 items of up to 120 characters; one text with one item per line or "
                                    "separated by ';' also works. Duplicates are removed."},
           "every_days": {"type": "integer", "description": "Optional: run it every N days (1 to 366), e.g. 30 for a "
                                                            "monthly close; it is then reminded when due."}},
          ["name", "items"]),
    _tool("start_checklist", "Start a run of a checklist and get its items numbered (refused while a run is open).",
          {"checklist": {"type": "string", "description": "The checklist's id or some words from its name."}},
          ["checklist"]),
    _tool("check_items", "Tick items in the open run of a checklist; when every item is ticked the run is finished.",
          {"checklist": {"type": "string", "description": "The checklist's id or some words from its name."},
           "items": {"type": "string", "description": "Item numbers (1-based, '1, 3' or '2-4'), words from items, "
                                                      "or 'all'. A list of numbers or texts also works."}},
          ["checklist", "items"]),
    _tool("get_checklist", "Without a checklist: every checklist with item count, last finished run, open run progress "
                           "and due state. With one: its items ticked for the open run and the last 5 runs.",
          {"checklist": {"type": "string", "description": "The checklist's id or some words from its name."}}, []),
    _tool("update_checklist", "Change a checklist: name, items (replaces the template; an open run keeps ticks on items "
                              "that remain) or every_days ('' or 0 to clear).",
          {"checklist": {"type": "string", "description": "The checklist's id or some words from its name."},
           "fields": {"type": "object"}}, ["checklist", "fields"]),
    _tool("abandon_checklist_run", "Drop the open run of a checklist without finishing it.",
          {"checklist": {"type": "string", "description": "The checklist's id or some words from its name."}},
          ["checklist"]),
    _tool("delete_checklist", "Delete a checklist with all its runs.",
          {"checklist": {"type": "string", "description": "The checklist's id or some words from its name."}},
          ["checklist"]),
]

WRITING_SCHEMAS = [
    _tool("add_writing_project", "Start a writing project with a word target (a novel, a thesis, a blog series, "
                                 "NaNoWriMo) and an optional deadline.",
          {"name": {"type": "string"},
           "target": {"type": "integer", "description": "Word target, 100 to 5,000,000."},
           "deadline": {"type": "string", "description": "Optional YYYY-MM-DD, after today."},
           "start_words": {"type": "integer", "description": "Words already written, below the target (default 0)."}},
          ["name", "target"]),
    _tool("log_words", "Log the words written on a day (added to that day's entry), or the manuscript's current total "
                       "word count (the difference becomes that day's words). Reaching the target marks the project done.",
          {"project": {"type": "string", "description": "The writing project's id or some words from its name; "
                                                 "optional with one active project."},
           "words": {"type": "integer", "description": "Words written, 1 to 50,000."},
           "total": {"type": "integer", "description": "The manuscript's total word count now (instead of words); "
                                                       "cannot be lower than the current total."},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today; past dates allowed."}},
          []),
    _tool("get_writing_progress", "Without a project: every active or paused project in one line. With one: total, words "
                                  "in the last 7 and 30 days, streak, best day, pace needed for the deadline, on track or "
                                  "behind, projected finish and a 14-day chart.",
          {"project": {"type": "string", "description": "The writing project's id or some words from its name."}}, []),
    _tool("update_writing_project", "Change a writing project: name, target, deadline (\"\" clears it) or status "
                                    "(active, paused, done).",
          {"project": {"type": "string", "description": "The writing project's id or some words from its name."},
           "fields": {"type": "object"}}, ["project", "fields"]),
    _tool("delete_writing_project", "Delete a writing project and its word log.",
          {"project": {"type": "string", "description": "The writing project's id or some words from its name."}}, ["project"]),
]

TIMETRACK_SCHEMAS = [
    _tool("add_client", "Add a client for time tracking with an hourly rate. With the name of an existing client it "
                        "changes that client's rate or currency note (invoices already sent keep their amounts).",
          {"name": {"type": "string"},
           "rate": {"type": "number", "description": "Hourly rate, 0 or more (plain number, no currency). Default 0."},
           "currency_note": {"type": "string", "description": "Shown next to this client's amounts, for example EUR."}},
          ["name"]),
    _tool("start_timer", "Start the work timer for a client (one timer at a time).",
          {"client": {"type": "string", "description": "The client's id or some words from its name."},
           "project": {"type": "string"}, "note": {"type": "string"}}, ["client"]),
    _tool("stop_timer", "Stop the running timer and log its time (rounded up to the minute) on the day it started. "
                        "A timer over 16 hours is kept; log the real time with log_time instead.",
          {"note": {"type": "string", "description": "Replaces the note given at start_timer."}}, []),
    _tool("log_time", "Log time worked for a client afterwards: minutes or hours, from 1 minute to 24 hours.",
          {"client": {"type": "string", "description": "The client's id or some words from its name."},
           "minutes": {"type": "integer"}, "hours": {"type": "number", "description": "Instead of minutes, e.g. 1.5."},
           "project": {"type": "string"}, "date": {"type": "string", "description": "YYYY-MM-DD, today or earlier. "
                                                                                    "Default today."},
           "note": {"type": "string"},
           "billable": {"type": "boolean", "description": "Default true."}}, ["client"]),
    _tool("get_timesheet", "Hours per client and project in the last days (billable and not), time not invoiced yet "
                           "with its value, the running timer and the most recent 20 entries with their ids.",
          {"client": {"type": "string"}, "days": {"type": "integer", "description": "1 to 366, default 30."},
           "project": {"type": "string", "description": "Only projects whose name contains this."}}, []),
    _tool("create_invoice", "Invoice a client's billable time that is not invoiced yet (hours times the rate, to the "
                            "cent). Numbers run per year: 2026-001, 2026-002.",
          {"client": {"type": "string", "description": "The client's id or some words from its name."},
           "days": {"type": "integer", "description": "Only time from the last days (1 to 366). Default all."},
           "due_days": {"type": "integer", "description": "Days until payment is due, 0 to 365. Default 14."}},
          ["client"]),
    _tool("mark_invoice_paid", "Mark an invoice paid; by default the payment is also logged as income.",
          {"invoice": {"type": "string", "description": "The invoice number (2026-001) or id."},
           "date": {"type": "string", "description": "Day it was paid, YYYY-MM-DD. Default today."},
           "log_income": {"type": "boolean", "description": "Default true."}}, ["invoice"]),
    _tool("get_invoices", "List invoices with amount, due date and whether they are overdue.",
          {"filter": {"type": "string", "enum": ["open", "paid", "all"], "description": "Default open."}}, []),
    _tool("delete_time_entry", "Remove a time entry (the latest added one unless an id is given). Entries on an invoice "
                               "stay. The id of the running timer discards it.",
          {"entry": {"type": "string", "description": "The entry id from get_timesheet."}}, []),
    _tool("delete_client", "Delete a client that has no open invoices. Its time entries and invoices stay, shown as "
                           "deleted client.",
          {"client": {"type": "string", "description": "The client's id or name."}}, ["client"]),
]

STRENGTH_SCHEMAS = [
    _tool("log_lift", "Log one exercise session set by set. Says the volume (kg x reps), the best estimated 1RM "
                      "(Epley) and any new personal record.",
          {"exercise": {"type": "string",
                       "description": "For example squat or bench press (bench, dl, ohp work too)."},
           "sets": {"type": "string",
                    "description": "Text: '3x5 @ 80' (sets x reps @ kg), '80x5, 82.5x5, 85x3' (kg x reps per set), "
                                   "'5x5x100' (sets x reps x kg) or '8 @ 60' (reps @ kg); pieces can be mixed with "
                                   "commas, use a dot for decimals and bw for bodyweight. A list of {kg, reps} objects "
                                   "also works. kg 0-1000 (0 = bodyweight), reps 1-100, 1-30 sets."},
           "date": {"type": "string", "description": "YYYY-MM-DD, default today."},
           "note": {"type": "string"}}, ["exercise", "sets"]),
    _tool("get_lift_progress", "One exercise's sessions in a window (top set, e1RM, volume), the e1RM change in %, a "
                               "small e1RM chart and the days since the last session.",
          {"exercise": {"type": "string",
                       "description": "For example squat or bench press (bench, dl, ohp work too)."},
           "days": {"type": "integer", "description": "Default 180."}}, ["exercise"]),
    _tool("get_personal_records", "Records per exercise: heaviest set, best e1RM and most reps at the heaviest "
                                  "weight, with dates. Without exercise: every exercise.",
          {"exercise": {"type": "string",
                       "description": "For example squat or bench press (bench, dl, ohp work too)."}}, []),
    _tool("get_training_volume", "Lifting sessions and volume per exercise in a window, sessions per week, and "
                                 "exercises not trained for 14+ days.",
          {"days": {"type": "integer", "description": "Default 28."}}, []),
    _tool("delete_lift", "Delete a lift session: the latest one, or the one with this id (or the latest of this "
                         "exercise).",
          {"lift": {"type": "string", "description": "The session id (from get_lift_progress). Default the latest."}},
          []),
]

PLANNER_SCHEMAS = (TASK_SCHEMAS + BODY_SCHEMAS + SUBSCRIPTION_SCHEMAS + PEOPLE_SCHEMAS + AGENDA_SCHEMAS
                   + LIST_SCHEMAS + SAVINGS_SCHEMAS + SYMPTOM_SCHEMAS + NOTE_SCHEMAS
                   + INCOME_SCHEMAS + DEBT_SCHEMAS + COUNTDOWN_SCHEMAS + SUPPLY_SCHEMAS
                   + TIMEBLOCK_SCHEMAS + OKR_SCHEMAS + RECIPE_SCHEMAS + TRIP_SCHEMAS + SEARCH_SCHEMAS
                   + CLOSING_SCHEMAS + REPAIR_SCHEMAS + CHORE_SCHEMAS + EXPIRY_SCHEMAS + ROUTINE_SCHEMAS
                   + GIFT_SCHEMAS + DECISION_SCHEMAS + WEEKAHEAD_SCHEMAS + TRASH_SCHEMAS + RECLEDGER_SCHEMAS
                   + BACKUP_PIN_SCHEMAS + PRIORITY_SCHEMAS + PLANDAY_SCHEMAS + WHEEL_SCHEMAS + LIBRARY_SCHEMAS
                   + CALENDAR_SCHEMAS + INBOX_SCHEMAS + REVIEW_SCHEMAS
                   + FLASHCARD_SCHEMAS + NETWORTH_SCHEMAS
                   + PROJECT_SCHEMAS + WAITING_SCHEMAS
                   + EXPERIMENT_SCHEMAS + TRIPWIRE_SCHEMAS + WORKLOAD_SCHEMAS + TIMELINE_SCHEMAS
                   + ESTIMATE_SCHEMAS + TIMEBUDGET_SCHEMAS + QUICKADD_SCHEMAS
                   + BATCH_SCHEMAS + WISH_SCHEMAS + BELONGING_SCHEMAS + CAPSULE_SCHEMAS
                   + SUBVALUE_SCHEMAS + STALE_TASK_SCHEMAS + WIN_SCHEMAS + ENERGY_SCHEMAS
                   + NEXT_TASK_SCHEMAS + SKILL_SCHEMAS + YEAR_REVIEW_SCHEMAS + INTENTION_SCHEMAS
                   + PLAYBOOK_SCHEMAS + GROUP_SCHEMAS + MEETING_SCHEMAS + SHUTDOWN_SCHEMAS + LIFELIST_SCHEMAS
                   + VEHICLE_SCHEMAS + METER_SCHEMAS + PET_SCHEMAS + INVENTORY_SCHEMAS
                   + INVESTMENT_SCHEMAS + EVENT_SCHEMAS + JOB_SCHEMAS + CHECKLIST_SCHEMAS + WRITING_SCHEMAS + TIMETRACK_SCHEMAS + STRENGTH_SCHEMAS)

TOOL_MODULES: Dict[str, str] = {}
for _schemas, _module in ((TASK_SCHEMAS, "tasks"), (BODY_SCHEMAS, "body"), (SUBSCRIPTION_SCHEMAS, "subscriptions"),
                          (PEOPLE_SCHEMAS, "people"), (AGENDA_SCHEMAS, "agenda"), (LIST_SCHEMAS, "lists"),
                          (SAVINGS_SCHEMAS, "savings"), (SYMPTOM_SCHEMAS, "symptoms"), (NOTE_SCHEMAS, "notes"),
                          (INCOME_SCHEMAS, "income"), (DEBT_SCHEMAS, "debts"), (COUNTDOWN_SCHEMAS, "countdowns"),
                          (SUPPLY_SCHEMAS, "supplies"), (TIMEBLOCK_SCHEMAS, "timeblocks"), (OKR_SCHEMAS, "okrs"),
                          (RECIPE_SCHEMAS, "recipes"), (TRIP_SCHEMAS, "trips"), (SEARCH_SCHEMAS, "finder"),
                          (CLOSING_SCHEMAS, "closing"), (REPAIR_SCHEMAS, "repair_hints"), (CHORE_SCHEMAS, "chores"),
                          (EXPIRY_SCHEMAS, "expiries"), (ROUTINE_SCHEMAS, "routines"), (GIFT_SCHEMAS, "gifts"),
                          (DECISION_SCHEMAS, "decisions"), (WEEKAHEAD_SCHEMAS, "weekahead"), (TRASH_SCHEMAS, "trash"),
                          (RECLEDGER_SCHEMAS, "recledger"), (BACKUP_PIN_SCHEMAS, "backup"), (PRIORITY_SCHEMAS, "priorities"),
                          (PLANDAY_SCHEMAS, "planday"), (WHEEL_SCHEMAS, "wheel"), (LIBRARY_SCHEMAS, "library"),
                          (CALENDAR_SCHEMAS, "calendar_export"), (INBOX_SCHEMAS, "inbox"),
                          (REVIEW_SCHEMAS, "weekly_review"), (FLASHCARD_SCHEMAS, "flashcards"),
                          (NETWORTH_SCHEMAS, "networth"), (PROJECT_SCHEMAS, "projects"),
                          (WAITING_SCHEMAS, "waiting"), (EXPERIMENT_SCHEMAS, "experiments"),
                          (TRIPWIRE_SCHEMAS, "tripwires"), (WORKLOAD_SCHEMAS, "workload"),
                          (TIMELINE_SCHEMAS, "timeline"), (ESTIMATE_SCHEMAS, "estimates"),
                          (TIMEBUDGET_SCHEMAS, "timebudgets"), (QUICKADD_SCHEMAS, "quickadd"), (BATCH_SCHEMAS, "batching"),
                          (WISH_SCHEMAS, "wishes"), (BELONGING_SCHEMAS, "belongings"), (CAPSULE_SCHEMAS, "capsules"),
                          (SUBVALUE_SCHEMAS, "subvalue"), (STALE_TASK_SCHEMAS, "staletasks"),
                          (WIN_SCHEMAS, "wins"), (ENERGY_SCHEMAS, "energyaudit"), (NEXT_TASK_SCHEMAS, "nexttask"),
                          (SKILL_SCHEMAS, "skills"), (YEAR_REVIEW_SCHEMAS, "yearreview"),
                          (INTENTION_SCHEMAS, "intentions"), (PLAYBOOK_SCHEMAS, "playbook"),
                          (GROUP_SCHEMAS, "groups"), (MEETING_SCHEMAS, "meetings"),
                          (SHUTDOWN_SCHEMAS, "shutdown"), (LIFELIST_SCHEMAS, "lifelist"),
                          (VEHICLE_SCHEMAS, "vehicles"), (METER_SCHEMAS, "meters"),
                          (PET_SCHEMAS, "pets"), (INVENTORY_SCHEMAS, "inventory"),
                          (INVESTMENT_SCHEMAS, "investments"), (EVENT_SCHEMAS, "events"), (JOB_SCHEMAS, "jobsearch"), (CHECKLIST_SCHEMAS, "checklists"), (WRITING_SCHEMAS, "writing"), (TIMETRACK_SCHEMAS, "timetracking"), (STRENGTH_SCHEMAS, "strength")):
    for _s in _schemas:
        TOOL_MODULES[_s["function"]["name"]] = _module
