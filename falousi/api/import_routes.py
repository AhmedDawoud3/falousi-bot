"""CSV/XLSX/SMS history import preview, commit, history, and undo routes."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from falousi import imports, usage
from falousi.api.helpers import (
    IMPORT_ID,
    IMPORT_KINDS,
    IMPORT_SOURCES,
    Invalid,
    Response,
    _ApiHost,
    _date,
    _empty,
    _json,
    _text,
)
from falousi.domain import dates, policy


class ImportRoutesMixin(_ApiHost):
    """Handle spreadsheet and SMS bulk import preview, validation, save, and undo."""

    def _account_names(self) -> dict[str, str]:
        accounts = [row for row in self.core.read_accounts() if not row.get("archived")]
        return {policy.normalize(row["name"]) or row["name"]: row["RowKey"] for row in accounts}

    def _sms_raw_text(self, value: Any) -> str:
        from falousi import readers

        return _text(value, "raw_text", readers.MAX_SMS_CHARS)

    def import_file(
        self, *, query: dict[str, Any], body: bytes, now: datetime, **_: Any
    ) -> Response:
        try:
            header, rows, cut = imports.split_header(imports.read_table(body))
        except imports.Unreadable as error:
            raise Invalid(str(error)) from error
        guessed = False
        if query.get("mapping"):
            from falousi import readers

            try:
                mapping = imports.check_mapping(
                    readers.ColumnMapping.model_validate_json(query["mapping"]), len(header)
                )
            except ValueError as error:
                raise Invalid("mapping") from error
        else:
            mapping = None
            if self.read_mapping and not usage.over_cap(self.store, now):
                mapping = self.read_mapping(header, rows[: imports.SAMPLE_ROWS])
                try:
                    mapping = mapping and imports.check_mapping(mapping, len(header))
                except ValueError:
                    mapping = None
            guessed = mapping is not None
            mapping = mapping or imports.empty_mapping()
        today = date.fromisoformat(dates.local_date(now))
        found: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        if mapping.date is not None and (mapping.amount, mapping.debit, mapping.credit) != (
            None,
            None,
            None,
        ):
            found, skipped = imports.apply_mapping(
                rows, mapping, today, self._account_names(), self.core.default_account()
            )
        examples = [
            next((row[index] for row in rows if row[index].strip()), "")[:40]
            for index in range(len(header))
        ]
        return _json(
            {
                "columns": header,
                "examples": examples,
                "choices": imports.column_choices(rows),
                "mapping": mapping.model_dump(),
                "guessed": guessed,
                "rows": self.core.mark_duplicates(found),
                "skipped": skipped,
                "cut": cut,
            }
        )

    def import_sms(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        if not self.read_sms:
            return _empty(404)
        data = self._body(body)
        texts, repeats = imports.split_sms(
            _text(data.get("text", ""), "text", imports.MAX_FILE_BYTES)
        )
        start = data.get("start", 0)
        if not isinstance(start, int) or isinstance(start, bool) or start < 0:
            raise Invalid("start")
        total = min(len(texts), imports.MAX_SMS)
        part = texts[start : min(start + imports.SMS_PER_REQUEST, total)]
        today = date.fromisoformat(dates.local_date(now))
        rows, skipped, unread = imports.read_sms_pile(
            self.core, part, self.read_sms, today, lambda: usage.over_cap(self.store, now)
        )
        for each in [*rows, *skipped]:
            each["line"] += start
        end = start + len(part) - unread
        return _json(
            {
                "rows": self.core.mark_duplicates(rows),
                "skipped": skipped,
                "total": total,
                "cut": len(texts) - total,
                "repeats": repeats,
                "next": end if end < total and not unread else None,
                "unread": total - end if unread else 0,
            }
        )

    def _import_row(
        self, data: Any, source: str, accounts: set[str], today: date
    ) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise Invalid("rows")
        kind = data.get("kind")
        if kind not in IMPORT_KINDS:
            raise Invalid("kind")
        amount = data.get("amount_pt")
        cap = imports.MAX_SPENDING_PT if kind in ("free", "refund") else policy.MAX_STORED_PT
        if not isinstance(amount, int) or isinstance(amount, bool) or not 0 < amount <= cap:
            raise Invalid("amount")
        try:
            day = date.fromisoformat(_date(data.get("date")))
        except ValueError as error:
            raise Invalid("date") from error
        if not imports.OLDEST <= day <= today:
            raise Invalid("date")
        account = data.get("account")
        to_account = data.get("to_account") or ""
        if account not in accounts or (to_account and to_account not in accounts):
            raise Invalid("account")
        if (kind == "transfer") != bool(to_account) or to_account == account:
            raise Invalid("to_account")
        return {
            "date": day.isoformat(),
            "amount_pt": amount,
            "kind": kind,
            "note": _text(data.get("note", ""), "note"),
            "merchant": (
                _text(data.get("merchant", ""), "merchant", 80)
                if kind in ("free", "refund")
                else ""
            ),
            "category": (
                _text(data.get("category", ""), "category", policy.CATEGORY_MAX)
                if kind in ("free", "refund")
                else ""
            ),
            "account": account,
            "to_account": to_account,
            "raw_text": self._sms_raw_text(data.get("raw_text", "")) if source == "sms" else "",
        }

    def save_import(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        source = IMPORT_SOURCES.get(str(data.get("source") or ""))
        rows = data.get("rows")
        if not source or not isinstance(rows, list) or not 0 < len(rows) <= imports.MAX_ROWS:
            raise Invalid("rows")
        self.core._config()
        accounts = {row["RowKey"] for row in self.store.rows("accounts")}
        today = date.fromisoformat(dates.local_date(now))
        checked = [self._import_row(row, source, accounts, today) for row in rows]
        import_id = data.get("import_id")
        if import_id is not None and not (
            isinstance(import_id, str) and IMPORT_ID.fullmatch(import_id)
        ):
            raise Invalid("import_id")
        return _json(self.core.save_import(checked, source, now, import_id))

    def import_history(self, **_: Any) -> Response:
        return _json({"imports": self.core.imports()})

    def undo_import(self, import_id: str, **_: Any) -> Response:
        return _json({"ok": True, "removed": self.core.undo_import(import_id)})
