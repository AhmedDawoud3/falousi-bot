"""Pure money planning: goals, guidance, income paths and dashboards. All math is integer piasters (SPEC sections 8, 9)."""

import calendar
import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from falousi import dates
from falousi import investments as investments_mod
from falousi.dates import TZ
from falousi.money import fmt, to_pt
from falousi.policy import (
    CATEGORY_SEP,
    account_balances,
    category_key,
    display_amount,
    free_delta,
    in_category,
    line_pt,
    merchant_key,
    my_share,
    normalize,
    person_balances,
    stored_parts,
    table_key,
)

INVESTMENT_DROP_PERCENT = 20
TOP_NOTES = 8


def _month_index(month):
    year, number = map(int, month.split("-"))
    return year * 12 + number - 1


def _month_key(index):
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def add_months(month, count):
    return _month_key(_month_index(month) + count)


def recent_months(month, count):
    return [add_months(month, offset) for offset in range(1 - count, 1)]


def allocations(plan):
    return json.loads(plan.get("goal_allocations") or "{}")


def goal_view(goal, plans, month, splits=()):
    """How much is set aside, and the month it will be ready at this month's allocation.
    `splits` are applied income splits (income mode); their goal money counts too."""
    goal_id = goal["RowKey"]
    so_far = [plan for plan in plans if plan["RowKey"] <= month]
    saved = sum(allocations(plan).get(goal_id, 0) for plan in so_far)
    saved += sum(json.loads(row.get("goals") or "{}").get(goal_id, 0) for row in splits if row["date"][:7] <= month)
    latest = max(so_far, key=lambda plan: plan["RowKey"], default=None)
    monthly = allocations(latest).get(goal_id, 0) if latest else 0
    left = max(0, goal["price_pt"] - saved)
    months_to_go = -(-left // monthly) if monthly and left else None
    return {
        "id": goal_id,
        "name": goal["name"],
        "price_pt": goal["price_pt"],
        "priority": goal.get("priority", 0),
        "status": goal.get("status", "active"),
        "saved_pt": saved,
        "left_pt": left,
        "monthly_pt": monthly,
        "ready": left == 0,
        "ready_month": month if left == 0 else add_months(month, months_to_go) if months_to_go else None,
    }


def guidance(used_pt, budget_pt, now):
    """Safe per day counts today. The pace projection appears from day 5, when it starts to mean something."""
    today = now.astimezone(TZ).date()
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    days_left = days_in_month - today.day + 1
    remaining = budget_pt - used_pt
    projected = used_pt * days_in_month // today.day if today.day >= 5 else None
    run_out = None
    if projected is not None and projected > budget_pt and used_pt:
        day = min(days_in_month, max(today.day, -(-budget_pt * today.day // used_pt)))
        run_out = date(today.year, today.month, day).isoformat()
    return {
        "safe_per_day_pt": max(0, remaining) // days_left,
        "days_left": days_left,
        "projected_pt": projected,
        "run_out_date": run_out,
    }


SPLIT_BUCKETS = ("free", "fixed", "invest", "safety")


def check_split(split, income_pt, goal_ids):
    """What an income split leaves unassigned. Raises ValueError naming the first wrong field."""
    amounts = [split.get(name, 0) for name in SPLIT_BUCKETS]
    goals = split.get("goals") or {}
    if any(not isinstance(pt, int) or pt < 0 for pt in [*amounts, *goals.values()]):
        raise ValueError("amount")
    if any(goal not in goal_ids for goal in goals):
        raise ValueError("goal")
    left = income_pt - sum(amounts) - sum(goals.values())
    if left < 0:
        raise ValueError("over income")
    return left


def scaled_split(split, base_pt, income_pt, goal_ids):
    """An earlier split's proportions applied to a new income, rounded down to whole pounds."""
    if base_pt <= 0:
        return {name: 0 for name in SPLIT_BUCKETS} | {"goals": {}}

    def scale(pt):
        return pt * income_pt // base_pt // 100 * 100

    goals = {goal: scale(pt) for goal, pt in (split.get("goals") or {}).items() if goal in goal_ids and scale(pt)}
    return {name: scale(split.get(name, 0)) for name in SPLIT_BUCKETS} | {"goals": goals}


def runway(available_pt, spent_pt, days):
    """How long the pool lasts at the average daily pace of the last `days` days. None when nothing was spent."""
    if spent_pt <= 0:
        return {"pace_per_day_pt": 0, "runway_days": None}
    return {"pace_per_day_pt": spent_pt // days, "runway_days": max(0, available_pt) * days // spent_pt}


def account_investment_values(accounts, transactions, valuations, trades=()):
    """Investment account value in fallback order: latest valuation, open holdings cost, or tx balance."""
    balances = account_balances(accounts, transactions)
    val_totals = account_valuations(valuations)
    inv_accounts = [account for account in accounts if account.get("type") == "investment"]
    inv_keys = {account["RowKey"] for account in inv_accounts}
    active_inv = [account["RowKey"] for account in inv_accounts if not account.get("archived")]
    fallback_acc = active_inv[0] if len(active_inv) == 1 else (inv_accounts[0]["RowKey"] if len(inv_accounts) == 1 else "")
    by_account = defaultdict(list)
    for trade in trades or ():
        if trade.get("deleted"):
            continue
        acc = trade.get("account") or ""
        target = acc if acc in inv_keys else fallback_acc
        if target:
            by_account[target].append(trade)
    out = {}
    for account in inv_accounts:
        key = account["RowKey"]
        bal_pt = balances.get(key, 0)
        if key in val_totals:
            out[key] = {
                "value_pt": val_totals[key]["value_pt"],
                "source": "valuation",
                "as_of": val_totals[key].get("as_of", ""),
                "at_cost": False,
                "balance_pt": bal_pt,
            }
            continue
        open_positions = [p for p in investments_mod.positions(by_account.get(key, ())).values() if p.get("quantity", 0) > 0]
        if open_positions:
            out[key] = {
                "value_pt": sum(p["cost_pt"] for p in open_positions),
                "source": "cost",
                "as_of": "",
                "at_cost": True,
                "balance_pt": bal_pt,
            }
            continue
        out[key] = {
            "value_pt": bal_pt,
            "source": "balance",
            "as_of": "",
            "at_cost": False,
            "balance_pt": bal_pt,
        }
    return out


def money_now(accounts, transactions, valuations, trades=()):
    """Cash, investments and what people owe, as of now. A person's balance counts both ways."""
    balances = account_balances(accounts, transactions)
    investment_keys = {account["RowKey"] for account in accounts if account["type"] == "investment"}
    cash = sum(pt for key, pt in balances.items() if key not in investment_keys)
    per_inv = account_investment_values(accounts, transactions, valuations, trades)
    extra_vals = sum(item["value_pt"] for key, item in account_valuations(valuations).items() if key not in investment_keys)
    investments = sum(item["value_pt"] for item in per_inv.values()) + extra_vals
    people = sum(person_balances(transactions).values())
    return {"cash_pt": cash, "investments_pt": investments, "people_pt": people, "total_pt": cash + investments + people}


def latest_rows(valuations):
    """The newest row per account and ticker. Rows arrive newest first."""
    rows = {}
    for row in valuations:
        if not row.get("deleted"):
            rows.setdefault((row["account"], row.get("ticker", "")), row)
    return rows


def latest_values(valuations):
    return {key: row["value_pt"] for key, row in latest_rows(valuations).items()}


def latest_by_ticker(valuations):
    return {ticker: row for (_account, ticker), row in latest_rows(valuations).items() if ticker}


def account_valuations(valuations):
    """Latest valuation and date per account (holding sum or newer total)."""
    accounts = defaultdict(dict)
    for (account, ticker), row in latest_rows(valuations).items():
        accounts[account][ticker] = row
    out = {}
    for account, rows in accounts.items():
        total = rows.get("")
        holdings = [row for ticker, row in rows.items() if ticker]
        newest = max((row.get("as_of", "") for row in holdings), default="")
        if total and total.get("as_of", "") >= newest:
            out[account] = {"value_pt": total["value_pt"], "as_of": total.get("as_of", "")}
        elif holdings:
            out[account] = {"value_pt": sum(row["value_pt"] for row in holdings), "as_of": newest}
    return out


def invested_value(valuations):
    """A stated total already contains its holdings, so the two are never added together.
    The total wins unless a holding was read on a later day; then the holdings add up."""
    return sum(item["value_pt"] for item in account_valuations(valuations).values())


def _whole_months_until(today, end):
    return max(0, (end.year - today.year) * 12 + end.month - today.month)


def path_figures(path, money, monthly_saving_pt, goals_left_pt, today):
    """What one income path leaves you with, and the same if investments fall 20%."""
    end = date.fromisoformat(path["income_end_date"]) if path.get("income_end_date") else None
    months = path.get("months", 0)
    salaries = _whole_months_until(today, end) if end else months
    months_cost = path.get("monthly_cost_pt", 0) * months
    needed = path.get("upfront_cost_pt", 0) + months_cost
    salaries_total = salaries * monthly_saving_pt

    def figures(investments):
        available = money["cash_pt"] + money["people_pt"] + investments + salaries_total
        spendable = available - path.get("upfront_cost_pt", 0)
        cost = path.get("monthly_cost_pt", 0)
        return {
            "available_pt": available,
            "spendable_pt": spendable,
            "left_after_path_pt": available - needed,
            "left_after_goals_pt": available - needed - goals_left_pt,
            "runway_months": max(0, spendable) // cost if cost else None,
        }

    fallen = money["investments_pt"] * (100 - INVESTMENT_DROP_PERCENT) // 100
    return {
        "id": path["RowKey"],
        "name": path["name"],
        "income_end_date": path.get("income_end_date", ""),
        "monthly_cost_pt": path.get("monthly_cost_pt", 0),
        "upfront_cost_pt": path.get("upfront_cost_pt", 0),
        "months": months,
        "notes": path.get("notes", ""),
        "salaries_left": salaries,
        "salaries_total_pt": salaries_total,
        "investments_down_pt": fallen,
        "months_cost_pt": months_cost,
        "needed_pt": needed,
        "normal": figures(money["investments_pt"]),
        "investments_down": figures(fallen),
    }


POOL_PACE_DAYS = 30


def pool_formula_inputs(*, mode, pool_opening_pt, split_in_pt, spent_pt, budget_pt, remaining_pt, days_in_period):
    """Exact inputs shown in Home's formula popovers (no arithmetic in the UI)."""
    return {
        "mode": mode,
        "pool_opening_pt": pool_opening_pt,
        "split_in_pt": split_in_pt,
        "spent_pt": spent_pt,
        "budget_pt": budget_pt,
        "remaining_pt": remaining_pt,
        "days_in_period": days_in_period,
    }


def _pace_fields(used_pt, pace_pt):
    delta = pace_pt - used_pt
    amount = fmt(abs(delta))
    if delta > 0:
        status = "ahead"
        en = f"You're {amount} EGP ahead of the even-spend line."
        ar = f"أنت موفّر {amount} ج.م قدّام خط الصرف بالتساوي."
    elif delta < 0:
        status = "behind"
        en = f"You're {amount} EGP behind the even-spend line."
        ar = f"أنت صارف {amount} ج.م أكتر من خط الصرف بالتساوي."
    else:
        status = "even"
        en = "You're right on the even-spend line."
        ar = "أنت ماشي بالظبط على خط الصرف بالتساوي."
    return {
        "pace_delta_pt": delta,
        "pace_amount_pt": abs(delta),
        "pace_status": status,
        "pace_sentence_en": en,
        "pace_sentence_ar": ar,
    }


def _build_pace_track(free_rows, budget_pt, start_date, today, elapsed_days, total_days, label_fn):
    by_day = defaultdict(int)
    for row in free_rows:
        by_day[row["date"]] += free_delta(row)
    total, days = 0, []
    for offset in range(elapsed_days):
        idx = offset + 1
        cur = start_date + timedelta(days=offset)
        cur_str = cur.isoformat()
        total += by_day[cur_str]
        days.append(
            {
                "day": idx,
                "date": cur_str,
                "label": label_fn(cur),
                "used_pt": total,
                "pace_pt": budget_pt * idx // total_days,
            }
        )
    future = []
    for offset in range(elapsed_days, total_days):
        idx = offset + 1
        cur = start_date + timedelta(days=offset)
        future.append(
            {
                "day": idx,
                "date": cur.isoformat(),
                "label": label_fn(cur),
                "pace_pt": budget_pt * idx // total_days,
            }
        )
    last = days[-1] if days else {"used_pt": 0, "pace_pt": 0, "date": start_date.isoformat(), "day": 1}
    return {
        "days_in_month": total_days,
        "days_in_period": total_days,
        "start_date": start_date.isoformat(),
        "today_date": min(today, start_date + timedelta(days=elapsed_days - 1)).isoformat(),
        "today_day": len(days),
        "budget_pt": budget_pt,
        "days": days,
        "future": future,
    } | _pace_fields(last["used_pt"], last["pace_pt"])


def _parse_pace_start(pace_start, low, high):
    if not pace_start or not isinstance(pace_start, str):
        return None
    try:
        candidate = date.fromisoformat(pace_start)
    except ValueError:
        return None
    return candidate if low < candidate <= high else None


def on_track(free_rows, budget_pt, month, today, pace_start=""):
    """Spending so far day by day, against an even-spend line, for one calendar month (or custom start date)."""
    year, number = map(int, month.split("-"))
    days_in_month = calendar.monthrange(year, number)[1]
    default_start = date(year, number, 1)
    month_end = date(year, number, days_in_month)
    cap = min(today, month_end) if today.strftime("%Y-%m") == month else month_end
    month_rows = [row for row in free_rows if row.get("date", "").startswith(month)]
    custom = _parse_pace_start(pace_start, default_start, cap)
    if custom:
        start = custom
        start_str = start.isoformat()
        spent_before = sum(free_delta(row) for row in month_rows if row.get("date", "") < start_str)
        eff_budget = max(0, budget_pt - spent_before)
        total_days = (month_end - start).days + 1
        elapsed = min(total_days, (today - start).days + 1) if today.strftime("%Y-%m") == month else total_days
        rows = [row for row in month_rows if row.get("date", "") >= start_str]
    else:
        start = default_start
        eff_budget = budget_pt
        total_days = days_in_month
        elapsed = today.day if today.strftime("%Y-%m") == month else days_in_month
        rows = month_rows
    return _build_pace_track(rows, eff_budget, start, today, elapsed, total_days, lambda d: str(d.day)) | {
        "default_start_date": default_start.isoformat(),
        "custom_start": bool(custom),
    }


def pool_on_track(free_rows, budget_pt, pool_start, today, min_days=POOL_PACE_DAYS, pace_start=""):
    """Spending day by day since pool_start (or custom start date), against an even-spend line."""
    default_start = date.fromisoformat(pool_start)
    end_str = today.isoformat()
    custom = _parse_pace_start(pace_start, default_start, today)
    if custom:
        start = custom
        start_str = start.isoformat()
        spent_before = sum(free_delta(row) for row in free_rows if pool_start <= row.get("date", "") < start_str)
        eff_budget = max(0, budget_pt - spent_before)
        rows = [row for row in free_rows if start_str <= row.get("date", "") <= end_str]
    else:
        start = default_start
        eff_budget = budget_pt
        rows = [row for row in free_rows if pool_start <= row.get("date", "") <= end_str]
    elapsed = max(1, (today - start).days + 1)
    total_days = max(min_days, elapsed)
    return _build_pace_track(rows, eff_budget, start, today, elapsed, total_days, lambda d: d.strftime("%m-%d")) | {
        "default_start_date": default_start.isoformat(),
        "custom_start": bool(custom),
    }


def spending_pace(free_rows, budget_pt, month, today, pool_start="", pace_start=""):
    """Even-spend pace for the active mode: income pool since pool_start, else one calendar month."""
    if pool_start:
        return pool_on_track(free_rows, budget_pt, pool_start, today, pace_start=pace_start)
    return on_track(free_rows, budget_pt, month, today, pace_start=pace_start)


def day_groups(rows):
    """Group entry rows by date descending, computing each day's free spend total in code."""
    days = {}
    for row in rows:
        day = row.get("date", "")
        bucket = days.setdefault(day, {"date": day, "free_pt": 0, "count": 0})
        bucket["count"] += 1
        if row.get("kind") in ("free", "refund"):
            bucket["free_pt"] += free_delta(row)
    return [days[day] for day in sorted(days, reverse=True)]


def entries_summary(rows):
    """Code-computed totals for a filtered entries slice in integer piasters."""
    free_pt = fixed_pt = goal_pt = income_pt = 0
    for row in rows:
        kind = row.get("kind")
        if kind in ("free", "refund"):
            free_pt += free_delta(row)
        elif kind == "fixed":
            fixed_pt += my_share(row)
        elif kind == "goal":
            goal_pt += my_share(row)
        elif kind == "income":
            income_pt += row.get("amount_pt", 0)
    spent_pt = free_pt + fixed_pt + goal_pt
    return {
        "spent_pt": spent_pt,
        "income_pt": income_pt,
        "free_pt": free_pt,
        "fixed_pt": fixed_pt,
        "goal_pt": goal_pt,
        "net_pt": income_pt - spent_pt,
        "count": len(rows),
    }


def month_history(rows, plans, months, default_budget_pt, account="", cat_key="", basis="mine", include_budget=True):
    budgets = {plan["RowKey"]: plan.get("free_pt", default_budget_pt) for plan in plans} if include_budget else {}
    spent = {kind: defaultdict(int) for kind in ("free", "fixed", "goal")}
    income = defaultdict(int)
    for row in rows:
        if account and row.get("account") != account:
            continue
        if row["kind"] in spent or row["kind"] == "refund":
            if cat_key and not in_category(row.get("category", ""), cat_key):
                continue
            bucket = "free" if row["kind"] == "refund" else row["kind"]
            spent[bucket][row["date"][:7]] += _row_value(row, basis)
        elif row["kind"] == "income" and not cat_key:
            income[row["date"][:7]] += row["amount_pt"]
    return [
        {
            "month": month,
            "used_pt": spent["free"][month],
            "fixed_pt": spent["fixed"][month],
            "goal_pt": spent["goal"][month],
            "budget_pt": budgets.get(month, default_budget_pt) if include_budget else None,
            "income_pt": income[month],
        }
        for month in months
    ]


def _row_value(row, basis="mine"):
    val = display_amount(row) if basis == "gross" else my_share(row)
    return -val if row.get("kind") == "refund" else val


def _parse_receipt_json(row):
    raw = row.get("receipt")
    if not raw:
        return None
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _receipt_line_pt(line):
    if line.get("pt") is not None:
        return int(line["pt"])
    if line.get("unit_pt") is not None:
        return line_pt(line)
    return None


def _scale_pt(val, scale):
    if scale is None:
        return int(val)
    return int((Decimal(int(val)) * scale).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def top_notes(free_rows, basis="mine", limit=TOP_NOTES, sort="amount"):
    totals = defaultdict(lambda: [0, 0])
    for row in free_rows:
        label = row["note"] or row.get("category") or "-"
        totals[label][0] += _row_value(row, basis)
        totals[label][1] += 1
    sort_key = (lambda pair: (-pair[1][1], -pair[1][0])) if sort == "count" else (lambda pair: (-pair[1][0], -pair[1][1]))
    ranked = sorted(totals.items(), key=sort_key)[:limit]
    return [{"note": note, "total_pt": total, "count": count} for note, (total, count) in ranked]


def top_items(rows, basis="mine", limit=TOP_NOTES, sort="amount"):
    """Rank normalized receipt items and non-receipt entry notes by spend or purchase count."""
    groups = {}
    for row in rows:
        target = _row_value(row, basis)
        sign = -1 if target < 0 else 1
        abs_target = abs(target)
        gross = display_amount(row)
        rec = _parse_receipt_json(row)
        lines = (rec.get("lines") or []) if rec else []
        priced = [(ln, pt) for ln in lines if (pt := _receipt_line_pt(ln)) is not None and pt > 0]
        if priced:
            scale = Decimal(abs_target) / Decimal(gross) if basis == "mine" and gross > 0 and abs_target != gross else None
            for ln, raw_pt in priced:
                name = str(ln.get("name") or ln.get("original") or "").strip()
                ik = table_key(normalize(ln.get("item_key") or ln.get("original") or name)) or normalize(name) or name or "-"
                bucket = groups.setdefault(ik, {"key": ik, "name": name or ik, "total_pt": 0, "count": 0})
                bucket["total_pt"] += sign * _scale_pt(raw_pt, scale)
                bucket["count"] += 1
                if not bucket["name"] and name:
                    bucket["name"] = name
        else:
            label = str(row.get("note") or row.get("category") or "-").strip()
            ik = table_key(normalize(label)) or normalize(label) or label
            bucket = groups.setdefault(ik, {"key": ik, "name": label, "total_pt": 0, "count": 0})
            bucket["total_pt"] += target
            bucket["count"] += 1
    sort_key = (lambda g: (-g["count"], -g["total_pt"], g["key"])) if sort == "count" else (lambda g: (-g["total_pt"], -g["count"], g["key"]))
    return sorted(groups.values(), key=sort_key)[:limit]


def top_merchants(rows, merchants=(), basis="mine", limit=TOP_NOTES, sort="amount"):
    """Rank merchants in period rows by spend or visit count."""
    canonical = {m["RowKey"]: m.get("name") or "" for m in merchants if m.get("RowKey")}
    groups = {}
    for row in rows:
        rec = _parse_receipt_json(row)
        raw_name = str(row.get("merchant") or (rec.get("merchant") if rec else "") or "").strip()
        mk = str(row.get("merchant_key") or (merchant_key(raw_name) if raw_name else "") or "").strip()
        if not mk and not raw_name:
            continue
        key = mk or normalize(raw_name) or raw_name
        display = canonical.get(mk) or raw_name or mk
        bucket = groups.setdefault(key, {"key": key, "name": display, "total_pt": 0, "count": 0})
        bucket["total_pt"] += _row_value(row, basis)
        bucket["count"] += 1
    sort_key = (lambda g: (-g["count"], -g["total_pt"], g["key"])) if sort == "count" else (lambda g: (-g["total_pt"], -g["count"], g["key"]))
    return sorted(groups.values(), key=sort_key)[:limit]


def by_category(free_rows, categories=(), basis="mine", limit=None, sort="amount"):
    """Top-level categories, largest first, each with its `children`. Line-level receipt categories split without double counting."""
    known = {row["RowKey"]: row for row in categories}
    for row in categories:
        if row.get("canonical"):
            known.setdefault(category_key(row["canonical"]), row)
    nodes = {}
    roots = []
    seen_rows = defaultdict(set)

    def credit(row_id, cat_str, val):
        parts = stored_parts(cat_str) or [""]
        parent = roots
        for depth in range(1, len(parts) + 1):
            key = category_key(CATEGORY_SEP.join(parts[:depth]))
            if key not in nodes:
                stored = known.get(key, {})
                path = stored.get("canonical") or CATEGORY_SEP.join(parts[:depth])
                nodes[key] = {
                    "category": path,
                    "name": stored_parts(path)[-1] if path else "",
                    "key": key,
                    "total_pt": 0,
                    "count": 0,
                    "limit_pt": stored.get("limit_pt") or None,
                    "children": [],
                }
                parent.append(nodes[key])
            nodes[key]["total_pt"] += val
            if row_id not in seen_rows[key]:
                seen_rows[key].add(row_id)
                nodes[key]["count"] += 1
            parent = nodes[key]["children"]

    for idx, row in enumerate(free_rows):
        row_id = row.get("RowKey") or idx
        target = _row_value(row, basis)
        sign = -1 if target < 0 else 1
        abs_target = abs(target)
        gross = display_amount(row)
        rec = _parse_receipt_json(row)
        lines = (rec.get("lines") or []) if rec else []
        cat_lines = []
        for ln in lines:
            lcat = (ln.get("category") or "").strip()
            lpt = _receipt_line_pt(ln)
            if lcat and lpt is not None and lpt > 0:
                cat_lines.append((lcat, lpt))
        if cat_lines:
            scale = Decimal(abs_target) / Decimal(gross) if basis == "mine" and gross > 0 and abs_target != gross else None
            line_vals = [(lcat, _scale_pt(lpt, scale)) for lcat, lpt in cat_lines]
            cat_sum = sum(v for _, v in line_vals)
            if cat_sum > abs_target >= 0 and cat_sum > 0:
                used = 0
                adj = []
                for li, (lcat, val) in enumerate(line_vals):
                    if li < len(line_vals) - 1:
                        sv = min(abs_target - used, int((Decimal(abs_target) * Decimal(val) / Decimal(cat_sum)).quantize(Decimal(1), rounding=ROUND_HALF_UP)))
                        used += sv
                    else:
                        sv = max(0, abs_target - used)
                    adj.append((lcat, sv))
                line_vals = adj
            attributed = 0
            for lcat, val in line_vals:
                if val > 0:
                    credit(row_id, lcat, sign * val)
                    attributed += val
            remainder = abs_target - attributed
            if remainder > 0:
                credit(row_id, row.get("category"), sign * remainder)
        else:
            credit(row_id, row.get("category"), target)

    def ranked(level, is_root=False):
        level.sort(key=(lambda node: (-node["count"], -node["total_pt"])) if sort == "count" else (lambda node: -node["total_pt"]))
        for node in level:
            ranked(node["children"], False)
        return level[:limit] if (is_root and limit) else level

    return ranked(roots, True)


def flat_categories(tree):
    """Every node of a `by_category` tree, parents before children."""
    return [item for node in tree for item in [node, *flat_categories(node["children"])]]


def net_worth_history(accounts, rows, valuations, months, trades=()):
    """Net worth at each month's end, using the newest value known by then."""
    points = []
    for month in months:
        through = [row for row in rows if row["date"][:7] <= month]
        values = [row for row in valuations if row.get("as_of", "")[:7] <= month]
        trades_through = [row for row in trades if row.get("trade_date", "")[:7] <= month]
        money = money_now(accounts, through, values, trades_through)
        points.append({"month": month} | money)
    return points


WHAT_IF_MONTHS = 12


def what_if(kind, amount_pt, money, plan, goals, month):
    """Before and after one change, all computed here: cash now, the monthly saving, money a year out, runway in months
    at the planned spend, and each goal's ready month. Goals get their monthly share while the saving covers it; when it
    no longer does, every share shrinks in proportion, and with no saving left no goal has a ready month.
    kind: purchase (amount out of cash now), recurring_cost (monthly, negative is a saving), income_change (monthly,
    negative is less), sell_investments (amount moved from investments to cash)."""
    if kind == "sell_investments" and amount_pt > money["investments_pt"]:
        raise ValueError("more than is invested")
    saving = plan.get("income_pt", 0) - plan.get("free_pt", 0) - plan.get("fixed_pt", 0)
    spend = plan.get("free_pt", 0) + plan.get("fixed_pt", 0)
    before = _scenario(money["cash_pt"], money["investments_pt"], saving, spend, goals, month)
    cash, investments = money["cash_pt"], money["investments_pt"]
    if kind == "purchase":
        cash -= amount_pt
    elif kind == "sell_investments":
        cash, investments = cash + amount_pt, investments - amount_pt
    elif kind == "recurring_cost":
        saving, spend = saving - amount_pt, spend + amount_pt
    elif kind == "income_change":
        saving += amount_pt
    else:
        raise ValueError("kind")
    return {"before": before, "after": _scenario(cash, investments, saving, spend, goals, month)}


def _scenario(cash, investments, saving, spend, goals, month):
    wanted = sum(goal["monthly_pt"] for goal in goals)
    fits = saving >= wanted
    views = []
    for goal in goals:
        monthly = goal["monthly_pt"] if fits else goal["monthly_pt"] * max(0, saving) // wanted
        months = -(-goal["left_pt"] // monthly) if monthly else None
        ready = month if not goal["left_pt"] else add_months(month, months) if months else None
        views.append({"id": goal["id"], "name": goal["name"], "monthly_pt": monthly, "ready_month": ready})
    return {
        "cash_pt": cash,
        "investments_pt": investments,
        "short_by_pt": max(0, -cash),
        "monthly_saving_pt": saving,
        "in_12_months_pt": cash + WHAT_IF_MONTHS * saving,
        "runway_months": max(0, cash) // spend if spend > 0 else None,
        "goals_fit": fits,
        "goals": views,
    }


ANALYTICS_RANGES = ("month", "last_month", "30d", "90d", "ytd", "12m", "all", "custom")
WEEKDAYS_EGYPT = ((5, "sat"), (6, "sun"), (0, "mon"), (1, "tue"), (2, "wed"), (3, "thu"), (4, "fri"))


def _month_bounds(month):
    year, number = map(int, month.split("-"))
    last_day = calendar.monthrange(year, number)[1]
    return date(year, number, 1), date(year, number, last_day)


def resolve_range(range_kind, month, start_str, end_str, rows, today):
    """Resolve an analytics time selector into current and equal-length comparison bounds."""
    kind = range_kind or "month"
    if kind == "month":
        start, end = _month_bounds(month)
        effective_end = min(end, today) if month == today.strftime("%Y-%m") else end
        prev_start, prev_end = _month_bounds(add_months(month, -1))
        return {"range": kind, "start": start, "end": effective_end, "full_end": end, "anchor_month": month, "prev_start": prev_start, "prev_end": prev_end}
    if kind == "last_month":
        prev_month = add_months(today.strftime("%Y-%m"), -1)
        start, end = _month_bounds(prev_month)
        prev_start, prev_end = _month_bounds(add_months(prev_month, -1))
        return {"range": kind, "start": start, "end": end, "full_end": end, "anchor_month": prev_month, "prev_start": prev_start, "prev_end": prev_end}
    if kind in ("30d", "90d"):
        days = 30 if kind == "30d" else 90
        start = today - timedelta(days=days - 1)
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=days - 1)
        return {"range": kind, "start": start, "end": today, "full_end": today, "anchor_month": today.strftime("%Y-%m"), "prev_start": prev_start, "prev_end": prev_end}
    if kind == "ytd":
        start = date(today.year, 1, 1)
        prev_start = date(today.year - 1, 1, 1)
        prev_end = date(today.year - 1, today.month, min(today.day, calendar.monthrange(today.year - 1, today.month)[1]))
        return {"range": kind, "start": start, "end": today, "full_end": today, "anchor_month": today.strftime("%Y-%m"), "prev_start": prev_start, "prev_end": prev_end}
    if kind == "12m":
        anchor = today.strftime("%Y-%m")
        first_month = add_months(anchor, -11)
        start, _ = _month_bounds(first_month)
        prev_first, _ = _month_bounds(add_months(anchor, -23))
        _, prev_end = _month_bounds(add_months(anchor, -12))
        return {"range": kind, "start": start, "end": today, "full_end": today, "anchor_month": anchor, "prev_start": prev_first, "prev_end": prev_end}
    if kind == "all":
        dated = [date.fromisoformat(row["date"]) for row in rows if row.get("date")]
        start = min(dated) if dated else today
        end = max(today, max(dated)) if dated else today
        return {"range": kind, "start": start, "end": end, "full_end": end, "anchor_month": end.strftime("%Y-%m"), "prev_start": None, "prev_end": None}
    if kind == "custom":
        start = date.fromisoformat(start_str)
        end = date.fromisoformat(end_str)
        if start > end:
            raise ValueError("from")
        span_days = (end - start).days + 1
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=span_days - 1)
        return {"range": kind, "start": start, "end": end, "full_end": end, "anchor_month": end.strftime("%Y-%m"), "prev_start": prev_start, "prev_end": prev_end}
    raise ValueError("range")


def _in_period(day_str, start_iso, end_iso):
    return bool(day_str) and start_iso <= day_str <= end_iso


def filter_rows(rows, start_date, end_date, kinds=(), account="", cat_key=""):
    """Rows in [start_date, end_date] matching optional account, kind set, and category prefix."""
    start_iso, end_iso = start_date.isoformat(), end_date.isoformat()
    out = []
    for row in rows:
        if not _in_period(row.get("date", ""), start_iso, end_iso):
            continue
        if kinds and row.get("kind") not in kinds:
            continue
        if account and row.get("account") != account:
            continue
        if cat_key and not in_category(row.get("category", ""), cat_key):
            continue
        out.append(row)
    return out


def _delta_pct(current, previous):
    if previous <= 0:
        return None
    return round(((current - previous) / previous) * 100, 1)


def period_series(spend_rows, prev_rows, bounds, budget_pt, basis="mine"):
    """Spending series over time (daily/weekly/monthly depending on horizon) plus optional pace & prev overlay."""
    start, end = bounds["start"], bounds["end"]
    span_days = max(1, (end - start).days + 1)
    prev_start = bounds.get("prev_start")
    show_pace = bounds["range"] in ("month", "last_month") and budget_pt > 0
    full_days = max(1, (bounds["full_end"] - start).days + 1)

    if span_days <= 92:
        granularity = "day"
        cur_by = defaultdict(int)
        for row in spend_rows:
            cur_by[date.fromisoformat(row["date"])] += _row_value(row, basis)
        prev_by = defaultdict(int)
        if prev_start:
            for row in prev_rows:
                idx = (date.fromisoformat(row["date"]) - prev_start).days
                if idx >= 0:
                    prev_by[idx] += _row_value(row, basis)
        points = []
        running, prev_running = 0, 0
        for idx in range(span_days):
            day = start + timedelta(days=idx)
            spent = cur_by[day]
            running += spent
            p_spent = prev_by[idx] if prev_start else 0
            prev_running += p_spent
            points.append(
                {
                    "date": day.isoformat(),
                    "label": str(day.day) if bounds["range"] in ("month", "last_month") else day.isoformat()[5:],
                    "spent_pt": spent,
                    "cumulative_pt": running,
                    "pace_pt": (budget_pt * (idx + 1) // full_days) if show_pace else None,
                    "prev_spent_pt": p_spent if prev_start else None,
                    "prev_cumulative_pt": prev_running if prev_start else None,
                }
            )
        return {"granularity": granularity, "points": points}

    if span_days <= 400:
        granularity = "week"
        buckets = (span_days + 6) // 7
        cur_by = defaultdict(int)
        for row in spend_rows:
            cur_by[(date.fromisoformat(row["date"]) - start).days // 7] += _row_value(row, basis)
        prev_by = defaultdict(int)
        if prev_start:
            for row in prev_rows:
                idx = (date.fromisoformat(row["date"]) - prev_start).days // 7
                if idx >= 0:
                    prev_by[idx] += _row_value(row, basis)
        points = []
        running, prev_running = 0, 0
        for idx in range(buckets):
            bucket_day = start + timedelta(days=idx * 7)
            spent = cur_by[idx]
            running += spent
            p_spent = prev_by[idx] if prev_start else 0
            prev_running += p_spent
            points.append(
                {
                    "date": bucket_day.isoformat(),
                    "label": bucket_day.isoformat()[5:],
                    "spent_pt": spent,
                    "cumulative_pt": running,
                    "pace_pt": None,
                    "prev_spent_pt": p_spent if prev_start else None,
                    "prev_cumulative_pt": prev_running if prev_start else None,
                }
            )
        return {"granularity": granularity, "points": points}

    granularity = "month"
    months = []
    cur = start.strftime("%Y-%m")
    last_m = end.strftime("%Y-%m")
    while cur <= last_m:
        months.append(cur)
        cur = add_months(cur, 1)
    cur_by = defaultdict(int)
    for row in spend_rows:
        cur_by[row["date"][:7]] += _row_value(row, basis)
    prev_by = defaultdict(int)
    if prev_start:
        p_first = prev_start.strftime("%Y-%m")
        for row in prev_rows:
            idx = _month_index(row["date"][:7]) - _month_index(p_first)
            if idx >= 0:
                prev_by[idx] += _row_value(row, basis)
    points = []
    running, prev_running = 0, 0
    for idx, m in enumerate(months):
        spent = cur_by[m]
        running += spent
        p_spent = prev_by[idx] if prev_start else 0
        prev_running += p_spent
        points.append(
            {
                "date": f"{m}-01",
                "label": m,
                "spent_pt": spent,
                "cumulative_pt": running,
                "pace_pt": None,
                "prev_spent_pt": p_spent if prev_start else None,
                "prev_cumulative_pt": prev_running if prev_start else None,
            }
        )
    return {"granularity": granularity, "points": points}


def spending_by_account(accounts, period_rows, all_rows, kinds=("free",), cat_key="", basis="mine"):
    """Account spend & income inside the active period alongside current liquid balance."""
    balances = account_balances(accounts, all_rows)
    spend = defaultdict(int)
    income = defaultdict(int)
    counts = defaultdict(int)
    for row in period_rows:
        acc = row.get("account", "")
        if row["kind"] in kinds or (row["kind"] == "refund" and "free" in kinds):
            if cat_key and not in_category(row.get("category", ""), cat_key):
                continue
            spend[acc] += _row_value(row, basis)
            counts[acc] += 1
        elif row["kind"] == "income" and not cat_key:
            income[acc] += row["amount_pt"]
    out = [
        {
            "id": row["RowKey"],
            "name": row["name"],
            "type": row["type"],
            "archived": bool(row.get("archived")),
            "balance_pt": balances[row["RowKey"]],
            "spend_pt": spend[row["RowKey"]],
            "income_pt": income[row["RowKey"]],
            "count": counts[row["RowKey"]],
        }
        for row in accounts
    ]
    out.sort(key=lambda item: (-item["spend_pt"], -item["balance_pt"]))
    return out


def spending_by_weekday(spend_rows, start_date, end_date, basis="mine"):
    """Spending totals and daily averages per weekday in Saturday->Friday order."""
    totals = defaultdict(int)
    counts = defaultdict(int)
    occurrences = defaultdict(int)
    span_days = max(1, (end_date - start_date).days + 1)
    full_weeks, extra = divmod(span_days, 7)
    start_wd = start_date.weekday()
    for wd, _ in WEEKDAYS_EGYPT:
        occurrences[wd] = full_weeks
    for offset in range(extra):
        occurrences[(start_wd + offset) % 7] += 1
    for row in spend_rows:
        wd = date.fromisoformat(row["date"]).weekday()
        totals[wd] += _row_value(row, basis)
        counts[wd] += 1
    return [
        {
            "day": key,
            "total_pt": totals[wd],
            "avg_pt": totals[wd] // occurrences[wd] if occurrences[wd] else 0,
            "count": counts[wd],
            "occurrences": occurrences[wd],
        }
        for wd, key in WEEKDAYS_EGYPT
    ]


def period_summary(period_rows, prev_rows, bounds, kinds, basis="mine"):
    """Summary metrics and previous-period deltas for the active analytics filter slice."""
    days = max(1, (bounds["end"] - bounds["start"]).days + 1)
    by_kind = defaultdict(int)
    spend_pt = 0
    income_pt = 0
    count = 0
    for row in period_rows:
        kind = row.get("kind")
        if kind in ("free", "fixed", "goal", "refund"):
            val = _row_value(row, basis)
            bucket = "free" if kind == "refund" else kind
            by_kind[bucket] += val
            if kind in kinds or (kind == "refund" and "free" in kinds):
                spend_pt += val
                count += 1
        elif kind == "income":
            income_pt += row["amount_pt"]

    prev_spend = 0
    prev_income = 0
    if bounds.get("prev_start"):
        for row in prev_rows:
            if row.get("kind") in kinds or (row.get("kind") == "refund" and "free" in kinds):
                prev_spend += _row_value(row, basis)
            elif row.get("kind") == "income":
                prev_income += row["amount_pt"]

    outflow_pt = by_kind["free"] + by_kind["fixed"] + by_kind["goal"]
    net_saved_pt = income_pt - outflow_pt
    savings_rate_pct = round((net_saved_pt / income_pt) * 100, 1) if income_pt > 0 else None
    has_prev = bounds.get("prev_start") is not None
    return {
        "spend_pt": spend_pt,
        "free_pt": by_kind["free"],
        "fixed_pt": by_kind["fixed"],
        "goal_pt": by_kind["goal"],
        "income_pt": income_pt,
        "outflow_pt": outflow_pt,
        "net_saved_pt": net_saved_pt,
        "savings_rate_pct": savings_rate_pct,
        "daily_avg_pt": spend_pt // days,
        "entry_count": count,
        "days": days,
        "prev": {
            "spend_pt": prev_spend if has_prev else None,
            "income_pt": prev_income if has_prev else None,
            "spend_delta_pct": _delta_pct(spend_pt, prev_spend) if has_prev else None,
            "income_delta_pct": _delta_pct(income_pt, prev_income) if has_prev else None,
        },
    }


def basis_totals(rows):
    """Compare my-share vs full-amount period spending totals in code."""
    return {
        "mine_spend_pt": sum(_row_value(row, "mine") for row in rows),
        "gross_spend_pt": sum(_row_value(row, "gross") for row in rows),
    }


def cashflow_formula(month_row):
    """Formula breakdown for the latest month's money-in vs money-out panel."""
    free_pt = month_row.get("used_pt", 0)
    fixed_pt = month_row.get("fixed_pt", 0)
    goal_pt = month_row.get("goal_pt", 0)
    income_pt = month_row.get("income_pt", 0)
    spent_pt = free_pt + fixed_pt + goal_pt
    return {
        "month": month_row.get("month", ""),
        "income_pt": income_pt,
        "free_pt": free_pt,
        "fixed_pt": fixed_pt,
        "goal_pt": goal_pt,
        "spent_pt": spent_pt,
        "net_pt": income_pt - spent_pt,
    }


def _trailing_averages(rows, month):
    recent = set(recent_months(month, 3))
    by_month = defaultdict(lambda: [0, 0])
    for row in rows:
        m = (row.get("date") or "")[:7]
        if m not in recent or row.get("deleted"):
            continue
        val = my_share(row)
        if row.get("kind") == "fixed":
            by_month[m][0] += val
        elif row.get("kind") == "free":
            by_month[m][1] += val
    count = len(by_month)
    if not count:
        return 0, 0
    return sum(v[0] for v in by_month.values()) // count, sum(v[1] for v in by_month.values()) // count


def budget_calculator_context(store, income_pt, mode, now, note="", splits=None):
    """Assemble strictly bounded household planning context for the AI budget calculator."""
    month = dates.current_month(now)
    config = store.get("state", "config") or {}
    plans = store.rows("plans")
    txs = store.rows("transactions", "deleted eq false")
    if splits is None:
        splits = store.rows("allocations")
    accounts = store.rows("accounts")
    valuations = store.rows("valuations")
    trades = store.rows("trades")
    goals = [
        goal_view(g, plans, month, splits)
        for g in store.rows("goals")
        if g.get("status", "active") == "active"
    ]
    goals.sort(key=lambda g: (g.get("priority", 0), g.get("id", "")))
    active_goals = [
        {"id": g["id"], "name": g["name"], "left_pt": g["left_pt"], "priority": g["priority"]}
        for g in goals
        if g["left_pt"] > 0
    ]
    avg_fixed_pt, avg_free_pt = _trailing_averages(txs, month)
    money = money_now(accounts, txs, valuations, trades)
    return {
        "income_pt": income_pt,
        "mode": mode,
        "month": month,
        "profile": str(config.get("profile") or "")[:1200],
        "note": str(note or "")[:400],
        "avg_fixed_pt": avg_fixed_pt,
        "avg_free_pt": avg_free_pt,
        "cash_pt": money["cash_pt"],
        "investments_pt": money["investments_pt"],
        "goals": active_goals,
    }


def _extract_goal_allocs(raw, active_goals):
    goal_caps = {g["id"]: max(0, int(g.get("left_pt") or 0)) for g in active_goals}
    out = {}
    for item in raw.get("goals") or ():
        is_d = isinstance(item, dict)
        gid = str(item.get("id") or "") if is_d else str(getattr(item, "id", "") or "")
        amt = float((item.get("amount_egp") if is_d else getattr(item, "amount_egp", 0)) or 0)
        if gid in goal_caps and amt > 0:
            pt = min(goal_caps[gid], to_pt(round(amt, 2)))
            if pt > 0:
                out[gid] = pt
    return out


def normalize_budget_suggestion(raw, income_pt, active_goals):
    """Clamp negatives, cap active goals at remaining cost, and scale proportionally in integer piasters."""
    raw = raw or {}
    buckets = {
        f"{name}_pt": to_pt(round(max(0.0, float(raw.get(f"{name}_egp") or 0)), 2))
        for name in SPLIT_BUCKETS
    }
    goal_allocs = _extract_goal_allocs(raw, active_goals)
    total = sum(buckets.values()) + sum(goal_allocs.values())
    if total > income_pt > 0:
        buckets = {k: (v * income_pt) // total for k, v in buckets.items()}
        goal_allocs = {k: (v * income_pt) // total for k, v in goal_allocs.items() if (v * income_pt) // total > 0}
        total = sum(buckets.values()) + sum(goal_allocs.values())
    return buckets | {
        "goal_allocations": goal_allocs,
        "unallocated_pt": max(0, income_pt - total),
        "explanation": str(raw.get("explanation") or "").strip()[:500],
    }
