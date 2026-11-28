"""The agent's tools: argument models the model sees, grouped by access level, and the code that runs them.
Raw text never leaves here: only validated fields reach the model. Every write goes through the audit log."""

import json
import re
from datetime import date as date_cls
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from falousi import dates, followups, investments, planner, policy, proposals
from falousi.money import fmt, to_pt
from falousi.store import transaction_row

QUERY_LIMIT = 200
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _valid_iso_date(value):
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        return None
    try:
        return date_cls.fromisoformat(value).isoformat()
    except ValueError:
        return None


# Read tools


class MonthSummary(BaseModel):
    """This or another month's free number: used, budget, remaining, and daily guidance. In income mode, the current
    free number is a pool: what was split into free since it started, what was spent, what is left and how long it lasts."""

    month: str | None = Field(description="YYYY-MM, or null for the current month")


class QueryTransactions(BaseModel):
    """List entries, newest first, optionally filtered."""

    month: str | None = Field(description="YYYY-MM, or null for all time")
    category: str | None = Field(description="A category path; entries anywhere under it match")
    note_contains: str | None
    kind: str | None


class SpendingBy(BaseModel):
    """Total of the owner's share of free spending for a month, grouped."""

    group: Literal["category", "note"]
    month: str | None = Field(description="YYYY-MM, or null for the current month")


class Categories(BaseModel):
    """The category tree: every path, like «أكل › قهوة › بن», with this month's total (it includes everything under it) and limit."""


class GoalsAndPlan(BaseModel):
    """Goals with money set aside and ready dates, and this month's split."""


class IncomePaths(BaseModel):
    """Income paths compared, including the case where investments fall 20%."""


class Holdings(BaseModel):
    """Investment holdings with cost and profit and loss."""


class People(BaseModel):
    """Who owes the owner money and whom the owner owes, with names."""


class Accounts(BaseModel):
    """Accounts and their balances."""


class Profile(BaseModel):
    """The owner's own description of themselves. The most trusted source."""


class AgentNotes(BaseModel):
    """Your own saved notes."""


class Lessons(BaseModel):
    """What the owner taught by correcting entries by hand (note, category, kind), newest first, and their usual category
    per note in recent entries. Follow them when tidying categories."""




class WhatIf(BaseModel):
    """What one change would do, worked out by code: cash now, the monthly saving, money in 12 months, runway in months
    and each goal's ready month, before and after. Quote these figures; never work out your own."""

    kind: Literal["purchase", "recurring_cost", "income_change", "sell_investments"]
    amount: float = Field(
        ge=-10_000_000,
        le=100_000_000,
        description="purchase: its price; recurring_cost: per month, negative for a saving; income_change: per month, "
        "negative for less; sell_investments: the value sold",
    )


class FollowUps(BaseModel):
    """The check-ins you booked for yourself that are still waiting, soonest first."""


class FollowUp(BaseModel):
    """Book a check-in for yourself: on that Cairo date and hour, a job runs with `task` as its instructions and the job
    tools. Use it for something to look at later, like whether a refund arrived or how a habit is going. At most 10 wait
    at once, at most 90 days ahead."""

    date: str = Field(description="YYYY-MM-DD, from today to 90 days ahead")
    hour: int | None = Field(default=None, description="Cairo hour 0-23, or null for 9")
    task: str = Field(max_length=300, description="What to do then, written to yourself, in English")


class CancelFollowUp(BaseModel):
    """Cancel one of your waiting check-ins."""

    id: str = Field(pattern=r"^[\w-]{1,40}$")


# Write tools


class AddTransaction(BaseModel):
    """Log an entry: one the owner asked for in the chat, or in a job a clearly missing repeating item. It is marked as
    coming from you."""

    amount: float = Field(gt=0, le=100000)
    note: str = Field(max_length=80)
    kind: Literal["free", "fixed", "income"]
    category: str = Field(max_length=policy.CATEGORY_MAX, description="A path such as «أكل › قهوة»; reuse an existing one")
    date: str | None = Field(default=None, description="YYYY-MM-DD, or null for today")
    account: str | None = Field(default=None, description="Account name or id, or null for default")
    reason: str


