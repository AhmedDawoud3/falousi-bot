"""Pure receipt formatting, line math, reconciliation, and bill splitting rules."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from falousi.domain.merchants import normalize
from falousi.domain.money import to_pt

RECEIPT_DAYS_BACK = 60
ME = ""  # the owner, in a split's parts and payments


def receipt_date(printed: str | None, today: date) -> str:
    """The receipt's date within RECEIPT_DAYS_BACK days and not in the future; else today."""
    try:
        when = date.fromisoformat(printed or "")
    except ValueError:
        return today.isoformat()
    if today - timedelta(days=RECEIPT_DAYS_BACK) <= when <= today:
        return when.isoformat()
    return today.isoformat()


def receipt_note(result: Any) -> str:
    """Best Arabic summary note for a receipt: recognized items + store, or store type fallback."""
    note = (getattr(result, "receipt_note", None) or "").strip()
    merchant = (getattr(result, "receipt_merchant", None) or "").strip()
    store_type = (getattr(result, "receipt_store_type", None) or "").strip()
    lines = getattr(result, "receipt_lines", None) or []

    known_items: list[str] = []
    seen: set[str] = set()
    unknown_count = 0
    for line in lines:
        if getattr(line, "amount", 0) < 0:
            continue
        label = (getattr(line, "item", None) or "").strip()
        if label:
            key = normalize(label) or label
            if key not in seen:
                seen.add(key)
                known_items.append(label)
        else:
            unknown_count += 1

    if (
        note
        and (not merchant or normalize(note) != normalize(merchant))
        and (not known_items or any(normalize(item) in normalize(note) for item in known_items))
    ):
        return note[:80]

    place = merchant or note
    summary = ""
    if known_items:
        shown = " و".join(known_items[:2])
        summary = f"{shown} ومشتريات" if (len(known_items) > 2 or unknown_count > 0) else shown
    elif store_type:
        summary = store_type if store_type.startswith("مشتريات") else f"مشتريات {store_type}"

    if summary and place:
        if normalize(summary) in normalize(place):
            return place[:80]
        return f"{summary} - {place}"[:80]
    return (place or summary)[:80]


def receipt_fields(result: Any, merchant: str) -> dict[str, Any]:
    """What a read receipt keeps on its entry, in piasters, so split and chat can use details."""
    lines: list[dict[str, Any]] = []
    for line in result.receipt_lines:
        row: dict[str, Any] = {"name": line.name.strip()[:60], "pt": to_pt(line.amount)}
        item = (getattr(line, "item", None) or "").strip()
        if item:
            row["item"] = item[:60]
        qty = getattr(line, "quantity", None)
        if qty is not None:
            row["qty"] = qty
        lines.append(row)
    data: dict[str, Any] = {
        "merchant": merchant,
        "lines": lines,
        "vat_pt": to_pt(result.receipt_vat or 0),
        "service_pt": to_pt(result.receipt_service or 0),
        "total_pt": to_pt(result.receipt_amount),
    }
    store_type = (getattr(result, "receipt_store_type", None) or "").strip()
    if store_type:
        data["store_type"] = store_type[:40]
    printed_date = (getattr(result, "receipt_date", None) or "").strip()
    if printed_date:
        data["date"] = printed_date[:16]
    printed_time = (getattr(result, "receipt_time", None) or "").strip()
    if printed_time:
        data["time"] = printed_time[:16]
    payment = (getattr(result, "receipt_payment", None) or "").strip()
    if payment:
        data["payment"] = payment[:40]
    delivery = getattr(result, "receipt_delivery", None)
    if delivery:
        data["delivery_pt"] = to_pt(delivery)
    discount = getattr(result, "receipt_discount", None)
    if discount:
        data["discount_pt"] = to_pt(discount)
    return data


