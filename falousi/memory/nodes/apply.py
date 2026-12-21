"""Apply or persist non-destructive memory enrichment proposals."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from falousi import trace
from falousi.categories import taxonomy
from falousi.domain.merchant_identity import merchant_display_name
from falousi.domain.merchants import merchant_key
from falousi.memory.state import MemoryState
from falousi.storage.store import PARTITIONS

_SUGGESTION_KEYS = (
    "note",
    "merchant_id",
    "merchant_name_en",
    "merchant_name_ar",
    "category_id",
    "kind",
)
_META_FIELDS = frozenset({"raw_note", "merchant_key"})


def _has_suggestion_content(suggestion: dict[str, Any]) -> bool:
    return any(str(suggestion.get(k) or "").strip() for k in _SUGGESTION_KEYS) or bool(
        suggestion.get("suggested_rule")
    )


def _apply_note(
    changes: dict[str, Any], row: dict[str, Any], signals: dict[str, Any], new_note: str
) -> None:
    if not new_note or signals.get("owner_has_note"):
        return
    old_note = str(row.get("note") or "").strip()
    if old_note and new_note != old_note and not str(row.get("raw_note") or "").strip():
        changes["raw_note"] = old_note
    changes["note"] = new_note


def _apply_merchant(
    changes: dict[str, Any], actions: dict[str, Any], merchants: list[dict[str, Any]]
) -> None:
    mid = str(actions.get("merchant_id") or "").strip()
    mname = str(actions.get("merchant_name") or "").strip()
    if mid:
        changes["merchant_id"] = mid
        found = next((m for m in merchants if str(m.get("RowKey") or "") == mid), None)
        mname = mname or merchant_display_name(found)
    if mname:
        changes["merchant"] = mname
        changes["merchant_key"] = merchant_key(mname)


def _resolve_cat_node(
    cid: str, cname: str, nodes: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    if cid:
        return nodes.get(cid)
    return taxonomy.resolve_node(nodes, cname) if cname else None


def _apply_category(
    changes: dict[str, Any], actions: dict[str, Any], nodes: dict[str, dict[str, Any]]
) -> None:
    cid = str(actions.get("category_id") or "").strip()
    cname = str(actions.get("category_name") or "").strip()
    node = _resolve_cat_node(cid, cname, nodes)
    if node:
        changes["category_id"] = str(node["id"])
        cname = cname or str(node.get("canonical") or "")
    elif cid:
        changes["category_id"] = cid
    if cname:
        changes["category"] = cname


def _build_field_changes(
    actions: dict[str, Any], row: dict[str, Any], signals: dict[str, Any], ctx: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    changes: dict[str, Any] = {}
    _apply_note(changes, row, signals, str(actions.get("note") or "").strip())
    _apply_merchant(changes, actions, list(ctx.get("merchants") or []))
    _apply_category(changes, actions, dict(ctx.get("nodes") or {}))
    for field in ("kind", "person"):
        value = str(actions.get(field) or "").strip()
        if value:
            changes[field] = value
    return changes, sorted(k for k in changes if k not in _META_FIELDS)


def _applied_outcome(
    actions: dict[str, Any],
    row: dict[str, Any],
    signals: dict[str, Any],
    ctx: dict[str, Any],
    *,
    source: str,
    rule_id: str,
    reason: str,
    confidence: float,
    suggestion: dict[str, Any] | None,
) -> dict[str, Any]:
    changes, fields = _build_field_changes(actions, row, signals, ctx)
    short_reason = reason[:240]
    if fields:
        changes |= {
            "memory_rule_id": rule_id,
            "memory_source": source,
            "memory_reason": short_reason,
            "memory_fields": json.dumps(fields, ensure_ascii=False),
            "memory_confidence": confidence,
            "memory_suggestion": "",
        }
    return {
        "applied": bool(fields),
        "source": source if fields else "none",
        "rule_id": rule_id,
        "reason": short_reason,
        "fields": fields,
        "suggestion": suggestion,
        "changes": changes,
        "confidence": confidence,
    }


def _suggest_outcome(
    suggestion: dict[str, Any], rule_match: dict[str, Any] | None, violations: list[str]
) -> dict[str, Any]:
    confidence = float(suggestion.get("confidence") or 0.0)
    reason = str(suggestion.get("reasoning") or "; ".join(violations))[:240]
    return {
        "applied": False,
        "source": "ai_suggested",
        "rule_id": str((rule_match or {}).get("rule_id") or ""),
        "reason": reason,
        "fields": [],
        "suggestion": suggestion,
        "changes": {
            "memory_suggestion": json.dumps(suggestion, ensure_ascii=False),
            "memory_source": "ai_suggested",
            "memory_confidence": confidence,
            "memory_reason": reason,
        },
        "confidence": confidence,
    }


def _rule_outcome(rule_match: dict[str, Any], state: MemoryState) -> dict[str, Any]:
    return _applied_outcome(
        rule_match.get("actions") or {},
        state["row"],
        state.get("signals") or {},
        state["ctx"],
        source="rule",
        rule_id=str(rule_match.get("rule_id") or ""),
        reason=str(rule_match.get("reason") or ""),
        confidence=1.0,
        suggestion=None,
    )


def _ai_auto_outcome(
    state: MemoryState, rule_match: dict[str, Any] | None, suggestion: dict[str, Any]
) -> dict[str, Any]:
    merged = {**suggestion, **(rule_match.get("actions") or {} if rule_match else {})}
    return _applied_outcome(
        merged,
        state["row"],
        state.get("signals") or {},
        state["ctx"],
        source="ai_auto",
        rule_id=str((rule_match or {}).get("rule_id") or ""),
        reason=str(suggestion.get("reasoning") or ""),
        confidence=float(suggestion.get("confidence") or 0.0),
        suggestion=suggestion,
    )


def _empty_outcome(suggestion: dict[str, Any]) -> dict[str, Any]:
    return {
        "applied": False,
        "source": "none",
        "rule_id": "",
        "reason": str(suggestion.get("reasoning") or "")[:240],
        "fields": [],
        "suggestion": suggestion or None,
        "changes": {},
        "confidence": float(suggestion.get("confidence") or 0.0),
    }


def _select_outcome(state: MemoryState) -> dict[str, Any]:
    rule_match = state.get("rule_match")
    suggestion = state.get("suggestion") or {}
    if rule_match and rule_match.get("full_hit"):
        return _rule_outcome(rule_match, state)
    if state.get("verdict") == "auto_apply":
        return _ai_auto_outcome(state, rule_match, suggestion)
    if _has_suggestion_content(suggestion):
        return _suggest_outcome(suggestion, rule_match, state.get("violations") or [])
    if rule_match:
        return _rule_outcome(rule_match, state)
    return _empty_outcome(suggestion)


def _bump_rule_hits(store: Any, rule_id: str, now: datetime) -> None:
    if not rule_id or "memories" not in PARTITIONS:
        return
    tables = getattr(store, "tables", None)
    if tables is not None and "memories" not in tables:
        return
    existing = store.get("memories", rule_id)
    if existing:
        store.merge(
            "memories",
            rule_id,
            {"hits": int(existing.get("hits") or 0) + 1, "last_hit": now.isoformat()},
        )


def _persist(ctx: dict[str, Any], row: dict[str, Any], outcome: dict[str, Any]) -> None:
    if ctx.get("dry_run"):
        return
    store = ctx["core"].store
    row_key = str(row.get("RowKey") or "").strip()
    if outcome["changes"] and row_key:
        store.merge("transactions", row_key, outcome["changes"])
    if outcome["rule_id"] and outcome["applied"]:
        _bump_rule_hits(store, outcome["rule_id"], ctx["now"])


def apply_or_propose(state: MemoryState) -> dict[str, Any]:
    """Commit auto-applied rule/AI fields or store a non-destructive suggestion chip."""
    ctx, row = state["ctx"], state["row"]
    exec_log = [*state.get("execution", []), "apply_or_propose"]
    with trace.graph_node(
        "apply_or_propose",
        {"dry_run": bool(ctx.get("dry_run")), "verdict": state.get("verdict", "")},
    ) as sp:
        outcome = _select_outcome(state)
        _persist(ctx, row, outcome)
        result = outcome | {"execution": exec_log}
        if state.get("error"):
            result["error"] = state["error"]
        sp.output = {
            "applied": result["applied"],
            "source": result["source"],
            "fields": result["fields"],
        }
    return {"result": result, "execution": exec_log}
