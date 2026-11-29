"""Row-to-category slicing, receipt line attribution, and node aggregation helpers."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from falousi.categories import taxonomy
from falousi.domain import policy
from falousi.planner.slices import allocate_receipt_slices, clamp_scaled_item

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

_clamp_scaled_item = clamp_scaled_item


def _resolve_cat_ref(
    cid: str,
    label: str,
    nodes: dict[str, dict[str, Any]],
    empty: str | None = None,
) -> str | None:
    if cid and cid in nodes:
        return cid
    if label:
        node = taxonomy.resolve_node(nodes, label)
        if node:
            return node["id"]
        return f"legacy:{policy.category_key(label)}"
    return empty


def _line_cat_id(ln: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> str | None:
    cid = str(ln.get("category_id") or "").strip()
    label = str(ln.get("category") or "").strip()
    return _resolve_cat_ref(cid, label, nodes, None)


def _row_cat_id(row: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> str:
    cid = str(row.get("category_id") or "").strip()
    label = str(row.get("category") or "").strip()
    return _resolve_cat_ref(cid, label, nodes, UNCATEGORIZED_ID) or UNCATEGORIZED_ID


def _row_category_slices(
    row: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
    basis: str = "mine",
) -> list[tuple[str, int]]:
    """Split a transaction (and v2 receipt lines) into `[(cat_id, signed_pt)]`."""
    return allocate_receipt_slices(
        row,
        lambda ln: _line_cat_id(ln, nodes),
        _row_cat_id(row, nodes),
        basis=basis,
    )


row_category_slices = _row_category_slices


def row_touches_node(
    row: dict[str, Any],
    target_nid: str,
    nodes: dict[str, dict[str, Any]],
) -> bool:
    """True when any slice of `row` resolves to `target_nid` or one of its descendants."""
    if not target_nid:
        return False
    for cid, _ in _row_category_slices(row, nodes, basis="gross"):
        if cid == target_nid or taxonomy.is_descendant(nodes, cid, target_nid):
            return True
    return False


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


def row_ids_by_node(
    rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    basis: str = "mine",
) -> tuple[dict[str, int], dict[str, set[Any]], dict[str, list[int]]]:
    """Aggregate slice totals, deduplicated row ID sets, and positive ticket lists per node."""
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
    return own_pt, seen_rows, tickets


def _aggregate_by_node(
    rows: Sequence[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    basis: str = "mine",
) -> tuple[dict[str, int], dict[str, int], dict[str, list[int]]]:
    own_pt, seen_rows, tickets = row_ids_by_node(rows, nodes, basis)
    return own_pt, {k: len(v) for k, v in seen_rows.items()}, tickets
