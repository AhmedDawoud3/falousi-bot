"""Analytics facade, account/weekday aggregations, period summary, and formulas."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from falousi.domain.money import delta_pct as _delta_pct
from falousi.domain.policy import account_balances
from falousi.planner.breakdowns import (
    TOP_NOTES,
    WEEKDAYS_EGYPT,
    _cap_line_vals,
    _parse_receipt_json,
    _receipt_line_pt,
    _row_value,
    _scale_pt,
    by_category,
    day_groups,
    entries_summary,
    flat_categories,
    month_history,
    row_category_pt,
    row_in_category,
    top_items,
    top_merchants,
    top_notes,
)
from falousi.planner.series import (
    ANALYTICS_RANGES,
    _in_period,
    _month_bounds,
    _series_points,
    filter_rows,
    period_series,
    resolve_range,
)


def spending_by_account(
    accounts: list[dict[str, Any]],
    period_rows: list[dict[str, Any]],
    all_rows: list[dict[str, Any]],
    kinds: tuple[str, ...] = ("free",),
    cat_key: str = "",
    basis: str = "mine",
) -> list[dict[str, Any]]:
    """Account spend & income inside the active period alongside current liquid balance."""
    balances = account_balances(accounts, all_rows)
    spend: dict[str, int] = defaultdict(int)
    income: dict[str, int] = defaultdict(int)
    counts: dict[str, int] = defaultdict(int)
    for row in period_rows:
        acc = row.get("account", "")
        if row["kind"] in kinds or (row["kind"] == "refund" and "free" in kinds):
            if cat_key and not row_in_category(row, cat_key):
                continue
            spend[acc] += (
                row_category_pt(row, cat_key, basis) if cat_key else _row_value(row, basis)
            )
            counts[acc] += 1
        elif row["kind"] == "income" and not cat_key:
            income[acc] += row["amount_pt"]
    out = [
        {
            "id": row["RowKey"],
            "name": row["name"],
            "type": row["type"],
            "archived": bool(row.get("archived")),
            "balance_pt": balances[row["RowKey"]],
            "spend_pt": spend[row["RowKey"]],
            "income_pt": income[row["RowKey"]],
            "count": counts[row["RowKey"]],
        }
        for row in accounts
    ]
    out.sort(key=lambda item: (-item["spend_pt"], -item["balance_pt"]))
    return out


def spending_by_weekday(
    spend_rows: list[dict[str, Any]],
    start_date: date,
    end_date: date,
    basis: str = "mine",
) -> list[dict[str, Any]]:
    """Spending totals and daily averages per weekday in Saturday->Friday order."""
    totals: dict[int, int] = defaultdict(int)
    counts: dict[int, int] = defaultdict(int)
    occurrences: dict[int, int] = defaultdict(int)
    span_days = max(1, (end_date - start_date).days + 1)
    full_weeks, extra = divmod(span_days, 7)
    start_wd = start_date.weekday()
    for wd, _ in WEEKDAYS_EGYPT:
        occurrences[wd] = full_weeks
    for offset in range(extra):
        occurrences[(start_wd + offset) % 7] += 1
    for row in spend_rows:
        wd = date.fromisoformat(row["date"]).weekday()
        totals[wd] += _row_value(row, basis)
        counts[wd] += 1
    return [
        {
            "day": key,
            "total_pt": totals[wd],
            "avg_pt": totals[wd] // occurrences[wd] if occurrences[wd] else 0,
            "count": counts[wd],
            "occurrences": occurrences[wd],
        }
        for wd, key in WEEKDAYS_EGYPT
    ]


def period_summary(
    period_rows: list[dict[str, Any]],
    prev_rows: list[dict[str, Any]],
    bounds: dict[str, Any],
    kinds: tuple[str, ...] | set[str],
    basis: str = "mine",
    cat_key: str = "",
) -> dict[str, Any]:
    """Summary metrics and previous-period deltas for the active analytics filter slice."""
    days = max(1, (bounds["end"] - bounds["start"]).days + 1)
    by_kind: dict[str, int] = defaultdict(int)
    spend_pt = 0
    income_pt = 0
    count = 0
    for row in period_rows:
        kind = row.get("kind")
        if kind in ("free", "fixed", "goal", "refund"):
            val = row_category_pt(row, cat_key, basis) if cat_key else _row_value(row, basis)
            bucket = "free" if kind == "refund" else str(kind)
            by_kind[bucket] += val
            if kind in kinds or (kind == "refund" and "free" in kinds):
                spend_pt += val
                count += 1
        elif kind == "income":
            income_pt += row["amount_pt"]

    prev_spend = 0
    prev_income = 0
    if bounds.get("prev_start"):
        for row in prev_rows:
            if row.get("kind") in kinds or (row.get("kind") == "refund" and "free" in kinds):
                prev_spend += (
                    row_category_pt(row, cat_key, basis) if cat_key else _row_value(row, basis)
                )
            elif row.get("kind") == "income":
                prev_income += row["amount_pt"]

    outflow_pt = by_kind["free"] + by_kind["fixed"] + by_kind["goal"]
    net_saved_pt = income_pt - outflow_pt
    savings_rate_pct = round((net_saved_pt / income_pt) * 100, 1) if income_pt > 0 else None
    has_prev = bounds.get("prev_start") is not None
    return {
        "spend_pt": spend_pt,
        "free_pt": by_kind["free"],
        "fixed_pt": by_kind["fixed"],
        "goal_pt": by_kind["goal"],
        "income_pt": income_pt,
        "outflow_pt": outflow_pt,
        "net_saved_pt": net_saved_pt,
        "savings_rate_pct": savings_rate_pct,
        "daily_avg_pt": spend_pt // days,
        "entry_count": count,
        "days": days,
        "prev": {
            "spend_pt": prev_spend if has_prev else None,
            "income_pt": prev_income if has_prev else None,
            "spend_delta_pct": _delta_pct(spend_pt, prev_spend) if has_prev else None,
            "income_delta_pct": _delta_pct(income_pt, prev_income) if has_prev else None,
        },
    }


def basis_totals(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Compare my-share vs full-amount period spending totals in code."""
    return {
        "mine_spend_pt": sum(_row_value(row, "mine") for row in rows),
        "gross_spend_pt": sum(_row_value(row, "gross") for row in rows),
    }


