"""Pet care."""

from __future__ import annotations

from datetime import datetime

import pytest


def at(p, month, day=1, year=2026):
    p.set_now(datetime(year, month, day, 9, 0))


def seed(p):
    d = p.dispatch_tool
    at(p, 3)
    d("add_pet", {"name": "Luna", "species": "Cat", "birthday": "2023-10-18", "notes": "Indoor"})
    d("log_pet_weight", {"kg": 4.2})
    d("log_pet_care", {"what": "Rabies vaccine", "kind": "vaccine", "every_months": 12})
    d("log_pet_care", {"what": "Vet check-up", "kind": "vet", "notes": "All fine"})
    d("log_pet_care", {"what": "Flea treatment", "kind": "flea", "every_months": 3})
    at(p, 7)
    d("log_pet_weight", {"kg": "4,8"})
    d("log_pet_care", {"what": "Scratching the left ear", "notes": "since a week"})
    at(p, 10, 13)
    d("log_pet_weight", {"kg": 4.9})


def test_add(planner):
    d = planner.dispatch_tool
    assert d("add_pet", {"name": "Luna", "species": "Cat"}).startswith("Pet added: Luna (cat) [id=")
    assert "already a pet" in d("add_pet", {"name": "luna"})
    assert d("add_pet", {"name": "Rex", "birthday": "2030-01-01"}).startswith("Pet not added")
    assert d("add_pet", {"name": "Rex", "birthday": "soon"}).startswith("Pet not added")


def test_profile(planner):
    seed(planner)
    out = planner.dispatch_tool("get_pets", {})
    assert out.startswith("Luna (cat), 2 years old [id=")
    assert "Weight: 4.9 kg on 2026-10-13 (+2.1% since 2026-07-01)." in out
    assert "- Flea treatment: overdue since 2026-06-01 (last 2026-03-01)" in out
    assert "- Rabies vaccine: next 2027-03-01 (last 2026-03-01)" in out


def test_young_pets_are_counted_in_months(planner):
    planner.dispatch_tool("add_pet", {"name": "Bo", "birthday": "2026-03-20"})
    assert "Bo, 6 months old" in planner.dispatch_tool("get_pets", {})


def test_repeat_carries_over_to_a_later_entry_without_a_schedule(planner):
    seed(planner)
    planner.dispatch_tool("log_pet_care", {"what": "flea treatment", "kind": "treatment"})
    assert "- Flea treatment: next 2027-01-13 (last 2026-10-13)" in planner.dispatch_tool("get_pets", {})


def test_vet_visit_page(planner):
    d = planner.dispatch_tool
    seed(planner)
    d("add_supply", {"name": "Luna food", "quantity": 20, "per_day": 1, "unit": "pouches"})
    d("add_supply", {"name": "Lunar lamp oil", "quantity": 5, "per_day": 1})
    out = d("prepare_vet_visit", {})
    assert out.startswith("For the vet: Luna (cat), 2 years old\nLast vet visit: 2026-03-01 (Vet check-up).")
    assert "Weight: 4.2 kg (2026-03-01), 4.8 kg (2026-07-01), 4.9 kg (2026-10-13)" in out
    assert "Worth mentioning: weight up" not in out          # +2.1% is not worth mentioning
    assert "- 2026-07-01: Scratching the left ear (since a week)" in out
    assert "Due around now: Flea treatment (2026-06-01)" in out
    assert "Supply: Luna food: 20 pouches left" in out and "Lunar" not in out


def test_vet_visit_mentions_a_big_weight_change(planner):
    d = planner.dispatch_tool
    at(planner, 6)
    d("add_pet", {"name": "Rex"})
    d("log_pet_weight", {"kg": 30})
    at(planner, 9)
    d("log_pet_weight", {"kg": 27})
    out = d("prepare_vet_visit", {})
    assert "No vet visit logged; showing the last 12 months." in out and "Worth mentioning: weight down 10% since 2026-06-01." in out


def test_reminders(planner):
    import nudges
    d = planner.dispatch_tool
    seed(planner)
    assert any("Luna: Flea treatment was due 2026-06-01." in n for n in nudges._planner_nudges())
    assert "Luna: Flea treatment overdue since 2026-06-01" in d("get_today_agenda", {})
    week = d("get_week_ahead", {})
    assert "Luna: Flea treatment due" in week and "Luna's birthday (3)" in week


def test_same_day_weight_replaces(planner):
    import storage
    seed(planner)
    planner.dispatch_tool("log_pet_weight", {"kg": 5})
    assert [w["kg"] for w in storage.load_pets()[0]["weights"]][-1] == 5 and len(storage.load_pets()[0]["weights"]) == 3


@pytest.mark.parametrize("call", [("log_pet_weight", {"kg": 0}), ("log_pet_weight", {"kg": "heavy"}),
                                  ("log_pet_weight", {"kg": 4, "date": "2026-10-20"}),
                                  ("log_pet_care", {"what": "x", "kind": "party"}), ("log_pet_care", {"what": ""}),
                                  ("log_pet_care", {"what": "x", "every_months": 0}), ("log_pet_care", {"what": "x", "every_months": 1.5})])
def test_bad_input_changes_nothing(planner, call):
    import storage
    seed(planner)
    before = storage.load_pets()
    assert planner.dispatch_tool(*call).startswith(("Weight not logged", "Care not logged"))
    assert storage.load_pets() == before


def test_delete_latest_and_by_id(planner):
    import storage
    d = planner.dispatch_tool
    seed(planner)
    assert d("delete_pet_entry", {}) == "Removed 4.9 kg of 2026-10-13 from Luna."
    cid = storage.load_pets()[0]["care"][0]["id"]
    assert d("delete_pet_entry", {"entry": cid}) == "Removed Rabies vaccine of 2026-03-01 from Luna."
    assert d("delete_pet_entry", {"entry": "zz"}).startswith("Entry not removed")


def test_several_pets_need_a_name(planner):
    d = planner.dispatch_tool
    seed(planner)
    d("add_pet", {"name": "Rex", "species": "dog"})
    assert d("log_pet_weight", {"kg": 3}).startswith("Weight not logged")
    out = d("get_pets", {})
    assert "Luna (cat)" in out and "Rex (dog)" in out
    assert d("get_pets", {"pet": "rex"}).startswith("Rex (dog)")
