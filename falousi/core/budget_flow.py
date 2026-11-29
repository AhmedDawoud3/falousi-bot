"""Slash commands, monthly/pool budget resolution, and spending threshold alerts."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from typing import Any

from falousi import planner, taxonomy
from falousi.core.shared import (
    EXPORT_MONTH,
    LAST_COUNT,
    MAX_BUDGET_PT,
    Month,
    Reply,
    _CoreBase,
)
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt


class BudgetFlowMixin(_CoreBase):
    """Handle Telegram slash commands, monthly budgets, carried plans, and budget alerts."""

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
        from falousi.storage import export

        return Reply(filename=f"falousi-{period}.csv", document=export.transactions_csv(rows))

    def month(self, now: datetime) -> Month:
        return self._month(now)

    def free(self, now: datetime, live_rows: list[dict[str, Any]] | None = None) -> Month:
        return self._free(now, create=False, live_rows=live_rows)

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

    @staticmethod
    def _row_categories(row: dict[str, Any]) -> list[str]:
        cats = [str(row.get("category") or "")]
        rec = planner._parse_receipt_json(row)
        if rec:
            for ln in rec.get("lines") or ():
                if isinstance(ln, dict) and ln.get("category"):
                    cats.append(str(ln["category"]))
        return cats

    def _limit_alerts(
        self, month: Month, config: dict[str, Any], categories: list[str]
    ) -> tuple[dict[str, str], list[str]]:
        from falousi.categories.analytics_slices import row_category_slices

        lines: list[str] = []
        limit_alerts: dict[str, str] = json.loads(config.get("limit_alerts", "{}"))
        all_nodes = taxonomy.load_nodes(self.store)
        seen_ids: set[str] = set()
        for cat in categories:
            node = taxonomy.resolve_node(all_nodes, cat)
            if node:
                seen_ids.update(node.get("ancestors", [node["id"]]))
        if not seen_ids:
            return limit_alerts, lines
        by_cid: dict[str, int] = {}
        for row in month.free_rows:
            for scid, spt in row_category_slices(row, all_nodes, basis="mine"):
                by_cid[scid] = by_cid.get(scid, 0) + spt
        for nid in sorted(seen_ids):
            node = all_nodes.get(nid)
            if not node:
                continue
            legacy_row = self.store.get("categories", policy.category_key(node["canonical"]))
            limit = node.get("limit_pt") or (legacy_row.get("limit_pt") if legacy_row else None)
            if not limit or limit_alerts.get(nid) == month.key:
                continue
            nkey = policy.category_key(node["canonical"])
            used = sum(
                spt
                for scid, spt in by_cid.items()
                if scid == nid
                or taxonomy.is_descendant(all_nodes, scid, nid)
                or (
                    scid.startswith("legacy:")
                    and policy.in_category(scid.removeprefix("legacy:"), nkey)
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
