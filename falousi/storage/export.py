"""CSV export and whole-store backup (SPEC sections 6 and 14)."""

from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import io
import json
import os
import re
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from azure.data.tables import EdmType, EntityProperty

from falousi.domain.dates import local_time
from falousi.domain.money import csv_amount
from falousi.domain.policy import my_share, shares_of
from falousi.storage.store import BATCH, PARTITIONS

MAX_BACKUP_BYTES = 45 * 1024 * 1024
MAX_UNPACKED_BACKUP_BYTES = 100 * 1024 * 1024
SYSTEM_FIELDS = frozenset({"Timestamp", "etag"})
_SECRET_KEY_RE = re.compile(r"(_KEY$|_SECRET$|TOKEN|PASSWORD|HASH|CONNECTION)", re.IGNORECASE)
SETTINGS_ALLOWLIST = (
    "ALLOWED_CHAT_ID",
    "WEB_BASE_URL",
    "FOUNDRY_BASE_URL",
    "PARSE_DEPLOYMENT",
    "ANALYSIS_DEPLOYMENT",
    "VISION_DEPLOYMENT",
    "TRANSLATE_DEPLOYMENT",
    "THNDR_READER_ENABLED",
    "MONTHLY_FREE_BUDGET_DEFAULT",
    "CONFIRM_AMOUNT_THRESHOLD",
    "MAX_VOICE_SECONDS",
    "DAILY_VOICE_LIMIT",
    "AI_MONTHLY_CAP_USD",
    "AGENT_MAX_STEPS",
    "AGENT_EVERY_N_ENTRIES",
    "AGENT_MAX_MESSAGES_PER_DAY",
    "AGENT_REASONING_EFFORT",
    "TIMEZONE",
    "TABLES_ACCOUNT_URL",
)


class BackupError(ValueError):
    """Raised when a backup payload is malformed, tampered, or cannot be restored."""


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
    "merchant",
)


