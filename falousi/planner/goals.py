"""Goals, account valuations, and current liquid/invested money math."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from falousi.domain import investments as investments_mod
from falousi.domain.policy import account_balances, person_balances
from falousi.planner.budget import add_months


def allocations(plan: dict[str, Any]) -> dict[str, int]:
    """Decode monthly goal allocations JSON on a plan row."""
    return json.loads(plan.get("goal_allocations") or "{}")


def goal_view(
    goal: dict[str, Any],
    plans: list[dict[str, Any]],
    month: str,
    splits: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
) -> dict[str, Any]:
    """How much is set aside for a goal, and its ready month at the current allocation."""
    goal_id = goal["RowKey"]
    so_far = [plan for plan in plans if plan["RowKey"] <= month]
    saved = sum(allocations(plan).get(goal_id, 0) for plan in so_far)
    saved += sum(
        json.loads(row.get("goals") or "{}").get(goal_id, 0)
        for row in splits
        if row["date"][:7] <= month
    )
    latest = max(so_far, key=lambda plan: plan["RowKey"], default=None)
    monthly = allocations(latest).get(goal_id, 0) if latest else 0
    left = max(0, goal["price_pt"] - saved)
    months_to_go = -(-left // monthly) if monthly and left else None
    ready_month = month if left == 0 else add_months(month, months_to_go) if months_to_go else None
    return {
        "id": goal_id,
        "name": goal["name"],
        "price_pt": goal["price_pt"],
        "priority": goal.get("priority", 0),
        "status": goal.get("status", "active"),
        "saved_pt": saved,
        "left_pt": left,
        "monthly_pt": monthly,
        "ready": left == 0,
        "ready_month": ready_month,
    }


def latest_rows(valuations: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """The newest row per account and ticker. Rows arrive newest first."""
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for row in valuations:
        if not row.get("deleted"):
            rows.setdefault((row["account"], row.get("ticker", "")), row)
    return rows


def latest_values(valuations: list[dict[str, Any]]) -> dict[tuple[str, str], int]:
    """Map (account, ticker) to latest valuation value_pt."""
    return {key: row["value_pt"] for key, row in latest_rows(valuations).items()}


def latest_by_ticker(valuations: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map ticker symbol to its newest valuation row."""
    return {ticker: row for (_account, ticker), row in latest_rows(valuations).items() if ticker}


def account_valuations(valuations: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Latest valuation and date per account (holding sum or newer total)."""
    accounts: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for (account, ticker), row in latest_rows(valuations).items():
        accounts[account][ticker] = row
    out: dict[str, dict[str, Any]] = {}
    for account, rows in accounts.items():
        total = rows.get("")
        holdings = [row for ticker, row in rows.items() if ticker]
        newest = max((row.get("as_of", "") for row in holdings), default="")
        if total and total.get("as_of", "") >= newest:
            out[account] = {"value_pt": total["value_pt"], "as_of": total.get("as_of", "")}
        elif holdings:
            out[account] = {
                "value_pt": sum(row["value_pt"] for row in holdings),
                "as_of": newest,
            }
    return out


def invested_value(valuations: list[dict[str, Any]]) -> int:
    """Total value across investment accounts without double-counting holdings and totals."""
    return sum(item["value_pt"] for item in account_valuations(valuations).values())


def account_investment_values(
    accounts: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
    valuations: list[dict[str, Any]],
    trades: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
) -> dict[str, dict[str, Any]]:
    """Investment account value in fallback order: valuation, open holdings cost, or tx balance."""
    balances = account_balances(accounts, transactions)
    val_totals = account_valuations(valuations)
    inv_accounts = [account for account in accounts if account.get("type") == "investment"]
    inv_keys = {account["RowKey"] for account in inv_accounts}
    active_inv = [account["RowKey"] for account in inv_accounts if not account.get("archived")]
    fallback_acc = (
        active_inv[0]
        if len(active_inv) == 1
        else (inv_accounts[0]["RowKey"] if len(inv_accounts) == 1 else "")
    )
    by_account: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for trade in trades or ():
        if trade.get("deleted"):
            continue
        acc = trade.get("account") or ""
        target = acc if acc in inv_keys else fallback_acc
        if target:
            by_account[target].append(trade)
    out: dict[str, dict[str, Any]] = {}
    for account in inv_accounts:
        key = account["RowKey"]
        bal_pt = balances.get(key, 0)
        if key in val_totals:
            out[key] = {
                "value_pt": val_totals[key]["value_pt"],
                "source": "valuation",
                "as_of": val_totals[key].get("as_of", ""),
                "at_cost": False,
                "balance_pt": bal_pt,
            }
            continue
        open_positions = [
            p
            for p in investments_mod.positions(by_account.get(key, [])).values()
            if p.get("quantity", 0) > 0
        ]
        if open_positions:
            out[key] = {
                "value_pt": sum(p["cost_pt"] for p in open_positions),
                "source": "cost",
                "as_of": "",
                "at_cost": True,
                "balance_pt": bal_pt,
            }
            continue
        out[key] = {
            "value_pt": bal_pt,
            "source": "balance",
            "as_of": "",
            "at_cost": False,
            "balance_pt": bal_pt,
        }
    return out


def money_now(
    accounts: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
    valuations: list[dict[str, Any]],
    trades: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
) -> dict[str, int]:
    """Cash, investments and what people owe, as of now."""
    balances = account_balances(accounts, transactions)
    investment_keys = {account["RowKey"] for account in accounts if account["type"] == "investment"}
    cash = sum(pt for key, pt in balances.items() if key not in investment_keys)
    per_inv = account_investment_values(accounts, transactions, valuations, trades)
    extra_vals = sum(
        item["value_pt"]
        for key, item in account_valuations(valuations).items()
        if key not in investment_keys
    )
    investments = sum(item["value_pt"] for item in per_inv.values()) + extra_vals
    people = sum(person_balances(transactions).values())
    return {
        "cash_pt": cash,
        "investments_pt": investments,
        "people_pt": people,
        "total_pt": cash + investments + people,
    }
