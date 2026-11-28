"""The audit log: every change with before and after rows, so a whole run can be undone."""

from __future__ import annotations

import json
from datetime import datetime
from itertools import count
from typing import Any
from uuid import uuid4

from falousi import trace
from falousi.domain import dates
from falousi.storage.store import time_key


class Audit:
    """Append-only change log supporting per-run undo."""

    def __init__(self, store: Any) -> None:
        self.store = store
        self._order = count()

    def record(
        self,
        run_id: str,
        table: str,
        row: str,
        action: str,
        before: dict[str, Any] | None,
        after: dict[str, Any] | None,
        now: datetime,
    ) -> None:
        """Persist one before/after audit record for a mutation step."""
        fields = {
            "run_id": run_id,
            "table": table,
            "row": row,
            "action": action,
            "before": json.dumps(before, ensure_ascii=False, default=str) if before else "",
            "after": json.dumps(after, ensure_ascii=False, default=str) if after else "",
            "undone": False,
            "created_utc": now.isoformat(),
        }
        order = dates.epoch_ms(now) + next(self._order)
        self.store.merge("audit", time_key(order, uuid4().hex[:8]), fields)

    def undo(self, run_id: str) -> int:
        """Put back everything one run changed, newest change first."""
        changed = [
            row
            for row in self.store.rows("audit", f"run_id eq '{run_id}'")
            if not row.get("undone")
        ]
        if changed:
            trace.mark(
                (self.store.get("agentruns", run_id) or {}).get("trace"),
                "corrected",
                {"undone_run": run_id},
            )
        for row in sorted(changed, key=lambda item: item["RowKey"]):
            if row["before"]:
                self.store.tables[row["table"]].upsert_entity(
                    json.loads(row["before"]), mode="replace"
                )
                self.store.bust_cache(row["table"])
            elif self.store.get(row["table"], row["row"]):
                self.store.delete(row["table"], row["row"])
            self.store.merge("audit", row["RowKey"], {"undone": True})
        return len(changed)

    def write(
        self,
        run_id: str,
        table: str,
        row: str,
        action: str,
        fields: dict[str, Any],
        now: datetime,
    ) -> None:
        """Apply a table merge while recording before/after state under `run_id`."""
        before = self.store.get(table, row)
        self.store.merge(table, row, fields)
        self.record(run_id, table, row, action, dict(before) if before else None, fields, now)
