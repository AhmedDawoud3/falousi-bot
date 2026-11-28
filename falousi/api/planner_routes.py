"""Planner (goals, income splits, paths), dashboard, and analytics routes."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any
from uuid import uuid4

from falousi import planner, proposals, usage
from falousi.api.helpers import (
    DASHBOARD_CACHE_MAX,
    DASHBOARD_LIMITS,
    DASHBOARD_PREF_KEYS,
    DASHBOARD_WINDOWS,
    HISTORY_MONTHS,
    MAX_PREFS_CHARS,
    SPLITS_SHOWN,
    Invalid,
    Response,
    _ApiHost,
    _date,
    _empty,
    _json,
    _month,
    _pt,
    _text,
)
from falousi.domain import dates, policy
from falousi.storage import store as store_mod


class PlannerRoutesMixin(_ApiHost):
    """Handle planner, goals, plans, paths, income splits, and dashboard endpoints."""

    def _money(self) -> dict[str, int]:
        rows = self.store.rows("transactions", "deleted eq false")
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        return planner.money_now(
            self.core.read_accounts(), rows, self.store.rows("valuations"), trades
        )

    def planner_view(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        month = _month(query.get("month") or dates.current_month(now))
        mode = self.core.mode()
        is_income = mode == "income"
        if not is_income:
            self.core.budget(month)
        plans = self.store.rows("plans")
        plan = next((row for row in plans if row["RowKey"] == month), {}) if not is_income else {}
        splits = self.core.splits()
        goals = [planner.goal_view(goal, plans, month, splits) for goal in self.store.rows("goals")]
        goals.sort(key=lambda goal: (goal["status"] != "active", goal["priority"]))
        money = self._money()
        income = plan.get("income_pt", 0)
        spoken_for = plan.get("free_pt", 0) + plan.get("fixed_pt", 0)
        monthly_saving = 0 if is_income else income - spoken_for
        goals_left = sum(goal["left_pt"] for goal in goals if goal["status"] == "active")
        today = now.astimezone(dates.TZ).date()
        paths = [
            planner.path_figures(path, money, monthly_saving, goals_left, today)
            for path in self.store.rows("paths")
        ]
        return _json(
            {
                "month": month,
                "plan": None
                if is_income
                else {
                    "income_pt": income,
                    "free_pt": plan.get("free_pt", 0),
                    "fixed_pt": plan.get("fixed_pt", 0),
                    "invest_pt": plan.get("invest_pt", 0),
                    "safety_pt": plan.get("safety_pt", 0),
                    "goal_allocations": planner.allocations(plan),
                },
                "goals": goals,
                "paths": paths,
                "money": money,
                "monthly_saving_pt": monthly_saving,
                "goals_left_pt": goals_left,
                "budget_mode": mode,
                "unsplit": [self._unsplit_view(row, now) for row in self.core.unsplit_income(now)],
                "splits": [
                    self._split_view(row)
                    for row in sorted(splits, key=lambda row: row["created_utc"], reverse=True)[
                        :SPLITS_SHOWN
                    ]
                ],
            }
        )

    def _unsplit_view(self, row: dict[str, Any], now: datetime) -> dict[str, Any]:
        waiting = proposals.open_splits(self.store, row["RowKey"])
        return {
            "id": row["RowKey"],
            "date": row["date"],
            "amount_pt": row["amount_pt"],
            "note": row.get("note", ""),
            "prefill": self.core.split_prefill(row["amount_pt"], now),
            "proposal": waiting[0]["RowKey"] if waiting else None,
        }

    @staticmethod
    def _split_view(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["RowKey"],
            "date": row["date"],
            "income_pt": row["income_pt"],
            "unassigned_pt": row["unassigned_pt"],
            "source": row.get("source", ""),
            "goals": json.loads(row["goals"]),
        } | {f"{name}_pt": row[f"{name}_pt"] for name in planner.SPLIT_BUCKETS}

    def suggest_budget_view(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        income_pt = _pt(data.get("income"), "income")
        config = self.core._config(create=False)
        mode = data.get("mode") or config.get("budget_mode", "monthly")
        if mode not in ("monthly", "income"):
            raise Invalid("mode")
        note = _text(data.get("note") or "", "note", 400)
        lang = "en" if data.get("lang") == "en" else "ar"
        if usage.over_cap(self.store, now):
            return _json({"error": "ai_cap"}, 429)
        splits = self.core.splits()
        ctx = planner.budget_calculator_context(
            self.store, income_pt, mode, now, note=note, splits=splits
        )
        raw = self.suggest_budget(ctx, lang=lang) if self.suggest_budget else None
        if raw is None:
            return _json({"error": "unavailable"}, 503)
        norm = planner.normalize_budget_suggestion(raw, income_pt, ctx["goals"])
        return _json({"ok": True, "income_pt": income_pt} | norm)

    def split_income(self, income_key: str, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        goals = {key: _pt(value, "goal", 0) for key, value in (data.get("goals") or {}).items()}
        split = {name: _pt(data.get(name, 0), name, 0) for name in planner.SPLIT_BUCKETS} | {
            "goals": {key: pt for key, pt in goals.items() if pt}
        }
        try:
            row = self.core.save_allocation(income_key, split, "manual", now)
        except ValueError as error:
            raise Invalid(str(error)) from error
        for waiting in proposals.open_splits(self.store, income_key):
            self.store.merge("proposals", waiting["RowKey"], {"status": "rejected"})
        return _json(self._split_view(row))

    def add_goal(self, *, body: bytes, **_: Any) -> Response:
        data = self._body(body)
        goal_id = uuid4().hex[:8]
        self.store.merge(
            "goals",
            goal_id,
            {
                "name": _text(data.get("name"), "name", 60, True),
                "price_pt": _pt(data.get("price")),
                "priority": int(data.get("priority") or 0),
                "status": "active",
            },
        )
        return _json({"id": goal_id})

    def edit_goal(self, goal_id: str, *, body: bytes, **_: Any) -> Response:
        data = self._body(body)
        fields: dict[str, Any] = {}
        if "name" in data:
            fields["name"] = _text(data["name"], "name", 60, True)
        if "price" in data:
            fields["price_pt"] = _pt(data["price"])
        if "priority" in data:
            fields["priority"] = int(data["priority"])
        if "status" in data:
            if data["status"] not in ("active", "bought", "dropped"):
                raise Invalid("status")
            fields["status"] = data["status"]
        if not self.store.get("goals", goal_id):
            return _empty(404)
        self.store.merge("goals", goal_id, fields)
        return _json({"ok": True})

    def delete_goal(self, goal_id: str, **_: Any) -> Response:
        if not self.store.get("goals", goal_id):
            return _empty(404)
        self.store.merge("goals", goal_id, {"status": "dropped"})
        return _json({"ok": True})

    def save_plan(self, month: str, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        _month(month)
        known = {goal["RowKey"] for goal in self.store.rows("goals")}
        allocation = {
            key: _pt(value, "allocation", 0)
            for key, value in (data.get("goal_allocations") or {}).items()
            if key in known
        }
        fields = {
            "goal_allocations": json.dumps(allocation),
            "income_pt": _pt(data.get("income", 0), "income", 0),
            "free_pt": _pt(data.get("free", 0), "free", 0),
            "fixed_pt": _pt(data.get("fixed", 0), "fixed", 0),
            "invest_pt": _pt(data.get("invest", 0), "invest", 0),
            "safety_pt": _pt(data.get("safety", 0), "safety", 0),
        }
        self.store.merge("plans", month, fields)
        if month == dates.current_month(now):
            self.store.merge("state", "config", {"monthly_budget_pt": fields["free_pt"]})
        return _json({"ok": True})

    def _path_fields(self, data: dict[str, Any]) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if "name" in data:
            fields["name"] = _text(data["name"], "name", 60, True)
        if "income_end_date" in data:
            fields["income_end_date"] = (
                _date(data["income_end_date"]) if data["income_end_date"] else ""
            )
        if "monthly_cost" in data:
            fields["monthly_cost_pt"] = _pt(data["monthly_cost"], "monthly_cost", 0)
        if "upfront_cost" in data:
            fields["upfront_cost_pt"] = _pt(data["upfront_cost"], "upfront_cost", 0)
        if "months" in data:
            fields["months"] = max(0, int(data["months"]))
        if "notes" in data:
            fields["notes"] = _text(data["notes"], "notes", 400)
        return fields

    def add_path(self, *, body: bytes, **_: Any) -> Response:
        fields = self._path_fields(self._body(body))
        if "name" not in fields:
            raise Invalid("name")
        path_id = uuid4().hex[:8]
        self.store.merge("paths", path_id, fields)
        return _json({"id": path_id})

    def edit_path(self, path_id: str, *, body: bytes, **_: Any) -> Response:
        if not self.store.get("paths", path_id):
            return _empty(404)
        self.store.merge("paths", path_id, self._path_fields(self._body(body)))
        return _json({"ok": True})

    def delete_path(self, path_id: str, **_: Any) -> Response:
        if self.store.get("paths", path_id):
            self.store.delete("paths", path_id)
        return _json({"ok": True})

    def _dashboard_prefs(self) -> dict[str, Any] | None:
        row = self.store.get("state", "dashboard-prefs")
        if not row or not row.get("data"):
            return None
        try:
            loaded = json.loads(row["data"])
            return loaded if isinstance(loaded, dict) else None
        except ValueError:
            return None

    def save_dashboard_prefs(self, *, body: bytes, **_: Any) -> Response:
        data = self._body(body)
        if not isinstance(data, dict):
            raise Invalid("prefs")
        prefs = {key: data[key] for key in DASHBOARD_PREF_KEYS if key in data}
        encoded = json.dumps(prefs, ensure_ascii=False)
        if len(encoded) > MAX_PREFS_CHARS:
            raise Invalid("prefs")
        self.store.put("state", "dashboard-prefs", {"data": encoded})
        return _json({"ok": True, "prefs": prefs})

    def categories_analytics(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        resp = self.dashboard(query=query, now=now)
        data = json.loads(resp.body)
        return _json(
            data["category_analytics"]
            | {
                "period": data["period"],
                "month": data["month"],
                "months": data["months"],
                "filter_options": data["filter_options"],
            }
        )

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
        if all_rows is not None:
            rows = all_rows
        else:
            date_candidates = [
                bounds["start"],
                bounds["prev_start"],
                date.fromisoformat(f"{trend_months[0]}-01"),
                date.fromisoformat(f"{anchor}-01"),
            ]
            if pool_start:
                date_candidates.append(date.fromisoformat(pool_start))
            earliest = min(d for d in date_candidates if d)
            rows = (
                self.store.transactions_since(dates.day_start_ms(earliest.isoformat()))
                if earliest > date(1970, 1, 1)
                else self.store.rows("transactions", "deleted eq false")
            )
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
            series_budget_pt = dash_budget_pt if bounds["range"] == "month" else 0
        else:
            free_anchor = [
                row
                for row in rows
                if row["kind"] in ("free", "refund")
                and row["date"].startswith(anchor)
                and (not account or row.get("account") == account)
                and (not cat_key or policy.in_category(row.get("category", ""), cat_key))
            ]
            dash_budget_pt = this_month["budget_pt"]
            dash_used_pt = this_month["used_pt"]
            dash_remaining_pt = this_month["budget_pt"] - this_month["used_pt"]
            on_track = planner.spending_pace(
                free_anchor, budget, anchor, today, pace_start=pace_start
            )
            series_budget_pt = budget
        summary = planner.period_summary(
            [
                row
                for row in period_all
                if not cat_key
                or row["kind"] == "income"
                or policy.in_category(row.get("category", ""), cat_key)
            ],
            [
                row
                for row in prev_rows
                if not cat_key
                or row["kind"] == "income"
                or policy.in_category(row.get("category", ""), cat_key)
            ],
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
