"""Slash commands, budget/pool state, alerts, accounts, backups, and restore."""

from __future__ import annotations

import json
import logging
import secrets
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from falousi import dates, messages, planner, policy, taxonomy
from falousi.core.shared import (
    EXPORT_MONTH,
    FIRST_ACCOUNTS,
    INCOME_LOOKBACK_DAYS,
    LAST_COUNT,
    MAX_BUDGET_PT,
    MODES,
    PACE_DAYS,
    Month,
    Reply,
    _CoreBase,
)
from falousi.money import fmt
from falousi.store import PARTITIONS

log = logging.getLogger(__name__)


class BudgetFlowMixin(_CoreBase):
    """Handle Telegram slash commands, monthly/income-mode pools, accounts, and backups."""

    def command(self, text: str, now: datetime) -> Reply:
        lead, pending = self._live_pending(now)
        name, _, argument = text.strip().partition(" ")
        reply = self._run_command(name.split("@")[0].lower(), argument.strip(), now)
        return replace(reply, text=messages.join(lead, reply.text, self._reminder(pending)))

    def _run_command(self, name: str, argument: str, now: datetime) -> Reply:
        match name:
            case "/month":
                return Reply(self._month_summary(now))
            case "/last":
                return Reply(self._last())
            case "/undo":
                return Reply(self._undo())
            case "/people":
                return Reply(self._people())
            case "/budget":
                return Reply(self._set_budget(argument, now))
            case "/export":
                return self._export(argument, now)
            case "/backup":
                if self._send_document:
                    result = self.send_backup(now, send_text=lambda _: None)
                    return Reply(text=result["reply"])
                sent: dict[str, Any] = {}
                result = self.send_backup(
                    now,
                    send_document=lambda filename, data: sent.update(
                        filename=filename, document=data
                    ),
                    send_text=lambda _: None,
                )
                if result["reply"]:
                    return Reply(text=result["reply"])
                return Reply(filename=sent["filename"], document=sent["document"])
            case _:
                return Reply(messages.HELP)

    def _month_summary(self, now: datetime) -> str:
        month = self._free(now)
        if month.start:
            return self._pool_summary(month, now)
        return messages.MONTH.format(
            used=fmt(month.used_pt),
            budget=fmt(month.budget_pt),
            remaining=fmt(month.remaining_pt),
            count=len(month.free_rows),
        )

    def _pool_summary(self, pool: Month, now: datetime) -> str:
        days = self.runway(pool, now)["runway_days"]
        unsplit = sum(row["amount_pt"] for row in self.unsplit_income(now))
        return messages.join(
            messages.POOL.format(
                start=pool.start,
                used=fmt(pool.used_pt),
                budget=fmt(pool.budget_pt),
                remaining=fmt(pool.remaining_pt),
                count=len(pool.free_rows),
            ),
            messages.RUNWAY.format(days=days) if days is not None else "",
            messages.UNSPLIT.format(amount=fmt(unsplit)) if unsplit else "",
        )

    def _last(self) -> str:
        rows = self.store.newest_transactions(LAST_COUNT)
        if not rows:
            return messages.LAST_EMPTY
        lines = "\n".join(
            messages.last_line(row["date"], policy.display_amount(row), row["note"]) for row in rows
        )
        return messages.LAST.format(n=len(rows), lines=lines)

    def _undo(self) -> str:
        rows = self.store.newest_transactions(1)
        if not rows:
            return messages.NOTHING_TO_UNDO
        group = rows[0].get("group_id")
        together = self.store.rows("transactions", f"group_id eq '{group}'") if group else rows
        for row in together:
            self.store.merge("transactions", row["RowKey"], {"deleted": True})
        return messages.UNDONE.format(
            what=messages.what(policy.display_amount(rows[0]), rows[0]["note"])
        )

    def _people(self) -> str:
        balances = policy.person_balances(self.store.rows("transactions", "deleted eq false"))
        names = {row["RowKey"]: row["name"] for row in self.store.rows("people")}
        lines = [
            f"• {messages.balance_line(names.get(key, key), pt)}"
            for key, pt in sorted(balances.items())
            if pt
        ]
        return (
            messages.PEOPLE_LIST.format(lines="\n".join(lines)) if lines else messages.PEOPLE_EMPTY
        )

    def _set_budget(self, argument: str, now: datetime) -> str:
        amount = policy.parse_amount(argument)
        if not amount or amount > MAX_BUDGET_PT:
            return messages.BUDGET_INVALID
        self._config()
        self.store.merge("plans", dates.current_month(now), {"free_pt": amount})
        self.store.merge("state", "config", {"monthly_budget_pt": amount})
        return messages.BUDGET_SET.format(budget=fmt(amount))

    def _export(self, argument: str, now: datetime) -> Reply:
        period = argument or dates.current_month(now)
        if period == "all":
            rows = self.store.rows("transactions", "deleted eq false")
        elif EXPORT_MONTH.fullmatch(period):
            rows = self._month_rows(period)
        else:
            return Reply(messages.EXPORT_INVALID)
        if not rows:
            return Reply(messages.EXPORT_EMPTY)
        from falousi import export

        return Reply(filename=f"falousi-{period}.csv", document=export.transactions_csv(rows))

    def month(self, now: datetime) -> Month:
        return self._month(now)

    def free(self, now: datetime, live_rows: list[dict[str, Any]] | None = None) -> Month:
        return self._free(now, create=False, live_rows=live_rows)

    def mode(self) -> str:
        return self._config(create=False).get("budget_mode", "monthly")

    def set_mode(self, mode: str, now: datetime) -> None:
        """Switching to income starts a fresh pool today."""
        if mode not in MODES:
            raise ValueError("mode")
        if mode == self.mode():
            return
        self._config()
        fields: dict[str, Any] = {"budget_mode": mode}
        if mode == "income":
            fields |= {
                "pool_start": dates.local_date(now),
                "pool_opening_pt": 0,
                "pool_base_pt": 0,
                "pool_alert80": False,
                "pool_alert100": False,
            }
        self.store.merge("state", "config", fields)

    def set_pool_opening(self, amount_pt: int, now: datetime) -> Month:
        """Store a one-off starting balance on the income pool."""
        if not isinstance(amount_pt, int) or amount_pt < 0:
            raise ValueError("amount")
        self._config()
        self.store.merge("state", "config", {"pool_opening_pt": amount_pt})
        pool = self._free(now)
        if pool.start:
            self.store.merge(
                "state",
                "config",
                {
                    "pool_base_pt": pool.remaining_pt,
                    "pool_alert80": False,
                    "pool_alert100": False,
                },
            )
        return pool

    def splits(self, live_rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        """Applied splits that still count: live income with matching amount."""
        rows = self.store.rows("allocations")
        if not rows:
            return []
        if live_rows is None:
            oldest = max(row["RowKey"] for row in rows)
            live = self.store.rows(
                "transactions", f"RowKey le '{oldest}' and kind eq 'income' and deleted eq false"
            )
        else:
            live = [row for row in live_rows if row["kind"] == "income"]
        amounts = {row["RowKey"]: row["amount_pt"] for row in live}
        return [row for row in rows if amounts.get(row["RowKey"]) == row["income_pt"]]

    def split_of(self, income_key: str) -> dict[str, Any] | None:
        """The split of one income while it still counts, else None."""
        row = self.store.get("allocations", income_key)
        income = self.store.get("transactions", income_key) if row else None
        valid = bool(
            row
            and income
            and not income.get("deleted")
            and income["kind"] == "income"
            and income["amount_pt"] == row["income_pt"]
        )
        return row if valid else None

    def unsplit_income(
        self, now: datetime, live_rows: list[dict[str, Any]] | None = None
    ) -> list[dict[str, Any]]:
        """Income dated shortly before pool start or later that has no applied split."""
        config = self._config(create=False)
        if config.get("budget_mode") != "income":
            return []
        since = (
            date.fromisoformat(config["pool_start"]) - timedelta(days=INCOME_LOOKBACK_DAYS)
        ).isoformat()
        split = {row["RowKey"] for row in self.splits(live_rows=live_rows)}
        rows = (
            live_rows
            if live_rows is not None
            else self.store.transactions_since(dates.day_start_ms(since))
        )
        start = config["pool_start"]
        return [
            row
            for row in rows
            if row["kind"] == "income"
            and row["amount_pt"] > 0
            and row["date"] >= since
            and row["RowKey"] not in split
            and not (row.get("import_id") and row["date"] < start)
        ]

    def split_prefill(self, income_pt: int, now: datetime) -> dict[str, Any]:
        """Last applied split's proportions, or this month's plan proportions."""
        goal_ids = {row["RowKey"] for row in self.store.rows("goals", "status eq 'active'")}
        last = max(self.splits(), key=lambda row: row["created_utc"], default=None)
        if last:
            split = {name: last[f"{name}_pt"] for name in planner.SPLIT_BUCKETS} | {
                "goals": json.loads(last["goals"])
            }
            return planner.scaled_split(split, last["income_pt"], income_pt, goal_ids)
        plan = self.store.get("plans", dates.current_month(now)) or {}
        split = {name: plan.get(f"{name}_pt", 0) for name in planner.SPLIT_BUCKETS} | {
            "goals": planner.allocations(plan)
        }
        return planner.scaled_split(split, plan.get("income_pt", 0), income_pt, goal_ids)

    def save_allocation(
        self, income_key: str, split: dict[str, Any], source: str, now: datetime
    ) -> dict[str, Any]:
        """Apply a split of one income and reset alert threshold base."""
        income = self.store.get("transactions", income_key)
        if (
            not income
            or income.get("deleted")
            or income["kind"] != "income"
            or income["amount_pt"] <= 0
        ):
            raise ValueError("income")
        if self.split_of(income_key):
            raise ValueError("already split")
        void = self.store.get("allocations", income_key)
        goal_ids = {row["RowKey"] for row in self.store.rows("goals", "status eq 'active'")}
        left = planner.check_split(split, income["amount_pt"], goal_ids)
        row: dict[str, Any] = {
            "income_id": income_key,
            "income_pt": income["amount_pt"],
            "income_date": income["date"],
            "date": dates.local_date(now),
            "goals": json.dumps(split.get("goals") or {}),
            "unassigned_pt": left,
            "source": source,
            "created_utc": now.isoformat(),
        } | {f"{name}_pt": split.get(name, 0) for name in planner.SPLIT_BUCKETS}
        if void:
            kept = (
                "income_pt",
                "created_utc",
                "source",
                "goals",
                *(f"{name}_pt" for name in planner.SPLIT_BUCKETS),
            )
            row["voided"] = json.dumps({name: void.get(name) for name in kept})
        self.store.put("allocations", income_key, row)
        pool = self._free(now)
        if pool.start:
            self.store.merge(
                "state",
                "config",
                {
                    "pool_base_pt": pool.remaining_pt,
                    "pool_alert80": False,
                    "pool_alert100": False,
                },
            )
        return row | {"RowKey": income_key}

    def runway(
        self, pool: Month, now: datetime, live_rows: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """Days the pool lasts at the average daily free spend of the last PACE_DAYS."""
        today = date.fromisoformat(dates.local_date(now))
        since = (today - timedelta(days=PACE_DAYS - 1)).isoformat()
        rows = (
            live_rows
            if live_rows is not None
            else self.store.transactions_since(dates.day_start_ms(since))
        )
        spent = sum(
            policy.free_delta(row)
            for row in rows
            if row["kind"] in ("free", "refund") and row["date"] >= since
        )
        view = planner.runway(pool.remaining_pt, spent, PACE_DAYS)
        days = view["runway_days"]
        until = (today + timedelta(days=days)).isoformat() if days is not None else None
        return view | {"until": until}

    def month_rows(self, key: str) -> list[dict[str, Any]]:
        return self._month_rows(key)

    def budget(self, key: str) -> int:
        return self._budget(key, create=False)

    def default_account(self) -> str:
        return next(row["RowKey"] for row in self.read_accounts() if row.get("is_default"))

    def failure_text(self) -> str:
        return messages.FAILURE

    def _month_rows(
        self, key: str, live_rows: list[dict[str, Any]] | None = None
    ) -> list[dict[str, Any]]:
        rows = (
            live_rows
            if live_rows is not None
            else self.store.transactions_since(dates.month_start_ms(key))
        )
        return [row for row in rows if row["date"].startswith(key)]

    def _month(
        self,
        now: datetime,
        create: bool = True,
        live_rows: list[dict[str, Any]] | None = None,
    ) -> Month:
        key = dates.current_month(now)
        free = [
            row
            for row in self._month_rows(key, live_rows=live_rows)
            if row["kind"] in ("free", "refund")
        ]
        return Month(key, free, self._budget(key, create=create))

    def _free(
        self,
        now: datetime,
        create: bool = True,
        live_rows: list[dict[str, Any]] | None = None,
    ) -> Month:
        """This calendar month's free pool, or income-mode pool since pool_start."""
        config = self._config(create=create)
        if config.get("budget_mode") != "income":
            return self._month(now, create=create, live_rows=live_rows)
        start = config["pool_start"]
        rows = (
            live_rows
            if live_rows is not None
            else self.store.transactions_since(dates.day_start_ms(start))
        )
        free = [row for row in rows if row["kind"] in ("free", "refund") and row["date"] >= start]
        opening = config.get("pool_opening_pt", 0) or 0
        applied = [row for row in self.splits(live_rows=live_rows) if row["date"] >= start]
        split_in = sum(row["free_pt"] for row in applied)
        return Month(
            dates.current_month(now),
            free,
            opening + split_in,
            start,
            opening_pt=opening,
            split_in_pt=split_in,
            split_count=len(applied),
        )

    def _budget(self, key: str, create: bool = True) -> int:
        plan = self.store.get("plans", key)
        if plan and "free_pt" in plan:
            return plan["free_pt"]
        config = self._config(create=create)
        budget = config["monthly_budget_pt"]
        if not create and self.store.get("state", "config") is None:
            return budget
        self.store.merge("plans", key, self._carried_split(key) | {"free_pt": budget})
        return budget

    def _carried_split(self, key: str) -> dict[str, Any]:
        earlier = [plan for plan in self.store.rows("plans") if plan["RowKey"] < key]
        if not earlier:
            return {}
        latest = max(earlier, key=lambda plan: plan["RowKey"])
        allocations: dict[str, int] = {}
        if self.mode() == "income":
            latest = latest | {"goal_allocations": "{}"}
        splits = self.splits()
        for goal in self.store.rows("goals", "status eq 'active'"):
            left = planner.goal_view(goal, earlier, key, splits)["left_pt"]
            amount = min(left, planner.allocations(latest).get(goal["RowKey"], 0))
            if amount:
                allocations[goal["RowKey"]] = amount
        carried = {
            name: latest[name]
            for name in ("income_pt", "fixed_pt", "invest_pt", "safety_pt")
            if name in latest
        }
        return carried | {"goal_allocations": json.dumps(allocations)}

    def _alerts(self, month: Month, categories: list[str], now: datetime) -> str:
        config = self._config()
        if month.start:
            return self._pool_alerts(month, config, categories, now)
        same_month = config.get("alerts_sent_month") == month.key
        sent80 = bool(same_month and config.get("alert80_sent", False))
        sent100 = bool(same_month and config.get("alert100_sent", False))
        fired = policy.budget_alert(month.used_pt, month.budget_pt, sent80, sent100)
        lines: list[str] = []
        if fired == 100:
            sent100 = True
            over = -month.remaining_pt
            lines.append(
                messages.ALERT_NEGATIVE.format(abs_remaining=fmt(over))
                if over
                else messages.ALERT_100
            )
        elif fired == 80:
            sent80 = True
            lines.append(messages.ALERT_80.format(days_left=dates.days_left(now)))

        limit_alerts, limit_lines = self._limit_alerts(month, config, categories)
        lines += limit_lines
        if lines:
            self.store.merge(
                "state",
                "config",
                {
                    "alerts_sent_month": month.key,
                    "alert80_sent": sent80,
                    "alert100_sent": sent100,
                    "limit_alerts": json.dumps(limit_alerts, ensure_ascii=False),
                },
            )
        return "\n".join(lines)

    def _pool_alerts(
        self, pool: Month, config: dict[str, Any], categories: list[str], now: datetime
    ) -> str:
        base = config.get("pool_base_pt", 0)
        sent80 = bool(config.get("pool_alert80", False))
        sent100 = bool(config.get("pool_alert100", False))
        fired = policy.budget_alert(base - pool.remaining_pt, base, sent80, sent100)
        lines: list[str] = []
        if fired == 100:
            over = -pool.remaining_pt
            lines.append(
                messages.POOL_NEGATIVE.format(abs_remaining=fmt(over))
                if over
                else messages.POOL_100
            )
        elif fired == 80:
            lines.append(messages.POOL_80.format(remaining=fmt(pool.remaining_pt)))
        limit_alerts, limit_lines = self._limit_alerts(self._month(now), config, categories)
        fields: dict[str, Any] = (
            {"pool_alert80": sent80 or fired == 80, "pool_alert100": sent100 or fired == 100}
            if fired
            else {}
        )
        if limit_lines:
            fields["limit_alerts"] = json.dumps(limit_alerts, ensure_ascii=False)
        if fields:
            self.store.merge("state", "config", fields)
        return "\n".join(lines + limit_lines)

    def _limit_alerts(
        self, month: Month, config: dict[str, Any], categories: list[str]
    ) -> tuple[dict[str, str], list[str]]:
        lines: list[str] = []
        limit_alerts: dict[str, str] = json.loads(config.get("limit_alerts", "{}"))
        all_nodes = taxonomy.load_nodes(self.store)
        seen_ids: set[str] = set()
        for cat in categories:
            node = taxonomy.resolve_node(all_nodes, cat)
            if node:
                seen_ids.update(node.get("ancestors", [node["id"]]))
        for nid in sorted(seen_ids):
            node = all_nodes.get(nid)
            if not node:
                continue
            legacy_row = self.store.get("categories", policy.category_key(node["canonical"]))
            limit = node.get("limit_pt") or (legacy_row.get("limit_pt") if legacy_row else None)
            if not limit or limit_alerts.get(nid) == month.key:
                continue
            used = sum(
                policy.my_share(row)
                for row in month.free_rows
                if (
                    row.get("category_id")
                    and taxonomy.is_descendant(all_nodes, row["category_id"], nid)
                )
                or policy.in_category(
                    row.get("category", ""), policy.category_key(node["canonical"])
                )
            )
            if used > limit:
                limit_alerts[nid] = month.key
                lines.append(
                    messages.CATEGORY_LIMIT.format(
                        category=node["canonical"], used=fmt(used), limit=fmt(limit)
                    )
                )
        return limit_alerts, lines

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
        except Exception as err:  # noqa: BLE001 — backup failure notice must never mask error
            log.error("backup alert failed: %s", type(err).__name__)

    def send_backup(
        self, now: datetime, send_document: Any = None, send_text: Any = None
    ) -> dict[str, Any]:
        """Create and deliver the v2 backup document; never fail silently."""
        deliver = send_document or self._send_document
        notify = send_text or self._send_text
        filename = f"falousi-backup-{dates.local_date(now)}.json.gz"
        from falousi import export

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
        except Exception as error:  # noqa: BLE001 — log error class only, notify owner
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
        from falousi import export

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
        from falousi import export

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
        from falousi import export

        result = export.restore(self.store, data, force=force)
        self.bust_caches()
        return result
