"""Estimated AI spend from token usage and a price table."""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any

from falousi import trace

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


def record(store: Any, now: datetime, deployment: str, usage: Any) -> None:
    """Add one model call's cost to this month's total."""
    if not usage:
        return
    # Chat completions and the Responses API name these differently.
    prompt = getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", 0) or 0
    completion = (
        getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", 0) or 0
    )
    price_in, price_out = PRICES.get(deployment, PRICES["default"])
    spent = (prompt * price_in + completion * price_out) / MILLION
    trace.cost(deployment, prompt, completion, spent)

    def add(row: dict[str, Any]) -> dict[str, Any]:
        tokens = json.loads(row.get("tokens") or "{}")
        used = tokens.get(deployment, [0, 0])
        tokens[deployment] = [used[0] + prompt, used[1] + completion]
        return {"usd": float(row.get("usd", 0.0)) + spent, "tokens": json.dumps(tokens)}

    store.change("state", _row(now), add)


def month_usd(store: Any, now: datetime) -> float:
    return float((store.get("state", _row(now)) or {}).get("usd", 0.0))


def cap_usd() -> float:
    return float(os.environ.get("AI_MONTHLY_CAP_USD", "75"))


def over_cap(store: Any, now: datetime) -> bool:
    return month_usd(store, now) >= cap_usd()
