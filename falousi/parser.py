"""Closed voice and text parser: one model call, schema output, no tools (SPEC section 4)."""

from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Literal

import openai
from pydantic import BaseModel, ValidationError, field_validator, model_validator

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "parse_system.md"
ITEMLESS_INTENTS = {"undo", "remaining", "ask", "unknown", "trade"}


class Item(BaseModel):
    amount: float
    note: str
    kind: Literal["free", "fixed", "goal", "income", "transfer"]
    category: str
    goal: str | None

    @field_validator("amount")
    @classmethod
    def amount_is_money(cls, value):
        if value <= 0 or Decimal(str(value)).as_tuple().exponent < -2:
            raise ValueError("amount must be positive with up to 2 decimals")
        return value

    @field_validator("note")
    @classmethod
    def note_fits(cls, value):
        return value.strip()[:80]


class Trade(BaseModel):
    side: Literal["buy", "sell"]
    ticker: str
    quantity: float
    price: float

    @field_validator("quantity", "price")
    @classmethod
    def is_positive(cls, value):
        if value <= 0:
            raise ValueError("must be positive")
        return value


class ParseResult(BaseModel):
    intent: Literal[
        "add",
        "income",
        "transfer",
        "balance_check",
        "trade",
        "correct_last",
        "undo",
        "remaining",
        "ask",
        "unknown",
    ]
    items: list[Item]
    account: str | None
    to_account: str | None
    trade: Trade | None
    date_offset_days: int
    confidence: Literal["high", "medium", "low"]

    @model_validator(mode="after")
    def shape_matches_intent(self):
        if not -7 <= self.date_offset_days <= 0:
            raise ValueError("date_offset_days must be from -7 to 0")
        if self.intent in ITEMLESS_INTENTS and self.items:
            raise ValueError(f"{self.intent} takes no items")
        if (self.intent == "trade") != (self.trade is not None):
            raise ValueError("trade data belongs to the trade intent only")
        return self


UNKNOWN = ParseResult(
    intent="unknown",
    items=[],
    account=None,
    to_account=None,
    trade=None,
    date_offset_days=0,
    confidence="low",
)


@cache
def _prompt_template():
    return PROMPT_PATH.read_text(encoding="utf-8").split("\n", 1)[1].strip()


def _system_prompt(categories, goals, accounts):
    prompt = _prompt_template()
    for name, values in (("categories", categories), ("goals", goals), ("accounts", accounts)):
        prompt = prompt.replace(f"{{{name}}}", ", ".join(values) or "(none)")
    return prompt


def parse_text(client, deployment, text, categories=(), goals=(), accounts=(), reasoning_effort="low"):
    """Return a validated ParseResult. Invalid model output becomes UNKNOWN; transport errors raise."""
    options = {"reasoning_effort": reasoning_effort} if reasoning_effort else {}
    try:
        completion = client.chat.completions.parse(
            model=deployment,
            messages=[
                {"role": "system", "content": _system_prompt(categories, goals, accounts)},
                {"role": "user", "content": text},
            ],
            response_format=ParseResult,
            timeout=20,
            **options,
        )
    except (ValidationError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError):
        return UNKNOWN
    except openai.BadRequestError as error:
        if error.code == "content_filter":
            return UNKNOWN
        raise
    return completion.choices[0].message.parsed or UNKNOWN
