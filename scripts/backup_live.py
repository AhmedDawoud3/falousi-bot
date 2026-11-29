"""One-shot backup of live Table Storage to private/backups/. Prints row counts and path only."""

import json
import os
from datetime import UTC, datetime

from common import ROOT, load_settings, run
from configure_app import storage_account

from falousi.storage import export
from falousi.storage.store import connect


def main():
    load_settings()
    os.environ["TABLES_ACCOUNT_URL"] = f"https://{storage_account()}.table.core.windows.net"
    os.environ.pop("TABLES_CONNECTION", None)
    store = connect()
    data = export.dump(store)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "private" / "backups" / f"live-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    counts = {table: len(rows) for table, rows in json.loads(data).items()}
    print(f"path: {out}")
    for table, count in counts.items():
        print(f"  {table}: {count}")
    print(f"total: {sum(counts.values())}")


if __name__ == "__main__":
    run(main)
