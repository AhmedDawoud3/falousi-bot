"""Tool Pydantic argument models and access-level tool groups."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from falousi.domain import policy


class MonthSummary(BaseModel):
    """This or another month's free number: used, budget, remaining, and daily guidance."""

    month: str | None = Field(description="YYYY-MM, or null for the current month")


class QueryTransactions(BaseModel):
    """List entries, newest first, optionally filtered."""

    month: str | None = Field(description="YYYY-MM, or null for all time")
    category: str | None = Field(description="A category path; entries anywhere under it match")
    note_contains: str | None
    kind: str | None
    merchant: str | None = Field(default=None, description="Merchant name, canonical id, or alias")


class SpendingBy(BaseModel):
    """Total of the owner's share of free spending for a month, grouped."""

    group: Literal["category", "note", "merchant"]
    month: str | None = Field(description="YYYY-MM, or null for the current month")


class ListMerchants(BaseModel):
    """List known canonical merchants with bilingual names, aliases, spend rules, and counts."""


class ListMemories(BaseModel):
    """List saved memory rules sorted by priority, hits, and label."""


class RememberRule(BaseModel):
    """Save a deterministic memory rule for future matching transactions."""

    label: str = Field(default="", max_length=80)
    merchant: str | None = Field(default=None, max_length=80)
    raw_payee_pattern: str | None = Field(default=None, max_length=80)
    keyword: str | None = Field(default=None, max_length=80)
    amount_egp: float | None = Field(default=None, gt=0, le=100_000)
    min_amount_egp: float | None = Field(default=None, ge=0, le=100_000)
    max_amount_egp: float | None = Field(default=None, ge=0, le=100_000)
    time_window: str | None = Field(
        default=None,
        max_length=20,
        description="morning|afternoon|evening|night or HH:MM-HH:MM",
    )
    day_type: Literal["weekday", "weekend"] | None = None
    set_note: str | None = Field(default=None, max_length=80)
    set_merchant: str | None = Field(default=None, max_length=80)
    set_category: str | None = Field(default=None, max_length=policy.CATEGORY_MAX)
    set_kind: Literal["free", "fixed", "goal", "to_person", "from_person"] | None = None


class ForgetMemory(BaseModel):
    """Delete one saved memory rule by id."""

    id: str = Field(pattern=r"^[\w-]{1,40}$")


class Categories(BaseModel):
    """The category tree with this month's totals and limits."""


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
    """The owner's own description of themselves."""


class AgentNotes(BaseModel):
    """Your own saved notes."""


class Lessons(BaseModel):
    """Owner hand corrections and habitual note categories."""


class WhatIf(BaseModel):
    """Code-computed what-if projection for one financial change."""

    kind: Literal["purchase", "recurring_cost", "income_change", "sell_investments"]
    amount: float = Field(
        ge=-10_000_000,
        le=100_000_000,
        description=(
            "purchase: its price; recurring_cost: per month, negative for a saving; "
            "income_change: per month, negative for less; sell_investments: the value sold"
        ),
    )


class FollowUps(BaseModel):
    """The check-ins you booked for yourself that are still waiting, soonest first."""


class FollowUp(BaseModel):
    """Book a check-in for yourself on a Cairo date and hour (max 10 waiting, 90 days)."""

    date: str = Field(description="YYYY-MM-DD, from today to 90 days ahead")
    hour: int | None = Field(default=None, description="Cairo hour 0-23, or null for 9")
    task: str = Field(
        max_length=300, description="What to do then, written to yourself, in English"
    )


class CancelFollowUp(BaseModel):
    """Cancel one of your waiting check-ins."""

    id: str = Field(pattern=r"^[\w-]{1,40}$")


class AddTransaction(BaseModel):
    """Log an entry requested by the owner or clearly missing repeating item."""

    amount: float = Field(gt=0, le=100000)
    note: str = Field(max_length=80)
    kind: Literal["free", "fixed", "income"]
    category: str = Field(
        max_length=policy.CATEGORY_MAX,
        description="A path such as «أكل › قهوة»; reuse an existing one",
    )
    date: str | None = Field(default=None, description="YYYY-MM-DD, or null for today")
    account: str | None = Field(default=None, description="Account name or id, or null for default")
    merchant: str | None = Field(default=None, max_length=80)
    reason: str


class EditTransaction(BaseModel):
    """Change one entry. Use null for anything that stays the same."""

    id: str
    amount: float | None = Field(default=None, gt=0, le=100000)
    note: str | None = Field(default=None, max_length=80)
    category: str | None = Field(default=None, max_length=policy.CATEGORY_MAX)
    kind: Literal["free", "fixed", "income"] | None = None
    date: str | None = Field(default=None, description="YYYY-MM-DD, or null to keep unchanged")
    account: str | None = Field(
        default=None, description="Account name or id, or null to keep unchanged"
    )
    merchant: str | None = Field(default=None, max_length=80)
    reason: str


