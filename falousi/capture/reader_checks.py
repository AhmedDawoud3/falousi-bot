"""Sender verification, holding/receipt math checks, and printed date/time normalizers."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from falousi.capture.schemas import (
    ReadHolding,
    ScreenshotResult,
    _to_ascii_digits,
    clean_receipt_time,
)

ALLOWED_SENDERS = {"no-reply@system.thndr.app", "no-reply@mail.thndr.app"}
DKIM_PASS = re.compile(
    r"dkim=pass\b[^;]*header\.[di]=@?(?:[\w-]+\.)*thndr\.app(?![\w.-])",
    re.IGNORECASE,
)
SENDER_ADDRESS = re.compile(r"[\w.+-]+@[\w.-]+")
PERCENT_TOLERANCE = 0.15
SHARE_TOLERANCE = 0.01
ROUNDING_TOLERANCE = 2

_MONTH_NAMES: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "يناير": 1,
    "feb": 2,
    "february": 2,
    "فبراير": 2,
    "mar": 3,
    "march": 3,
    "مارس": 3,
    "apr": 4,
    "april": 4,
    "أبريل": 4,
    "ابريل": 4,
    "may": 5,
    "مايو": 5,
    "jun": 6,
    "june": 6,
    "يونيو": 6,
    "يونيه": 6,
    "jul": 7,
    "july": 7,
    "يوليو": 7,
    "يوليه": 7,
    "aug": 8,
    "august": 8,
    "أغسطس": 8,
    "اغسطس": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "سبتمبر": 9,
    "oct": 10,
    "october": 10,
    "أكتوبر": 10,
    "اكتوبر": 10,
    "nov": 11,
    "november": 11,
    "نوفمبر": 11,
    "dec": 12,
    "december": 12,
    "ديسمبر": 12,
}


def sender_is_allowed(from_header: str | None) -> bool:
    match = SENDER_ADDRESS.search(from_header or "")
    return bool(match) and match.group(0).lower() in ALLOWED_SENDERS


def dkim_passed(authentication_results: str | None) -> bool:
    return bool(DKIM_PASS.search(authentication_results or ""))


def holding_adds_up(holding: ReadHolding) -> bool:
    """Verify internal consistency of a screenshot holding row."""
    value, gain, percent = holding.value, holding.profit_loss, holding.profit_loss_percent
    quantity, price = holding.quantity, holding.last_price
    average, cost = holding.average_cost, holding.purchase_value
    checks: list[bool] = []
    if gain is not None and percent is not None and value - gain > 0:
        checks.append(abs(gain / (value - gain) * 100 - percent) <= PERCENT_TOLERANCE)
    if quantity and price:
        checks.append(abs(quantity * price - value) <= max(1, value * SHARE_TOLERANCE))
    if cost and gain is not None:
        checks.append(abs(value - gain - cost) <= ROUNDING_TOLERANCE)
    if quantity and average and cost:
        checks.append(abs(quantity * average - cost) <= max(1, cost * SHARE_TOLERANCE))
    return all(checks)


def receipt_adds_up(result: ScreenshotResult) -> bool:
    """Lines, VAT, service, delivery, and discount must reconcile to the total."""
    if not result.receipt_lines:
        return True
    total = result.receipt_amount or 0
    base = (
        sum(line.amount for line in result.receipt_lines)
        + (result.receipt_vat or 0)
        + (result.receipt_service or 0)
    )
    if abs(base - total) <= ROUNDING_TOLERANCE:
        return True
    has_negative_line = any(line.amount < 0 for line in result.receipt_lines)
    separate_discount = 0 if has_negative_line else abs(result.receipt_discount or 0)
    with_extras = base + (result.receipt_delivery or 0) - separate_discount
    return abs(with_extras - total) <= ROUNDING_TOLERANCE


def _safe_iso_date(year: Any, month: Any, day: Any) -> str | None:
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def _expand_year(raw_year: str) -> int:
    year = int(raw_year)
    if len(raw_year) == 2:
        return (2000 + year) if year <= 49 else (1900 + year)
    return year


def _parse_numeric_date(text: str) -> str | None:
    if (match := re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", text)) and (
        parsed := _safe_iso_date(*match.groups())
    ):
        return parsed
    if match := re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b", text):
        first, second, raw_year = match.groups()
        a, b = int(first), int(second)
        day, month = (a, b) if b <= 12 else (b, a)
        return _safe_iso_date(_expand_year(raw_year), month, day)
    return None


def _parse_named_month_date(text: str) -> str | None:
    for pattern in (
        r"\b(\d{1,2})[\s,.-]+([A-Za-z\u0600-\u06FF]+)[\s,.-]+(\d{2,4})\b",
        r"\b([A-Za-z\u0600-\u06FF]+)[\s,.-]+(\d{1,2})[\s,.-]+(\d{2,4})\b",
    ):
        if match := re.search(pattern, text):
            g1, g2, raw_year = match.groups()
            day_str, month_word = (g1, g2) if g1.isdigit() else (g2, g1)
            month = _MONTH_NAMES.get(month_word.lower())
            if month and (parsed := _safe_iso_date(_expand_year(raw_year), month, day_str)):
                return parsed
    return None


def _clean_receipt_date(raw: str | None) -> str | None:
    """Normalize printed receipt dates (ISO, DD/MM/YY(YY), month names, Arabic digits)."""
    text = _to_ascii_digits(raw)
    if not text:
        return None
    return _parse_numeric_date(text) or _parse_named_month_date(text) or text


def _normalize_screenshot_result(parsed: ScreenshotResult) -> ScreenshotResult:
    if parsed.doc_type != "receipt":
        return parsed
    updates: dict[str, Any] = {}
    if parsed.receipt_date:
        updates["receipt_date"] = _clean_receipt_date(parsed.receipt_date)
    if parsed.receipt_time:
        updates["receipt_time"] = clean_receipt_time(parsed.receipt_time)
    return parsed.model_copy(update=updates) if updates else parsed
