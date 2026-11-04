"""Table Storage access. One partition per table; aggregation happens in Python (SPEC section 3)."""

import os
from itertools import islice

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.data.tables import TableServiceClient

from falousi import trace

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
}


def time_key(epoch_ms, short_id):
    """Newest rows sort first."""
    return f"{10**13 - epoch_ms:013d}-{short_id}"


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

    def merge(self, table, row, fields):
        trace.write(table, row, "merge", fields)
        self._noticed(table, row, fields)
        self.tables[table].upsert_entity({"PartitionKey": PARTITIONS[table], "RowKey": row} | fields)

    def put(self, table, row, fields):
        trace.write(table, row, "put", fields)
        self.tables[table].upsert_entity(
            {"PartitionKey": PARTITIONS[table], "RowKey": row} | fields, mode="replace"
        )

    def delete(self, table, row):
        trace.write(table, row, "delete")
        self._noticed(table, row, None)
        self.tables[table].delete_entity(PARTITIONS[table], row)

    def rows(self, table, where=None):
        return list(self.tables[table].query_entities(where) if where else self.tables[table].list_entities())

    def claim(self, channel, message_id):
        """True for the first delivery of a message, False for a repeat."""
        try:
            self.tables["state"].create_entity({"PartitionKey": "s", "RowKey": f"msg-{channel}-{message_id}"})
            trace.write("state", f"msg-{channel}-{message_id}", "claim")
            return True
        except ResourceExistsError:
            trace.write("state", f"msg-{channel}-{message_id}", "repeat")
            return False

    def add_transactions(self, rows):
        for row in rows:
            trace.write("transactions", row["RowKey"], "create", row)
        made_by = {"trace": trace.current_id()} if trace.current_id() else {}
        batch = [("create", {"PartitionKey": "t"} | row | made_by) for row in rows]
        self.tables["transactions"].submit_transaction(batch)

    def newest_transactions(self, count):
        return list(islice(self.tables["transactions"].query_entities("deleted eq false", results_per_page=count), count))

    def transactions_since(self, epoch_ms):
        """Rows created at or after a moment. An entry's date is never later than its creation."""
        return self.rows("transactions", f"RowKey lt '{10**13 - epoch_ms + 1:013d}' and deleted eq false")
