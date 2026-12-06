"""Home meters."""

from __future__ import annotations

from datetime import datetime

import pytest


def at(p, month, day=1):
    p.set_now(datetime(2026, month, day, 9, 0))


def seed(p, last=158):
    d = p.dispatch_tool
    at(p, 6)
    d("add_meter", {"name": "Water", "unit": "m3", "price": 30, "reading": 100})
    for m, v in ((7, 112), (8, 124), (9, 136), (10, 148)):
        at(p, m)
        d("log_meter_reading", {"value": v})
    at(p, 10, 13)
    if last:
        return d("log_meter_reading", {"value": last})


def test_add(planner):
    assert planner.dispatch_tool("add_meter", {"name": "Power", "unit": "kWh", "price": 2.5}).startswith(
        "Meter added: Power (kWh, 2.5 per kWh) [id=")
    assert "already a meter" in planner.dispatch_tool("add_meter", {"name": "power", "unit": "kWh"})
    assert planner.dispatch_tool("add_meter", {"name": "Gas"}).startswith("Meter not added")


def test_use_per_day_and_jump(planner):
    out = seed(planner)
    assert out == ("Noted: Water 158 on 2026-10-13. Since 2026-10-01: 0.83 m3 a day. "
                   "That is 112% above your usual 0.39: worth a look.")


def test_report(planner):
    seed(planner)
    out = planner.dispatch_tool("get_meter_report", {})
    assert out.startswith("Water (m3) [id=") and "Last reading: 158 on 2026-10-13." in out
    assert "Use: 0.45 m3 a day over the last 90 days, costing 13.55 a day." in out
    assert "This month: about 19 m3, about 557.42 (12 of 31 days measured)." in out
    assert "Watch out: from 2026-10-01 to 2026-10-13" in out
    assert "  2026-10-01 to 2026-10-13: 0.83 m3/day" in out


def test_no_jump_with_steady_use(planner):
    import nudges
    seed(planner, last=153)
    assert "Watch out" not in planner.dispatch_tool("get_meter_report", {})
    assert not any("Water" in n for n in nudges._planner_nudges())


def test_jump_and_reading_nudges(planner):
    import nudges
    seed(planner)
    assert any("Water use is 112% above usual" in n for n in nudges._planner_nudges())
    planner.dispatch_tool("log_meter_reading", {"value": 153, "date": "2026-10-13"})   # steady again
    at(planner, 11, 20)
    assert any("Read the Water meter: the last reading was 2026-10-13." in n for n in nudges._planner_nudges())


def test_readings_cannot_go_down_and_same_day_replaces(planner):
    import storage
    d = planner.dispatch_tool
    seed(planner, last=None)
    assert "cannot go down" in d("log_meter_reading", {"value": 140})
    assert "cannot be higher" in d("log_meter_reading", {"value": 137, "date": "2026-08-15"})
    assert d("log_meter_reading", {"value": 130, "date": "2026-08-15"}).startswith("Noted: Water 130 on 2026-08-15")
    assert d("log_meter_reading", {"value": 129, "date": "2026-08-15"}).startswith("Updated: Water 129")
    assert len(storage.load_meters()[0]["readings"]) == 6


def test_one_reading_is_not_enough(planner):
    planner.dispatch_tool("add_meter", {"name": "Gas", "unit": "m3", "reading": 5})
    assert "needs a second reading" in planner.dispatch_tool("get_meter_report", {})
    planner.dispatch_tool("add_meter", {"name": "Power", "unit": "kWh"})
    out = planner.dispatch_tool("get_meter_report", {})
    assert out.startswith("2 meters:") and "Gas: needs two readings" in out


@pytest.mark.parametrize("bad", [{"value": "x"}, {"value": -1}, {"value": 200, "date": "2026-10-20"}, {}])
def test_bad_reading(planner, bad):
    seed(planner, last=None)
    assert planner.dispatch_tool("log_meter_reading", bad).startswith("Reading not noted")


def test_delete_reading(planner):
    d = planner.dispatch_tool
    seed(planner)
    assert d("delete_meter_reading", {}) == "Removed the Water reading 158 of 2026-10-13."
    assert d("delete_meter_reading", {"reading": "2026-07-01"}).startswith("Removed the Water reading 112")
    assert d("delete_meter_reading", {"reading": "zz"}).startswith("Reading not removed")


def test_year_review(planner):
    seed(planner)
    assert "- At home: Water 58 m3, about 1,740.00 (134 days measured)" in planner.dispatch_tool("start_year_review", {"year": 2026})
