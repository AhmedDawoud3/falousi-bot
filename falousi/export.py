"""CSV export and whole-store backup (SPEC sections 6 and 14)."""

import csv
import io
import json

from falousi.dates import local_time
from falousi.money import csv_amount
from falousi.policy import my_share, shares_of
from falousi.store import PARTITIONS

COLUMNS = (
    "id",
    "date",
    "time_cairo",
    "amount_egp",
    "note",
    "raw_text",
    "source",
    "kind",
    "category",
    "account",
    "estimated",
    "my_share_egp",
    "people",
)


def transactions_csv(rows):
    """UTF-8 with BOM so Excel shows Arabic. New columns are only ever appended."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(COLUMNS)
    for row in sorted(rows, key=lambda row: row["created_utc"]):
        people = ";".join(f"{share['person']}:{csv_amount(share['pt'])}" for share in shares_of(row))
        fields = row | {
            "time_cairo": local_time(row["created_utc"]),
            "amount_egp": csv_amount(row["amount_pt"]),
            "my_share_egp": csv_amount(my_share(row)),
            "people": people,
        }
        writer.writerow(fields.get(column, "") for column in COLUMNS)
    return ("﻿" + buffer.getvalue()).encode("utf-8")


def dump(store):
    return json.dumps({table: store.rows(table) for table in PARTITIONS}, ensure_ascii=False).encode("utf-8")


def is_empty(store):
    return not any(store.rows(table) for table in PARTITIONS)


def restore(store, data):
    for table, rows in json.loads(data).items():
        for row in rows:
            store.tables[table].upsert_entity(row, mode="replace")
