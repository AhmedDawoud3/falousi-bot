"""Estimated AI spend from token usage with dual per-user and global monthly caps."""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any

from falousi import trace
from falousi.storage.users import DEFAULT_USER_AI_CAP_USD

# USD per million tokens, checked 2026-10-31, with about 10% added for the EU data zone.
PRICES: dict[str, tuple[float, float]] = {
    "default": (2.20, 11.00),
    "gpt-4.1-mini": (0.44, 1.76),
    "gpt-4.1-nano": (0.11, 0.44),
    "gpt-5-mini": (0.28, 2.20),
    "gpt-5-nano": (0.06, 0.44),
}
MILLION = 1_000_000


def _row(now: datetime) -> str:
    return f"ai-usage-{now.strftime('%Y-%m')}"


def _owner_store(store: Any) -> Any:
    user_id = getattr(store, "user_id", "owner")
    for_user = getattr(store, "for_user", None)
    if user_id and user_id != "owner" and callable(for_user):
        return for_user("owner")
    return store


def _increment(
    target_store: Any, row_key: str, deployment: str, prompt: int, completion: int, spent: float
) -> None:
    def add(row: dict[str, Any]) -> dict[str, Any]:
        tokens = json.loads(row.get("tokens") or "{}")
        used = tokens.get(deployment, [0, 0])
        tokens[deployment] = [used[0] + prompt, used[1] + completion]
        return {"usd": float(row.get("usd", 0.0)) + spent, "tokens": json.dumps(tokens)}

    target_store.change("state", row_key, add)


def record(store: Any, now: datetime, deployment: str, usage: Any) -> None:
    """Add one model call's cost to this user's total and the global total."""
    if not usage:
        return
    prompt = getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", 0) or 0
    completion = (
        getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", 0) or 0
    )
    price_in, price_out = PRICES.get(deployment, PRICES["default"])
    spent = (prompt * price_in + completion * price_out) / MILLION
    trace.cost(deployment, prompt, completion, spent)
    row_key = _row(now)
    _increment(store, row_key, deployment, prompt, completion, spent)
    global_store = _owner_store(store)
    if global_store is not store:
        _increment(global_store, row_key, deployment, prompt, completion, spent)


def month_usd(store: Any, now: datetime) -> float:
    return float((store.get("state", _row(now)) or {}).get("usd", 0.0))


def cap_usd() -> float:
    return float(os.environ.get("AI_MONTHLY_CAP_USD", "75"))


def over_cap(store: Any, now: datetime, user_cap_usd: float | None = None) -> bool:
    """True when either the global Azure cap or a non-owner user's personal cap is reached."""
    global_store = _owner_store(store)
    if month_usd(global_store, now) >= cap_usd():
        return True
    if global_store is store:
        return False
    limit = (
        user_cap_usd
        if user_cap_usd is not None
        else float(getattr(store, "ai_cap_usd", DEFAULT_USER_AI_CAP_USD))
    )
    return month_usd(store, now) >= limit
