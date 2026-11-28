"""Conditional edge routing for the Coach agent LangGraph workflow."""

from __future__ import annotations

from falousi.agent.state import AgentGraphState


def route_after_model(state: AgentGraphState) -> str:
    if state.get("status") != "running":
        return "finalize"
    if state.get("pending_calls"):
        return "execute_tools"
    return "finalize"
