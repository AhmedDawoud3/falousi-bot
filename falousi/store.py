"""Table Storage access. One partition per table; aggregation happens in Python (SPEC section 3)."""

import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from itertools import islice

_read_timing: ContextVar[list[int] | None] = ContextVar("store_read_timing", default=None)


@contextmanager
def timing_reads():
    """Record `[calls, elapsed_ns]` for `Store.rows` calls inside this block."""
    counts = [0, 0]
    token = _read_timing.set(counts)
    try:
        yield counts
    finally:
        _read_timing.reset(token)

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
from azure.data.tables import TableServiceClient, UpdateMode

from falousi import dates, trace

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
}
BATCH = 100  # the most one Table Storage transaction takes
# ponytail: cached per instance like HABITS_SECONDS; busted on same-instance writes.
TABLE_CACHE_SECONDS = 600
CACHED_TABLES = frozenset({"accounts", "categories", "merchants", "prices", "valuations", "catrules"})


def time_key(epoch_ms, short_id):
    """Newest rows sort first."""
    return f"{10**13 - epoch_ms:013d}-{short_id}"


# Every transaction row has every field, so no writer can leave one out.
TRANSACTION_DEFAULTS = {
    "time": "", "shares": "", "category": "", "category_source": "", "category_id": "",
    "category_confidence": 0.0, "category_reason": "", "category_rule_id": "",
    "category_needs_review": False, "category_ai_original_id": "", "merchant": "", "merchant_key": "",
    "note": "", "raw_text": "", "to_account": "", "goal_id": "", "refund_of": "", "estimated": False,
    "group_id": "", "guess": "", "agent_run_id": "", "deleted": False,
    "sms_matched": False, "sms_ref": "", "reimbursed_by": "", "reimbursed_of": "",
}


def transaction_row(now, short_id, offset=0, **fields):
    """A new transaction row: defaults, then its key and creation time, then `fields`."""
    key = time_key(dates.epoch_ms(now) + offset, short_id)
    return TRANSACTION_DEFAULTS | {"RowKey": key, "id": short_id, "created_utc": now.isoformat(), "time": dates.local_time(now.isoformat())} | fields


def delete_all_entities(table_client):
    """Delete every entity in a TableClient in batches of up to BATCH per partition."""
    by_partition = {}
    for row in table_client.list_entities(select=["PartitionKey", "RowKey"]):
        by_partition.setdefault(row["PartitionKey"], []).append(row["RowKey"])
    for partition, keys in by_partition.items():
        batch = [("delete", {"PartitionKey": partition, "RowKey": key}) for key in keys]
        for start in range(0, len(batch), BATCH):
            chunk = batch[start : start + BATCH]
            try:
                table_client.submit_transaction(chunk)
            except ResourceNotFoundError:
                for _, entity in chunk:
                    try:
                        table_client.delete_entity(entity["PartitionKey"], entity["RowKey"])
                    except ResourceNotFoundError:
                        pass


def connect():
    connection = os.environ.get("TABLES_CONNECTION")
    if connection:
        return Store(TableServiceClient.from_connection_string(connection))
    from azure.identity import DefaultAzureCredential  # slow import, needed only in Azure

    return Store(TableServiceClient(os.environ["TABLES_ACCOUNT_URL"], credential=DefaultAzureCredential()))


