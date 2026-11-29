"""Price history lookups and learning for receipt lines (SPEC section 3)."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher
from statistics import median
from typing import Any

from falousi.domain import merchants, receipts

MAX_HISTORY = 30
LEARNABLE_SOURCES = frozenset({"printed", "owner"})
VALID_UNITS = frozenset({"kg", "pcs", "each"})


def infer_unit(qty: Any = None, explicit: str = "") -> str:
    """Infer price unit: fractional qty -> 'kg', int qty -> 'pcs', missing qty -> 'each'."""
    if qty is not None and not float(qty).is_integer():
        return "kg"
    u = str(explicit or "").strip().lower()
    if u in VALID_UNITS:
        return u
    if qty is None:
        return "each"
    return "pcs"


def price_row_key(item_key: str, merchant_key: str = "", unit: str = "") -> str:
    """Table-safe key `<item_key>|<merchant_key>[|<unit>]` (`_` when merchant unknown)."""
    ik = merchants.table_key(merchants.normalize(str(item_key or "")))
    if not ik:
        return ""
    mk = merchants.table_key(str(merchant_key or "")) or "_"
    u = merchants.table_key(str(unit or "").strip().lower())
    raw = f"{ik}|{mk}|{u}" if u in VALID_UNITS else f"{ik}|{mk}"
    return merchants.table_key(raw)[:100]


def _median_int(values: Iterable[int | None]) -> int:
    nums = [int(v) for v in values if v is not None]
    if not nums:
        return 0
    return int(Decimal(str(median(nums))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _row_keys(row: dict[str, Any]) -> tuple[str, str]:
    ik = str(row.get("item_key") or "")
    mk = str(row.get("merchant_key") or "")
    raw_rk = str(row.get("RowKey") or "")
    if not ik and "|" in raw_rk:
        parts = raw_rk.split("|")
        ik = parts[0]
        if not mk and len(parts) >= 2:
            mk = parts[1]
    return ik, "" if mk == "_" else mk


def _row_unit(row: dict[str, Any]) -> str:
    u = str(row.get("unit") or "").strip().lower()
    if u in VALID_UNITS:
        return u
    parts = str(row.get("RowKey") or "").split("|")
    if len(parts) >= 3 and parts[2] in VALID_UNITS:
        return parts[2]
    return ""


def _unit_compatible(row: dict[str, Any], target_unit: str) -> bool:
    if not target_unit:
        return True
    ru = _row_unit(row)
    if ru == target_unit:
        return True
    return target_unit in ("each", "pcs") and ru == ""


def _prefer_exact_unit(rows: list[dict[str, Any]], target_unit: str) -> list[dict[str, Any]]:
    if not target_unit:
        return rows
    exact = [r for r in rows if _row_unit(r) == target_unit]
    return exact or rows


def _row_value(row: dict[str, Any]) -> int:
    if int(row.get("count") or 0) >= 3 and row.get("median_pt"):
        return int(row["median_pt"])
    if row.get("unit_pt"):
        return int(row["unit_pt"])
    return int(row.get("median_pt") or 0)


def lookup(
    store: Any,
    item_key: str,
    merchant_key: str = "",
    display_name: str = "",
    estimate: Callable[[str], int | None] | None = None,
    unit: str = "",
) -> tuple[int | None, str]:
    """Look up a unit price filtered by compatible unit across tiers."""
    ik = merchants.table_key(merchants.normalize(str(item_key or display_name or "")))
    mk = merchants.table_key(str(merchant_key or ""))
    req_unit = str(unit or "").strip().lower()
    if req_unit not in VALID_UNITS:
        req_unit = ""
    rows = store.rows("prices") if ik else []

    if ik and mk:
        matching = [
            r
            for r in rows
            if _row_keys(r) == (ik, mk) and _unit_compatible(r, req_unit) and _row_value(r) > 0
        ]
        if matching:
            return _row_value(_prefer_exact_unit(matching, req_unit)[0]), "merchant_history"

    if ik:
        exact_rows = [
            r
            for r in rows
            if _row_keys(r)[0] == ik
            and _unit_compatible(r, req_unit)
            and int(r.get("median_pt") or r.get("unit_pt") or 0) > 0
        ]
        if exact_rows:
            picked = _prefer_exact_unit(exact_rows, req_unit)
            vals = [int(r.get("median_pt") or r.get("unit_pt") or 0) for r in picked]
            return _median_int(vals), "any_merchant"

    if ik:
        tokens = set(ik.split())
        merchant_sim: list[tuple[tuple[bool, int, float, int], int]] = []
        any_sim: list[tuple[tuple[bool, int, float, int], int]] = []
        for row in rows:
            if not _unit_compatible(row, req_unit):
                continue
            rik, rmk = _row_keys(row)
            if not rik:
                continue
            overlap = len(tokens & set(rik.split()))
            ratio = SequenceMatcher(None, ik, rik).ratio()
            if not (overlap > 0 or ratio >= 0.85):
                continue
            val = _row_value(row)
            if val <= 0:
                continue
            exact_u = 1 if (req_unit and _row_unit(row) == req_unit) else 0
            score = (overlap > 0, overlap, ratio, exact_u)
            if mk and rmk == mk:
                merchant_sim.append((score, val))
            else:
                any_sim.append((score, int(row.get("median_pt") or val)))
        if merchant_sim:
            merchant_sim.sort(key=lambda item: item[0], reverse=True)
            return merchant_sim[0][1], "similar"
        if any_sim:
            best_score = max(item[0] for item in any_sim)
            best_vals = [val for score, val in any_sim if score == best_score]
            return _median_int(best_vals), "similar"

    if estimate and (display_name or item_key):
        est_pt = estimate(display_name or item_key)
        if est_pt and est_pt > 0:
            return int(est_pt), "estimate"
    return None, "none"


def record(store: Any, receipt: dict[str, Any], day: str, row_key: str = "") -> int:
    """Idempotently learn printed/owner unit prices from a receipt into the prices table."""
    if not isinstance(receipt, dict):
        return 0
    v2 = receipts.receipt_v2(receipt)
    merchant_name = (v2.get("merchant") or "").strip()[:80]
    mk = merchants.merchant_key(merchant_name) if merchant_name else ""
    key_mk = mk or "_"
    learned = 0
    for line in v2.get("lines") or ():
        src = line.get("price_source") or "none"
        unit_pt = line.get("unit_pt")
        if src not in LEARNABLE_SOURCES or unit_pt is None or int(unit_pt) <= 0:
            continue
        display = (line.get("original") or line.get("name") or "").strip()[:80]
        ik = merchants.table_key(merchants.normalize(line.get("item_key") or display))
        if not ik:
            continue
        line_unit = infer_unit(line.get("qty"), line.get("unit") or "")
        rk = price_row_key(ik, key_mk, line_unit)
        if not rk:
            continue
        existing = store.get("prices", rk) or {}
        try:
            history = json.loads(existing.get("history") or "{}")
            if not isinstance(history, dict):
                history = {}
        except (TypeError, ValueError):
            history = {}
        user_id = str(getattr(store, "user_id", "owner") or "owner")
        prefix = "" if user_id == "owner" else f"{user_id}:"
        sig = (
            f"{prefix}{row_key}:{line['id']}"
            if row_key
            else f"{prefix}{day}:{key_mk}:{line['id']}:{int(unit_pt)}"
        )
        history[sig] = int(unit_pt)
        if len(history) > MAX_HISTORY:
            trimmed_keys = list(history.keys())[-MAX_HISTORY:]
            history = {k: history[k] for k in trimmed_keys}
        med_pt = _median_int(history.values())
        store.merge(
            "prices",
            rk,
            {
                "item": display or existing.get("item") or ik,
                "item_key": ik,
                "unit": line_unit,
                "merchant": merchant_name or existing.get("merchant") or "",
                "merchant_key": key_mk,
                "unit_pt": int(unit_pt),
                "median_pt": med_pt,
                "count": len(history),
                "last_date": max(existing.get("last_date") or "", day),
                "source": src,
                "history": json.dumps(history, ensure_ascii=False),
            },
        )
        learned += 1
    return learned
