"""Pydantic schemas and normalizers for email, screenshot, SMS, and CSV column readers."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from falousi.domain import policy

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
    merchant: int | None = None
