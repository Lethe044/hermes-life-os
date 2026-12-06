"""The vehicle log."""

from __future__ import annotations

from datetime import datetime

import pytest


def at(p, month, day=1):
    p.set_now(datetime(2026, month, day, 9, 0))


def seed(p):
    d = p.dispatch_tool
    at(p, 6)
    d("add_vehicle", {"name": "Clio", "odometer": 40000})
    d("log_fuel", {"amount": 40, "cost": 1800, "odometer": 40000})
    d("log_vehicle_service", {"what": "Oil change", "cost": 3000, "odometer": 40100, "every_km": 10000, "every_months": 12})
    at(p, 7)
    d("log_fuel", {"amount": 20, "cost": 900, "odometer": 40300, "full": False})
    at(p, 8)
    d("log_fuel", {"amount": 30, "cost": 1400, "odometer": 40700})
    at(p, 10)
    d("log_fuel", {"amount": 45, "cost": 2100, "odometer": 41400})
    at(p, 10, 13)


def test_add(planner):
    assert planner.dispatch_tool("add_vehicle", {"name": "Clio", "odometer": "40,000"}).startswith("Vehicle added: Clio at 40,000 km")
    assert "already a vehicle" in planner.dispatch_tool("add_vehicle", {"name": "clio"})
    assert planner.dispatch_tool("add_vehicle", {"name": "Bike", "unit": "miles"}).startswith("Vehicle added: Bike at 0 mi")
    assert planner.dispatch_tool("add_vehicle", {"name": "X", "unit": "furlongs"}).startswith("Vehicle not added")


def test_consumption_is_full_tank_to_full_tank(planner):
    import vehicles, storage
    seed(planner)
    c = vehicles.consumption(storage.load_vehicles()[0])
    # 20 + 30 + 45 litres after the first full tank over 1,400 km
    assert round(c["per100"], 2) == round(95 / 1400 * 100, 2) and c["distance"] == 1400


def test_costs_go_to_spending(planner):
    import storage
    seed(planner)
    spent = [(e["amount"], e["category"], e["date"]) for e in storage.load_spending()]
    assert (3000.0, "car", "2026-06-01") in spent and len(spent) == 5
    planner.dispatch_tool("log_fuel", {"amount": 10, "cost": 500, "odometer": 41500, "log_expense": False})
    assert len(storage.load_spending()) == 5


def test_report(planner):
    seed(planner)
    out = planner.dispatch_tool("get_vehicle_report", {})
    assert out.startswith("Clio [id=") and "odometer 41,400 km" in out
    assert "Consumption: 6.8 per 100 km (full tank to full tank, 1,400 km" in out
    assert "Spent in the last 365 days: fuel 6,200.00, services 3,000.00 over 1,400 km, 6.57 per km." in out
    assert "- Oil change: later (8,700 km to go, 2027-06-01), last 2026-06-01" in out
    assert "fuel 20 (not full)" in out and "[entry=" in out


def test_service_due_by_distance_gets_a_predicted_date(planner):
    d = planner.dispatch_tool
    at(planner, 6)
    d("add_vehicle", {"name": "Van", "odometer": 10000})
    d("log_vehicle_service", {"what": "Tyres", "odometer": 10000, "every_km": 5000})
    at(planner, 9)
    d("log_fuel", {"amount": 40, "odometer": 14200})
    at(planner, 10, 13)
    out = d("get_vehicle_report", {})
    assert "- Tyres: soon (800 km to go, around 2026-10-" in out
    assert "Van: Tyres soon" in d("get_today_agenda", {})


def test_service_due_by_time_and_overdue(planner):
    import nudges
    d = planner.dispatch_tool
    at(planner, 1, 5)
    d("add_vehicle", {"name": "Moto", "odometer": 100})
    d("log_vehicle_service", {"what": "Inspection", "odometer": 100, "every_months": 6})
    at(planner, 10, 13)
    assert "- Inspection: overdue (2026-07-05)" in d("get_vehicle_report", {})
    assert any("Moto: Inspection is overdue" in n for n in nudges._planner_nudges())


