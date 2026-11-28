"""Household AI budget calculator context and piaster-safe suggestion normalization."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from falousi.domain import dates
from falousi.domain.money import to_pt
from falousi.domain.policy import my_share


def _trailing_averages(rows: list[dict[str, Any]], month: str) -> tuple[int, int]:
    from falousi.planner.budget import recent_months

    recent = set(recent_months(month, 3))
    by_month: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in rows:
        m = (row.get("date") or "")[:7]
        if m not in recent or row.get("deleted"):
            continue
        val = my_share(row)
        if row.get("kind") == "fixed":
            by_month[m][0] += val
        elif row.get("kind") == "free":
            by_month[m][1] += val
    count = len(by_month)
    if not count:
        return 0, 0
    return (
        sum(v[0] for v in by_month.values()) // count,
        sum(v[1] for v in by_month.values()) // count,
    )


def budget_calculator_context(
    store: Any,
    income_pt: int,
    mode: str,
    now: datetime,
    note: str = "",
    splits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble strictly bounded household planning context for the AI budget calculator."""
    from falousi.planner.goals import goal_view, money_now

    month = dates.current_month(now)
    config = store.get("state", "config") or {}
    plans = store.rows("plans")
    txs = store.rows("transactions", "deleted eq false")
    if splits is None:
        splits = store.rows("allocations")
    accounts = store.rows("accounts")
    valuations = store.rows("valuations")
    trades = store.rows("trades")
    goals = [
        goal_view(g, plans, month, splits)
        for g in store.rows("goals")
        if g.get("status", "active") == "active"
    ]
    goals.sort(key=lambda g: (g.get("priority", 0), g.get("id", "")))
    active_goals = [
        {"id": g["id"], "name": g["name"], "left_pt": g["left_pt"], "priority": g["priority"]}
        for g in goals
        if g["left_pt"] > 0
    ]
    avg_fixed_pt, avg_free_pt = _trailing_averages(txs, month)
    money = money_now(accounts, txs, valuations, trades)
    return {
        "income_pt": income_pt,
        "mode": mode,
        "month": month,
        "profile": str(config.get("profile") or "")[:1200],
        "note": str(note or "")[:400],
        "avg_fixed_pt": avg_fixed_pt,
        "avg_free_pt": avg_free_pt,
        "cash_pt": money["cash_pt"],
        "investments_pt": money["investments_pt"],
        "goals": active_goals,
    }


def _extract_goal_allocs(raw: dict[str, Any], active_goals: list[dict[str, Any]]) -> dict[str, int]:
    goal_caps = {g["id"]: max(0, int(g.get("left_pt") or 0)) for g in active_goals}
    out: dict[str, int] = {}
    for item in raw.get("goals") or ():
        is_d = isinstance(item, dict)
        gid = str(item.get("id") or "") if is_d else str(getattr(item, "id", "") or "")
        amt = float((item.get("amount_egp") if is_d else getattr(item, "amount_egp", 0)) or 0)
        if gid in goal_caps and amt > 0:
            pt = min(goal_caps[gid], to_pt(round(amt, 2)))
            if pt > 0:
                out[gid] = pt
    return out


def normalize_budget_suggestion(
    raw: dict[str, Any] | None, income_pt: int, active_goals: list[dict[str, Any]]
) -> dict[str, Any]:
    """Clamp negatives, cap active goals at remaining cost, and scale in integer piasters."""
    from falousi.planner.budget import SPLIT_BUCKETS

    data = raw or {}
    buckets = {
        f"{name}_pt": to_pt(round(max(0.0, float(data.get(f"{name}_egp") or 0)), 2))
        for name in SPLIT_BUCKETS
    }
    goal_allocs = _extract_goal_allocs(data, active_goals)
    total = sum(buckets.values()) + sum(goal_allocs.values())
    if total > income_pt > 0:
        buckets = {k: (v * income_pt) // total for k, v in buckets.items()}
        goal_allocs = {
            k: scaled for k, v in goal_allocs.items() if (scaled := (v * income_pt) // total) > 0
        }
        total = sum(buckets.values()) + sum(goal_allocs.values())
    return buckets | {
        "goal_allocations": goal_allocs,
        "unallocated_pt": max(0, income_pt - total),
        "explanation": str(data.get("explanation") or "").strip()[:500],
    }
