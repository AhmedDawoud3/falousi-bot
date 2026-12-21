"""Closed voice/text parser and classification calls (with estimator re-exports)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from falousi.capture.estimators import (
    BUDGET_SPLIT_PROMPT,
    _parse_closed_dict,
    estimate_unit_price,
    match_merchant_alias,
    match_sms_candidate,
    suggest_budget_split,
)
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
from falousi.llm.prompts import render_prompt
from falousi.llm.structured import parse_structured

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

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
    "_parse_closed_dict",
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
    known_merchants: Sequence[str] = (),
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
        known_merchants=", ".join(known_merchants) or "(none)",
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