def test_week_ahead(planner):
    d = planner.dispatch_tool
    at(planner, 4, 15)
    d("add_vehicle", {"name": "Moto", "odometer": 100})
    d("log_vehicle_service", {"what": "Inspection", "odometer": 100, "every_months": 6})
    at(planner, 10, 13)
    assert "Moto: Inspection due" in d("get_week_ahead", {})


@pytest.mark.parametrize("bad", [{"amount": 0, "odometer": 41500}, {"amount": "x", "odometer": 41500}, {"amount": 10},
                                 {"amount": 10, "odometer": 41000}, {"amount": 10, "odometer": 41500, "full": "maybe"},
                                 {"amount": 10, "odometer": 41500, "date": "2026-05-01"}, {"amount": 10, "odometer": -5},
                                 {"amount": 10, "odometer": 41500, "cost": -1}])
def test_bad_fuel_adds_nothing(planner, bad):
    import storage
    seed(planner)
    before = storage.load_vehicles()
    assert planner.dispatch_tool("log_fuel", bad).startswith("Fuel not logged")
    assert storage.load_vehicles() == before


def test_a_back_dated_reading_must_fit_between_neighbours(planner):
    seed(planner)
    d = planner.dispatch_tool
    assert d("log_fuel", {"amount": 5, "odometer": 40500, "date": "2026-07-15", "log_expense": False}).startswith("Fuel logged")
    assert "a later entry has" in d("log_fuel", {"amount": 5, "odometer": 41000, "date": "2026-07-16"})


@pytest.mark.parametrize("bad", [{"what": "", "odometer": 41500}, {"what": "x", "odometer": 41500, "every_km": 5},
                                 {"what": "x", "odometer": 41500, "every_months": 1.5}, {"what": "x"}])
def test_bad_service(planner, bad):
    seed(planner)
    assert planner.dispatch_tool("log_vehicle_service", bad).startswith("Service not logged")


def test_delete_latest_entry_and_by_id(planner):
    import storage
    d = planner.dispatch_tool
    seed(planner)
    assert d("delete_vehicle_entry", {}).startswith("Removed fuel of 2026-10-01 from Clio.")
    sid = storage.load_vehicles()[0]["services"][0]["id"]
    assert d("delete_vehicle_entry", {"entry": sid}).startswith("Removed Oil change of 2026-06-01")
    assert d("delete_vehicle_entry", {"entry": "zz"}).startswith("Entry not removed")


def test_several_vehicles_need_a_name(planner):
    d = planner.dispatch_tool
    seed(planner)
    d("add_vehicle", {"name": "Bike", "odometer": 5})
    assert d("log_fuel", {"amount": 5, "odometer": 41500}).startswith("Fuel not logged")
    out = d("get_vehicle_report", {})
    assert "Clio [id=" in out and "Bike [id=" in out


def test_year_review(planner):
    seed(planner)
    assert "- On the road: Clio 1,400 km, 9,200.00 on fuel and services" in planner.dispatch_tool("start_year_review", {"year": 2026})


def test_junk_entries_are_ignored(planner):
    import storage
    seed(planner)
    rows = storage.load_vehicles()
    rows[0]["fuel"] += [5, {"date": "bad", "amount": 3, "odometer": 1}, {"date": "2026-10-02", "amount": -1, "odometer": 41450}]
    storage.save_vehicles(rows)
    assert "odometer 41,400 km" in planner.dispatch_tool("get_vehicle_report", {})


def test_no_cost_per_km_over_a_short_distance(planner):
    d = planner.dispatch_tool
    d("add_vehicle", {"name": "New", "odometer": 10})
    d("log_fuel", {"amount": 40, "cost": 1800, "odometer": 60})
    out = d("get_vehicle_report", {})
    assert "over 50 km." in out and "per km" not in out
