"""Table partitions, key helpers, transaction row construction, and batch cleanup."""

from __future__ import annotations

import contextlib
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from functools import lru_cache
from typing import Any

from azure.core.exceptions import ResourceNotFoundError

from falousi.domain import dates

_read_timing: ContextVar[list[int] | None] = ContextVar("store_read_timing", default=None)


@lru_cache(maxsize=1)
def default_azure_credential() -> Any:
    """Return a cached DefaultAzureCredential instance, importing azure.identity lazily."""
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential()


@contextmanager
def timing_reads() -> Generator[list[int]]:
    """Record `[calls, elapsed_ns]` for `Store.rows` calls inside this block."""
    counts = [0, 0]
    token = _read_timing.set(counts)
    try:
        yield counts
    finally:
        _read_timing.reset(token)


PARTITIONS = {
    "transactions": "t",
    "accounts": "a",
    "trades": "tr",
    "valuations": "v",
    "goals": "g",
    "plans": "pl",
    "paths": "p",
    "categories": "c",
    "people": "pe",
    "agentruns": "r",
    "audit": "au",
    "proposals": "pr",
    "agentnotes": "n",
    "state": "s",
    "chat": "ch",
    "allocations": "al",
    "lessons": "le",
    "merchants": "m",
    "prices": "px",
    "catrules": "cr",
    "memories": "mem",
}
SHARED_MERCHANTS_PK = "mc"
BATCH = 100
TABLE_CACHE_SECONDS = 600
CACHED_TABLES = frozenset(
    {"accounts", "categories", "merchants", "prices", "valuations", "catrules", "memories"}
)


def partition_for(user_id: str, table: str) -> str:
    """Resolve Table Storage `PartitionKey` for `user_id` (`owner` keeps legacy keys)."""
    base = PARTITIONS[table]
    if table == "prices" or not user_id or user_id == "owner":
        return base
    return f"u:{user_id}:{base}"


def time_key(epoch_ms: int, short_id: str) -> str:
    """Reverse-chronological Table Storage RowKey."""
    return f"{10**13 - epoch_ms:013d}-{short_id}"


TRANSACTION_DEFAULTS: dict[str, Any] = {
    "time": "",
    "shares": "",
    "category": "",
    "category_source": "",
    "category_id": "",
    "category_confidence": 0.0,
    "category_reason": "",
    "category_rule_id": "",
    "category_needs_review": False,
    "category_ai_original_id": "",
    "merchant": "",
    "merchant_key": "",
    "merchant_id": "",
    "note": "",
    "raw_note": "",
    "raw_text": "",
    "to_account": "",
    "goal_id": "",
    "refund_of": "",
    "estimated": False,
    "group_id": "",
    "guess": "",
    "agent_run_id": "",
    "deleted": False,
    "sms_matched": False,
    "sms_ref": "",
    "reimbursed_by": "",
    "reimbursed_of": "",
    "memory_rule_id": "",
    "memory_source": "",
    "memory_reason": "",
    "memory_fields": "",
    "memory_confidence": 0.0,
    "memory_suggestion": "",
    "enrich_trace": "",
}


def transaction_row(now: datetime, short_id: str, offset: int = 0, **fields: Any) -> dict[str, Any]:
    """Build a complete transaction row entity ready for insertion."""
    key = time_key(dates.epoch_ms(now) + offset, short_id)
    return (
        TRANSACTION_DEFAULTS
        | {
            "RowKey": key,
            "id": short_id,
            "created_utc": now.isoformat(),
            "time": dates.local_time(now.isoformat()),
        }
        | fields
    )


def _delete_keys_in_partition(table_client: Any, partition: str, keys: list[str]) -> None:
    batch = [("delete", {"PartitionKey": partition, "RowKey": key}) for key in keys]
    for start in range(0, len(batch), BATCH):
        chunk = batch[start : start + BATCH]
        try:
            table_client.submit_transaction(chunk)
        except ResourceNotFoundError:
            for _, entity in chunk:
                with contextlib.suppress(ResourceNotFoundError):
                    table_client.delete_entity(entity["PartitionKey"], entity["RowKey"])


def delete_partition_entities(table_client: Any, partition: str) -> None:
    """Delete every entity in a single `partition` of `table_client` in batches."""
    keys = [
        row["RowKey"]
        for row in table_client.query_entities(f"PartitionKey eq '{partition}'", select=["RowKey"])
    ]
    _delete_keys_in_partition(table_client, partition, keys)


def delete_all_entities(table_client: Any) -> None:
    """Delete every entity in a TableClient in batches of up to BATCH per partition."""
    by_partition: dict[str, list[str]] = {}
    for row in table_client.list_entities(select=["PartitionKey", "RowKey"]):
        by_partition.setdefault(row["PartitionKey"], []).append(row["RowKey"])
    for partition, keys in by_partition.items():
        _delete_keys_in_partition(table_client, partition, keys)