def cashflow_formula(month_row: dict[str, Any]) -> dict[str, Any]:
    """Formula breakdown for the latest month's money-in vs money-out panel."""
    free_pt = month_row.get("used_pt", 0)
    fixed_pt = month_row.get("fixed_pt", 0)
    goal_pt = month_row.get("goal_pt", 0)
    income_pt = month_row.get("income_pt", 0)
    spent_pt = free_pt + fixed_pt + goal_pt
    return {
        "month": month_row.get("month", ""),
        "income_pt": income_pt,
        "free_pt": free_pt,
        "fixed_pt": fixed_pt,
        "goal_pt": goal_pt,
        "spent_pt": spent_pt,
        "net_pt": income_pt - spent_pt,
    }


__all__ = [
    "ANALYTICS_RANGES",
    "TOP_NOTES",
    "WEEKDAYS_EGYPT",
    "_cap_line_vals",
    "_in_period",
    "_month_bounds",
    "_parse_receipt_json",
    "_receipt_line_pt",
    "_row_value",
    "_scale_pt",
    "_series_points",
    "basis_totals",
    "by_category",
    "cashflow_formula",
    "day_groups",
    "entries_summary",
    "filter_rows",
    "flat_categories",
    "month_history",
    "period_series",
    "period_summary",
    "resolve_range",
    "row_category_pt",
    "row_in_category",
    "spending_by_account",
    "spending_by_weekday",
    "top_items",
    "top_merchants",
    "top_notes",
]
