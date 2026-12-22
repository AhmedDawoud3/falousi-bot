"""Planner (goals, income splits, paths) and dashboard preference routes."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi import planner, proposals, usage
from falousi.api.helpers import (
    DASHBOARD_PREF_KEYS,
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
from falousi.domain import dates
from falousi.storage.parallel import run_parallel


def _group_open_splits(open_proposals: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in open_proposals:
        if row.get("type") != "allocation":
            continue
        income_id = json.loads(row["payload"]).get("income_id")
        if income_id:
            grouped.setdefault(str(income_id), []).append(row)
    return grouped


def _prefill_from_loaded(
    income_pt: int,
    goal_ids: set[str],
    last_split: dict[str, Any] | None,
    current_plan: dict[str, Any],
) -> dict[str, Any]:
    if last_split:
        split = {name: last_split[f"{name}_pt"] for name in planner.SPLIT_BUCKETS} | {
            "goals": json.loads(last_split["goals"])
        }
        return planner.scaled_split(split, last_split["income_pt"], income_pt, goal_ids)
    split = {name: current_plan.get(f"{name}_pt", 0) for name in planner.SPLIT_BUCKETS} | {
        "goals": planner.allocations(current_plan)
    }
    return planner.scaled_split(split, current_plan.get("income_pt", 0), income_pt, goal_ids)


class PlannerRoutesMixin(_ApiHost):
    """Handle planner, goals, plans, paths, income splits, and dashboard preferences."""

    def _money(self) -> dict[str, int]:
        rows = self.store.rows("transactions", "deleted eq false")
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        return planner.money_now(
            self.core.read_accounts(), rows, self.store.rows("valuations"), trades
        )

    def _planner_preload(self) -> dict[str, Any]:
        return run_parallel(
            {
                "rows_live": lambda: self.store.rows("transactions", "deleted eq false"),
                "goals": lambda: self.store.rows("goals"),
                "plans": lambda: self.store.rows("plans"),
                "allocations": lambda: self.store.rows("allocations"),
                "open_proposals": lambda: self.store.rows("proposals", "status eq 'open'"),
                "trades": lambda: self.store.rows("trades"),
                "valuations": lambda: self.store.rows("valuations"),
                "paths": lambda: self.store.rows("paths"),
                "config": lambda: self.store.get("state", "config"),
                "accounts": lambda: self.store.rows("accounts"),
            }
        )

    def planner_view(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        month = _month(query.get("month") or dates.current_month(now))
        loaded = self._planner_preload()
        config = loaded["config"] or {"monthly_budget_pt": self.core.settings.budget_default_pt}
        mode = config.get("budget_mode", "monthly")
        is_income = mode == "income"
        plans = loaded["plans"]
        if not is_income and not any(row["RowKey"] == month for row in plans):
            self.core.budget(month)
            plans = self.store.rows("plans")
        plan = next((row for row in plans if row["RowKey"] == month), {}) if not is_income else {}
        rows_live = loaded["rows_live"]
        splits = self.core.splits(live_rows=rows_live)
        all_goals = loaded["goals"]
        goals = [planner.goal_view(goal, plans, month, splits) for goal in all_goals]
        goals.sort(key=lambda goal: (goal["status"] != "active", goal["priority"]))
        trades = [row for row in loaded["trades"] if not row.get("deleted")]
        money = planner.money_now(
            self.core.read_accounts(), rows_live, loaded["valuations"], trades
        )
        income = plan.get("income_pt", 0)
        spoken_for = plan.get("free_pt", 0) + plan.get("fixed_pt", 0)
        monthly_saving = 0 if is_income else income - spoken_for
        goals_left = sum(goal["left_pt"] for goal in goals if goal["status"] == "active")
        today = now.astimezone(dates.TZ).date()
        paths = [
            planner.path_figures(path, money, monthly_saving, goals_left, today)
            for path in loaded["paths"]
        ]
        unsplit_rows = self.core.unsplit_income(now, live_rows=rows_live)
        active_goal_ids = {goal["RowKey"] for goal in all_goals if goal.get("status") == "active"}
        last_split = max(splits, key=lambda row: row["created_utc"], default=None)
        current_month = dates.current_month(now)
        current_plan = next((row for row in plans if row["RowKey"] == current_month), {})
        open_splits_map = _group_open_splits(loaded["open_proposals"])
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
                "unsplit": [
                    self._unsplit_view(
                        row,
                        now,
                        open_splits=open_splits_map.get(row["RowKey"], []),
                        goal_ids=active_goal_ids,
                        last_split=last_split,
                        current_plan=current_plan,
                    )
                    for row in unsplit_rows
                ],
                "splits": [
                    self._split_view(row)
                    for row in sorted(splits, key=lambda row: row["created_utc"], reverse=True)[
                        :SPLITS_SHOWN
                    ]
                ],
            }
        )

    def _unsplit_view(
        self,
        row: dict[str, Any],
        now: datetime,
        *,
        open_splits: list[dict[str, Any]] | None = None,
        goal_ids: set[str] | None = None,
        last_split: dict[str, Any] | None = None,
        current_plan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        waiting = (
            proposals.open_splits(self.store, row["RowKey"]) if open_splits is None else open_splits
        )
        prefill = (
            self.core.split_prefill(row["amount_pt"], now)
            if goal_ids is None or current_plan is None
            else _prefill_from_loaded(row["amount_pt"], goal_ids, last_split, current_plan)
        )
        return {
            "id": row["RowKey"],
            "date": row["date"],
            "amount_pt": row["amount_pt"],
            "note": row.get("note", ""),
            "prefill": prefill,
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
