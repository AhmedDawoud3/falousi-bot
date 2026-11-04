"""Estimated AI spend, from token usage and a price table. Logging never pauses; the agent does (SPEC section 11)."""

import json
import os

from falousi import trace

# USD per million tokens, checked 2026-10-31, with about 10% added for the EU data zone.
PRICES = {"default": (2.20, 11.00), "gpt-4.1-mini": (0.44, 1.76), "gpt-4.1-nano": (0.11, 0.44), "gpt-5-mini": (0.28, 2.20), "gpt-5-nano": (0.06, 0.44)}
MILLION = 1_000_000


def _row(now):
    return f"ai-usage-{now.strftime('%Y-%m')}"


def record(store, now, deployment, usage):
    """Add one model call's cost to this month's total."""
    if not usage:
        return
    # Chat completions and the Responses API name these differently.
    prompt = getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", 0) or 0
    completion = getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", 0) or 0
    price_in, price_out = PRICES.get(deployment, PRICES["default"])
    row = store.get("state", _row(now)) or {}
    tokens = json.loads(row.get("tokens") or "{}")
    used = tokens.get(deployment, [0, 0])
    tokens[deployment] = [used[0] + prompt, used[1] + completion]
    spent = (prompt * price_in + completion * price_out) / MILLION
    trace.cost(deployment, prompt, completion, spent)
    usd = float(row.get("usd", 0.0)) + spent
    store.merge("state", _row(now), {"usd": usd, "tokens": json.dumps(tokens)})


def month_usd(store, now):
    return float((store.get("state", _row(now)) or {}).get("usd", 0.0))


def cap_usd():
    return float(os.environ.get("AI_MONTHLY_CAP_USD", "75"))


def over_cap(store, now):
    return month_usd(store, now) >= cap_usd()