class EditTransaction(BaseModel):
    """Change one entry. Use null for anything that stays the same."""

    id: str
    amount: float | None = Field(default=None, gt=0, le=100000)
    note: str | None = Field(default=None, max_length=80)
    category: str | None = Field(default=None, max_length=policy.CATEGORY_MAX)
    kind: Literal["free", "fixed", "income"] | None = None
    date: str | None = Field(default=None, description="YYYY-MM-DD, or null to keep unchanged")
    account: str | None = Field(default=None, description="Account name or id, or null to keep unchanged")
    reason: str


class DeleteTransaction(BaseModel):
    """Remove one entry."""

    id: str
    reason: str


class MergeCategories(BaseModel):
    """Merge one category path into another, with everything under it: «قهوة» into «أكل › قهوة» moves «قهوة › بن» to
    «أكل › قهوة › بن». Entries move with it and the first path disappears."""

    from_label: str
    to_label: str
    reason: str


class RestructureCategories(BaseModel):
    """Restructure the category tree from an owner instruction (e.g. 'Make Coffee its own top-level category',
    'Move Tea under Drinks'). Pins moved categories by default so future AI classifications respect the layout."""

    instruction: str = Field(max_length=400)
    reason: str = Field(max_length=200)


class BillShare(BaseModel):
    person: str = Field(max_length=40, description="Another person's name, never the owner")
    lines: list[int] | None = Field(default=None, description="For items: indexes into the entry's receipt lines")
    amount: float | None = Field(default=None, ge=0, le=100000, description="For amounts: this person's part")


class BillPayment(BaseModel):
    person: str | None = Field(max_length=40, description="Who paid at the counter; null for the owner")
    amount: float = Field(gt=0, le=100000)


class Repaid(BaseModel):
    person: str = Field(max_length=40)
    account: str | None = Field(description="The owner's account the money went into or came from, as named; null for the default")


class SplitBill(BaseModel):
    """Split one spending entry, usually a receipt, between the owner and others. You choose how; code works out every
    part. items: each person's receipt lines (by index, as QueryTransactions shows them), with VAT and service shared in
    proportion when include_extras, else the owner carries them; lines nobody claims are the owner's. amounts: each
    person's stated part, the rest is the owner's. equal: everyone listed plus the owner. `paid` is who paid at the
    counter (null: the owner paid it all). `repaid` lists people who already settled their part, and the account it went
    through; anyone not listed owes it."""

    id: str
    method: Literal["items", "amounts", "equal"]
    shares: list[BillShare] = Field(min_length=1, max_length=10)
    include_extras: bool
    paid: list[BillPayment] | None
    repaid: list[Repaid] | None
    reason: str = Field(max_length=200)


class WriteNote(BaseModel):
    """Save or replace one of your own notes."""

    id: str | None = Field(description="An existing note's id, or null for a new note")
    text: str = Field(max_length=500)


class DeleteNote(BaseModel):
    """Delete one of your own notes."""

    id: str


class SendMessage(BaseModel):
    """Send a Telegram message, only for something the owner should see today. There is a daily limit."""

    text: str = Field(max_length=1000)


class GoalShare(BaseModel):
    goal_id: str
    amount: float


class CreateProposal(BaseModel):
    """Propose a change you may not make yourself. The owner approves or rejects it in the inbox or the chat.
    `allocation` splits one income entry (income mode); `mode` switches the budget between monthly and income."""

    type: Literal["budget", "split", "profile", "account", "goal", "allocation", "mode"]
    name: str | None = Field(default=None, max_length=40, description="Account or goal name, for account and goal")
    account_type: Literal["cash", "bank", "wallet", "investment"] | None = Field(default=None, description="For account")
    amount: float | None = Field(default=None, ge=0, le=100_000_000, description="Account's current balance, or goal's price")
    priority: int | None = Field(default=None, ge=0, le=100, description="Goal order, 1 comes first")
    free: float | None = Field(description="New free number, for budget and split")
    income: float | None
    fixed: float | None
    invest: float | None
    safety: float | None
    profile_text: str | None = Field(description="New profile text, for profile")
    income_id: str | None = Field(default=None, description="The income entry's id, for allocation")
    goals: list[GoalShare] | None = Field(default=None, description="Goal ids with amounts, for allocation")
    mode: Literal["monthly", "income"] | None = Field(default=None, description="For mode: monthly free number, or a pool filled by splitting each income")
    reason: str = Field(max_length=400)


