"""Proposals: owner-approved mutations with strict check/apply handlers per type."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi import planner
from falousi.domain import dates
from falousi.domain.money import to_pt
from falousi.storage.store import time_key

SPLIT_FIELDS = ("free", "income", "fixed", "invest", "safety")
ACCOUNT_TYPES = ("cash", "bank", "wallet", "investment")


class Refused(Exception):
    """The proposal could not be created; message returns to the model."""


def save(
    store: Any,
    kind: str,
    payload: Any,
    reason: str,
    run_id: str,
    now: datetime,
) -> str:
    key = time_key(dates.epoch_ms(now), uuid4().hex[:8])
    fields = {
        "run_id": run_id,
        "type": kind,
        "payload": json.dumps(payload, ensure_ascii=False),
        "reason": reason,
        "status": "open",
        "created_utc": now.isoformat(),
    }
    store.merge("proposals", key, fields)
    return key


def open_splits(store: Any, income_key: str) -> list[dict[str, Any]]:
    rows = store.rows("proposals", "status eq 'open' and type eq 'allocation'")
    return [row for row in rows if json.loads(row["payload"]).get("income_id") == income_key]


def check(core: Any, args: Any) -> dict[str, Any]:
    """Validate proposal arguments and return stored payload, or raise Refused."""
    return CHECKS[args.type](core, args)


def apply(core: Any, kind: str, payload: dict[str, Any], now: datetime) -> None:
    """Apply an approved proposal, raising ValueError if invalid."""
    APPLY[kind](core, payload, now)


def _income_to_split(core: Any, income_id: str | None) -> dict[str, Any]:
    income = core.store.get("transactions", income_id or "")
    if (
        not income
        or income.get("deleted")
        or income["kind"] != "income"
        or income["amount_pt"] <= 0
    ):
        raise Refused("income_id is not an income entry.")
    if core.split_of(income["RowKey"]) or open_splits(core.store, income["RowKey"]):
        raise Refused("That income is already split or has a split waiting.")
    return income


def _goal_amounts(args: Any) -> dict[str, int]:
    values = [
        args.free,
        args.fixed,
        args.invest,
        args.safety,
        *(g.amount for g in args.goals or []),
    ]
    if any(value is not None and value < 0 for value in values):
        raise Refused("Amounts can't be negative.")
    goals: dict[str, int] = {}
    for goal in args.goals or []:
        goals[goal.goal_id] = goals.get(goal.goal_id, 0) + to_pt(goal.amount)
    return goals


def _check_allocation(core: Any, args: Any) -> dict[str, Any]:
    income = _income_to_split(core, args.income_id)
    names = {row["RowKey"]: row["name"] for row in core.store.rows("goals", "status eq 'active'")}
    goals = _goal_amounts(args)
    split: dict[str, Any] = {
        name: to_pt(getattr(args, name) or 0) for name in planner.SPLIT_BUCKETS
    } | {"goals": goals}
    try:
        left = planner.check_split(split, income["amount_pt"], set(names))
    except ValueError as error:
        reasons = {
            "goal": "Unknown or inactive goal id.",
            "over income": "The amounts add up to more than the income.",
        }
        raise Refused(reasons.get(str(error), "Invalid amounts.")) from error
    return (
        {"income_id": income["RowKey"], "income": income["amount_pt"], "date": income["date"]}
        | {name: split[name] for name in planner.SPLIT_BUCKETS}
        | {
            "goals": [{"id": key, "name": names[key], "pt": pt} for key, pt in goals.items()],
            "unassigned": left,
        }
    )


def _apply_allocation(core: Any, payload: dict[str, Any], now: datetime) -> None:
    split: dict[str, Any] = {name: payload[name] for name in planner.SPLIT_BUCKETS} | {
        "goals": {goal["id"]: goal["pt"] for goal in payload["goals"]}
    }
    core.save_allocation(payload["income_id"], split, "ai", now)


def _check_mode(core: Any, args: Any) -> dict[str, Any]:
    if not args.mode or args.mode == core.mode():
        raise Refused("A mode proposal needs the other mode.")
    return {"mode": args.mode}


def _apply_mode(core: Any, payload: dict[str, Any], now: datetime) -> None:
    core.set_mode(payload["mode"], now)


def _named(args: Any) -> str:
    name = (args.name or "").strip()
    if not name or args.amount is None:
        raise Refused(f"An {args.type} proposal needs a name and an amount.")
    return name


def _check_account(_core: Any, args: Any) -> dict[str, Any]:
    return {
        "name": _named(args),
        "type": args.account_type or "bank",
        "opening_balance_pt": to_pt(args.amount),
    }


def _apply_account(core: Any, payload: dict[str, Any], _now: datetime) -> None:
    account_type = payload["type"] if payload["type"] in ACCOUNT_TYPES else "bank"
    fields = {
        "name": payload["name"][:40],
        "type": account_type,
        "is_default": False,
        "opening_balance_pt": max(0, int(payload["opening_balance_pt"])),
        "archived": False,
    }
    core.store.merge("accounts", uuid4().hex[:8], fields)


def _check_goal(_core: Any, args: Any) -> dict[str, Any]:
    name = _named(args)
    if not args.amount:
        raise Refused("A goal needs a price above zero.")
    return {"name": name, "price_pt": to_pt(args.amount), "priority": args.priority or 0}


def _apply_goal(core: Any, payload: dict[str, Any], _now: datetime) -> None:
    fields = {
        "name": payload["name"][:60],
        "price_pt": max(1, int(payload["price_pt"])),
        "priority": int(payload.get("priority") or 0),
        "status": "active",
    }
    core.store.merge("goals", uuid4().hex[:8], fields)


def _check_profile(_core: Any, args: Any) -> dict[str, Any]:
    profile = (args.profile_text or "").strip()
    if not profile:
        raise Refused("A profile proposal needs the new text.")
    return {"profile": profile}


def _apply_profile(core: Any, payload: dict[str, Any], _now: datetime) -> None:
    core.store.merge("state", "config", {"profile": payload["profile"][:4000]})


def _check_split(_core: Any, args: Any) -> dict[str, Any]:
    amounts = {name: getattr(args, name) for name in SPLIT_FIELDS}
    payload = {name: to_pt(val) for name, val in amounts.items() if val is not None and val >= 0}
    if "free" not in payload and args.type == "budget":
        raise Refused("A budget proposal needs the new free number.")
    if not payload:
        raise Refused("A split proposal needs at least one amount.")
    return payload


def _apply_split(core: Any, payload: dict[str, Any], now: datetime) -> None:
    month = dates.current_month(now)
    core.budget(month)
    allowed = {f"{name}_pt": payload[name] for name in SPLIT_FIELDS if name in payload}
    core.store.merge("plans", month, allowed)
    if "free_pt" in allowed:
        core.store.merge("state", "config", {"monthly_budget_pt": allowed["free_pt"]})


def _apply_email_review(core: Any, payload: dict[str, Any], now: datetime) -> None:
    for trade in payload.get("trades", []):
        core.save_trade(
            trade,
            trade.get("date") or dates.local_date(now),
            "email",
            payload.get("ref", ""),
            now,
        )
    if payload.get("balance_pt") is not None:
        core.save_valuation(
            core.default_investment_account(),
            "",
            payload["balance_pt"],
            dates.local_date(now),
            "email",
            now,
        )


def _apply_sms_confirm(core: Any, payload: dict[str, Any], now: datetime) -> None:
    core.commit_confirmed_sms(payload, now)


def _apply_sms_match(core: Any, payload: dict[str, Any], now: datetime) -> None:
    core.merge_sms_match(payload["target_id"], payload["sms"], now)


def _apply_sms_reimburse(core: Any, payload: dict[str, Any], now: datetime) -> None:
    core.link_reimbursement(
        payload["expense_id"],
        payload["transfer_id"],
        payload.get("person", ""),
        now,
    )


def _apply_cat_split(core: Any, payload: dict[str, Any], now: datetime) -> None:
    from falousi.categories import taxonomy
    from falousi.storage.audit import Audit

    run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
    audit = Audit(core.store)
    taxonomy.split_leaf_node(
        core.store,
        audit,
        run_id,
        payload["parent_id"],
        payload.get("children") or [],
        payload.get("reassignments") or [],
        now,
    )


def _apply_cat_rule_suggest(core: Any, payload: dict[str, Any], now: datetime) -> None:
    from falousi.categories import rules

    validated = rules.CategoryRuleInput.model_validate(payload)
    rid = f"cr_{uuid4().hex[:8]}"
    core.store.merge(
        "catrules",
        rid,
        validated.model_dump()
        | {"created_utc": now.isoformat(), "hits": int(payload.get("hits") or 0)},
    )


def _apply_friend_split(core: Any, payload: dict[str, Any], now: datetime) -> None:
    core.apply_friend_split(payload, now)


def _apply_friend_request(core: Any, payload: dict[str, Any], now: datetime) -> None:
    core.decide_friend_request(str(payload.get("from_user_id") or ""), True, now)


def on_reject(core: Any, kind: str, payload: dict[str, Any], now: datetime) -> None:
    """Clean up cross-user state when a proposal is rejected."""
    if kind == "friend_request":
        core.decide_friend_request(str(payload.get("from_user_id") or ""), False, now)


CHECKS: dict[str, Callable[[Any, Any], dict[str, Any]]] = {
    "allocation": _check_allocation,
    "mode": _check_mode,
    "account": _check_account,
    "goal": _check_goal,
    "profile": _check_profile,
    "budget": _check_split,
    "split": _check_split,
}

APPLY: dict[str, Callable[[Any, dict[str, Any], datetime], None]] = {
    "allocation": _apply_allocation,
    "mode": _apply_mode,
    "account": _apply_account,
    "goal": _apply_goal,
    "profile": _apply_profile,
    "budget": _apply_split,
    "split": _apply_split,
    "email_review": _apply_email_review,
    "sms_confirm": _apply_sms_confirm,
    "sms_match": _apply_sms_match,
    "sms_reimburse": _apply_sms_reimburse,
    "cat_split": _apply_cat_split,
    "cat_rule_suggest": _apply_cat_rule_suggest,
    "friend_split": _apply_friend_split,
    "friend_request": _apply_friend_request,
}
