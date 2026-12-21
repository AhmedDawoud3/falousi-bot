"""LLM taxonomy decision node and closed LLM wrapper."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from falousi import trace, usage
from falousi.categories import taxonomy
from falousi.categories.schemas import CategorizeDecision
from falousi.categories.state import CategorizeState
from falousi.domain import policy
from falousi.llm.prompts import render_prompt
from falousi.llm.structured import parse_structured

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


def decision_from_string(raw: str, ctx: dict[str, Any]) -> dict[str, Any]:
    path = policy.category_path(raw.strip())
    if not path:
        return {"action": "uncertain", "confidence": 0.0, "reason": "empty"}
    nodes = ctx["nodes"]
    existing = taxonomy.resolve_node(nodes, path)
    if existing:
        return {
            "action": "assign_existing",
            "target_category_id": existing["id"],
            "confidence": 0.85,
            "reason": "suggested",
        }
    parts = policy.category_parts(path)
    for depth in range(len(parts) - 1, 0, -1):
        parent_node = taxonomy.resolve_node(nodes, policy.CATEGORY_SEP.join(parts[:depth]))
        if parent_node:
            rest = policy.CATEGORY_SEP.join(parts[depth:])
            return {
                "action": "create_category",
                "new_category": {"parent_id": parent_node["id"], "name_en": rest, "name_ar": rest},
                "confidence": 0.85,
                "reason": "suggested",
            }
    return {
        "action": "create_category",
        "new_category": {"parent_id": "", "name_en": path, "name_ar": path},
        "confidence": 0.85,
        "reason": "suggested",
    }


def _invoke_decision_llm(
    core: Any, payload: dict[str, Any], ctx: dict[str, Any]
) -> dict[str, Any] | None:
    fn = getattr(core, "_categorize_decision", None) or core._categorize
    if not fn:
        return None
    try:
        raw = fn(payload)
    except TypeError:
        entry = payload["entry"]
        raw = fn(
            note=entry["note"],
            examples=ctx.get("examples", ()),
            merchant=entry["merchant"],
            kind=entry["kind"],
            amount=round(entry["amount_pt"] / 100, 2) if entry["amount_pt"] else None,
            items=tuple(entry["items"]),
        )
    if isinstance(raw, str):
        return decision_from_string(raw, ctx)
    if isinstance(raw, BaseModel):
        return raw.model_dump()
    return raw if isinstance(raw, dict) else None


def decide_action(state: CategorizeState) -> dict[str, Any]:
    ctx = state["ctx"]
    core, now = ctx["core"], ctx["now"]
    exec_log = [*state.get("execution", []), "decide_action"]
    violations = state.get("violations") or []
    retry = state.get("retries", 0)
    with trace.graph_node("decide_action", {"violations": violations, "retry": retry}) as sp:
        if usage.over_cap(core.store, now):
            decision = {
                "action": "uncertain",
                "confidence": 0.0,
                "reason": "AI monthly cap reached",
            }
            sp.fields["capped"] = True
            sp.output = decision
            return {"decision": decision, "execution": exec_log}
        payload: dict[str, Any] = {
            "entry": state["entry_features"],
            "allowed_root_id": state.get("allowed_root_id") or "",
            "evidence": state.get("evidence") or {},
            "violations": violations,
        }
        raw = _invoke_decision_llm(core, payload, ctx) or {
            "action": "uncertain",
            "confidence": 0.0,
            "reason": "no model output",
        }
        try:
            validated = CategorizeDecision.model_validate(raw).model_dump()
        except Exception:
            validated = {
                "action": "uncertain",
                "confidence": 0.0,
                "reason": "invalid decision schema",
            }
        sp.output = validated
        return {"decision": validated, "execution": exec_log}


def llm_decide_category(
    client: Any,
    deployment: str,
    payload: dict[str, Any],
    *,
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, Any] | None:
    """Closed Foundry LLM call returning a CategorizeDecision dict or None."""
    violations = payload.get("violations") or []
    prompt = render_prompt(PROMPTS_DIR, "decide", violations=violations)
    try:
        parsed = parse_structured(
            client,
            deployment,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            response_format=CategorizeDecision,
            fallback=None,
            timeout=25,
            on_usage=on_usage,
            subject="category decision",
        )
    except Exception:
        return None
    return parsed.model_dump() if parsed is not None else None
