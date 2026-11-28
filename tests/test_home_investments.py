"""Slice 11 & 16: Home separates liquid cash from investment values, with account choice and fallbacks."""

from helpers import NOW
from test_web import Client

from falousi import planner


def test_home_splits_liquid_and_investments_using_valuations(store):
    web = Client(store)
    # Without valuations yet: cash is liquid, thndr has no valuation (never fake 0), net worth includes transferred cash.
    web.post("entries", {"amount": 1000, "kind": "income", "account": "cash"})
    web.post(
        "entries", {"amount": 400, "kind": "transfer", "account": "cash", "to_account": "thndr"}
    )

    home_empty_val = web.get("home")
    by_id = {acc["id"]: acc for acc in home_empty_val["accounts"]}
    assert by_id["cash"]["liquid"] is True
    assert by_id["cash"]["balance_pt"] == 60000
    assert by_id["thndr"]["liquid"] is False
    assert by_id["thndr"]["has_valuation"] is False
    assert by_id["thndr"]["value_pt"] is None
    assert home_empty_val["liquid_pt"] == 60000
    assert home_empty_val["investments_pt"] is None
    assert home_empty_val["net_worth_pt"] == 100000

    # Add holding valuations (and an older total) -> uses latest holdings/total via valuations.
    web.post("valuations", {"account": "thndr", "value": 400, "as_of": "2026-10-01"})
    web.post(
        "valuations",
        {"account": "thndr", "ticker": "COMI", "quantity": 10, "value": 300, "as_of": "2026-10-10"},
    )
    web.post(
        "valuations",
        {"account": "thndr", "ticker": "TMGH", "quantity": 5, "value": 250, "as_of": "2026-10-10"},
    )

    home_valued = web.get("home")
    by_id = {acc["id"]: acc for acc in home_valued["accounts"]}
    assert by_id["thndr"]["liquid"] is False
    assert by_id["thndr"]["has_valuation"] is True
    assert by_id["thndr"]["value_pt"] == 55000
    assert by_id["thndr"]["balance_pt"] == 55000
    assert by_id["thndr"]["as_of"] == "2026-10-10"
    assert home_valued["liquid_pt"] == 60000
    assert home_valued["investments_pt"] == 55000
    assert home_valued["net_worth_pt"] == 115000


def test_owner_made_investment_account_and_rejected_bad_accounts(store):
    web = Client(store)
    web.api.core._config()
    store.delete("accounts", "thndr")
    assert (
        web.call("POST", "/api/accounts", {"name": "ثاندر شخصي", "type": "investment"}).status
        == 200
    )
    custom_id = next(a["RowKey"] for a in store.rows("accounts") if a["type"] == "investment")

    # Bad accounts (missing, legacy deleted "thndr", or non-investment "cash") are rejected.
    assert web.call("POST", "/api/valuations", {"account": "thndr", "value": 500}).status == 400
    assert web.call("POST", "/api/valuations", {"account": "cash", "value": 500}).status == 400
    assert (
        web.call(
            "POST",
            "/api/trades",
            {"account": "cash", "ticker": "COMI", "side": "buy", "quantity": 1, "price": 50},
        ).status
        == 400
    )

    # With one investment account, omitting account silently targets it and shows on Home.
    web.post("valuations", {"value": 750, "as_of": "2026-10-12"})
    home = web.get("home")
    by_id = {acc["id"]: acc for acc in home["accounts"]}
    assert by_id[custom_id]["has_valuation"] is True
    assert by_id[custom_id]["value_pt"] == 75000
    assert home["investments_pt"] == 75000

    # With a second investment account, omitting account is rejected until explicitly chosen.
    assert web.call("POST", "/api/accounts", {"name": "IBKR", "type": "investment"}).status == 200
    second_id = next(
        a["RowKey"]
        for a in store.rows("accounts")
        if a["type"] == "investment" and a["RowKey"] != custom_id
    )
    assert web.call("POST", "/api/valuations", {"value": 100}).status == 400
    assert (
        web.call(
            "POST", "/api/trades", {"ticker": "VOO", "side": "buy", "quantity": 1, "price": 100}
        ).status
        == 400
    )

    web.post("valuations", {"account": second_id, "value": 250, "as_of": "2026-10-12"})
    home_two = web.get("home")
    assert home_two["investments_pt"] == 100000
    assert len(web.get("investments")["accounts"]) == 2


