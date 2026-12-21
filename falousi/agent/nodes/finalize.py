"""Finalization node recording run summary and trace attribution."""

from __future__ import annotations

from typing import Any

from falousi import trace, usage
from falousi.agent.state import AgentGraphState


def finalize(state: AgentGraphState) -> dict[str, Any]:
    """Persist the completed/stopped agent run metadata into `agentruns`."""
    ctx = state["ctx"]
    agent, now, run_id = ctx["agent"], ctx["now"], ctx["run_id"]
    trigger = ctx["trigger"]
    status = state.get("status") or "done"
    steps = int(state.get("steps") or 0)
    final = state.get("final") or ""
    exec_log = [*state.get("execution", []), "finalize"]
    with trace.graph_node("finalize", {"status": status, "steps": steps}) as sp:
        agent.store.merge(
            "agentruns",
            run_id,
            {
                "trigger": trigger,
                "status": status,
                "steps": steps,
                "usd": usage.month_usd(agent.store, now),
                "summary": final[:1000],
                "created_utc": now.isoformat(),
                "trace": trace.current_id(),
            },
        )
        sp.output = {"summary_len": len(final)}
    return {"execution": exec_log}
