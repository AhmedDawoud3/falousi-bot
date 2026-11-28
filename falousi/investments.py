"""Profit and loss by weighted average cost, fees included. Code computes all of it."""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def positions(trades: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Replay trades oldest first; return quantity, cost left, average cost, realized PnL."""
    book: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"quantity": 0.0, "cost_pt": 0, "realized_pt": 0}
    )
    for trade in sorted(trades, key=lambda row: (row.get("trade_date", ""), row["RowKey"])):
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
        | {
            "average_cost_pt": (
                round(position["cost_pt"] / position["quantity"]) if position["quantity"] else 0
            )
        }
        for ticker, position in book.items()
    }


def holdings_view(
    trades: list[dict[str, Any]], latest: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Every holding known from trades or from a read screen."""
    book = positions(trades)
    view: list[dict[str, Any]] = []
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
