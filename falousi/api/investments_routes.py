"""Investments, trades, and portfolio valuations routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from falousi import planner
from falousi.api.helpers import Invalid, Response, _ApiHost, _date, _empty, _json, _pt, _text
from falousi.domain import dates, investments


class InvestmentsRoutesMixin(_ApiHost):
    """Handle investment portfolio summary, trade entry/delete, and valuations."""

    def _investment_account_or_invalid(self, raw_account: Any) -> str:
        try:
            return self.core.resolve_investment_account(
                _text(raw_account or "", "account", 40) or None
            )
        except ValueError as error:
            raise Invalid("account") from error

    def investments_view(self, **_: Any) -> Response:
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        valuations = self.store.rows("valuations")
        accounts = self.core.read_accounts()
        rows_live = self.store.rows("transactions", "deleted eq false")
        inv_values = planner.account_investment_values(accounts, rows_live, valuations, trades)
        active_inv = [
            acc for acc in accounts if acc.get("type") == "investment" and not acc.get("archived")
        ]
        total_pt = (
            sum(
                inv_values[acc["RowKey"]]["value_pt"]
                for acc in active_inv
                if acc["RowKey"] in inv_values
            )
            if active_inv
            else planner.invested_value(valuations)
        )
        at_cost = any(inv_values.get(acc["RowKey"], {}).get("at_cost") for acc in active_inv)
        holdings = investments.holdings_view(trades, planner.latest_by_ticker(valuations))
        total_cost_pt = sum(h["cost_pt"] or 0 for h in holdings)
        total_holdings_value_pt = sum(
            (h["value_pt"] if h["value_pt"] is not None else (h["cost_pt"] or 0)) for h in holdings
        )
        total_unrealized_pt = sum(h["unrealized_pt"] or 0 for h in holdings)
        total_realized_pt = sum(h["realized_pt"] or 0 for h in holdings)
        return _json(
            {
                "total_pt": total_pt,
                "at_cost": at_cost,
                "formula": {
                    "total_cost_pt": total_cost_pt,
                    "total_value_pt": total_holdings_value_pt,
                    "total_unrealized_pt": total_unrealized_pt,
                    "total_realized_pt": total_realized_pt,
                    "holdings_count": len(holdings),
                    "trades_count": len(trades),
                },
                "accounts": [
                    {
                        "id": acc["RowKey"],
                        "name": acc["name"],
                        "type": acc["type"],
                        "archived": bool(acc.get("archived")),
                        "value_pt": inv_values.get(acc["RowKey"], {}).get("value_pt", 0),
                        "at_cost": bool(inv_values.get(acc["RowKey"], {}).get("at_cost")),
                    }
                    for acc in active_inv
                ],
                "holdings": holdings,
                "trades": [
                    {
                        "id": row["RowKey"],
                        "account": row.get("account", ""),
                        "ticker": row["ticker"],
                        "side": row["side"],
                        "quantity": row["quantity"],
                        "price_pt": row["price_pt"],
                        "fees_pt": row.get("fees_pt", 0),
                        "trade_date": row.get("trade_date", ""),
                        "source": row.get("source", ""),
                    }
                    for row in trades
                ],
                "account_values": [
                    {"account": account, "value_pt": value}
                    for (account, ticker), value in planner.latest_values(valuations).items()
                    if not ticker
                ],
            }
        )

    def add_trade(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        self.core._config()
        data = self._body(body)
        if data.get("side") not in ("buy", "sell"):
            raise Invalid("side")
        quantity = float(data.get("quantity") or 0)
        if quantity <= 0:
            raise Invalid("quantity")
        account = self._investment_account_or_invalid(data.get("account"))
        self.core.save_trade(
            {
                "ticker": _text(data.get("ticker"), "ticker", 40, True),
                "side": data["side"],
                "quantity": quantity,
                "price_pt": _pt(data.get("price"), "price"),
                "fees_pt": _pt(data.get("fees", 0), "fees", 0),
            },
            _date(data.get("date") or dates.local_date(now)),
            "form",
            "",
            now,
            account=account,
        )
        return _json({"ok": True})

    def delete_trade(self, row_key: str, **_: Any) -> Response:
        if not self.store.get("trades", row_key):
            return _empty(404)
        self.store.merge("trades", row_key, {"deleted": True})
        return _json({"ok": True})

    def add_valuation(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        account = self._investment_account_or_invalid(data.get("account"))
        self.core.save_valuation(
            account,
            _text(data.get("ticker", ""), "ticker", 40),
            _pt(data.get("value"), "value", 0),
            _date(data.get("as_of") or dates.local_date(now)),
            "form",
            now,
        )
        return _json({"ok": True})
