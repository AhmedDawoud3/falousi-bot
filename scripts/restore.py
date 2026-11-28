"""Load a weekly backup file into empty storage: python scripts/restore.py backup.json[.gz]

Uses TABLES_CONNECTION or TABLES_ACCOUNT_URL from local.settings.json. Refuses storage that holds data."""

import sys
from pathlib import Path

from common import load_settings, run

from falousi.storage import export
from falousi.storage.store import connect


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    load_settings()
    store = connect()
    store.create_tables()
    if not export.is_empty(store):
        sys.exit("This storage already holds data. Restore only into empty storage.")
    try:
        result = export.restore(store, Path(sys.argv[1]).read_bytes())
    except export.BackupError as error:
        sys.exit(f"Invalid backup: {error}")
    for table, count in result["counts"].items():
        if count:
            print(f"{table}: {count}")
    print("Restored.")


if __name__ == "__main__":
    run(main)
