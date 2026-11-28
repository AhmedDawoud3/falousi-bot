"""Proposals: changes only the owner may make. Code checks a payload when it is proposed, and applies only the fields
its type allows when the owner approves. Each type's check and apply sit together, so a type changes in one place."""

import json
from uuid import uuid4

from falousi import dates, planner
from falousi.money import to_pt
from falousi.store import time_key

SPLIT_FIELDS = ("free", "income", "fixed", "invest", "safety")
ACCOUNT_TYPES = ("cash", "bank", "wallet", "investment")


class Refused(Exception):
    """The proposal can't be made; the message goes back to the model."""


def save(store, kind, payload, reason, run_id, now):
    key = time_key(dates.epoch_ms(now), uuid4().hex[:8])
    fields = {"run_id": run_id, "type": kind, "payload": json.dumps(payload, ensure_ascii=False), "reason": reason, "status": "open", "created_utc": now.isoformat()}
    store.merge("proposals", key, fields)
    return key


def open_splits(store, income_key):
    rows = store.rows("proposals", "status eq 'open' and type eq 'allocation'")
    return [row for row in rows if json.loads(row["payload"]).get("income_id") == income_key]


def check(core, args):
    """The payload a CreateProposal call means, checked. Raises Refused."""
    return CHECKS[args.type](core, args)


def apply(core, kind, payload, now):
    """Apply an approved proposal. Raises ValueError when it no longer fits."""
    APPLY[kind](core, payload, now)


# allocation: one income split into buckets and goals (income mode)


def _income_to_split(core, income_id):
    income = core.store.get("transactions", income_id or "")
    if not income or income.get("deleted") or income["kind"] != "income" or income["amount_pt"] <= 0:
        raise Refused("income_id is not an income entry.")
    if core.split_of(income["RowKey"]) or open_splits(core.store, income["RowKey"]):
        raise Refused("That income is already split or has a split waiting.")
    return income


def _goal_amounts(args):
    values = [args.free, args.fixed, args.invest, args.safety, *(goal.amount for goal in args.goals or [])]
    if any(value is not None and value < 0 for value in values):
        raise Refused("Amounts can't be negative.")
    goals = {}
    for goal in args.goals or []:
        goals[goal.goal_id] = goals.get(goal.goal_id, 0) + to_pt(goal.amount)
    return goals


def _check_allocation(core, args):
    income = _income_to_split(core, args.income_id)
    names = {row["RowKey"]: row["name"] for row in core.store.rows("goals", "status eq 'active'")}
    goals = _goal_amounts(args)
    split = {name: to_pt(getattr(args, name) or 0) for name in planner.SPLIT_BUCKETS} | {"goals": goals}
    try:
        left = planner.check_split(split, income["amount_pt"], set(names))
    except ValueError as error:
        reasons = {"goal": "Unknown or inactive goal id.", "over income": "The amounts add up to more than the income."}
        raise Refused(reasons.get(str(error), "Invalid amounts.")) from error
    return {"income_id": income["RowKey"], "income": income["amount_pt"], "date": income["date"]} | {
        name: split[name] for name in planner.SPLIT_BUCKETS
    } | {"goals": [{"id": key, "name": names[key], "pt": pt} for key, pt in goals.items()], "unassigned": left}


def _apply_allocation(core, payload, now):
    split = {name: payload[name] for name in planner.SPLIT_BUCKETS} | {"goals": {goal["id"]: goal["pt"] for goal in payload["goals"]}}
    core.save_allocation(payload["income_id"], split, "ai", now)


# mode: monthly free number, or a pool filled by splitting each income


def _check_mode(core, args):
    if not args.mode or args.mode == core.mode():
        raise Refused("A mode proposal needs the other mode.")
    return {"mode": args.mode}


def _apply_mode(core, payload, now):
    core.set_mode(payload["mode"], now)


# account and goal: a new one


def _named(args):
    name = (args.name or "").strip()
    if not name or args.amount is None:
        raise Refused(f"An {args.type} proposal needs a name and an amount.")
    return name


def _check_account(_core, args):
    return {"name": _named(args), "type": args.account_type or "bank", "opening_balance_pt": to_pt(args.amount)}


