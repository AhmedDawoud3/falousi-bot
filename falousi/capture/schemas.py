"""Pydantic schemas and normalizers for closed capture parsers and readers."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from falousi.domain import dates, policy

ITEMLESS_INTENTS = {"undo", "remaining", "ask", "request", "unknown", "trade"}

_DIGIT_TABLE = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_RECEIPT_LIMITS: dict[str, int] = {
    "receipt_note": 80,
    "receipt_merchant": 60,
    "receipt_store_type": 40,
    "receipt_payment": 40,
    "receipt_account": 40,
    "receipt_category": policy.CATEGORY_MAX,
}


def _to_ascii_digits(raw: str | None) -> str:
    return (raw or "").translate(_DIGIT_TABLE).strip()


def clean_receipt_time(raw: Any) -> str | None:
    text = _to_ascii_digits(str(raw) if raw is not None else "")
    if not text:
        return None
    if match := re.search(r"(\d{1,2}):(\d{2})(?::\d{2})?\s*(am|pm|ص|م)?", text, re.IGNORECASE):
        hour = int(match.group(1))
        minute = int(match.group(2))
        period = (match.group(3) or "").lower()
        if period in ("pm", "م") and hour < 12:
            hour += 12
        elif period in ("am", "ص") and hour == 12:
            hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
    return text[:16]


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


class SmsMatchDecision(BaseModel):
    match_id: str
    confidence: Literal["high", "low"]


class ReadTrade(BaseModel):
    side: Literal["buy", "sell"]
    ticker: str = Field(max_length=40)
    quantity: float
    price: float
    fees: float | None
    date: str | None = Field(description="YYYY-MM-DD")

    @field_validator("quantity", "price")
    @classmethod
    def is_positive(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("must be positive")
        return value


class EmailResult(BaseModel):
    doc: Literal["trade", "statement", "other"]
    trades: list[ReadTrade]
    balance: float | None
    confidence: Literal["high", "medium", "low"]


class ReadHolding(BaseModel):
    ticker: str = Field(max_length=40)
    asset_class: Literal["stock", "fund", "gold", "other"]
    value: float
    profit_loss: float | None
    profit_loss_percent: float | None
    quantity: float | None
    average_cost: float | None
    purchase_value: float | None
    last_price: float | None

    @field_validator("value")
    @classmethod
    def is_positive(cls, value: float) -> float:
        if value < 0:
            raise ValueError("must not be negative")
        return value


class ReceiptLine(BaseModel):
    name: str
    amount: float
    item: str | None = None
    quantity: float | None = None

    @field_validator("name", "item")
    @classmethod
    def clip_text(cls, value: str | None) -> str | None:
        return None if value is None else value.strip()[:60]


class ScreenshotResult(BaseModel):
    doc_type: Literal["holdings", "balance", "receipt", "trade", "unknown"]
    holdings: list[ReadHolding]
    balance: float | None
    receipt_amount: float | None
    receipt_note: str | None = None
    receipt_merchant: str | None = None
    receipt_store_type: str | None = None
    receipt_date: str | None = None
    receipt_time: str | None = None
    receipt_lines: list[ReceiptLine] = Field(default_factory=list)
    receipt_vat: float | None = None
    receipt_service: float | None = None
    receipt_delivery: float | None = None
    receipt_discount: float | None = None
    receipt_payment: str | None = None
    receipt_account: str | None = None
    receipt_category: str | None = None
    trade: ReadTrade | None = None
    confidence: Literal["high", "medium", "low"] = "low"

    @field_validator(*_RECEIPT_LIMITS)
    @classmethod
    def clip_receipt_text(cls, value: str | None, info: Any) -> str | None:
        if value is None:
            return None
        return value.strip()[: _RECEIPT_LIMITS[info.field_name]]


SCREENSHOT_UNKNOWN = ScreenshotResult(
    doc_type="unknown",
    holdings=[],
    balance=None,
    receipt_amount=None,
    receipt_note=None,
    receipt_date=None,
    receipt_lines=[],
    receipt_vat=None,
    receipt_service=None,
    receipt_category=None,
    trade=None,
    confidence="low",
)


class SmsResult(BaseModel):
    kind: Literal["money", "not_money", "not_bank", "unknown"]
    direction: Literal["spend", "income", "own_transfer"] | None
    refund: bool = False
    amount: float | None
    merchant: str | None = Field(default=None, max_length=80)
    account: str | None = None
    to_account: str | None = None
    category: str | None = None
    day: int | None = None
    month: int | None = None
    year: int | None = None
    balance: float | None = None
    confidence: Literal["high", "medium", "low"]
    currency: str = "EGP"
    payee: str | None = None
    time: str | None = None
    reference: str | None = None
    card_last4: str | None = None
    kind_hint: (
        Literal[
            "purchase", "transfer_out", "transfer_in", "atm_withdrawal", "salary", "refund", "fee"
        ]
        | None
    ) = None

    @field_validator("amount")
    @classmethod
    def is_positive(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("must be positive")
        return value

    @field_validator("currency", mode="before")
    @classmethod
    def norm_currency(cls, value: Any) -> str:
        cleaned = str(value or "EGP").strip().upper()[:10]
        return cleaned or "EGP"

    @field_validator("time", mode="before")
    @classmethod
    def norm_time(cls, value: Any) -> str | None:
        return clean_receipt_time(value) if value else None


SMS_UNKNOWN = SmsResult(
    kind="unknown",
    direction=None,
    refund=False,
    amount=None,
    merchant=None,
    account=None,
    to_account=None,
    category=None,
    day=None,
    month=None,
    year=None,
    balance=None,
    confidence="low",
)


class ColumnMapping(BaseModel):
    date: int | None
    date_order: Literal["dmy", "mdy", "ymd"]
    amount: int | None
    spending_sign: Literal["negative", "positive"]
    debit: int | None
    credit: int | None
    type: int | None
    income_values: list[str]
    transfer_values: list[str]
    note: int | None
    category: list[int]
    account: int | None
