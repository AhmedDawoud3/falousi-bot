"""Spreadsheet (.csv and .xlsx) decoding and XML table extraction helpers."""

from __future__ import annotations

import csv
import io
import re
import sys
import zipfile
from collections.abc import Sequence
from xml.etree import ElementTree

MAX_FILE_BYTES = 5_000_000
MAX_ROWS = 2000
MAX_COLUMNS = 50
MAX_SHEET_BYTES = 60_000_000
HEADER_SEARCH = 30
CHOICES = 12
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
    max_rows = getattr(sys.modules.get("falousi.capture.imports"), "MAX_ROWS", MAX_ROWS)
    rows = [list(row[:MAX_COLUMNS]) for row in table if any(cell.strip() for cell in row)]
    filled = [sum(1 for cell in row if cell.strip()) for row in rows[:HEADER_SEARCH]]
    if not filled or max(filled) < 2:
        raise Unreadable("columns")
    at = next(
        index for index, count in enumerate(filled) if count >= max(2, (max(filled) + 1) // 2)
    )
    header, body = rows[at], rows[at + 1 :]
    width = max(len(row) for row in [header, *body])
    padded = [[*row, *[""] * (width - len(row))] for row in [header, *body[:max_rows]]]
    return padded[0], padded[1:], max(0, len(rows) - at - 1 - max_rows)


def column_choices(body: Sequence[Sequence[str]]) -> dict[int, list[str]]:
    choices: dict[int, list[str]] = {}
    for index in range(len(body[0]) if body else 0):
        values = sorted({row[index].strip() for row in body if row[index].strip()})
        if 1 < len(values) <= CHOICES:
            choices[index] = values
    return choices
