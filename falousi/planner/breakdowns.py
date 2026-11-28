"""Day/month groups and category, note, item, and merchant breakdowns."""

from __future__ import annotations

import json
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from falousi.domain.policy import (
    CATEGORY_SEP,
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
WEEKDAYS_EGYPT = (
    (5, "sat"),
    (6, "sun"),
    (0, "mon"),
    (1, "tue"),
    (2, "wed"),
    (3, "thu"),
    (4, "fri"),
)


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
