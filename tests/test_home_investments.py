"""Slice 11: Home separates liquid cash from investment valuations."""

from test_web import Client


def test_home_splits_liquid_and_investments_using_valuations(store):
    web = Client(store)
    # Without valuations yet: cash is liquid, thndr has no valuation (never fake 0), net worth includes transferred cash.
    web.post("entries", {"amount": 1000, "kind": "income", "account": "cash"})
    web.post("entries", {"amount": 400, "kind": "transfer", "account": "cash", "to_account": "thndr"})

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
    web.post("valuations", {"account": "thndr", "ticker": "COMI", "quantity": 10, "value": 300, "as_of": "2026-10-10"})
    web.post("valuations", {"account": "thndr", "ticker": "TMGH", "quantity": 5, "value": 250, "as_of": "2026-10-10"})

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
