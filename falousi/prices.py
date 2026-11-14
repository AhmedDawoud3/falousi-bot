"""Price history lookups and learning for receipt lines (SPEC section 3)."""

import json
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher
from statistics import median

from falousi import policy

MAX_HISTORY = 30
LEARNABLE_SOURCES = frozenset({"printed", "owner"})


def price_row_key(item_key, merchant_key=""):
    """Table-safe composite key `<item_key>|<merchant_key>` (`_` when merchant is unknown)."""
    ik = policy.table_key(policy.normalize(str(item_key or "")))
    if not ik:
        return ""
    mk = policy.table_key(str(merchant_key or "")) or "_"
    return policy.table_key(f"{ik}|{mk}")[:100]


def _median_int(values):
    nums = [int(v) for v in values if v is not None]
    if not nums:
        return 0
    return int(Decimal(str(median(nums))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _row_keys(row):
    ik = row.get("item_key") or ""
    mk = row.get("merchant_key") or ""
    if not ik and "|" in str(row.get("RowKey") or ""):
        ik, mk = str(row["RowKey"]).rsplit("|", 1)
    return ik, "" if mk == "_" else mk


def _row_value(row):
    if int(row.get("count") or 0) >= 3 and row.get("median_pt"):
        return int(row["median_pt"])
    if row.get("unit_pt"):
        return int(row["unit_pt"])
    return int(row.get("median_pt") or 0)


def lookup(store, item_key, merchant_key="", display_name="", estimate=None):
    """Look up a unit price in order:
    1) same item at same merchant (unit_pt, or median_pt if count >= 3) -> merchant_history
    2) same item at any merchant (median of medians) -> any_merchant
    3) similar item (shared token or difflib >= 0.85), merchant first then any -> similar
    4) closed model estimate for Cairo -> estimate
    Returns (unit_pt | None, price_source).
    """
    ik = policy.table_key(policy.normalize(str(item_key or display_name or "")))
    mk = policy.table_key(str(merchant_key or ""))
    rows = store.rows("prices") if ik else []

    if ik and mk:
        for row in rows:
            rik, rmk = _row_keys(row)
            if rik == ik and rmk == mk:
                val = _row_value(row)
                if val > 0:
                    return val, "merchant_history"

    if ik:
        exact_any = [int(r.get("median_pt") or r.get("unit_pt") or 0) for r in rows if _row_keys(r)[0] == ik]
        exact_any = [v for v in exact_any if v > 0]
        if exact_any:
            return _median_int(exact_any), "any_merchant"

    if ik:
        tokens = set(ik.split())
        merchant_sim = []
        any_sim = []
        for row in rows:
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
            score = (overlap > 0, overlap, ratio)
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


def record(store, receipt, day, row_key=""):
    """Idempotently learn real (printed/owner) unit prices from a receipt into the prices table."""
    if not isinstance(receipt, dict):
        return 0
    v2 = policy.receipt_v2(receipt)
    merchant_name = (v2.get("merchant") or "").strip()[:80]
    mk = policy.merchant_key(merchant_name) if merchant_name else ""
    key_mk = mk or "_"
    learned = 0
    for line in v2.get("lines") or ():
        src = line.get("price_source") or "none"
        unit_pt = line.get("unit_pt")
        if src not in LEARNABLE_SOURCES or unit_pt is None or int(unit_pt) <= 0:
            continue
        display = (line.get("original") or line.get("name") or "").strip()[:80]
        ik = policy.table_key(policy.normalize(line.get("item_key") or display))
        if not ik:
            continue
        rk = price_row_key(ik, key_mk)
        if not rk:
            continue
        existing = store.get("prices", rk) or {}
        try:
            history = json.loads(existing.get("history") or "{}")
            if not isinstance(history, dict):
                history = {}
        except (TypeError, ValueError):
            history = {}
        sig = f"{row_key}:{line['id']}" if row_key else f"{day}:{key_mk}:{line['id']}:{int(unit_pt)}"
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
