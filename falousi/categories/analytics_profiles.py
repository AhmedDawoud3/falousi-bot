"""Statistical category profiles, quadrants, Pareto concentration, and heatmaps."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from statistics import median
from typing import Any

from falousi import planner
from falousi.categories.analytics_slices import (
    WEEKDAYS_EGYPT,
    _aggregate_by_node,
    _node_meta,
    _row_category_slices,
)
from falousi.categories.analytics_views import _month_cat_totals
from falousi.domain.merchant_identity import build_alias_index
from falousi.domain.money import delta_pct as _delta_pct
from falousi.planner.breakdowns import resolve_merchant_meta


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
    alias_index: dict[str, dict[str, Any]],
    m_meta: dict[str, dict[str, str]],
    top_cat_ids: set[str],
    basis: str,
) -> tuple[dict[str, int], dict[str, dict[str, int]]]:
    m_totals: dict[str, int] = defaultdict(int)
    grid: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in period_rows:
        raw_m = str(row.get("merchant") or "").strip()
        resolved = resolve_merchant_meta(row, raw_m, alias_index)
        if resolved is None:
            continue
        mk, display, name_en, name_ar = resolved
        m_meta.setdefault(mk, {"label": display, "name_en": name_en, "name_ar": name_ar})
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
    alias_index = build_alias_index(list(merchants))
    m_meta: dict[str, dict[str, str]] = {}
    m_totals, grid = _collect_merchant_grid(
        period_rows, nodes, alias_index, m_meta, set(top_cat_ids), basis
    )
    top_m = [mk for mk, _ in sorted(m_totals.items(), key=lambda p: (-p[1], p[0]))[:top_merchants]]
    rows_out, max_val = _heatmap_rows(top_cat_ids, top_m, grid, nodes)
    return {
        "columns": [
            {
                "key": mk,
                "label": m_meta[mk]["label"],
                "name_en": m_meta[mk]["name_en"],
                "name_ar": m_meta[mk]["name_ar"],
            }
            for mk in top_m
        ],
        "rows": rows_out,
        "max_pt": max_val,
    }
