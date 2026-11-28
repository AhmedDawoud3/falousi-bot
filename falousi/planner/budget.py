"""Budget split math, pace tracking, runway, and budget suggestion re-exports."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from falousi.domain.money import fmt
from falousi.domain.policy import free_delta
from falousi.planner.suggestions import (
    _extract_goal_allocs,
    _trailing_averages,
    budget_calculator_context,
    normalize_budget_suggestion,
)

SPLIT_BUCKETS = ("free", "fixed", "invest", "safety")
POOL_PACE_DAYS = 30


def _month_index(month: str) -> int:
    year, number = map(int, month.split("-"))
    return year * 12 + number - 1


def _month_key(index: int) -> str:
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def add_months(month: str, count: int) -> str:
    """Shift a YYYY-MM month key by `count` months."""
    return _month_key(_month_index(month) + count)


def recent_months(month: str, count: int) -> list[str]:
    """Return `count` consecutive YYYY-MM month strings ending at `month`."""
    return [add_months(month, offset) for offset in range(1 - count, 1)]


def guidance(used_pt: int, budget_pt: int, now: datetime) -> dict[str, Any]:
    """Safe per day counts today; pace projection appears from day 5."""
    from falousi.domain.dates import TZ

    today = now.astimezone(TZ).date()
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    days_left = days_in_month - today.day + 1
    remaining = budget_pt - used_pt
    projected = used_pt * days_in_month // today.day if today.day >= 5 else None
    run_out = None
    if projected is not None and projected > budget_pt and used_pt:
        day = min(days_in_month, max(today.day, -(-budget_pt * today.day // used_pt)))
        run_out = date(today.year, today.month, day).isoformat()
    return {
        "safe_per_day_pt": max(0, remaining) // days_left,
        "days_left": days_left,
        "projected_pt": projected,
        "run_out_date": run_out,
    }


def check_split(split: dict[str, Any], income_pt: int, goal_ids: set[str]) -> int:
    """What an income split leaves unassigned. Raises ValueError naming the first wrong field."""
    amounts = [split.get(name, 0) for name in SPLIT_BUCKETS]
    goals = split.get("goals") or {}
    if any(not isinstance(pt, int) or pt < 0 for pt in [*amounts, *goals.values()]):
        raise ValueError("amount")
    if any(goal not in goal_ids for goal in goals):
        raise ValueError("goal")
    left = income_pt - sum(amounts) - sum(goals.values())
    if left < 0:
        raise ValueError("over income")
    return left


def scaled_split(
    split: dict[str, Any], base_pt: int, income_pt: int, goal_ids: set[str]
) -> dict[str, Any]:
    """An earlier split's proportions applied to a new income, rounded down to whole pounds."""
    if base_pt <= 0:
        return dict.fromkeys(SPLIT_BUCKETS, 0) | {"goals": {}}

    def scale(pt: int) -> int:
        return pt * income_pt // base_pt // 100 * 100

    goals = {
        goal: scale(pt)
        for goal, pt in (split.get("goals") or {}).items()
        if goal in goal_ids and scale(pt)
    }
    return {name: scale(split.get(name, 0)) for name in SPLIT_BUCKETS} | {"goals": goals}


def runway(available_pt: int, spent_pt: int, days: int) -> dict[str, int | None]:
    """How long the pool lasts at the daily pace of `days` days, or None when nothing spent."""
    if spent_pt <= 0:
        return {"pace_per_day_pt": 0, "runway_days": None}
    return {
        "pace_per_day_pt": spent_pt // days,
        "runway_days": max(0, available_pt) * days // spent_pt,
    }


def pool_formula_inputs(
    *,
    mode: str,
    pool_opening_pt: int,
    split_in_pt: int,
    spent_pt: int,
    budget_pt: int,
    remaining_pt: int,
    days_in_period: int,
) -> dict[str, Any]:
    """Exact inputs shown in Home's formula popovers (no arithmetic in the UI)."""
    return {
        "mode": mode,
        "pool_opening_pt": pool_opening_pt,
        "split_in_pt": split_in_pt,
        "spent_pt": spent_pt,
        "budget_pt": budget_pt,
        "remaining_pt": remaining_pt,
        "days_in_period": days_in_period,
    }


def _pace_fields(used_pt: int, pace_pt: int) -> dict[str, Any]:
    delta = pace_pt - used_pt
    amount = fmt(abs(delta))
    if delta > 0:
        status = "ahead"
        en = f"You're {amount} EGP ahead of the even-spend line."
        ar = f"أنت موفّر {amount} ج.م قدّام خط الصرف بالتساوي."
    elif delta < 0:
        status = "behind"
        en = f"You're {amount} EGP behind the even-spend line."
        ar = f"أنت صارف {amount} ج.م أكتر من خط الصرف بالتساوي."
    else:
        status = "even"
        en = "You're right on the even-spend line."
        ar = "أنت ماشي بالظبط على خط الصرف بالتساوي."
    return {
        "pace_delta_pt": delta,
        "pace_amount_pt": abs(delta),
        "pace_status": status,
        "pace_sentence_en": en,
        "pace_sentence_ar": ar,
    }


