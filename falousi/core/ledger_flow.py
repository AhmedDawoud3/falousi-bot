"""Form entries, delete/restore, shared settlements, batch imports, trades, and valuations."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any
from uuid import uuid4

from falousi.core.shared import (
    SPENDING_KINDS,
    _CoreBase,
    _new_enrich,
    _new_income,
    _new_spending,
    _saved_rows,
    _trade_fields,
)
from falousi.domain import dates, messages, policy
from falousi.storage.store import time_key, transaction_row


@contextmanager
def _collect_list(var: Any) -> Generator[list[Any]]:
    items: list[Any] = []
    token = var.set(items)
    try:
        yield items
    finally:
        var.reset(token)


class LedgerFlowMixin(_CoreBase):
    """Handle form entry persistence, delete/restore, settlements, imports, and trades."""

    def collecting_income(self) -> Any:
        """Collect income keys saved inside this block for off-request split proposals."""
        return _collect_list(_new_income)

    def collecting_spending(self) -> Any:
        """Collect free-spending keys saved inside this block for Agent.check_entries."""
        return _collect_list(_new_spending)

    def collecting_enrich(self) -> Any:
        """Collect transaction keys queued for background categorization/enrichment."""
        return _collect_list(_new_enrich)

    def collecting_saved(self) -> Any:
        """Collect transaction rows written via _save_items inside this block."""
        return _collect_list(_saved_rows)

    def _set_deleted(self, row_key: str, deleted: bool) -> int:
        row = self.store.get("transactions", row_key)
        if not row or bool(row.get("deleted")) == deleted:
            return 0
        group = row.get("group_id")
        together = self.store.rows("transactions", f"group_id eq '{group}'") if group else [row]
        targets = [each for each in together if bool(each.get("deleted")) != deleted]
        for each in targets:
            self.store.merge("transactions", each["RowKey"], {"deleted": deleted})
        return len(targets)

    def delete_entry(self, row_key: str) -> int:
        """Soft-delete an entry and its group siblings; return number of rows updated."""
        return self._set_deleted(row_key, True)

    def restore_entry(self, row_key: str) -> int:
        """Restore a soft-deleted entry and its group siblings; return count restored."""
        return self._set_deleted(row_key, False)

    def save_form_entry(
        self,
        item: dict[str, Any],
        account: str,
        to_account: str,
        entry_date: str,
        message_id: str,
        now: datetime,
        time: str = "",
    ) -> dict[str, Any]:
        """Form entries are typed, so they save immediately without confirmation."""
        self._resolve_items_friends([item], allow_ambiguous=False)
        entry = {
            "action": item["kind"] if item["kind"] in ("income", "transfer") else "add",
            "items": [item],
            "account": account,
            "to_account": to_account,
            "raw_text": item["note"],
            "source": "form",
            "channel": "web",
            "message_id": message_id or uuid4().hex[:8],
            "date": entry_date,
            "time": time,
        }
        rows, _ = self._save_items(entry, now)
        month = self._free(now)
        return {
            "saved": len(rows),
            "remaining_pt": month.remaining_pt,
            "budget_pt": month.budget_pt,
            "alerts": self._alerts(
                month,
                [cat for row in rows if row["kind"] == "free" for cat in self._row_categories(row)],
                now,
            ),
        }

    def settle_person(self, key: str, balance: int, now: datetime) -> None:
        """Forgive what they owe (my free spending) or keep what I hold (income)."""
        name = (self.store.get("people", key) or {}).get("name", key)
        kind, mine = ("free", balance) if balance > 0 else ("income", 0)
        short_id = uuid4().hex[:8]
        row = transaction_row(
            now,
            short_id,
            date=dates.local_date(now),
            amount_pt=0,
            my_share_pt=mine,
            shares=json.dumps([{"person": key, "pt": -balance}], ensure_ascii=False),
            kind=kind,
            note=name,
            source="form",
            channel="web",
            account=self.default_account(),
            message_id=short_id,
        )
        self.store.add_transactions([row])

    def mark_duplicates(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Flag import rows likely already logged by date/amount or identical SMS text."""
        if not rows:
            return rows
        first = min(date.fromisoformat(row["date"]) for row in rows) - timedelta(days=1)
        last = max(date.fromisoformat(row["date"]) for row in rows) + timedelta(days=1)
        near = f"date ge '{first.isoformat()}' and date le '{last.isoformat()}'"
        live = self.store.rows(
            "transactions", f"deleted eq false and (({near}) or source eq 'sms')"
        )
        days: dict[int, list[date]] = {}
        for row in live:
            days.setdefault(row["amount_pt"], []).append(date.fromisoformat(row["date"]))
        texts = {
            row["raw_text"] for row in live if row.get("source") == "sms" and row.get("raw_text")
        }
        for row in rows:
            day = date.fromisoformat(row["date"])
            is_near = any(abs((day - other).days) <= 1 for other in days.get(row["amount_pt"], []))
            row["duplicate"] = is_near or bool(row["raw_text"] and row["raw_text"] in texts)
        return rows

    def resolve_merchant_fields(
        self, raw_merchant: str, *, allow_llm: bool = False
    ) -> dict[str, str]:
        """Resolve raw text into canonical `{merchant, merchant_key, merchant_id}` fields."""
        raw = raw_merchant.strip()[:80]
        if not raw:
            return {"merchant": "", "merchant_key": "", "merchant_id": ""}
        resolved = self.resolve_merchant(raw, allow_llm=allow_llm)
        match = resolved.get("row")
        if match is not None:
            return {
                "merchant": str(match.get("name") or raw),
                "merchant_key": str(resolved["key"]),
                "merchant_id": str(resolved["merchant_id"]),
            }
        return {
            "merchant": raw,
            "merchant_key": str(resolved.get("key") or policy.merchant_key(raw)),
            "merchant_id": "",
        }

    def save_import(
        self,
        rows: list[dict[str, Any]],
        source: str,
        now: datetime,
        import_id: str | None = None,
    ) -> dict[str, Any]:
        """Save checked rows as one idempotent import batch."""
        batch_id = import_id or uuid4().hex[:12]
        earlier = self.store.rows("transactions", f"import_id eq '{batch_id}'")
        if earlier:
            now = datetime.fromisoformat(earlier[0]["created_utc"])
        categories: dict[str, str] = {}
        saved: list[dict[str, Any]] = []
        to_record: list[tuple[dict[str, Any], str]] = []
        for index, row in enumerate(rows):
            short_id = hashlib.sha256(f"{batch_id}-{index}".encode()).hexdigest()[:8]
            label = row["category"]
            if label not in categories:
                categories[label] = self.category(label)
            raw_merchant = str(row.get("merchant") or "")
            m_fields = self.resolve_merchant_fields(raw_merchant, allow_llm=False)
            tx = transaction_row(
                now,
                short_id,
                index,
                date=row["date"],
                amount_pt=row["amount_pt"],
                my_share_pt=row["amount_pt"],
                kind=row["kind"],
                category=categories[label],
                note=row["note"],
                raw_text=row["raw_text"],
                source=source,
                channel="web",
                account=row["account"],
                to_account=row["to_account"],
                message_id=batch_id,
                import_id=batch_id,
                **m_fields,
            )
            saved.append(tx)
            if raw_merchant and tx["kind"] in SPENDING_KINDS:
                to_record.append((tx, raw_merchant))
        self.store.add_transactions(saved, overwrite=True)
        for tx, raw_merchant in to_record:
            self.record_merchant(
                {"merchant": tx["merchant"]},
                tx["date"],
                category=tx["category"],
                spoken=raw_merchant,
                row_key=tx["RowKey"],
                amount_pt=tx["amount_pt"],
                kind=tx["kind"],
                note=tx["note"],
            )
        return {"import_id": batch_id, "saved": len(saved)}

    def imports(self) -> list[dict[str, Any]]:
        """Every import batch newest first with live row counts and kind totals."""
        batches: dict[str, dict[str, Any]] = {}
        for row in self.store.rows("transactions", "import_id gt ''"):
            batch = batches.setdefault(
                row["import_id"],
                {
                    "id": row["import_id"],
                    "source": row["source"],
                    "created_utc": row["created_utc"],
                    "count": 0,
                    "live": 0,
                    "totals": {},
                },
            )
            batch["count"] += 1
            if not row["deleted"]:
                batch["live"] += 1
                batch["totals"][row["kind"]] = (
                    batch["totals"].get(row["kind"], 0) + row["amount_pt"]
                )
        return sorted(batches.values(), key=lambda batch: batch["created_utc"], reverse=True)

    def undo_import(self, import_id: str) -> int:
        rows = self.store.rows("transactions", f"import_id eq '{import_id}' and deleted eq false")
        self.store.mark_deleted([row["RowKey"] for row in rows])
        return len(rows)

    def save_trade(
        self,
        trade: dict[str, Any],
        trade_date: str,
        source: str,
        source_ref: str,
        now: datetime,
        account: str | None = None,
    ) -> None:
        short_id = uuid4().hex[:8]
        chosen = account or trade.get("account") or self.default_investment_account()
        self.store.merge(
            "trades",
            time_key(dates.epoch_ms(now), short_id),
            {
                "account": chosen,
                "ticker": trade["ticker"],
                "side": trade["side"],
                "quantity": float(trade["quantity"]),
                "price_pt": trade["price_pt"],
                "fees_pt": trade.get("fees_pt", 0),
                "trade_date": trade_date,
                "source": source,
                "source_ref": source_ref,
                "deleted": False,
            },
        )

    def save_valuation(
        self,
        account: str,
        ticker: str,
        value_pt: int,
        as_of: str,
        source: str,
        now: datetime,
        **extras: Any,
    ) -> None:
        self._config()
        short_id = uuid4().hex[:8]
        fields = {
            "account": account,
            "ticker": ticker,
            "value_pt": value_pt,
            "as_of": as_of,
            "source": source,
        } | extras
        self.store.merge("valuations", time_key(dates.epoch_ms(now), short_id), fields)

    def _save_trade(self, entry: dict[str, Any], now: datetime) -> str:
        self.save_trade(entry["trade"], entry["date"], entry["source"], entry["message_id"], now)
        return messages.SAVED_TRADE.format(**_trade_fields(entry["trade"]))
