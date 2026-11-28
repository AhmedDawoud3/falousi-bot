"""Category hierarchy rollups, variance bridges, and monthly trends."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from falousi.categories.analytics_slices import (
    OTHER_ID,
    _aggregate_by_node,
    _node_meta,
    _row_category_slices,
)
from falousi.domain.money import delta_pct as _delta_pct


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
