"""Dashboard analytics aggregation and cached query route."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from falousi import planner
from falousi.api.dashboard_helpers import DashboardHelpersMixin
from falousi.api.helpers import (
    DASHBOARD_CACHE_MAX,
    HISTORY_MONTHS,
    Invalid,
    Response,
    _json,
    _text,
)
from falousi.domain import dates, policy
from falousi.storage import store as store_mod
from falousi.storage.parallel import run_parallel

_DASHBOARD_TABLES = (
    "transactions",
    "accounts",
    "categories",
    "merchants",
    "valuations",
    "trades",
    "plans",
    "allocations",
    "catrules",
    "proposals",
    "state",
)


class DashboardRoutesMixin(DashboardHelpersMixin):
    """Build and cache dashboard financial analytics payloads."""

    def _dashboard_version(self) -> Any:
        if hasattr(self.store, "table_version"):
            return self.store.table_version(*_DASHBOARD_TABLES)
        return getattr(self.store, "_write_version", 0)

    def _dashboard_preload(self) -> dict[str, Any]:
        tasks: dict[str, Any] = {
            "accounts": lambda: self.store.rows("accounts"),
            "categories": lambda: self.store.rows("categories"),
            "valuations": lambda: self.store.rows("valuations"),
            "trades": lambda: self.store.rows("trades"),
            "plans": lambda: self.store.rows("plans"),
            "config": lambda: self.store.get("state", "config"),
            "open_props": lambda: self.store.rows("proposals", "status eq 'open'"),
        }
        if "merchants" in store_mod.PARTITIONS:
            tasks["merchants"] = lambda: self.store.rows("merchants")
        if "catrules" in store_mod.PARTITIONS:
            tasks["catrules"] = lambda: self.store.rows("catrules")
        return run_parallel(tasks)

    def dashboard(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        today = now.astimezone(dates.TZ).date()
        user_id = getattr(self.store, "user_id", "owner")
        table_ver = self._dashboard_version()
        cache_key = (
            user_id,
            table_ver,
            today.isoformat(),
            tuple(sorted((k, str(v)) for k, v in (query or {}).items())),
        )
        cached_body = self._dashboard_cache.get(cache_key)
        if cached_body is not None:
            return Response(200, cached_body, content_type="application/json; charset=utf-8")

        range_kind, key, window, kinds, basis, limit, sort = self._parse_dashboard_params(
            query, now
        )
        loaded = self._dashboard_preload()
        accounts = self.core.read_accounts()
        categories_rows = loaded["categories"]
        valuations = loaded["valuations"]
        trades = [row for row in loaded["trades"] if not row.get("deleted")]
        plans = loaded["plans"]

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
        config = loaded["config"] or {"monthly_budget_pt": self.core.settings.budget_default_pt}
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
            not cat_key or r["kind"] == "income" or planner.row_in_category(r, cat_key)
        )
        summary = planner.period_summary(
            [r for r in period_all if cat_filter(r)],
            [r for r in prev_rows if cat_filter(r)],
            bounds,
            analytics_kinds,
            basis=basis,
            cat_key=cat_key,
        )
        series = planner.period_series(
            period_spend, prev_spend, bounds, series_budget_pt, basis=basis, cat_key=cat_key
        )
        from falousi import cat_analytics, taxonomy

        nodes_v2 = taxonomy.compute_paths(categories_rows)
        merchants_rows = loaded.get("merchants", ())
        rules_rows = loaded.get("catrules", ())
        open_props = loaded["open_props"]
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
        if self._dashboard_version() == table_ver:
            if len(self._dashboard_cache) >= DASHBOARD_CACHE_MAX:
                self._dashboard_cache.clear()
            self._dashboard_cache[cache_key] = response.body
        return response
