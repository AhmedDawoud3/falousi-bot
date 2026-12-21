"""Pydantic schemas for text parser and classification calls, plus reader schema re-exports."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from falousi.capture.reader_schemas import (
    _DIGIT_TABLE,
    _RECEIPT_LIMITS,
    SCREENSHOT_UNKNOWN,
    SMS_UNKNOWN,
    ColumnMapping,
    EmailResult,
    ReadHolding,
    ReadTrade,
    ReceiptLine,
    ScreenshotResult,
    SmsResult,
    _to_ascii_digits,
    clean_receipt_time,
)
from falousi.domain import dates

ITEMLESS_INTENTS = {"undo", "remaining", "ask", "request", "unknown", "trade"}


def _is_money(value: float) -> float:
    exponent = Decimal(str(value)).as_tuple().exponent
    if value <= 0 or (isinstance(exponent, int) and exponent < -2):
        raise ValueError("amount must be positive with up to 2 decimals")
    return value


class Other(BaseModel):
    """Someone else's share of a purchase (`paid` means received already; else owed)."""

    person: str
    amount: float
    paid: bool

    @field_validator("amount")
    @classmethod
    def amount_is_money(cls, value: float) -> float:
        return _is_money(value)

    @field_validator("person")
    @classmethod
    def person_is_named(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("person needs a name")
        return value.strip()[:40]


class SpokenLine(BaseModel):
    """One item mentioned inside a spoken/typed shopping purchase."""

    name: str
    qty: float | None = None
    amount: float | None = None

    @field_validator("name")
    @classmethod
    def line_name_fits(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("line name must be non-empty")
        return value.strip()[:80]

    @field_validator("qty")
    @classmethod
    def qty_positive(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("qty must be positive")
        return value

    @field_validator("amount")
    @classmethod
    def line_amount_is_money(cls, value: float | None) -> float | None:
        return _is_money(value) if value is not None else None


class Item(BaseModel):
    amount: float | None
    note: str
    kind: Literal[
        "free", "fixed", "goal", "refund", "income", "transfer", "to_person", "from_person"
    ]
    category: str = ""
    goal: str | None
    person: str | None = None
    paid_by: str | None = None
    others: list[Other] = Field(default_factory=list)
    merchant: str | None = None
    lines: list[SpokenLine] = Field(default_factory=list)

    @field_validator("amount")
    @classmethod
    def amount_is_money(cls, value: float | None) -> float | None:
        return _is_money(value) if value is not None else None

    @field_validator("note")
    @classmethod
    def note_fits(cls, value: str) -> str:
        return value.strip()[:80]

    @field_validator("merchant")
    @classmethod
    def merchant_fits(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()[:80]
        return stripped or None

    @model_validator(mode="after")
    def amount_or_lines(self) -> Item:
        if self.amount is None and not self.lines and not self.note and not self.merchant:
            raise ValueError("amount, note, merchant, or lines required")
        return self


class Trade(BaseModel):
    side: Literal["buy", "sell"]
    ticker: str
    quantity: float
    price: float

    @field_validator("quantity", "price")
    @classmethod
    def is_positive(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("must be positive")
        return value


class ParseResult(BaseModel):
    intent: Literal[
        "add",
        "income",
        "transfer",
        "person",
        "balance_check",
        "trade",
        "correct_last",
        "undo",
        "remaining",
        "ask",
        "request",
        "unknown",
    ]
    items: list[Item]
    account: str | None
    to_account: str | None
    trade: Trade | None
    date_offset_days: int
    time: str | None = None
    confidence: Literal["high", "medium", "low"]

    @model_validator(mode="after")
    def shape_matches_intent(self) -> ParseResult:
        if not -7 <= self.date_offset_days <= 0:
            raise ValueError("date_offset_days must be from -7 to 0")
        if self.time is not None and not dates.valid_time(self.time):
            raise ValueError("time must be 24-hour HH:MM or None")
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


class CategoryChoice(BaseModel):
    category: str


class CategoryFit(BaseModel):
    path: str


class TidyMove(BaseModel):
    from_path: str
    to_path: str
    reason: str


class TidyPlan(BaseModel):
    moves: list[TidyMove]


class LineCategory(BaseModel):
    id: str
    category: str


class ReceiptLinesCategories(BaseModel):
    lines: list[LineCategory]


class UnitPriceEstimate(BaseModel):
    unit_price: float | None


class BudgetGoalAlloc(BaseModel):
    id: str
    amount_egp: float


class BudgetSplitSuggestion(BaseModel):
    free_egp: float
    fixed_egp: float
    invest_egp: float
    safety_egp: float
    goals: list[BudgetGoalAlloc]
    explanation: str


class MerchantAliasMatch(BaseModel):
    merchant_key: str
    confidence: Literal["high", "low"]
    name_en: str = ""
    name_ar: str = ""


class MerchantDupCluster(BaseModel):
    target_key: str
    source_keys: list[str]
    name_en: str = ""
    name_ar: str = ""
    reason: str = ""
    confidence: Literal["high", "medium", "low"]


class MerchantDedupResult(BaseModel):
    clusters: list[MerchantDupCluster]


class SmsMatchDecision(BaseModel):
    match_id: str
    confidence: Literal["high", "low"]


__all__ = [
    "ITEMLESS_INTENTS",
    "SCREENSHOT_UNKNOWN",
    "SMS_UNKNOWN",
    "UNKNOWN",
    "_DIGIT_TABLE",
    "_RECEIPT_LIMITS",
    "BudgetGoalAlloc",
    "BudgetSplitSuggestion",
    "CategoryChoice",
    "CategoryFit",
    "ColumnMapping",
    "EmailResult",
    "Item",
    "LineCategory",
    "MerchantAliasMatch",
    "MerchantDedupResult",
    "MerchantDupCluster",
    "Other",
    "ParseResult",
    "ReadHolding",
    "ReadTrade",
    "ReceiptLine",
    "ReceiptLinesCategories",
    "ScreenshotResult",
    "SmsMatchDecision",
    "SmsResult",
    "SpokenLine",
    "TidyMove",
    "TidyPlan",
    "Trade",
    "UnitPriceEstimate",
    "_is_money",
    "_to_ascii_digits",
    "clean_receipt_time",
]
