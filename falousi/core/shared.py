"""Shared constants, dataclasses, ContextVars, and pure formatting helpers for Core."""

from __future__ import annotations

import re
import sys
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import TYPE_CHECKING, Any

from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt, to_pt

MAX_SPENDING_PT = 10_000_000
MAX_BUDGET_PT = 1_000_000_000
PENDING_MINUTES = 10
LAST_COUNT = 5
MODES = ("monthly", "income")
INCOME_LOOKBACK_DAYS = 30
PACE_DAYS = 30
LESSONS_MAX = 200
HABIT_ROWS = 150
HABITS_SECONDS = 600
SPENDING_KINDS = {"free", "fixed", "goal"}
CATEGORIZABLE_KINDS = ("free", "fixed", "goal", "refund")
PERSON_KINDS = {"to_person", "from_person"}
SMS_KINDS = {"spend": "free", "income": "income", "own_transfer": "transfer"}
EXPORT_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
FIRST_ACCOUNTS = (
    ("cash", "فلوس", "cash", True),
    ("thndr", "ثاندر", "investment", False),
)

_FARE_STOPWORDS = frozenset(
    {
        "من",
        "الي",
        "الى",
        "ل",
        "في",
        "علي",
        "على",
        "عن",
        "رايح",
        "جاي",
        "ذهاب",
        "وعودة",
        "عودة",
        "مشوار",
        "to",
        "from",
        "and",
        "the",
        "for",
        "at",
    }
)

_new_income: ContextVar[list[str] | None] = ContextVar("new_income", default=None)
_new_spending: ContextVar[list[str] | None] = ContextVar("new_spending", default=None)
_new_enrich: ContextVar[list[str] | None] = ContextVar("new_enrich", default=None)
_saved_rows: ContextVar[list[dict[str, Any]] | None] = ContextVar("saved_rows", default=None)
_suggest_now: ContextVar[datetime | None] = ContextVar("suggest_now", default=None)
_suggest_force_ai: ContextVar[bool] = ContextVar("suggest_force_ai", default=False)


def cfg(name: str, default: Any) -> Any:
    """Read module-level tunables dynamically from falousi.core for test monkeypatching."""
    mod = sys.modules.get("falousi.core")
    return getattr(mod, name, default) if mod is not None else default


@dataclass(frozen=True)
class Settings:
    budget_default_pt: int = 800_000
    confirm_threshold_pt: int = 200_000
    max_voice_seconds: int = 60
    daily_voice_limit: int = 60

    @classmethod
    def from_env(cls) -> Settings:
        """Load runtime defaults from process environment variables."""
        import os

        return cls(
            budget_default_pt=to_pt(os.environ.get("MONTHLY_FREE_BUDGET_DEFAULT", "8000")),
            confirm_threshold_pt=to_pt(os.environ.get("CONFIRM_AMOUNT_THRESHOLD", "2000")),
            max_voice_seconds=int(os.environ.get("MAX_VOICE_SECONDS", "60")),
            daily_voice_limit=int(os.environ.get("DAILY_VOICE_LIMIT", "60")),
        )


@dataclass(frozen=True)
class Reply:
    text: str = ""
    filename: str = ""
    document: bytes = b""
    buttons: dict[str, Any] | None = None


@dataclass(frozen=True)
class Month:
    key: str
    free_rows: list[dict[str, Any]]
    budget_pt: int
    start: str = ""
    opening_pt: int = 0
    split_in_pt: int = 0
    split_count: int = 0

    def counts(self, day: str) -> bool:
        """Whether an entry dated `day` counts against this free number."""
        return day >= self.start if self.start else dates.month_of(day) == self.key

    @property
    def used_pt(self) -> int:
        return sum(policy.free_delta(row) for row in self.free_rows)

    @property
    def remaining_pt(self) -> int:
        return self.budget_pt - self.used_pt


