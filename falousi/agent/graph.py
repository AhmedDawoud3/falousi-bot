"""LangGraph compiler and runner for the Coach agent workflow."""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import datetime
from functools import cache
from typing import Any, cast
from uuid import uuid4

from falousi import dates, usage
from falousi.agent.nodes.context import render_run_instructions
from falousi.agent.nodes.finalize import finalize
from falousi.agent.nodes.model import call_model
from falousi.agent.nodes.tools_exec import execute_tools
from falousi.agent.routing import route_after_model
from falousi.agent.state import AgentGraphState
from falousi.agent.tools import READ_TOOLS, WRITE_TOOLS
from falousi.store import time_key


@cache
def _compile_agent_graph() -> Any:
    from langgraph.graph import END, START, StateGraph

    builder = StateGraph(cast(Any, AgentGraphState))
    builder.add_node("call_model", call_model)
    builder.add_node("execute_tools", execute_tools)
    builder.add_node("finalize", finalize)
    builder.add_edge(START, "call_model")
    builder.add_conditional_edges(
        "call_model",
        route_after_model,
        {"execute_tools": "execute_tools", "finalize": "finalize"},
    )
    builder.add_edge("execute_tools", "call_model")
    builder.add_edge("finalize", END)
    return builder.compile()


def _extract_topology(compiled: Any) -> dict[str, Any]:
    drawable = compiled.get_graph()
    nodes = [
        {
            "id": nid,
            "label": nid.replace("_", " ").title(),
            "type": "boundary" if nid in ("__start__", "__end__") else "node",
        }
        for nid in drawable.nodes
    ]
    edges = [
        {
            "source": edge.source,
            "target": edge.target,
            "conditional": bool(getattr(edge, "conditional", False)),
            "label": str(getattr(edge, "data", "") or ""),
        }
        for edge in drawable.edges
    ]
    return {"nodes": nodes, "edges": edges}


def run_agent_graph(
    agent: Any,
    trigger: str,
    job: str,
    now: datetime,
    *,
    read_only: bool = False,
    tools: Sequence[type[Any]] | None = None,
    history: Sequence[Any] | None = None,
    guide: str = "",
    run_id: str | None = None,
    max_steps: int | None = None,
    seconds: float | None = None,
    guard: Any = None,
    trace_step: Any = None,
) -> str:
    """Compile and execute one bounded LangGraph Coach agent session."""
    import openai

    if usage.over_cap(agent.store, now):
        agent._tell_cap_once(now)
        return ""
    selected = tools or (READ_TOOLS if read_only else READ_TOOLS + WRITE_TOOLS)
    by_name = {model.__name__: model for model in selected}
    schemas = [
        {"type": "function", **openai.pydantic_function_tool(model)["function"]}
        for model in selected
    ]
    eff_run_id = run_id or time_key(dates.epoch_ms(now), uuid4().hex[:8])
    instructions = render_run_instructions(agent.store, now, guide=guide)
    eff_max_steps = min(max_steps or agent.max_steps, agent.max_steps)
    compiled = _compile_agent_graph()
    initial: AgentGraphState = {
        "ctx": {
            "agent": agent,
            "trigger": trigger,
            "now": now,
            "run_id": eff_run_id,
            "guard": guard,
        },
        "instructions": instructions,
        "schemas": schemas,
        "by_name": by_name,
        "history": list(history) if history else [{"role": "user", "content": job}],
        "pending_calls": [],
        "steps": 0,
        "max_steps": eff_max_steps,
        "deadline": (time.monotonic() + seconds) if seconds else None,
        "status": "running",
        "final": "",
        "execution": [],
    }
    final_state = compiled.invoke(
        initial,
        config={"recursion_limit": max(50, eff_max_steps * 4 + 10)},
    )
    if trace_step is not None:
        trace_step.fields["graph"] = _extract_topology(compiled) | {
            "execution": final_state.get("execution", []),
        }
    return str(final_state.get("final") or "")
