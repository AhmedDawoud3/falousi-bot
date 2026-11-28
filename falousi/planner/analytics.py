"""Spending & cashflow analytics: series, breakdowns, categories, items, and merchants."""

from __future__ import annotations

import calendar
import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from falousi.planner.budget import _month_index, add_months
from falousi.policy import (
    CATEGORY_SEP,
    account_balances,
    category_key,
    display_amount,
    free_delta,
    in_category,
    line_pt,
    merchant_key,
    my_share,
    normalize,
    stored_parts,
    table_key,
)

TOP_NOTES = 8
ANALYTICS_RANGES = ("month", "last_month", "30d", "90d", "ytd", "12m", "all", "custom")
WEEKDAYS_EGYPT = (
    (5, "sat"),
    (6, "sun"),
    (0, "mon"),
    (1, "tue"),
    (2, "wed"),
    (3, "thu"),
    (4, "fri"),
)


def day_groups(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group entry rows by date descending, computing each day's free spend total in code."""
    days: dict[str, dict[str, Any]] = {}
    for row in rows:
        day = row.get("date", "")
        bucket = days.setdefault(day, {"date": day, "free_pt": 0, "count": 0})
        bucket["count"] += 1
        if row.get("kind") in ("free", "refund"):
            bucket["free_pt"] += free_delta(row)
    return [days[day] for day in sorted(days, reverse=True)]


def entries_summary(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Code-computed totals for a filtered entries slice in integer piasters."""
    free_pt = fixed_pt = goal_pt = income_pt = 0
    for row in rows:
        kind = row.get("kind")
        if kind in ("free", "refund"):
            free_pt += free_delta(row)
        elif kind == "fixed":
            fixed_pt += my_share(row)
        elif kind == "goal":
            goal_pt += my_share(row)
        elif kind == "income":
            income_pt += row.get("amount_pt", 0)
    spent_pt = free_pt + fixed_pt + goal_pt
    return {
        "spent_pt": spent_pt,
        "income_pt": income_pt,
        "free_pt": free_pt,
        "fixed_pt": fixed_pt,
        "goal_pt": goal_pt,
        "net_pt": income_pt - spent_pt,
        "count": len(rows),
    }


def month_history(
    rows: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    months: list[str],
    default_budget_pt: int,
    account: str = "",
    cat_key: str = "",
    basis: str = "mine",
    include_budget: bool = True,
) -> list[dict[str, Any]]:
    """Monthly totals per kind and optional budget over `months`."""
    budgets = (
        {plan["RowKey"]: plan.get("free_pt", default_budget_pt) for plan in plans}
        if include_budget
        else {}
    )
    spent: dict[str, dict[str, int]] = {
        kind: defaultdict(int) for kind in ("free", "fixed", "goal")
    }
    income: dict[str, int] = defaultdict(int)
    for row in rows:
        if account and row.get("account") != account:
            continue
        if row["kind"] in spent or row["kind"] == "refund":
            if cat_key and not in_category(row.get("category", ""), cat_key):
                continue
            bucket = "free" if row["kind"] == "refund" else row["kind"]
            spent[bucket][row["date"][:7]] += _row_value(row, basis)
        elif row["kind"] == "income" and not cat_key:
            income[row["date"][:7]] += row["amount_pt"]
    return [
        {
            "month": month,
            "used_pt": spent["free"][month],
            "fixed_pt": spent["fixed"][month],
            "goal_pt": spent["goal"][month],
            "budget_pt": budgets.get(month, default_budget_pt) if include_budget else None,
            "income_pt": income[month],
        }
        for month in months
    ]


def _row_value(row: dict[str, Any], basis: str = "mine") -> int:
    val = display_amount(row) if basis == "gross" else my_share(row)
    return -val if row.get("kind") == "refund" else val


def _parse_receipt_json(row: dict[str, Any]) -> dict[str, Any] | None:
    raw = row.get("receipt")
    if not raw:
        return None
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _receipt_line_pt(line: dict[str, Any]) -> int | None:
    if line.get("pt") is not None:
        return int(line["pt"])
    if line.get("unit_pt") is not None:
        return line_pt(line)
    return None


def _scale_pt(val: int, scale: Decimal | None) -> int:
    if scale is None:
        return int(val)
    return int((Decimal(int(val)) * scale).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def top_notes(
    free_rows: list[dict[str, Any]],
    basis: str = "mine",
    limit: int = TOP_NOTES,
    sort: str = "amount",
) -> list[dict[str, Any]]:
    """Rank top entry notes by spend or frequency."""
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in free_rows:
        label = row["note"] or row.get("category") or "-"
        totals[label][0] += _row_value(row, basis)
        totals[label][1] += 1
    if sort == "count":
        ranked = sorted(totals.items(), key=lambda pair: (-pair[1][1], -pair[1][0]))[:limit]
    else:
        ranked = sorted(totals.items(), key=lambda pair: (-pair[1][0], -pair[1][1]))[:limit]
    return [{"note": note, "total_pt": total, "count": count} for note, (total, count) in ranked]


def top_items(
    rows: list[dict[str, Any]],
    basis: str = "mine",
    limit: int = TOP_NOTES,
    sort: str = "amount",
) -> list[dict[str, Any]]:
    """Rank normalized receipt items and non-receipt entry notes by spend or purchase count."""
    groups: dict[str, dict[str, Any]] = {}
    for row in rows:
        target = _row_value(row, basis)
        sign = -1 if target < 0 else 1
        abs_target = abs(target)
        gross = display_amount(row)
        rec = _parse_receipt_json(row)
        lines = (rec.get("lines") or []) if rec else []
        priced = [(ln, pt) for ln in lines if (pt := _receipt_line_pt(ln)) is not None and pt > 0]
        if priced:
            scale = (
                Decimal(abs_target) / Decimal(gross)
                if basis == "mine" and gross > 0 and abs_target != gross
                else None
            )
            for ln, raw_pt in priced:
                name = str(ln.get("name") or ln.get("original") or "").strip()
                raw_ik = normalize(ln.get("item_key") or ln.get("original") or name)
                ik = table_key(raw_ik) or normalize(name) or name or "-"
                bucket = groups.setdefault(
                    ik, {"key": ik, "name": name or ik, "total_pt": 0, "count": 0}
                )
                bucket["total_pt"] += sign * _scale_pt(raw_pt, scale)
                bucket["count"] += 1
                if not bucket["name"] and name:
                    bucket["name"] = name
        else:
            label = str(row.get("note") or row.get("category") or "-").strip()
            ik = table_key(normalize(label)) or normalize(label) or label
            bucket = groups.setdefault(ik, {"key": ik, "name": label, "total_pt": 0, "count": 0})
            bucket["total_pt"] += target
            bucket["count"] += 1
    if sort == "count":
        return sorted(groups.values(), key=lambda g: (-g["count"], -g["total_pt"], g["key"]))[
            :limit
        ]
    return sorted(groups.values(), key=lambda g: (-g["total_pt"], -g["count"], g["key"]))[:limit]


def top_merchants(
    rows: list[dict[str, Any]],
    merchants: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
    basis: str = "mine",
    limit: int = TOP_NOTES,
    sort: str = "amount",
) -> list[dict[str, Any]]:
    """Rank merchants in period rows by spend or visit count."""
    canonical = {m["RowKey"]: m.get("name") or "" for m in merchants if m.get("RowKey")}
    groups: dict[str, dict[str, Any]] = {}
    for row in rows:
        rec = _parse_receipt_json(row)
        raw_name = str(row.get("merchant") or (rec.get("merchant") if rec else "") or "").strip()
        mk = str(
            row.get("merchant_key") or (merchant_key(raw_name) if raw_name else "") or ""
        ).strip()
        if not mk and not raw_name:
            continue
        key = mk or normalize(raw_name) or raw_name
        display = canonical.get(mk) or raw_name or mk
        bucket = groups.setdefault(key, {"key": key, "name": display, "total_pt": 0, "count": 0})
        bucket["total_pt"] += _row_value(row, basis)
        bucket["count"] += 1
    if sort == "count":
        return sorted(groups.values(), key=lambda g: (-g["count"], -g["total_pt"], g["key"]))[
            :limit
        ]
    return sorted(groups.values(), key=lambda g: (-g["total_pt"], -g["count"], g["key"]))[:limit]


def _cap_line_vals(line_vals: list[tuple[str, int]], abs_target: int) -> list[tuple[str, int]]:
    cat_sum = sum(v for _, v in line_vals)
    if not (cat_sum > abs_target >= 0 and cat_sum > 0):
        return line_vals
    used = 0
    adj: list[tuple[str, int]] = []
    for li, (lcat, val) in enumerate(line_vals):
        if li < len(line_vals) - 1:
            scaled = Decimal(abs_target) * Decimal(val) / Decimal(cat_sum)
            sv = min(abs_target - used, int(scaled.quantize(Decimal(1), rounding=ROUND_HALF_UP)))
            used += sv
        else:
            sv = max(0, abs_target - used)
        adj.append((lcat, sv))
    return adj


def by_category(
    free_rows: list[dict[str, Any]],
    categories: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
    basis: str = "mine",
    limit: int | None = None,
    sort: str = "amount",
) -> list[dict[str, Any]]:
    """Top-level categories, largest first, each with its `children`."""
    known = {row["RowKey"]: row for row in categories}
    for row in categories:
        if row.get("canonical"):
            known.setdefault(category_key(row["canonical"]), row)
    nodes: dict[str, dict[str, Any]] = {}
    roots: list[dict[str, Any]] = []
    seen_rows: dict[str, set[Any]] = defaultdict(set)

    def credit(row_id: Any, cat_str: str | None, val: int) -> None:
        parts = stored_parts(cat_str) or [""]
        parent = roots
        for depth in range(1, len(parts) + 1):
            key = category_key(CATEGORY_SEP.join(parts[:depth]))
            if key not in nodes:
                stored = known.get(key, {})
                path = stored.get("canonical") or CATEGORY_SEP.join(parts[:depth])
                nodes[key] = {
                    "category": path,
                    "name": stored_parts(path)[-1] if path else "",
                    "key": key,
                    "total_pt": 0,
                    "count": 0,
                    "limit_pt": stored.get("limit_pt") or None,
                    "children": [],
                }
                parent.append(nodes[key])
            nodes[key]["total_pt"] += val
            if row_id not in seen_rows[key]:
                seen_rows[key].add(row_id)
                nodes[key]["count"] += 1
            parent = nodes[key]["children"]

    for idx, row in enumerate(free_rows):
        row_id = row.get("RowKey") or idx
        target = _row_value(row, basis)
        sign = -1 if target < 0 else 1
        abs_target = abs(target)
        gross = display_amount(row)
        rec = _parse_receipt_json(row)
        lines = (rec.get("lines") or []) if rec else []
        cat_lines = [
            (lcat, lpt)
            for ln in lines
            if (lcat := (ln.get("category") or "").strip())
            and (lpt := _receipt_line_pt(ln)) is not None
            and lpt > 0
        ]
        if cat_lines:
            scale = (
                Decimal(abs_target) / Decimal(gross)
                if basis == "mine" and gross > 0 and abs_target != gross
                else None
            )
            line_vals = _cap_line_vals(
                [(lcat, _scale_pt(lpt, scale)) for lcat, lpt in cat_lines], abs_target
            )
            attributed = 0
            for lcat, val in line_vals:
                if val > 0:
                    credit(row_id, lcat, sign * val)
                    attributed += val
            remainder = abs_target - attributed
            if remainder > 0:
                credit(row_id, row.get("category"), sign * remainder)
        else:
            credit(row_id, row.get("category"), target)

    def ranked(level: list[dict[str, Any]], is_root: bool = False) -> list[dict[str, Any]]:
        if sort == "count":
            level.sort(key=lambda node: (-node["count"], -node["total_pt"]))
        else:
            level.sort(key=lambda node: -node["total_pt"])
        for node in level:
            ranked(node["children"], False)
        return level[:limit] if (is_root and limit) else level

    return ranked(roots, True)


def flat_categories(tree: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every node of a `by_category` tree, parents before children."""
    return [item for node in tree for item in [node, *flat_categories(node["children"])]]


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
        if cat_key and not in_category(row.get("category", ""), cat_key):
            continue
        out.append(row)
    return out


def _delta_pct(current: int, previous: int) -> float | None:
    if previous <= 0:
        return None
    return round(((current - previous) / previous) * 100, 1)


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
) -> dict[str, Any]:
    """Spending series over time (daily/weekly/monthly depending on horizon)."""
    start, end = bounds["start"], bounds["end"]
    span_days = max(1, (end - start).days + 1)
    prev_start: date | None = bounds.get("prev_start")
    show_pace = bounds["range"] in ("month", "last_month") and budget_pt > 0
    full_days = max(1, (bounds["full_end"] - start).days + 1)
    cur_by: dict[Any, int] = defaultdict(int)
    prev_by: dict[int, int] = defaultdict(int)

    if span_days <= 92:
        granularity = "day"
        is_month = bounds["range"] in ("month", "last_month")
        for row in spend_rows:
            cur_by[date.fromisoformat(row["date"])] += _row_value(row, basis)
        if prev_start:
            for row in prev_rows:
                idx = (date.fromisoformat(row["date"]) - prev_start).days
                if idx >= 0:
                    prev_by[idx] += _row_value(row, basis)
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
            cur_by[(date.fromisoformat(row["date"]) - start).days // 7] += _row_value(row, basis)
        if prev_start:
            for row in prev_rows:
                idx = (date.fromisoformat(row["date"]) - prev_start).days // 7
                if idx >= 0:
                    prev_by[idx] += _row_value(row, basis)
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
        cur_by[row["date"][:7]] += _row_value(row, basis)
    if prev_start:
        p_first = prev_start.strftime("%Y-%m")
        for row in prev_rows:
            idx = _month_index(row["date"][:7]) - _month_index(p_first)
            if idx >= 0:
                prev_by[idx] += _row_value(row, basis)
    buckets = [(date.fromisoformat(f"{m}-01"), m) for m in months]
    pace_m: list[int | None] = [None] * len(months)
    return {
        "granularity": granularity,
        "points": _series_points(buckets, cur_by, prev_by, months, prev_start is not None, pace_m),
    }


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
            if cat_key and not in_category(row.get("category", ""), cat_key):
                continue
            spend[acc] += _row_value(row, basis)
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
            val = _row_value(row, basis)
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
                prev_spend += _row_value(row, basis)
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
