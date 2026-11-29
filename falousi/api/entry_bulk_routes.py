"""Bulk entry actions, categorization triggers, undo, delete, and restore routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi.api.helpers import (
    CATEGORY_KINDS,
    Invalid,
    Response,
    _ApiHost,
    _empty,
    _json,
    _month,
    _text,
)
from falousi.domain import dates, policy
from falousi.storage import store as store_mod


class EntryBulkRoutesMixin(_ApiHost):
    """Handle entry categorization, undo runs, delete/restore, and bulk mutations."""

    def undo_run(self, run_id: str, **_: Any) -> Response:
        from falousi.storage.audit import Audit

        undone = self.agent.undo_run(run_id) if self.agent else Audit(self.store).undo(run_id)
        return _json({"undone": undone})

    def categorize_entry(
        self, row_key: str, *, body: bytes = b"", now: datetime, **_: Any
    ) -> Response:
        import json

        from falousi import categorizer

        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        draft = dict(row)
        data = self._body(body) if body else {}
        if data:
            if "note" in data:
                draft["note"] = _text(data.get("note", ""), "note")
            if "merchant" in data:
                m = _text(data.get("merchant", ""), "merchant")
                draft["merchant"] = m
                draft["merchant_key"] = policy.merchant_key(m) if m else ""
            if "kind" in data and data["kind"] in CATEGORY_KINDS:
                draft["kind"] = data["kind"]
            if isinstance(data.get("receipt"), dict):
                draft["receipt"] = json.dumps(data["receipt"], ensure_ascii=False)
            elif isinstance(data.get("lines"), list):
                draft["receipt"] = json.dumps(
                    {"v": 2, "merchant": draft.get("merchant", ""), "lines": data["lines"]},
                    ensure_ascii=False,
                )
        out: dict[str, Any] = {
            "category": self.core._call_suggest_category(draft, now, force_ai=True)
        }
        if draft.get("receipt"):
            rec_json, updated_cnt = categorizer.classify_receipt_lines(
                self.core, draft, now=now, dry_run=True, force_ai=True
            )
            if updated_cnt and rec_json:
                out["lines"] = json.loads(rec_json).get("lines", [])
        return _json(out)

    def categorize_entries(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        raw_month = data.get("month") or dates.current_month(now)
        month = "all" if raw_month == "all" else _month(raw_month)
        return _json(self.core.categorize_month(month, now))

    def _bulk_delete_ids(self, audit: Any, run_id: str, ids: list[str], now: datetime) -> int:
        seen: set[str] = set()
        count = 0
        for row_key in ids:
            row = self.store.get("transactions", row_key)
            if not row or row.get("deleted") or row_key in seen:
                continue
            group = row.get("group_id")
            targets = self.store.rows("transactions", f"group_id eq '{group}'") if group else [row]
            for target in targets:
                tk = target["RowKey"]
                if target.get("deleted") or tk in seen:
                    continue
                seen.add(tk)
                audit.write(run_id, "transactions", tk, "delete", {"deleted": True}, now)
                count += 1
        return count

    def _bulk_suggest_ids(self, audit: Any, run_id: str, ids: list[str], now: datetime) -> int:
        from falousi import categorizer

        seen: set[str] = set()
        count = 0
        for row_key in ids:
            row = self.store.get("transactions", row_key)
            if (
                not row
                or row.get("deleted")
                or row_key in seen
                or row.get("kind") not in CATEGORY_KINDS
            ):
                continue
            seen.add(row_key)
            row_updated = False
            suggested = self.core._call_suggest_category(row, now, force_ai=True)
            if suggested:
                cat = self.core.category(suggested)
                audit.write(
                    run_id,
                    "transactions",
                    row_key,
                    "edit",
                    {
                        "category": cat,
                        "category_id": self.core._category_id_of(cat),
                        "category_source": "ai",
                    },
                    now,
                )
                row_updated = True
            if row.get("receipt"):
                _, lines_cnt = categorizer.classify_receipt_lines(
                    self.core,
                    self.store.get("transactions", row_key) or row,
                    now=now,
                    force_ai=True,
                    audit=audit,
                    run_id=run_id,
                )
                if lines_cnt:
                    row_updated = True
            if row_updated:
                count += 1
        return count

    def _bulk_categorize_ids(
        self, audit: Any, run_id: str, ids: list[str], canonical: str, now: datetime
    ) -> int:
        seen: set[str] = set()
        count = 0
        for row_key in ids:
            row = self.store.get("transactions", row_key)
            if (
                not row
                or row.get("deleted")
                or row_key in seen
                or row.get("kind") not in CATEGORY_KINDS
            ):
                continue
            seen.add(row_key)
            audit.write(
                run_id,
                "transactions",
                row_key,
                "edit",
                {"category": canonical, "category_source": "owner"},
                now,
            )
            self.core.learn(row, {"category": canonical}, now)
            count += 1
        return count

    def bulk_entries(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        from falousi.storage.audit import Audit

        data = self._body(body)
        action = data.get("action")
        if action not in ("delete", "categorize"):
            raise Invalid("action")
        raw_ids = data.get("ids")
        if (
            not isinstance(raw_ids, list)
            or not 1 <= len(raw_ids) <= 100
            or not all(isinstance(x, str) and x.strip() for x in raw_ids)
        ):
            raise Invalid("ids")
        ids = [x.strip()[:64] for x in raw_ids]
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        if action == "delete":
            count = self._bulk_delete_ids(audit, run_id, ids, now)
        elif "category" not in data:
            count = self._bulk_suggest_ids(audit, run_id, ids, now)
        else:
            cat_raw = _text(data.get("category"), "category", policy.CATEGORY_MAX, required=True)
            canonical = self.core.category(cat_raw)
            count = self._bulk_categorize_ids(audit, run_id, ids, canonical, now)
        return _json(
            {
                "ok": True,
                "count": count,
                "undo": {"run_id": run_id, "changes": count} if count else None,
            }
        )

    def delete_entry(self, row_key: str, **_: Any) -> Response:
        removed = self.core.delete_entry(row_key)
        if not removed:
            return _empty(404)
        return _json({"ok": True, "removed": removed})

    def restore_entry(self, row_key: str, **_: Any) -> Response:
        restored = self.core.restore_entry(row_key)
        if not restored:
            return _empty(404)
        return _json({"ok": True, "restored": restored})
