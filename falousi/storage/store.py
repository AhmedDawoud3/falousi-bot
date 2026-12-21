"""Table Storage access with per-user partition isolation and shared merchant/price catalog."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from contextlib import suppress
from itertools import islice
from typing import Any

from azure.core import MatchConditions
from azure.core.exceptions import (
    ResourceExistsError,
    ResourceModifiedError,
    ResourceNotFoundError,
)
from azure.data.tables import TableServiceClient, UpdateMode

from falousi import trace
from falousi.storage.friends import FRIENDS_TABLE
from falousi.storage.tables import (
    BATCH,
    CACHED_TABLES,
    PARTITIONS,
    SHARED_MERCHANTS_PK,
    TABLE_CACHE_SECONDS,
    TRANSACTION_DEFAULTS,
    _read_timing,
    delete_all_entities,
    delete_partition_entities,
    partition_for,
    time_key,
    timing_reads,
    transaction_row,
)
from falousi.storage.users import USERS_TABLE

OPTIONAL_TABLES = frozenset({"catrules", "memories"})

__all__ = [
    "BATCH",
    "CACHED_TABLES",
    "PARTITIONS",
    "SHARED_MERCHANTS_PK",
    "TABLE_CACHE_SECONDS",
    "TRANSACTION_DEFAULTS",
    "Store",
    "connect",
    "delete_all_entities",
    "delete_partition_entities",
    "partition_for",
    "time_key",
    "timing_reads",
    "transaction_row",
]


def connect(user_id: str = "owner") -> Store:
    """Create a Store backed by TABLES_CONNECTION or Managed Identity."""
    connection = os.environ.get("TABLES_CONNECTION")
    if connection:
        return Store(TableServiceClient.from_connection_string(connection), user_id=user_id)
    from azure.identity import DefaultAzureCredential

    return Store(
        TableServiceClient(os.environ["TABLES_ACCOUNT_URL"], credential=DefaultAzureCredential()),
        user_id=user_id,
    )


def _catalog_entry(row: dict[str, Any]) -> dict[str, Any] | None:
    name = str(row.get("name") or "").strip()
    key = str(row.get("RowKey") or "").strip()
    if not key or not name:
        return None
    return {
        "RowKey": key,
        "name": name,
        "name_en": str(row.get("name_en") or "").strip(),
        "name_ar": str(row.get("name_ar") or "").strip(),
        "aliases": str(row.get("aliases") or "[]"),
        "store_type": str(row.get("store_type") or ""),
    }


def _merge_alias_json(existing_raw: Any, incoming_raw: Any) -> str:
    merged: list[str] = []
    for raw in (existing_raw, incoming_raw):
        try:
            items = json.loads(raw) if isinstance(raw, str) else (raw or [])
        except (TypeError, ValueError):
            items = []
        if isinstance(items, list):
            for item in items:
                val = str(item or "").strip()
                if val and val not in merged:
                    merged.append(val)
    return json.dumps(merged, ensure_ascii=False)


class Store:
    """Azure Table Storage wrapper scoped to `user_id` with reference-table caching."""

    def __init__(
        self,
        service: Any,
        user_id: str = "owner",
        tables: dict[str, Any] | None = None,
    ) -> None:
        self.service = service
        self.user_id = user_id or "owner"
        self.tables = (
            tables
            if tables is not None
            else {name: service.get_table_client(name) for name in PARTITIONS}
        )
        self._table_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._write_version = 0

    def for_user(self, user_id: str) -> Store:
        """Return a partition-isolated Store sharing the underlying TableClient connections."""
        target = user_id or "owner"
        if target == self.user_id:
            return self
        return Store(self.service, user_id=target, tables=self.tables)

    def partition_key(self, table: str) -> str:
        """Return the active `PartitionKey` for `table`."""
        return partition_for(self.user_id, table)

    def _filter(self, table: str, where: str | None = None) -> str:
        pk = self.partition_key(table)
        return f"PartitionKey eq '{pk}' and ({where})" if where else f"PartitionKey eq '{pk}'"

    def bust_cache(self, table: str | None = None) -> None:
        """Drop per-instance cached rows for one table or all cached tables after a write."""
        self._write_version += 1
        if table is None:
            self._table_cache.clear()
        else:
            self._table_cache.pop(table, None)

    def create_tables(self) -> None:
        """Create all ledger, user, and friends tables locally when using Azurite."""
        for name in (*PARTITIONS, USERS_TABLE, FRIENDS_TABLE):
            self.service.create_table_if_not_exists(name)

    def _noticed(self, table: str, row: str, after: dict[str, Any] | None) -> None:
        if table != "transactions" or not trace.current_id() or trace.is_system_write():
            return
        before = self.get(table, row)
        if before and before.get("trace"):
            trace.mark(
                before["trace"],
                "corrected",
                {
                    "row": row,
                    "action": "delete" if after is None else "edit",
                    "by": trace.current_id(),
                    "before": dict(before),
                    "after": after,
                },
            )

    def _sync_shared_merchant(
        self, row: str, fields: dict[str, Any], *, replace_aliases: bool = False
    ) -> None:
        sync_keys = ("name", "name_en", "name_ar", "aliases", "store_type")
        if not any(fields.get(k) for k in sync_keys) and not (
            replace_aliases and "aliases" in fields
        ):
            return
        try:
            cur = dict(self.tables["merchants"].get_entity(SHARED_MERCHANTS_PK, row))
        except ResourceNotFoundError:
            cur = {}
        name = str(fields.get("name") or cur.get("name") or "").strip()
        if not name:
            return
        aliases = (
            _merge_alias_json(None, fields["aliases"])
            if replace_aliases and "aliases" in fields
            else _merge_alias_json(cur.get("aliases"), fields.get("aliases"))
        )
        shared = {
            "PartitionKey": SHARED_MERCHANTS_PK,
            "RowKey": row,
            "name": name,
            "name_en": str(fields.get("name_en") or cur.get("name_en") or "").strip(),
            "name_ar": str(fields.get("name_ar") or cur.get("name_ar") or "").strip(),
            "aliases": aliases,
            "store_type": str(fields.get("store_type") or cur.get("store_type") or ""),
        }
        self.tables["merchants"].upsert_entity(shared)

    def delete_shared_merchant(self, row: str) -> None:
        """Delete a row from the shared merchant catalog if present."""
        with suppress(ResourceNotFoundError):
            self.tables["merchants"].delete_entity(SHARED_MERCHANTS_PK, row)

    def shared_merchants(self) -> list[dict[str, Any]]:
        """Read shared merchant facts (`name`, `name_en`, `name_ar`, `aliases`, `store_type`)."""
        by_key: dict[str, dict[str, Any]] = {}
        for pk in ("m", SHARED_MERCHANTS_PK):
            for raw in self.tables["merchants"].query_entities(f"PartitionKey eq '{pk}'"):
                clean = _catalog_entry(raw)
                if clean:
                    by_key[clean["RowKey"]] = clean
        return list(by_key.values())

    def get(self, table: str, row: str) -> dict[str, Any] | None:
        try:
            return self.tables[table].get_entity(self.partition_key(table), row)
        except ResourceNotFoundError:
            return None

    def _with_table(self, table: str, fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except ResourceNotFoundError:
            if table not in OPTIONAL_TABLES:
                raise
            self.service.create_table_if_not_exists(table)
            return fn()

    def merge(
        self, table: str, row: str, fields: dict[str, Any], *, replace_aliases: bool = False
    ) -> None:
        trace.write(table, row, "merge", fields)
        self._noticed(table, row, fields)
        pk = self.partition_key(table)
        self._with_table(
            table,
            lambda: self.tables[table].upsert_entity({"PartitionKey": pk, "RowKey": row} | fields),
        )
        if table == "merchants":
            self._sync_shared_merchant(row, fields, replace_aliases=replace_aliases)
        self.bust_cache(table)

    def put(
        self, table: str, row: str, fields: dict[str, Any], *, replace_aliases: bool = False
    ) -> None:
        trace.write(table, row, "put", fields)
        pk = self.partition_key(table)
        self._with_table(
            table,
            lambda: self.tables[table].upsert_entity(
                {"PartitionKey": pk, "RowKey": row} | fields, mode="replace"
            ),
        )
        if table == "merchants":
            self._sync_shared_merchant(row, fields, replace_aliases=replace_aliases)
        self.bust_cache(table)

    def change(
        self,
        table: str,
        row: str,
        update: Callable[[dict[str, Any]], dict[str, Any] | None],
    ) -> dict[str, Any] | None:
        """Optimistic CAS read-modify-write loop with ETag retry."""
        pk = self.partition_key(table)
        while True:
            try:
                current = self.tables[table].get_entity(pk, row)
            except ResourceNotFoundError:
                current = None
            fields = update(dict(current) if current else {})
            if fields is None:
                return None
            entity = {"PartitionKey": pk, "RowKey": row} | fields
            try:
                if current is None:
                    self.tables[table].create_entity(entity)
                else:
                    self.tables[table].update_entity(
                        entity,
                        mode=UpdateMode.MERGE,
                        etag=current.metadata["etag"],
                        match_condition=MatchConditions.IfNotModified,
                    )
            except (ResourceExistsError, ResourceModifiedError):
                continue
            self.bust_cache(table)
            trace.write(table, row, "merge", fields)
            return fields

    def delete(self, table: str, row: str) -> None:
        trace.write(table, row, "delete")
        self._noticed(table, row, None)
        try:
            self.tables[table].delete_entity(self.partition_key(table), row)
        except ResourceNotFoundError:
            if table not in OPTIONAL_TABLES:
                raise
        self.bust_cache(table)

    def rows(self, table: str, where: str | None = None) -> list[dict[str, Any]]:
        if not where and table in CACHED_TABLES:
            cached = self._table_cache.get(table)
            if cached and time.monotonic() - cached[0] < TABLE_CACHE_SECONDS:
                return [dict(row) for row in cached[1]]
        timing = _read_timing.get()
        started = time.perf_counter_ns() if timing is not None else 0
        try:
            result = list(self.tables[table].query_entities(self._filter(table, where)))
        except ResourceNotFoundError:
            if table not in OPTIONAL_TABLES:
                raise
            result = []
        finally:
            if timing is not None:
                timing[0] += 1
                timing[1] += time.perf_counter_ns() - started
        if not where and table in CACHED_TABLES:
            self._table_cache[table] = (time.monotonic(), [dict(row) for row in result])
        return result

    def has_rows(
        self, table: str, predicate: Callable[[dict[str, Any]], bool] | None = None
    ) -> bool:
        """True when this user's partition in `table` holds at least one matching entity."""
        timing = _read_timing.get()
        started = time.perf_counter_ns() if timing is not None else 0
        query = self._filter(table)
        try:
            if predicate is None:
                return (
                    next(
                        iter(
                            self.tables[table].query_entities(
                                query, select=["RowKey"], results_per_page=1
                            )
                        ),
                        None,
                    )
                    is not None
                )
            return any(
                predicate(row)
                for row in self.tables[table].query_entities(query, select=["RowKey"])
            )
        except ResourceNotFoundError:
            if table not in OPTIONAL_TABLES:
                raise
            return False
        finally:
            if timing is not None:
                timing[0] += 1
                timing[1] += time.perf_counter_ns() - started

    def claim(self, channel: str, message_id: Any) -> bool:
        """True for first delivery of a message for this user, False on duplicates."""
        key = f"msg-{channel}-{message_id}"
        try:
            self.tables["state"].create_entity(
                {"PartitionKey": self.partition_key("state"), "RowKey": key}
            )
            trace.write("state", key, "claim")
            return True
        except ResourceExistsError:
            trace.write("state", key, "repeat")
            return False

    def add_transactions(self, rows: list[dict[str, Any]], overwrite: bool = False) -> None:
        """Write transaction rows in batches of up to 100 into this user's partition."""
        for row in rows:
            trace.write("transactions", row["RowKey"], "create", row)
        made_by = {"trace": trace.current_id()} if trace.current_id() else {}
        pk = self.partition_key("transactions")
        op: tuple[Any, ...] = ("upsert", {"mode": "replace"}) if overwrite else ("create",)
        batch = [(op[0], {"PartitionKey": pk} | row | made_by, *op[1:]) for row in rows]
        for start in range(0, len(batch), BATCH):
            self.tables["transactions"].submit_transaction(batch[start : start + BATCH])
        self.bust_cache("transactions")

    def mark_deleted(self, keys: list[str]) -> None:
        """Soft-delete multiple entries without triggering trace correction marks."""
        for key in keys:
            trace.write("transactions", key, "merge", {"deleted": True})
        pk = self.partition_key("transactions")
        batch = [
            ("update", {"PartitionKey": pk, "RowKey": key, "deleted": True}, {"mode": "merge"})
            for key in keys
        ]
        for start in range(0, len(batch), BATCH):
            self.tables["transactions"].submit_transaction(batch[start : start + BATCH])
        self.bust_cache("transactions")

    def newest_transactions(self, count: int) -> list[dict[str, Any]]:
        """Fetch at most `count` newest non-deleted transactions in this user's partition."""
        return list(
            islice(
                self.tables["transactions"].query_entities(
                    self._filter("transactions", "deleted eq false"), results_per_page=count
                ),
                count,
            )
        )

    def transactions_since(self, epoch_ms: int) -> list[dict[str, Any]]:
        """Fetch non-deleted transactions created at or after `epoch_ms`."""
        return self.rows(
            "transactions", f"RowKey lt '{10**13 - epoch_ms + 1:013d}' and deleted eq false"
        )

    def wipe(self) -> None:
        """Delete rows in this user's partitions without touching shared catalogs."""
        for table, client in self.tables.items():
            if table == "prices" and self.user_id != "owner":
                continue
            delete_partition_entities(client, self.partition_key(table))
        self.bust_cache()