class DeleteTransaction(BaseModel):
    """Remove one entry."""

    id: str
    reason: str


class MergeCategories(BaseModel):
    """Merge one category path into another with everything under it."""

    from_label: str
    to_label: str
    reason: str


class RestructureCategories(BaseModel):
    """Restructure the category tree from an owner instruction."""

    instruction: str = Field(max_length=400)
    reason: str = Field(max_length=200)


class BillShare(BaseModel):
    person: str = Field(max_length=40, description="Another person's name, never the owner")
    lines: list[int] | None = Field(
        default=None, description="Indexes into the entry's receipt lines"
    )
    amount: float | None = Field(default=None, ge=0, le=100000, description="This person's part")


class BillPayment(BaseModel):
    person: str | None = Field(max_length=40, description="Who paid at the counter; null for owner")
    amount: float = Field(gt=0, le=100000)


class Repaid(BaseModel):
    person: str = Field(max_length=40)
    account: str | None = Field(
        description="The owner's account the money went into or came from; null for default"
    )


class SplitBill(BaseModel):
    """Split one spending entry between the owner and others; code computes every share."""

    id: str
    method: Literal["items", "amounts", "equal"]
    shares: list[BillShare] = Field(min_length=1, max_length=10)
    include_extras: bool
    paid: list[BillPayment] | None
    repaid: list[Repaid] | None
    reason: str = Field(max_length=200)


class SplitSlice(BaseModel):
    name: str = Field(default="", max_length=80, description="Product or item name, optional")
    amount: float = Field(gt=0, le=100000, description="Slice amount in EGP")
    category: str = Field(min_length=1, max_length=policy.CATEGORY_MAX)


class SplitEntryCategories(BaseModel):
    """Split one spending entry across item categories; remainder stays in remainder_category."""

    id: str
    slices: list[SplitSlice] = Field(min_length=1, max_length=30)
    remainder_category: str | None = Field(
        default=None,
        max_length=policy.CATEGORY_MAX,
        description="Optional fallback category for any unallocated remainder",
    )
    reason: str = Field(max_length=200)


class WriteNote(BaseModel):
    """Save or replace one of your own notes."""

    id: str | None = Field(description="An existing note's id, or null for a new note")
    text: str = Field(max_length=500)


class DeleteNote(BaseModel):
    """Delete one of your own notes."""

    id: str


class SendMessage(BaseModel):
    """Send a Telegram message for something the owner should see today."""

    text: str = Field(max_length=1000)


class GoalShare(BaseModel):
    goal_id: str
    amount: float


class CreateProposal(BaseModel):
    """Propose an owner-approved change (`allocation`/`mode`/`budget`/`split`/etc.)."""

    type: Literal["budget", "split", "profile", "account", "goal", "allocation", "mode"]
    name: str | None = Field(default=None, max_length=40, description="Account or goal name")
    account_type: Literal["cash", "bank", "wallet", "investment"] | None = None
    amount: float | None = Field(default=None, ge=0, le=100_000_000)
    priority: int | None = Field(default=None, ge=0, le=100)
    free: float | None = Field(description="New free number, for budget and split")
    income: float | None
    fixed: float | None
    invest: float | None
    safety: float | None
    profile_text: str | None = Field(description="New profile text, for profile")
    income_id: str | None = Field(default=None, description="Income entry id for allocation")
    goals: list[GoalShare] | None = Field(default=None, description="Goal ids with amounts")
    mode: Literal["monthly", "income"] | None = None
    reason: str = Field(max_length=400)


ACCESS: dict[str, tuple[type[BaseModel], ...]] = {
    "read": (
        MonthSummary,
        QueryTransactions,
        SpendingBy,
        ListMerchants,
        ListMemories,
        Categories,
        GoalsAndPlan,
        IncomePaths,
        WhatIf,
        Holdings,
        People,
        Accounts,
        Profile,
        AgentNotes,
        Lessons,
        FollowUps,
    ),
    "entries": (
        AddTransaction,
        EditTransaction,
        DeleteTransaction,
        MergeCategories,
        RestructureCategories,
        SplitBill,
        SplitEntryCategories,
    ),
    "notes": (WriteNote, DeleteNote, RememberRule, ForgetMemory),
    "message": (SendMessage,),
    "propose": (CreateProposal,),
    "followups": (FollowUp, CancelFollowUp),
}


def tools_for(*levels: str) -> tuple[type[BaseModel], ...]:
    return tuple(tool for level in levels for tool in ACCESS[level])


READ_TOOLS = tools_for("read")
WRITE_TOOLS = tools_for("entries", "notes", "message", "propose", "followups")
CHAT_TOOLS = tools_for("read", "notes", "propose", "entries", "followups")
INCOME_TOOLS = tools_for("read", "propose")
