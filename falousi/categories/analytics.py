"""Category analytics facade, classification telemetry, and analytics bundle builder."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from falousi import planner
from falousi.categories.analytics_profiles import (
    _anomaly_flag,
    _build_profile_entry,
    _collect_merchant_grid,
    _heatmap_rows,
    _pace_factor_for,
    _percentile,
    _robust_spread,
    category_merchant_heatmap,
    category_profiles,
    category_weekday_heatmap,
    frequency_ticket_quadrant,
    pareto_concentration,
)
from falousi.categories.analytics_slices import (
    OTHER_ID,
    UNCATEGORIZED_ID,
    WEEKDAYS_EGYPT,
    _aggregate_by_node,
    _allocate_line_slices,
    _clamp_scaled_item,
    _line_cat_pair,
    _node_meta,
    _receipt_cat_lines,
    _row_cat_id,
    _row_category_slices,
)
from falousi.categories.analytics_views import (
    _apply_tree_shares,
    _build_hierarchy_maps,
    _month_cat_totals,
    _rollup_tree_node,
    _trend_points,
    _trend_series,
    category_hierarchy,
    category_trends,
    variance_bridge,
)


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


__all__ = [
    "OTHER_ID",
    "UNCATEGORIZED_ID",
    "WEEKDAYS_EGYPT",
    "_accumulate_telemetry_rows",
    "_aggregate_by_node",
    "_allocate_line_slices",
    "_anomaly_flag",
    "_apply_tree_shares",
    "_baseline_row_match",
    "_baseline_rows_and_scale",
    "_build_hierarchy_maps",
    "_build_profile_entry",
    "_clamp_scaled_item",
    "_collect_merchant_grid",
    "_conf_bucket",
    "_heatmap_rows",
    "_line_cat_pair",
    "_month_cat_totals",
    "_node_meta",
    "_pace_factor_for",
    "_percentile",
    "_receipt_cat_lines",
    "_robust_spread",
    "_rollup_tree_node",
    "_row_cat_id",
    "_row_category_slices",
    "_row_source_key",
    "_telemetry_meta_counts",
    "_trend_points",
    "_trend_series",
    "build_category_analytics",
    "category_hierarchy",
    "category_merchant_heatmap",
    "category_profiles",
    "category_trends",
    "category_weekday_heatmap",
    "classification_telemetry",
    "frequency_ticket_quadrant",
    "pareto_concentration",
    "variance_bridge",
]
