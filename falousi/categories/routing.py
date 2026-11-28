"""Conditional edge routing for the categorization LangGraph workflow."""

from __future__ import annotations

from falousi.categories.state import CategorizeState


def route_after_rules(state: CategorizeState) -> str:
    rm = state.get("rule_match")
    if rm and rm.get("scope") == "exact":
        return "exact_rule"
    return "needs_ai"


def route_after_verify(state: CategorizeState) -> str:
    return state.get("verdict") or "propose"
