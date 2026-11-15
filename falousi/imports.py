"""History from other apps: spreadsheets (CSV, .xlsx) and piles of bank SMS. Code reads every value.
A closed model call only proposes which column is which (readers.read_mapping); the owner can change it."""

import csv
import io
import re
import zipfile
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

from falousi import policy
from falousi.core import MAX_SPENDING_PT
from falousi.money import to_pt

MAX_FILE_BYTES = 5_000_000
MAX_ROWS = 2000
MAX_SMS = 500
SMS_PER_REQUEST = 40  # one request stays well under the HTTP front end's 230 s
SAMPLE_ROWS = 20
MAX_COLUMNS = 50
MAX_SHEET_BYTES = 60_000_000  # unpacked, so a zip bomb is refused
HEADER_SEARCH = 30
CHOICES = 12  # a column with at most this many distinct values can be a type column
OLDEST = date(2000, 1, 1)
EXCEL_EPOCH = date(1899, 12, 30)
EASTERN = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
MONTHS = {name: number for number, name in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?")
TIME_PART = re.compile(r"[T\s]+\d{1,2}:\d{2}.*$")
MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RELATION = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
PACKAGE = "{http://schemas.openxmlformats.org/package/2006/relationships}"


class Unreadable(Exception):
    """A file this code can't read. The message is a short code for the screen."""


# Reading a file into cells


def read_table(data):
    """Rows of text cells from a CSV or .xlsx file."""
    if len(data) > MAX_FILE_BYTES:
        raise Unreadable("too_big")
    if data[:2] == b"PK":
        return _read_xlsx(data)
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise Unreadable("xls")
    return _read_csv(data)


def _decode(data):
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", errors="replace")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1256", errors="replace")  # Arabic Windows, what older Excel saves


def _read_csv(data):
    text = _decode(data).replace("\x00", "")
    try:
        dialect = csv.Sniffer().sniff(text[:20_000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text), dialect)]


def _xml(book, name):
    info = book.getinfo(name)
    if info.file_size > MAX_SHEET_BYTES:
        raise Unreadable("too_big")
    raw = book.read(name)
    if b"<!DOCTYPE" in raw[:2000].upper():
        raise Unreadable("file")
    return ElementTree.fromstring(raw)


def _text_of(node):
    """A shared or inline string: its own text or its rich-text runs, not phonetic hints."""
    return "".join(t.text or "" for t in [*node.findall(f"{MAIN}t"), *node.findall(f"{MAIN}r/{MAIN}t")])


def _column(reference):
    letters = re.match(r"[A-Z]+", reference or "")
    index = 0
    for letter in letters.group(0) if letters else "":
        index = index * 26 + ord(letter) - 64
    return index - 1


def _first_sheet(book, names):
    try:
        workbook = _xml(book, "xl/workbook.xml")
        first = workbook.find(f"{MAIN}sheets/{MAIN}sheet").get(RELATION)
        rels = _xml(book, "xl/_rels/workbook.xml.rels")
        target = next(rel.get("Target") for rel in rels.iter(f"{PACKAGE}Relationship") if rel.get("Id") == first)
        name = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        if name in names:
            return name
    except (KeyError, AttributeError, StopIteration):
        pass
    sheets = sorted(name for name in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name))
    if not sheets:
        raise Unreadable("file")
    return sheets[0]