# What each kind of run may do is a set of access levels, never a hand-built list of tools.
ACCESS = {
    "read": (MonthSummary, QueryTransactions, SpendingBy, Categories, GoalsAndPlan, IncomePaths, WhatIf, Holdings, People, Accounts, Profile, AgentNotes, Lessons, FollowUps),
    "entries": (AddTransaction, EditTransaction, DeleteTransaction, MergeCategories, RestructureCategories, SplitBill),
    "notes": (WriteNote, DeleteNote),
    "message": (SendMessage,),
    "propose": (CreateProposal,),
    "followups": (FollowUp, CancelFollowUp),
}


def tools_for(*levels):
    return tuple(tool for level in levels for tool in ACCESS[level])


READ_TOOLS = tools_for("read")
WRITE_TOOLS = tools_for("entries", "notes", "message", "propose", "followups")
# The chat, from any channel, may change entries when the owner asks (tools.Guard makes it ask first when unsure).
# Accounts, goals, the free number, the split and the profile stay proposals the owner taps.
CHAT_TOOLS = tools_for("read", "notes", "propose", "entries", "followups")
INCOME_TOOLS = tools_for("read", "propose")


ASK_FIRST = "Ask the owner first: say exactly what you will change, and change it after they agree."
MAX_UNASKED_CHANGES = 3


class Guard:
    """Chat runs only: code holds back a change the owner may not have meant. That is an entry no search in this run
    found on its own (two coffees yesterday: which one?), or more than MAX_UNASKED_CHANGES entry changes in one run.
    A refusal is recorded, and the next chat run, which always starts from a new owner message, may go ahead."""

    def __init__(self, store, scope, known=()):
        """`known`: entries the owner just pointed at, such as the receipt they sent minutes ago."""
        self.store = store
        self.row = f"ask-first-{scope}"
        self.lifted = bool(store.get("state", self.row))
        if self.lifted:
            store.delete("state", self.row)
        self.alone = set(known)
        self.changes = 0

    def seen(self, rows):
        if len(rows) == 1:
            self.alone.add(rows[0]["RowKey"])

    def refuse(self, entry_id=None, count=1):
        """A refusal for the model, or None when the change may go ahead."""
        if self.lifted or ((entry_id is None or entry_id in self.alone) and self.changes + count <= MAX_UNASKED_CHANGES):
            return None
        self.store.merge("state", self.row, {"asked": True})
        return {"error": ASK_FIRST}

    def done(self, count=1, entry_id=None):
        self.changes += count
        if entry_id:
            self.alone.add(entry_id)


class _NoGuard:
    """Jobs: the owner is not there to ask, and every change can be undone from the inbox."""

    changes = 0

    def seen(self, rows):
        pass

    def refuse(self, entry_id=None, count=1):
        return None

    def done(self, count=1, entry_id=None):
        pass


def _receipt_view(text):
    receipt = json.loads(text)
    lines = []
    for index, line in enumerate(receipt.get("lines") or []):
        row = {"index": index, "name": line["name"], "amount": fmt(line["pt"])}
        if line.get("item"):
            row["item"] = line["item"]
        if line.get("qty") is not None:
            row["qty"] = line["qty"]
        lines.append(row)
    view = {
        "merchant": receipt.get("merchant", ""),
        "lines": lines,
        "vat": fmt(receipt.get("vat_pt", 0)),
        "service": fmt(receipt.get("service_pt", 0)),
        "total": fmt(receipt.get("total_pt", 0)),
    }
    for key in ("store_type", "date", "time", "payment"):
        if receipt.get(key):
            view[key] = receipt[key]
    if receipt.get("delivery_pt"):
        view["delivery"] = fmt(receipt["delivery_pt"])
    if receipt.get("discount_pt"):
        view["discount"] = fmt(receipt["discount_pt"])
    return view


def _shown(figures):
    """Piaster figures as the model reads them; everything else as is."""
    shown = {}
    for key, value in figures.items():
        if key.endswith("_pt"):
            shown[key[:-3]] = fmt(value)
        elif key == "goals":
            shown[key] = [_shown(goal) for goal in value]
        else:
            shown[key] = value
    return shown


