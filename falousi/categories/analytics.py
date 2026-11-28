"""Category analytics: hierarchy, variance bridge, trends, stats, Pareto, heatmaps."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

from falousi import planner, policy
from falousi.categories import taxonomy

UNCATEGORIZED_ID = "__uncategorized__"
OTHER_ID = "__other__"
WEEKDAYS_EGYPT = (
    (5, "sat"),
    (6, "sun"),
    (0, "mon"),
    (1, "tue"),
    (2, "wed"),
    (3, "thu"),
    (4, "fri"),
)


def _line_cat_pair(ln: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> tuple[str, int] | None:
    lcat = (ln.get("category_id") or ln.get("category") or "").strip()
    lpt = planner._receipt_line_pt(ln)
    if not lcat or lpt is None or lpt <= 0:
        return None
    node = taxonomy.resolve_node(nodes, lcat)
    return (node["id"] if node else lcat, lpt)


def _receipt_cat_lines(
    row: dict[str, Any], nodes: dict[str, dict[str, Any]]
) -> list[tuple[str, int]]:
    rec = planner._parse_receipt_json(row)
    lines = (rec.get("lines") or ()) if rec else ()
    pairs = (_line_cat_pair(ln, nodes) for ln in lines)
    return [p for p in pairs if p is not None]


def _clamp_scaled_item(abs_target: int, val: int, csum: int, used: int, is_last: bool) -> int:
    if is_last:
        return max(0, abs_target - used)
    part = int(
        (Decimal(abs_target) * Decimal(val) / Decimal(csum)).quantize(
            Decimal(1), rounding=ROUND_HALF_UP
        )
    )
    return min(abs_target - used, part)


def _allocate_line_slices(
    cat_lines: list[tuple[str, int]],
    abs_target: int,
    gross: int,
    basis: str,
) -> list[tuple[str, int]]:
    scale = (
        Decimal(abs_target) / Decimal(gross)
        if basis == "mine" and gross > 0 and abs_target != gross
        else None
    )
    vals = [(cid, planner._scale_pt(lpt, scale)) for cid, lpt in cat_lines]
    csum = sum(v for _, v in vals)
    if csum <= abs_target or csum <= 0 or abs_target < 0:
        return vals
    used, adj = 0, []
    last_idx = len(vals) - 1
    for idx, (cid, val) in enumerate(vals):
        sv = _clamp_scaled_item(abs_target, val, csum, used, idx == last_idx)
        used += sv
        adj.append((cid, sv))
    return adj


def _row_category_slices(
    row: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
    basis: str = "mine",
) -> list[tuple[str, int]]:
    """Split a transaction (and v2 receipt lines) into `[(cat_id, signed_pt)]`."""
    target = planner._row_value(row, basis)
    cat_lines = _receipt_cat_lines(row, nodes)
    if not cat_lines:
        return [(_row_cat_id(row, nodes), target)]
    sign = -1 if target < 0 else 1
    abs_target = abs(target)
    vals = _allocate_line_slices(cat_lines, abs_target, policy.display_amount(row), basis)
    out = [(cid, sign * v) for cid, v in vals if v > 0]
    remainder = abs_target - sum(v for _, v in vals if v > 0)
    if remainder > 0:
        out.append((_row_cat_id(row, nodes), sign * remainder))
    return out


def _row_cat_id(row: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> str:
    cid = (row.get("category_id") or "").strip()
    if cid and cid in nodes:
        return cid
    label = (row.get("category") or "").strip()
    if label:
        node = taxonomy.resolve_node(nodes, label)
        if node:
            return node["id"]
        return f"legacy:{policy.category_key(label)}"
    return UNCATEGORIZED_ID


def _node_meta(cid: str, nodes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if cid == UNCATEGORIZED_ID:
        return {
            "id": UNCATEGORIZED_ID,
            "parent_id": "",
            "name_en": "Uncategorized",
            "name_ar": "غير مصنف",
            "canonical": "غير مصنف",
            "canonical_en": "Uncategorized",
            "pinned": False,
            "limit_pt": None,
        }
    if cid in nodes:
        return nodes[cid]
    label = cid.removeprefix("legacy:")
    return {
        "id": cid,
        "parent_id": "",
        "name_en": label,
        "name_ar": label,
        "canonical": label,
        "canonical_en": label,
        "pinned": False,
        "limit_pt": None,
    }


def _aggregate_by_node(
    rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    basis: str = "mine",
) -> tuple[dict[str, int], dict[str, int], dict[str, list[int]]]:
    own_pt: dict[str, int] = defaultdict(int)
    seen_rows: dict[str, set[Any]] = defaultdict(set)
    tickets: dict[str, list[int]] = defaultdict(list)
    for row in rows:
        rk = row.get("RowKey") or id(row)
        for cid, pt in _row_category_slices(row, nodes, basis):
            own_pt[cid] += pt
            seen_rows[cid].add(rk)
            if pt > 0:
                tickets[cid].append(pt)
    return own_pt, {k: len(v) for k, v in seen_rows.items()}, tickets


def _delta_pct(cur: int, prev: int) -> float | None:
    if prev <= 0:
        return None
    return round(((cur - prev) / prev) * 100, 1)


def _build_hierarchy_maps(
    active_ids: set[str],
    nodes: dict[str, dict[str, Any]],
    cur_pt: dict[str, int],
) -> tuple[dict[str, dict[str, Any]], dict[str, list[str]]]:
    tree_nodes: dict[str, dict[str, Any]] = {}
    children_map: dict[str, list[str]] = defaultdict(list)
    for cid in active_ids:
        for aid in _node_meta(cid, nodes).get("ancestors") or [cid]:
            if aid in tree_nodes:
                continue
            am = _node_meta(aid, nodes)
            tree_nodes[aid] = {
                "id": aid,
                "parent_id": am.get("parent_id", ""),
                "name_en": am["name_en"],
                "name_ar": am["name_ar"],
                "canonical": am["canonical"],
                "canonical_en": am["canonical_en"],
                "pinned": bool(am.get("pinned")),
                "limit_pt": am.get("limit_pt"),
                "own_pt": cur_pt.get(aid, 0),
                "total_pt": 0,
                "prev_pt": 0,
                "count": 0,
                "children": [],
            }
            children_map[am.get("parent_id", "")].append(aid)
    return tree_nodes, children_map


def _rollup_tree_node(
    nid: str,
    tree_nodes: dict[str, dict[str, Any]],
    children_map: dict[str, list[str]],
    cur_pt: dict[str, int],
    prev_pt: dict[str, int],
    cur_cnt: dict[str, int],
) -> dict[str, Any]:
    node = tree_nodes[nid]
    kids = [
        _rollup_tree_node(k, tree_nodes, children_map, cur_pt, prev_pt, cur_cnt)
        for k in children_map.get(nid, [])
    ]
    total = cur_pt.get(nid, 0) + sum(k["total_pt"] for k in kids)
    prev_total = prev_pt.get(nid, 0) + sum(k["prev_pt"] for k in kids)
    node["total_pt"] = total
    node["prev_pt"] = prev_total
    node["count"] = cur_cnt.get(nid, 0) + sum(k["count"] for k in kids)
    node["delta_pt"], node["delta_pct"] = total - prev_total, _delta_pct(total, prev_total)
    kids.sort(key=lambda c: (-c["total_pt"], c["id"]))
    for k in kids:
        k["parent_share_pct"] = round((k["total_pt"] / total) * 100, 1) if total > 0 else 0.0
    node["children"] = kids
    return node


def _apply_tree_shares(node: dict[str, Any], grand_total: int, parent_total: int) -> None:
    node["share_pct"] = round((node["total_pt"] / grand_total) * 100, 1) if grand_total > 0 else 0.0
    node["parent_share_pct"] = (
        round((node["total_pt"] / parent_total) * 100, 1) if parent_total > 0 else node["share_pct"]
    )
    for c in node["children"]:
        _apply_tree_shares(c, grand_total, node["total_pt"])


def category_hierarchy(
    period_rows: Sequence[dict[str, Any]],
    prev_rows: Sequence[dict[str, Any]] | None,
    nodes: dict[str, dict[str, Any]],
    *,
    basis: str = "mine",
) -> list[dict[str, Any]]:
    """Build recursive category tree with totals, counts, share %, parent share %, and delta %."""
    cur_pt, cur_cnt, _ = _aggregate_by_node(period_rows, nodes, basis)
    prev_pt, _, _ = _aggregate_by_node(prev_rows or (), nodes, basis)
    tree_nodes, children_map = _build_hierarchy_maps(set(cur_pt) | set(prev_pt), nodes, cur_pt)
    roots = [
        _rollup_tree_node(nid, tree_nodes, children_map, cur_pt, prev_pt, cur_cnt)
        for nid in children_map.get("", [])
    ]
    grand_total = sum(r["total_pt"] for r in roots)
    for r in roots:
        _apply_tree_shares(r, grand_total, grand_total)
    roots.sort(key=lambda r: (-r["total_pt"], r["id"]))
    return [r for r in roots if r["total_pt"] != 0 or r["prev_pt"] != 0]


def variance_bridge(
    period_rows: Sequence[dict[str, Any]],
    baseline_rows: Sequence[dict[str, Any]] | None,
    nodes: dict[str, dict[str, Any]],
    *,
    basis: str = "mine",
    baseline_scale: float = 1.0,
    max_drivers: int = 8,
) -> dict[str, Any]:
    """Decompose net spend change (current - scaled baseline) with residual `other`."""
    cur_pt, _, _ = _aggregate_by_node(period_rows, nodes, basis)
    base_pt, _, _ = _aggregate_by_node(baseline_rows or (), nodes, basis)
    scaled_base = {cid: round(pt * baseline_scale) for cid, pt in base_pt.items()}
    cur_total = sum(cur_pt.values())
    base_total = sum(scaled_base.values())
    net_delta = cur_total - base_total

    diffs: list[dict[str, Any]] = []
    for cid in set(cur_pt) | set(scaled_base):
        c_val = cur_pt.get(cid, 0)
        b_val = scaled_base.get(cid, 0)
        delta = c_val - b_val
        if delta == 0:
            continue
        meta = _node_meta(cid, nodes)
        diffs.append(
            {
                "id": cid,
                "name_en": meta["name_en"],
                "name_ar": meta["name_ar"],
                "canonical": meta["canonical"],
                "canonical_en": meta["canonical_en"],
                "current_pt": c_val,
                "baseline_pt": b_val,
                "delta_pt": delta,
                "delta_pct": _delta_pct(c_val, b_val),
            }
        )
    diffs.sort(key=lambda d: (-abs(d["delta_pt"]), d["id"]))
    drivers = diffs[:max_drivers]
    other_delta = net_delta - sum(d["delta_pt"] for d in drivers)
    return {
        "baseline_total_pt": base_total,
        "current_total_pt": cur_total,
        "net_delta_pt": net_delta,
        "net_delta_pct": _delta_pct(cur_total, base_total),
        "drivers": drivers,
        "other_delta_pt": other_delta,
    }


def _month_cat_totals(
    all_rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    month_set: set[str],
    kinds: Sequence[str],
    account: str,
    basis: str,
) -> tuple[dict[str, dict[str, int]], dict[str, int]]:
    analytics_kinds = (*kinds, "refund") if "free" in kinds else tuple(kinds)
    by_month: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    totals: dict[str, int] = defaultdict(int)
    for row in all_rows:
        m = (row.get("date") or "")[:7]
        if (
            m not in month_set
            or row.get("kind") not in analytics_kinds
            or (account and row.get("account") != account)
        ):
            continue
        for cid, pt in _row_category_slices(row, nodes, basis):
            by_month[m][cid] += pt
            totals[cid] += pt
    return by_month, totals


def _trend_points(
    months: Sequence[str],
    by_month: dict[str, dict[str, int]],
    top_ids: list[str],
    has_other: bool,
) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    for m in months:
        m_vals = {cid: by_month[m].get(cid, 0) for cid in top_ids}
        if has_other:
            m_vals[OTHER_ID] = sum(pt for cid, pt in by_month[m].items() if cid not in top_ids)
        m_total = sum(m_vals.values())
        shares = {
            cid: round((pt / m_total) * 100, 1) if m_total > 0 else 0.0
            for cid, pt in m_vals.items()
        }
        points.append({"month": m, "total_pt": m_total, "values": m_vals, "shares": shares})
    return points


def _trend_series(
    series_ids: list[str],
    points: list[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for cid in series_ids:
        meta = (
            {"name_en": "Other", "name_ar": "أخرى", "canonical": "أخرى", "canonical_en": "Other"}
            if cid == OTHER_ID
            else _node_meta(cid, nodes)
        )
        first_share = points[0]["shares"].get(cid, 0.0) if points else 0.0
        last_share = points[-1]["shares"].get(cid, 0.0) if points else 0.0
        out.append(
            {
                "id": cid,
                "name_en": meta["name_en"],
                "name_ar": meta["name_ar"],
                "canonical": meta["canonical"],
                "canonical_en": meta["canonical_en"],
                "total_pt": sum(p["values"].get(cid, 0) for p in points),
                "share_drift_pct": round(last_share - first_share, 1),
            }
        )
    return out


def category_trends(
    all_rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    months: Sequence[str],
    *,
    kinds: Sequence[str] = ("free",),
    account: str = "",
    basis: str = "mine",
    top_k: int = 6,
) -> dict[str, Any]:
    """Monthly category totals and % shares across `months`, keeping Top-K plus 'Other'."""
    by_month, totals = _month_cat_totals(all_rows, nodes, set(months), kinds, account, basis)
    ranked = [cid for cid, _ in sorted(totals.items(), key=lambda p: (-p[1], p[0]))]
    top_ids = ranked[:top_k]
    has_other = len(ranked) > top_k
    series_ids = [*top_ids, OTHER_ID] if has_other else top_ids
    points = _trend_points(months, by_month, top_ids, has_other)
    return {
        "months": list(months),
        "series": _trend_series(series_ids, points, nodes),
        "points": points,
    }


def _percentile(sorted_vals: Sequence[int], pct: float) -> int:
    if not sorted_vals:
        return 0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil(pct * len(sorted_vals)) - 1))
    return int(sorted_vals[idx])


def _robust_spread(values: Sequence[int], med: int) -> float:
    if not values:
        return 0.0
    devs = sorted(abs(v - med) for v in values)
    mad = float(median(devs))
    if mad > 0:
        return 1.4826 * mad
    return max(abs(med) * 0.25, 100.0) if med > 0 else 100.0


def _anomaly_flag(total_pt: int, expected_pt: int, z_score: float) -> str:
    if expected_pt <= 0:
        return "normal"
    if z_score >= 1.75 and total_pt - expected_pt >= 2000:
        return "high"
    return "low" if z_score <= -1.75 else "normal"


def _build_profile_entry(
    cid: str,
    total_pt: int,
    grand: int,
    cnt: int,
    tix: list[int],
    hist_vals: list[int],
    pace_factor: float,
    nodes: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    nonzero_hist = [v for v in hist_vals if v > 0]
    base_med = int(median(nonzero_hist)) if nonzero_hist else 0
    expected_pt = round(base_med * pace_factor)
    scale = _robust_spread(nonzero_hist, base_med) * pace_factor if nonzero_hist else 0.0
    z_score = round((total_pt - expected_pt) / scale, 2) if (expected_pt > 0 and scale > 0) else 0.0
    meta = _node_meta(cid, nodes)
    q1, q3 = _percentile(tix, 0.25), _percentile(tix, 0.75)
    return {
        "id": cid,
        "name_en": meta["name_en"],
        "name_ar": meta["name_ar"],
        "canonical": meta["canonical"],
        "canonical_en": meta["canonical_en"],
        "pinned": bool(meta.get("pinned")),
        "limit_pt": meta.get("limit_pt"),
        "total_pt": total_pt,
        "count": cnt,
        "share_pct": round((total_pt / grand) * 100, 1) if grand > 0 else 0.0,
        "mean_pt": total_pt // cnt if cnt else 0,
        "median_pt": int(median(tix)),
        "p90_pt": _percentile(tix, 0.90),
        "max_pt": tix[-1],
        "iqr_pt": max(0, q3 - q1),
        "baseline_median_pt": base_med,
        "expected_pt": expected_pt,
        "delta_vs_baseline_pt": total_pt - expected_pt,
        "delta_vs_baseline_pct": _delta_pct(total_pt, expected_pt),
        "robust_z": z_score,
        "anomaly": _anomaly_flag(total_pt, expected_pt, z_score),
        "sparkline": [*hist_vals, total_pt],
    }


def _pace_factor_for(bounds: dict[str, Any]) -> float:
    full_days = (
        max(1, (bounds["full_end"] - bounds["start"]).days + 1)
        if bounds.get("full_end") and bounds.get("start")
        else 30
    )
    elapsed_days = (
        max(1, (bounds["end"] - bounds["start"]).days + 1)
        if bounds.get("end") and bounds.get("start")
        else full_days
    )
    return elapsed_days / full_days if bounds.get("range") == "month" else 1.0


def category_profiles(
    period_rows: Sequence[dict[str, Any]],
    history_rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    bounds: dict[str, Any],
    *,
    kinds: Sequence[str] = ("free",),
    account: str = "",
    basis: str = "mine",
    trailing_months: int = 6,
) -> list[dict[str, Any]]:
    """Statistical distribution + pace-adjusted trailing baseline + MAD anomaly flags."""
    cur_pt, cur_cnt, cur_tickets = _aggregate_by_node(period_rows, nodes, basis)
    grand = sum(cur_pt.values())
    anchor = bounds.get("anchor_month") or date.today().strftime("%Y-%m")
    hist_months = planner.recent_months(anchor, trailing_months + 1)[:-1]
    by_month_cat, _ = _month_cat_totals(
        history_rows, nodes, set(hist_months), kinds, account, basis
    )
    pace_factor = _pace_factor_for(bounds)
    return [
        _build_profile_entry(
            cid,
            total_pt,
            grand,
            cur_cnt.get(cid, 0),
            sorted(cur_tickets.get(cid) or [max(0, total_pt)]),
            [by_month_cat[m].get(cid, 0) for m in hist_months],
            pace_factor,
            nodes,
        )
        for cid, total_pt in sorted(cur_pt.items(), key=lambda p: (-p[1], p[0]))
    ]


def frequency_ticket_quadrant(
    period_rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    *,
    basis: str = "mine",
) -> dict[str, Any]:
    cur_pt, cur_cnt, cur_tickets = _aggregate_by_node(period_rows, nodes, basis)
    points: list[dict[str, Any]] = []
    for cid, total_pt in cur_pt.items():
        if total_pt <= 0 or cur_cnt[cid] <= 0:
            continue
        meta = _node_meta(cid, nodes)
        tix = sorted(cur_tickets.get(cid) or [total_pt])
        points.append(
            {
                "id": cid,
                "name_en": meta["name_en"],
                "name_ar": meta["name_ar"],
                "canonical": meta["canonical"],
                "canonical_en": meta["canonical_en"],
                "count": cur_cnt[cid],
                "median_ticket_pt": int(median(tix)),
                "total_pt": total_pt,
            }
        )
    points.sort(key=lambda p: (-p["total_pt"], p["id"]))
    med_count = round(float(median([p["count"] for p in points])), 1) if points else 0.0
    med_ticket = int(median([p["median_ticket_pt"] for p in points])) if points else 0
    return {"points": points, "median_count": med_count, "median_ticket_pt": med_ticket}


def pareto_concentration(profiles: Sequence[dict[str, Any]]) -> dict[str, Any]:
    positive = [p for p in profiles if p["total_pt"] > 0]
    total = sum(p["total_pt"] for p in positive)
    cum, curve, hhi = 0, [], 0.0
    for idx, p in enumerate(positive, 1):
        cum += p["total_pt"]
        share = (p["total_pt"] / total) * 100
        hhi += share * share
        curve.append(
            {
                "rank": idx,
                "id": p["id"],
                "name_en": p["name_en"],
                "name_ar": p["name_ar"],
                "total_pt": p["total_pt"],
                "share_pct": round(share, 1),
                "cumulative_pct": round((cum / total) * 100, 1),
            }
        )
    return {
        "curve": curve,
        "top3_share_pct": curve[min(2, len(curve) - 1)]["cumulative_pct"] if curve else 0.0,
        "top5_share_pct": curve[min(4, len(curve) - 1)]["cumulative_pct"] if curve else 0.0,
        "hhi": round(hhi, 1),
        "effective_categories": round(10000 / hhi, 1) if hhi > 0 else 0.0,
    }


def category_weekday_heatmap(
    period_rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    *,
    basis: str = "mine",
    top_k: int = 8,
) -> dict[str, Any]:
    cur_pt, _, _ = _aggregate_by_node(period_rows, nodes, basis)
    top_ids = [cid for cid, _ in sorted(cur_pt.items(), key=lambda p: (-p[1], p[0]))[:top_k]]
    grid: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for row in period_rows:
        wd = date.fromisoformat(row["date"]).weekday()
        for cid, pt in _row_category_slices(row, nodes, basis):
            if cid in top_ids:
                grid[cid][wd] += pt
    rows_out: list[dict[str, Any]] = []
    max_val = 0
    for cid in top_ids:
        meta = _node_meta(cid, nodes)
        cells: list[dict[str, Any]] = []
        for wd, day_key in WEEKDAYS_EGYPT:
            val = grid[cid][wd]
            max_val = max(max_val, val)
            cells.append({"col": day_key, "pt": val})
        rows_out.append(
            {"id": cid, "name_en": meta["name_en"], "name_ar": meta["name_ar"], "cells": cells}
        )
    return {"columns": [k for _, k in WEEKDAYS_EGYPT], "rows": rows_out, "max_pt": max_val}


def _collect_merchant_grid(
    period_rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    m_names: dict[str, str],
    top_cat_ids: set[str],
    basis: str,
) -> tuple[dict[str, int], dict[str, dict[str, int]]]:
    m_totals: dict[str, int] = defaultdict(int)
    grid: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in period_rows:
        raw_m = str(row.get("merchant") or "").strip()
        mk = str(row.get("merchant_key") or (policy.merchant_key(raw_m) if raw_m else "")).strip()
        if not mk:
            continue
        m_names.setdefault(mk, raw_m or mk)
        for cid, pt in _row_category_slices(row, nodes, basis):
            m_totals[mk] += pt
            if cid in top_cat_ids:
                grid[cid][mk] += pt
    return m_totals, grid


def _heatmap_rows(
    top_cat_ids: Sequence[str],
    top_m: Sequence[str],
    grid: dict[str, dict[str, int]],
    nodes: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    rows_out: list[dict[str, Any]] = []
    max_val = 0
    for cid in top_cat_ids:
        meta = _node_meta(cid, nodes)
        cells = [{"col": mk, "pt": grid[cid][mk]} for mk in top_m]
        max_val = max(max_val, *(grid[cid][mk] for mk in top_m), 0)
        rows_out.append(
            {"id": cid, "name_en": meta["name_en"], "name_ar": meta["name_ar"], "cells": cells}
        )
    return rows_out, max_val


def category_merchant_heatmap(
    period_rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    merchants: Sequence[dict[str, Any]] = (),
    *,
    basis: str = "mine",
    top_cats: int = 8,
    top_merchants: int = 8,
) -> dict[str, Any]:
    cur_pt, _, _ = _aggregate_by_node(period_rows, nodes, basis)
    top_cat_ids = [cid for cid, _ in sorted(cur_pt.items(), key=lambda p: (-p[1], p[0]))[:top_cats]]
    m_names = {m["RowKey"]: m.get("name") or m["RowKey"] for m in merchants if m.get("RowKey")}
    m_totals, grid = _collect_merchant_grid(period_rows, nodes, m_names, set(top_cat_ids), basis)
    top_m = [mk for mk, _ in sorted(m_totals.items(), key=lambda p: (-p[1], p[0]))[:top_merchants]]
    rows_out, max_val = _heatmap_rows(top_cat_ids, top_m, grid, nodes)
    return {
        "columns": [{"key": mk, "label": m_names.get(mk, mk)} for mk in top_m],
        "rows": rows_out,
        "max_pt": max_val,
    }


def _conf_bucket(conf: float) -> str:
    if conf < 0.5:
        return "0.0-0.5"
    if conf < 0.7:
        return "0.5-0.7"
    return "0.7-0.85" if conf < 0.85 else "0.85-1.0"


def _row_source_key(row: dict[str, Any]) -> str:
    if not (row.get("category_id") or row.get("category") or "").strip():
        return "uncategorized"
    src = row.get("category_source") or ""
    return src if src in ("rule", "ai", "owner") else "owner"


def _accumulate_telemetry_rows(
    cat_rows: Sequence[dict[str, Any]],
) -> tuple[dict[str, int], dict[str, int], int, int, int]:
    source_mix = {"rule": 0, "ai": 0, "owner": 0, "uncategorized": 0}
    hist = {"0.0-0.5": 0, "0.5-0.7": 0, "0.7-0.85": 0, "0.85-1.0": 0}
    ai_eval, ai_overridden, needs_review = 0, 0, 0
    for row in cat_rows:
        src = _row_source_key(row)
        source_mix[src] += 1
        needs_review += int(bool(row.get("category_needs_review")))
        orig_ai = row.get("category_ai_original_id") or ""
        if orig_ai:
            ai_eval += 1
            ai_overridden += int(
                bool(row.get("category_id") and row["category_id"] != orig_ai and src == "owner")
            )
        if src == "ai" or row.get("category_needs_review"):
            hist[_conf_bucket(float(row.get("category_confidence") or 0.0))] += 1
    return source_mix, hist, ai_eval, ai_overridden, needs_review


def _telemetry_meta_counts(
    nodes: dict[str, dict[str, Any]],
    rules: Sequence[dict[str, Any]],
    open_proposals: Sequence[dict[str, Any]],
) -> tuple[int, int, int]:
    open_props = sum(
        1
        for p in open_proposals
        if p.get("status") == "open" and p.get("type") in ("cat_split", "cat_rule_suggest")
    )
    active_rules = sum(1 for r in rules if r.get("enabled", True))
    pinned = sum(1 for n in nodes.values() if n.get("pinned"))
    return open_props, active_rules, pinned


def classification_telemetry(
    all_rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    rules: Sequence[dict[str, Any]] = (),
    open_proposals: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Model & rule coverage, source mix, AI override rate, confidence, and queue counts."""
    cat_rows = [
        r
        for r in all_rows
        if not r.get("deleted") and r.get("kind") in ("free", "fixed", "goal", "refund")
    ]
    total = len(cat_rows)
    source_mix, hist, ai_eval, ai_overridden, needs_review = _accumulate_telemetry_rows(cat_rows)
    categorized = total - source_mix["uncategorized"]
    open_props, active_rules, pinned = _telemetry_meta_counts(nodes, rules, open_proposals)
    return {
        "total_categorizable": total,
        "categorized_count": categorized,
        "coverage_pct": round((categorized / total) * 100, 1) if total > 0 else 100.0,
        "source_mix": source_mix,
        "rule_hit_rate_pct": round((source_mix["rule"] / total) * 100, 1) if total > 0 else 0.0,
        "ai_evaluated_count": ai_eval,
        "ai_overridden_count": ai_overridden,
        "ai_override_rate_pct": round((ai_overridden / ai_eval) * 100, 1) if ai_eval > 0 else 0.0,
        "confidence_histogram": [{"bucket": k, "count": v} for k, v in hist.items()],
        "needs_review_count": needs_review,
        "open_proposals_count": open_props,
        "active_rules_count": active_rules,
        "pinned_nodes_count": pinned,
    }


