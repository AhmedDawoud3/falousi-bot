"""Idempotent repair of orphaned investment valuations and trades. Prints counts only."""

import os

from common import load_settings, run
from configure_app import storage_account

from falousi.storage.store import connect


def repair_investments(store):
    """Re-point valuations and trades whose account does not exist when one investment account exists."""
    accounts = store.rows("accounts")
    existing = {row["RowKey"] for row in accounts}
    active_inv = [
        row["RowKey"]
        for row in accounts
        if row.get("type") == "investment" and not row.get("archived")
    ]
    inv = (
        active_inv
        if len(active_inv) == 1
        else [row["RowKey"] for row in accounts if row.get("type") == "investment"]
    )
    if len(inv) != 1:
        return {"valuations_repointed": 0, "trades_repointed": 0}
    target = inv[0]
    counts = {"valuations_repointed": 0, "trades_repointed": 0}
    for table, key in (("valuations", "valuations_repointed"), ("trades", "trades_repointed")):
        for row in store.rows(table):
            if (row.get("account") or "") not in existing:
                store.merge(table, row["RowKey"], {"account": target})
                counts[key] += 1
    return counts


def main():
    load_settings()
    os.environ["TABLES_ACCOUNT_URL"] = f"https://{storage_account()}.table.core.windows.net"
    os.environ.pop("TABLES_CONNECTION", None)
    counts = repair_investments(connect())
    for name, value in counts.items():
        print(f"{name}: {value}")


if __name__ == "__main__":
    run(main)
