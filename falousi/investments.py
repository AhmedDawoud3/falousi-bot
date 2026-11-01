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


def holdings_view(trades, latest):
    """Every holding known from trades or from a read screen. `latest` is the newest value row per ticker.

    The broker's own quantity and cost win when a screen stated them, because logged trades may not go back far enough.
    Realized profit can only come from logged trades."""
    book = positions(trades)
    view = []
    for ticker in sorted(set(book) | set(latest)):
        position = book.get(ticker, {})
        row = latest.get(ticker, {})
        value = row.get("value_pt")
        cost = row.get("cost_pt", position.get("cost_pt"))
        view.append(
            {
                "ticker": ticker,
                "asset_class": row.get("asset_class", ""),
                "quantity": row.get("quantity", position.get("quantity")),
                "average_cost_pt": row.get("average_cost_pt", position.get("average_cost_pt")),
                "cost_pt": cost,
                "realized_pt": position.get("realized_pt", 0),
                "value_pt": value,
                "unrealized_pt": value - cost if value is not None and cost is not None else None,
            }
        )
    return view