def _pending_what(entry: dict[str, Any]) -> str:
    """One-line description of a waiting entry, for reminders and expiry notices."""
    if entry["action"] == "screenshot":
        return messages.what(
            sum(value["value_pt"] for value in entry["values"]), messages.SCREENSHOT_NOTE
        )
    if entry["action"] == "trade":
        trade = entry["trade"]
        amount = to_pt(trade["quantity"] * trade["price_pt"] / 100)
        return messages.what(
            amount, f"{messages.SIDES[trade['side']]} {trade['quantity']:g} {trade['ticker']}"
        )
    items = entry["items"]
    notes = "، ".join(
        item["note"] or item.get("person") or ""
        for item in items
        if item["note"] or item.get("person")
    )
    if any(item.get("amount_pt") is None for item in items):
        return notes or "؟"
    return messages.what(sum(item["amount_pt"] for item in items), notes)


def _involves_people(items: list[dict[str, Any]]) -> bool:
    return any(
        item["kind"] in PERSON_KINDS or item.get("paid_by") or item.get("others") for item in items
    )


def _fare_tokens(text: str) -> set[str]:
    norm = policy.normalize(text or "")
    tokens: set[str] = set()
    for tok in norm.split():
        if len(tok) > 3 and tok.startswith(("ال", "لل")):
            tok = tok[2:]
        if len(tok) >= 2 and tok not in _FARE_STOPWORDS:
            tokens.add(tok)
    return tokens


