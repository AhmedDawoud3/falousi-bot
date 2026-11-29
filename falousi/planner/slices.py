"""Pure receipt-slice category attribution, proportional extras, and remainder math."""

from __future__ import annotations

import json
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from falousi.domain.policy import (
    display_amount,
    in_category,
    line_pt,
    my_share,
    receipt_total,
)


def parse_receipt_json(row: dict[str, Any]) -> dict[str, Any] | None:
    """Decode `row['receipt']` into a dict, or None when empty or malformed."""
    raw = row.get("receipt")
    if not raw:
        return None
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def receipt_line_pt(line: dict[str, Any]) -> int | None:
    """Return line total in piasters from `pt` or `qty * unit_pt`, else None."""
    if line.get("pt") is not None:
        return int(line["pt"])
    if line.get("unit_pt") is not None:
        return line_pt(line)
    return None


def row_value(row: dict[str, Any], basis: str = "mine") -> int:
    """Signed spending value for a row (`mine` share or `gross`, negated for refunds)."""
    val = display_amount(row) if basis == "gross" else my_share(row)
    return -val if row.get("kind") == "refund" else val


def scale_pt(val: int, scale: Decimal | None) -> int:
    """Scale an integer piaster amount using Decimal ROUND_HALF_UP."""
    if scale is None:
        return int(val)
    return int((Decimal(int(val)) * scale).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def clamp_scaled_item(abs_target: int, val: int, csum: int, used: int, is_last: bool) -> int:
    """Allocate a proportional share with exact remainder clamping on the final item."""
    if is_last:
        return max(0, abs_target - used)
    part = int(
        (Decimal(abs_target) * Decimal(val) / Decimal(csum)).quantize(
            Decimal(1), rounding=ROUND_HALF_UP
        )
    )
    return min(abs_target - used, part)


def _proportional_allocate(items: list[tuple[Any, int]], target_pt: int) -> list[tuple[Any, int]]:
    csum = sum(w for _, w in items)
    if csum <= 0 or target_pt <= 0:
        return []
    used = 0
    last_idx = len(items) - 1
    out: list[tuple[Any, int]] = []
    for idx, (ref, weight) in enumerate(items):
        sv = clamp_scaled_item(target_pt, weight, csum, used, idx == last_idx)
        used += sv
        if sv > 0:
            out.append((ref, sv))
    return out


def _priced_receipt_lines(
    rec: dict[str, Any] | None,
    resolve_line: Callable[[dict[str, Any]], Any],
    fallback_ref: Any,
) -> list[tuple[Any, int]]:
    lines = (rec.get("lines") or ()) if rec else ()
    priced: list[tuple[Any, int, bool]] = []
    for ln in lines:
        lpt = receipt_line_pt(ln)
        if lpt is None or lpt <= 0:
            continue
        ref = resolve_line(ln)
        priced.append((ref if ref is not None else fallback_ref, int(lpt), ref is not None))
    if not any(has_cat for _, _, has_cat in priced):
        return []
    return [(ref, lpt) for ref, lpt, _ in priced]


def _itemized_slice_target(
    row: dict[str, Any], rec: dict[str, Any] | None, abs_target: int, basis: str
) -> int:
    gross = display_amount(row)
    rec_gross = receipt_total(rec)
    if gross > 0 and rec_gross >= gross:
        return abs_target
    itemized_gross = min(gross, rec_gross) if gross > 0 else rec_gross
    is_scaled = basis == "mine" and gross > 0 and abs_target != gross
    scale = Decimal(abs_target) / Decimal(gross) if is_scaled else None
    return min(abs_target, scale_pt(itemized_gross, scale))


def allocate_receipt_slices(
    row: dict[str, Any],
    resolve_line: Callable[[dict[str, Any]], Any],
    fallback_ref: Any,
    basis: str = "mine",
) -> list[tuple[Any, int]]:
    """Attribute `row` across categorized receipt lines plus fallback remainder."""
    target = row_value(row, basis)
    rec = parse_receipt_json(row)
    priced = _priced_receipt_lines(rec, resolve_line, fallback_ref)
    if not priced:
        return [(fallback_ref, target)]
    sign = -1 if target < 0 else 1
    abs_target = abs(target)
    itemized_target = _itemized_slice_target(row, rec, abs_target, basis)
    allocated = _proportional_allocate(priced, itemized_target)
    out = [(ref, sign * val) for ref, val in allocated]
    remainder = abs_target - sum(val for _, val in allocated)
    if remainder > 0:
        out.append((fallback_ref, sign * remainder))
    return out


def row_label_slices(row: dict[str, Any], basis: str = "mine") -> list[tuple[str, int]]:
    """Return `[(category_label, signed_pt)]` from receipt line labels and `row['category']`."""
    fallback = (row.get("category") or "").strip()

    def _line_label(ln: dict[str, Any]) -> str | None:
        cat = (ln.get("category") or "").strip()
        return cat or None

    return allocate_receipt_slices(row, _line_label, fallback, basis=basis)


def row_in_category(row: dict[str, Any], cat_key: str) -> bool:
    """True when `row` has at least one slice matching `cat_key`."""
    if not cat_key:
        return True
    slices = row_label_slices(row, basis="gross")
    return any(in_category(label, cat_key) for label, _ in slices)


def row_category_pt(row: dict[str, Any], cat_key: str, basis: str = "mine") -> int:
    """Signed piaster total of `row` attributable to `cat_key` (or its subtree)."""
    if not cat_key:
        return row_value(row, basis)
    return sum(
        pt for label, pt in row_label_slices(row, basis=basis) if in_category(label, cat_key)
    )
