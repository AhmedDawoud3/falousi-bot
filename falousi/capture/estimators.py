"""Closed LLM estimators and matching helpers: prices, budget splits, aliases, and SMS."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from falousi.capture.schemas import (
    BudgetSplitSuggestion,
    MerchantAliasMatch,
    MerchantDedupResult,
    SmsMatchDecision,
    UnitPriceEstimate,
)
from falousi.domain.money import to_pt
from falousi.llm.prompts import load_prompt, render_prompt
from falousi.llm.structured import parse_structured

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
BUDGET_SPLIT_PROMPT = load_prompt(PROMPTS_DIR, "budget_split")


def estimate_unit_price(
    client: Any,
    deployment: str,
    item_name: str,
    city: str = "Cairo",
    on_usage: Callable[[Any], None] | None = None,
) -> int | None:
    """Rough typical retail/fare price in piasters in `city`, or None."""
    if not item_name:
        return None
    prompt = render_prompt(PROMPTS_DIR, "estimate_price", city=city)
    parsed = parse_structured(
        client,
        deployment,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": str(item_name)[:80]},
        ],
        response_format=UnitPriceEstimate,
        fallback=None,
        timeout=15,
        on_usage=on_usage,
        subject="unit price estimate",
    )
    if not parsed or parsed.unit_price is None or parsed.unit_price <= 0:
        return None
    return to_pt(round(parsed.unit_price, 2))


def _parse_closed_dict[TModel: Any](
    client: Any,
    deployment: str,
    prompt_name: str,
    user_payload: Any,
    schema: type[TModel],
    *,
    timeout: int = 15,
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, Any] | None:
    user_str = (
        user_payload
        if isinstance(user_payload, str)
        else json.dumps(user_payload, ensure_ascii=False)
    )
    prompt = render_prompt(PROMPTS_DIR, prompt_name)
    parsed = parse_structured(
        client,
        deployment,
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": user_str}],
        response_format=schema,
        fallback=None,
        timeout=timeout,
        on_usage=on_usage,
        subject=prompt_name,
    )
    return parsed.model_dump() if parsed is not None else None


def suggest_budget_split(
    client: Any,
    deployment: str,
    context: dict[str, Any],
    *,
    lang: str = "ar",
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, Any] | None:
    """Suggest a monthly budget allocation across buckets and goals."""
    compact_ctx = {
        "income_egp": round(context["income_pt"] / 100, 2),
        "mode": context["mode"],
        "avg_fixed_egp": round(context["avg_fixed_pt"] / 100, 2),
        "avg_free_egp": round(context["avg_free_pt"] / 100, 2),
        "cash_egp": round(context["cash_pt"] / 100, 2),
        "investments_egp": round(context["investments_pt"] / 100, 2),
        "goals": [
            {
                "id": g["id"],
                "name": g["name"],
                "left_egp": round(g["left_pt"] / 100, 2),
                "priority": g["priority"],
            }
            for g in context.get("goals", ())
        ],
        "profile": context.get("profile", ""),
        "guidance": context.get("note", ""),
        "explanation_language": "English" if lang == "en" else "Egyptian Arabic",
    }
    return _parse_closed_dict(
        client,
        deployment,
        "budget_split",
        compact_ctx,
        BudgetSplitSuggestion,
        timeout=20,
        on_usage=on_usage,
    )


def _merchant_count(item: Any) -> int:
    if not isinstance(item, dict):
        return 0
    try:
        return int(item.get("count") or 0)
    except (TypeError, ValueError):
        return 0


def _sort_merchants(known_merchants: Sequence[Any], limit: int | None = 60) -> list[Any]:
    """Sort merchant dicts by (-count, -last_date) when present, optionally capped at `limit`."""
    items = list(known_merchants)
    if any(isinstance(m, dict) and ("count" in m or "last_date" in m) for m in items):
        items.sort(
            key=lambda m: str(m.get("last_date") or "") if isinstance(m, dict) else "",
            reverse=True,
        )
        items.sort(key=_merchant_count, reverse=True)
    return items[:limit] if limit is not None else items


def match_merchant_alias(
    client: Any,
    deployment: str,
    spoken: str,
    known_merchants: Sequence[Any],
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, Any] | None:
    """Match a raw merchant/payment string to a known Egyptian merchant row key."""
    if not spoken or not known_merchants:
        return None
    top = _sort_merchants(known_merchants, limit=60)
    known_json = json.dumps(top, ensure_ascii=False)
    user_payload = (
        f"Spoken: {str(spoken)[:80]}\n<known_merchants>\n{known_json}\n</known_merchants>"
    )
    return _parse_closed_dict(
        client,
        deployment,
        "match_merchant",
        user_payload,
        MerchantAliasMatch,
        on_usage=on_usage,
    )


def dedup_merchants(
    client: Any,
    deployment: str,
    known_merchants: Sequence[Any],
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, Any] | None:
    """Group duplicate merchants across scripts, transliterations, typos, and gateway prefixes."""
    if len(known_merchants) < 2:
        return None
    ordered = _sort_merchants(known_merchants, limit=None)
    known_json = json.dumps(ordered, ensure_ascii=False)
    user_payload = f"<known_merchants>\n{known_json}\n</known_merchants>"
    return _parse_closed_dict(
        client,
        deployment,
        "dedup_merchants",
        user_payload,
        MerchantDedupResult,
        timeout=30,
        on_usage=on_usage,
    )


def match_sms_candidate(
    client: Any,
    deployment: str,
    incoming: Any,
    candidates: Sequence[Any],
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, Any] | None:
    """Decide whether an incoming SMS/entry matches a logged approximate candidate."""
    if not candidates:
        return None
    payload = {"incoming": incoming, "candidates": list(candidates[:5])}
    return _parse_closed_dict(
        client,
        deployment,
        "match_sms",
        payload,
        SmsMatchDecision,
        on_usage=on_usage,
    )
