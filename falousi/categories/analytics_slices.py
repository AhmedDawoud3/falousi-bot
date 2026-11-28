"""Row-to-category slicing, receipt line attribution, and node aggregation helpers."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from falousi import planner
from falousi.categories import taxonomy
from falousi.domain import policy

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
