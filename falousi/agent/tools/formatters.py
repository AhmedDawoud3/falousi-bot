"""Display formatters for read-only agent tool outputs."""

from __future__ import annotations

import json
from typing import Any

from falousi.domain import policy
from falousi.domain.money import fmt


def _receipt_view(text: str) -> dict[str, Any]:
    receipt = json.loads(text)
    lines: list[dict[str, Any]] = []
    for index, line in enumerate(receipt.get("lines") or []):
        row: dict[str, Any] = {
            "index": index,
            "name": line.get("name", ""),
            "amount": fmt(line["pt"]) if line.get("pt") is not None else None,
        }
        if line.get("item"):
            row["item"] = line["item"]
        if line.get("qty") is not None:
            row["qty"] = line["qty"]
        if line.get("category"):
            row["category"] = line["category"]
        lines.append(row)
    view: dict[str, Any] = {
        "merchant": receipt.get("merchant", ""),
        "lines": lines,
        "vat": fmt(receipt.get("vat_pt", 0)),
        "service": fmt(receipt.get("service_pt", 0)),
        "total": fmt(receipt.get("total_pt", 0)),
    }
    for key in ("store_type", "date", "time", "payment"):
        if receipt.get(key):
            view[key] = receipt[key]
    if receipt.get("delivery_pt"):
        view["delivery"] = fmt(receipt["delivery_pt"])
    if receipt.get("discount_pt"):
        view["discount"] = fmt(receipt["discount_pt"])
    return view


def _shown(figures: dict[str, Any]) -> dict[str, Any]:
    """Convert piaster integers to display amounts for model inspection."""
    shown: dict[str, Any] = {}
    for key, value in figures.items():
        if key.endswith("_pt"):
            shown[key[:-3]] = fmt(value)
        elif key == "goals":
            shown[key] = [_shown(goal) for goal in value]
        else:
            shown[key] = value
    return shown


def _category_view(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "category": node["category"],
        "total": fmt(node["total_pt"]),
        "limit": fmt(node["limit_pt"]) if node["limit_pt"] else None,
    }


def _top_merchant_view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "name_en": row["name_en"],
        "name_ar": row["name_ar"],
        "total": fmt(row["total_pt"]),
        "count": row["count"],
    }


def _merchant_summary(row: dict[str, Any]) -> dict[str, Any]:
    fields = ("name", "name_en", "name_ar", "store_type", "category", "last_date")
    data: dict[str, Any] = {f: str(row.get(f) or "") for f in fields}
    return {
        "id": str(row.get("RowKey") or ""),
        **data,
        "aliases": policy.merchant_aliases(row),
        "rule_mode": str(row.get("rule_mode") or "auto"),
        "count": int(row.get("count") or 0),
    }


def format_entry(row: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """Serialize one transaction row for read-only agent tool output."""
    base = {
        "id": row["RowKey"],
        "date": row["date"],
        "amount": fmt(row["amount_pt"]),
        "my_share": fmt(policy.my_share(row)),
        "kind": row["kind"],
        "category": row.get("category", ""),
        "note": row.get("note", ""),
        "source": row.get("source", ""),
        "estimated": row.get("estimated", False),
        "people": {
            names.get(share["person"], share["person"]): fmt(share["pt"])
            for share in policy.shares_of(row)
        },
    }
    for key in ("merchant", "merchant_id"):
        if row.get(key):
            base[key] = row[key]
    return base | ({"receipt": _receipt_view(row["receipt"])} if row.get("receipt") else {})
