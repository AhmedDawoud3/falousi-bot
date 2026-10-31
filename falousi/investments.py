"""Profit and loss by weighted average cost, fees included. Code computes all of it (SPEC section 10)."""

from collections import defaultdict


def positions(trades):
    """Replay trades oldest first. Returns per ticker: quantity, cost left, average cost and realized profit."""
    book = defaultdict(lambda: {"quantity": 0.0, "cost_pt": 0, "realized_pt": 0})
    for trade in sorted(trades, key=lambda row: (row.get("trade_date", ""), row["RowKey"]), reverse=False):
        if trade.get("deleted"):
            continue
        position = book[trade["ticker"]]
        quantity = float(trade["quantity"])
        value = round(quantity * trade["price_pt"])
        fees = trade.get("fees_pt", 0)
        if trade["side"] == "buy":
            position["quantity"] += quantity
            position["cost_pt"] += value + fees
            continue
        held = position["quantity"]
        sold = min(quantity, held)
        cost_sold = round(position["cost_pt"] * sold / held) if held else 0
        position["quantity"] = round(held - sold, 6)
        position["cost_pt"] -= cost_sold
        position["realized_pt"] += value - fees - cost_sold
    return {
        ticker: position
        | {"average_cost_pt": round(position["cost_pt"] / position["quantity"]) if position["quantity"] else 0}
        for ticker, position in book.items()
    }


def holdings_view(trades, latest_ticker_values):
    """Each position with its latest known value and unrealized profit, when a value exists."""
    view = []
    for ticker, position in sorted(positions(trades).items()):
        value = latest_ticker_values.get(ticker)
        view.append(
            {
                "ticker": ticker,
                "quantity": position["quantity"],
                "average_cost_pt": position["average_cost_pt"],
                "cost_pt": position["cost_pt"],
                "realized_pt": position["realized_pt"],
                "value_pt": value,
                "unrealized_pt": value - position["cost_pt"] if value is not None else None,
            }
        )
    return view
