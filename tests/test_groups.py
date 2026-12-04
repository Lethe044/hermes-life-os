"""Shared expenses: splits, balances and settling up."""

from __future__ import annotations

import random

import pytest


def group(p, **kw):
    return p.dispatch_tool("add_expense_group", {"name": "Flat", "members": ["Ali", "Ayse Kaya"], **kw})


def spend(p, amount, **kw):
    return p.dispatch_tool("log_group_expense", {"amount": amount, **kw})


def test_create(planner):
    assert group(planner).startswith("Group Flat created with you, Ali, Ayse Kaya [id=")
    assert "already a group" in group(planner)
    assert planner.dispatch_tool("add_expense_group", {"name": "Solo", "members": ["me"]}).startswith("Group not created")
    assert planner.dispatch_tool("add_expense_group", {"name": "X", "members": "Bo; Cy, I"}).startswith("Group X created with you, Bo, Cy")


def test_equal_split_never_loses_a_cent_and_logs_my_share(planner):
    import storage
    group(planner)
    out = spend(planner, 100, note="dinner")
    assert "100.00 paid by you, split you, Ali, Ayse Kaya" in out
    assert "Your share: Expense logged: 33.34 (shared)" in out and out.endswith("Others owe you 66.66 in Flat.")
    split = storage.load_groups()[0]["expenses"][0]["split"]
    assert sum(split.values()) == 10000 and sorted(split.values()) == [3333, 3333, 3334]
    assert storage.load_spending()[0]["notes"] == "Flat: dinner"


def test_someone_else_pays_for_part_of_the_group(planner):
    import storage
    group(planner)
    out = spend(planner, 60, paid_by="ali", split_among=["ali", "me"], category="taxi", date="2026-10-12")
    assert "60.00 paid by Ali, split Ali, you" in out and out.endswith("You owe 30.00 in Flat.")
    row = storage.load_spending()[0]
    assert (row["amount"], row["category"], row["date"]) == (30.0, "taxi", "2026-10-12")


def test_shares_without_split_among(planner):
    group(planner)
    out = spend(planner, 10, paid_by="ayse", shares={"me": 2, "Ayse": 1})
    assert "split you, Ayse Kaya" in out and "6.67" in out


def test_no_share_logged_when_not_in_split_or_turned_off(planner):
    import storage
    group(planner)
    spend(planner, 40, split_among=["Ali"])
    spend(planner, 40, log_expense=False)
    assert storage.load_spending() == []


def test_balances_plan_and_settling(planner):
    d = planner.dispatch_tool
    group(planner)
    spend(planner, 90)
    spend(planner, 30, paid_by="ali")
    out = d("get_group_balances", {})
    assert "Balances: you +50.00, Ali -10.00, Ayse Kaya -40.00" in out
    assert "- Ayse Kaya pays you 40.00\n- Ali pays you 10.00" in out
    assert d("settle_group_debt", {"from": "ayse"}) == "Recorded: Ayse Kaya paid you 40.00 in Flat. 1 payment still open."
    assert d("settle_group_debt", {"from": "Ali", "to": "me", "amount": 10}).endswith("Everyone is settled up.")
    assert "Everyone is settled up." in d("get_group_balances", {"group": "flat"})


def test_you_pay(planner):
    group(planner)
    spend(planner, 30, paid_by="ali")
    assert "- You pay Ali 10.00" in planner.dispatch_tool("get_group_balances", {})
    assert "you paid Ali 10.00" in planner.dispatch_tool("settle_group_debt", {"from": "me"})


@pytest.mark.parametrize("call", [{"from": "ali"}, {"from": "me", "to": "me", "amount": 5}, {"from": "zed", "amount": 5},
                                  {"from": "ali", "to": "me"}, {"from": "me", "to": "ali", "amount": -1}])
def test_bad_settlements(planner, call):
    group(planner)
    spend(planner, 30, paid_by="ali", split_among=["me", "ali"])
    assert planner.dispatch_tool("settle_group_debt", call).startswith("Payment not recorded")


@pytest.mark.parametrize("bad", [{"amount": 0}, {"amount": "x"}, {"amount": 5, "paid_by": "zed"}, {"amount": 5, "split_among": ["zed"]},
                                 {"amount": 5, "shares": {"me": 0}}, {"amount": 5, "shares": {"me": -1}}, {"amount": 5, "shares": "x"},
                                 {"amount": 5, "date": "2026-10-20"}, {"amount": True}, {"amount": 0.004}])
def test_bad_expense_adds_nothing(planner, bad):
    import storage
    group(planner)
    assert planner.dispatch_tool("log_group_expense", bad).startswith("Expense not logged")
    assert storage.load_groups()[0]["expenses"] == []


def test_group_must_be_named_when_there_are_several(planner):
    d = planner.dispatch_tool
    group(planner)
    d("add_expense_group", {"name": "Trip", "members": ["Bo"]})
    assert spend(planner, 10).startswith("Expense not logged")
    assert "Trip" in spend(planner, 10, group="trip")
    out = d("get_group_balances", {})
    assert out.startswith("2 groups:") and "- Flat: settled" in out and "- Trip: you are owed 5.00" in out


def test_delete_expense(planner):
    import storage
    group(planner)
    spend(planner, 30, note="a")
    spend(planner, 60, note="b")
    assert "Removed 60.00 (b, 2026-10-13) from Flat" in planner.dispatch_tool("delete_group_expense", {})
    eid = storage.load_groups()[0]["expenses"][0]["id"]
    assert "30.00" in planner.dispatch_tool("delete_group_expense", {"expense": eid})
    assert planner.dispatch_tool("delete_group_expense", {}).startswith("Expense not removed")


def test_junk_expenses_are_ignored(planner):
    import storage
    group(planner)
    rows = storage.load_groups()
    rows[0]["expenses"] = [5, {"amount": 100, "paid_by": "zed", "split": {"me": 100}},
                           {"amount": 100, "paid_by": "me", "split": {"me": 50}},
                           {"id": "ok", "date": "2026-10-13", "amount": 100, "paid_by": "me", "split": {"Ali": 100}}]
    storage.save_groups(rows)
    assert "Balances: you +1.00, Ali -1.00" in planner.dispatch_tool("get_group_balances", {})


def test_split_and_plan_properties():
    import groups
    rng = random.Random(7)
    for _ in range(300):
        members = [f"m{i}" for i in range(rng.randint(2, 8))]
        cents = rng.randint(1, 10 ** 7)
        weights = {m: rng.randint(0, 5) for m in members}
        weights[members[0]] = max(1, weights[members[0]])
        assert sum(groups.split_amount(cents, members).values()) == cents
        assert sum(groups.split_amount(cents, members, weights).values()) == cents
        net = {m: rng.randint(-5000, 5000) for m in members[1:]}
        net[members[0]] = -sum(net.values())
        plan = groups.transfers(net)
        assert len(plan) <= len(members) - 1
        after = dict(net)
        for a, b, c in plan:
            assert c > 0
            after[a] += c
            after[b] -= c
        assert all(v == 0 for v in after.values())