def _build_pace_track(
    free_rows: list[dict[str, Any]],
    budget_pt: int,
    start_date: date,
    today: date,
    elapsed_days: int,
    total_days: int,
    label_fn: Any,
) -> dict[str, Any]:
    by_day: dict[str, int] = defaultdict(int)
    for row in free_rows:
        by_day[row["date"]] += free_delta(row)
    total = 0
    days: list[dict[str, Any]] = []
    for offset in range(elapsed_days):
        idx = offset + 1
        cur = start_date + timedelta(days=offset)
        cur_str = cur.isoformat()
        total += by_day[cur_str]
        days.append(
            {
                "day": idx,
                "date": cur_str,
                "label": label_fn(cur),
                "used_pt": total,
                "pace_pt": budget_pt * idx // total_days,
            }
        )
    future = []
    for offset in range(elapsed_days, total_days):
        idx = offset + 1
        cur = start_date + timedelta(days=offset)
        future.append(
            {
                "day": idx,
                "date": cur.isoformat(),
                "label": label_fn(cur),
                "pace_pt": budget_pt * idx // total_days,
            }
        )
    last = (
        days[-1] if days else {"used_pt": 0, "pace_pt": 0, "date": start_date.isoformat(), "day": 1}
    )
    return {
        "days_in_month": total_days,
        "days_in_period": total_days,
        "start_date": start_date.isoformat(),
        "today_date": min(today, start_date + timedelta(days=elapsed_days - 1)).isoformat(),
        "today_day": len(days),
        "budget_pt": budget_pt,
        "days": days,
        "future": future,
    } | _pace_fields(last["used_pt"], last["pace_pt"])


def _parse_pace_start(pace_start: Any, low: date, high: date) -> date | None:
    if not pace_start or not isinstance(pace_start, str):
        return None
    try:
        candidate = date.fromisoformat(pace_start)
    except ValueError:
        return None
    return candidate if low < candidate <= high else None


def on_track(
    free_rows: list[dict[str, Any]],
    budget_pt: int,
    month: str,
    today: date,
    pace_start: str = "",
) -> dict[str, Any]:
    """Spending so far day by day against an even-spend line for one calendar month."""
    year, number = map(int, month.split("-"))
    days_in_month = calendar.monthrange(year, number)[1]
    default_start = date(year, number, 1)
    month_end = date(year, number, days_in_month)
    cap = min(today, month_end) if today.strftime("%Y-%m") == month else month_end
    month_rows = [row for row in free_rows if row.get("date", "").startswith(month)]
    custom = _parse_pace_start(pace_start, default_start, cap)
    if custom:
        start = custom
        start_str = start.isoformat()
        spent_before = sum(free_delta(row) for row in month_rows if row.get("date", "") < start_str)
        eff_budget = max(0, budget_pt - spent_before)
        total_days = (month_end - start).days + 1
        elapsed = (
            min(total_days, (today - start).days + 1)
            if today.strftime("%Y-%m") == month
            else total_days
        )
        rows = [row for row in month_rows if row.get("date", "") >= start_str]
    else:
        start = default_start
        eff_budget = budget_pt
        total_days = days_in_month
        elapsed = today.day if today.strftime("%Y-%m") == month else days_in_month
        rows = month_rows
    return _build_pace_track(
        rows, eff_budget, start, today, elapsed, total_days, lambda d: str(d.day)
    ) | {"default_start_date": default_start.isoformat(), "custom_start": bool(custom)}


def pool_on_track(
    free_rows: list[dict[str, Any]],
    budget_pt: int,
    pool_start: str,
    today: date,
    min_days: int = POOL_PACE_DAYS,
    pace_start: str = "",
) -> dict[str, Any]:
    """Spending day by day since pool_start (or custom start date) against even-spend line."""
    default_start = date.fromisoformat(pool_start)
    end_str = today.isoformat()
    custom = _parse_pace_start(pace_start, default_start, today)
    if custom:
        start = custom
        start_str = start.isoformat()
        spent_before = sum(
            free_delta(row) for row in free_rows if pool_start <= row.get("date", "") < start_str
        )
        eff_budget = max(0, budget_pt - spent_before)
        rows = [row for row in free_rows if start_str <= row.get("date", "") <= end_str]
    else:
        start = default_start
        eff_budget = budget_pt
        rows = [row for row in free_rows if pool_start <= row.get("date", "") <= end_str]
    elapsed = max(1, (today - start).days + 1)
    total_days = max(min_days, elapsed)
    return _build_pace_track(
        rows, eff_budget, start, today, elapsed, total_days, lambda d: d.strftime("%m-%d")
    ) | {"default_start_date": default_start.isoformat(), "custom_start": bool(custom)}


def spending_pace(
    free_rows: list[dict[str, Any]],
    budget_pt: int,
    month: str,
    today: date,
    pool_start: str = "",
    pace_start: str = "",
) -> dict[str, Any]:
    """Even-spend pace for the active mode: income pool since pool_start, else calendar month."""
    if pool_start:
        return pool_on_track(free_rows, budget_pt, pool_start, today, pace_start=pace_start)
    return on_track(free_rows, budget_pt, month, today, pace_start=pace_start)


__all__ = [
    "POOL_PACE_DAYS",
    "SPLIT_BUCKETS",
    "_build_pace_track",
    "_extract_goal_allocs",
    "_month_index",
    "_month_key",
    "_pace_fields",
    "_parse_pace_start",
    "_trailing_averages",
    "add_months",
    "budget_calculator_context",
    "check_split",
    "guidance",
    "normalize_budget_suggestion",
    "on_track",
    "pool_formula_inputs",
    "pool_on_track",
    "recent_months",
    "runway",
    "scaled_split",
    "spending_pace",
]
