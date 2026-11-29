"""Dashboard parameter parsing, row range loading, and spending pace computation."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from falousi import planner
from falousi.api.helpers import (
    DASHBOARD_LIMITS,
    DASHBOARD_WINDOWS,
    HISTORY_MONTHS,
    Invalid,
    _ApiHost,
    _month,
)
from falousi.domain import dates, policy


class DashboardHelpersMixin(_ApiHost):
    """Parameter validation and period/pace helpers for DashboardRoutesMixin."""

    def _parse_dashboard_params(
        self, query: dict[str, Any], now: datetime
    ) -> tuple[str, str, int, tuple[str, ...], str, int, str]:
        range_kind = str(query.get("range") or "month")
        if range_kind not in planner.ANALYTICS_RANGES:
            raise Invalid("range")
        key = _month(query.get("month") or dates.current_month(now))
        try:
            window = int(query.get("window") or HISTORY_MONTHS)
        except ValueError as error:
            raise Invalid("window") from error
        if window not in DASHBOARD_WINDOWS:
            raise Invalid("window")
        raw_kinds = str(query.get("kinds") or "free")
        requested = [part.strip() for part in raw_kinds.split(",") if part.strip()]
        if not requested or any(k not in ("free", "fixed", "goal") for k in requested):
            raise Invalid("kinds")
        kinds = tuple(k for k in ("free", "fixed", "goal") if k in requested)
        basis = str(query.get("basis") or "mine")
        if basis not in ("mine", "gross"):
            raise Invalid("basis")
        try:
            limit = int(query.get("limit") or planner.TOP_NOTES)
        except ValueError as error:
            raise Invalid("limit") from error
        if limit not in DASHBOARD_LIMITS:
            raise Invalid("limit")
        sort = str(query.get("sort") or "amount")
        if sort not in ("amount", "count"):
            raise Invalid("sort")
        return range_kind, key, window, kinds, basis, limit, sort

    def _load_dashboard_rows(
        self,
        bounds: dict[str, Any],
        trend_months: list[str],
        anchor: str,
        pool_start: str,
        all_rows: list[dict[str, Any]] | None,
    ) -> list[dict[str, Any]]:
        if all_rows is not None:
            return all_rows
        date_candidates = [
            bounds["start"],
            bounds["prev_start"],
            date.fromisoformat(f"{trend_months[0]}-01"),
            date.fromisoformat(f"{anchor}-01"),
        ]
        if pool_start:
            date_candidates.append(date.fromisoformat(pool_start))
        earliest = min(d for d in date_candidates if d)
        if earliest > date(1970, 1, 1):
            return self.store.transactions_since(dates.day_start_ms(earliest.isoformat()))
        return self.store.rows("transactions", "deleted eq false")

    def _dashboard_pace_state(
        self,
        *,
        is_income: bool,
        rows: list[dict[str, Any]],
        this_month: dict[str, Any],
        budget: int,
        anchor: str,
        today: date,
        account: str,
        cat_key: str,
        pace_start: str,
        bounds_range: str,
        now: datetime,
    ) -> tuple[str, int, int, int, dict[str, Any], int]:
        if is_income:
            month_state = self.core.free(now, live_rows=rows)
            pool_start = month_state.start
            free_pool = [
                row
                for row in month_state.free_rows
                if (not account or row.get("account") == account)
                and (not cat_key or planner.row_in_category(row, cat_key))
            ]
            dash_budget_pt = month_state.budget_pt
            if cat_key:
                dash_used_pt = sum(
                    planner.row_category_pt(row, cat_key, "mine") for row in free_pool
                )
            elif account:
                dash_used_pt = sum(policy.free_delta(row) for row in free_pool)
            else:
                dash_used_pt = month_state.used_pt
            dash_remaining_pt = dash_budget_pt - dash_used_pt
            on_track = planner.spending_pace(
                free_pool,
                dash_budget_pt,
                anchor,
                today,
                pool_start=pool_start,
                pace_start=pace_start,
            )
            series_budget_pt = dash_budget_pt if bounds_range == "month" else 0
            return (
                pool_start,
                dash_budget_pt,
                dash_used_pt,
                dash_remaining_pt,
                on_track,
                series_budget_pt,
            )
        free_anchor = [
            row
            for row in rows
            if row["kind"] in ("free", "refund")
            and row["date"].startswith(anchor)
            and (not account or row.get("account") == account)
            and (not cat_key or planner.row_in_category(row, cat_key))
        ]
        on_track = planner.spending_pace(free_anchor, budget, anchor, today, pace_start=pace_start)
        return (
            "",
            this_month["budget_pt"],
            this_month["used_pt"],
            this_month["budget_pt"] - this_month["used_pt"],
            on_track,
            budget,
        )
