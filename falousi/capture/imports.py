"""Tabular spreadsheet (.csv / .xlsx) and bank SMS pile imports."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from xml.etree import ElementTree

from falousi.capture.schemas import ColumnMapping
from falousi.core import MAX_SPENDING_PT
from falousi.domain import policy
from falousi.domain.money import to_pt

MAX_FILE_BYTES = 5_000_000
MAX_ROWS = 2000
MAX_SMS = 500
SMS_PER_REQUEST = 40
SAMPLE_ROWS = 20
MAX_COLUMNS = 50
MAX_SHEET_BYTES = 60_000_000
HEADER_SEARCH = 30
CHOICES = 12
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
MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RELATION = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
PACKAGE = "{http://schemas.openxmlformats.org/package/2006/relationships}"


class Unreadable(Exception):
    """A file this code can't read; message is a short screen error code."""


def read_table(data: bytes) -> list[list[str]]:
    """Read rows of text cells from a CSV or .xlsx file."""
    if len(data) > MAX_FILE_BYTES:
        raise Unreadable("too_big")
    if data[:2] == b"PK":
        return _read_xlsx(data)
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise Unreadable("xls")
    return _read_csv(data)


def _decode(data: bytes) -> str:
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", errors="replace")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1256", errors="replace")


def _read_csv(data: bytes) -> list[list[str]]:
    text = _decode(data).replace("\x00", "")
    try:
        dialect = csv.Sniffer().sniff(text[:20_000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text), dialect)]


def _xml(book: zipfile.ZipFile, name: str) -> ElementTree.Element:
    info = book.getinfo(name)
    if info.file_size > MAX_SHEET_BYTES:
        raise Unreadable("too_big")
    raw = book.read(name)
    if b"<!DOCTYPE" in raw[:2000].upper():
        raise Unreadable("file")
    return ElementTree.fromstring(raw)


def _text_of(node: ElementTree.Element) -> str:
    return "".join(
        t.text or "" for t in [*node.findall(f"{MAIN}t"), *node.findall(f"{MAIN}r/{MAIN}t")]
    )


def _column(reference: str | None) -> int:
    letters = re.match(r"[A-Z]+", reference or "")
    index = 0
    for letter in letters.group(0) if letters else "":
        index = index * 26 + ord(letter) - 64
    return index - 1


def _first_sheet(book: zipfile.ZipFile, names: set[str]) -> str:
    try:
        workbook = _xml(book, "xl/workbook.xml")
        sheet_node = workbook.find(f"{MAIN}sheets/{MAIN}sheet")
        first = sheet_node.get(RELATION) if sheet_node is not None else None
        rels = _xml(book, "xl/_rels/workbook.xml.rels")
        target = next(
            rel.get("Target")
            for rel in rels.iter(f"{PACKAGE}Relationship")
            if rel.get("Id") == first
        )
        if target:
            name = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
            if name in names:
                return name
    except (KeyError, AttributeError, StopIteration):
        pass
    sheets = sorted(name for name in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name))
    if not sheets:
        raise Unreadable("file")
    return sheets[0]


def _extract_cell_text(cell: ElementTree.Element, shared: list[str]) -> str:
    kind, value = cell.get("t"), cell.find(f"{MAIN}v")
    if kind == "inlineStr":
        inline = cell.find(f"{MAIN}is")
        return _text_of(inline) if inline is not None else ""
    if kind == "s" and value is not None and value.text is not None:
        return shared[int(value.text)]
    if kind == "b" and value is not None:
        return "TRUE" if value.text == "1" else "FALSE"
    return value.text if value is not None and value.text else ""


def _read_xlsx(data: bytes) -> list[list[str]]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as book:
            names = set(book.namelist())
            shared = (
                [_text_of(item) for item in _xml(book, "xl/sharedStrings.xml").findall(f"{MAIN}si")]
                if "xl/sharedStrings.xml" in names
                else []
            )
            rows: list[list[str]] = []
            for row in _xml(book, _first_sheet(book, names)).iter(f"{MAIN}row"):
                cells: dict[int, str] = {}
                for cell in row.findall(f"{MAIN}c"):
                    ref = cell.get("r")
                    index = _column(ref) if ref else len(cells)
                    if 0 <= index < MAX_COLUMNS:
                        cells[index] = _extract_cell_text(cell, shared).strip()
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
            return rows
    except (zipfile.BadZipFile, ElementTree.ParseError, ValueError, IndexError) as error:
        raise Unreadable("file") from error


def split_header(table: Sequence[Sequence[str]]) -> tuple[list[str], list[list[str]], int]:
    """Identify header row and normalize body width."""
    rows = [list(row[:MAX_COLUMNS]) for row in table if any(cell.strip() for cell in row)]
    filled = [sum(1 for cell in row if cell.strip()) for row in rows[:HEADER_SEARCH]]
    if not filled or max(filled) < 2:
        raise Unreadable("columns")
    at = next(
        index for index, count in enumerate(filled) if count >= max(2, (max(filled) + 1) // 2)
    )
    header, body = rows[at], rows[at + 1 :]
    width = max(len(row) for row in [header, *body])
    padded = [[*row, *[""] * (width - len(row))] for row in [header, *body[:MAX_ROWS]]]
    return padded[0], padded[1:], max(0, len(rows) - at - 1 - MAX_ROWS)


def column_choices(body: Sequence[Sequence[str]]) -> dict[int, list[str]]:
    choices: dict[int, list[str]] = {}
    for index in range(len(body[0]) if body else 0):
        values = sorted({row[index].strip() for row in body if row[index].strip()})
        if 1 < len(values) <= CHOICES:
            choices[index] = values
    return choices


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
        rows.append(
            fields
            | {
                "line": index + 1,
                "date": stated.isoformat(),
                "category": category,
                "raw_text": text,
                "check": misread or result.confidence == "low",
            }
        )
    return rows, skipped, 0
