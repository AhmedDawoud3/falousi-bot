"""Guardrail verification node for LLM memory suggestions."""

from __future__ import annotations

from typing import Any

from falousi import trace
from falousi.domain.merchants import normalize
from falousi.memory.rules import VALID_KINDS
from falousi.memory.state import AUTO_APPLY_CONFIDENCE, MAX_VERIFY_RETRIES, MemoryState

_PROPOSED_KEYS = ("note", "merchant_id", "category_id", "kind")


def _active_merchant_ids(merchants: list[dict[str, Any]]) -> set[str]:
    return {
        str(row.get("RowKey") or "").strip()
        for row in merchants
        if row.get("RowKey") and not str(row.get("merged_into") or "").strip()
    }


def _check_note(clean: dict[str, Any], signals: dict[str, Any], force_ai: bool) -> str | None:
    note = str(clean.get("note") or "").strip()
    protected = bool(signals.get("owner_has_note")) and not force_ai
    if protected and note and normalize(note) != signals.get("norm_note", ""):
        clean["note"] = ""
        return "cannot overwrite owner-written note"
    return None


def _check_allowed(clean: dict[str, Any], field: str, allowed: Any, label: str) -> str | None:
    value = str(clean.get(field) or "").strip()
    if not value or value in allowed:
        return None
    clean[field] = ""
    return f"{label}: {value}"


def _check_and_sanitize(
    suggestion: dict[str, Any],
    signals: dict[str, Any],
    merchants: list[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    force_ai: bool,
) -> tuple[list[str], dict[str, Any]]:
    clean = dict(suggestion)
    checks: list[str | None] = [
        _check_note(clean, signals, force_ai),
        _check_allowed(
            clean, "merchant_id", _active_merchant_ids(merchants), "unknown merchant_id"
        ),
        _check_allowed(clean, "kind", VALID_KINDS, "invalid kind"),
    ]
    if nodes:
        checks.append(_check_allowed(clean, "category_id", nodes, "unknown category_id"))
    return [msg for msg in checks if msg is not None], clean


def _has_proposed_fields(suggestion: dict[str, Any]) -> bool:
    return any(str(suggestion.get(key) or "").strip() for key in _PROPOSED_KEYS)


def _can_auto_apply(suggestion: dict[str, Any], signals: dict[str, Any], force_ai: bool) -> bool:
    if float(suggestion.get("confidence") or 0.0) < AUTO_APPLY_CONFIDENCE:
        return False
    note_eligible = (
        not signals.get("note")
        or bool(signals.get("is_raw_bank"))
        or (force_ai and not signals.get("owner_has_note"))
    )
    return note_eligible and _has_proposed_fields(suggestion)


def _decide_verdict(
    violations: list[str],
    retries: int,
    suggestion: dict[str, Any],
    sanitized: dict[str, Any],
    signals: dict[str, Any],
    force_ai: bool,
) -> tuple[str, int, dict[str, Any]]:
    if violations and retries < MAX_VERIFY_RETRIES:
        return "retry", retries + 1, suggestion
    if violations:
        return "suggest", retries, sanitized
    verdict = "auto_apply" if _can_auto_apply(suggestion, signals, force_ai) else "suggest"
    return verdict, retries, suggestion


def verify_suggestion(state: MemoryState) -> dict[str, Any]:
    """Validate LLM suggestion against owner-note protection, taxonomy, merchants, and kinds."""
    ctx = state["ctx"]
    signals = state.get("signals") or {}
    suggestion = dict(state.get("suggestion") or {})
    force_ai = bool(ctx.get("force_ai"))
    retries = int(state.get("retries") or 0)
    exec_log = [*state.get("execution", []), "verify_suggestion"]
    with trace.graph_node(
        "verify_suggestion",
        {"confidence": suggestion.get("confidence", 0.0), "retries": retries},
    ) as sp:
        violations, sanitized = _check_and_sanitize(
            suggestion,
            signals,
            list(ctx.get("merchants") or []),
            dict(ctx.get("nodes") or {}),
            force_ai,
        )
        verdict, next_retries, final_sugg = _decide_verdict(
            violations, retries, suggestion, sanitized, signals, force_ai
        )
        sp.output = {"verdict": verdict, "violations": violations}
    return {
        "suggestion": final_sugg,
        "violations": violations,
        "verdict": verdict,
        "retries": next_retries,
        "execution": exec_log,
    }
