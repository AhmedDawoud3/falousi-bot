"""Signal extraction node for the memory enrichment LangGraph workflow."""

from __future__ import annotations

from typing import Any

from falousi import trace
from falousi.domain.merchant_identity import build_alias_index, is_raw_bank_label
from falousi.domain.merchants import merchant_key, normalize
from falousi.memory.rules import day_type_of, time_bucket
from falousi.memory.state import CATEGORIZABLE_KINDS, MemoryState


def _s(row: dict[str, Any], key: str, default: str = "") -> str:
    return str(row.get(key) or default).strip()


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _append_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def _expand_alias_ids(candidates: list[str], merchants: list[dict[str, Any]]) -> None:
    index = build_alias_index(merchants)
    for item in list(candidates):
        hit = index.get(item) or index.get(merchant_key(item))
        if hit is not None:
            _append_unique(candidates, _s(hit, "RowKey"))


def _merchant_candidates(
    row: dict[str, Any],
    mkey: str,
    merchants: list[dict[str, Any]],
) -> list[str]:
    candidates: list[str] = []
    for item in (_s(row, "merchant_id"), _s(row, "merchant"), mkey):
        _append_unique(candidates, item)
    if merchants and candidates:
        _expand_alias_ids(candidates, merchants)
    return candidates


def _owner_has_note(note: str, norm_note: str, merchant: str, is_raw_bank: bool) -> bool:
    if not note or not norm_note or is_raw_bank:
        return False
    norm_merchant = normalize(merchant)
    return not norm_merchant or norm_note != norm_merchant


def _build_signals(row: dict[str, Any], merchants: list[dict[str, Any]]) -> dict[str, Any]:
    note = _s(row, "note")
    merchant = _s(row, "merchant")
    mkey = _s(row, "merchant_key") or merchant_key(merchant)
    norm_note = normalize(note)
    raw_bank = is_raw_bank_label(note)
    row_time = _s(row, "time")
    row_date = _s(row, "date")
    kind = _s(row, "kind", "free")
    return {
        "row_key": _s(row, "RowKey"),
        "note": note,
        "raw_note": _s(row, "raw_note"),
        "raw_text": _s(row, "raw_text"),
        "norm_note": norm_note,
        "is_raw_bank": raw_bank,
        "owner_has_note": _owner_has_note(note, norm_note, merchant, raw_bank),
        "merchant": merchant,
        "merchant_id": _s(row, "merchant_id"),
        "merchant_key": mkey,
        "merchant_candidates": _merchant_candidates(row, mkey, merchants),
        "amount_pt": _safe_int(row.get("amount_pt")),
        "time": row_time,
        "time_bucket": time_bucket(row_time),
        "date": row_date,
        "day_type": day_type_of(row_date),
        "account": _s(row, "account"),
        "kind": kind,
        "category_id": _s(row, "category_id"),
        "category": _s(row, "category"),
        "categorizable": kind in CATEGORIZABLE_KINDS,
    }


def gather_signals(state: MemoryState) -> dict[str, Any]:
    """Extract normalized note, merchant candidates, timing, and ownership signals."""
    row = state["row"]
    exec_log = [*state.get("execution", []), "gather_signals"]
    with trace.graph_node("gather_signals", {"row_key": _s(row, "RowKey")}) as sp:
        merchants = state.get("ctx", {}).get("merchants") or []
        signals = _build_signals(row, merchants)
        sp.output = signals
    return {
        "signals": signals,
        "execution": exec_log,
        "retries": 0,
        "violations": [],
        "error": "",
    }
