"""Data-science-grade category analytics: hierarchy, variance bridge, trends, robust stats, Pareto, heatmaps, telemetry."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

from falousi import planner, policy, taxonomy

UNCATEGORIZED_ID = "__uncategorized__"
OTHER_ID = "__other__"
WEEKDAYS_EGYPT = ((5, "sat"), (6, "sun"), (0, "mon"), (1, "tue"), (2, "wed"), (3, "thu"), (4, "fri"))


def _parse_receipt(row):
    raw = row.get("receipt")
    if not raw:
        return None
    try:
        rec = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None
    return rec if isinstance(rec, dict) else None


def _scale_pt(val, scale):
    if scale is None:
        return int(val)
    return int((Decimal(int(val)) * scale).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _row_category_slices(row, nodes, basis="mine"):
    """Split a transaction (and any categorized v2 receipt lines) into [(cat_id, signed_pt)] without double counting."""
    target = planner._row_value(row, basis)
    sign = -1 if target < 0 else 1
    abs_target = abs(target)
    gross = policy.display_amount(row)
    rec = _parse_receipt(row)
    lines = (rec.get("lines") or []) if rec else []
    cat_lines = []
    for ln in lines:
        lcat = (ln.get("category_id") or ln.get("category") or "").strip()
        lpt = planner._receipt_line_pt(ln)
        if lcat and lpt is not None and lpt > 0:
            node = taxonomy.resolve_node(nodes, lcat)
            cat_lines.append((node["id"] if node else lcat, lpt))
    if cat_lines:
        scale = Decimal(abs_target) / Decimal(gross) if basis == "mine" and gross > 0 and abs_target != gross else None
        vals = [(cid, _scale_pt(lpt, scale)) for cid, lpt in cat_lines]
        csum = sum(v for _, v in vals)
        if csum > abs_target >= 0 and csum > 0:
            used, adj = 0, []
            for idx, (cid, val) in enumerate(vals):
                sv = min(abs_target - used, int((Decimal(abs_target) * Decimal(val) / Decimal(csum)).quantize(Decimal(1), rounding=ROUND_HALF_UP))) if idx < len(vals) - 1 else max(0, abs_target - used)
                used += sv
                adj.append((cid, sv))
            vals = adj
        attributed = sum(v for _, v in vals if v > 0)
        out = [(cid, sign * v) for cid, v in vals if v > 0]
        if abs_target - attributed > 0:
            out.append((_row_cat_id(row, nodes), sign * (abs_target - attributed)))
        return out
    return [(_row_cat_id(row, nodes), target)]


def _row_cat_id(row, nodes):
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


def _node_meta(cid, nodes):
    if cid == UNCATEGORIZED_ID:
        return {"id": UNCATEGORIZED_ID, "parent_id": "", "name_en": "Uncategorized", "name_ar": "غير مصنف", "canonical": "غير مصنف", "canonical_en": "Uncategorized", "pinned": False, "limit_pt": None}
    if cid in nodes:
        return nodes[cid]
    label = cid.removeprefix("legacy:")
    return {"id": cid, "parent_id": "", "name_en": label, "name_ar": label, "canonical": label, "canonical_en": label, "pinned": False, "limit_pt": None}


def _aggregate_by_node(rows, nodes, basis="mine"):
    own_pt = defaultdict(int)
    seen_rows = defaultdict(set)
    tickets = defaultdict(list)
    for row in rows:
        rk = row.get("RowKey") or id(row)
        for cid, pt in _row_category_slices(row, nodes, basis):
            own_pt[cid] += pt
            seen_rows[cid].add(rk)
            if pt > 0:
                tickets[cid].append(pt)
    return own_pt, {k: len(v) for k, v in seen_rows.items()}, tickets


def _delta_pct(cur, prev):
    if prev <= 0:
        return None
    return round(((cur - prev) / prev) * 100, 1)


def category_hierarchy(period_rows, prev_rows, nodes, *, basis="mine"):
    """Build recursive category tree with totals, counts, share %, parent share %, and period delta %."""
    cur_pt, cur_cnt, _ = _aggregate_by_node(period_rows, nodes, basis)
    prev_pt, _, _ = _aggregate_by_node(prev_rows or (), nodes, basis)
    active_ids = set(cur_pt) | set(prev_pt)
    tree_nodes = {}
    children_map = defaultdict(list)
    for cid in active_ids:
        meta = _node_meta(cid, nodes)
        ancestors = meta.get("ancestors") or [cid]
        for aid in ancestors:
            if aid not in tree_nodes:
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

    def rollup(nid, parent_total):
        node = tree_nodes[nid]
        kids = [rollup(k, 0) for k in children_map.get(nid, [])]
        total = cur_pt.get(nid, 0) + sum(k["total_pt"] for k in kids)
        prev_total = prev_pt.get(nid, 0) + sum(k["prev_pt"] for k in kids)
        cnt = cur_cnt.get(nid, 0) + sum(k["count"] for k in kids)
        node["total_pt"] = total
        node["prev_pt"] = prev_total
        node["count"] = cnt
        node["delta_pt"] = total - prev_total
        node["delta_pct"] = _delta_pct(total, prev_total)
        kids.sort(key=lambda c: (-c["total_pt"], c["id"]))
        for k in kids:
            k["parent_share_pct"] = round((k["total_pt"] / total) * 100, 1) if total > 0 else 0.0
        node["children"] = kids
        return node

    roots = [rollup(nid, 0) for nid in children_map.get("", [])]
    grand_total = sum(r["total_pt"] for r in roots)

    def apply_shares(node, parent_total):
        node["share_pct"] = round((node["total_pt"] / grand_total) * 100, 1) if grand_total > 0 else 0.0
        node["parent_share_pct"] = round((node["total_pt"] / parent_total) * 100, 1) if parent_total > 0 else node["share_pct"]
        for c in node["children"]:
            apply_shares(c, node["total_pt"])

    for r in roots:
        apply_shares(r, grand_total)
    roots.sort(key=lambda r: (-r["total_pt"], r["id"]))
    return [r for r in roots if r["total_pt"] != 0 or r["prev_pt"] != 0]


def variance_bridge(period_rows, baseline_rows, nodes, *, basis="mine", baseline_scale=1.0, max_drivers=8):
    """Decompose net spend change (current - scaled baseline) by category with exact residual 'other'."""
    cur_pt, _, _ = _aggregate_by_node(period_rows, nodes, basis)
    base_pt, _, _ = _aggregate_by_node(baseline_rows or (), nodes, basis)
    scaled_base = {cid: round(pt * baseline_scale) for cid, pt in base_pt.items()}
    cur_total = sum(cur_pt.values())
    base_total = sum(scaled_base.values())
    net_delta = cur_total - base_total

    diffs = []
    for cid in set(cur_pt) | set(scaled_base):
        c_val = cur_pt.get(cid, 0)
        b_val = scaled_base.get(cid, 0)
        delta = c_val - b_val
        if delta == 0:
            continue
        meta = _node_meta(cid, nodes)
        diffs.append({
            "id": cid,
            "name_en": meta["name_en"],
            "name_ar": meta["name_ar"],
            "canonical": meta["canonical"],
            "canonical_en": meta["canonical_en"],
            "current_pt": c_val,
            "baseline_pt": b_val,
            "delta_pt": delta,
            "delta_pct": _delta_pct(c_val, b_val),
        })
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


def category_trends(all_rows, nodes, months, *, kinds=("free",), account="", basis="mine", top_k=6):
    """Monthly category totals and % shares across `months`, keeping Top-K plus 'Other'."""
    analytics_kinds = (*kinds, "refund") if "free" in kinds else kinds
    month_set = set(months)
    by_month = defaultdict(lambda: defaultdict(int))
    totals = defaultdict(int)
    for row in all_rows:
        m = (row.get("date") or "")[:7]
        if m not in month_set or row.get("kind") not in analytics_kinds:
            continue
        if account and row.get("account") != account:
            continue
        for cid, pt in _row_category_slices(row, nodes, basis):
            by_month[m][cid] += pt
            totals[cid] += pt

    ranked = [cid for cid, _ in sorted(totals.items(), key=lambda p: (-p[1], p[0]))]
    top_ids = ranked[:top_k]
    has_other = len(ranked) > top_k
    series_ids = [*top_ids, OTHER_ID] if has_other else top_ids

    points = []
    for m in months:
        m_vals = {cid: by_month[m].get(cid, 0) for cid in top_ids}
        if has_other:
            m_vals[OTHER_ID] = sum(pt for cid, pt in by_month[m].items() if cid not in top_ids)
        m_total = sum(m_vals.values())
        shares = {cid: round((pt / m_total) * 100, 1) if m_total > 0 else 0.0 for cid, pt in m_vals.items()}
        points.append({"month": m, "total_pt": m_total, "values": m_vals, "shares": shares})

    series = []
    for cid in series_ids:
        if cid == OTHER_ID:
            meta = {"name_en": "Other", "name_ar": "أخرى", "canonical": "أخرى", "canonical_en": "Other"}
        else:
            meta = _node_meta(cid, nodes)
        first_share = points[0]["shares"].get(cid, 0.0) if points else 0.0
        last_share = points[-1]["shares"].get(cid, 0.0) if points else 0.0
        series.append({
            "id": cid,
            "name_en": meta["name_en"],
            "name_ar": meta["name_ar"],
            "canonical": meta["canonical"],
            "canonical_en": meta["canonical_en"],
            "total_pt": sum(p["values"].get(cid, 0) for p in points),
            "share_drift_pct": round(last_share - first_share, 1),
        })
    return {"months": months, "series": series, "points": points}


def _percentile(sorted_vals, pct):
    if not sorted_vals:
        return 0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil(pct * len(sorted_vals)) - 1))
    return int(sorted_vals[idx])


def _robust_spread(values, med):
    if not values:
        return 0.0
    devs = sorted(abs(v - med) for v in values)
    mad = float(median(devs))
    if mad > 0:
        return 1.4826 * mad
    return max(abs(med) * 0.25, 100.0) if med > 0 else 100.0


def category_profiles(period_rows, history_rows, nodes, bounds, *, kinds=("free",), account="", basis="mine", trailing_months=6):
    """Statistical distribution + pace-adjusted trailing baseline + MAD anomaly flags per category."""
    cur_pt, cur_cnt, cur_tickets = _aggregate_by_node(period_rows, nodes, basis)
    grand = sum(cur_pt.values())
    anchor = bounds.get("anchor_month") or date.today().strftime("%Y-%m")
    hist_months = planner.recent_months(anchor, trailing_months + 1)[:-1]
    analytics_kinds = (*kinds, "refund") if "free" in kinds else kinds
    by_month_cat = defaultdict(lambda: defaultdict(int))
    for row in history_rows:
        m = (row.get("date") or "")[:7]
        if m not in hist_months or row.get("kind") not in analytics_kinds:
            continue
        if account and row.get("account") != account:
            continue
        for cid, pt in _row_category_slices(row, nodes, basis):
            by_month_cat[m][cid] += pt

    full_days = max(1, (bounds["full_end"] - bounds["start"]).days + 1) if bounds.get("full_end") and bounds.get("start") else 30
    elapsed_days = max(1, (bounds["end"] - bounds["start"]).days + 1) if bounds.get("end") and bounds.get("start") else full_days
    pace_factor = elapsed_days / full_days if bounds.get("range") == "month" else 1.0

    profiles = []
    for cid, total_pt in sorted(cur_pt.items(), key=lambda p: (-p[1], p[0])):
        tix = sorted(cur_tickets.get(cid) or [max(0, total_pt)])
        cnt = cur_cnt.get(cid, 0)
        med_ticket = int(median(tix))
        mean_ticket = total_pt // cnt if cnt else 0
        q1, q3 = _percentile(tix, 0.25), _percentile(tix, 0.75)
        hist_vals = [by_month_cat[m].get(cid, 0) for m in hist_months]
        nonzero_hist = [v for v in hist_vals if v > 0]
        base_med = int(median(nonzero_hist)) if nonzero_hist else 0
        expected_pt = round(base_med * pace_factor)
        scale = _robust_spread(nonzero_hist, base_med) * pace_factor if nonzero_hist else 0.0
        z_score = round((total_pt - expected_pt) / scale, 2) if (expected_pt > 0 and scale > 0) else 0.0
        anomaly = "high" if (expected_pt > 0 and z_score >= 1.75 and total_pt - expected_pt >= 2000) else ("low" if (expected_pt > 0 and z_score <= -1.75) else "normal")
        meta = _node_meta(cid, nodes)
        profiles.append({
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
            "mean_pt": mean_ticket,
            "median_pt": med_ticket,
            "p90_pt": _percentile(tix, 0.90),
            "max_pt": tix[-1] if tix else 0,
            "iqr_pt": max(0, q3 - q1),
            "baseline_median_pt": base_med,
            "expected_pt": expected_pt,
            "delta_vs_baseline_pt": total_pt - expected_pt,
            "delta_vs_baseline_pct": _delta_pct(total_pt, expected_pt),
            "robust_z": z_score,
            "anomaly": anomaly,
            "sparkline": [*hist_vals, total_pt],
        })
    return profiles


def frequency_ticket_quadrant(period_rows, nodes, *, basis="mine"):
    cur_pt, cur_cnt, cur_tickets = _aggregate_by_node(period_rows, nodes, basis)
    points = []
    for cid, total_pt in cur_pt.items():
        if total_pt <= 0 or cur_cnt[cid] <= 0:
            continue
        meta = _node_meta(cid, nodes)
        tix = sorted(cur_tickets.get(cid) or [total_pt])
        points.append({
            "id": cid,
            "name_en": meta["name_en"],
            "name_ar": meta["name_ar"],
            "canonical": meta["canonical"],
            "canonical_en": meta["canonical_en"],
            "count": cur_cnt[cid],
            "median_ticket_pt": int(median(tix)),
            "total_pt": total_pt,
        })
    points.sort(key=lambda p: (-p["total_pt"], p["id"]))
    med_count = round(float(median([p["count"] for p in points])), 1) if points else 0.0
    med_ticket = int(median([p["median_ticket_pt"] for p in points])) if points else 0
    return {"points": points, "median_count": med_count, "median_ticket_pt": med_ticket}


def pareto_concentration(profiles):
    positive = [p for p in profiles if p["total_pt"] > 0]
    total = sum(p["total_pt"] for p in positive)
    cum = 0
    curve = []
    hhi = 0.0
    for idx, p in enumerate(positive, 1):
        cum += p["total_pt"]
        share = (p["total_pt"] / total) * 100 if total > 0 else 0.0
        hhi += share * share
        curve.append({
            "rank": idx,
            "id": p["id"],
            "name_en": p["name_en"],
            "name_ar": p["name_ar"],
            "total_pt": p["total_pt"],
            "share_pct": round(share, 1),
            "cumulative_pct": round((cum / total) * 100, 1) if total > 0 else 0.0,
        })
    top3 = curve[min(2, len(curve) - 1)]["cumulative_pct"] if curve else 0.0
    top5 = curve[min(4, len(curve) - 1)]["cumulative_pct"] if curve else 0.0
    return {
        "curve": curve,
        "top3_share_pct": top3,
        "top5_share_pct": top5,
        "hhi": round(hhi, 1),
        "effective_categories": round(10000 / hhi, 1) if hhi > 0 else 0.0,
    }


def category_weekday_heatmap(period_rows, nodes, *, basis="mine", top_k=8):
    cur_pt, _, _ = _aggregate_by_node(period_rows, nodes, basis)
    top_ids = [cid for cid, _ in sorted(cur_pt.items(), key=lambda p: (-p[1], p[0]))[:top_k]]
    grid = defaultdict(lambda: defaultdict(int))
    for row in period_rows:
        wd = date.fromisoformat(row["date"]).weekday()
        for cid, pt in _row_category_slices(row, nodes, basis):
            if cid in top_ids:
                grid[cid][wd] += pt
    rows_out = []
    max_val = 0
    for cid in top_ids:
        meta = _node_meta(cid, nodes)
        cells = []
        for wd, day_key in WEEKDAYS_EGYPT:
            val = grid[cid][wd]
            max_val = max(max_val, val)
            cells.append({"col": day_key, "pt": val})
        rows_out.append({"id": cid, "name_en": meta["name_en"], "name_ar": meta["name_ar"], "cells": cells})
    return {"columns": [k for _, k in WEEKDAYS_EGYPT], "rows": rows_out, "max_pt": max_val}


def category_merchant_heatmap(period_rows, nodes, merchants=(), *, basis="mine", top_cats=8, top_merchants=8):
    cur_pt, _, _ = _aggregate_by_node(period_rows, nodes, basis)
    top_cat_ids = [cid for cid, _ in sorted(cur_pt.items(), key=lambda p: (-p[1], p[0]))[:top_cats]]
    m_names = {m["RowKey"]: m.get("name") or m["RowKey"] for m in merchants if m.get("RowKey")}
    m_totals = defaultdict(int)
    grid = defaultdict(lambda: defaultdict(int))
    for row in period_rows:
        raw_m = str(row.get("merchant") or "").strip()
        mk = str(row.get("merchant_key") or (policy.merchant_key(raw_m) if raw_m else "") or "").strip()
        if not mk:
            continue
        m_names.setdefault(mk, raw_m or mk)
        for cid, pt in _row_category_slices(row, nodes, basis):
            m_totals[mk] += pt
            if cid in top_cat_ids:
                grid[cid][mk] += pt
    top_m = [mk for mk, _ in sorted(m_totals.items(), key=lambda p: (-p[1], p[0]))[:top_merchants]]
    rows_out = []
    max_val = 0
    for cid in top_cat_ids:
        meta = _node_meta(cid, nodes)
        cells = []
        for mk in top_m:
            val = grid[cid][mk]
            max_val = max(max_val, val)
            cells.append({"col": mk, "pt": val})
        rows_out.append({"id": cid, "name_en": meta["name_en"], "name_ar": meta["name_ar"], "cells": cells})
    return {"columns": [{"key": mk, "label": m_names.get(mk, mk)} for mk in top_m], "rows": rows_out, "max_pt": max_val}


def classification_telemetry(all_rows, nodes, rules=(), open_proposals=()):
    """Model & rule coverage, source mix, AI override rate, confidence distribution, and queue counts."""
    cat_rows = [r for r in all_rows if not r.get("deleted") and r.get("kind") in ("free", "fixed", "goal", "refund")]
    total = len(cat_rows)
    source_mix = {"rule": 0, "ai": 0, "owner": 0, "uncategorized": 0}
    hist = {"0.0-0.5": 0, "0.5-0.7": 0, "0.7-0.85": 0, "0.85-1.0": 0}
    ai_eval, ai_overridden, needs_review = 0, 0, 0
    for row in cat_rows:
        has_cat = bool((row.get("category_id") or row.get("category") or "").strip())
        src = row.get("category_source") or ""
        if not has_cat:
            source_mix["uncategorized"] += 1
        elif src in ("rule", "ai", "owner"):
            source_mix[src] += 1
        else:
            source_mix["owner"] += 1
        if row.get("category_needs_review"):
            needs_review += 1
        orig_ai = row.get("category_ai_original_id") or ""
        if orig_ai:
            ai_eval += 1
            if row.get("category_id") and row["category_id"] != orig_ai and src == "owner":
                ai_overridden += 1
        conf = float(row.get("category_confidence") or 0.0)
        if src == "ai" or row.get("category_needs_review"):
            if conf < 0.5:
                hist["0.0-0.5"] += 1
            elif conf < 0.7:
                hist["0.5-0.7"] += 1
            elif conf < 0.85:
                hist["0.7-0.85"] += 1
            else:
                hist["0.85-1.0"] += 1
    categorized = total - source_mix["uncategorized"]
    active_rules = sum(1 for r in rules if r.get("enabled", True))
    open_cat_props = sum(1 for p in open_proposals if p.get("status") == "open" and p.get("type") in ("cat_split", "cat_rule_suggest"))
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
        "open_proposals_count": open_cat_props,
        "active_rules_count": active_rules,
        "pinned_nodes_count": sum(1 for n in nodes.values() if n.get("pinned")),
    }


def build_category_analytics(
    *,
    period_rows,
    prev_rows,
    all_rows,
    nodes,
    bounds,
    trend_months,
    kinds=("free",),
    account="",
    basis="mine",
    baseline="prev",
    merchants=(),
    rules=(),
    open_proposals=(),
):
    """Assemble the complete 7-module Category Intelligence analytics payload."""
    hierarchy = category_hierarchy(period_rows, prev_rows, nodes, basis=basis)
    profiles = category_profiles(period_rows, all_rows, nodes, bounds, kinds=kinds, account=account, basis=basis)
    if baseline in ("3m", "6m"):
        n_m = 3 if baseline == "3m" else 6
        anchor = bounds.get("anchor_month") or date.today().strftime("%Y-%m")
        hist_months = set(planner.recent_months(anchor, n_m + 1)[:-1])
        analytics_kinds = (*kinds, "refund") if "free" in kinds else kinds
        base_rows = [
            r for r in all_rows
            if (r.get("date") or "")[:7] in hist_months and r.get("kind") in analytics_kinds and (not account or r.get("account") == account)
        ]
        scale = 1.0 / max(1, len({(r.get("date") or "")[:7] for r in base_rows} or hist_months))
    else:
        base_rows = prev_rows
        scale = 1.0
    return {
        "hierarchy": hierarchy,
        "variance_bridge": variance_bridge(period_rows, base_rows, nodes, basis=basis, baseline_scale=scale),
        "trends": category_trends(all_rows, nodes, trend_months, kinds=kinds, account=account, basis=basis),
        "profiles": profiles,
        "quadrant": frequency_ticket_quadrant(period_rows, nodes, basis=basis),
        "pareto": pareto_concentration(profiles),
        "heatmaps": {
            "weekday": category_weekday_heatmap(period_rows, nodes, basis=basis),
            "merchant": category_merchant_heatmap(period_rows, nodes, merchants, basis=basis),
        },
        "telemetry": classification_telemetry(all_rows, nodes, rules, open_proposals),
    }