def _baseline_row_match(
    row: dict[str, Any],
    hist_months: set[str],
    analytics_kinds: tuple[str, ...],
    account: str,
) -> bool:
    return (
        (row.get("date") or "")[:7] in hist_months
        and row.get("kind") in analytics_kinds
        and (not account or row.get("account") == account)
    )


def _baseline_rows_and_scale(
    all_rows: Sequence[dict[str, Any]],
    prev_rows: Sequence[dict[str, Any]] | None,
    bounds: dict[str, Any],
    baseline: str,
    kinds: Sequence[str],
    account: str,
) -> tuple[Sequence[dict[str, Any]], float]:
    if baseline not in ("3m", "6m"):
        return prev_rows or (), 1.0
    n_m = 3 if baseline == "3m" else 6
    anchor = bounds.get("anchor_month") or date.today().strftime("%Y-%m")
    hist_months = set(planner.recent_months(anchor, n_m + 1)[:-1])
    analytics_kinds = (*kinds, "refund") if "free" in kinds else tuple(kinds)
    base_rows = [
        r for r in all_rows if _baseline_row_match(r, hist_months, analytics_kinds, account)
    ]
    seen_months = {(r.get("date") or "")[:7] for r in base_rows} or hist_months
    return base_rows, 1.0 / max(1, len(seen_months))


