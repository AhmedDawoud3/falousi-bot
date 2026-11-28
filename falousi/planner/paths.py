"""Income paths, net worth history, and what-if scenario projections."""

from __future__ import annotations

from datetime import date
from typing import Any

from falousi.planner.budget import add_months
from falousi.planner.goals import money_now

INVESTMENT_DROP_PERCENT = 20
WHAT_IF_MONTHS = 12


def _whole_months_until(today: date, end: date) -> int:
    return max(0, (end.year - today.year) * 12 + end.month - today.month)


def path_figures(
    path: dict[str, Any],
    money: dict[str, int],
    monthly_saving_pt: int,
    goals_left_pt: int,
    today: date,
) -> dict[str, Any]:
    """What one income path leaves you with, and the same if investments fall 20%."""
    end = date.fromisoformat(path["income_end_date"]) if path.get("income_end_date") else None
    months = path.get("months", 0)
    salaries = _whole_months_until(today, end) if end else months
    months_cost = path.get("monthly_cost_pt", 0) * months
    needed = path.get("upfront_cost_pt", 0) + months_cost
    salaries_total = salaries * monthly_saving_pt

    def figures(investments: int) -> dict[str, int | None]:
        available = money["cash_pt"] + money["people_pt"] + investments + salaries_total
        spendable = available - path.get("upfront_cost_pt", 0)
        cost = path.get("monthly_cost_pt", 0)
        return {
            "available_pt": available,
            "spendable_pt": spendable,
            "left_after_path_pt": available - needed,
            "left_after_goals_pt": available - needed - goals_left_pt,
            "runway_months": max(0, spendable) // cost if cost else None,
        }

    fallen = money["investments_pt"] * (100 - INVESTMENT_DROP_PERCENT) // 100
    return {
        "id": path["RowKey"],
        "name": path["name"],
        "income_end_date": path.get("income_end_date", ""),
        "monthly_cost_pt": path.get("monthly_cost_pt", 0),
        "upfront_cost_pt": path.get("upfront_cost_pt", 0),
        "months": months,
        "notes": path.get("notes", ""),
        "salaries_left": salaries,
        "salaries_total_pt": salaries_total,
        "investments_down_pt": fallen,
        "months_cost_pt": months_cost,
        "needed_pt": needed,
        "normal": figures(money["investments_pt"]),
        "investments_down": figures(fallen),
    }


def net_worth_history(
    accounts: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    valuations: list[dict[str, Any]],
    months: list[str],
    trades: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
) -> list[dict[str, Any]]:
    """Net worth at each month's end, using the newest value known by then."""
    points: list[dict[str, Any]] = []
    for month in months:
        through = [row for row in rows if row["date"][:7] <= month]
        values = [row for row in valuations if row.get("as_of", "")[:7] <= month]
        trades_through = [row for row in trades if row.get("trade_date", "")[:7] <= month]
        money = money_now(accounts, through, values, trades_through)
        points.append({"month": month} | money)
    return points


def _scenario(
    cash: int,
    investments: int,
    saving: int,
    spend: int,
    goals: list[dict[str, Any]],
    month: str,
) -> dict[str, Any]:
    wanted = sum(goal["monthly_pt"] for goal in goals)
    fits = saving >= wanted
    views: list[dict[str, Any]] = []
    for goal in goals:
        monthly = goal["monthly_pt"] if fits else goal["monthly_pt"] * max(0, saving) // wanted
        months = -(-goal["left_pt"] // monthly) if monthly else None
        ready = month if not goal["left_pt"] else add_months(month, months) if months else None
        views.append(
            {
                "id": goal["id"],
                "name": goal["name"],
                "monthly_pt": monthly,
                "ready_month": ready,
            }
        )
    return {
        "cash_pt": cash,
        "investments_pt": investments,
        "short_by_pt": max(0, -cash),
        "monthly_saving_pt": saving,
        "in_12_months_pt": cash + WHAT_IF_MONTHS * saving,
        "runway_months": max(0, cash) // spend if spend > 0 else None,
        "goals_fit": fits,
        "goals": views,
    }


def what_if(
    kind: str,
    amount_pt: int,
    money: dict[str, int],
    plan: dict[str, Any],
    goals: list[dict[str, Any]],
    month: str,
) -> dict[str, Any]:
    """Before and after one change across cash, saving, 12m outlook, runway, and goals."""
    if kind == "sell_investments" and amount_pt > money["investments_pt"]:
        raise ValueError("more than is invested")
    saving = plan.get("income_pt", 0) - plan.get("free_pt", 0) - plan.get("fixed_pt", 0)
    spend = plan.get("free_pt", 0) + plan.get("fixed_pt", 0)
    before = _scenario(money["cash_pt"], money["investments_pt"], saving, spend, goals, month)
    cash, investments = money["cash_pt"], money["investments_pt"]
    if kind == "purchase":
        cash -= amount_pt
    elif kind == "sell_investments":
        cash, investments = cash + amount_pt, investments - amount_pt
    elif kind == "recurring_cost":
        saving, spend = saving - amount_pt, spend + amount_pt
    elif kind == "income_change":
        saving += amount_pt
    else:
        raise ValueError("kind")
    return {"before": before, "after": _scenario(cash, investments, saving, spend, goals, month)}
