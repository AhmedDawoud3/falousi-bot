"""Read-only tool handlers for querying validated financial state."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from falousi import planner
from falousi.agent.tools.formatters import (
    _category_view,
    _merchant_summary,
    _receipt_view,
    _shown,
    _top_merchant_view,
    format_entry,
)
from falousi.domain import dates, investments, merchant_identity, policy
from falousi.domain.money import fmt, to_pt

QUERY_LIMIT = 200
MERCHANTS_LIMIT = 100


def _canon_merchant_id(row: dict[str, Any], alias_index: dict[str, dict[str, Any]]) -> str:
    name = str(row.get("merchant") or "").strip()
    cands = (
        str(row.get("merchant_id") or "").strip(),
        str(row.get("merchant_key") or "").strip(),
        policy.merchant_key(name) if name else "",
    )
    for cand in cands:
        hit = alias_index.get(cand) if cand else None
        if hit is not None:
            return str(hit.get("RowKey") or "").strip()
    return ""


def _unindexed_merchant_match(row: dict[str, Any], raw: str, mkey: str, norm: str) -> bool:
    if str(row.get("merchant_id") or "").strip() == raw:
        return True
    name = str(row.get("merchant") or "")
    row_mk = str(row.get("merchant_key") or "").strip()
    if mkey and mkey in (row_mk, policy.merchant_key(name)):
        return True
    return bool(norm and norm == policy.normalize(name))


def _filter_by_merchant(
    rows: list[dict[str, Any]], query: str, merchants: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    raw = query.strip()
    if not raw:
        return rows
    alias_index = merchant_identity.build_alias_index(merchants)
    mkey = policy.merchant_key(raw)
    target = alias_index.get(raw) or (alias_index.get(mkey) if mkey else None)
    if target is not None:
        target_id = str(target.get("RowKey") or "").strip()
        return [r for r in rows if _canon_merchant_id(r, alias_index) == target_id]
    norm = policy.normalize(raw)
    return [r for r in rows if _unindexed_merchant_match(r, raw, mkey, norm)]


class ReadOpsMixin:
    core: Any
    store: Any

    def _guard(self, run_id: str) -> Any:
        raise NotImplementedError

    def _input_key(self, label: str) -> str:
        raise NotImplementedError

    def _entry(self, row: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
        return format_entry(row, names)

    def _names(self) -> dict[str, str]:
        return {row["RowKey"]: row["name"] for row in self.store.rows("people")}

    def _free_rows(self, month: str) -> list[dict[str, Any]]:
        return [row for row in self.core.month_rows(month) if row["kind"] == "free"]

    @staticmethod
    def _category_view(node: dict[str, Any]) -> dict[str, Any]:
        return _category_view(node)

    def _money(self) -> dict[str, int]:
        return planner.money_now(
            self.store.rows("accounts"),
            self.store.rows("transactions", "deleted eq false"),
            self.store.rows("valuations"),
            self.store.rows("trades"),
        )

    def _tool_MonthSummary(self, args: Any, _run: str, now: datetime) -> dict[str, Any]:
        pool = self.core.free(now)
        if pool.start and args.month in (None, dates.current_month(now)):
            runway = self.core.runway(pool, now)
            return {
                "mode": "income",
                "pool_start": pool.start,
                "split_into_free": fmt(pool.budget_pt),
                "used": fmt(pool.used_pt),
                "remaining": fmt(pool.remaining_pt),
                "entries": len(pool.free_rows),
                "average_free_per_day_last_30_days": fmt(runway["pace_per_day_pt"]),
                "days_it_lasts_at_that_pace": runway["runway_days"],
                "unsplit_income": fmt(
                    sum(row["amount_pt"] for row in self.core.unsplit_income(now))
                ),
            }
        month = args.month or dates.current_month(now)
        free = self._free_rows(month)
        budget = self.core.budget(month)
        used = sum(policy.my_share(row) for row in free)
        summary: dict[str, Any] = {
            "month": month,
            "used": fmt(used),
            "budget": fmt(budget),
            "remaining": fmt(budget - used),
            "entries": len(free),
        }
        if month == dates.current_month(now):
            guide = planner.guidance(used, budget, now)
            summary |= {
                "safe_per_day": fmt(guide["safe_per_day_pt"]),
                "days_left": guide["days_left"],
                "projected_month_end": fmt(guide["projected_pt"])
                if guide["projected_pt"] is not None
                else None,
                "run_out_date": guide["run_out_date"],
            }
        return summary

    def _apply_query_filters(self, rows: list[dict[str, Any]], args: Any) -> list[dict[str, Any]]:
        if args.category:
            key = self._input_key(args.category)
            rows = [r for r in rows if planner.row_in_category(r, key)]
        if args.note_contains:
            needle = policy.normalize(args.note_contains)
            rows = [r for r in rows if needle in policy.normalize(r.get("note", ""))]
        if args.kind:
            rows = [r for r in rows if r["kind"] == args.kind]
        if args.merchant:
            rows = _filter_by_merchant(rows, args.merchant, self.core.catalog_merchants())
        return rows

    def _tool_QueryTransactions(self, args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        rows = (
            self.store.rows("transactions", "deleted eq false")
            if not args.month
            else self.core.month_rows(args.month)
        )
        rows = self._apply_query_filters(rows, args)
        self._guard(_run).seen(rows)
        names = self._names()
        out: dict[str, Any] = {
            "count": len(rows),
            "total_my_share": fmt(sum(policy.my_share(row) for row in rows)),
            "entries": [self._entry(row, names) for row in rows[:QUERY_LIMIT]],
        }
        if args.category:
            cat_key = self._input_key(args.category)
            out["matched_category_total"] = fmt(
                sum(planner.row_category_pt(row, cat_key, "mine") for row in rows)
            )
        return out

    def _tool_SpendingBy(self, args: Any, _run: str, now: datetime) -> dict[str, Any]:
        free = self._free_rows(args.month or dates.current_month(now))
        if args.group == "note":
            return {
                "groups": [
                    {"note": row["note"], "total": fmt(row["total_pt"]), "count": row["count"]}
                    for row in planner.top_notes(free)
                ]
            }
        if args.group == "merchant":
            ranked = planner.top_merchants(free, self.core.catalog_merchants())
            return {"groups": [_top_merchant_view(row) for row in ranked]}
        return {
            "groups": [
                self._category_view(row)
                for row in planner.by_category(free, self.store.rows("categories"))
            ]
        }

    def _tool_ListMerchants(self, _args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        active = [
            m for m in self.core.catalog_merchants() if not str(m.get("merged_into") or "").strip()
        ]
        ranked = sorted(
            active,
            key=lambda row: (-int(row.get("count") or 0), str(row.get("name") or "")),
        )
        return {"merchants": [_merchant_summary(row) for row in ranked[:MERCHANTS_LIMIT]]}

    def _tool_Categories(self, _args: Any, _run: str, now: datetime) -> dict[str, Any]:
        tree = planner.by_category(
            self._free_rows(dates.current_month(now)), self.store.rows("categories")
        )
        totals = {node["key"]: node for node in planner.flat_categories(tree)}
        rows = sorted(
            self.store.rows("categories"),
            key=lambda row: policy.stored_parts(row.get("canonical") or ""),
        )
        empty = {"total_pt": 0}
        return {
            "categories": [
                self._category_view(
                    {
                        **row,
                        **(
                            totals.get(row["RowKey"])
                            or totals.get(policy.category_key(row.get("canonical") or ""), empty)
                        ),
                        "category": row.get("canonical") or "",
                        "limit_pt": row.get("limit_pt"),
                    }
                )
                for row in rows
                if row.get("canonical")
            ]
        }

    def _tool_GoalsAndPlan(self, _args: Any, _run: str, now: datetime) -> dict[str, Any]:
        month = dates.current_month(now)
        self.core.budget(month)
        plans = self.store.rows("plans")
        plan = next((row for row in plans if row["RowKey"] == month), {})
        splits = self.core.splits()
        goals = [planner.goal_view(goal, plans, month, splits) for goal in self.store.rows("goals")]
        return {
            "budget_mode": self.core.mode(),
            "goals": [
                {
                    "id": goal["id"],
                    "name": goal["name"],
                    "priority": goal["priority"],
                    "status": goal["status"],
                    "price": fmt(goal["price_pt"]),
                    "saved": fmt(goal["saved_pt"]),
                    "left": fmt(goal["left_pt"]),
                    "ready": goal["ready"],
                    "ready_month": goal["ready_month"],
                }
                for goal in goals
            ],
            "plan": {
                name: fmt(plan.get(f"{name}_pt", 0))
                for name in ("income", "free", "fixed", "invest", "safety")
            },
        }

    def _tool_IncomePaths(self, _args: Any, _run: str, now: datetime) -> dict[str, Any]:
        month = dates.current_month(now)
        self.core.budget(month)
        plans = self.store.rows("plans")
        plan = next((row for row in plans if row["RowKey"] == month), {})
        saving = plan.get("income_pt", 0) - plan.get("free_pt", 0) - plan.get("fixed_pt", 0)
        splits = self.core.splits()
        goals_left = sum(
            view["left_pt"]
            for view in (
                planner.goal_view(goal, plans, month, splits)
                for goal in self.store.rows("goals", "status eq 'active'")
            )
        )
        today = now.astimezone(dates.TZ).date()
        money = self._money()
        paths = []
        for path in self.store.rows("paths"):
            view = planner.path_figures(path, money, saving, goals_left, today)
            paths.append(
                {
                    "name": view["name"],
                    "income_end_date": view["income_end_date"],
                    "salaries_left": view["salaries_left"],
                    "needed": fmt(view["needed_pt"]),
                    "normal": {
                        k: fmt(v) if k.endswith("_pt") else v for k, v in view["normal"].items()
                    },
                    "investments_down_20": {
                        k: fmt(v) if k.endswith("_pt") else v
                        for k, v in view["investments_down"].items()
                    },
                }
            )
        return {"paths": paths}

    def _tool_WhatIf(self, args: Any, _run: str, now: datetime) -> dict[str, Any]:
        if args.kind in ("purchase", "sell_investments") and args.amount < 0:
            return {"error": "That amount can't be negative."}
        month = dates.current_month(now)
        self.core.budget(month)
        plans = self.store.rows("plans")
        plan = next((row for row in plans if row["RowKey"] == month), {})
        splits = self.core.splits()
        goals = [
            planner.goal_view(goal, plans, month, splits)
            for goal in self.store.rows("goals", "status eq 'active'")
        ]
        goals.sort(key=lambda goal: goal["priority"] or 999)
        try:
            view = planner.what_if(args.kind, to_pt(args.amount), self._money(), plan, goals, month)
        except ValueError:
            return {"error": "That is more than is invested."}
        return {side: _shown(figures) for side, figures in view.items()}

    def _tool_Holdings(self, _args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        valuations = self.store.rows("valuations")

        def money(pt: int | None) -> str | None:
            return fmt(pt) if pt is not None else None

        return {
            "total_value": money(planner.invested_value(valuations)),
            "holdings": [
                {
                    "ticker": row["ticker"],
                    "asset_class": row["asset_class"],
                    "quantity": row["quantity"],
                    "average_cost": money(row["average_cost_pt"]),
                    "cost": money(row["cost_pt"]),
                    "realized": money(row["realized_pt"]),
                    "value": money(row["value_pt"]),
                    "unrealized": money(row["unrealized_pt"]),
                }
                for row in investments.holdings_view(trades, planner.latest_by_ticker(valuations))
            ],
        }

    def _tool_People(self, _args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        balances = policy.person_balances(self.store.rows("transactions", "deleted eq false"))
        names = self._names()
        return {
            "people": [
                {
                    "name": names.get(key, key),
                    "they_owe_owner": fmt(pt) if pt > 0 else "0",
                    "owner_owes": fmt(-pt) if pt < 0 else "0",
                }
                for key, pt in balances.items()
                if pt
            ]
        }

    def _tool_Accounts(self, _args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        accounts = self.store.rows("accounts")
        balances = policy.account_balances(
            accounts, self.store.rows("transactions", "deleted eq false")
        )
        return {
            "accounts": [
                {"name": row["name"], "type": row["type"], "balance": fmt(balances[row["RowKey"]])}
                for row in accounts
            ]
        }

    def _tool_Profile(self, _args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        return {"profile": (self.store.get("state", "config") or {}).get("profile", "")}

    def _tool_AgentNotes(self, _args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        return {
            "notes": [
                {"id": row["RowKey"], "text": row["text"]} for row in self.store.rows("agentnotes")
            ]
        }

    def _tool_Lessons(self, _args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        lessons: Sequence[dict[str, Any]] = sorted(
            self.store.rows("lessons"),
            key=lambda row: row.get("updated_utc", ""),
            reverse=True,
        )
        usual = policy.habits(self.store.newest_transactions(500))
        return {
            "corrections": [
                {
                    "lesson": policy.lesson_line(row),
                    "times": row.get("count", 1),
                    "last": row.get("updated_utc", "")[:10],
                }
                for row in lessons[:50]
            ],
            "habits": [policy.habit_line(habit) for habit in usual[:30]],
        }


__all__ = ["QUERY_LIMIT", "ReadOpsMixin", "_receipt_view", "_shown"]
