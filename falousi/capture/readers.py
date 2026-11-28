"""Closed readers for Thndr emails, screenshots, bank SMS, and column mappings."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from falousi.capture.reader_checks import (
    _MONTH_NAMES,
    ALLOWED_SENDERS,
    DKIM_PASS,
    PERCENT_TOLERANCE,
    ROUNDING_TOLERANCE,
    SENDER_ADDRESS,
    SHARE_TOLERANCE,
    _clean_receipt_date,
    _expand_year,
    _normalize_screenshot_result,
    _parse_named_month_date,
    _parse_numeric_date,
    _safe_iso_date,
    dkim_passed,
    holding_adds_up,
    receipt_adds_up,
    sender_is_allowed,
)
from falousi.capture.schemas import (
    SCREENSHOT_UNKNOWN,
    SMS_UNKNOWN,
    ColumnMapping,
    EmailResult,
    ReadHolding,
    ReadTrade,
    ReceiptLine,
    ScreenshotResult,
    SmsResult,
    clean_receipt_time,
)
from falousi.domain import policy
from falousi.llm.prompts import load_prompt, render_prompt
from falousi.llm.structured import parse_structured

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
MAX_EMAIL_CHARS = 30_000
MAX_SMS_CHARS = 2_000
MAPPING_CELL_CHARS = 60

EMAIL_PROMPT = render_prompt(PROMPTS_DIR, "read_email")
MAPPING_PROMPT = render_prompt(PROMPTS_DIR, "read_mapping")
SCREENSHOT_PROMPT = load_prompt(PROMPTS_DIR, "read_screenshot")
SMS_PROMPT = load_prompt(PROMPTS_DIR, "read_sms")

_clean_receipt_time = clean_receipt_time

__all__ = [
    "ALLOWED_SENDERS",
    "DKIM_PASS",
    "EMAIL_PROMPT",
    "MAPPING_CELL_CHARS",
    "MAPPING_PROMPT",
    "MAX_EMAIL_CHARS",
    "MAX_SMS_CHARS",
    "PERCENT_TOLERANCE",
    "ROUNDING_TOLERANCE",
    "SCREENSHOT_PROMPT",
    "SCREENSHOT_UNKNOWN",
    "SENDER_ADDRESS",
    "SHARE_TOLERANCE",
    "SMS_PROMPT",
    "SMS_UNKNOWN",
    "_MONTH_NAMES",
    "ColumnMapping",
    "EmailResult",
    "ReadHolding",
    "ReadTrade",
    "ReceiptLine",
    "ScreenshotResult",
    "SmsResult",
    "_clean_receipt_date",
    "_clean_receipt_time",
    "_expand_year",
    "_normalize_screenshot_result",
    "_parse_named_month_date",
    "_parse_numeric_date",
    "_safe_iso_date",
    "dkim_passed",
    "holding_adds_up",
    "read_email",
    "read_mapping",
    "read_screenshot",
    "read_sms",
    "receipt_adds_up",
    "sender_is_allowed",
]


def read_email(
    client: Any,
    deployment: str,
    subject: str,
    body: str,
    on_usage: Callable[[Any], None] | None = None,
) -> EmailResult:
    text = f"Subject: {subject}\n\n{body}"[:MAX_EMAIL_CHARS]
    unknown = EmailResult(doc="other", trades=[], balance=None, confidence="low")
    prompt = render_prompt(PROMPTS_DIR, "read_email")
    return parse_structured(
        client,
        deployment,
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": text}],
        response_format=EmailResult,
        fallback=unknown,
        timeout=30,
        on_usage=on_usage,
        subject="email read",
    )


def _format_examples(examples: Sequence[str]) -> str:
    return "\n".join(f"- {line}" for line in examples[: policy.EXAMPLES_MAX]) or "(none)"


def read_screenshot(
    client: Any,
    deployment: str,
    image: bytes,
    media_type: str,
    on_usage: Callable[[Any], None] | None = None,
    categories: Sequence[str] = (),
    examples: Sequence[str] = (),
    accounts: Sequence[str] = (),
) -> ScreenshotResult:
    data = base64.b64encode(image).decode()
    prompt = render_prompt(
        PROMPTS_DIR,
        "read_screenshot",
        categories=", ".join(categories) or "(none)",
        accounts=", ".join(accounts) or "(none)",
        examples=_format_examples(examples),
    )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": prompt},
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{data}"}}
            ],
        },
    ]
    result = parse_structured(
        client,
        deployment,
        messages=messages,
        response_format=ScreenshotResult,
        fallback=SCREENSHOT_UNKNOWN,
        timeout=60,
        on_usage=on_usage,
        subject="screenshot read",
        reasoning_effort="low",
    )
    return _normalize_screenshot_result(result)


def read_sms(
    client: Any,
    deployment: str,
    text: str,
    accounts: Sequence[str],
    on_usage: Callable[[Any], None] | None = None,
    categories: Sequence[str] = (),
    examples: Sequence[str] = (),
) -> SmsResult:
    """Read one bank/wallet SMS notification using closed schema output."""
    prompt = render_prompt(
        PROMPTS_DIR,
        "read_sms",
        accounts=", ".join(accounts) or "(none)",
        categories=", ".join(categories) or "(none)",
        examples=_format_examples(examples),
    )
    return parse_structured(
        client,
        deployment,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": text[:MAX_SMS_CHARS]},
        ],
        response_format=SmsResult,
        fallback=SMS_UNKNOWN,
        timeout=30,
        on_usage=on_usage,
        subject="sms read",
        reasoning_effort="low",
    )


def read_mapping(
    client: Any,
    deployment: str,
    columns: Sequence[Any],
    rows: Sequence[Sequence[Any]],
    on_usage: Callable[[Any], None] | None = None,
) -> ColumnMapping | None:
    """Identify column roles for a spreadsheet header and sample rows."""
    sheet = {
        "columns": [
            f"{index}: {str(name)[:MAPPING_CELL_CHARS]}" for index, name in enumerate(columns)
        ],
        "rows": [[str(cell)[:MAPPING_CELL_CHARS] for cell in row] for row in rows],
    }
    prompt = render_prompt(PROMPTS_DIR, "read_mapping")
    return parse_structured(
        client,
        deployment,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(sheet, ensure_ascii=False)},
        ],
        response_format=ColumnMapping,
        fallback=None,
        timeout=30,
        on_usage=on_usage,
        subject="column mapping",
        reasoning_effort="low",
    )
