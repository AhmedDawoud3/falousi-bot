"""Tool dispatch and audited execution node for the Coach agent workflow."""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from falousi import trace
from falousi.agent.state import AgentGraphState


def _dispatch_tool(
    agent: Any,
    by_name: dict[str, Any],
    call: Any,
    run_id: str,
    now: Any,
    guard: Any,
) -> Any:
    from falousi.api import Invalid

    model = by_name.get(call.name)
    if model is None:
        return {"error": "That tool is not available here."}
    try:
        args = model.model_validate_json(call.arguments)
    except ValidationError:
        return {"error": "Invalid arguments."}
    try:
        return agent.tools.call(model, args, run_id, now, guard)
    except Invalid as error:
        return {"error": f"Invalid {error}."}


def _traced_call(
    agent: Any,
    by_name: dict[str, Any],
    call: Any,
    run_id: str,
    now: Any,
    guard: Any,
) -> Any:
    with trace.step(call.name, "tool", input=call.arguments) as step:
        step.output = _dispatch_tool(agent, by_name, call, run_id, now, guard)
        return step.output


def execute_tools(state: AgentGraphState) -> dict[str, Any]:
    """Run pending model tool calls sequentially with audit and trace spans."""
    ctx = state["ctx"]
    agent, run_id, now, guard = ctx["agent"], ctx["run_id"], ctx["now"], ctx.get("guard")
    by_name = state["by_name"]
    history = list(state["history"])
    steps = int(state.get("steps") or 0)
    calls = state.get("pending_calls") or []
    exec_log = [*state.get("execution", []), "execute_tools"]
    with trace.graph_node("execute_tools", {"count": len(calls)}) as sp:
        for call in calls:
            steps += 1
            result = _traced_call(agent, by_name, call, run_id, now, guard)
            history.append(
                {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(result, ensure_ascii=False),
                }
            )
        sp.output = {"steps": steps}
    return {"history": history, "pending_calls": [], "steps": steps, "execution": exec_log}