class Toolbox:
    def __init__(self, core, audit, send_limited):
        self.core = core
        self.store = core.store
        self.audit = audit
        self.send_limited = send_limited
        self._guards = {}  # by run id: one Toolbox serves concurrent runs

    def call(self, model, args, run_id, now, guard=None):
        self._guards[run_id] = guard or _NoGuard()
        try:
            return getattr(self, f"_tool_{model.__name__}")(args, run_id, now)
        finally:
            self._guards.pop(run_id, None)

    def _guard(self, run_id):
        return self._guards[run_id]

    # Read tools. Raw text never leaves here: only validated fields reach the model.

    def _entry(self, row, names):
        return {
            "id": row["RowKey"],
            "date": row["date"],
            "amount": fmt(row["amount_pt"]),
            "my_share": fmt(policy.my_share(row)),
            "kind": row["kind"],
            "category": row.get("category", ""),
            "note": row.get("note", ""),
            "source": row.get("source", ""),
            "estimated": row.get("estimated", False),
            "people": {names.get(share["person"], share["person"]): fmt(share["pt"]) for share in policy.shares_of(row)},
        } | ({"receipt": _receipt_view(row["receipt"])} if row.get("receipt") else {})

    def _names(self):
        return {row["RowKey"]: row["name"] for row in self.store.rows("people")}

    def _free_rows(self, month):
        return [row for row in self.core.month_rows(month) if row["kind"] == "free"]

    def _tool_MonthSummary(self, args, _run, now):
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
                "unsplit_income": fmt(sum(row["amount_pt"] for row in self.core.unsplit_income(now))),
            }
        month = args.month or dates.current_month(now)
        free = self._free_rows(month)
        budget = self.core.budget(month)
        used = sum(policy.my_share(row) for row in free)
        summary = {"month": month, "used": fmt(used), "budget": fmt(budget), "remaining": fmt(budget - used), "entries": len(free)}
        if month == dates.current_month(now):
            guide = planner.guidance(used, budget, now)
            summary |= {
                "safe_per_day": fmt(guide["safe_per_day_pt"]),
                "days_left": guide["days_left"],
                "projected_month_end": fmt(guide["projected_pt"]) if guide["projected_pt"] is not None else None,
                "run_out_date": guide["run_out_date"],
            }
        return summary

    def _tool_QueryTransactions(self, args, _run, _now):
        rows = self.store.rows("transactions", "deleted eq false") if not args.month else self.core.month_rows(args.month)
        if args.category:
            rows = [row for row in rows if policy.in_category(row.get("category", ""), self._input_key(args.category))]
        if args.note_contains:
            rows = [row for row in rows if policy.normalize(args.note_contains) in policy.normalize(row.get("note", ""))]
        if args.kind:
            rows = [row for row in rows if row["kind"] == args.kind]
        self._guard(_run).seen(rows)
        names = self._names()
        return {"count": len(rows), "total_my_share": fmt(sum(policy.my_share(row) for row in rows)), "entries": [self._entry(row, names) for row in rows[:QUERY_LIMIT]]}

    def _tool_SpendingBy(self, args, _run, now):
        free = self._free_rows(args.month or dates.current_month(now))
        if args.group == "note":
            return {"groups": [{"note": row["note"], "total": fmt(row["total_pt"]), "count": row["count"]} for row in planner.top_notes(free)]}
        return {"groups": [self._category_view(row) for row in planner.by_category(free, self.store.rows("categories"))]}

    @staticmethod
    def _category_view(node):
        return {"category": node["category"], "total": fmt(node["total_pt"]), "limit": fmt(node["limit_pt"]) if node["limit_pt"] else None}

    def _tool_Categories(self, _args, _run, now):
        tree = planner.by_category(self._free_rows(dates.current_month(now)), self.store.rows("categories"))
        totals = {node["key"]: node for node in planner.flat_categories(tree)}
        rows = sorted(self.store.rows("categories"), key=lambda row: policy.stored_parts(row.get("canonical") or ""))
        empty = {"total_pt": 0}
        return {
            "categories": [
                self._category_view({**row, **(totals.get(row["RowKey"]) or totals.get(policy.category_key(row.get("canonical") or ""), empty)), "category": row.get("canonical") or "", "limit_pt": row.get("limit_pt")})
                for row in rows
                if row.get("canonical")
            ]
        }

    def _tool_GoalsAndPlan(self, _args, _run, now):
        month = dates.current_month(now)
        self.core.budget(month)
        plans = self.store.rows("plans")
        plan = next((row for row in plans if row["RowKey"] == month), {})
        splits = self.core.splits()
        goals = [planner.goal_view(goal, plans, month, splits) for goal in self.store.rows("goals")]
        return {
            "budget_mode": self.core.mode(),
            "goals": [
                {"id": goal["id"], "name": goal["name"], "priority": goal["priority"], "status": goal["status"], "price": fmt(goal["price_pt"]), "saved": fmt(goal["saved_pt"]), "left": fmt(goal["left_pt"]), "ready": goal["ready"], "ready_month": goal["ready_month"]}
                for goal in goals
            ],
            "plan": {name: fmt(plan.get(f"{name}_pt", 0)) for name in ("income", "free", "fixed", "invest", "safety")},
        }

    def _money(self):
        return planner.money_now(
            self.store.rows("accounts"),
            self.store.rows("transactions", "deleted eq false"),
            self.store.rows("valuations"),
            self.store.rows("trades"),
        )

    def _tool_IncomePaths(self, _args, _run, now):
        month = dates.current_month(now)
        self.core.budget(month)
        plans = self.store.rows("plans")
        plan = next((row for row in plans if row["RowKey"] == month), {})
        saving = plan.get("income_pt", 0) - plan.get("free_pt", 0) - plan.get("fixed_pt", 0)
        splits = self.core.splits()
        goals_left = sum(view["left_pt"] for view in (planner.goal_view(goal, plans, month, splits) for goal in self.store.rows("goals", "status eq 'active'")))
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
                    "normal": {key: fmt(value) if key.endswith("_pt") else value for key, value in view["normal"].items()},
                    "investments_down_20": {key: fmt(value) if key.endswith("_pt") else value for key, value in view["investments_down"].items()},
                }
            )
        return {"paths": paths}

    def _tool_WhatIf(self, args, _run, now):
        if args.kind in ("purchase", "sell_investments") and args.amount < 0:
            return {"error": "That amount can't be negative."}
        month = dates.current_month(now)
        self.core.budget(month)
        plans = self.store.rows("plans")
        plan = next((row for row in plans if row["RowKey"] == month), {})
        splits = self.core.splits()
        goals = [planner.goal_view(goal, plans, month, splits) for goal in self.store.rows("goals", "status eq 'active'")]
        goals.sort(key=lambda goal: goal["priority"] or 999)
        try:
            view = planner.what_if(args.kind, to_pt(args.amount), self._money(), plan, goals, month)
        except ValueError:
            return {"error": "That is more than is invested."}
        return {side: _shown(figures) for side, figures in view.items()}

    def _tool_Holdings(self, _args, _run, _now):
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        valuations = self.store.rows("valuations")

        def money(pt):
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

    def _tool_People(self, _args, _run, _now):
        balances = policy.person_balances(self.store.rows("transactions", "deleted eq false"))
        names = self._names()
        return {"people": [{"name": names.get(key, key), "they_owe_owner": fmt(pt) if pt > 0 else "0", "owner_owes": fmt(-pt) if pt < 0 else "0"} for key, pt in balances.items() if pt]}

    def _tool_Accounts(self, _args, _run, _now):
        accounts = self.store.rows("accounts")
        balances = policy.account_balances(accounts, self.store.rows("transactions", "deleted eq false"))
        return {"accounts": [{"name": row["name"], "type": row["type"], "balance": fmt(balances[row["RowKey"]])} for row in accounts]}

    def _tool_Profile(self, _args, _run, _now):
        return {"profile": (self.store.get("state", "config") or {}).get("profile", "")}

    def _tool_AgentNotes(self, _args, _run, _now):
        return {"notes": [{"id": row["RowKey"], "text": row["text"]} for row in self.store.rows("agentnotes")]}

    def _tool_Lessons(self, _args, _run, _now):
        lessons = sorted(self.store.rows("lessons"), key=lambda row: row.get("updated_utc", ""), reverse=True)
        usual = policy.habits(self.store.newest_transactions(500))
        return {
            "corrections": [{"lesson": policy.lesson_line(row), "times": row.get("count", 1), "last": row.get("updated_utc", "")[:10]} for row in lessons[:50]],
            "habits": [policy.habit_line(habit) for habit in usual[:30]],
        }

    # Write tools

    def _resolve_account(self, given):
        needle = (given or "").strip()
        if not needle:
            return None
        needle_low = needle.casefold()
        needle_norm = policy.normalize(needle)
        active = [row for row in self.core.read_accounts() if not row.get("archived")]
        for row in active:
            if row["RowKey"].casefold() == needle_low:
                return row["RowKey"]
        for row in active:
            name = row.get("name", "")
            if name.casefold() == needle_low or (needle_norm and policy.normalize(name) == needle_norm):
                return row["RowKey"]
        return None

    @staticmethod
    def _apply_income_edit(row, args, fields):
        if args.amount is not None:
            eff_amount = to_pt(args.amount)
        elif row["amount_pt"] == 0 and row.get("my_share_pt"):
            eff_amount = row["my_share_pt"]
        else:
            eff_amount = row["amount_pt"]
        if args.amount is not None or row["amount_pt"] != eff_amount:
            fields["amount_pt"] = eff_amount
        if "kind" in fields or args.amount is not None:
            fields["my_share_pt"] = eff_amount
        if "kind" in fields:
            fields |= {
                "category": "",
                "category_source": "",
                "goal_id": "",
                "refund_of": "",
                "to_account": "",
                "shares": "",
            }
        elif args.category is not None:
            fields |= {"category": "", "category_source": ""}

    def _apply_edit_kind_and_amount(self, row, args, fields, run_id, now):
        if args.kind is not None and args.kind != row["kind"]:
            if row["kind"] in ("to_person", "from_person"):
                return "Can't change kind of a person transfer."
            fields["kind"] = args.kind
        eff_kind = args.kind or row["kind"]
        if eff_kind == "income":
            self._apply_income_edit(row, args, fields)
            return None
        if args.amount is not None:
            corrected = policy.corrected_fields(row, to_pt(args.amount))
            if corrected is None:
                return "Other people's parts no longer fit in that amount."
            fields |= corrected
        if args.category is not None:
            fields["category"] = self.core.category(args.category, self._writer(run_id, now))
        if "kind" in fields:
            for key in ("goal_id", "refund_of", "to_account"):
                if row.get(key):
                    fields[key] = ""
        return None

    def _edit_fields(self, row, args, run_id, now):
        fields = {}
        if args.date is not None:
            valid_date = _valid_iso_date(args.date)
            if not valid_date:
                return None, "Invalid date; use YYYY-MM-DD."
            fields["date"] = valid_date
        if args.account is not None:
            resolved_acc = self._resolve_account(args.account)
            if not resolved_acc:
                return None, f"Unknown account: {args.account}."
            fields["account"] = resolved_acc
        if args.note is not None:
            fields["note"] = args.note
        err = self._apply_edit_kind_and_amount(row, args, fields, run_id, now)
        if err:
            return None, err
        return fields, None

    def _tool_AddTransaction(self, args, run_id, now):
        if args.date is not None:
            date = _valid_iso_date(args.date)
            if not date:
                return {"error": "Invalid date; use YYYY-MM-DD."}
        else:
            date = dates.local_date(now)
        if args.account is not None:
            account = self._resolve_account(args.account)
            if not account:
                return {"error": f"Unknown account: {args.account}."}
        else:
            account = self.core.default_account()
        guard = self._guard(run_id)
        refused = guard.refuse()
        if refused:
            return refused
        category = "" if args.kind == "income" else self.core.category(args.category, self._writer(run_id, now))
        fields = {"PartitionKey": "t"} | transaction_row(
            now,
            uuid4().hex[:8],
            date=date,
            amount_pt=to_pt(args.amount),
            my_share_pt=to_pt(args.amount),
            kind=args.kind,
            category=category,
            note=args.note,
            source="agent",
            channel="system",
            account=account,
            message_id=run_id,
            agent_run_id=run_id,
        )
        key = fields["RowKey"]
        self.store.add_transactions([{key_: value for key_, value in fields.items() if key_ != "PartitionKey"}])
        self.audit.record(run_id, "transactions", key, "add", None, fields, now)
        guard.done(entry_id=key)
        return {"ok": True, "id": key}

    def _tool_EditTransaction(self, args, run_id, now):
        row = self.store.get("transactions", args.id)
        if not row or row.get("deleted"):
            return {"error": "No such entry."}
        refused = self._guard(run_id).refuse(entry_id=args.id)
        if refused:
            return refused
        fields, err = self._edit_fields(row, args, run_id, now)
        if err:
            return {"error": err}
        self.audit.write(run_id, "transactions", args.id, "edit", fields, now)
        self._guard(run_id).done()
        return {"ok": True}

    def _tool_DeleteTransaction(self, args, run_id, now):
        row = self.store.get("transactions", args.id)
        if not row:
            return {"error": "No such entry."}
        refused = self._guard(run_id).refuse(entry_id=args.id)
        if refused:
            return refused
        self.audit.write(run_id, "transactions", args.id, "delete", {"deleted": True}, now)
        self._guard(run_id).done()
        return {"ok": True}

    def _tool_MergeCategories(self, args, run_id, now):
        source = self._input_key(args.from_label)
        target = policy.category_key(policy.category_path(args.to_label))
        if not source or not target or policy.in_category(args.to_label, source):
            return {"error": "Those categories can't be merged."}
        moving = [row for row in self.store.rows("transactions", "deleted eq false") if policy.in_category(row.get("category", ""), source)]
        refused = self._guard(run_id).refuse(count=len(moving))
        if refused:
            return refused
        moved, to_path = self.core.merge_category(self.audit, run_id, source, args.to_label, now)
        self._guard(run_id).done(moved)
        return {"ok": True, "moved": moved, "into": to_path}

    def _tool_RestructureCategories(self, args, run_id, now):
        from falousi import categorizer

        preview = categorizer.preview_category_command(self.core, args.instruction, now=now)
        if not preview.get("operations"):
            return {"error": "Could not resolve any category operation from that instruction."}
        refused = self._guard(run_id).refuse(count=max(1, preview.get("affected_entries", 0)))
        if refused:
            return refused
        res = categorizer.apply_category_command(self.core, preview["operations"], now=now)
        self._guard(run_id).done(max(1, preview.get("affected_entries", 0)))
        return {"ok": True, "summary": preview.get("summary", ""), **res}

    def _tool_SplitBill(self, args, run_id, now):
        row = self.store.get("transactions", args.id)
        if not row or row.get("deleted") or row["kind"] not in ("free", "fixed") or not row["amount_pt"]:
            return {"error": "No such spending entry, or nobody paid it from the owner's money."}
        if policy.shares_of(row):
            return {"error": "That entry is already shared. Undo that change first, or edit it."}
        refused = self._guard(run_id).refuse(entry_id=args.id)
        if refused:
            return refused
        person = self.core._person
        shares = [{"person": person(share.person), "lines": share.lines, "amount_pt": to_pt(share.amount or 0)} for share in args.shares]
        paid = {policy.ME: row["amount_pt"]}
        if args.paid:
            paid = {}
            for payment in args.paid:
                key = person(payment.person) if payment.person else policy.ME
                paid[key] = paid.get(key, 0) + to_pt(payment.amount)
        receipt = json.loads(row["receipt"]) if row.get("receipt") else None
        try:
            parts = policy.split_parts(row["amount_pt"], receipt, args.method, shares, args.include_extras)
            cash_out, mine, owed = policy.split_balances(parts, paid)
        except ValueError as error:
            return {"error": f"That split doesn't fit the entry ({error}). Check the lines, amounts and payments."}
        group = row.get("group_id") or uuid4().hex[:8]
        fields = {"amount_pt": cash_out, "my_share_pt": mine, "shares": json.dumps([{"person": key, "pt": pt} for key, pt in owed.items()], ensure_ascii=False), "group_id": group}
        self.audit.write(run_id, "transactions", args.id, "split", fields, now)
        settled = self._settle(args.repaid or [], owed, row, group, run_id, now)
        self._guard(run_id).done()
        names = self._names()
        return {
            "ok": True,
            "your_part": fmt(mine),
            "left_your_account": fmt(cash_out),
            "people": [
                {"name": names.get(key, key), "part": fmt(parts.get(key, 0)), "paid_at_counter": fmt(paid.get(key, 0))}
                | ({"owes_you": fmt(pt)} if pt > 0 else {"you_owe": fmt(-pt)})
                | ({"settled_through": settled[key]} if key in settled else {})
                for key, pt in owed.items()
            ],
        }

    def _settle(self, repaid, owed, row, group, run_id, now):
        """Each listed person's part settled now: their money in (from_person), or the owner's money out to them
        (to_person), through the account named, else the default one. Returns the account name per person."""
        accounts = {account["name"]: account for account in self.store.rows("accounts")}
        settled = {}
        for entry in repaid:
            key = self.core._person(entry.person)
            pt = owed.get(key, 0)
            if not pt:
                continue
            account = accounts.get(entry.account or "") or next(item for item in accounts.values() if item.get("is_default"))
            kind = "from_person" if pt > 0 else "to_person"
            fields = {"PartitionKey": "t"} | transaction_row(
                now, uuid4().hex[:8], offset=len(settled) + 1, date=row["date"], amount_pt=abs(pt), my_share_pt=0,
                shares=json.dumps([{"person": key, "pt": -pt}], ensure_ascii=False), kind=kind,
                note=row.get("note", ""), source="agent", channel="system", account=account["RowKey"],
                message_id=run_id, agent_run_id=run_id, group_id=group,
            )
            self.store.add_transactions([{name: value for name, value in fields.items() if name != "PartitionKey"}])
            self.audit.record(run_id, "transactions", fields["RowKey"], "add", None, fields, now)
            settled[key] = account["name"]
        return settled

    def _input_key(self, label):
        """The key of a category the model named: a stored node as written, else the label cleaned into a path."""
        key = policy.category_key(label)
        return key if self.store.get("categories", key) else policy.category_key(policy.category_path(label))

    def _writer(self, run_id, now):
        """Saves through the audit log, so new category nodes are undone with the run."""
        return lambda table, row, fields: self.audit.write(run_id, table, row, "category", fields, now)

    def _tool_WriteNote(self, args, run_id, now):
        note_id = args.id or uuid4().hex[:8]
        self.audit.write(run_id, "agentnotes", note_id, "note", {"text": args.text, "updated_utc": now.isoformat()}, now)
        return {"ok": True, "id": note_id}

    def _tool_DeleteNote(self, args, run_id, now):
        before = self.store.get("agentnotes", args.id)
        if not before:
            return {"error": "No such note."}
        self.store.delete("agentnotes", args.id)
        self.audit.record(run_id, "agentnotes", args.id, "note", dict(before), None, now)
        return {"ok": True}

    def _tool_FollowUps(self, _args, _run, _now):
        return {"waiting": [followups.view(row) for row in followups.waiting(self.store)]}

    def _tool_FollowUp(self, args, run_id, now):
        hour = followups.DEFAULT_HOUR if args.hour is None else args.hour
        refused = followups.check(self.store, args.date, hour, now.astimezone(dates.TZ).date())
        if refused:
            return {"error": refused}
        followup_id = uuid4().hex[:8]
        fields = {"due_date": args.date, "hour": hour, "task": args.task.strip(), "status": "pending", "booked_run": run_id, "booked_utc": now.isoformat()}
        self.audit.write(run_id, "state", followups.key(followup_id), "followup", fields, now)  # undoing the run cancels it
        return {"ok": True, "id": followup_id}

    def _tool_CancelFollowUp(self, args, run_id, now):
        row = self.store.get("state", followups.key(args.id))
        if not row or row.get("status") != "pending":
            return {"error": "No such waiting follow-up."}
        self.audit.write(run_id, "state", followups.key(args.id), "followup", {"status": "cancelled"}, now)
        return {"ok": True}

    def _tool_SendMessage(self, args, _run, now):
        if not self.send_limited(args.text, now):
            return {"error": "The daily message limit is reached. Do not try again today."}
        return {"ok": True}

    def _tool_CreateProposal(self, args, run_id, now):
        try:
            payload = proposals.check(self.core, args)
        except proposals.Refused as error:
            return {"error": str(error)}
        proposals.save(self.store, args.type, payload, args.reason, run_id, now)
        return {"ok": True}
