"""Idempotent one-shot backfill of live prices and merchants from saved transactions. Prints counts only."""

import os

from common import load_settings, run
from configure_app import storage_account

from falousi.core import Core, Settings
from falousi.storage.store import connect


def main():
    load_settings()
    os.environ["TABLES_ACCOUNT_URL"] = f"https://{storage_account()}.table.core.windows.net"
    os.environ.pop("TABLES_CONNECTION", None)
    store = connect()
    core = Core(store, lambda *args, **kwargs: None, Settings.from_env(), seed=False)
    counts = core.backfill_prices_and_merchants()
    print(f"rows: {counts['rows']}")
    print(f"prices: {counts['prices']}")
    print(f"merchants: {counts['merchants']}")


if __name__ == "__main__":
    run(main)
