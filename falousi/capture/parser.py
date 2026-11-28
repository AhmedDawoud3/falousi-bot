"""Closed voice/text parser and short classification/estimation calls (SPEC section 4)."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from falousi.capture.schemas import (
    ITEMLESS_INTENTS,
    UNKNOWN,
    BudgetGoalAlloc,
    BudgetSplitSuggestion,
    CategoryChoice,
    CategoryFit,
    Item,
    LineCategory,
    MerchantAliasMatch,
    Other,
    ParseResult,
    ReceiptLinesCategories,
    SmsMatchDecision,
    SpokenLine,
    TidyMove,
    TidyPlan,
    Trade,
    UnitPriceEstimate,
)
from falousi.domain import policy
from falousi.domain.money import to_pt
from falousi.llm.prompts import load_prompt, render_prompt
from falousi.llm.structured import parse_structured

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
BUDGET_SPLIT_PROMPT = load_prompt(PROMPTS_DIR, "budget_split")

__all__ = [
    "BUDGET_SPLIT_PROMPT",
    "ITEMLESS_INTENTS",
    "UNKNOWN",
    "BudgetGoalAlloc",
    "BudgetSplitSuggestion",
    "CategoryChoice",
    "CategoryFit",
    "Item",
    "LineCategory",
    "MerchantAliasMatch",
    "Other",
    "ParseResult",
    "ReceiptLinesCategories",
    "SmsMatchDecision",
    "SpokenLine",
    "TidyMove",
    "TidyPlan",
    "Trade",
    "UnitPriceEstimate",
    "categorize_entry",
    "categorize_receipt_lines",
    "estimate_unit_price",
    "fit_category",
    "match_merchant_alias",
    "match_sms_candidate",
    "parse_text",
    "suggest_budget_split",
    "tidy_categories",
]


def _examples_block(examples: Sequence[str]) -> str:
    lines = "\n".join(f"- {line}" for line in examples[: policy.EXAMPLES_MAX])
    return lines or "(none)"


def parse_text(
    client: Any,
    deployment: str,
    text: str,
    categories: Sequence[str] = (),
    goals: Sequence[str] = (),
    accounts: Sequence[str] = (),
    people: Sequence[str] = (),
    examples: Sequence[str] = (),
    reasoning_effort: str = "low",
    on_usage: Callable[[Any], None] | None = None,
) -> ParseResult:
    """Return a validated ParseResult; invalid model output becomes UNKNOWN."""
    system_prompt = render_prompt(
        PROMPTS_DIR,
        "parse_text",
        categories=", ".join(categories) or "(none)",
        goals=", ".join(goals) or "(none)",
        accounts=", ".join(accounts) or "(none)",
        people=", ".join(people) or "(none)",
        examples=_examples_block(examples),
    )
    options: dict[str, Any] = {"reasoning_effort": reasoning_effort} if reasoning_effort else {}
    return parse_structured(
        client,
        deployment,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
        response_format=ParseResult,
        fallback=UNKNOWN,
        timeout=20,
        on_usage=on_usage,
        subject="parse result",
        **options,
    )


def categorize_entry(
    client: Any,
    deployment: str,
    note: str,
    examples: Sequence[str] = (),
    merchant: str = "",
    kind: str = "free",
    amount: float | None = None,
    items: Iterable[Any] = (),
    on_usage: Callable[[Any], None] | None = None,
) -> str:
    """Name the best Arabic category for an entry, blind to the owner's tree."""
    prompt = render_prompt(
        PROMPTS_DIR,
        "categorize_entry",
        examples="; ".join(examples) or "(none)",
    )
    parts: list[str] = []
    if merchant:
        parts.append(f"Merchant: {merchant}")
    if note:
        parts.append(f"Note: {note}")
    if kind and kind != "free":
        parts.append(f"Kind: {kind}")
    if amount is not None:
        parts.append(f"Amount: {amount} EGP")
    item_names = ", ".join(str(x).strip() for x in list(items)[:10] if str(x).strip())
    if item_names:
        parts.append(f"Receipt items: {item_names}")
    user = "\n".join(parts) or "Note: (empty)"
    parsed = parse_structured(
        client,
        deployment,
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": user}],
        response_format=CategoryChoice,
        fallback=None,
        timeout=15,
        on_usage=on_usage,
        subject="category choice",
    )
    return (parsed.category or "").strip() if parsed else ""


def fit_category(
    client: Any,
    deployment: str,
    label: str,
    tree: Sequence[tuple[str, int]] = (),
    note: str = "",
    merchant: str = "",
    on_usage: Callable[[Any], None] | None = None,
) -> str:
    """Fit a proposed label to the owner's tree `[(path, count)]`."""
    shown = "; ".join(f"{path} ({count})" for path, count in tree) or "(none yet)"
    prompt = render_prompt(PROMPTS_DIR, "fit_category", tree=shown)
    user = f"Proposed label: {label}\nNote: {note}\nMerchant: {merchant}"
    parsed = parse_structured(
        client,
        deployment,
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": user}],
        response_format=CategoryFit,
        fallback=None,
        timeout=15,
        on_usage=on_usage,
        subject="category fit",
    )
    return (parsed.path or "").strip() if parsed else ""


def tidy_categories(
    client: Any,
    deployment: str,
    tree: Sequence[tuple[str, int]] = (),
    on_usage: Callable[[Any], None] | None = None,
) -> list[dict[str, str]]:
    """Propose merges, moves, and renames for the owner's category tree."""
    shown = "; ".join(f"{path} ({count})" for path, count in tree) or "(none)"
    prompt = render_prompt(PROMPTS_DIR, "tidy_categories", tree=shown)
    parsed = parse_structured(
        client,
        deployment,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": "Propose the moves."},
        ],
        response_format=TidyPlan,
        fallback=None,
        timeout=30,
        on_usage=on_usage,
        subject="tidy plan",
    )
    if not parsed:
        return []
    return [{"from": m.from_path, "to": m.to_path, "reason": m.reason} for m in parsed.moves]


def categorize_receipt_lines(
    client: Any,
    deployment: str,
    lines: Sequence[dict[str, Any]],
    examples: Sequence[str] = (),
    merchant: str = "",
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, str]:
    """Name the best Arabic category per receipt line by id."""
    if not lines:
        return {}
    prompt = render_prompt(
        PROMPTS_DIR,
        "categorize_lines",
        examples="; ".join(examples) or "(none)",
    )
    compact = [
        {
            "id": line.get("id", ""),
            "name": line.get("name", ""),
            "original": line.get("original", ""),
        }
        for line in lines
    ]
    user = f"Merchant: {merchant}\nLines: {compact}"
    parsed = parse_structured(
        client,
        deployment,
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": user}],
        response_format=ReceiptLinesCategories,
        fallback=None,
        timeout=20,
        on_usage=on_usage,
        subject="receipt lines categories",
    )
    if not parsed:
        return {}
    return {item.id: (item.category or "").strip() for item in parsed.lines}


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
    payload = {"spoken": str(spoken)[:80], "known": list(known_merchants[:40])}
    return _parse_closed_dict(
        client,
        deployment,
        "match_merchant",
        payload,
        MerchantAliasMatch,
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