def transactions_csv(rows: list[dict[str, Any]]) -> bytes:
    """UTF-8 with BOM so Excel shows Arabic. New columns are only ever appended."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(COLUMNS)
    for row in sorted(rows, key=lambda row: row["created_utc"]):
        people = ";".join(
            f"{share['person']}:{csv_amount(share['pt'])}" for share in shares_of(row)
        )
        fields = row | {
            "time_cairo": local_time(row["created_utc"]),
            "amount_egp": csv_amount(row["amount_pt"]),
            "my_share_egp": csv_amount(my_share(row)),
            "people": people,
        }
        writer.writerow(fields.get(column, "") for column in COLUMNS)
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def _iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def _encode_value(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, EntityProperty):
        edm = str(value.edm_type)
        if edm == str(EdmType.INT64):
            return {"_t": "Int64", "v": str(value.value)}
        if edm == str(EdmType.DATETIME):
            return {"_t": "DateTime", "v": _iso_utc(value.value)}
        if edm == str(EdmType.BINARY):
            return {"_t": "Binary", "v": base64.b64encode(value.value).decode("ascii")}
        if edm == str(EdmType.GUID):
            return {"_t": "Guid", "v": str(value.value)}
        return _encode_value(value.value)
    if isinstance(value, datetime):
        return {"_t": "DateTime", "v": _iso_utc(value)}
    if isinstance(value, bytes):
        return {"_t": "Binary", "v": base64.b64encode(value).decode("ascii")}
    if isinstance(value, uuid.UUID):
        return {"_t": "Guid", "v": str(value)}
    if isinstance(value, int):
        if value >= 2**31 or value < -(2**31):
            return {"_t": "Int64", "v": str(value)}
        return value
    if isinstance(value, (str, float)):
        return value
    raise BackupError(f"unsupported property type: {type(value).__name__}")


def _decode_value(value: Any) -> Any:
    if isinstance(value, dict):
        tag = value.get("_t")
        raw = value.get("v")
        if set(value) != {"_t", "v"} or not isinstance(raw, str):
            raise BackupError("invalid typed property")
        try:
            if tag == "Int64":
                return EntityProperty(int(raw), EdmType.INT64)
            if tag == "DateTime":
                dt = datetime.fromisoformat(raw)
                return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt
            if tag == "Binary":
                return base64.b64decode(raw.encode("ascii"), validate=True)
            if tag == "Guid":
                return uuid.UUID(raw)
        except (ValueError, TypeError) as error:
            raise BackupError(f"invalid {tag} value") from error
        raise BackupError(f"unknown property type: {tag}")
    if isinstance(value, (str, bool, int, float)) or value is None:
        return value
    raise BackupError("invalid property value")


def _encode_row(row: dict[str, Any]) -> dict[str, Any]:
    return {key: _encode_value(val) for key, val in row.items() if key not in SYSTEM_FIELDS}


def _decode_row(table: str, row: Any) -> dict[str, Any]:
    if not isinstance(row, dict) or not isinstance(row.get("RowKey"), str) or not row["RowKey"]:
        raise BackupError(f"invalid row in {table}")
    decoded = {key: _decode_value(val) for key, val in row.items() if key not in SYSTEM_FIELDS}
    decoded["PartitionKey"] = PARTITIONS[table]
    return decoded


def _canonical_json(tables: dict[str, Any]) -> bytes:
    return json.dumps(tables, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def exported_settings(
    env: Mapping[str, str] | None = None,
    allowlist: Sequence[str] = SETTINGS_ALLOWLIST,
) -> dict[str, str]:
    """Non-secret settings snapshot; secret-pattern keys are dropped even if allowlisted."""
    source = os.environ if env is None else env
    return {
        key: str(source[key])
        for key in allowlist
        if key in source and source[key] != "" and not _SECRET_KEY_RE.search(key)
    }


def dump(store: Any, app_version: str | None = None, now: datetime | None = None) -> bytes:
    """Export all tables and safe settings as gzipped v2 backup JSON."""
    store.bust_cache()
    tables = {
        table: sorted(
            (_encode_row(row) for row in store.rows(table)),
            key=lambda row: str(row.get("RowKey", "")),
        )
        for table in PARTITIONS
    }
    payload = {
        "format": "falousi-backup",
        "version": 2,
        "created_utc": (now or datetime.now(UTC)).isoformat(),
        "app_version": os.environ.get("APP_VERSION", "") if app_version is None else app_version,
        "tables": tables,
        "counts": {table: len(rows) for table, rows in tables.items()},
        "sha256": hashlib.sha256(_canonical_json(tables)).hexdigest(),
        "settings": exported_settings(),
    }
    return gzip.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"), mtime=0)


def is_empty(store: Any) -> bool:
    """Return True if no tracked table contains any entities."""
    return not any(store.has_rows(table) for table in PARTITIONS)


def parse_backup(data: bytes | bytearray) -> dict[str, Any]:
    """Validate and decode a v1 JSON or v2 gzipped-JSON backup without touching storage."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise BackupError("empty backup")
    raw_bytes = bytes(data)
    if raw_bytes[:2] == b"\x1f\x8b":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw_bytes)) as gz:
                raw_bytes = gz.read(MAX_UNPACKED_BACKUP_BYTES + 1)
        except (OSError, EOFError) as error:
            raise BackupError("corrupt gzip backup") from error
        if len(raw_bytes) > MAX_UNPACKED_BACKUP_BYTES:
            raise BackupError("backup exceeds maximum unpacked size")
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BackupError("invalid json backup") from error
    if not isinstance(parsed, dict) or not parsed:
        raise BackupError("backup root must be an object")

    if "format" in parsed or "version" in parsed:
        if parsed.get("format") != "falousi-backup" or parsed.get("version") != 2:
            raise BackupError("unsupported backup format or version")
        tables = parsed.get("tables")
        counts = parsed.get("counts")
        digest = parsed.get("sha256")
        if (
            not isinstance(tables, dict)
            or not isinstance(counts, dict)
            or not isinstance(digest, str)
        ):
            raise BackupError("missing backup envelope fields")
        unknown = [table for table in tables if table not in PARTITIONS]
        if unknown:
            raise BackupError(f"unknown tables: {', '.join(unknown)}")
        actual_counts: dict[str, int] = {}
        for table, rows in tables.items():
            if not isinstance(rows, list):
                raise BackupError(f"invalid table list: {table}")
            actual_counts[table] = len(rows)
        if counts != actual_counts:
            raise BackupError("backup counts mismatch")
        if hashlib.sha256(_canonical_json(tables)).hexdigest() != digest:
            raise BackupError("backup checksum mismatch")
        decoded = {
            table: [_decode_row(table, row) for row in rows] for table, rows in tables.items()
        }
        raw_settings = parsed.get("settings") or {}
        if not isinstance(raw_settings, dict):
            raise BackupError("invalid settings field")
        safe_settings = {
            str(k): str(v)
            for k, v in raw_settings.items()
            if isinstance(k, str) and not _SECRET_KEY_RE.search(k)
        }
        return {
            "version": 2,
            "app_version": str(parsed.get("app_version") or ""),
            "tables": decoded,
            "counts": {table: len(decoded.get(table, [])) for table in PARTITIONS},
            "settings": safe_settings,
        }

    unknown = [table for table in parsed if table not in PARTITIONS]
    if unknown:
        raise BackupError(f"unknown tables: {', '.join(unknown)}")
    decoded = {}
    for table, rows in parsed.items():
        if not isinstance(rows, list):
            raise BackupError(f"invalid table list: {table}")
        decoded[table] = [_decode_row(table, row) for row in rows]
    return {
        "version": 1,
        "app_version": "",
        "tables": decoded,
        "counts": {table: len(decoded.get(table, [])) for table in PARTITIONS},
        "settings": {},
    }


def restore(store: Any, data: bytes | bytearray, *, force: bool = False) -> dict[str, Any]:
    """Restore a parsed v1/v2 backup into Table Storage."""
    parsed = parse_backup(data)
    if not force and not is_empty(store):
        raise BackupError("storage is not empty")
    for table, rows in parsed["tables"].items():
        if not rows:
            continue
        batch = [("upsert", row, {"mode": "replace"}) for row in rows]
        for start in range(0, len(batch), BATCH):
            store.tables[table].submit_transaction(batch[start : start + BATCH])
        store.bust_cache(table)
    return {
        "version": parsed["version"],
        "app_version": parsed["app_version"],
        "counts": parsed["counts"],
        "settings": parsed["settings"],
    }
