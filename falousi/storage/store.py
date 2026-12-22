"""Table Storage access with per-user partition isolation and shared merchant/price catalog."""

from __future__ import annotations

import json
import os
import threading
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
from falousi.storage.cache import (
    CACHEABLE_FILTERS,
    EPHEMERAL_STATE_PREFIXES,
    cache_evict_table,
    cache_get,
    cache_pop,
    cache_set,
)
from falousi.storage.friends import FRIENDS_TABLE
from falousi.storage.tables import (
    BATCH,
    CACHED_TABLES,
    DYNAMIC_CACHE_SECONDS,
    DYNAMIC_CACHED_TABLES,
    PARTITIONS,
    SHARED_MERCHANTS_PK,
    TABLE_CACHE_SECONDS,
    TRANSACTION_DEFAULTS,
    default_azure_credential,
    delete_all_entities,
    delete_partition_entities,
    partition_for,
    record_storage_read,
    table_ttl,
    time_key,
    timing_reads,
    transaction_row,
)
from falousi.storage.users import USERS_TABLE

OPTIONAL_TABLES = frozenset({"catrules", "memories"})

__all__ = [
    "BATCH",
    "CACHED_TABLES",
    "DYNAMIC_CACHED_TABLES",
    "DYNAMIC_CACHE_SECONDS",
    "PARTITIONS",
    "SHARED_MERCHANTS_PK",
    "TABLE_CACHE_SECONDS",
    "TRANSACTION_DEFAULTS",
    "Store",
    "connect",
    "delete_all_entities",
    "delete_partition_entities",
    "partition_for",
    "record_storage_read",
    "table_ttl",
    "time_key",
    "timing_reads",
    "transaction_row",
]


