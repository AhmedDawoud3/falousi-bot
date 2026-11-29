"""Time-range resolution, row filtering, and period spend series."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from falousi.planner.breakdowns import _row_value
from falousi.planner.budget import _month_index, add_months
from falousi.planner.slices import row_category_pt, row_in_category

ANALYTICS_RANGES = ("month", "last_month", "30d", "90d", "ytd", "12m", "all", "custom")


def _month_bounds(month: str) -> tuple[date, date]:
    year, number = map(int, month.split("-"))
    last_day = calendar.monthrange(year, number)[1]
    return date(year, number, 1), date(year, number, last_day)


def resolve_range(
    range_kind: str | None,
    month: str,
    start_str: str,
    end_str: str,
    rows: list[dict[str, Any]],
    today: date,
) -> dict[str, Any]:
    """Resolve an analytics time selector into current and equal-length comparison bounds."""
    kind = range_kind or "month"
    if kind == "month":
        start, end = _month_bounds(month)
        effective_end = min(end, today) if month == today.strftime("%Y-%m") else end
        prev_start, prev_end = _month_bounds(add_months(month, -1))
        anchor = month
    elif kind == "last_month":
        anchor = add_months(today.strftime("%Y-%m"), -1)
        start, end = _month_bounds(anchor)
        effective_end = end
        prev_start, prev_end = _month_bounds(add_months(anchor, -1))
    elif kind in ("30d", "90d"):
        days = 30 if kind == "30d" else 90
        start = today - timedelta(days=days - 1)
        effective_end = end = today
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=days - 1)
        anchor = today.strftime("%Y-%m")
    elif kind == "ytd":
        start = date(today.year, 1, 1)
        effective_end = end = today
        prev_start = date(today.year - 1, 1, 1)
        prev_end = date(
            today.year - 1,
            today.month,
            min(today.day, calendar.monthrange(today.year - 1, today.month)[1]),
        )
        anchor = today.strftime("%Y-%m")
    elif kind == "12m":
        anchor = today.strftime("%Y-%m")
        start, _ = _month_bounds(add_months(anchor, -11))
        effective_end = end = today
        prev_start, _ = _month_bounds(add_months(anchor, -23))
        _, prev_end = _month_bounds(add_months(anchor, -12))
    elif kind == "all":
        dated = [date.fromisoformat(row["date"]) for row in rows if row.get("date")]
        start = min(dated) if dated else today
        effective_end = end = max(today, max(dated)) if dated else today
        return {
            "range": kind,
            "start": start,
            "end": effective_end,
            "full_end": end,
            "anchor_month": end.strftime("%Y-%m"),
            "prev_start": None,
            "prev_end": None,
        }
    elif kind == "custom":
        start = date.fromisoformat(start_str)
        end = date.fromisoformat(end_str)
        if start > end:
            raise ValueError("from")
        span_days = (end - start).days + 1
        effective_end = end
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=span_days - 1)
        anchor = end.strftime("%Y-%m")
    else:
        raise ValueError("range")
    return {
        "range": kind,
        "start": start,
        "end": effective_end,
        "full_end": end,
        "anchor_month": anchor,
        "prev_start": prev_start,
        "prev_end": prev_end,
    }


def _in_period(day_str: str, start_iso: str, end_iso: str) -> bool:
    return bool(day_str) and start_iso <= day_str <= end_iso


def filter_rows(
    rows: list[dict[str, Any]],
    start_date: date,
    end_date: date,
    kinds: tuple[str, ...] | set[str] = (),
    account: str = "",
    cat_key: str = "",
) -> list[dict[str, Any]]:
    """Rows in [start_date, end_date] matching optional account, kind set, and category."""
    start_iso, end_iso = start_date.isoformat(), end_date.isoformat()
    out: list[dict[str, Any]] = []
    for row in rows:
        if not _in_period(row.get("date", ""), start_iso, end_iso):
            continue
        if kinds and row.get("kind") not in kinds:
            continue
        if account and row.get("account") != account:
            continue
        if cat_key and not row_in_category(row, cat_key):
            continue
        out.append(row)
    return out


def _series_points(
    buckets: list[tuple[date, str]],
    cur_by: dict[Any, int],
    prev_by: dict[int, int],
    cur_keys: list[Any],
    has_prev: bool,
    pace_targets: list[int | None],
) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    running, prev_running = 0, 0
    for idx, ((day, label), cur_key) in enumerate(zip(buckets, cur_keys, strict=True)):
        spent = cur_by[cur_key]
        running += spent
        p_spent = prev_by[idx] if has_prev else 0
        prev_running += p_spent
        points.append(
            {
                "date": day.isoformat(),
                "label": label,
                "spent_pt": spent,
                "cumulative_pt": running,
                "pace_pt": pace_targets[idx],
                "prev_spent_pt": p_spent if has_prev else None,
                "prev_cumulative_pt": prev_running if has_prev else None,
            }
        )
    return points


def period_series(
    spend_rows: list[dict[str, Any]],
    prev_rows: list[dict[str, Any]],
    bounds: dict[str, Any],
    budget_pt: int,
    basis: str = "mine",
    cat_key: str = "",
) -> dict[str, Any]:
    """Spending series over time (daily/weekly/monthly depending on horizon)."""
    start, end = bounds["start"], bounds["end"]
    span_days = max(1, (end - start).days + 1)
    prev_start: date | None = bounds.get("prev_start")
    show_pace = bounds["range"] in ("month", "last_month") and budget_pt > 0
    full_days = max(1, (bounds["full_end"] - start).days + 1)
    cur_by: dict[Any, int] = defaultdict(int)
    prev_by: dict[int, int] = defaultdict(int)

    def _val(row: dict[str, Any]) -> int:
        return row_category_pt(row, cat_key, basis) if cat_key else _row_value(row, basis)

    if span_days <= 92:
        granularity = "day"
        is_month = bounds["range"] in ("month", "last_month")
        for row in spend_rows:
            cur_by[date.fromisoformat(row["date"])] += _val(row)
        if prev_start:
            for row in prev_rows:
                idx = (date.fromisoformat(row["date"]) - prev_start).days
                if idx >= 0:
                    prev_by[idx] += _val(row)
        days = [start + timedelta(days=idx) for idx in range(span_days)]
        buckets = [(d, str(d.day) if is_month else d.isoformat()[5:]) for d in days]
        pace: list[int | None] = [
            (budget_pt * (idx + 1) // full_days) if show_pace else None for idx in range(span_days)
        ]
        return {
            "granularity": granularity,
            "points": _series_points(buckets, cur_by, prev_by, days, prev_start is not None, pace),
        }

    if span_days <= 400:
        granularity = "week"
        n_buckets = (span_days + 6) // 7
        for row in spend_rows:
            cur_by[(date.fromisoformat(row["date"]) - start).days // 7] += _val(row)
        if prev_start:
            for row in prev_rows:
                idx = (date.fromisoformat(row["date"]) - prev_start).days // 7
                if idx >= 0:
                    prev_by[idx] += _val(row)
        bucket_days = [start + timedelta(days=idx * 7) for idx in range(n_buckets)]
        buckets = [(d, d.isoformat()[5:]) for d in bucket_days]
        pace_none: list[int | None] = [None] * n_buckets
        return {
            "granularity": granularity,
            "points": _series_points(
                buckets,
                cur_by,
                prev_by,
                list(range(n_buckets)),
                prev_start is not None,
                pace_none,
            ),
        }

    granularity = "month"
    months: list[str] = []
    cur = start.strftime("%Y-%m")
    last_m = end.strftime("%Y-%m")
    while cur <= last_m:
        months.append(cur)
        cur = add_months(cur, 1)
    for row in spend_rows:
        cur_by[row["date"][:7]] += _val(row)
    if prev_start:
        p_first = prev_start.strftime("%Y-%m")
        for row in prev_rows:
            idx = _month_index(row["date"][:7]) - _month_index(p_first)
            if idx >= 0:
                prev_by[idx] += _val(row)
    buckets = [(date.fromisoformat(f"{m}-01"), m) for m in months]
    pace_m: list[int | None] = [None] * len(months)
    return {
        "granularity": granularity,
        "points": _series_points(buckets, cur_by, prev_by, months, prev_start is not None, pace_m),
    }