def build_category_analytics(
    *,
    period_rows: Sequence[dict[str, Any]],
    prev_rows: Sequence[dict[str, Any]] | None,
    all_rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    bounds: dict[str, Any],
    trend_months: Sequence[str],
    kinds: Sequence[str] = ("free",),
    account: str = "",
    basis: str = "mine",
    baseline: str = "prev",
    merchants: Sequence[dict[str, Any]] = (),
    rules: Sequence[dict[str, Any]] = (),
    open_proposals: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Assemble the complete 7-module Category Intelligence analytics payload."""
    profiles = category_profiles(
        period_rows, all_rows, nodes, bounds, kinds=kinds, account=account, basis=basis
    )
    base_rows, scale = _baseline_rows_and_scale(
        all_rows, prev_rows, bounds, baseline, kinds, account
    )
    return {
        "hierarchy": category_hierarchy(period_rows, prev_rows, nodes, basis=basis),
        "variance_bridge": variance_bridge(
            period_rows, base_rows, nodes, basis=basis, baseline_scale=scale
        ),
        "trends": category_trends(
            all_rows, nodes, trend_months, kinds=kinds, account=account, basis=basis
        ),
        "profiles": profiles,
        "quadrant": frequency_ticket_quadrant(period_rows, nodes, basis=basis),
        "pareto": pareto_concentration(profiles),
        "heatmaps": {
            "weekday": category_weekday_heatmap(period_rows, nodes, basis=basis),
            "merchant": category_merchant_heatmap(period_rows, nodes, merchants, basis=basis),
        },
        "telemetry": classification_telemetry(all_rows, nodes, rules, open_proposals),
    }
