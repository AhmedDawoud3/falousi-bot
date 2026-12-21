"""Idempotent pure conversion from legacy merchant rules to memory rule dicts."""

from __future__ import annotations

from hashlib import sha256
from typing import Any

from falousi.domain.merchants import merchant_amount_rules
from falousi.memory.rules import VALID_KINDS


def _legacy_id(seed: str) -> str:
    digest = sha256(seed.encode("utf-8")).hexdigest()[:8]
    return f"mem_leg_{digest}"


def _clean_kind(raw: Any) -> str:
    kind = str(raw or "").strip()
    return kind if kind in VALID_KINDS else ""


def _merchant_label(row: dict[str, Any], rk: str) -> str:
    for field in ("name", "name_en", "name_ar"):
        value = str(row.get(field) or "").strip()
        if value:
            return value
    return rk


def _fixed_rule(row: dict[str, Any], rk: str, name: str) -> dict[str, Any] | None:
    if str(row.get("rule_mode") or "").strip() != "fixed":
        return None
    cat = str(row.get("category") or "").strip()
    note = str(row.get("default_note") or "").strip()
    kind = _clean_kind(row.get("default_kind"))
    if not any((cat, note, kind)):
        return None
    return {
        "RowKey": _legacy_id(f"{rk}:fixed"),
        "origin": "migrated",
        "enabled": True,
        "priority": 0,
        "label": name,
        "merchant_id": rk,
        "set_category_name": cat,
        "set_note": note,
        "set_kind": kind,
    }


def _amount_rule(item: dict[str, Any], rk: str, name: str) -> dict[str, Any] | None:
    pt = int(item["pt"])
    cat = str(item.get("category") or "").strip()
    note = str(item.get("note") or "").strip()
    kind = _clean_kind(item.get("kind"))
    if not any((cat, note, kind)):
        return None
    return {
        "RowKey": _legacy_id(f"{rk}:amt:{pt}"),
        "origin": "migrated",
        "enabled": True,
        "priority": 0,
        "label": f"{name} · {pt / 100:g} EGP",
        "merchant_id": rk,
        "min_amount_pt": pt,
        "max_amount_pt": pt,
        "set_category_name": cat,
        "set_note": note,
        "set_kind": kind,
    }


def legacy_merchant_memories(merchants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Translate merchant `fixed` defaults and `amount_rules` into deterministic memory dicts."""
    out: list[dict[str, Any]] = []
    for row in merchants:
        if str(row.get("merged_into") or "").strip():
            continue
        rk = str(row.get("RowKey") or "").strip()
        if not rk:
            continue
        name = _merchant_label(row, rk)
        fixed = _fixed_rule(row, rk, name)
        if fixed is not None:
            out.append(fixed)
        for item in merchant_amount_rules(row):
            migrated = _amount_rule(item, rk, name)
            if migrated is not None:
                out.append(migrated)
    return out


def merge_missing_legacy(
    existing: list[dict[str, Any]],
    merchants: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return only migrated legacy rules whose deterministic RowKey is not yet in `existing`."""
    seen = {str(row.get("RowKey") or "").strip() for row in existing if row.get("RowKey")}
    missing: list[dict[str, Any]] = []
    for rule in legacy_merchant_memories(merchants):
        rk = str(rule["RowKey"])
        if rk not in seen:
            seen.add(rk)
            missing.append(rule)
    return missing