def _history_fare_pt(item: dict[str, Any], recent_rows: list[dict[str, Any]]) -> int | None:
    note = (item.get("note") or "").strip()
    note_norm = policy.normalize(note)
    mk = item.get("merchant_key") or (
        policy.merchant_key(item.get("merchant") or "") if item.get("merchant") else ""
    )
    tokens = _fare_tokens(note)
    if not (note_norm or mk or tokens):
        return None
    best_rank: tuple[int, int] | None = None
    best_pts: list[int] = []
    for cand in recent_rows:
        if cand.get("deleted") or cand.get("kind") not in SPENDING_KINDS or cand.get("estimated"):
            continue
        amt = int(cand.get("amount_pt") or 0)
        if amt <= 0:
            continue
        c_mk = cand.get("merchant_key") or (
            policy.merchant_key(cand.get("merchant") or "") if cand.get("merchant") else ""
        )
        c_note = policy.normalize(cand.get("note") or "")
        c_tokens = _fare_tokens(cand.get("note") or "")
        overlap = len(tokens & c_tokens) if (tokens and c_tokens) else 0
        same_m = bool(mk and c_mk and c_mk == mk)
        exact = bool(note_norm and c_note == note_norm)
        if same_m and (exact or overlap > 0):
            rank = (4, overlap)
        elif exact:
            rank = (3, overlap)
        elif overlap > 0:
            rank = (2, overlap)
        elif same_m and not tokens:
            rank = (1, 0)
        else:
            continue
        if best_rank is None or rank > best_rank:
            best_rank = rank
            best_pts = [amt]
        elif rank == best_rank:
            best_pts.append(amt)
    if not best_pts:
        return None
    return int(Decimal(str(median(best_pts))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _trade_fields(trade: dict[str, Any]) -> dict[str, Any]:
    return {
        "side": messages.SIDES[trade["side"]],
        "quantity": f"{trade['quantity']:g}",
        "ticker": trade["ticker"],
        "price": fmt(trade["price_pt"]),
    }


def _question(entry: dict[str, Any]) -> str:
    if entry["action"] == "merchant":
        choices = entry.get("merchant_choices") or []
        if len(choices) >= 2:
            return messages.ASK_MERCHANT.format(first=choices[0]["name"], second=choices[1]["name"])
    if entry["action"] == "friend":
        choices = entry.get("friend_choices") or []
        if len(choices) == 2:
            return messages.ASK_FRIEND.format(first=choices[0]["label"], second=choices[1]["label"])
        if len(choices) > 2:
            lines = "\n".join(f"{i}. {c['label']}" for i, c in enumerate(choices, 1))
            return messages.ASK_FRIEND_MANY.format(choices=lines)
    items = entry.get("items", [])
    if entry["action"] == "screenshot":
        lines = "\n".join(
            messages.item_line(value["value_pt"], value["ticker"] or messages.SCREENSHOT_TOTAL)
            for value in entry["values"]
        )
        return messages.SCREENSHOT_ASK.format(lines=lines)
    if entry["action"] == "trade":
        return messages.ASK_TRADE.format(**_trade_fields(entry["trade"]))
    if entry.get("duplicate"):
        what = messages.what(items[0]["amount_pt"], items[0]["note"])
        return messages.SMS_DUPLICATE.format(what=what, **entry["duplicate"])
    if _involves_people(items):
        return messages.ASK_PEOPLE.format(
            lines="\n".join(messages.people_line(item) for item in items)
        )
    if entry["action"] == "balance":
        template = messages.BALANCE_GAP if items[0]["kind"] == "free" else messages.BALANCE_SURPLUS
        question = template.format(
            expected=fmt(entry["expected_pt"]),
            stated=fmt(entry["stated_pt"]),
            gap=fmt(items[0]["amount_pt"]),
        )
        guess = messages.BALANCE_GUESS.format(guess=entry["guess"]) if entry.get("guess") else ""
        return messages.join(question, guess)
    if len(items) > 1:
        lines = "\n".join(
            messages.item_line(
                item.get("amount_pt"), item["note"], estimated=bool(item.get("estimated"))
            )
            for item in items
        )
        if all(item.get("amount_pt") is not None for item in items):
            if any(item.get("estimated") for item in items):
                total_pt = sum(item["amount_pt"] for item in items)
                lines += f"\nالمجموع: حوالي {fmt(total_pt)} ج"
            return messages.ASK_MANY.format(n=len(items), lines=lines)
        return f"سمعت {len(items)}:\n{lines}\nابعت المبلغ الصح أو قول «لأ»."
    if len(items) == 1 and items[0].get("amount_pt") is None:
        return messages.ASK_ONE.format(what=items[0].get("note") or "المشتريات")
    what_str = messages.what(items[0]["amount_pt"], items[0]["note"])
    if items[0].get("estimated"):
        what_str = f"حوالي {what_str}"
    return messages.ASK_ONE.format(what=what_str)


def _holding_fields(row: Any) -> dict[str, Any]:
    """Build holding valuation fields from a parsed screenshot holding row."""
    fields: dict[str, Any] = {
        "ticker": row.ticker,
        "value_pt": to_pt(row.value),
        "asset_class": row.asset_class,
    }
    if row.quantity is not None:
        fields["quantity"] = row.quantity
    if row.average_cost is not None:
        fields["average_cost_pt"] = to_pt(row.average_cost)
    if row.last_price is not None:
        fields["price_pt"] = to_pt(row.last_price)
    if row.purchase_value is not None:
        fields["cost_pt"] = to_pt(row.purchase_value)
    elif row.profit_loss is not None:
        fields["cost_pt"] = fields["value_pt"] - to_pt(row.profit_loss)
    return fields


class _CoreBase:
    """Shared typing base for Core flow mixins."""

    store: Any
    parse: Any
    settings: Settings
    guess: Any
    _send_document: Any
    _send_text: Any
    _categorize: Any
    _categorize_lines: Any
    _fit_category: Any
    _tidy_categories: Any
    _estimate_price: Any
    _match_merchant_alias: Any
    _match_sms_candidate: Any
    _categorize_decision: Any
    _plan_category_command: Any
    _friends_provider: Any
    _on_friend_split: Any
    _on_friend_request_decision: Any
    _pending_restore: Any
    _learned: Any

    if TYPE_CHECKING:

        def __getattr__(self, name: str) -> Any: ...
