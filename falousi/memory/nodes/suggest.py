"""LLM memory suggestion node and structured Foundry wrapper."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from falousi import trace, usage
from falousi.llm.prompts import render_prompt
from falousi.llm.structured import parse_structured
from falousi.memory.rules import VALID_KINDS
from falousi.memory.schemas import MemorySuggestionOutput
from falousi.memory.state import MemoryState

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


def _empty_suggestion(reasoning: str) -> dict[str, Any]:
    return MemorySuggestionOutput(reasoning=reasoning).model_dump()


def _merchant_option(row: dict[str, Any]) -> dict[str, str] | None:
    rk = str(row.get("RowKey") or "").strip()
    if not rk or str(row.get("merged_into") or "").strip():
        return None
    fallback = str(row.get("name") or "")
    return {
        "id": rk,
        "name_en": str(row.get("name_en") or fallback),
        "name_ar": str(row.get("name_ar") or fallback),
    }


def _known_merchants(merchants: list[dict[str, Any]]) -> list[dict[str, str]]:
    items = [opt for row in merchants if (opt := _merchant_option(row)) is not None]
    return items[:50]


def _category_options(nodes: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    ordered = sorted(nodes.values(), key=lambda n: str(n.get("canonical") or ""))
    return [
        {
            "id": str(n["id"]),
            "canonical": str(n.get("canonical") or ""),
            "canonical_en": str(n.get("canonical_en") or ""),
        }
        for n in ordered[:80]
    ]


def _build_payload(state: MemoryState) -> dict[str, Any]:
    ctx = state["ctx"]
    evidence = state.get("evidence") or {}
    return {
        "entry": state.get("signals") or {},
        "rule_match": state.get("rule_match"),
        "similar_entries": evidence.get("similar_entries") or [],
        "examples": evidence.get("examples") or [],
        "known_merchants": _known_merchants(list(ctx.get("merchants") or [])),
        "categories": _category_options(dict(ctx.get("nodes") or {})),
        "valid_kinds": list(VALID_KINDS),
        "violations": state.get("violations") or [],
    }


def _call_suggester(
    fn: Callable[[dict[str, Any]], Any],
    payload: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    try:
        raw = fn(payload)
    except Exception as exc:
        return _empty_suggestion(f"suggester error: {type(exc).__name__}"), type(exc).__name__
    if raw is None:
        return _empty_suggestion("no suggestion returned"), ""
    data = raw.model_dump() if isinstance(raw, BaseModel) else raw
    try:
        return MemorySuggestionOutput.model_validate(data).model_dump(), ""
    except Exception as exc:
        return _empty_suggestion("invalid suggestion schema"), type(exc).__name__


def suggest_fields(state: MemoryState) -> dict[str, Any]:
    """Invoke the configured memory suggester with guardrails for cap and missing clients."""
    ctx = state["ctx"]
    core, now = ctx["core"], ctx["now"]
    exec_log = [*state.get("execution", []), "suggest_fields"]
    violations = state.get("violations") or []
    retry = state.get("retries", 0)
    with trace.graph_node("suggest_fields", {"violations": violations, "retry": retry}) as sp:
        if usage.over_cap(core.store, now):
            sugg = _empty_suggestion("AI monthly cap reached")
            sp.fields["capped"] = True
            sp.output = sugg
            return {"suggestion": sugg, "error": "ai_cap_reached", "execution": exec_log}
        fn = ctx.get("suggest_memory") or getattr(core, "_suggest_memory", None)
        if not callable(fn):
            sugg = _empty_suggestion("no memory suggester configured")
            sp.fields["configured"] = False
            sp.output = sugg
            return {"suggestion": sugg, "execution": exec_log}
        payload = _build_payload(state)
        suggestion, error = _call_suggester(fn, payload)
        if error:
            sp.error = error
        sp.output = suggestion
        out: dict[str, Any] = {"suggestion": suggestion, "execution": exec_log}
        if error:
            out["error"] = error
        return out


def llm_suggest_memory(
    client: Any,
    deployment: str,
    payload: dict[str, Any],
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, Any] | None:
    """Closed Foundry LLM call returning a validated MemorySuggestionOutput dict or None."""
    prompt = render_prompt(
        PROMPTS_DIR,
        "suggest_entry",
        entry_json=json.dumps(payload.get("entry") or {}, ensure_ascii=False),
        similar_entries_json=json.dumps(payload.get("similar_entries") or [], ensure_ascii=False),
        examples=payload.get("examples") or [],
        violations=payload.get("violations") or [],
    )
    try:
        parsed = parse_structured(
            client,
            deployment,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            response_format=MemorySuggestionOutput,
            fallback=None,
            timeout=25,
            on_usage=on_usage,
            subject="memory suggestion",
        )
    except Exception:
        return None
    return parsed.model_dump() if parsed is not None else None
