"""Conditional edge routing for the memory enrichment LangGraph workflow."""

from __future__ import annotations

from falousi.memory.state import MemoryState


def route_after_match(state: MemoryState) -> str:
    rm = state.get("rule_match")
    if rm and rm.get("full_hit"):
        return "explicit_full_hit"
    return "needs_suggestion"


def route_after_verify(state: MemoryState) -> str:
    if state.get("verdict") == "retry":
        return "retry"
    return "done"
