"""Evidence retrieval node: similar past transactions and owner lessons."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from falousi import trace
from falousi.domain.merchants import merchant_key, normalize
from falousi.memory.rules import time_bucket
from falousi.memory.state import (
    AMOUNT_SIMILARITY_MIN_PT,
    AMOUNT_SIMILARITY_RATIO,
    SIMILAR_ENTRIES_LIMIT,
    MemoryState,
)


def _s(row: dict[str, Any], key: str) -> str:
    return str(row.get(key) or "").strip()


def _amount_close(target_pt: int, cand_pt: int) -> bool:
    if target_pt <= 0 or cand_pt <= 0:
        return False
    tol = max(AMOUNT_SIMILARITY_MIN_PT, int(target_pt * AMOUNT_SIMILARITY_RATIO))
    return abs(cand_pt - target_pt) <= tol


def _match_bonus(cond: bool, points: int) -> int:
    return points if cond else 0


def _identity_score(tx: dict[str, Any], signals: dict[str, Any], raw_norm: str) -> int:
    mid = signals.get("merchant_id") or ""
    mkey = signals.get("merchant_key") or ""
    tx_mkey = _s(tx, "merchant_key") or merchant_key(_s(tx, "merchant"))
    tx_raw = normalize(_s(tx, "raw_note"))
    return (
        _match_bonus(bool(mid and _s(tx, "merchant_id") == mid), 3)
        + _match_bonus(bool(mkey and tx_mkey == mkey), 2)
        + _match_bonus(bool(raw_norm and tx_raw == raw_norm), 2)
    )


def _context_score(tx: dict[str, Any], signals: dict[str, Any]) -> int:
    bucket = signals.get("time_bucket") or ""
    target_pt = int(signals.get("amount_pt") or 0)
    cand_pt = int(tx.get("amount_pt") or 0)
    return _match_bonus(_amount_close(target_pt, cand_pt), 1) + _match_bonus(
        bool(bucket and time_bucket(_s(tx, "time")) == bucket), 1
    )


def _score_candidate(tx: dict[str, Any], signals: dict[str, Any], raw_norm: str) -> int:
    return _identity_score(tx, signals, raw_norm) + _context_score(tx, signals)


def _summarize_tx(tx: dict[str, Any], score: int) -> dict[str, Any]:
    fields = (
        ("row_key", "RowKey"),
        ("date", "date"),
        ("note", "note"),
        ("raw_note", "raw_note"),
        ("merchant", "merchant"),
        ("merchant_id", "merchant_id"),
        ("category", "category"),
        ("category_id", "category_id"),
        ("kind", "kind"),
    )
    summary: dict[str, Any] = {out: str(tx.get(src) or "") for out, src in fields}
    summary["time_bucket"] = time_bucket(str(tx.get("time") or ""))
    summary["amount_pt"] = int(tx.get("amount_pt") or 0)
    summary["score"] = score
    return summary


def _find_similar(txs: Sequence[dict[str, Any]], signals: dict[str, Any]) -> list[dict[str, Any]]:
    row_key = signals.get("row_key") or ""
    raw_norm = normalize(signals.get("raw_note") or signals.get("note") or "")
    scored: list[tuple[int, str, dict[str, Any]]] = []
    for tx in txs:
        rk = str(tx.get("RowKey") or "")
        if tx.get("deleted") or rk == row_key:
            continue
        score = _score_candidate(tx, signals, raw_norm)
        if score > 0:
            scored.append((score, rk, tx))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [_summarize_tx(tx, score) for score, _, tx in scored[:SIMILAR_ENTRIES_LIMIT]]


def retrieve_similar(state: MemoryState) -> dict[str, Any]:
    """Fetch top similar non-deleted past entries and matching owner lessons."""
    ctx = state["ctx"]
    signals = state.get("signals") or {}
    exec_log = [*state.get("execution", []), "retrieve_similar"]
    with trace.graph_node("retrieve_similar", {"row_key": signals.get("row_key", "")}) as sp:
        similar = _find_similar(ctx.get("transactions") or (), signals)
        examples = list(ctx.get("examples") or ())
        evidence = {"similar_entries": similar, "examples": examples}
        sp.output = {"similar": len(similar), "examples": len(examples)}
    return {"evidence": evidence, "execution": exec_log}