def _apply_account(core, payload, _now):
    account_type = payload["type"] if payload["type"] in ACCOUNT_TYPES else "bank"
    fields = {"name": payload["name"][:40], "type": account_type, "is_default": False, "opening_balance_pt": max(0, int(payload["opening_balance_pt"])), "archived": False}
    core.store.merge("accounts", uuid4().hex[:8], fields)


def _check_goal(_core, args):
    name = _named(args)
    if not args.amount:
        raise Refused("A goal needs a price above zero.")
    return {"name": name, "price_pt": to_pt(args.amount), "priority": args.priority or 0}


def _apply_goal(core, payload, _now):
    fields = {"name": payload["name"][:60], "price_pt": max(1, int(payload["price_pt"])), "priority": int(payload.get("priority") or 0), "status": "active"}
    core.store.merge("goals", uuid4().hex[:8], fields)


# profile: the owner's own description


def _check_profile(_core, args):
    profile = (args.profile_text or "").strip()
    if not profile:
        raise Refused("A profile proposal needs the new text.")
    return {"profile": profile}


def _apply_profile(core, payload, _now):
    core.store.merge("state", "config", {"profile": payload["profile"][:4000]})


# budget and split: this month's free number and plan


def _check_split(_core, args):
    amounts = {name: getattr(args, name) for name in SPLIT_FIELDS}
    payload = {name: to_pt(value) for name, value in amounts.items() if value is not None and value >= 0}
    if "free" not in payload and args.type == "budget":
        raise Refused("A budget proposal needs the new free number.")
    if not payload:
        raise Refused("A split proposal needs at least one amount.")
    return payload


def _apply_split(core, payload, now):
    month = dates.current_month(now)
    core.budget(month)
    allowed = {f"{name}_pt": payload[name] for name in SPLIT_FIELDS if name in payload}
    core.store.merge("plans", month, allowed)
    if "free_pt" in allowed:
        core.store.merge("state", "config", {"monthly_budget_pt": allowed["free_pt"]})


# email_review: a Thndr email read with low confidence. Code makes these, never the model, so there is no check.


def _apply_email_review(core, payload, now):
    for trade in payload.get("trades", []):
        core.save_trade(trade, trade.get("date") or dates.local_date(now), "email", payload.get("ref", ""), now)
    if payload.get("balance_pt") is not None:
        core.save_valuation(core.default_investment_account(), "", payload["balance_pt"], dates.local_date(now), "email", now)


def _apply_sms_confirm(core, payload, now):
    core.commit_confirmed_sms(payload, now)


def _apply_sms_match(core, payload, now):
    core.merge_sms_match(payload["target_id"], payload["sms"], now)


def _apply_sms_reimburse(core, payload, now):
    core.link_reimbursement(
        payload["expense_id"],
        payload["transfer_id"],
        payload.get("person", ""),
        now,
    )


def _apply_cat_split(core, payload, now):
    from falousi import taxonomy
    from falousi.audit import Audit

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


def _apply_cat_rule_suggest(core, payload, now):
    from falousi import catrules

    validated = catrules.CategoryRuleInput.model_validate(payload)
    rid = f"cr_{uuid4().hex[:8]}"
    core.store.merge(
        "catrules",
        rid,
        validated.model_dump() | {"created_utc": now.isoformat(), "hits": int(payload.get("hits") or 0)},
    )


CHECKS = {
    "allocation": _check_allocation, "mode": _check_mode, "account": _check_account, "goal": _check_goal,
    "profile": _check_profile, "budget": _check_split, "split": _check_split,
}
APPLY = {
    "allocation": _apply_allocation, "mode": _apply_mode, "account": _apply_account, "goal": _apply_goal,
    "profile": _apply_profile, "budget": _apply_split, "split": _apply_split, "email_review": _apply_email_review,
    "sms_confirm": _apply_sms_confirm, "sms_match": _apply_sms_match, "sms_reimburse": _apply_sms_reimburse,
    "cat_split": _apply_cat_split, "cat_rule_suggest": _apply_cat_rule_suggest,
}
