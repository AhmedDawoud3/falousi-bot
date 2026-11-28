"""LLM reasoning step node for the Coach agent LangGraph workflow."""

from __future__ import annotations

import logging
import time
from typing import Any

from falousi import trace, usage
from falousi.agent.state import MODEL_TIMEOUT_SECONDS, AgentGraphState

log = logging.getLogger(__name__)


def _reasoning_unsupported(error: Any) -> bool:
    param = str(getattr(error, "param", "") or "")
    code = str(getattr(error, "code", "") or "")
    return param.startswith("reasoning") or (
        code == "unsupported_parameter" and "reasoning" in str(error).lower()
    )


def _reasoning_options(agent: Any) -> dict[str, Any]:
    effort = str(getattr(agent, "reasoning_effort", "") or "").strip()
    if not effort or effort.lower() == "off":
        return {}
    return {"reasoning": {"effort": effort}, "include": ["reasoning.encrypted_content"]}


def _create_response(
    agent: Any,
    openai: Any,
    instructions: str,
    history: list[Any],
    schemas: list[dict[str, Any]],
    timeout: float,
) -> Any:
    kwargs: dict[str, Any] = {
        "model": agent.deployment,
        "instructions": instructions,
        "input": history,
        "tools": schemas,
        "store": False,
        "timeout": timeout,
    }
    reasoning = _reasoning_options(agent)
    try:
        return agent.client.responses.create(**kwargs, **reasoning)
    except openai.BadRequestError as error:
        if not reasoning or not _reasoning_unsupported(error):
            raise
        agent.reasoning_effort = "off"
        return agent.client.responses.create(**kwargs)


def _record_node(name: str, input_data: Any, output_data: Any) -> None:
    with trace.step(name, "graph_node", input=input_data) as sp:
        sp.output = output_data


def _precheck_stop_reason(state: AgentGraphState) -> str | None:
    ctx = state["ctx"]
    agent, now = ctx["agent"], ctx["now"]
    if usage.over_cap(agent.store, now):
        agent._tell_cap_once(now)
        return "capped"
    if (state.get("steps") or 0) >= (state.get("max_steps") or 0):
        return "step_limit"
    deadline = state.get("deadline")
    if deadline and (deadline - time.monotonic()) < 10:
        return "time_limit"
    return None


def call_model(state: AgentGraphState) -> dict[str, Any]:
    """Execute one OpenAI Responses API turn with cap/step/deadline guards."""
    import openai

    ctx = state["ctx"]
    agent, now = ctx["agent"], ctx["now"]
    exec_log = [*state.get("execution", []), "call_model"]
    if stop_status := _precheck_stop_reason(state):
        _record_node("call_model", {"step": state.get("steps", 0)}, {"status": stop_status})
        return {"status": stop_status, "pending_calls": [], "execution": exec_log}

    deadline = state.get("deadline")
    left = (deadline - time.monotonic()) if deadline else MODEL_TIMEOUT_SECONDS
    try:
        response = _create_response(
            agent,
            openai,
            state["instructions"],
            state["history"],
            state["schemas"],
            min(MODEL_TIMEOUT_SECONDS, left),
        )
    except openai.OpenAIError as error:
        log.error("agent run failed: %s", type(error).__name__)
        _record_node("call_model", {"step": state.get("steps", 0)}, {"status": "failed"})
        return {"status": "failed", "pending_calls": [], "execution": exec_log}

    usage.record(agent.store, now, agent.deployment, response.usage)
    calls = [item for item in response.output if item.type == "function_call"]
    if not calls:
        final_text = (response.output_text or "").strip()
        _record_node("call_model", {"step": state.get("steps", 0)}, {"status": "done"})
        return {"status": "done", "final": final_text, "pending_calls": [], "execution": exec_log}

    _record_node("call_model", {"step": state.get("steps", 0)}, {"tool_calls": len(calls)})
    return {
        "history": [*state["history"], *response.output],
        "pending_calls": calls,
        "status": "running",
        "execution": exec_log,
    }
