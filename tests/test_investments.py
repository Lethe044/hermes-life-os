"""The manual investment portfolio."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest


class Ctx:
    def __init__(self, planner):
        import investments
        import storage
        self.m, self.s, self.p = investments, storage, planner

    def d(self, name, inp=None):
        return self.m.run_tool(name, {} if inp is None else inp)

    def at(self, month, day=1, year=2026):
        self.p.set_now(datetime(year, month, day, 9, 0))

    def rows(self):
        return self.s.load_portfolio()

    def row(self, name):
        return next(r for r in self.rows() if isinstance(r, dict) and r.get("name") == name)


@pytest.fixture()
def inv(planner):
    return Ctx(planner)


def seed(c):
    c.at(6)
    c.d("add_holding", {"name": "Vanguard FTSE All-World", "symbol": "vwce", "asset_class": "etf", "units": 10,
                        "price": 100, "fee": 1})
    c.d("add_holding", {"name": "Bitcoin", "symbol": "BTC", "asset_class": "crypto", "units": 0.05, "price": 60000})
    c.d("add_holding", {"name": "Bund 2030", "asset_class": "bond", "units": 10, "price": 95})
    c.at(10, 13)
    c.d("log_trade", {"holding": "vwce", "kind": "buy", "units": 10, "price": 110})
    c.d("log_trade", {"holding": "vwce", "kind": "sell", "units": 5, "price": 120, "fee": 2})
    c.d("log_trade", {"holding": "VWCE", "kind": "dividend", "amount": 12.5})
    c.d("update_price", {"holding": "btc", "price": 62000})


def ids(c):
    return {r["name"]: r["id"] for r in c.rows() if isinstance(r, dict) and r.get("name")}


# ------------------------------------------------------------------ adding

def test_add_holding_with_a_first_buy(inv):
    out = inv.d("add_holding", {"name": "Vanguard FTSE All-World", "symbol": "vwce", "asset_class": "ETF",
                                "units": "10", "price": "1,000.5", "fee": 1, "date": "2026-09-01"})
    r = inv.rows()[0]
    t = r["trades"][0]
    assert out == (f"Holding added: Vanguard FTSE All-World (VWCE, funds) [id={r['id']}]. "
                   f"Bought 10 at 1,000.50 on 2026-09-01 [trade={t['id']}].")
    assert {k: r[k] for k in ("name", "symbol", "asset_class", "price", "price_date", "created")} == {
        "name": "Vanguard FTSE All-World", "symbol": "VWCE", "asset_class": "funds", "price": 1000.5,
        "price_date": "2026-09-01", "created": "2026-10-13"}
    assert {k: t[k] for k in ("date", "kind", "units", "price", "amount", "fee")} == {
        "date": "2026-09-01", "kind": "buy", "units": 10.0, "price": 1000.5, "amount": 10005.0, "fee": 1.0}
    assert inv.m.valid(r) and inv.m.repair_hint(r) is None


def test_add_holding_without_a_buy_and_class_aliases(inv):
    assert inv.d("add_holding", {"name": "Apple", "symbol": "aapl", "asset_class": "equity"}).endswith(
        "Log buys with log_trade.")
    out = inv.d("add_holding", {"name": "Flat", "asset_class": "Real Estate", "price": 250000})
    assert "Flat (real estate)" in out and out.endswith("Price 250,000.00 on 2026-10-13. Log buys with log_trade.")
    inv.d("add_holding", {"name": "Misc"})
    inv.d("add_holding", {"name": "Krugerrand", "asset_class": "precious metals"})
    classes = {r["name"]: r["asset_class"] for r in inv.rows()}
    assert classes == {"Apple": "stocks", "Flat": "real_estate", "Misc": "other", "Krugerrand": "gold"}
    assert inv.row("Apple")["price"] is None and inv.row("Apple")["trades"] == []


@pytest.mark.parametrize("inp, reason", [
    ({"name": "vanguard ftse all-world"}, "already a holding called"),
    ({"name": "Other", "symbol": "VWCE"}, "already a holding with the symbol VWCE"),
    ({"name": "X", "units": 5}, "give the price paid with the units"),
    ({"name": "X", "price": 5, "fee": 1}, "a fee needs a first buy"),
    ({"name": "X", "asset_class": "tulips"}, "asset_class must be one of stocks, bonds, funds"),
    ({"name": "X", "units": 1, "price": 1, "date": "2026-10-14"}, "in the future"),
    ({"name": "X", "units": 1, "price": 1, "date": "2025-01-01"}, "more than 365 days ago"),
    ({"name": "X", "units": -1, "price": 1}, "units must be a number above 0"),
    ({"name": "X", "units": True, "price": 1}, "units must be a number above 0"),
    ({"name": "X", "units": 1, "price": "abc"}, "price must be a number."),
    ({"name": "X", "units": 1, "price": 0}, "price must be a number above 0"),
    ({"name": ["X"]}, "the name must be text"),
    ({"name": "   "}, "the name cannot be empty"),
    ({"name": "X" * 61}, "at most 60 characters"),
    ({"name": "X", "symbol": {"a": 1}}, "the symbol must be text"),
    ({"name": "X", "asset_class": 7}, "asset_class must be one of"),
])
def test_add_holding_refusals_leave_the_store_unchanged(inv, inp, reason):
    inv.d("add_holding", {"name": "Vanguard FTSE All-World", "symbol": "VWCE", "units": 1, "price": 1})
    before = json.dumps(inv.rows())
    out = inv.d("add_holding", inp)
    assert out.startswith("Holding not added: ") and reason in out
    assert json.dumps(inv.rows()) == before


# ------------------------------------------------------------------ trades

def test_buy_sell_dividend_messages_and_average_cost(inv):
    inv.at(6)
    inv.d("add_holding", {"name": "Vanguard FTSE All-World", "symbol": "VWCE", "units": 10, "price": 100, "fee": 1})
    inv.at(10, 13)
    out = inv.d("log_trade", {"holding": "vwce", "kind": "bought", "units": 10, "price": 110})
    t = inv.rows()[0]["trades"][-1]
    assert out == f"Bought 10 VWCE at 110.00 on 2026-10-13 [trade={t['id']}]. Now 20 units, average cost 105.05."
    out = inv.d("log_trade", {"holding": "vwce", "kind": "sell", "units": 5, "price": 120, "fee": 2})
    t = inv.rows()[0]["trades"][-1]
    # 5 x 120 - 2 fee - 5 x 105.05 average cost
    assert out == (f"Sold 5 VWCE at 120.00, fee 2.00 on 2026-10-13 [trade={t['id']}]. Realized gain +72.75. "
                   f"Now 15 units, average cost 105.05.")
    out = inv.d("log_trade", {"holding": "vwce", "kind": "dividends", "amount": "12.5"})
    t = inv.rows()[0]["trades"][-1]
    assert out == f"Dividend of 12.50 from VWCE on 2026-10-13 [trade={t['id']}]."
    assert t["units"] is None and t["price"] is None and t["amount"] == 12.5
    pos = inv.m.position(inv.rows()[0])
    assert pos["units"] == 15 and round(pos["cost"], 2) == 1575.75
    assert inv.rows()[0]["price"] == 120 and inv.rows()[0]["price_date"] == "2026-10-13"


def test_selling_everything_and_a_loss(inv):
    inv.d("add_holding", {"name": "Tesla", "symbol": "TSLA", "asset_class": "stocks", "units": 2, "price": 300, "date": "2026-10-01"})
    out = inv.d("log_trade", {"holding": "tsla", "kind": "sell", "units": 2, "price": 250})
    assert "Realized loss -100.00. No units left." in out
    pos = inv.m.position(inv.rows()[0])
    assert pos["units"] == 0 and pos["cost"] == 0
    assert f"- Tesla (TSLA, stocks): no units held [id={inv.rows()[0]['id']}]" in inv.d("get_portfolio")
    assert "\nThis year: realized losses -100.00.\n" in inv.d("get_portfolio")
    assert inv.m.year_lines(2026) == ["Investments: realized losses -100.00."]


def test_selling_more_than_held_is_refused_in_date_order(inv):
    inv.d("add_holding", {"name": "Apple", "symbol": "AAPL", "units": 10, "price": 100, "date": "2026-10-01"})
    before = json.dumps(inv.rows())
    out = inv.d("log_trade", {"holding": "aapl", "kind": "sell", "units": 11, "price": 100})
    assert out == "Trade not logged: you hold only 10 units of AAPL on 2026-10-13, so 11 cannot be sold then."
    out = inv.d("log_trade", {"holding": "aapl", "kind": "sell", "units": 1, "price": 100, "date": "2026-09-30"})
    assert out == "Trade not logged: you hold only 0 units of AAPL on 2026-09-30, so 1 cannot be sold then."
    assert json.dumps(inv.rows()) == before
    # a later sell must still be covered after a back-dated sell
    inv.d("log_trade", {"holding": "aapl", "kind": "sell", "units": 8, "price": 100, "date": "2026-10-10"})
    out = inv.d("log_trade", {"holding": "aapl", "kind": "sell", "units": 3, "price": 100, "date": "2026-10-05"})
    assert out == "Trade not logged: you hold only 7 units of AAPL on 2026-10-10, so 8 cannot be sold then."


def test_trades_are_applied_in_date_order_and_old_prices_do_not_replace_newer(inv):
    inv.d("add_holding", {"name": "Apple", "symbol": "AAPL", "units": 10, "price": 100})
    inv.d("log_trade", {"holding": "aapl", "kind": "sell", "units": 5, "price": 100})
    # back-dated buy: comes first, so the sale above uses an average cost of 75
    inv.d("log_trade", {"holding": "aapl", "kind": "buy", "units": 10, "price": 50, "date": "2026-09-01"})
    r = inv.rows()[0]
    pos = inv.m.position(r)
    assert pos["units"] == 15 and pos["cost"] == 1125 and pos["realized"] == [("2026-10-13", 125.0)]
    assert r["price"] == 100 and r["price_date"] == "2026-10-13"
    assert [t["date"] for t in inv.m.trades(r)] == ["2026-09-01", "2026-10-13", "2026-10-13"]


@pytest.mark.parametrize("inp, reason", [
    ({"holding": "aapl", "kind": "swap", "units": 1, "price": 1}, "kind must be buy, sell or dividend"),
    ({"holding": "aapl", "kind": None, "units": 1, "price": 1}, "kind must be buy, sell or dividend"),
    ({"holding": "aapl", "kind": "buy", "units": 0, "price": 1}, "units must be a number above 0"),
    ({"holding": "aapl", "kind": "buy", "units": 1}, "give the price"),
    ({"holding": "aapl", "kind": "buy", "units": 1, "price": -3}, "price must be a number above 0"),
    ({"holding": "aapl", "kind": "buy", "units": 1, "price": 1, "fee": -1}, "fee must be a number from 0"),
    ({"holding": "aapl", "kind": "buy", "units": 1, "price": 1, "amount": 5}, "amount is for dividends"),
    ({"holding": "aapl", "kind": "dividend"}, "give the amount"),
    ({"holding": "aapl", "kind": "dividend", "amount": 0}, "amount must be a number above 0"),
    ({"holding": "aapl", "kind": "dividend", "amount": 5, "units": 1}, "takes only the amount"),
    ({"holding": "aapl", "kind": "dividend", "amount": 5, "fee": 1}, "takes only the amount"),
    ({"holding": "aapl", "kind": "buy", "units": 1, "price": 1, "date": "tomorrow"}, "not a valid date"),
    ({"holding": "aapl", "kind": "buy", "units": 1, "price": 1, "date": "2026-10-20"}, "in the future"),
    ({"holding": "nothing", "kind": "buy", "units": 1, "price": 1}, "no holding matches 'nothing'"),
    ({"holding": "a", "kind": "buy", "units": 1, "price": 1}, "matches 2 holdings"),
    ({"kind": "buy", "units": 1, "price": 1}, "say which holding"),
    ({"holding": "Broken", "kind": "buy", "units": 1, "price": 1}, "cannot be read"),
])
def test_trade_refusals_leave_the_store_unchanged(inv, inp, reason):
    inv.d("add_holding", {"name": "Apple", "symbol": "AAPL", "units": 1, "price": 1})
    inv.d("add_holding", {"name": "Amazon", "symbol": "AMZN"})
    inv.s.save_portfolio(inv.rows() + [{"id": "brk", "name": "Broken", "asset_class": "beanies"}])
    before = json.dumps(inv.rows())
    out = inv.d("log_trade", inp)
    assert out.startswith("Trade not logged: ") and reason in out
    assert json.dumps(inv.rows()) == before


def test_the_only_holding_needs_no_name_and_refs_by_symbol_or_id(inv):
    inv.d("add_holding", {"name": "Apple", "symbol": "AAPL"})
    assert inv.d("log_trade", {"kind": "buy", "units": 1, "price": 5}).startswith("Bought 1 AAPL at 5.00")
    rid = inv.rows()[0]["id"]
    inv.d("add_holding", {"name": "Gold bar", "symbol": "XAU", "asset_class": "gold"})
    assert inv.d("log_trade", {"holding": rid, "kind": "buy", "units": 1, "price": 5}).startswith("Bought 1 AAPL")
    assert inv.d("log_trade", {"holding": "xau", "kind": "buy", "units": 1, "price": 5}).startswith("Bought 1 XAU")
    assert inv.d("log_trade", {"holding": "gold", "kind": "buy", "units": 1, "price": 5}).startswith("Bought 1 XAU")


# ------------------------------------------------------------------ prices

def test_update_price(inv):
    inv.d("add_holding", {"name": "Apple", "symbol": "AAPL", "units": 10, "price": 100, "date": "2026-10-01"})
    assert inv.d("update_price", {"holding": "aapl", "price": "110"}) == (
        "AAPL price set to 110.00 on 2026-10-13. Value 1,100.00, unrealized gain +100.00 (+10.0%).")
    before = json.dumps(inv.rows())
    assert inv.d("update_price", {"holding": "aapl", "price": 90, "date": "2026-10-05"}) == (
        "Price not updated: AAPL already has a newer price (110.00 on 2026-10-13).")
    for bad in (None, -1, "x", True, [1], float("nan")):
        assert inv.d("update_price", {"holding": "aapl", "price": bad}).startswith("Price not updated: ")
    assert json.dumps(inv.rows()) == before
    assert inv.d("update_price", {"holding": "aapl", "price": 0}).startswith("AAPL price set to 0.00")
    inv.d("add_holding", {"name": "Shiba", "asset_class": "crypto"})
    assert inv.d("update_price", {"holding": "shiba", "price": 0.000012}) == "Shiba price set to 0.000012 on 2026-10-13."


# ------------------------------------------------------------------ portfolio view

def test_portfolio_overview(inv):
    seed(inv)
    i = ids(inv)
    assert inv.d("get_portfolio").split("\n") == [
        "Portfolio: 3 holdings, value 5,850.00, cost 5,525.75, unrealized gain +324.25 (+5.9%).",
        f"- Bitcoin (BTC, crypto): 0.05 units at 62,000.00 = 3,100.00, 53.0% of total; cost 3,000.00, "
        f"gain +100.00 (+3.3%) [id={i['Bitcoin']}]",
        f"- Vanguard FTSE All-World (VWCE, funds): 15 units at 120.00 = 1,800.00, 30.8% of total; cost 1,575.75, "
        f"gain +224.25 (+14.2%) [id={i['Vanguard FTSE All-World']}]",
        f"- Bund 2030 (bonds): 10 units at 95.00 = 950.00, 16.2% of total; cost 950.00, gain +0.00 (+0.0%), "
        f"price from 134 days ago [id={i['Bund 2030']}]",
        "This year: realized gains +72.75, dividends 12.50.",
        "Allocation:",
        "- crypto: 3,100.00 = 53.0%",
        "- funds: 1,800.00 = 30.8%",
        "- bonds: 950.00 = 16.2%",
        "No target allocation: set one with set_target_allocation.",
    ]


def test_price_age_is_shown_after_30_days(inv):
    inv.d("add_holding", {"name": "A", "units": 1, "price": 10, "date": "2026-09-13"})
    inv.d("add_holding", {"name": "B", "units": 1, "price": 10, "date": "2026-09-12"})
    out = inv.d("get_portfolio")
    assert "price from 31 days ago" in out and "price from 30 days ago" not in out


def test_a_holding_without_price_and_empty_store(inv):
    assert inv.d("get_portfolio") == "No holdings yet. Add one with add_holding."
    assert inv.d("get_portfolio", {"holding": "x"}) == "No holdings yet. Add one with add_holding."
    inv.d("add_holding", {"name": "Startup shares"})
    r = inv.rows()[0]
    assert inv.d("get_portfolio").split("\n") == [
        "Portfolio: 1 holding, value 0.00, cost 0.00, unrealized gain +0.00.",
        f"- Startup shares (other): no units held [id={r['id']}]",
        "No target allocation: set one with set_target_allocation.",
    ]
    r["trades"] = [{"id": "t1", "date": "2026-10-01", "kind": "buy", "units": 3, "price": 2, "amount": 6, "fee": 0}]
    inv.s.save_portfolio([r])
    assert f"- Startup shares (other): 3 units, no price yet; cost 6.00 [id={r['id']}]" in inv.d("get_portfolio")
    assert "Price: none yet (update_price)" in inv.d("get_portfolio", {"holding": "startup"})


def test_holding_detail(inv):
    seed(inv)
    r = inv.row("Vanguard FTSE All-World")
    t = [x["id"] for x in r["trades"]]
    assert inv.d("get_portfolio", {"holding": "vwce"}).split("\n") == [
        f"Vanguard FTSE All-World (VWCE, funds) [id={r['id']}]",
        "Units: 15, average cost 105.05, cost basis 1,575.75",
        "Price: 120.00 on 2026-10-13; value 1,800.00, unrealized gain +224.25 (+14.2%)",
        "All time: realized gains +72.75, dividends 12.50",
        "Trades:",
        f"  2026-06-01 buy 10 at 100.00, fee 1.00 [trade={t[0]}]",
        f"  2026-10-13 buy 10 at 110.00 [trade={t[1]}]",
        f"  2026-10-13 sell 5 at 120.00, fee 2.00 [trade={t[2]}]",
        f"  2026-10-13 dividend 12.50 [trade={t[3]}]",
    ]
    assert "Cannot show the portfolio: no holding matches 'zzz'" in inv.d("get_portfolio", {"holding": "zzz"})


def test_holding_detail_shows_the_latest_20_trades(inv):
    inv.d("add_holding", {"name": "Apple"})
    for n in range(23):
        inv.d("log_trade", {"kind": "buy", "units": n + 1, "price": 1, "date": f"2026-09-{n + 1:02d}"})
    out = inv.d("get_portfolio", {"holding": "apple"})
    assert "  (3 older not shown)" in out and "2026-09-03 buy" not in out and "2026-09-04 buy 4 at 1.00" in out
    assert out.count("[trade=") == 20


# ------------------------------------------------------------------ targets and rebalancing

def test_set_target_allocation_is_one_row_that_holding_readers_skip(inv):
    seed(inv)
    out = inv.d("set_target_allocation", {"targets": {"crypto": 30, "ETF": 50, "bonds": 20}})
    assert out == ("Target allocation set: bonds 20%, funds 50%, crypto 30%. "
                   "Portfolio off target: crypto is 23.0 points over (see suggest_rebalance).")
    tr = [r for r in inv.rows() if r.get("kind") == "targets"]
    assert len(tr) == 1 and tr[0]["targets"] == {"bonds": 20, "funds": 50, "crypto": 30}
    assert inv.m.valid(tr[0]) and inv.m.repair_hint(tr[0]) is None and inv.m.search_text(tr[0]) == ""
    first_id = tr[0]["id"]
    inv.d("set_target_allocation", {"targets": {"crypto": 53, "funds": 31, "bonds": 16}})
    tr = [r for r in inv.rows() if r.get("kind") == "targets"]
    assert len(tr) == 1 and tr[0]["id"] == first_id
    assert len(inv.m.holdings()) == 3
    assert "Portfolio: 3 holdings" in inv.d("get_portfolio")


@pytest.mark.parametrize("targets, stored", [
    ({"stocks": 0.6, "bonds": 0.4}, {"stocks": 60, "bonds": 40}),
    ({"stocks": "33.3%", "bonds": 33.3, "gold": "33.4"}, {"stocks": 33.3, "bonds": 33.3, "gold": 33.4}),
    ('{"stocks": 70, "crypto": 29.6}', {"stocks": 70, "crypto": 29.6}),
    ({"stocks": 100, "cash": 0}, {"stocks": 100}),
])
def test_target_formats(inv, targets, stored):
    assert inv.d("set_target_allocation", {"targets": targets}).startswith("Target allocation set: ")
    assert inv.m.targets() == stored


@pytest.mark.parametrize("targets, reason", [
    ({"stocks": 60, "bonds": 30}, "the targets add up to 90%, not 100%"),
    ({"stocks": 60, "bonds": 40.6}, "add up to 100.6%"),
    ({"stocks": 60, "tulips": 40}, "asset_class must be one of"),
    ({"etf": 60, "funds": 40}, "funds is given twice"),
    ({"stocks": -10, "bonds": 110}, "must be a number from 0 and up to 100"),
    ({"stocks": True}, "must be a number"),
    ({"stocks": [100]}, "must be a number"),
    ({}, "targets must be a mapping"),
    ([60, 40], "targets must be a mapping"),
    ("{not json", "targets must be a mapping"),
    (None, "targets must be a mapping"),
])
def test_target_refusals_leave_the_store_unchanged(inv, targets, reason):
    inv.d("set_target_allocation", {"targets": {"stocks": 100}})
    before = json.dumps(inv.rows())
    out = inv.d("set_target_allocation", {"targets": targets})
    assert out.startswith("Targets not set: ") and reason in out
    assert json.dumps(inv.rows()) == before


def test_portfolio_shows_target_vs_actual(inv):
    seed(inv)
    inv.d("set_target_allocation", {"targets": {"funds": 50, "crypto": 30, "stocks": 20}})
    out = inv.d("get_portfolio")
    assert out.split("Allocation (target vs actual):\n")[1].split("\n") == [
        "- crypto: 3,100.00 = 53.0% (target 30%, drift +23.0 points)",
        "- funds: 1,800.00 = 30.8% (target 50%, drift -19.2 points)",
        "- bonds: 950.00 = 16.2% (target 0%, drift +16.2 points)",
        "- stocks: 0.00 = 0.0% (target 20%, drift -20.0 points)",
    ]


def test_suggest_rebalance(inv):
    assert inv.d("suggest_rebalance").startswith("No target allocation yet. Set one with set_target_allocation")
    inv.d("set_target_allocation", {"targets": {"stocks": 100}})
    assert inv.d("suggest_rebalance") == ("Nothing to rebalance yet: no holding has a value "
                                          "(log buys and prices first).")
    seed(inv)
    inv.d("set_target_allocation", {"targets": {"funds": 53, "crypto": 30, "bonds": 17}})
    before = json.dumps(inv.rows())
    assert inv.d("suggest_rebalance").split("\n") == [
        "Rebalance toward your targets (total 5,850.00):",
        "- bonds: 16.2% now, target 17%: on target",
        "- funds: 30.8% now, target 53%: buy 1,300.50",
        "- crypto: 53.0% now, target 30%: sell 1,345.00",
        "Nothing is traded for you: log what you do with log_trade.",
    ]
    assert json.dumps(inv.rows()) == before
    inv.d("set_target_allocation", {"targets": {"crypto": 53, "funds": 31, "bonds": 16}})
    assert inv.d("suggest_rebalance").endswith("Every class is within 2 points of its target: nothing to do.")


# ------------------------------------------------------------------ deleting

def test_delete_trade(inv):
    inv.d("add_holding", {"name": "Apple", "symbol": "AAPL", "units": 10, "price": 100, "date": "2026-10-01"})
    inv.d("log_trade", {"kind": "sell", "units": 4, "price": 110, "date": "2026-10-10"})
    inv.d("log_trade", {"kind": "dividend", "amount": 3, "date": "2026-10-05"})
    trades = inv.rows()[0]["trades"]
    buy, sell, div = trades
    # the latest by date is the sell, though the dividend was logged last
    assert inv.d("delete_trade", {"holding": "aapl"}) == f"Removed the sell of 4 AAPL on 2026-10-10 [trade={sell['id']}]."
    assert inv.d("delete_trade", {"holding": "aapl", "trade": div["id"]}) == (
        f"Removed the dividend of 3.00 from AAPL on 2026-10-05 [trade={div['id']}].")
    assert inv.d("delete_trade", {"holding": "aapl", "trade": "nope"}).startswith("Trade not removed: no trade 'nope'")
    assert inv.d("delete_trade", {"holding": "aapl"}).startswith("Removed the buy of 10 AAPL")
    assert inv.d("delete_trade", {"holding": "aapl"}) == "Trade not removed: Apple has no trades."


def test_delete_trade_refuses_to_leave_a_sell_uncovered(inv):
    inv.d("add_holding", {"name": "Apple", "symbol": "AAPL", "units": 10, "price": 100, "date": "2026-10-01"})
    inv.d("log_trade", {"kind": "sell", "units": 4, "price": 110, "date": "2026-10-10"})
    buy = inv.rows()[0]["trades"][0]
    before = json.dumps(inv.rows())
    assert inv.d("delete_trade", {"holding": "aapl", "trade": buy["id"]}) == (
        "Trade not removed: without that buy you hold only 0 units of AAPL on 2026-10-10, so 4 cannot be sold then. "
        "Delete the later sell first.")
    assert json.dumps(inv.rows()) == before


def test_delete_holding_keeps_the_targets(inv):
    seed(inv)
    inv.d("set_target_allocation", {"targets": {"stocks": 100}})
    assert inv.d("delete_holding", {"holding": "vwce"}) == "Deleted Vanguard FTSE All-World with 4 trades."
    assert [r.get("name") for r in inv.rows()] == ["Bitcoin", "Bund 2030", None]
    assert inv.d("delete_holding", {"holding": "zzz"}).startswith("Holding not deleted: no holding matches 'zzz'")
    assert inv.d("delete_holding", {}).startswith("Holding not deleted: say which holding")


# ------------------------------------------------------------------ junk

def test_junk_rows_are_skipped_and_get_repair_hints(inv):
    seed(inv)
    junk = ["text", 5, None,
            {"id": "j1", "name": "", "asset_class": "stocks"},
            {"id": "j2", "name": "Odd", "asset_class": "tulips"},
            {"id": "j3", "name": "Bad price", "asset_class": "stocks", "price": "high"},
            {"id": "j4", "name": "Bad trades", "asset_class": "stocks", "trades": "lots"},
            {"id": "j5", "name": "Bad date", "asset_class": "stocks", "price": 1, "price_date": "soon"},
            {"id": "j6", "kind": "targets", "targets": {"tulips": 100}},
            {"id": "j7", "kind": "targets", "targets": "all in"}]
    rows = inv.rows()
    rows[0]["trades"] += ["junk", {"kind": "buy", "date": "2026-10-01", "units": "many", "price": 1},
                          {"kind": "gift", "date": "2026-10-01", "units": 1, "price": 1},
                          {"kind": "dividend", "date": "someday", "amount": 5},
                          {"kind": "dividend", "date": "2026-10-01", "amount": -5}]
    inv.s.save_portfolio(rows + junk)
    assert [r["name"] for r in inv.m.holdings()] == ["Bitcoin", "Bund 2030", "Vanguard FTSE All-World"]
    assert "Portfolio: 3 holdings, value 5,850.00" in inv.d("get_portfolio")
    assert inv.m.targets() is None
    bad = [r for r in inv.rows() if isinstance(r, dict) and r.get("id", "").startswith("j")]
    assert not any(inv.m.valid(r) for r in bad)
    assert inv.m.repair_hint(bad[1]) == ("no name, an unknown asset class, or an unusable price or trade list",
                                         "delete_holding(holding='j2') and add it again with add_holding")
    assert inv.m.repair_hint(bad[5])[1].startswith("set_target_allocation(")
    assert inv.d("delete_holding", {"holding": "j2"}) == "Deleted Odd with 0 trades."
    assert inv.d("get_portfolio", {"holding": "j3"}) == "Cannot show the portfolio: 'Bad price' cannot be read; see get_repair_suggestions."
    inv.d("set_target_allocation", {"targets": {"stocks": 100}})
    assert inv.m.targets() == {"stocks": 100} and not any(r.get("id") == "j7" for r in inv.rows() if isinstance(r, dict))


def test_a_store_that_is_not_a_list_reads_as_empty(inv):
    inv.s.save_portfolio({"oops": 1})
    assert inv.d("get_portfolio") == "No holdings yet. Add one with add_holding."
    assert inv.m.nudges(3) == [] and inv.m.timeline_events("2000-01-01", "2999-12-31") == []


TOOLS = {"add_holding": ("name", "symbol", "asset_class", "units", "price", "date", "fee"),
         "log_trade": ("holding", "kind", "units", "price", "amount", "fee", "date"),
         "update_price": ("holding", "price", "date"),
         "get_portfolio": ("holding",),
         "set_target_allocation": ("targets",),
         "suggest_rebalance": (),
         "delete_trade": ("holding", "trade"),
         "delete_holding": ("holding",)}


def test_run_tool_never_raises_on_junk(inv):
    seed(inv)
    junk = [None, 0, -1, 1.5, True, "", "zzz", [], ["x"], {}, {"a": 1}, float("nan"), float("inf")]
    for name, fields in TOOLS.items():
        assert isinstance(inv.m.run_tool(name, None), str)
        assert isinstance(inv.m.run_tool(name, [1, 2]), str)
        for field in fields:
            for value in junk:
                base = {"holding": "btc", "kind": "buy", "units": 1, "price": 1, "name": "New thing"}
                if name == "delete_holding":
                    base["holding"] = "zzz-none"
                assert isinstance(inv.m.run_tool(name, {**base, field: value}), str)
    assert inv.d("frobnicate") == "Unknown investment tool: frobnicate"


# ------------------------------------------------------------------ hooks

def test_nudges(inv):
    assert inv.m.nudges(3) == []
    inv.d("add_holding", {"name": "Fresh", "units": 1, "price": 10, "date": "2026-08-29"})     # 45 days
    inv.d("add_holding", {"name": "Stale", "symbol": "STL", "units": 1, "price": 10, "date": "2026-08-28"})
    inv.d("add_holding", {"name": "Sold", "units": 1, "price": 10, "date": "2026-01-02"})
    inv.d("log_trade", {"holding": "Sold", "kind": "sell", "units": 1, "price": 10, "date": "2026-01-03"})
    inv.d("add_holding", {"name": "Watchlist"})
    assert inv.m.nudges(3) == ["STL: the price is from 46 days ago, update its price with update_price."]
    inv.d("set_target_allocation", {"targets": {"stocks": 100}})
    assert inv.m.nudges(3)[1] == "Portfolio off target: other is 100.0 points over (see suggest_rebalance)."
    assert len(inv.m.nudges()) == 1
    r = inv.row("Fresh")
    r["price"], r["price_date"] = None, None
    inv.s.save_portfolio([r] + [x for x in inv.rows() if x.get("name") != "Fresh"])
    assert inv.m.nudges(1) == ["Fresh has no price yet: update its price with update_price."]


def test_agenda_line_only_above_5_points_of_drift(inv):
    seed(inv)
    assert inv.m.agenda_lines() == []
    inv.d("set_target_allocation", {"targets": {"crypto": 48.5, "funds": 35, "bonds": 16.5}})
    assert inv.m.agenda_lines() == [] and inv.m.nudges(5) == [
        "Bund 2030: the price is from 134 days ago, update its price with update_price."]
    inv.d("set_target_allocation", {"targets": {"crypto": 30, "funds": 50, "bonds": 20}})
    assert inv.m.agenda_lines() == ["Portfolio off target: crypto is 23.0 points over (see suggest_rebalance)."]


def test_nothing_dated_for_the_week_or_calendar(inv):
    seed(inv)
    assert inv.m.week_items(7) == []
    assert inv.m.calendar_items(date(2026, 1, 1), date(2026, 12, 31)) == []


def test_year_lines(inv):
    assert inv.m.year_lines(2026) == []
    seed(inv)
    assert inv.m.year_lines(2026) == ["Investments: realized gains +72.75, dividends 12.50."]
    assert inv.m.year_lines(2025) == []
    inv.d("add_holding", {"name": "Bond fund", "asset_class": "funds"})
    inv.d("log_trade", {"holding": "bond fund", "kind": "dividend", "amount": 5, "date": "2025-12-01"})
    assert inv.m.year_lines(2025) == ["Investments: dividends 5.00."]


def test_timeline_events(inv):
    seed(inv)
    assert inv.m.timeline_events("2026-01-01", "2026-12-31") == [
        ("2026-06-01", "investments", "Bought 0.05 BTC at 60,000.00"),
        ("2026-06-01", "investments", "Bought 10 Bund 2030 at 95.00"),
        ("2026-06-01", "investments", "Bought 10 VWCE at 100.00"),
        ("2026-10-13", "investments", "Bought 10 VWCE at 110.00"),
        ("2026-10-13", "investments", "Sold 5 VWCE at 120.00"),
    ]
    assert inv.m.timeline_events("2026-10-01", "2026-10-12") == []
    assert [e[2] for e in inv.m.timeline_events("2026-10-13", "2026-10-13")] == [
        "Bought 10 VWCE at 110.00", "Sold 5 VWCE at 120.00"]


def test_search_text_and_label(inv):
    inv.d("add_holding", {"name": "Vanguard FTSE All-World", "symbol": "VWCE", "asset_class": "etf"})
    inv.d("add_holding", {"name": "Flat", "asset_class": "property"})
    a, b = inv.rows()
    assert inv.m.search_text(a) == "Vanguard FTSE All-World VWCE funds"
    assert inv.m.search_text(b) == "Flat real estate"
    assert inv.m.search_label(a) == "Vanguard FTSE All-World (VWCE) (investment)"
    assert inv.m.search_label(b) == "Flat (investment)"
    assert inv.m.search_label({"kind": "targets", "targets": {}}) == "target allocation (portfolio)"
