"""Dashboard analytics aggregation and cached query route."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from falousi import planner
from falousi.api.helpers import (
    DASHBOARD_CACHE_MAX,
    DASHBOARD_LIMITS,
    DASHBOARD_WINDOWS,
    HISTORY_MONTHS,
    Invalid,
    Response,
    _ApiHost,
    _json,
    _month,
    _text,
)
from falousi.domain import dates, policy
from falousi.storage import store as store_mod


class DashboardRoutesMixin(_ApiHost):
    """Build and cache dashboard financial analytics payloads."""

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
                and (not cat_key or policy.in_category(row.get("category", ""), cat_key))
            ]
            dash_budget_pt = month_state.budget_pt
            dash_used_pt = (
                sum(policy.free_delta(row) for row in free_pool)
                if (account or cat_key)
                else month_state.used_pt
            )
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
            and (not cat_key or policy.in_category(row.get("category", ""), cat_key))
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

    def dashboard(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        today = now.astimezone(dates.TZ).date()
        write_version = getattr(self.store, "_write_version", 0)
        if self._dashboard_cache_version != write_version:
            self._dashboard_cache.clear()
            self._dashboard_cache_version = write_version
        cache_key = (
            today.isoformat(),
            tuple(sorted((k, str(v)) for k, v in (query or {}).items())),
        )
        cached_body = self._dashboard_cache.get(cache_key)
        if cached_body is not None:
            return Response(200, cached_body, content_type="application/json; charset=utf-8")

        self.core._config(create=False)
        range_kind, key, window, kinds, basis, limit, sort = self._parse_dashboard_params(
            query, now
        )
        accounts = self.core.read_accounts()
        categories_rows = self.store.rows("categories")
        valuations = self.store.rows("valuations")
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        plans = self.store.rows("plans")

        account = _text(query.get("account", ""), "account", 40)
        if account and account not in {row["RowKey"] for row in accounts}:
            raise Invalid("account")
        category = _text(query.get("category", ""), "category", policy.CATEGORY_MAX)
        cat_key = policy.category_key(category) if category else ""

        all_rows = (
            self.store.rows("transactions", "deleted eq false") if range_kind == "all" else None
        )
        try:
            bounds = planner.resolve_range(
                range_kind, key, query.get("from", ""), query.get("to", ""), all_rows or [], today
            )
        except ValueError as error:
            raise Invalid(
                str(error) if str(error) in ("range", "from", "to") else "date"
            ) from error

        anchor = bounds["anchor_month"]
        dropdown_anchor = max(anchor, dates.current_month(now))
        config = self.core._config(create=False)
        is_income = config.get("budget_mode") == "income"
        pool_start = config.get("pool_start", "") if is_income else ""
        budget = 0 if is_income else self.core.budget(anchor)
        trend_months = planner.recent_months(anchor, window)
        select_months = planner.recent_months(dropdown_anchor, max(HISTORY_MONTHS, window))
        rows = self._load_dashboard_rows(bounds, trend_months, anchor, pool_start, all_rows)
        history = planner.month_history(
            rows,
            plans,
            trend_months,
            budget,
            account=account,
            cat_key=cat_key,
            basis=basis,
            include_budget=not is_income,
        )
        this_month = history[-1]
        analytics_kinds = (*kinds, "refund") if "free" in kinds else kinds
        period_all = planner.filter_rows(rows, bounds["start"], bounds["end"], account=account)
        period_spend = planner.filter_rows(
            rows,
            bounds["start"],
            bounds["end"],
            kinds=analytics_kinds,
            account=account,
            cat_key=cat_key,
        )
        prev_rows = (
            planner.filter_rows(rows, bounds["prev_start"], bounds["prev_end"], account=account)
            if bounds["prev_start"]
            else []
        )
        prev_spend = (
            planner.filter_rows(
                rows,
                bounds["prev_start"],
                bounds["prev_end"],
                kinds=analytics_kinds,
                account=account,
                cat_key=cat_key,
            )
            if bounds["prev_start"]
            else []
        )
        pace_start = query.get("pace_start") or config.get("pace_start", "")
        (
            pool_start,
            dash_budget_pt,
            dash_used_pt,
            dash_remaining_pt,
            on_track,
            series_budget_pt,
        ) = self._dashboard_pace_state(
            is_income=is_income,
            rows=rows,
            this_month=this_month,
            budget=budget,
            anchor=anchor,
            today=today,
            account=account,
            cat_key=cat_key,
            pace_start=pace_start,
            bounds_range=bounds["range"],
            now=now,
        )
        cat_filter = lambda r: (  # noqa: E731  # concise row filter predicate for period summaries
            not cat_key
            or r["kind"] == "income"
            or policy.in_category(r.get("category", ""), cat_key)
        )
        summary = planner.period_summary(
            [r for r in period_all if cat_filter(r)],
            [r for r in prev_rows if cat_filter(r)],
            bounds,
            analytics_kinds,
            basis=basis,
        )
        series = planner.period_series(
            period_spend, prev_spend, bounds, series_budget_pt, basis=basis
        )
        from falousi import cat_analytics, taxonomy

        nodes_v2 = taxonomy.compute_paths(categories_rows)
        merchants_rows = self.store.rows("merchants") if "merchants" in store_mod.PARTITIONS else ()
        rules_rows = self.store.rows("catrules") if "catrules" in store_mod.PARTITIONS else ()
        open_props = self.store.rows("proposals", "status eq 'open'")
        cat_analytics_payload = cat_analytics.build_category_analytics(
            period_rows=period_spend,
            prev_rows=prev_spend,
            all_rows=rows,
            nodes=nodes_v2,
            bounds=bounds,
            trend_months=trend_months,
            kinds=kinds,
            account=account,
            basis=basis,
            baseline=query.get("baseline") or "prev",
            merchants=merchants_rows,
            rules=rules_rows,
            open_proposals=open_props,
        )

        response = _json(
            {
                "mode": "income" if is_income else "monthly",
                "pool_start": pool_start,
                "month": anchor,
                "months": select_months[::-1],
                "budget_pt": dash_budget_pt,
                "used_pt": dash_used_pt,
                "remaining_pt": dash_remaining_pt,
                "fixed_pt": this_month["fixed_pt"],
                "goal_pt": this_month["goal_pt"],
                "income_pt": this_month["income_pt"],
                "on_track": on_track,
                "history": history,
                "top_notes": planner.top_notes(period_spend, basis=basis, limit=limit, sort=sort),
                "top_items": planner.top_items(period_spend, basis=basis, limit=limit, sort=sort),
                "top_merchants": planner.top_merchants(
                    period_spend,
                    merchants=merchants_rows,
                    basis=basis,
                    limit=limit,
                    sort=sort,
                ),
                "categories": planner.by_category(
                    period_spend,
                    categories_rows,
                    basis=basis,
                    limit=limit if limit != planner.TOP_NOTES else None,
                    sort=sort,
                ),
                "category_analytics": cat_analytics_payload,
                "net_worth": planner.net_worth_history(
                    accounts, rows, valuations, trend_months, trades
                ),
                "money": planner.money_now(accounts, rows, valuations, trades),
                "period": {
                    "range": bounds["range"],
                    "from": bounds["start"].isoformat(),
                    "to": bounds["end"].isoformat(),
                    "days": summary["days"],
                    "anchor_month": anchor,
                },
                "summary": summary,
                "basis_formula": planner.basis_totals(period_spend),
                "cashflow_formula": planner.cashflow_formula(this_month),
                "series": series,
                "by_account": planner.spending_by_account(
                    accounts,
                    period_all,
                    rows,
                    kinds=analytics_kinds,
                    cat_key=cat_key,
                    basis=basis,
                ),
                "by_weekday": planner.spending_by_weekday(
                    period_spend, bounds["start"], bounds["end"], basis=basis
                ),
                "filter_options": {
                    "accounts": [
                        {
                            "id": row["RowKey"],
                            "name": row["name"],
                            "type": row["type"],
                            "archived": bool(row.get("archived")),
                        }
                        for row in accounts
                    ],
                    "categories": sorted({row["canonical"] for row in categories_rows}),
                    "people": [{"key": key, "name": name} for key, name in self._names().items()],
                },
                "prefs": self._dashboard_prefs(),
            }
        )
        if getattr(self.store, "_write_version", 0) == write_version:
            if len(self._dashboard_cache) >= DASHBOARD_CACHE_MAX:
                self._dashboard_cache.clear()
            self._dashboard_cache[cache_key] = response.body
        return response