def connect(user_id: str = "owner") -> Store:
    """Create a Store backed by TABLES_CONNECTION or Managed Identity."""
    connection = os.environ.get("TABLES_CONNECTION")
    if connection:
        return Store(TableServiceClient.from_connection_string(connection), user_id=user_id)
    return Store(
        TableServiceClient(os.environ["TABLES_ACCOUNT_URL"], credential=default_azure_credential()),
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
        *,
        _root: Store | None = None,
    ) -> None:
        self.service = service
        self.user_id = user_id or "owner"
        self.tables = (
            tables
            if tables is not None
            else {name: service.get_table_client(name) for name in PARTITIONS}
        )
        self._lock = threading.Lock()
        self._root: Store = _root if _root is not None else self
        self._user_stores: dict[str, Store] = {}
        self._shared_merchants_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._table_cache: dict[tuple[str, str], tuple[float, list[dict[str, Any]]]] = {}
        self._get_cache: dict[tuple[str, str], tuple[float, dict[str, Any] | None]] = {}
        self._table_versions: dict[str, int] = {}
        self._write_version = 0

    def for_user(self, user_id: str) -> Store:
        """Return a cached partition-isolated Store sharing TableClient connections."""
        target = user_id or "owner"
        if target == self.user_id:
            return self
        root = self._root
        if target == root.user_id:
            return root
        with root._lock:
            cached = root._user_stores.get(target)
            if cached is None:
                cached = Store(root.service, user_id=target, tables=root.tables, _root=root)
                root._user_stores[target] = cached
            return cached

    def partition_key(self, table: str) -> str:
        """Return the active `PartitionKey` for `table`."""
        return partition_for(self.user_id, table)

    def _filter(self, table: str, where: str | None = None) -> str:
        pk = self.partition_key(table)
        return f"PartitionKey eq '{pk}' and ({where})" if where else f"PartitionKey eq '{pk}'"

    def table_version(self, *tables: str) -> tuple[int, ...]:
        """Return monotonic per-table write version counters for cache keying."""
        with self._lock:
            return tuple(self._table_versions.get(name, 0) for name in tables)

    def bust_cache(self, table: str | None = None) -> None:
        """Drop per-instance cached rows for one table or all cached tables after a write."""
        with self._lock:
            self._write_version += 1
            if table is None:
                for name in PARTITIONS:
                    self._table_versions[name] = self._table_versions.get(name, 0) + 1
            else:
                self._table_versions[table] = self._table_versions.get(table, 0) + 1
        cache_evict_table(self._table_cache, table, self._lock)
        cache_evict_table(self._get_cache, table, self._lock)
        if table is None or table == "merchants":
            cache_pop(self._root._shared_merchants_cache, "shared", lock=self._root._lock)

    def _after_write(self, table: str, row: str) -> None:
        if table == "state" and row.startswith(EPHEMERAL_STATE_PREFIXES):
            cache_pop(self._get_cache, (table, row), lock=self._lock)
            return
        self.bust_cache(table)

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
        cache_pop(self._root._shared_merchants_cache, "shared", lock=self._root._lock)

    def delete_shared_merchant(self, row: str) -> None:
        """Delete a row from the shared merchant catalog if present."""
        with suppress(ResourceNotFoundError):
            self.tables["merchants"].delete_entity(SHARED_MERCHANTS_PK, row)
        cache_pop(self._root._shared_merchants_cache, "shared", lock=self._root._lock)

    def shared_merchants(self) -> list[dict[str, Any]]:
        """Read shared merchant facts (`name`, `name_en`, `name_ar`, `aliases`, `store_type`)."""
        hit, cached = cache_get(
            self._root._shared_merchants_cache,
            "shared",
            float(TABLE_CACHE_SECONDS),
            self._root._lock,
        )
        if hit and cached is not None:
            return [dict(row) for row in cached]
        by_key: dict[str, dict[str, Any]] = {}
        started = time.perf_counter_ns()
        try:
            for pk in ("m", SHARED_MERCHANTS_PK):
                for raw in self.tables["merchants"].query_entities(f"PartitionKey eq '{pk}'"):
                    clean = _catalog_entry(raw)
                    if clean:
                        by_key[clean["RowKey"]] = clean
        finally:
            record_storage_read(time.perf_counter_ns() - started)
        result = list(by_key.values())
        cache_set(
            self._root._shared_merchants_cache,
            "shared",
            [dict(row) for row in result],
            self._root._lock,
        )
        return result

    def get(self, table: str, row: str) -> dict[str, Any] | None:
        ttl = table_ttl(table)
        key = (table, row)
        if ttl > 0:
            hit, cached = cache_get(self._get_cache, key, ttl, self._lock)
            if hit:
                return dict(cached) if cached is not None else None
        started = time.perf_counter_ns()
        try:
            result: dict[str, Any] | None = self.tables[table].get_entity(
                self.partition_key(table), row
            )
        except ResourceNotFoundError:
            result = None
        finally:
            record_storage_read(time.perf_counter_ns() - started)
        if ttl > 0:
            cache_set(
                self._get_cache, key, dict(result) if result is not None else None, self._lock
            )
        return result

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
        self._after_write(table, row)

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
        self._after_write(table, row)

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
            self._after_write(table, row)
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
        norm_where = where or ""
        ttl = table_ttl(table)
        cacheable = ttl > 0 and norm_where in CACHEABLE_FILTERS
        key = (table, norm_where)
        if cacheable:
            hit, cached = cache_get(self._table_cache, key, ttl, self._lock)
            if hit and cached is not None:
                return [row.copy() for row in cached]
        started = time.perf_counter_ns()
        try:
            result = list(self.tables[table].query_entities(self._filter(table, where)))
        except ResourceNotFoundError:
            if table not in OPTIONAL_TABLES:
                raise
            result = []
        finally:
            record_storage_read(time.perf_counter_ns() - started)
        if cacheable:
            cache_set(self._table_cache, key, [dict(row) for row in result], self._lock)
        return result

    def has_rows(
        self, table: str, predicate: Callable[[dict[str, Any]], bool] | None = None
    ) -> bool:
        """True when this user's partition in `table` holds at least one matching entity."""
        started = time.perf_counter_ns()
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
            record_storage_read(time.perf_counter_ns() - started)

    def claim(self, channel: str, message_id: Any) -> bool:
        """True for first delivery of a message for this user, False on duplicates."""
        key = f"msg-{channel}-{message_id}"
        try:
            self.tables["state"].create_entity(
                {"PartitionKey": self.partition_key("state"), "RowKey": key}
            )
            cache_pop(self._get_cache, ("state", key), lock=self._lock)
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

    def newest_rows(self, table: str, count: int, where: str | None = None) -> list[dict[str, Any]]:
        """Fetch at most `count` newest rows in this user's partition (reverse-chrono RowKey)."""
        started = time.perf_counter_ns()
        try:
            return list(
                islice(
                    self.tables[table].query_entities(
                        self._filter(table, where), results_per_page=count
                    ),
                    count,
                )
            )
        finally:
            record_storage_read(time.perf_counter_ns() - started)

    def newest_transactions(self, count: int) -> list[dict[str, Any]]:
        """Fetch at most `count` newest non-deleted transactions in this user's partition."""
        return self.newest_rows("transactions", count, "deleted eq false")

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