class Store:
    def __init__(self, service):
        self.service = service
        self.tables = {name: service.get_table_client(name) for name in PARTITIONS}
        self._table_cache = {}
        self._write_version = 0

    def bust_cache(self, table=None):
        """Drop per-instance cached rows for one table or all cached tables after a write."""
        self._write_version += 1
        if table is None:
            self._table_cache.clear()
        else:
            self._table_cache.pop(table, None)

    def create_tables(self):
        """For local storage. In Azure the runbook creates them."""
        for name in PARTITIONS:
            self.service.create_table_if_not_exists(name)

    def _noticed(self, table, row, after):
        """An entry changed by a later request flags the trace that made it, with the before and after."""
        if table != "transactions" or not trace.current_id():
            return
        before = self.get(table, row)
        if before and before.get("trace"):
            trace.mark(before["trace"], "corrected", {"row": row, "before": dict(before), "after": after})

    def get(self, table, row):
        try:
            return self.tables[table].get_entity(PARTITIONS[table], row)
        except ResourceNotFoundError:
            return None

    def _with_table(self, table, fn):
        try:
            return fn()
        except ResourceNotFoundError:
            if table != "catrules":
                raise
            self.service.create_table_if_not_exists(table)
            return fn()

    def merge(self, table, row, fields):
        trace.write(table, row, "merge", fields)
        self._noticed(table, row, fields)
        self._with_table(table, lambda: self.tables[table].upsert_entity({"PartitionKey": PARTITIONS[table], "RowKey": row} | fields))
        self.bust_cache(table)

    def put(self, table, row, fields):
        trace.write(table, row, "put", fields)
        self._with_table(
            table,
            lambda: self.tables[table].upsert_entity({"PartitionKey": PARTITIONS[table], "RowKey": row} | fields, mode="replace"),
        )
        self.bust_cache(table)

    def change(self, table, row, update):
        """Read, update, write, with no lost update when another instance writes the same row in between.
        `update` gets the current fields ({} if none) and returns fields to merge, or None to write nothing."""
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
                        entity, mode=UpdateMode.MERGE, etag=current.metadata["etag"], match_condition=MatchConditions.IfNotModified
                    )
            except (ResourceExistsError, ResourceModifiedError):
                continue  # someone else wrote first: read their value and apply ours on top
            self.bust_cache(table)
            trace.write(table, row, "merge", fields)
            return fields

    def delete(self, table, row):
        trace.write(table, row, "delete")
        self._noticed(table, row, None)
        try:
            self.tables[table].delete_entity(PARTITIONS[table], row)
        except ResourceNotFoundError:
            if table != "catrules":
                raise
        self.bust_cache(table)

    def rows(self, table, where=None):
        if not where and table in CACHED_TABLES:
            cached = self._table_cache.get(table)
            if cached and time.monotonic() - cached[0] < TABLE_CACHE_SECONDS:
                return [dict(row) for row in cached[1]]
        timing = _read_timing.get()
        started = time.perf_counter_ns() if timing is not None else 0
        try:
            result = list(self.tables[table].query_entities(where) if where else self.tables[table].list_entities())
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

    def has_rows(self, table, predicate=None):
        """True when a table holds at least one entity matching predicate, transferring RowKeys only."""
        timing = _read_timing.get()
        started = time.perf_counter_ns() if timing is not None else 0
        try:
            if predicate is None:
                return next(iter(self.tables[table].list_entities(select=["RowKey"], results_per_page=1)), None) is not None
            return any(predicate(row) for row in self.tables[table].list_entities(select=["RowKey"]))
        except ResourceNotFoundError:
            if table != "catrules":
                raise
            return False
        finally:
            if timing is not None:
                timing[0] += 1
                timing[1] += time.perf_counter_ns() - started

    def claim(self, channel, message_id):
        """True for the first delivery of a message, False for a repeat."""
        try:
            self.tables["state"].create_entity({"PartitionKey": "s", "RowKey": f"msg-{channel}-{message_id}"})
            trace.write("state", f"msg-{channel}-{message_id}", "claim")
            return True
        except ResourceExistsError:
            trace.write("state", f"msg-{channel}-{message_id}", "repeat")
            return False

    def add_transactions(self, rows, overwrite=False):
        """New entries, 100 per Table transaction. `overwrite` replaces rows already there, for a retried import."""
        for row in rows:
            trace.write("transactions", row["RowKey"], "create", row)
        made_by = {"trace": trace.current_id()} if trace.current_id() else {}
        op = ("upsert", {"mode": "replace"}) if overwrite else ("create",)
        batch = [(op[0], {"PartitionKey": "t"} | row | made_by, *op[1:]) for row in rows]
        for start in range(0, len(batch), BATCH):
            self.tables["transactions"].submit_transaction(batch[start : start + BATCH])
        self.bust_cache("transactions")

    def mark_deleted(self, keys):
        """Soft-deletes many entries at once, as a whole import's undo. Not a correction, so no trace is flagged."""
        for key in keys:
            trace.write("transactions", key, "merge", {"deleted": True})
        batch = [("update", {"PartitionKey": "t", "RowKey": key, "deleted": True}, {"mode": "merge"}) for key in keys]
        for start in range(0, len(batch), BATCH):
            self.tables["transactions"].submit_transaction(batch[start : start + BATCH])
        self.bust_cache("transactions")

    def newest_transactions(self, count):
        return list(islice(self.tables["transactions"].query_entities("deleted eq false", results_per_page=count), count))

    def transactions_since(self, epoch_ms):
        """Rows created at or after a moment. An entry's date is never later than its creation."""
        return self.rows("transactions", f"RowKey lt '{10**13 - epoch_ms + 1:013d}' and deleted eq false")

    def wipe(self):
        """Delete every row across all tables without writing trace events."""
        for client in self.tables.values():
            delete_all_entities(client)
        self.bust_cache()
