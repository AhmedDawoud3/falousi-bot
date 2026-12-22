"""Home dashboard, login, security headers, and origin verification routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from falousi import planner
from falousi.api.helpers import (
    RECENT_ENTRIES,
    SECURITY_HEADERS,
    Response,
    _ApiHost,
    _empty,
    _entry_sort_key,
    _json,
    entry_view,
)
from falousi.domain import dates, merchant_identity, policy
from falousi.storage.parallel import run_parallel

_MISSING = object()


def _merchant_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    active = sorted(
        (r for r in rows if not r.get("merged_into") and r.get("name")),
        key=lambda r: (-(int(r.get("count") or 0)), str(r.get("name") or "")),
    )
    return [
        {
            "id": str(row["RowKey"]),
            "name": (norm := merchant_identity.ensure_bilingual_fields(row))["name"],
            "name_en": norm["name_en"],
            "name_ar": norm["name_ar"],
            "aliases": policy.merchant_aliases(row),
        }
        for row in active
    ]


class HomeRoutesMixin(_ApiHost):
    """Serve the legacy `/login` redirect and main Home dashboard payload."""

    def _origin_ok(self, headers: dict[str, Any]) -> bool:
        return str(headers.get("origin", "")).rstrip("/") == self.base_url

    @staticmethod
    def _secured(response: Response) -> Response:
        response.headers = SECURITY_HEADERS | response.headers
        return response

    def _login(
        self,
        method: str,
        query: dict[str, Any],
        headers: dict[str, Any],
        body: bytes,
        now: datetime,
    ) -> Response:
        if method == "GET":
            return Response(303, headers={"Location": "/"})
        return _empty(405)

    @staticmethod
    def _home_formula(month: Any, days_in_period: int) -> tuple[str, dict[str, Any]]:
        if month.start:
            pool_state = "empty" if (month.budget_pt == 0 and month.split_count == 0) else "active"
            return pool_state, planner.pool_formula_inputs(
                mode="income",
                pool_opening_pt=month.opening_pt,
                split_in_pt=month.split_in_pt,
                spent_pt=month.used_pt,
                budget_pt=month.budget_pt,
                remaining_pt=month.remaining_pt,
                days_in_period=days_in_period,
            )
        return "", planner.pool_formula_inputs(
            mode="monthly",
            pool_opening_pt=0,
            split_in_pt=month.budget_pt,
            spent_pt=month.used_pt,
            budget_pt=month.budget_pt,
            remaining_pt=month.remaining_pt,
            days_in_period=days_in_period,
        )

    def _bank_snapshot(
        self,
        account_views: list[dict[str, Any]],
        liquid_pt: int,
        snap: Any = _MISSING,
    ) -> dict[str, Any] | None:
        snap = self.store.get("state", "bank_snapshot") if snap is _MISSING else snap
        if not snap or snap.get("balance_pt") is None:
            return None
        cash_accs = [
            acc for acc in account_views if not acc.get("archived") and acc.get("type") == "cash"
        ]
        bank_accs = [
            acc for acc in account_views if not acc.get("archived") and acc.get("type") == "bank"
        ]
        est_cash_pt = (
            sum(acc["balance_pt"] for acc in cash_accs)
            if (bank_accs and cash_accs)
            else max(0, liquid_pt - int(snap["balance_pt"]))
        )
        return {
            "balance_pt": int(snap["balance_pt"]),
            "card_last4": snap.get("card_last4", ""),
            "date": snap.get("date", ""),
            "time": snap.get("time", ""),
            "estimated_cash_pt": est_cash_pt,
        }

    def _home_preload(self) -> dict[str, Any]:
        return run_parallel(
            {
                "rows_live": lambda: self.store.rows("transactions", "deleted eq false"),
                "people": lambda: self.store.rows("people"),
                "config": lambda: self.store.get("state", "config"),
                "pending": lambda: self.store.get("state", "pending"),
                "allocations": lambda: self.store.rows("allocations"),
                "active_goals": lambda: self.store.rows("goals", "status eq 'active'"),
                "plans": lambda: self.store.rows("plans"),
                "valuations": lambda: self.store.rows("valuations"),
                "trades": lambda: self.store.rows("trades"),
                "merchants": lambda: self.store.rows("merchants"),
                "categories": lambda: self.store.rows("categories"),
                "accounts": lambda: self.store.rows("accounts"),
                "friends": self._my_friends,
                "bank_snapshot": lambda: self.store.get("state", "bank_snapshot"),
                "insight": (
                    (lambda: self.store.get("state", "insight")) if self.agent else (lambda: None)
                ),
            }
        )

    def home(self, *, query: dict[str, Any] | None = None, now: datetime, **_: Any) -> Response:
        loaded = self._home_preload()
        rows_live = loaded["rows_live"]
        month = self.core.free(now, live_rows=rows_live)
        rows = sorted(rows_live, key=_entry_sort_key, reverse=True)[:RECENT_ENTRIES]
        names = {row["RowKey"]: row["name"] for row in loaded["people"]}
        pending = self.core.pending_question(now)
        unsplit = self.core.unsplit_income(now, live_rows=rows_live)
        today = now.astimezone(dates.TZ).date()
        config = loaded["config"] or {"monthly_budget_pt": self.core.settings.budget_default_pt}
        pace_start = (query or {}).get("pace_start") or config.get("pace_start", "")
        on_track = planner.spending_pace(
            month.free_rows,
            month.budget_pt,
            month.key,
            today,
            pool_start=month.start,
            pace_start=pace_start,
        )
        pool_state, formula = self._home_formula(month, on_track["days_in_period"])
        active_goals = loaded["active_goals"]
        if active_goals:
            plans = loaded["plans"]
            splits = self.core.splits(live_rows=rows_live)
            goals = sorted(
                (planner.goal_view(goal, plans, month.key, splits) for goal in active_goals),
                key=lambda goal: goal["priority"],
            )[:4]
        else:
            goals = []
        valuations = loaded["valuations"]
        trades = [row for row in loaded["trades"] if not row.get("deleted")]
        account_views = self._account_views(rows=rows_live, valuations=valuations, trades=trades)
        money = planner.money_now(self.core.read_accounts(), rows_live, valuations, trades)
        liquid_pt = sum(
            acc["balance_pt"]
            for acc in account_views
            if not acc.get("archived") and acc.get("liquid")
        )
        valued_inv = [
            acc
            for acc in account_views
            if not acc.get("archived") and not acc.get("liquid") and acc["has_valuation"]
        ]
        investments_pt = sum(acc["value_pt"] for acc in valued_inv) if valued_inv else None
        investments_at_cost = bool(valued_inv) and any(acc.get("at_cost") for acc in valued_inv)
        merchant_items = _merchant_items(loaded["merchants"])
        return _json(
            {
                "mode": "income" if month.start else "monthly",
                "pool_start": month.start,
                "pace_start": config.get("pace_start", ""),
                "pool_state": pool_state,
                "pool_opening_pt": month.opening_pt,
                "split_in_pt": month.split_in_pt,
                "formula": formula,
                "unsplit_pt": sum(row["amount_pt"] for row in unsplit),
                "unsplit_count": len(unsplit),
                "month": month.key,
                "budget_pt": month.budget_pt,
                "used_pt": month.used_pt,
                "remaining_pt": month.remaining_pt,
                "count": len(month.free_rows),
                "guidance": (
                    self.core.runway(month, now, live_rows=rows_live)
                    if month.start
                    else planner.guidance(month.used_pt, month.budget_pt, now)
                ),
                "on_track": on_track,
                "goals": goals,
                "pending": pending,
                "pending_choices": self.core.pending_choices(now),
                "pending_type": (self.core.pending_question_meta(now) or {}).get("type", ""),
                "recent": [entry_view(row, names) for row in rows],
                "accounts": account_views,
                "liquid_pt": liquid_pt,
                "investments_pt": investments_pt,
                "investments_at_cost": investments_at_cost,
                "net_worth_pt": money["total_pt"],
                "categories": sorted(row["canonical"] for row in loaded["categories"]),
                "merchants": sorted({item["name"] for item in merchant_items}),
                "merchant_items": merchant_items,
                "people": [{"key": key, "name": name} for key, name in names.items()],
                "friends": loaded["friends"],
                "reads_screenshots": bool(self.read_screenshot),
                "bank_snapshot": self._bank_snapshot(
                    account_views, liquid_pt, snap=loaded["bank_snapshot"]
                ),
                "insight": (loaded["insight"] or {}).get("text", "") if self.agent else "",
                "empty": False if rows_live else self.core.is_empty_for_restore(),
            }
        )
