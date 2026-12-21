"""Tabular spreadsheet mapping, SMS pile imports, and spreadsheet helper re-exports."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from falousi.capture.schemas import ColumnMapping
from falousi.capture.sheets import (
    CHOICES,
    HEADER_SEARCH,
    MAIN,
    MAX_COLUMNS,
    MAX_FILE_BYTES,
    MAX_ROWS,
    MAX_SHEET_BYTES,
    PACKAGE,
    RELATION,
    Unreadable,
    _column,
    _decode,
    _extract_cell_text,
    _first_sheet,
    _read_csv,
    _read_xlsx,
    _text_of,
    _xml,
    column_choices,
    read_table,
    split_header,
)
from falousi.core import MAX_SPENDING_PT
from falousi.domain import policy
from falousi.domain.money import to_pt

MAX_SMS = 500
SMS_PER_REQUEST = 40
SAMPLE_ROWS = 20
OLDEST = date(2000, 1, 1)
EXCEL_EPOCH = date(1899, 12, 30)
EASTERN = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
MONTHS: dict[str, int] = {
    name: number
    for number, name in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}
PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?")
TIME_PART = re.compile(r"[T\s]+\d{1,2}:\d{2}.*$")


def parse_amount(value: Any) -> Decimal | None:
    """Parse formatted/Arabic/localized numeric string to signed Decimal."""
    text = str(value).translate(EASTERN).replace("−", "-").replace("\xa0", "").strip()
    if PLAIN_NUMBER.fullmatch(text):
        return Decimal(text)
    negative = ("(" in text and ")" in text) or bool(re.search(r"-\s*\d|\d\s*-", text))
    digits = re.sub(r"[^\d.,]", "", text)
    if not re.search(r"\d", digits):
        return None
    if "," in digits and "." in digits:
        decimal = "." if digits.rfind(".") > digits.rfind(",") else ","
        digits = digits.replace("," if decimal == "." else ".", "").replace(decimal, ".")
    elif "," in digits:
        parts = digits.split(",")
        digits = (
            digits.replace(",", "")
            if len(parts) > 2 or len(parts[-1]) == 3
            else digits.replace(",", ".")
        )
    elif digits.count(".") > 1:
        digits = digits.replace(".", "")
    try:
        amount = Decimal(digits.strip("."))
    except InvalidOperation:
        return None
    return -amount if negative else amount


def parse_date(value: Any, order: str, today: date) -> date | None:
    """Parse ISO/localized/Excel date not in future and not before 2000."""
    text = TIME_PART.sub("", str(value).translate(EASTERN).strip())
    if re.fullmatch(r"\d{5}(\.\d+)?", text):
        stated = EXCEL_EPOCH + timedelta(days=int(float(text)))
        return stated if OLDEST <= stated <= today else None
    words = [part for part in re.findall(r"[A-Za-z]+", text) if part[:3].lower() in MONTHS]
    numbers = [int(part) for part in re.findall(r"\d+", text)]
    try:
        if words and len(numbers) == 2:
            month = MONTHS[words[0][:3].lower()]
            year, day = (
                (numbers[1], numbers[0])
                if numbers[1] > 31 or numbers[0] <= 31
                else (numbers[0], numbers[1])
            )
        elif len(numbers) == 3:
            parts = re.findall(r"\d+", text)
            if len(parts[0]) == 4 or order == "ymd":
                year, month, day = numbers
            elif order == "mdy":
                month, day, year = numbers
            else:
                day, month, year = numbers
        else:
            return None
        stated = date(year + 2000 if year < 100 else year, month, day)
    except ValueError:
        return None
    return stated if OLDEST <= stated <= today else None


def empty_mapping() -> ColumnMapping:
    return ColumnMapping(
        date=None,
        date_order="dmy",
        amount=None,
        spending_sign="negative",
        debit=None,
        credit=None,
        type=None,
        income_values=[],
        transfer_values=[],
        note=None,
        category=[],
        account=None,
        merchant=None,
    )


def check_mapping(mapping: ColumnMapping, width: int) -> ColumnMapping:
    single = [
        mapping.date,
        mapping.amount,
        mapping.debit,
        mapping.credit,
        mapping.type,
        mapping.note,
        mapping.account,
        mapping.merchant,
    ]
    if any(index is not None and not 0 <= index < width for index in [*single, *mapping.category]):
        raise ValueError("column")
    if mapping.date is None or (
        mapping.amount is None and mapping.debit is None and mapping.credit is None
    ):
        raise ValueError("missing")
    if (
        len(mapping.category) > 3
        or len(mapping.income_values) > 50
        or len(mapping.transfer_values) > 50
    ):
        raise ValueError("too many")
    return mapping


def _value_key(text: Any) -> str:
    return policy.normalize(text) or str(text).strip().casefold()


def apply_mapping(
    body: Sequence[Sequence[str]],
    mapping: ColumnMapping,
    today: date,
    accounts: dict[str, str],
    default_account: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    income = {_value_key(value) for value in mapping.income_values}
    transfer = {_value_key(value) for value in mapping.transfer_values}
    rows: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for line, cells in enumerate(body, start=1):
        if any(cell.strip() for cell in cells):
            row = _mapped(cells, mapping, income, transfer, today, accounts, default_account)
            if isinstance(row, str):
                skipped.append({"line": line, "reason": row})
            else:
                rows.append({"line": line} | row)
    return rows, skipped


def _resolve_row_kind_and_amount(
    cells: Sequence[str],
    mapping: ColumnMapping,
    income: set[str],
    type_value: str,
) -> tuple[str, Decimal] | str:
    if mapping.amount is not None:
        amount = parse_amount(cells[mapping.amount])
        if amount is None:
            return "amount"
        if mapping.type is not None and income:
            kind = "income" if type_value in income else "free"
        else:
            kind = "free" if (amount < 0) == (mapping.spending_sign == "negative") else "income"
        return kind, amount
    out = parse_amount(cells[mapping.debit]) if mapping.debit is not None else None
    came = parse_amount(cells[mapping.credit]) if mapping.credit is not None else None
    kind, amount = ("free", out) if out else ("income", came)
    return (kind, amount) if amount is not None else "amount"


def _mapped(
    cells: Sequence[str],
    mapping: ColumnMapping,
    income: set[str],
    transfer: set[str],
    today: date,
    accounts: dict[str, str],
    default_account: str,
) -> dict[str, Any] | str:
    if mapping.date is None:
        return "date"
    day = parse_date(cells[mapping.date], mapping.date_order, today)
    if not day:
        return "date"
    type_value = _value_key(cells[mapping.type]) if mapping.type is not None else ""
    if type_value and type_value in transfer:
        return "transfer"
    resolved = _resolve_row_kind_and_amount(cells, mapping, income, type_value)
    if isinstance(resolved, str):
        return resolved
    kind, amount = resolved
    pt = to_pt(abs(amount))
    if pt == 0:
        return "amount"
    if pt > (MAX_SPENDING_PT if kind == "free" else policy.MAX_STORED_PT):
        return "too_big"
    category = policy.CATEGORY_SEP.join(
        cells[index] for index in mapping.category if cells[index].strip()
    )
    account = (
        accounts.get(_value_key(cells[mapping.account])) if mapping.account is not None else None
    )
    return {
        "date": day.isoformat(),
        "amount_pt": pt,
        "kind": kind,
        "note": cells[mapping.note].strip()[:80] if mapping.note is not None else "",
        "merchant": (
            cells[mapping.merchant].strip()[:80]
            if (mapping.merchant is not None and kind == "free")
            else ""
        ),
        "category": policy.CATEGORY_SEP.join(policy.category_parts(category))
        if kind == "free"
        else "",
        "account": account or default_account,
        "to_account": "",
        "raw_text": "",
    }


def split_sms(text: str) -> tuple[list[str], int]:
    cleaned = (text or "").replace("\r\n", "\n").strip()
    blocks = [block.strip() for block in re.split(r"\n\s*\n", cleaned) if block.strip()]
    if len(blocks) == 1:
        blocks = [line.strip() for line in cleaned.split("\n") if line.strip()]
    unique = list(dict.fromkeys(blocks))
    return unique, len(blocks) - len(unique)


def read_sms_pile(
    core: Any,
    texts: Sequence[str],
    read: Callable[[str], Any],
    today: date,
    over_cap: Callable[[], bool],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for index, text in enumerate(texts):
        if over_cap():
            return rows, skipped, len(texts) - index
        result = read(text)
        fields = core.sms_fields(result)
        if isinstance(fields, str):
            skipped.append(
                {"line": index + 1, "reason": "transfer" if result.kind == "money" else "not_money"}
            )
            continue
        stated = policy.stated_date(result.day, result.month, result.year, today)
        if not stated or not OLDEST <= stated <= today:
            skipped.append({"line": index + 1, "reason": "date"})
            continue
        amount = fields["amount_pt"]
        limit = MAX_SPENDING_PT if fields["kind"] in ("free", "refund") else policy.MAX_STORED_PT
        if amount > limit:
            skipped.append({"line": index + 1, "reason": "too_big"})
            continue
        misread = not policy.amounts_match_digits(text, [amount]) or not policy.digit_amounts(text)
        category = policy.CATEGORY_SEP.join(policy.category_parts(fields["category"]))
        raw_merchant = str(
            getattr(result, "merchant", None) or getattr(result, "payee", None) or ""
        ).strip()[:80]
        merchant = raw_merchant if fields["kind"] in ("free", "refund") else ""
        rows.append(
            fields
            | {
                "line": index + 1,
                "date": stated.isoformat(),
                "category": category,
                "merchant": merchant,
                "raw_text": text,
                "check": misread or result.confidence == "low",
            }
        )
    return rows, skipped, 0


__all__ = [
    "CHOICES",
    "EASTERN",
    "EXCEL_EPOCH",
    "HEADER_SEARCH",
    "MAIN",
    "MAX_COLUMNS",
    "MAX_FILE_BYTES",
    "MAX_ROWS",
    "MAX_SHEET_BYTES",
    "MAX_SMS",
    "MONTHS",
    "OLDEST",
    "PACKAGE",
    "PLAIN_NUMBER",
    "RELATION",
    "SAMPLE_ROWS",
    "SMS_PER_REQUEST",
    "TIME_PART",
    "Unreadable",
    "_column",
    "_decode",
    "_extract_cell_text",
    "_first_sheet",
    "_mapped",
    "_read_csv",
    "_read_xlsx",
    "_text_of",
    "_value_key",
    "_xml",
    "apply_mapping",
    "check_mapping",
    "column_choices",
    "empty_mapping",
    "parse_amount",
    "parse_date",
    "read_sms_pile",
    "read_table",
    "split_header",
    "split_sms",
]
