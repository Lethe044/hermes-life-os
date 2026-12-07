"""The home inventory."""

from __future__ import annotations

import pytest


def seed(p):
    d = p.dispatch_tool
    d("add_inventory_item", {"name": "OLED TV", "room": "Living room", "value": 30000, "purchased": "2025-11-01",
                             "warranty_months": 24, "receipt": "Email from shop"})
    d("add_inventory_item", {"name": "Laptop", "room": "office", "value": "45,000", "serial": "C02X1"})
    d("add_inventory_item", {"name": "Bike", "room": "hall"})
    d("add_inventory_item", {"name": "Lamp", "room": "office", "value": 50})


def test_add_with_warranty_and_gaps(planner):
    import storage
    out = planner.dispatch_tool("add_inventory_item", {"name": "OLED TV", "room": "Living room", "value": 30000,
                                                       "purchased": "2025-11-01", "warranty_months": 24})
    assert out.startswith("Added to the living room: OLED TV: 30,000.00, bought 2025-11-01 [id=")
    assert "Warranty until 2027-11-01 added to your expiry dates." in out
    assert "Missing for insurance: no serial number, no receipt." in out
    exp = storage.load_expiries()[0]
    assert (exp["name"], exp["date"], exp["category"]) == ("OLED TV warranty", "2027-11-01", "warranty")
    assert storage.load_inventory()[0]["expiry_id"] == exp["id"]


def test_ended_warranty_adds_nothing(planner):
    import storage
    out = planner.dispatch_tool("add_inventory_item", {"name": "Old fridge", "purchased": "2020-01-01", "warranty_months": 24})
    assert out.startswith("Item not added") and "already ended" in out
    assert storage.load_inventory() == [] and storage.load_expiries() == []


def test_same_name_in_the_same_room_is_refused(planner):
    seed(planner)
    assert "already in the office" in planner.dispatch_tool("add_inventory_item", {"name": "laptop", "room": "Office"})
    assert planner.dispatch_tool("add_inventory_item", {"name": "laptop", "room": "bedroom"}).startswith("Added")


def test_rooms_view(planner):
    seed(planner)
    out = planner.dispatch_tool("get_inventory", {})
    assert out.startswith("Home inventory: 4 items, 75,050.00 in total.\nOffice (45,050.00):")
    assert out.index("Office") < out.index("Living room") < out.index("Hall")


def test_insurance_view(planner):
    seed(planner)
    out = planner.dispatch_tool("get_inventory", {"view": "insurance"})
    assert out.startswith("For your insurer: 4 items worth 75,050.00.\nBy room: office 45,050.00, living room 30,000.00, hall 0.00")
    assert "Most valuable:\n- Laptop (office)" in out
    assert "- Bike (hall): no value" in out and "- OLED TV (living room): no serial number" in out
    assert "- Laptop (office): no receipt" in out and "Lamp" not in out.split("Gaps to fill")[1]


def test_no_gaps(planner):
    planner.dispatch_tool("add_inventory_item", {"name": "Ring", "value": 900, "serial": "R1", "receipt": "safe"})
    assert "No gaps:" in planner.dispatch_tool("get_inventory", {"view": "insurance"})


def test_filters(planner):
    d = planner.dispatch_tool
    seed(planner)
    assert "Laptop" in d("get_inventory", {"room": "office"}) and "TV" not in d("get_inventory", {"room": "office"})
    assert "Laptop" in d("get_inventory", {"query": "c02x"})
    assert d("get_inventory", {"query": "piano"}) == "Nothing matches."
    assert d("get_inventory", {"view": "zz"}).startswith("Cannot show the inventory")


def test_update_and_delete(planner):
    d = planner.dispatch_tool
    seed(planner)
    assert "Bike (hall): 1,200.00" in d("update_inventory_item", {"item": "bike", "fields": {"value": 1200}})
    assert d("update_inventory_item", {"item": "bike", "fields": {"colour": "red"}}).startswith("Item not changed")
    assert d("delete_inventory_item", {"item": "tv"}) == "Removed OLED TV from the inventory. Its warranty stays in your expiry dates."


@pytest.mark.parametrize("bad", [{"name": ""}, {"name": "x", "value": -1}, {"name": "x", "value": "lots"},
                                 {"name": "x", "purchased": "2030-01-01"}, {"name": "x", "warranty_months": 0},
                                 {"name": "x", "warranty_months": 1.5}])
def test_bad_input(planner, bad):
    import storage
    assert planner.dispatch_tool("add_inventory_item", bad).startswith("Item not added")
    assert storage.load_inventory() == []


def test_empty(planner):
    assert planner.dispatch_tool("get_inventory", {}).startswith("Your home inventory is empty")