def _read_xlsx(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as book:
            names = set(book.namelist())
            shared = [_text_of(item) for item in _xml(book, "xl/sharedStrings.xml").findall(f"{MAIN}si")] if "xl/sharedStrings.xml" in names else []
            rows = []
            for row in _xml(book, _first_sheet(book, names)).iter(f"{MAIN}row"):
                cells = {}
                for cell in row.findall(f"{MAIN}c"):
                    index = _column(cell.get("r")) if cell.get("r") else len(cells)
                    if not 0 <= index < MAX_COLUMNS:
                        continue
                    kind, value = cell.get("t"), cell.find(f"{MAIN}v")
                    if kind == "inlineStr":
                        text = _text_of(cell.find(f"{MAIN}is")) if cell.find(f"{MAIN}is") is not None else ""
                    elif kind == "s" and value is not None:
                        text = shared[int(value.text)]
                    elif kind == "b" and value is not None:
                        text = "TRUE" if value.text == "1" else "FALSE"
                    else:
                        text = value.text if value is not None and value.text else ""
                    cells[index] = text.strip()
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
            return rows
    except (zipfile.BadZipFile, ElementTree.ParseError, ValueError, IndexError) as error:
        raise Unreadable("file") from error


def split_header(table):
    """The header row, the data rows after it (at most MAX_ROWS, each MAX_COLUMNS wide) and how many rows were cut.
    The header is the first row that fills at least half the widest row, so a statement's title lines are skipped."""
    rows = [row[:MAX_COLUMNS] for row in table if any(cell.strip() for cell in row)]
    filled = [sum(1 for cell in row if cell.strip()) for row in rows[:HEADER_SEARCH]]
    if not filled or max(filled) < 2:
        raise Unreadable("columns")
    at = next(index for index, count in enumerate(filled) if count >= max(2, (max(filled) + 1) // 2))
    header, body = rows[at], rows[at + 1 :]
    width = max(len(row) for row in [header, *body])
    header, *body = [[*row, *[""] * (width - len(row))] for row in [header, *body[:MAX_ROWS]]]
    return header, body, max(0, len(rows) - at - 1 - MAX_ROWS)


def column_choices(body):
    """Each column's distinct values when there are few of them, so the owner can say which mean income."""
    choices = {}
    for index in range(len(body[0]) if body else 0):
        values = sorted({row[index].strip() for row in body if row[index].strip()})
        if 1 < len(values) <= CHOICES:
            choices[index] = values
    return choices


# Values


def parse_amount(value):
    """A signed Decimal from text such as "1,234.50", "(1.234,50)", "١٬٢٥٠", "EGP -50" or "250-". None when it isn't one."""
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
        digits = digits.replace(",", "") if len(parts) > 2 or len(parts[-1]) == 3 else digits.replace(",", ".")
    elif digits.count(".") > 1:
        digits = digits.replace(".", "")
    try:
        amount = Decimal(digits.strip("."))
    except InvalidOperation:
        return None
    return -amount if negative else amount


def parse_date(value, order, today):
    """A date from text in the given part order, an Excel serial number, or month names. None when impossible,
    in the future, or before 2000."""
    text = TIME_PART.sub("", str(value).translate(EASTERN).strip())
    if re.fullmatch(r"\d{5}(\.\d+)?", text):
        stated = EXCEL_EPOCH + timedelta(days=int(float(text)))
        return stated if OLDEST <= stated <= today else None
    words = [part for part in re.findall(r"[A-Za-z]+", text) if part[:3].lower() in MONTHS]
    numbers = [int(part) for part in re.findall(r"\d+", text)]
    try:
        if words and len(numbers) == 2:
            month = MONTHS[words[0][:3].lower()]
            year, day = (numbers[1], numbers[0]) if numbers[1] > 31 or numbers[0] <= 31 else (numbers[0], numbers[1])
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


# Applying a mapping


def empty_mapping():
    from falousi.readers import ColumnMapping

    return ColumnMapping(date=None, date_order="dmy", amount=None, spending_sign="negative", debit=None, credit=None,
                         type=None, income_values=[], transfer_values=[], note=None, category=[], account=None)


def check_mapping(mapping, width):
    """Every index points at a column, a date and some amount are chosen. ValueError otherwise."""
    single = [mapping.date, mapping.amount, mapping.debit, mapping.credit, mapping.type, mapping.note, mapping.account]
    if any(index is not None and not 0 <= index < width for index in [*single, *mapping.category]):
        raise ValueError("column")
    if mapping.date is None or (mapping.amount is None and mapping.debit is None and mapping.credit is None):
        raise ValueError("missing")
    if len(mapping.category) > 3 or len(mapping.income_values) > 50 or len(mapping.transfer_values) > 50:
        raise ValueError("too many")
    return mapping


def _value_key(text):
    return policy.normalize(text) or str(text).strip().casefold()


def apply_mapping(body, mapping, today, accounts, default_account):
    """Rows to import and rows skipped with a reason. `accounts` maps a normalized account name to its key."""
    income = {_value_key(value) for value in mapping.income_values}
    transfer = {_value_key(value) for value in mapping.transfer_values}
    rows, skipped = [], []
    for line, cells in enumerate(body, start=1):
        if any(cell.strip() for cell in cells):
            row = _mapped(cells, mapping, income, transfer, today, accounts, default_account)
            if isinstance(row, str):
                skipped.append({"line": line, "reason": row})
            else:
                rows.append({"line": line} | row)
    return rows, skipped


def _mapped(cells, mapping, income, transfer, today, accounts, default_account):
    """One row's entry, or the reason it is skipped."""
    day = parse_date(cells[mapping.date], mapping.date_order, today)
    if not day:
        return "date"
    type_value = _value_key(cells[mapping.type]) if mapping.type is not None else ""
    if type_value and type_value in transfer:
        return "transfer"
    if mapping.amount is not None:
        amount = parse_amount(cells[mapping.amount])
        if amount is None:
            return "amount"
        if mapping.type is not None and income:
            kind = "income" if type_value in income else "free"
        else:
            kind = "free" if (amount < 0) == (mapping.spending_sign == "negative") else "income"
    else:
        out = parse_amount(cells[mapping.debit]) if mapping.debit is not None else None
        came = parse_amount(cells[mapping.credit]) if mapping.credit is not None else None
        kind, amount = ("free", out) if out else ("income", came)
        if amount is None:
            return "amount"
    pt = to_pt(abs(amount))
    if pt == 0:
        return "amount"
    if pt > (MAX_SPENDING_PT if kind == "free" else policy.MAX_STORED_PT):
        return "too_big"
    category = policy.CATEGORY_SEP.join(cells[index] for index in mapping.category if cells[index].strip())
    account = accounts.get(_value_key(cells[mapping.account])) if mapping.account is not None else None
    return {
        "date": day.isoformat(),
        "amount_pt": pt,
        "kind": kind,
        "note": cells[mapping.note].strip()[:80] if mapping.note is not None else "",
        "category": policy.CATEGORY_SEP.join(policy.category_parts(category)) if kind == "free" else "",
        "account": account or default_account,
        "to_account": "",
        "raw_text": "",
    }


# SMS piles


def split_sms(text):
    """Messages separated by blank lines, or one per line when there are no blank lines. Exact repeats are dropped."""
    text = (text or "").replace("\r\n", "\n").strip()
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    if len(blocks) == 1:
        blocks = [line.strip() for line in text.split("\n") if line.strip()]
    unique = list(dict.fromkeys(blocks))
    return unique, len(blocks) - len(unique)


def read_sms_pile(core, texts, read, today, over_cap):
    """Reads each message with the closed SMS reader, in order, until the AI cap is reached.
    Returns rows to import, skipped messages with a reason, and how many were left unread."""
    rows, skipped = [], []
    for index, text in enumerate(texts):
        if over_cap():
            return rows, skipped, len(texts) - index
        result = read(text)
        fields = core.sms_fields(result)
        if isinstance(fields, str):
            skipped.append({"line": index + 1, "reason": "transfer" if result.kind == "money" else "not_money"})
            continue
        stated = policy.stated_date(result.day, result.month, result.year, today)
        if not stated or not OLDEST <= stated <= today:
            skipped.append({"line": index + 1, "reason": "date"})
            continue
        amount = fields["amount_pt"]
        if amount > (MAX_SPENDING_PT if fields["kind"] in ("free", "refund") else policy.MAX_STORED_PT):
            skipped.append({"line": index + 1, "reason": "too_big"})
            continue
        misread = not policy.amounts_match_digits(text, [amount]) or not policy.digit_amounts(text)
        category = policy.CATEGORY_SEP.join(policy.category_parts(fields["category"]))
        rows.append(fields | {"line": index + 1, "date": stated.isoformat(), "category": category, "raw_text": text,
                              "check": misread or result.confidence == "low"})
    return rows, skipped, 0
