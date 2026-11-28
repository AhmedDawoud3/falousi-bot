"""Table Storage access. One partition per table; aggregation happens in Python."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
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
from falousi.storage.tables import (
    BATCH,
    CACHED_TABLES,
    PARTITIONS,
    TABLE_CACHE_SECONDS,
    TRANSACTION_DEFAULTS,
    _read_timing,
    delete_all_entities,
    time_key,
    timing_reads,
    transaction_row,
)

__all__ = [
    "BATCH",
    "CACHED_TABLES",
    "PARTITIONS",
    "TABLE_CACHE_SECONDS",
    "TRANSACTION_DEFAULTS",
    "Store",
    "connect",
    "delete_all_entities",
    "time_key",
    "timing_reads",
    "transaction_row",
]


def connect() -> Store:
    """Create a Store backed by TABLES_CONNECTION or Managed Identity."""
    connection = os.environ.get("TABLES_CONNECTION")
    if connection:
        return Store(TableServiceClient.from_connection_string(connection))
    from azure.identity import DefaultAzureCredential

    return Store(
        TableServiceClient(os.environ["TABLES_ACCOUNT_URL"], credential=DefaultAzureCredential())
    )


class Store:
    """Azure Table Storage wrapper with short-lived reference-table caching."""

    def __init__(self, service: Any) -> None:
        self.service = service
        self.tables = {name: service.get_table_client(name) for name in PARTITIONS}
        self._table_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._write_version = 0

    def bust_cache(self, table: str | None = None) -> None:
        """Drop per-instance cached rows for one table or all cached tables after a write."""
        self._write_version += 1
        if table is None:
            self._table_cache.clear()
        else:
            self._table_cache.pop(table, None)

    def create_tables(self) -> None:
        """Create all tables locally when using Azurite."""
        for name in PARTITIONS:
            self.service.create_table_if_not_exists(name)

    def _noticed(self, table: str, row: str, after: dict[str, Any] | None) -> None:
        if table != "transactions" or not trace.current_id():
            return
        before = self.get(table, row)
        if before and before.get("trace"):
            trace.mark(
                before["trace"], "corrected", {"row": row, "before": dict(before), "after": after}
            )

    def get(self, table: str, row: str) -> dict[str, Any] | None:
        try:
            return self.tables[table].get_entity(PARTITIONS[table], row)
        except ResourceNotFoundError:
            return None

    def _with_table(self, table: str, fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except ResourceNotFoundError:
            if table != "catrules":
                raise
            self.service.create_table_if_not_exists(table)
            return fn()

    def merge(self, table: str, row: str, fields: dict[str, Any]) -> None:
        trace.write(table, row, "merge", fields)
        self._noticed(table, row, fields)
        self._with_table(
            table,
            lambda: self.tables[table].upsert_entity(
                {"PartitionKey": PARTITIONS[table], "RowKey": row} | fields
            ),
        )
        self.bust_cache(table)

    def put(self, table: str, row: str, fields: dict[str, Any]) -> None:
        trace.write(table, row, "put", fields)
        self._with_table(
            table,
            lambda: self.tables[table].upsert_entity(
                {"PartitionKey": PARTITIONS[table], "RowKey": row} | fields, mode="replace"
            ),
        )
        self.bust_cache(table)

    def change(
        self,
        table: str,
        row: str,
        update: Callable[[dict[str, Any]], dict[str, Any] | None],
    ) -> dict[str, Any] | None:
        """Optimistic CAS read-modify-write loop with ETag retry."""
        while True:
            try:
                current = self.tables[table].get_entity(PARTITIONS[table], row)
            except ResourceNotFoundError:
                current = None
            fields = update(dict(current) if current else {})
            if fields is None:
                return None
            entity = {"PartitionKey": PARTITIONS[table], "RowKey": row} | fields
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
            self.tables[table].delete_entity(PARTITIONS[table], row)
        except ResourceNotFoundError:
            if table != "catrules":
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
            result = list(
                self.tables[table].query_entities(where)
                if where
                else self.tables[table].list_entities()
            )
        except ResourceNotFoundError:
            if table != "catrules":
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
        """True when a table holds at least one entity matching predicate."""
        timing = _read_timing.get()
        started = time.perf_counter_ns() if timing is not None else 0
        try:
            if predicate is None:
                return (
                    next(
                        iter(
                            self.tables[table].list_entities(select=["RowKey"], results_per_page=1)
                        ),
                        None,
                    )
                    is not None
                )
            return any(
                predicate(row) for row in self.tables[table].list_entities(select=["RowKey"])
            )
        except ResourceNotFoundError:
            if table != "catrules":
                raise
            return False
        finally:
            if timing is not None:
                timing[0] += 1
                timing[1] += time.perf_counter_ns() - started

    def claim(self, channel: str, message_id: Any) -> bool:
        """True for first delivery of a message, False on duplicates."""
        try:
            self.tables["state"].create_entity(
                {"PartitionKey": "s", "RowKey": f"msg-{channel}-{message_id}"}
            )
            trace.write("state", f"msg-{channel}-{message_id}", "claim")
            return True
        except ResourceExistsError:
            trace.write("state", f"msg-{channel}-{message_id}", "repeat")
            return False

    def add_transactions(self, rows: list[dict[str, Any]], overwrite: bool = False) -> None:
        """Write transaction rows in batches of up to 100."""
        for row in rows:
            trace.write("transactions", row["RowKey"], "create", row)
        made_by = {"trace": trace.current_id()} if trace.current_id() else {}
        op: tuple[Any, ...] = ("upsert", {"mode": "replace"}) if overwrite else ("create",)
        batch = [(op[0], {"PartitionKey": "t"} | row | made_by, *op[1:]) for row in rows]
        for start in range(0, len(batch), BATCH):
            self.tables["transactions"].submit_transaction(batch[start : start + BATCH])
        self.bust_cache("transactions")

    def mark_deleted(self, keys: list[str]) -> None:
        """Soft-delete multiple entries without triggering trace correction marks."""
        for key in keys:
            trace.write("transactions", key, "merge", {"deleted": True})
        batch = [
            ("update", {"PartitionKey": "t", "RowKey": key, "deleted": True}, {"mode": "merge"})
            for key in keys
        ]
        for start in range(0, len(batch), BATCH):
            self.tables["transactions"].submit_transaction(batch[start : start + BATCH])
        self.bust_cache("transactions")

    def newest_transactions(self, count: int) -> list[dict[str, Any]]:
        """Fetch at most `count` newest non-deleted transactions."""
        return list(
            islice(
                self.tables["transactions"].query_entities(
                    "deleted eq false", results_per_page=count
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
        """Delete every row across all tables."""
        for client in self.tables.values():
            delete_all_entities(client)
        self.bust_cache()