def line_pt(line: dict[str, Any]) -> int | None:
    """Compute a receipt line's total in piasters (round half up), or None when missing."""
    unit_pt = line.get("unit_pt")
    if unit_pt is None:
        return None
    qty = line.get("qty")
    factor = Decimal(1) if qty is None else Decimal(str(qty))
    return int((factor * Decimal(int(unit_pt))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def receipt_total(receipt: dict[str, Any] | None) -> int:
    """Sum known line totals plus VAT, service and delivery minus discount."""
    if not receipt:
        return 0
    lines_sum = 0
    for line in receipt.get("lines") or ():
        pt = line_pt(line) if line.get("unit_pt") is not None else line.get("pt")
        if pt is not None:
            lines_sum += int(pt)
    extras = (
        int(receipt.get("vat_pt") or 0)
        + int(receipt.get("service_pt") or 0)
        + int(receipt.get("delivery_pt") or 0)
        - int(receipt.get("discount_pt") or 0)
    )
    return max(0, lines_sum + extras)


def missing_prices(receipt: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Return receipt lines that do not yet have a computed price."""
    return [
        line
        for line in (receipt or {}).get("lines") or ()
        if (line_pt(line) if line.get("unit_pt") is not None else line.get("pt")) is None
    ]


def _v2_unit(qty_val: Any, raw_unit: str) -> str:
    if qty_val is not None and not float(qty_val).is_integer():
        return "kg"
    if raw_unit in ("kg", "pcs", "each"):
        return raw_unit
    return "each" if qty_val is None else "pcs"


def _v2_unit_pt(item: dict[str, Any], qty: float) -> int | None:
    if "unit_pt" in item:
        return None if item["unit_pt"] is None else int(item["unit_pt"])
    if item.get("pt") is not None:
        raw = Decimal(int(item["pt"])) / Decimal(str(qty or 1))
        return int(raw.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return None


def receipt_v2(old: dict[str, Any] | None) -> dict[str, Any]:
    """Upgrade a v1 or partial receipt dict to v2 without letting any caller inject total_pt."""
    data = dict(old or {})
    is_v2 = data.get("v") == 2
    lines: list[dict[str, Any]] = []
    for index, raw in enumerate(data.get("lines") or ()):
        item = dict(raw)
        qty_val = item.get("qty")
        unit = _v2_unit(qty_val, str(item.get("unit") or "").strip().lower())
        qty: float = (
            1
            if qty_val is None
            else (int(qty_val) if float(qty_val).is_integer() else float(qty_val))
        )
        unit_pt = _v2_unit_pt(item, qty)
        name = str(item.get("name") or item.get("item") or "").strip()[:80]
        raw_orig = item["original"] if "original" in item else item.get("item") or ""
        original = str(raw_orig).strip()[:120]
        item_key = str(item.get("item_key") or normalize(original or name)).strip()[:80]
        lines.append(
            {
                "id": str(item.get("id") or f"l{index + 1}")[:40],
                "name": name,
                "original": original,
                "item_key": item_key,
                "qty": qty,
                "unit": unit,
                "unit_pt": unit_pt,
                "pt": line_pt({"qty": qty, "unit_pt": unit_pt}),
                "category": str(item.get("category") or "")[:80],
                "category_source": str(item.get("category_source") or ""),
                "price_source": str(
                    item.get("price_source") or ("printed" if unit_pt is not None else "none")
                ),
            }
        )
    if "stated_total_pt" in data:
        stated = data["stated_total_pt"]
    elif not is_v2 and data.get("total_pt") is not None:
        stated = data.get("total_pt")
    else:
        stated = None
    upgraded: dict[str, Any] = {
        "v": 2,
        "merchant": str(data.get("merchant") or "")[:80],
        "store_type": str(data.get("store_type") or "")[:40],
        "time": str(data.get("time") or "")[:16],
        "payment": str(data.get("payment") or "")[:40],
        "source": str(data.get("source") or ""),
        "lines": lines,
        "vat_pt": int(data.get("vat_pt") or 0),
        "service_pt": int(data.get("service_pt") or 0),
        "delivery_pt": int(data.get("delivery_pt") or 0),
        "discount_pt": int(data.get("discount_pt") or 0),
        "stated_total_pt": None if stated is None else int(stated),
    }
    upgraded["total_pt"] = receipt_total(upgraded)
    return upgraded


def reconcile_spoken_lines(
    lines: list[dict[str, Any]], stated_total_pt: int | None
) -> tuple[list[dict[str, Any]], int | None, bool]:
    """Compute final line prices and receipt total in integer piasters."""
    real_sources = {"owner", "printed"}
    if stated_total_pt is None:
        if not lines or any(line.get("pt") is None for line in lines):
            return lines, None, False
        return lines, sum(int(line["pt"]) for line in lines), False

    stated = int(stated_total_pt)
    real_lines = [
        line
        for line in lines
        if line.get("price_source") in real_sources and line.get("pt") is not None
    ]
    guessed_lines = [line for line in lines if line.get("price_source") not in real_sources]
    real_sum = sum(int(line["pt"]) for line in real_lines)
    if real_sum > stated:
        for line in guessed_lines:
            line["unit_pt"] = None
            line["pt"] = None
            line["price_source"] = "none"
        return lines, stated, True

    remaining = max(0, stated - real_sum)
    scalable = [
        line for line in guessed_lines if line.get("pt") is not None and int(line["pt"]) > 0
    ]
    if scalable:
        weights = [int(line["pt"]) for line in scalable]
        total_w = sum(weights)
        used = 0
        for idx, line in enumerate(scalable):
            if idx < len(scalable) - 1:
                raw_share = Decimal(remaining) * Decimal(weights[idx]) / Decimal(total_w)
                scaled = min(
                    remaining - used, int(raw_share.quantize(Decimal(1), rounding=ROUND_HALF_UP))
                )
                used += scaled
            else:
                scaled = max(0, remaining - used)
            qty = line.get("qty") or 1
            line["pt"] = scaled
            raw_unit = Decimal(scaled) / Decimal(str(qty))
            line["unit_pt"] = int(raw_unit.quantize(Decimal(1), rounding=ROUND_HALF_UP))
        return lines, stated, False

    mismatch = bool(lines) and not guessed_lines and real_sum != stated
    return lines, stated, mismatch


def split_parts(
    total_pt: int,
    receipt: dict[str, Any] | None,
    method: str,
    shares: list[dict[str, Any]],
    include_extras: bool = True,
) -> dict[str, int]:
    """Each person's part of a bill in piasters, the owner's under ME; sum equals total."""
    if method == "equal":
        each = total_pt // (len(shares) + 1)
        others = {share["person"]: each for share in shares}
    elif method == "amounts":
        others = {share["person"]: share["amount_pt"] for share in shares}
    elif method == "items":
        others = _parts_by_items(total_pt, receipt, shares, include_extras)
    else:
        raise ValueError("method")
    if len(others) != len(shares) or ME in others or any(pt < 0 for pt in others.values()):
        raise ValueError("people")
    mine = total_pt - sum(others.values())
    if mine < 0:
        raise ValueError("more than the total")
    return others | {ME: mine}


def _parts_by_items(
    total_pt: int,
    receipt: dict[str, Any] | None,
    shares: list[dict[str, Any]],
    include_extras: bool,
) -> dict[str, int]:
    lines = (receipt or {}).get("lines") or []
    if not lines:
        raise ValueError("no lines")
    claimed = [index for share in shares for index in share.get("lines") or []]
    if len(set(claimed)) != len(claimed) or any(not 0 <= index < len(lines) for index in claimed):
        raise ValueError("lines")
    subtotals = {
        share["person"]: sum((lines[index].get("pt") or 0) for index in share.get("lines") or [])
        for share in shares
    }
    items_pt = sum((line.get("pt") or 0) for line in lines)
    extras = total_pt - items_pt if include_extras else 0
    if items_pt <= 0:
        raise ValueError("lines")
    return {
        person: subtotal + extras * subtotal // items_pt for person, subtotal in subtotals.items()
    }


def split_balances(parts: dict[str, int], paid: dict[str, int]) -> tuple[int, int, dict[str, int]]:
    """Return (left_owner_account_pt, owner_part_pt, {person: net_owed_pt})."""
    if sum(paid.values()) != sum(parts.values()) or any(pt < 0 for pt in paid.values()):
        raise ValueError("payments")
    people = (set(parts) | set(paid)) - {ME}
    owed = {person: parts.get(person, 0) - paid.get(person, 0) for person in sorted(people)}
    return paid.get(ME, 0), parts[ME], {person: pt for person, pt in owed.items() if pt}
