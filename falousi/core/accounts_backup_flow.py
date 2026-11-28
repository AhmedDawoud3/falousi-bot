"""Starter accounts, config seeding, cache invalidation, backups, and restore."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime
from typing import Any

from falousi.core.shared import FIRST_ACCOUNTS, _CoreBase
from falousi.domain import dates, messages
from falousi.storage.store import PARTITIONS

log = logging.getLogger(__name__)


class AccountsBackupFlowMixin(_CoreBase):
    """Manage accounts, config seeding, wipe/cache busting, backup, and restore."""

    @staticmethod
    def _missing_starter_accounts(
        existing: list[dict[str, Any]],
    ) -> list[tuple[str, dict[str, Any]]]:
        have = {row["RowKey"] for row in existing}
        has_default = any(row.get("is_default") for row in existing)
        return [
            (
                key,
                {
                    "name": name,
                    "type": kind,
                    "is_default": is_default and not has_default,
                    "opening_balance_pt": 0,
                    "archived": False,
                },
            )
            for key, name, kind, is_default in FIRST_ACCOUNTS
            if key not in have
        ]

    def _config(self, create: bool = True) -> dict[str, Any]:
        config = self.store.get("state", "config")
        if config:
            return config
        if not create:
            return {"monthly_budget_pt": self.settings.budget_default_pt}
        for key, fields in self._missing_starter_accounts(self.store.rows("accounts")):
            self.store.merge("accounts", key, fields)
        config = {"monthly_budget_pt": self.settings.budget_default_pt}
        self.store.merge("state", "config", config)
        return config

    def read_accounts(self) -> list[dict[str, Any]]:
        """Stored accounts, including unseeded starter defaults until config is created."""
        rows = list(self.store.rows("accounts"))
        if self.store.get("state", "config") is None:
            for key, fields in self._missing_starter_accounts(rows):
                rows.append({"RowKey": key} | fields)
        return rows

    def investment_accounts(self) -> list[dict[str, Any]]:
        """Active accounts of type `investment`."""
        return [
            row
            for row in self.read_accounts()
            if row.get("type") == "investment" and not row.get("archived")
        ]

    def default_investment_account(self) -> str:
        """Investment account used when background imports cannot prompt the owner."""
        active = self.investment_accounts()
        if len(active) == 1:
            return active[0]["RowKey"]
        keys = {row["RowKey"] for row in active}
        if "thndr" in keys:
            return "thndr"
        all_inv = [row["RowKey"] for row in self.read_accounts() if row.get("type") == "investment"]
        return active[0]["RowKey"] if active else (all_inv[0] if all_inv else "thndr")

    def resolve_investment_account(self, account: str | None = None) -> str:
        """Validate an explicit investment account or silently select the sole active one."""
        accounts = self.read_accounts()
        if account:
            match = next((row for row in accounts if row["RowKey"] == account), None)
            if not match or match.get("type") != "investment":
                raise ValueError("invalid investment account")
            return match["RowKey"]
        active = [
            row for row in accounts if row.get("type") == "investment" and not row.get("archived")
        ]
        if len(active) == 1:
            return active[0]["RowKey"]
        raise ValueError("investment account must be chosen")

    def bust_caches(self) -> None:
        """Clear per-instance caches after bulk changes or restore."""
        self._learned = None
        self.store.bust_cache()

    def wipe(self) -> None:
        """Clear all stored tables and reset in-memory caches to start fresh."""
        self.store.wipe()
        self._pending_restore = None
        self.bust_caches()

    @staticmethod
    def _safe_notify(notify: Any, text: str) -> None:
        try:
            notify(text)
        except Exception as err:
            log.error("backup alert failed: %s", type(err).__name__)

    def send_backup(
        self, now: datetime, send_document: Any = None, send_text: Any = None
    ) -> dict[str, Any]:
        """Create and deliver the v2 backup document; never fail silently."""
        deliver = send_document or self._send_document
        notify = send_text or self._send_text
        filename = f"falousi-backup-{dates.local_date(now)}.json.gz"
        from falousi.storage import export

        try:
            data = export.dump(self.store, now=now)
            if len(data) > export.MAX_BACKUP_BYTES:
                log.warning("backup skipped: too large (%d bytes)", len(data))
                if notify:
                    self._safe_notify(notify, messages.BACKUP_TOO_LARGE)
                return {
                    "ok": False,
                    "file": filename,
                    "bytes": len(data),
                    "reason": "too_large",
                    "reply": messages.BACKUP_TOO_LARGE,
                }
            if not deliver:
                raise RuntimeError("NoBackupTransport")
            deliver(filename, data)
            return {"ok": True, "file": filename, "bytes": len(data), "reply": ""}
        except Exception as error:
            error_name = type(error).__name__
            log.error("backup failed: %s", error_name)
            reply = messages.BACKUP_FAILED.format(error=error_name)
            if notify:
                self._safe_notify(notify, reply)
            return {
                "ok": False,
                "file": filename,
                "bytes": 0,
                "error": error_name,
                "reply": reply,
            }

    def is_empty_for_restore(self) -> bool:
        """Whether storage holds no user data (ignoring Telegram idempotency/restore rows)."""
        for table in PARTITIONS:
            if table == "state":
                has_data = self.store.has_rows(
                    "state",
                    lambda row: (
                        row["RowKey"] != "pending-restore"
                        and not str(row["RowKey"]).startswith("msg-")
                    ),
                )
            else:
                has_data = self.store.has_rows(table)
            if has_data:
                return False
        return True

    def prepare_telegram_restore(
        self, file_id: str, raw: bytes, now: datetime
    ) -> tuple[str | None, str]:
        if not self.is_empty_for_restore():
            return None, messages.RESTORE_NOT_EMPTY
        from falousi.storage import export

        try:
            parsed = export.parse_backup(raw)
        except export.BackupError:
            return None, messages.RESTORE_INVALID
        token = secrets.token_hex(8)
        self.store.put(
            "state", "pending-restore", {"id": token, "file_id": file_id, "at": now.isoformat()}
        )
        self._pending_restore = (token, raw)
        return token, messages.RESTORE_ASK.format(summary=messages.backup_summary(parsed["counts"]))

    def confirm_telegram_restore(self, token: str, fetch_file: Any) -> str:
        row = self.store.get("state", "pending-restore")
        if not row or row.get("id") != token:
            return messages.RESTORE_EXPIRED
        file_id = row["file_id"]
        self.store.delete("state", "pending-restore")
        if not self.is_empty_for_restore():
            self._pending_restore = None
            return messages.RESTORE_NOT_EMPTY
        cached = self._pending_restore
        self._pending_restore = None
        raw = cached[1] if cached and cached[0] == token else fetch_file(file_id)
        from falousi.storage import export

        try:
            restored = self.restore_backup(raw, force=True)
        except export.BackupError:
            return messages.RESTORE_INVALID
        return messages.RESTORE_DONE.format(summary=messages.backup_summary(restored["counts"]))

    def cancel_telegram_restore(self, token: str) -> str:
        row = self.store.get("state", "pending-restore")
        if row and row.get("id") == token:
            self.store.delete("state", "pending-restore")
        self._pending_restore = None
        return messages.RESTORE_CANCELLED

    def restore_backup(self, data: bytes, *, force: bool = False) -> dict[str, Any]:
        from falousi.storage import export

        result = export.restore(self.store, data, force=force)
        self.bust_caches()
        return result
