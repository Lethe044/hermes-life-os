"""Cost per use of subscriptions."""

from __future__ import annotations

import pytest


def sub(p, name="Gym", amount=30):
    p.dispatch_tool("add_subscription", {"name": name, "amount": amount})


def use(p, date=None, name="gym"):
    return p.dispatch_tool("log_subscription_use", {"subscription": name, **({"date": date} if date else {})})


def value(p, **kw):
    return p.dispatch_tool("get_subscription_value", kw)


def test_one_use_per_day(planner):
    import storage
    sub(planner)
    assert use(planner) == "Noted: used Gym on 2026-10-13."
    assert "already marked" in use(planner)
    assert storage.load_subscriptions()[0]["uses"] == ["2026-10-13"]


def test_untracked_and_early_are_not_judged(planner):
    sub(planner)
    assert "no use logged yet" in value(planner) and "unused" not in value(planner)
    use(planner, "2026-10-01")
    assert "tracked for 13 days, a verdict needs 28" in value(planner)


def test_cost_per_day_of_use(planner):
    sub(planner)
    for day in ("2026-07-16", "2026-09-01", "2026-10-01"):   # 2026-07-16 is the 90th day back
        use(planner, day)
    # 30/month over 90 days = 88.71, over 3 days of use
    assert "29.57 per day of use (3 days in 90), 30.00/month" in value(planner)


def test_unused_subscription_is_reported_with_yearly_cost(planner):
    sub(planner)
    use(planner, "2026-01-10")
    out = value(planner)
    assert "1 subscription unused, 30.00/month (360.00/year)" in out and "last 2026-01-10" in out


def test_cancelled_subscriptions_are_left_out(planner):
    sub(planner)
    planner.dispatch_tool("cancel_subscription", {"subscription": "gym"})
    assert "cancelled" in use(planner)
    assert value(planner).startswith("No active subscriptions")


@pytest.mark.parametrize("call", [{"subscription": "zzz"}, {"subscription": "gym", "date": "2026-10-20"},
                                  {"subscription": "gym", "date": "bad"}, {}])
def test_bad_use_is_refused(planner, call):
    sub(planner)
    assert planner.dispatch_tool("log_subscription_use", call).startswith("Use not logged")


@pytest.mark.parametrize("days", [1, 27, 366, 30.5, "x", True])
def test_bad_window(planner, days):
    assert value(planner, days=days).startswith("Cannot work out")


def test_junk_use_values_are_ignored(planner):
    import storage
    sub(planner)
    rows = storage.load_subscriptions()
    rows[0]["uses"] = ["nope", 5, "2099-01-01", None]
    storage.save_subscriptions(rows)
    assert "no use logged yet" in value(planner)
    rows[0]["uses"] = "text"
    storage.save_subscriptions(rows)
    assert "no use logged yet" in value(planner)


def test_uses_survive_editing_and_paying(planner):
    import storage
    sub(planner)
    use(planner)
    planner.dispatch_tool("update_subscription", {"subscription": "gym", "fields": {"amount": 40}})
    planner.dispatch_tool("pay_subscription", {"subscription": "gym"})
    assert storage.load_subscriptions()[0]["uses"] == ["2026-10-13"]
