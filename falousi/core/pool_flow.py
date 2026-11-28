"""Income-mode spending pool, allocations, runway, and pool threshold alerts."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from falousi import planner
from falousi.core.shared import INCOME_LOOKBACK_DAYS, MODES, PACE_DAYS, Month, _CoreBase
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt


class PoolFlowMixin(_CoreBase):
    """Manage income-mode budget pools, splits, allocations, runway, and pool alerts."""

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
