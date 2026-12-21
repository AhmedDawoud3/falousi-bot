"""Deterministic memory rule matching node."""

from __future__ import annotations

from typing import Any

from falousi import trace
from falousi.memory.migrate import merge_missing_legacy
from falousi.memory.rules import MemoryMatch, evaluate_memory_rules
from falousi.memory.state import MemoryState


def _rules_for_eval(ctx: dict[str, Any], merchants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stored = list(ctx.get("memories") or [])
    if ctx.get("memories_merged"):
        return stored
    return [*stored, *merge_missing_legacy(stored, merchants)]


def _is_full_hit(match: MemoryMatch, row: dict[str, Any], signals: dict[str, Any]) -> bool:
    actions = match.actions
    has_note = bool(signals.get("owner_has_note") or actions.get("note"))
    has_existing_cat = bool(row.get("category_id") or row.get("category"))
    has_action_cat = bool(actions.get("category_id") or actions.get("category_name"))
    has_cat = (not signals.get("categorizable", True)) or has_existing_cat or has_action_cat
    return has_note and has_cat


def match_memories(state: MemoryState) -> dict[str, Any]:
    """Evaluate deterministic memory rules and flag whether they fully cover the entry."""
    ctx = state["ctx"]
    row = state["row"]
    signals = state.get("signals") or {}
    exec_log = [*state.get("execution", []), "match_memories"]
    force_ai = bool(ctx.get("force_ai"))
    with trace.graph_node(
        "match_memories", {"row_key": signals.get("row_key", ""), "force_ai": force_ai}
    ) as sp:
        if force_ai:
            trace.decision(
                "memory_rule_match",
                {"row_key": signals.get("row_key", ""), "force_ai": True},
                None,
                matched=False,
                force_ai=True,
            )
            sp.output = {"rule_match": None}
            return {"rule_match": None, "execution": exec_log}
        merchants = list(ctx.get("merchants") or [])
        rules = _rules_for_eval(ctx, merchants)
        match = evaluate_memory_rules(row, rules, merchants)
        rule_match: dict[str, Any] | None = None
        if match is not None:
            rule_match = {
                "rule_id": match.rule_id,
                "label": match.label,
                "specificity": match.specificity,
                "priority": match.priority,
                "reason": match.reason,
                "actions": dict(match.actions),
                "matched_conditions": list(match.matched_conditions),
                "full_hit": _is_full_hit(match, row, signals),
            }
        sp.fields["rules"] = len(rules)
        trace.decision(
            "memory_rule_match",
            {"row_key": signals.get("row_key", ""), "rules": len(rules)},
            rule_match,
            matched=rule_match is not None,
        )
        sp.output = rule_match
        return {"rule_match": rule_match, "execution": exec_log}