def test_trades_without_valuation_show_open_holdings_cost_and_fallback_chain(store):
    web = Client(store)
    web.post(
        "trades",
        {
            "ticker": "COMI",
            "side": "buy",
            "quantity": 10,
            "price": 100,
            "fees": 5,
            "date": "2026-10-01",
        },
    )

    home = web.get("home")
    by_id = {acc["id"]: acc for acc in home["accounts"]}
    assert by_id["thndr"]["has_valuation"] is True
    assert by_id["thndr"]["at_cost"] is True
    assert by_id["thndr"]["value_pt"] == 100500
    assert home["investments_pt"] == 100500
    assert home["investments_at_cost"] is True
    assert home["net_worth_pt"] == 100500

    inv = web.get("investments")
    assert inv["total_pt"] == 100500
    assert inv["at_cost"] is True

    # Pure planner fallback order: valuation > open holdings cost > tx balance.
    accounts = [
        {"RowKey": "cash", "name": "Cash", "type": "cash", "opening_balance_pt": 0},
        {"RowKey": "a_val", "name": "A", "type": "investment", "opening_balance_pt": 1000},
        {"RowKey": "b_cost", "name": "B", "type": "investment", "opening_balance_pt": 2000},
        {"RowKey": "c_bal", "name": "C", "type": "investment", "opening_balance_pt": 3000},
    ]
    vals = [
        {"RowKey": "v1", "account": "a_val", "ticker": "", "value_pt": 50000, "as_of": "2026-10-10"}
    ]
    trades = [
        {
            "RowKey": "t1",
            "account": "b_cost",
            "ticker": "COMI",
            "side": "buy",
            "quantity": 2,
            "price_pt": 10000,
            "fees_pt": 500,
        }
    ]
    per = planner.account_investment_values(accounts, [], vals, trades)
    assert per["a_val"]["source"] == "valuation" and per["a_val"]["value_pt"] == 50000
    assert (
        per["b_cost"]["source"] == "cost"
        and per["b_cost"]["value_pt"] == 20500
        and per["b_cost"]["at_cost"] is True
    )
    assert per["c_bal"]["source"] == "balance" and per["c_bal"]["value_pt"] == 3000


def test_repair_investments_script_is_idempotent(store):
    from repair_investments import repair_investments

    web = Client(store)
    web.api.core._config()
    store.delete("accounts", "thndr")
    web.post("accounts", {"name": "ثاندر", "type": "investment"})

    # Orphaned valuation ("thndr") and trades ("thndr" and blank "") are re-pointed once.
    web.api.core.save_valuation("thndr", "", 90000, "2026-10-10", "form", NOW)
    store.merge(
        "trades",
        "t-orphan-1",
        {
            "account": "thndr",
            "ticker": "COMI",
            "side": "buy",
            "quantity": 1.0,
            "price_pt": 10000,
            "fees_pt": 0,
            "trade_date": "2026-10-10",
            "deleted": False,
        },
    )
    store.merge(
        "trades",
        "t-orphan-2",
        {
            "ticker": "TMGH",
            "side": "buy",
            "quantity": 2.0,
            "price_pt": 5000,
            "fees_pt": 0,
            "trade_date": "2026-10-10",
            "deleted": False,
        },
    )

    first = repair_investments(store)
    assert first == {"valuations_repointed": 1, "trades_repointed": 2}
    assert web.get("home")["investments_pt"] == 90000

    second = repair_investments(store)
    assert second == {"valuations_repointed": 0, "trades_repointed": 0}
