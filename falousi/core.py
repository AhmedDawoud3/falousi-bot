"""What happens to a message: policy applied to storage. Imports nothing from any port."""

import hashlib
import json
import logging
import os
import re
import secrets
import time
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from uuid import uuid4

from falousi import catrules, dates, messages, planner, policy, prices, proposals, taxonomy, usage
from falousi.audit import Audit
from falousi.money import fmt, to_pt
from falousi.store import PARTITIONS, time_key, transaction_row

log = logging.getLogger(__name__)

MAX_SPENDING_PT = 10_000_000
MAX_BUDGET_PT = 1_000_000_000
PENDING_MINUTES = 10
LAST_COUNT = 5
MODES = ("monthly", "income")
INCOME_LOOKBACK_DAYS = 30  # income this long before the pool started can still be split
PACE_DAYS = 30
LESSONS_MAX = 200
HABIT_ROWS = 150  # recent entries the habits are read from
HABITS_SECONDS = 600  # lessons and habits are cached this long per instance; a lesson write refreshes them at once
SPENDING_KINDS = {"free", "fixed", "goal"}
CATEGORIZABLE_KINDS = ("free", "fixed", "goal", "refund")
PERSON_KINDS = {"to_person", "from_person"}
SMS_KINDS = {"spend": "free", "income": "income", "own_transfer": "transfer"}
EXPORT_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
FIRST_ACCOUNTS = (
    ("cash", "فلوس", "cash", True),
    ("thndr", "ثاندر", "investment", False),
)


@dataclass(frozen=True)
class Settings:
    budget_default_pt: int = 800_000
    confirm_threshold_pt: int = 200_000
    max_voice_seconds: int = 60
    daily_voice_limit: int = 60

    @classmethod
    def from_env(cls):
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
    buttons: dict | None = None


@dataclass(frozen=True)
class Month:
    key: str
    free_rows: list
    budget_pt: int
    start: str = ""  # income mode: the pool's first day, and budget_pt is opening + free splits since then
    opening_pt: int = 0
    split_in_pt: int = 0
    split_count: int = 0

    def counts(self, day):
        """Whether an entry dated `day` counts against this free number."""
        return day >= self.start if self.start else dates.month_of(day) == self.key

    @property
    def used_pt(self):
        return sum(policy.free_delta(row) for row in self.free_rows)

    @property
    def remaining_pt(self):
        return self.budget_pt - self.used_pt


def _pending_what(entry):
    """The one-line description of a waiting entry, for reminders and expiry notices."""
    if entry["action"] == "screenshot":
        return messages.what(sum(value["value_pt"] for value in entry["values"]), messages.SCREENSHOT_NOTE)
    if entry["action"] == "trade":
        trade = entry["trade"]
        amount = to_pt(trade["quantity"] * trade["price_pt"] / 100)
        return messages.what(amount, f"{messages.SIDES[trade['side']]} {trade['quantity']:g} {trade['ticker']}")
    items = entry["items"]
    notes = "، ".join(item["note"] or item.get("person") or "" for item in items if item["note"] or item.get("person"))
    if any(item.get("amount_pt") is None for item in items):
        return notes or "؟"
    return messages.what(sum(item["amount_pt"] for item in items), notes)


def _involves_people(items):
    return any(item["kind"] in PERSON_KINDS or item.get("paid_by") or item.get("others") for item in items)


_FARE_STOPWORDS = frozenset(
    {
        "من", "الي", "الى", "ل", "في", "علي", "على", "عن",
        "رايح", "جاي", "ذهاب", "وعودة", "عودة", "مشوار",
        "to", "from", "and", "the", "for", "at",
    }
)


def _history_fare_pt(item, recent_rows):
    note = (item.get("note") or "").strip()
    note_norm = policy.normalize(note)
    mk = item.get("merchant_key") or (policy.merchant_key(item.get("merchant") or "") if item.get("merchant") else "")
    tokens = _fare_tokens(note)
    if not (note_norm or mk or tokens):
        return None
    best_rank = None
    best_pts = []
    for cand in recent_rows:
        if cand.get("deleted") or cand.get("kind") not in SPENDING_KINDS or cand.get("estimated"):
            continue
        amt = int(cand.get("amount_pt") or 0)
        if amt <= 0:
            continue
        c_mk = cand.get("merchant_key") or (policy.merchant_key(cand.get("merchant") or "") if cand.get("merchant") else "")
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


def _fare_tokens(text):
    norm = policy.normalize(text or "")
    tokens = set()
    for tok in norm.split():
        if len(tok) > 3 and tok.startswith(("ال", "لل")):
            tok = tok[2:]
        if len(tok) >= 2 and tok not in _FARE_STOPWORDS:
            tokens.add(tok)
    return tokens


def _question(entry):
    if entry["action"] == "merchant":
        choices = entry.get("merchant_choices") or []
        if len(choices) >= 2:
            return messages.ASK_MERCHANT.format(first=choices[0]["name"], second=choices[1]["name"])
    items = entry.get("items", [])
    if entry["action"] == "screenshot":
        lines = "\n".join(messages.item_line(value["value_pt"], value["ticker"] or messages.SCREENSHOT_TOTAL) for value in entry["values"])
        return messages.SCREENSHOT_ASK.format(lines=lines)
    if entry["action"] == "trade":
        return messages.ASK_TRADE.format(**_trade_fields(entry["trade"]))
    if entry.get("duplicate"):
        what = messages.what(items[0]["amount_pt"], items[0]["note"])
        return messages.SMS_DUPLICATE.format(what=what, **entry["duplicate"])
    if _involves_people(items):
        return messages.ASK_PEOPLE.format(lines="\n".join(messages.people_line(item) for item in items))
    if entry["action"] == "balance":
        template = messages.BALANCE_GAP if items[0]["kind"] == "free" else messages.BALANCE_SURPLUS
        question = template.format(
            expected=fmt(entry["expected_pt"]), stated=fmt(entry["stated_pt"]), gap=fmt(items[0]["amount_pt"])
        )
        guess = messages.BALANCE_GUESS.format(guess=entry["guess"]) if entry.get("guess") else ""
        return messages.join(question, guess)
    if len(items) > 1:
        lines = "\n".join(
            messages.item_line(item.get("amount_pt"), item["note"], estimated=bool(item.get("estimated")))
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


def _trade_fields(trade):
    return {
        "side": messages.SIDES[trade["side"]],
        "quantity": f"{trade['quantity']:g}",
        "ticker": trade["ticker"],
        "price": fmt(trade["price_pt"]),
    }


def _holding_fields(row):
    """What a read holding stores. The cost is the broker's stated figure, or code works it out from value and gain."""
    fields = {"ticker": row.ticker, "value_pt": to_pt(row.value), "asset_class": row.asset_class}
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


_new_income = ContextVar("new_income", default=None)  # the income keys one request saved, see Core.collecting_income
_new_spending = ContextVar("new_spending", default=None)  # the free-spending keys one request saved, for the entry check
_new_enrich = ContextVar("new_enrich", default=None)  # newly saved keys queued for background enrichment
_saved_rows = ContextVar("saved_rows", default=None)  # stored transaction rows created during one web call
_suggest_now = ContextVar("suggest_now", default=None)  # ambient clock for 1-arg suggest_category callers
_suggest_force_ai = ContextVar("suggest_force_ai", default=False)  # bypass rules & examples for explicit re-categorize requests


class Core:
    def __init__(
        self,
        store,
        parse,
        settings,
        guess=None,
        seed=True,
        send_document=None,
        send_text=None,
        categorize=None,
        categorize_lines=None,
        fit_category=None,
        tidy_categories=None,
        estimate_price=None,
        match_merchant_alias=None,
        match_sms_candidate=None,
        categorize_decision=None,
        plan_category_command=None,
    ):
        self.store = store
        self.parse = parse
        self.settings = settings
        self.guess = guess
        self._send_document = send_document
        self._send_text = send_text
        self._categorize = categorize
        self._categorize_lines = categorize_lines
        self._fit_category = fit_category
        self._tidy_categories = tidy_categories
        self._estimate_price = estimate_price
        self._match_merchant_alias = match_merchant_alias
        self._match_sms_candidate = match_sms_candidate
        self._categorize_decision = categorize_decision
        self._plan_category_command = plan_category_command
        self._pending_restore = None
        self._learned = None  # (monotonic time, lessons, habits), see examples()
        if seed:
            self._config()

    # Messages

    def handle_text(self, text, source, channel, message_id, now, on_ask=None):
        lead, pending = self._live_pending(now)
        if pending:
            word = policy.confirmation_word(text)
            if pending.get("action") == "merchant":
                if word == "no":
                    self.store.delete("state", "pending")
                    return messages.join(lead, messages.CANCELLED.format(what=_pending_what(pending)))
                chosen = self._pick_merchant_choice(text, pending)
                if chosen:
                    return messages.join(lead, self._resolve_merchant_choice(pending, chosen, now))
            elif word:
                if word == "yes" and pending.get("action") not in ("trade", "screenshot") and any(item.get("amount_pt") is None for item in pending.get("items", [])):
                    return messages.join(lead, _question(pending))
                self.store.delete("state", "pending")
                if word == "yes":
                    return messages.join(lead, self._commit(pending, now))
                return messages.join(lead, messages.CANCELLED.format(what=_pending_what(pending)))

        parsed = self.parse(text, **self._labels(text))
        said = (
            [item.amount for item in parsed.items if item.amount is not None]
            + [other.amount for item in parsed.items for other in item.others]
            + [line.amount for item in parsed.items for line in getattr(item, "lines", None) or () if line.amount is not None]
        )
        suspect = not policy.amounts_match_digits(text, [to_pt(amount) for amount in said])
        if pending:
            answer = self._answer_with_amount(pending, parsed, suspect, now)
            if answer:
                return messages.join(lead, answer)

        origin = {
            "raw_text": text,
            "source": source,
            "channel": channel,
            "message_id": str(message_id),
            "date": dates.local_date(now, parsed.date_offset_days),
            "time": parsed.time or dates.local_time(now.isoformat()),
        }
        return messages.join(lead, self._dispatch(parsed, suspect, origin, now, on_ask), self._reminder(pending))

    def handle_screenshot(self, result, channel, message_id, now):
        """Saves a read screenshot when every value is close to the last known one, and asks otherwise."""
        return self._around_pending(now, lambda: self._read_screenshot(result, channel, str(message_id), now))

    def _read_screenshot(self, result, channel, message_id, now):
        origin = {
            "raw_text": "",
            "source": "screenshot",
            "channel": channel,
            "message_id": message_id,
            "date": dates.local_date(now),
        }
        if result.doc_type == "receipt" and result.receipt_amount and result.receipt_amount > 0:
            return self._read_receipt(result, origin, now)
        if result.doc_type == "trade" and result.trade:
            trade = result.trade
            fields = {
                "side": trade.side,
                "ticker": trade.ticker,
                "quantity": trade.quantity,
                "price_pt": to_pt(trade.price),
                "fees_pt": to_pt(trade.fees or 0),
            }
            return self._ask(origin | {"action": "trade", "trade": fields}, now)
        values = [_holding_fields(row) for row in result.holdings]
        if result.balance is not None and result.balance >= 0:
            values.append({"ticker": "", "value_pt": to_pt(result.balance)})
        if not values or result.doc_type == "unknown":
            return messages.HELP
        known = planner.latest_values(self.store.rows("valuations"))
        inv_acc = self.default_investment_account()
        close = all(policy.within_a_fifth(value["value_pt"], known.get((inv_acc, value["ticker"]))) for value in values)
        from falousi import readers

        adds_up = all(readers.holding_adds_up(row) for row in result.holdings)
        entry = origin | {"action": "screenshot", "values": values}
        return self._commit(entry, now) if close and adds_up and result.confidence != "low" else self._ask(entry, now)

    def _receipt_account(self, result):
        accounts = [row for row in self.read_accounts() if not row.get("archived")]
        stated = policy.normalize(getattr(result, "receipt_account", None) or "")
        if stated:
            for row in accounts:
                if policy.normalize(row["name"]) == stated or policy.normalize(row["RowKey"]) == stated:
                    return row["RowKey"]
        payment = (getattr(result, "receipt_payment", None) or "").lower()
        if any(word in payment for word in ("نقد", "كاش", "cash")):
            cash = [row["RowKey"] for row in accounts if row.get("type") == "cash"]
            if len(cash) == 1:
                return cash[0]
        if any(word in payment for word in ("visa", "master", "meeza", "card", "فيزا", "ماستر", "بطاق", "كارت")):
            banks = [row["RowKey"] for row in accounts if row.get("type") == "bank"]
            if len(banks) == 1:
                return banks[0]
        return self.default_account()

    def _read_receipt(self, result, origin, now):
        """A clear receipt saves as the owner's own spending; who shared it can be said after (the chat's SplitReceipt).
        One that is unclear, or whose lines don't make its total, asks first. A receipt for a payment a bank SMS already
        logged goes onto that entry instead of making a second one."""
        total = to_pt(result.receipt_amount)
        note = (policy.receipt_note(result) or messages.SCREENSHOT_NOTE).strip()[:80]
        spoken_merchant = (getattr(result, "receipt_merchant", None) or "").strip()[:80]
        merchant = (spoken_merchant or note).strip()[:80]
        day = policy.receipt_date(result.receipt_date, date.fromisoformat(dates.local_date(now)))
        rt = dates.valid_time(getattr(result, "receipt_time", None)) or ""
        matched_merchant, cands = (
            self._match_merchant(merchant)
            if merchant and merchant != messages.SCREENSHOT_NOTE
            else (None, [])
        )
        canonical_merchant = matched_merchant["name"] if matched_merchant else merchant
        merchant_key = matched_merchant["RowKey"] if matched_merchant else (policy.merchant_key(merchant) if merchant and merchant != messages.SCREENSHOT_NOTE else "")
        merchant_detail = (
            (matched_merchant.get("store_type") or (matched_merchant.get("category") or "").split(policy.CATEGORY_SEP)[-1])
            if matched_merchant
            else (getattr(result, "receipt_store_type", None) or "")
        )
        receipt = json.dumps(policy.receipt_fields(result, canonical_merchant), ensure_ascii=False)
        logged = [row for row in self._same_amount(total, day) if row.get("source") == "sms" and not row.get("receipt")]
        resolved_cat = policy.resolve_explicit_merchant_rule(matched_merchant, total)[0] if matched_merchant else ""
        category = resolved_cat or result.receipt_category or ""
        cat_src = "rule" if matched_merchant and resolved_cat else ""
        if logged:
            row = logged[0]
            fields = {"receipt": receipt, "note": note}
            if merchant_key:
                fields["merchant"] = canonical_merchant
                fields["merchant_key"] = merchant_key
            if rt:
                fields["time"] = rt
            if category:
                fields["category"] = self.category(category)
                if cat_src:
                    fields["category_source"] = cat_src
            self.store.merge("transactions", row["RowKey"], fields)
            self.record_merchant(
                json.loads(receipt),
                row["date"],
                category=fields.get("category") or row.get("category") or "",
                spoken=merchant,
                category_source=fields.get("category_source") or row.get("category_source") or "",
            )
            self._remember_receipt(row["RowKey"], now)
            return messages.RECEIPT_ATTACHED.format(what=messages.what(total, note))
        item = policy.new_item(
            total,
            note,
            "free",
            category=category,
            category_source=cat_src,
            merchant=canonical_merchant if merchant and merchant != messages.SCREENSHOT_NOTE else "",
            merchant_key=merchant_key,
            merchant_detail=merchant_detail,
            merchant_spoken=merchant,
            merchant_matched=bool(matched_merchant),
        )
        entry = origin | {"action": "add", "items": [item], "account": self._receipt_account(result), "to_account": "", "date": day, "time": rt, "receipt": receipt}
        from falousi import readers

        confident = result.confidence == "high" and readers.receipt_adds_up(result)
        if cands:
            entry["action"] = "merchant"
            entry["merchant_prev_action"] = "add"
            entry["merchant_choices"] = self._choice_dicts(cands)
            entry["merchant_item"] = 0
            entry["merchant_spoken"] = merchant
            entry["needs_confirm"] = not confident
            return self._ask(entry, now)
        if confident:
            return messages.join(self._commit(entry, now), messages.RECEIPT_HINT)
        return self._ask(entry, now)

    def _remember_receipt(self, row_key, now):
        """The chat reads this for a few minutes, so "Omar's part was 400" right after a receipt means that receipt."""
        self.store.merge("state", "last-receipt", {"row": row_key, "at": now.isoformat()})

    def handle_sms(self, result, text, channel, message_id, now):
        """A bank or wallet SMS saves without asking, unless it may already be logged or was misread."""
        return self._around_pending(now, lambda: self._read_sms(result, text, channel, str(message_id), now))

    def sms_fields(self, result):
        """The entry fields a read SMS means, or a reply saying why there are none."""
        kind = "refund" if (result.kind == "money" and getattr(result, "refund", False)) else SMS_KINDS.get(result.direction)
        if result.kind != "money" or not result.amount or not kind:
            return messages.SMS_IGNORED
        accounts = [row for row in self.read_accounts() if not row.get("archived")]
        by_name = {row["name"]: row["RowKey"] for row in accounts}
        bank = next((row["RowKey"] for row in accounts if row["type"] == "bank"), None)
        account = by_name.get(result.account) or bank or self.default_account()
        to_account = by_name.get(result.to_account, "") if kind == "transfer" else ""
        if kind == "transfer" and (not to_account or to_account == account):
            return messages.SMS_TRANSFER_UNKNOWN
        return {
            "amount_pt": to_pt(result.amount),
            "note": (result.merchant or "").strip()[:80],
            "kind": kind,
            "category": (result.category or "") if kind == "free" else "",
            "account": account,
            "to_account": to_account,
        }

    def _read_sms(self, result, text, channel, message_id, now):
        fields = self.sms_fields(result)
        if isinstance(fields, str):
            return fields
        kind, amount, account, to_account = fields["kind"], fields["amount_pt"], fields["account"], fields["to_account"]
        sms_merchant = fields["note"] if kind in ("free", "refund") else ""
        matched_m, _cands = self._match_merchant(sms_merchant) if sms_merchant else (None, [])
        cat, m_kind, m_note = policy.resolve_merchant_defaults(matched_m, amount) if matched_m else ("", "", "")
        if matched_m and m_kind in ("free", "fixed") and kind == "free":
            kind = m_kind
        note_text = m_note[:80] if (matched_m and m_note) else fields["note"]
        item_cat = "" if kind == "refund" else (cat or fields["category"])
        item = policy.new_item(
            amount,
            note_text,
            kind,
            category=item_cat,
            category_source="rule" if matched_m and cat else "",
            merchant=matched_m["name"] if matched_m else sms_merchant,
            merchant_key=matched_m["RowKey"] if matched_m else (policy.merchant_key(sms_merchant) if sms_merchant else ""),
            merchant_detail=(
                (matched_m.get("store_type") or (matched_m.get("category") or "").split(policy.CATEGORY_SEP)[-1])
                if matched_m
                else ""
            ),
            merchant_spoken=sms_merchant,
            merchant_matched=bool(matched_m),
        )
        today = date.fromisoformat(dates.local_date(now))
        entry = {
            "action": "add" if kind in ("free", "refund") else kind,
            "items": [item],
            "account": account,
            "to_account": to_account,
            "raw_text": text,
            "source": "sms",
            "channel": channel,
            "message_id": message_id,
            "date": policy.sms_date(result.day, result.month, result.year, today),
        }
        same = self._same_amount(amount, entry["date"])
        if any(row.get("source") == "sms" and row["raw_text"] == text for row in same):
            return messages.SMS_SEEN
        if same:
            earlier = same[0]
            entry["duplicate"] = {"earlier": messages.what(amount, earlier["note"]), "date": earlier["date"]}
            return self._ask(entry, now)
        misread = not policy.amounts_match_digits(text, [amount]) or not policy.digit_amounts(text)
        if misread or result.confidence == "low" or (kind in ("free", "refund") and amount > MAX_SPENDING_PT):
            return self._ask(entry, now)
        return messages.join(messages.SMS_FROM, self._commit(entry, now))

    def _same_amount(self, amount_pt, day):
        """Live entries of this amount dated within a day of it, so one payment isn't counted twice."""
        stated = date.fromisoformat(day)
        low, high = (stated + timedelta(days=offset) for offset in (-1, 1))
        where = f"deleted eq false and amount_pt eq {amount_pt} and date ge '{low}' and date le '{high}'"
        return self.store.rows("transactions", where)

    def voice_refusal(self, seconds, now):
        """A reply refusing this voice note, or None after counting it."""
        if seconds > self.settings.max_voice_seconds:
            return messages.VOICE_TOO_LONG.format(n=self.settings.max_voice_seconds)
        row = f"usage-{dates.local_date(now)}"
        usage = self.store.get("state", row) or {}
        if usage.get("voice_count", 0) >= self.settings.daily_voice_limit:
            return messages.DAILY_LIMIT
        self.store.merge(
            "state",
            row,
            {"voice_count": usage.get("voice_count", 0) + 1, "voice_seconds": usage.get("voice_seconds", 0) + seconds},
        )
        return None

    # Commands

    def command(self, text, now):
        lead, pending = self._live_pending(now)
        name, _, argument = text.strip().partition(" ")
        reply = self._run_command(name.split("@")[0].lower(), argument.strip(), now)
        return replace(reply, text=messages.join(lead, reply.text, self._reminder(pending)))

    def _run_command(self, name, argument, now):
        match name:
            case "/month":
                return Reply(self._month_summary(now))
            case "/last":
                return Reply(self._last())
            case "/undo":
                return Reply(self._undo())
            case "/people":
                return Reply(self._people())
            case "/budget":
                return Reply(self._set_budget(argument, now))
            case "/export":
                return self._export(argument, now)
            case "/backup":
                if self._send_document:
                    result = self.send_backup(now, send_text=lambda _: None)
                    return Reply(text=result["reply"])
                sent = {}
                result = self.send_backup(
                    now,
                    send_document=lambda filename, data: sent.update(filename=filename, document=data),
                    send_text=lambda _: None,
                )
                if result["reply"]:
                    return Reply(text=result["reply"])
                return Reply(filename=sent["filename"], document=sent["document"])
            case _:
                return Reply(messages.HELP)

    def _month_summary(self, now):
        month = self._free(now)
        if month.start:
            return self._pool_summary(month, now)
        return messages.MONTH.format(
            used=fmt(month.used_pt),
            budget=fmt(month.budget_pt),
            remaining=fmt(month.remaining_pt),
            count=len(month.free_rows),
        )

    def _pool_summary(self, pool, now):
        days = self.runway(pool, now)["runway_days"]
        unsplit = sum(row["amount_pt"] for row in self.unsplit_income(now))
        return messages.join(
            messages.POOL.format(
                start=pool.start, used=fmt(pool.used_pt), budget=fmt(pool.budget_pt), remaining=fmt(pool.remaining_pt), count=len(pool.free_rows)
            ),
            messages.RUNWAY.format(days=days) if days is not None else "",
            messages.UNSPLIT.format(amount=fmt(unsplit)) if unsplit else "",
        )

    def _last(self):
        rows = self.store.newest_transactions(LAST_COUNT)
        if not rows:
            return messages.LAST_EMPTY
        lines = "\n".join(messages.last_line(row["date"], policy.display_amount(row), row["note"]) for row in rows)
        return messages.LAST.format(n=len(rows), lines=lines)

    def _undo(self):
        rows = self.store.newest_transactions(1)
        if not rows:
            return messages.NOTHING_TO_UNDO
        group = rows[0].get("group_id")
        together = self.store.rows("transactions", f"group_id eq '{group}'") if group else rows
        for row in together:
            self.store.merge("transactions", row["RowKey"], {"deleted": True})
        return messages.UNDONE.format(what=messages.what(policy.display_amount(rows[0]), rows[0]["note"]))

    def _people(self):
        balances = policy.person_balances(self.store.rows("transactions", "deleted eq false"))
        names = {row["RowKey"]: row["name"] for row in self.store.rows("people")}
        lines = [f"• {messages.balance_line(names.get(key, key), pt)}" for key, pt in sorted(balances.items()) if pt]
        return messages.PEOPLE_LIST.format(lines="\n".join(lines)) if lines else messages.PEOPLE_EMPTY

    def _set_budget(self, argument, now):
        amount = policy.parse_amount(argument)
        if not amount or amount > MAX_BUDGET_PT:
            return messages.BUDGET_INVALID
        self._config()
        self.store.merge("plans", dates.current_month(now), {"free_pt": amount})
        self.store.merge("state", "config", {"monthly_budget_pt": amount})
        return messages.BUDGET_SET.format(budget=fmt(amount))

    def _export(self, argument, now):
        period = argument or dates.current_month(now)
        if period == "all":
            rows = self.store.rows("transactions", "deleted eq false")
        elif EXPORT_MONTH.fullmatch(period):
            rows = self._month_rows(period)
        else:
            return Reply(messages.EXPORT_INVALID)
        if not rows:
            return Reply(messages.EXPORT_EMPTY)
        from falousi import export

        return Reply(filename=f"falousi-{period}.csv", document=export.transactions_csv(rows))

    # Used by the web port

    def month(self, now):
        return self._month(now)

    def free(self, now, live_rows=None):
        return self._free(now, create=False, live_rows=live_rows)

    # Income mode (SPEC section 8): the free number is a pool that grows only by applied income splits.

    def mode(self):
        return self._config(create=False).get("budget_mode", "monthly")

    def set_mode(self, mode, now):
        """Switching to income starts a fresh pool today."""
        if mode not in MODES:
            raise ValueError("mode")
        if mode == self.mode():
            return
        self._config()
        fields = {"budget_mode": mode}
        if mode == "income":
            fields |= {"pool_start": dates.local_date(now), "pool_opening_pt": 0, "pool_base_pt": 0, "pool_alert80": False, "pool_alert100": False}
        self.store.merge("state", "config", fields)

    def set_pool_opening(self, amount_pt, now):
        """Store a one-off starting balance on the income pool (SPEC section 8)."""
        if not isinstance(amount_pt, int) or amount_pt < 0:
            raise ValueError("amount")
        self._config()
        self.store.merge("state", "config", {"pool_opening_pt": amount_pt})
        pool = self._free(now)
        if pool.start:
            self.store.merge("state", "config", {"pool_base_pt": pool.remaining_pt, "pool_alert80": False, "pool_alert100": False})
        return pool

    @contextmanager
    def collecting_income(self):
        """Income saved in income mode inside this block, to be split by the agent off the request. Each request has
        its own list; income saved outside any block (the agent's own runs) is not collected."""
        keys = []
        token = _new_income.set(keys)
        try:
            yield keys
        finally:
            _new_income.reset(token)

    @contextmanager
    def collecting_spending(self):
        """Free spending the owner saved inside this block, to be checked off the request (Agent.check_entries)."""
        keys = []
        token = _new_spending.set(keys)
        try:
            yield keys
        finally:
            _new_spending.reset(token)

    @contextmanager
    def collecting_enrich(self):
        """Transaction keys saved without owner enrichment inside this block, queued for background enrichment."""
        keys = []
        token = _new_enrich.set(keys)
        try:
            yield keys
        finally:
            _new_enrich.reset(token)

    @contextmanager
    def collecting_saved(self):
        """Transaction rows written via _save_items inside this block."""
        rows = []
        token = _saved_rows.set(rows)
        try:
            yield rows
        finally:
            _saved_rows.reset(token)

    def _set_deleted(self, row_key, deleted):
        row = self.store.get("transactions", row_key)
        if not row or bool(row.get("deleted")) == deleted:
            return 0
        group = row.get("group_id")
        together = self.store.rows("transactions", f"group_id eq '{group}'") if group else [row]
        targets = [each for each in together if bool(each.get("deleted")) != deleted]
        for each in targets:
            self.store.merge("transactions", each["RowKey"], {"deleted": deleted})
        return len(targets)

    def delete_entry(self, row_key):
        """Soft-delete an entry and the rows logged with it (a shared expense). Returns how many went, 0 if none."""
        return self._set_deleted(row_key, True)

    def restore_entry(self, row_key):
        """Restore a soft-deleted entry and every row in its group_id. Returns how many came back, 0 if none."""
        return self._set_deleted(row_key, False)

    def splits(self, live_rows=None):
        """Applied splits that still count: their income is live, still income, and has the amount it was split at.
        A deleted or re-amounted income voids its split, by any path (web, /undo, an import's undo, the agent)."""
        rows = self.store.rows("allocations")
        if not rows:
            return []
        if live_rows is None:
            oldest = max(row["RowKey"] for row in rows)  # newer entries have smaller keys
            live = self.store.rows("transactions", f"RowKey le '{oldest}' and kind eq 'income' and deleted eq false")
        else:
            live = [row for row in live_rows if row["kind"] == "income"]
        amounts = {row["RowKey"]: row["amount_pt"] for row in live}
        return [row for row in rows if amounts.get(row["RowKey"]) == row["income_pt"]]

    def split_of(self, income_key):
        """The split of one income while it still counts, else None."""
        row = self.store.get("allocations", income_key)
        income = self.store.get("transactions", income_key) if row else None
        valid = income and not income.get("deleted") and income["kind"] == "income" and income["amount_pt"] == row["income_pt"]
        return row if valid else None

    def unsplit_income(self, now, live_rows=None):
        """Income dated from shortly before the pool started that has no applied split yet, newest first."""
        config = self._config(create=False)
        if config.get("budget_mode") != "income":
            return []
        since = (date.fromisoformat(config["pool_start"]) - timedelta(days=INCOME_LOOKBACK_DAYS)).isoformat()
        split = {row["RowKey"] for row in self.splits(live_rows=live_rows)}
        rows = live_rows if live_rows is not None else self.store.transactions_since(dates.day_start_ms(since))
        # Imported history before the pool is the past: it was spent long ago, so it is never offered for a split.
        start = config["pool_start"]
        return [
            row for row in rows
            if row["kind"] == "income" and row["amount_pt"] > 0 and row["date"] >= since and row["RowKey"] not in split
            and not (row.get("import_id") and row["date"] < start)
        ]

    def split_prefill(self, income_pt, now):
        """The last applied split's proportions for this amount, or this month's plan when nothing was split yet."""
        goal_ids = {row["RowKey"] for row in self.store.rows("goals", "status eq 'active'")}
        last = max(self.splits(), key=lambda row: row["created_utc"], default=None)
        if last:
            split = {name: last[f"{name}_pt"] for name in planner.SPLIT_BUCKETS} | {"goals": json.loads(last["goals"])}
            return planner.scaled_split(split, last["income_pt"], income_pt, goal_ids)
        plan = self.store.get("plans", dates.current_month(now)) or {}
        split = {name: plan.get(f"{name}_pt", 0) for name in planner.SPLIT_BUCKETS} | {"goals": planner.allocations(plan)}
        return planner.scaled_split(split, plan.get("income_pt", 0), income_pt, goal_ids)

    def save_allocation(self, income_key, split, source, now):
        """Applies a split of one income. Code checks it, records what is left as unassigned, and starts a new alert round."""
        income = self.store.get("transactions", income_key)
        if not income or income.get("deleted") or income["kind"] != "income" or income["amount_pt"] <= 0:
            raise ValueError("income")
        if self.split_of(income_key):
            raise ValueError("already split")
        void = self.store.get("allocations", income_key)
        goal_ids = {row["RowKey"] for row in self.store.rows("goals", "status eq 'active'")}
        left = planner.check_split(split, income["amount_pt"], goal_ids)
        row = {
            "income_id": income_key,
            "income_pt": income["amount_pt"],
            "income_date": income["date"],
            "date": dates.local_date(now),
            "goals": json.dumps(split.get("goals") or {}),
            "unassigned_pt": left,
            "source": source,
            "created_utc": now.isoformat(),
        } | {f"{name}_pt": split.get(name, 0) for name in planner.SPLIT_BUCKETS}
        if void:
            # The income changed after its last split: that split stopped counting. It is kept here as the record.
            kept = ("income_pt", "created_utc", "source", "goals", *(f"{name}_pt" for name in planner.SPLIT_BUCKETS))
            row["voided"] = json.dumps({name: void.get(name) for name in kept})
        self.store.put("allocations", income_key, row)
        pool = self._free(now)
        if pool.start:
            self.store.merge("state", "config", {"pool_base_pt": pool.remaining_pt, "pool_alert80": False, "pool_alert100": False})
        return row | {"RowKey": income_key}

    def runway(self, pool, now, live_rows=None):
        """Days the pool lasts at the average daily free spending of the last PACE_DAYS days."""
        today = date.fromisoformat(dates.local_date(now))
        since = (today - timedelta(days=PACE_DAYS - 1)).isoformat()
        rows = live_rows if live_rows is not None else self.store.transactions_since(dates.day_start_ms(since))
        spent = sum(policy.free_delta(row) for row in rows if row["kind"] in ("free", "refund") and row["date"] >= since)
        view = planner.runway(pool.remaining_pt, spent, PACE_DAYS)
        days = view["runway_days"]
        return view | {"until": (today + timedelta(days=days)).isoformat() if days is not None else None}

    def month_rows(self, key):
        return self._month_rows(key)

    def budget(self, key):
        return self._budget(key, create=False)

    def default_account(self):
        return next(row["RowKey"] for row in self.read_accounts() if row.get("is_default"))

    def failure_text(self):
        return messages.FAILURE

    def pending_question(self, now):
        entry = self._pending()
        if not entry or datetime.fromisoformat(entry["expires_at"]) <= now:
            return ""
        return _question(entry)

    def pending_choices(self, now):
        """Return candidate choices when the active pending prompt is an ambiguous merchant."""
        entry = self._pending()
        if not entry or datetime.fromisoformat(entry["expires_at"]) <= now or entry.get("action") != "merchant":
            return []
        return [c["name"] for c in (entry.get("merchant_choices") or []) if c.get("name")]

    def pending_question_meta(self, now, reply="", text=""):
        """Return structured metadata for an active pending prompt or NO_AMOUNT reply."""
        entry = self._pending()
        if entry and datetime.fromisoformat(entry["expires_at"]) > now:
            if entry.get("action") == "merchant":
                return {
                    "type": "merchant",
                    "choices": [c["name"] for c in (entry.get("merchant_choices") or []) if c.get("name")],
                    "has_pending": True,
                }
            items = entry.get("items") or []
            if entry.get("action") not in ("trade", "screenshot") and any(item.get("amount_pt") is None for item in items):
                return {
                    "type": "amount",
                    "choices": [],
                    "has_pending": True,
                    "note": items[0].get("note", "") if items else "",
                }
            return {"type": "confirm", "choices": [], "has_pending": True}
        if reply and messages.NO_AMOUNT in reply:
            return {"type": "amount", "choices": [], "has_pending": False, "seed": text}
        return None

    def note_pending_message(self, message_id):
        """Record a Telegram message id that displayed the current confirmation prompt."""
        pending = self._pending() if message_id else None
        if not pending:
            return
        ids = pending.setdefault("ask_message_ids", [])
        if message_id not in ids:
            ids.append(message_id)
            pending["ask_message_ids"] = ids[-20:]
            self.store.put("state", "pending", {"data": json.dumps(pending, ensure_ascii=False)})

    def confirm_pending_reaction(self, message_id, now):
        """Confirm a waiting entry when the owner adds an emoji reaction to its prompt message."""
        pending = self._pending()
        if not pending or message_id not in pending.get("ask_message_ids", []):
            return ""
        if not self.store.claim("react", message_id):
            return ""
        lead, live = self._live_pending(now)
        if not live:
            return lead
        if live.get("action") == "merchant" or (
            live.get("action") not in ("trade", "screenshot")
            and any(item.get("amount_pt") is None for item in live.get("items", []))
        ):
            return messages.join(lead, _question(live))
        self.store.delete("state", "pending")
        return messages.join(lead, self._commit(live, now))

    def save_form_entry(self, item, account, to_account, date, message_id, now, time=""):
        """Form entries are typed, so they save without confirmation."""
        entry = {
            "action": item["kind"] if item["kind"] in ("income", "transfer") else "add",
            "items": [item],
            "account": account,
            "to_account": to_account,
            "raw_text": item["note"],
            "source": "form",
            "channel": "web",
            "message_id": message_id or uuid4().hex[:8],
            "date": date,
            "time": time,
        }
        rows, _ = self._save_items(entry, now)
        month = self._free(now)
        return {
            "saved": len(rows),
            "remaining_pt": month.remaining_pt,
            "budget_pt": month.budget_pt,
            "alerts": self._alerts(month, [row["category"] for row in rows if row["kind"] == "free"], now),
        }

    def settle_person(self, key, balance, now):
        """They owed me and I forgive it: my spending now. I held theirs and may keep it: no cost, no repayment."""
        name = (self.store.get("people", key) or {}).get("name", key)
        kind, mine = ("free", balance) if balance > 0 else ("income", 0)
        short_id = uuid4().hex[:8]
        row = transaction_row(
            now,
            short_id,
            date=dates.local_date(now),
            amount_pt=0,
            my_share_pt=mine,
            shares=json.dumps([{"person": key, "pt": -balance}], ensure_ascii=False),
            kind=kind,
            note=name,
            source="form",
            channel="web",
            account=self.default_account(),
            message_id=short_id,
        )
        self.store.add_transactions([row])

    # Imports (history from other apps). No alerts and no split proposals: this is the past, not new money.

    def mark_duplicates(self, rows):
        """Flags rows that may already be logged: a live entry of the same amount within a day, or the same SMS text."""
        if not rows:
            return rows
        first = min(date.fromisoformat(row["date"]) for row in rows) - timedelta(days=1)
        last = max(date.fromisoformat(row["date"]) for row in rows) + timedelta(days=1)
        # Only the days around these rows, plus saved SMS for the same-text check (an SMS may have been saved on another day).
        near = f"date ge '{first.isoformat()}' and date le '{last.isoformat()}'"
        live = self.store.rows("transactions", f"deleted eq false and (({near}) or source eq 'sms')")
        days = {}
        for row in live:
            days.setdefault(row["amount_pt"], []).append(date.fromisoformat(row["date"]))
        texts = {row["raw_text"] for row in live if row.get("source") == "sms" and row.get("raw_text")}
        for row in rows:
            day = date.fromisoformat(row["date"])
            near = any(abs((day - other).days) <= 1 for other in days.get(row["amount_pt"], []))
            row["duplicate"] = near or bool(row["raw_text"] and row["raw_text"] in texts)
        return rows

    def save_import(self, rows, source, now, import_id=None):
        """Saves checked rows as one batch with its own import id. Rows come validated from the port.
        Table Storage commits 100 rows at a time, so an import can stop halfway. A retry with the same import id writes
        the same keys again, so it completes the import instead of adding a second copy."""
        import_id = import_id or uuid4().hex[:12]
        earlier = self.store.rows("transactions", f"import_id eq '{import_id}'")
        if earlier:
            now = datetime.fromisoformat(earlier[0]["created_utc"])  # the first attempt's time, so the keys repeat
        categories = {}
        saved = []
        for index, row in enumerate(rows):
            short_id = hashlib.sha256(f"{import_id}-{index}".encode()).hexdigest()[:8]
            label = row["category"]
            if label not in categories:
                categories[label] = self.category(label)
            saved.append(transaction_row(
                now,
                short_id,
                index,
                date=row["date"],
                amount_pt=row["amount_pt"],
                my_share_pt=row["amount_pt"],
                kind=row["kind"],
                category=categories[label],
                note=row["note"],
                raw_text=row["raw_text"],
                source=source,
                channel="web",
                account=row["account"],
                to_account=row["to_account"],
                message_id=import_id,
                import_id=import_id,
            ))
        self.store.add_transactions(saved, overwrite=True)
        return {"import_id": import_id, "saved": len(saved)}

    def imports(self):
        """Every import batch, newest first, with its counts and code-summed totals per kind of what is still live."""
        batches = {}
        for row in self.store.rows("transactions", "import_id gt ''"):
            batch = batches.setdefault(row["import_id"], {
                "id": row["import_id"], "source": row["source"], "created_utc": row["created_utc"], "count": 0, "live": 0, "totals": {},
            })
            batch["count"] += 1
            if not row["deleted"]:
                batch["live"] += 1
                batch["totals"][row["kind"]] = batch["totals"].get(row["kind"], 0) + row["amount_pt"]
        return sorted(batches.values(), key=lambda batch: batch["created_utc"], reverse=True)

    def undo_import(self, import_id):
        rows = self.store.rows("transactions", f"import_id eq '{import_id}' and deleted eq false")
        self.store.mark_deleted([row["RowKey"] for row in rows])
        return len(rows)

    def save_trade(self, trade, date, source, source_ref, now, account=None):
        short_id = uuid4().hex[:8]
        chosen = account or trade.get("account") or self.default_investment_account()
        self.store.merge(
            "trades",
            time_key(dates.epoch_ms(now), short_id),
            {
                "account": chosen,
                "ticker": trade["ticker"],
                "side": trade["side"],
                "quantity": float(trade["quantity"]),
                "price_pt": trade["price_pt"],
                "fees_pt": trade.get("fees_pt", 0),
                "trade_date": date,
                "source": source,
                "source_ref": source_ref,
                "deleted": False,
            },
        )

    def save_valuation(self, account, ticker, value_pt, as_of, source, now, **extras):
        self._config()
        short_id = uuid4().hex[:8]
        fields = {"account": account, "ticker": ticker, "value_pt": value_pt, "as_of": as_of, "source": source} | extras
        self.store.merge("valuations", time_key(dates.epoch_ms(now), short_id), fields)

    # Pending confirmation

    def _live_pending(self, now):
        """The waiting entry, or a notice that it expired."""
        entry = self._pending()
        if entry and datetime.fromisoformat(entry["expires_at"]) <= now:
            self.store.delete("state", "pending")
            return messages.EXPIRED.format(what=_pending_what(entry)), None
        return "", entry

    def _around_pending(self, now, reply):
        """A reply with any expired question's note before it and a reminder of a still-open one after it."""
        lead, pending = self._live_pending(now)
        return messages.join(lead, reply(), self._reminder(pending))

    def _pending(self):
        row = self.store.get("state", "pending")
        return json.loads(row["data"]) if row else None

    def _ask(self, entry, now):
        """One entry waits at a time, so a new question replaces the old one, and says so."""
        self._config()
        replaced = self._pending()
        entry["expires_at"] = (now + timedelta(minutes=PENDING_MINUTES)).isoformat()
        self.store.put("state", "pending", {"data": json.dumps(entry, ensure_ascii=False)})
        notice = messages.CANCELLED.format(what=_pending_what(replaced)) if replaced else ""
        return messages.join(notice, _question(entry))

    def _reminder(self, pending):
        current = self._pending() if pending else None
        if current and current["message_id"] == pending["message_id"]:
            return messages.REMINDER.format(what=_pending_what(pending))
        return ""

    def _answer_with_amount(self, pending, parsed, suspect, now):
        """A bare amount or a spoken correction answers the question. It never edits a saved entry."""
        said = parsed.items[0] if len(parsed.items) == 1 else None
        if not said or said.amount is None or not (parsed.intent == "correct_last" or (parsed.intent == "add" and not said.note)):
            return None
        items = pending.get("items", [])
        amount = to_pt(said.amount)
        replaceable = pending["action"] not in ("balance", "screenshot") and len(items) == 1 and not _involves_people(items)
        if suspect or not replaceable or (items[0]["kind"] in SPENDING_KINDS and amount > MAX_SPENDING_PT):
            return _question(pending)
        items[0]["amount_pt"] = amount
        items[0]["estimated"] = False
        items[0]["note"] = said.note or items[0]["note"]
        if pending.get("receipt"):
            try:
                rec = json.loads(pending["receipt"])
            except (TypeError, ValueError):
                rec = None
            if isinstance(rec, dict) and rec.get("v") == 2:
                rec["stated_total_pt"] = amount
                lines = rec.get("lines") or []
                if len(lines) == 1 and lines[0].get("pt") is None:
                    qty = lines[0].get("qty") or 1
                    lines[0]["pt"] = amount
                    lines[0]["unit_pt"] = int((Decimal(amount) / Decimal(str(qty))).quantize(Decimal(1), rounding=ROUND_HALF_UP))
                    lines[0]["price_source"] = "owner"
                    rec["total_pt"] = amount
                    rec["mismatch"] = False
                    items[0]["mismatch"] = False
                elif lines:
                    reconciled, total_pt, mismatch = policy.reconcile_spoken_lines(lines, amount)
                    rec["lines"] = reconciled
                    rec["total_pt"] = amount if total_pt is None else total_pt
                    rec["mismatch"] = mismatch
                    items[0]["mismatch"] = mismatch
                else:
                    rec["total_pt"] = amount
                    rec["mismatch"] = False
                pending["receipt"] = json.dumps(rec, ensure_ascii=False)
        self.store.delete("state", "pending")
        return self._commit(pending, now)

    def _commit(self, entry, now):
        self._config()
        if entry["action"] == "trade":
            return self._save_trade(entry, now)
        if entry["action"] == "screenshot":
            inv_acc = self.default_investment_account()
            for value in entry["values"]:
                extras = {name: amount for name, amount in value.items() if name not in ("ticker", "value_pt")}
                self.save_valuation(inv_acc, value["ticker"], value["value_pt"], entry["date"], "screenshot", now, **extras)
            return messages.SCREENSHOT_SAVED
        rows, balances = self._save_items(entry, now)
        if balances is not None:
            return self._saved_people_reply(entry, rows, balances, now)
        return self._saved_reply(rows, entry["action"], now, items=entry["items"])

    # Intents

    def _dispatch(self, parsed, suspect, origin, now, on_ask=None):
        match parsed.intent:
            case "add" | "income" | "transfer" | "person":
                return self._log(parsed, suspect, origin, now)
            case "balance_check":
                return self._balance_check(parsed, origin, now)
            case "trade":
                return self._ask_trade(parsed, origin, now)
            case "correct_last":
                return self._correct_last(parsed, suspect, now)
            case "undo":
                return self._undo()
            case "remaining":
                return self._month_summary(now)
            case "ask" | "request" if on_ask:
                return on_ask(origin["raw_text"])
            case _:
                return messages.HELP

    def _lookup_item_price(self, item, recent_rows, est_cache):
        """Three-tier price lookup for standalone amount-less entries: past transactions -> prices table -> AI estimate."""
        pt = _history_fare_pt(item, recent_rows)
        if pt and pt > 0:
            return pt, "tx_history"
        note = (item.get("note") or "").strip()
        mk = item.get("merchant_key") or (policy.merchant_key(item.get("merchant") or "") if item.get("merchant") else "")
        ik = policy.table_key(policy.normalize(note))
        if ik or note:
            table_pt, _ = prices.lookup(self.store, ik or note, merchant_key=mk, display_name=note, estimate=None)
            if table_pt and table_pt > 0:
                return int(table_pt), "price_history"
        tokens = _fare_tokens(note)
        cache_key = (frozenset(tokens) if tokens else policy.normalize(note), mk)
        if cache_key in est_cache:
            cached = est_cache[cache_key]
            return (int(cached), "estimate") if cached and cached > 0 else (None, "none")
        if self._estimate_price and (note or item.get("merchant")):
            merchant = (item.get("merchant") or "").strip()
            query = f"{note} ({merchant})" if (note and merchant and merchant not in note) else (note or merchant)
            est_pt = self._estimate_price(query)
            est_cache[cache_key] = est_pt
            if est_pt and est_pt > 0:
                return int(est_pt), "estimate"
        return None, "none"

    def _prepare_log_items(self, parsed, items, origin):
        need_history = any(item["kind"] in SPENDING_KINDS and item["amount_pt"] is None and not item.get("lines") for item in items)
        recent_rows = self.store.newest_transactions(500) if need_history else []
        est_cache = {}
        had_omitted = False
        pending_choice = None
        for idx, (parsed_item, item) in enumerate(zip(parsed.items, items, strict=True)):
            if item["kind"] not in SPENDING_KINDS | {"refund"}:
                continue
            explicit = (getattr(parsed_item, "merchant", None) or "").strip()[:80]
            spoken = explicit or item["note"]
            cands = []
            if spoken:
                match, cands = self._match_merchant(spoken)
                if cands and pending_choice is None:
                    pending_choice = (idx, spoken, cands)
                elif match:
                    self._apply_merchant_to_item(item, match, spoken, explicit_merchant=bool(explicit))
                elif explicit:
                    item["merchant"] = explicit
                    item["merchant_key"] = policy.merchant_key(explicit)
                    item["merchant_matched"] = False
            if item["kind"] in SPENDING_KINDS and item["amount_pt"] is None and not item.get("lines"):
                had_omitted = True
                pt, src = self._lookup_item_price(item, recent_rows, est_cache)
                if pt:
                    item["amount_pt"] = pt
                    item["estimated"] = True
                    item["price_source"] = src
            if not cands and item["kind"] in SPENDING_KINDS and (item.get("lines") or explicit):
                if item.get("lines") and item["amount_pt"] is None:
                    had_omitted = True
                rec = self._assemble_spoken_receipt(
                    item,
                    origin,
                    item.get("merchant") or "",
                    item.get("merchant_key") or "",
                    item.get("merchant_detail") or "",
                )
                item["receipt"] = json.dumps(rec, ensure_ascii=False)
        return pending_choice, had_omitted

    def _log(self, parsed, suspect, origin, now):
        if not parsed.items:
            return messages.NO_AMOUNT
        items = self._items(parsed)
        if items is None:
            return messages.SPLIT_CONFUSED
        if any(item["kind"] in SPENDING_KINDS | {"refund"} and item["amount_pt"] is not None and item["amount_pt"] > MAX_SPENDING_PT for item in items):
            return messages.HELP
        accounts = {account["name"]: account for account in self.read_accounts()}
        account = self._account_key(accounts, parsed.account)
        to_account = ""
        if parsed.intent == "transfer":
            to_account = accounts[parsed.to_account]["RowKey"] if parsed.to_account in accounts else ""
            if not to_account or to_account == account:
                return messages.HELP
        if (
            len(parsed.items) == 1
            and items[0]["kind"] in SPENDING_KINDS
            and (items[0].get("merchant") or items[0].get("lines"))
            and (items[0]["amount_pt"] is not None or items[0].get("lines"))
        ):
            return self._spoken_receipt(items[0], parsed, suspect, account, to_account, origin, now)
        entry = origin | {"action": parsed.intent, "items": items, "account": account, "to_account": to_account}
        pending_choice, had_omitted = self._prepare_log_items(parsed, items, origin)
        if any(item["kind"] in SPENDING_KINDS | {"refund"} and item["amount_pt"] is not None and item["amount_pt"] > MAX_SPENDING_PT for item in items):
            return messages.HELP
        threshold = self.settings.confirm_threshold_pt
        big = any(item["amount_pt"] is not None and item["amount_pt"] >= threshold for item in items)
        needs_confirm = (
            had_omitted
            or any(item["kind"] in SPENDING_KINDS | {"refund"} and item["amount_pt"] is None for item in items)
            or parsed.confidence == "low"
            or suspect
            or big
            or _involves_people(items)
        )
        if pending_choice:
            idx, spoken, cands = pending_choice
            entry["action"] = "merchant"
            entry["merchant_prev_action"] = parsed.intent
            entry["merchant_choices"] = self._choice_dicts(cands)
            entry["merchant_item"] = idx
            entry["merchant_spoken"] = spoken
            entry["needs_confirm"] = needs_confirm
            return self._ask(entry, now)
        if needs_confirm:
            return self._ask(entry, now)
        return self._commit(entry, now)

    def _assemble_spoken_receipt(self, item, origin, canonical_merchant, merchant_key, detail):
        """Build a v2 receipt dict from spoken lines, looking up and reconciling unit prices in code."""
        stated_total_pt = item["amount_pt"]
        spoken_lines = item.get("lines") or []
        built_lines = []
        for index, sl in enumerate(spoken_lines, 1):
            name = (sl.get("name") or "").strip()[:80]
            qty_raw = sl.get("qty")
            unit = prices.infer_unit(qty_raw, sl.get("unit") or "")
            qty = 1 if qty_raw is None else (int(qty_raw) if float(qty_raw).is_integer() else float(qty_raw))
            ik = policy.table_key(policy.normalize(name))
            raw_amount = sl.get("amount")
            if raw_amount is not None:
                pt = to_pt(raw_amount)
                unit_pt = int((Decimal(pt) / Decimal(str(qty or 1))).quantize(Decimal(1), rounding=ROUND_HALF_UP))
                price_source = "owner"
            else:
                unit_pt, price_source = prices.lookup(
                    self.store,
                    ik or name,
                    merchant_key=merchant_key,
                    display_name=name,
                    estimate=self._estimate_price,
                    unit=unit,
                )
                pt = (
                    int((Decimal(unit_pt) * Decimal(str(qty or 1))).quantize(Decimal(1), rounding=ROUND_HALF_UP))
                    if unit_pt is not None
                    else None
                )
            built_lines.append(
                {
                    "id": f"l{index}",
                    "name": name,
                    "original": name,
                    "item_key": ik,
                    "qty": qty,
                    "unit": unit,
                    "unit_pt": unit_pt,
                    "pt": pt,
                    "category": "",
                    "category_source": "",
                    "price_source": price_source,
                }
            )
        mismatch = False
        final_total_pt = stated_total_pt
        estimated = bool(item.get("estimated"))
        if built_lines:
            built_lines, final_total_pt, mismatch = policy.reconcile_spoken_lines(built_lines, stated_total_pt)
            if stated_total_pt is None and final_total_pt is not None:
                estimated = any(line.get("price_source") not in ("owner", "printed") for line in built_lines)
        item["amount_pt"] = final_total_pt
        item["estimated"] = estimated
        item["mismatch"] = mismatch
        raw_merchant = (item.get("merchant") or "").strip()[:80]
        if not built_lines:
            prefix = (detail or "مشتريات").strip()
            note_mk = policy.merchant_key(item["note"])
            if not item["note"] or note_mk in (policy.merchant_key(canonical_merchant), policy.merchant_key(raw_merchant)):
                item["note"] = f"{prefix} - {canonical_merchant}"[:80] if canonical_merchant else item["note"]
        elif not item["note"]:
            item["note"] = "، ".join(line["name"] for line in built_lines if line.get("name"))[:80]
        return {
            "v": 2,
            "merchant": canonical_merchant,
            "store_type": detail,
            "time": origin.get("time") or "",
            "payment": "",
            "source": origin.get("source") or "text",
            "lines": built_lines,
            "vat_pt": 0,
            "service_pt": 0,
            "delivery_pt": 0,
            "discount_pt": 0,
            "stated_total_pt": stated_total_pt,
            "total_pt": final_total_pt,
            "mismatch": mismatch,
        }

    def _spoken_receipt(self, item, parsed, suspect, account, to_account, origin, now):
        raw_merchant = (item.get("merchant") or "").strip()[:80]
        match, cands = self._match_merchant(raw_merchant) if raw_merchant else (None, [])
        if match:
            self._apply_merchant_to_item(item, match, raw_merchant, explicit_merchant=True)
        elif raw_merchant:
            item["merchant"] = raw_merchant
            item["merchant_key"] = policy.merchant_key(raw_merchant)
            item["merchant_spoken"] = raw_merchant
            item["merchant_matched"] = False
        canonical_merchant = item.get("merchant") or ""
        merchant_key = item.get("merchant_key") or ""
        detail = item.get("merchant_detail") or ""
        receipt = self._assemble_spoken_receipt(item, origin, canonical_merchant, merchant_key, detail)
        amount_pt = item["amount_pt"]
        if amount_pt is not None and amount_pt > MAX_SPENDING_PT:
            return messages.HELP
        threshold = self.settings.confirm_threshold_pt
        big = amount_pt is not None and amount_pt >= threshold
        needs_confirm = (
            amount_pt is None
            or parsed.confidence == "low"
            or suspect
            or big
            or _involves_people([item])
        )
        entry = origin | {
            "action": parsed.intent,
            "items": [item],
            "account": account,
            "to_account": to_account,
            "receipt": json.dumps(receipt, ensure_ascii=False),
        }
        if cands:
            entry["action"] = "merchant"
            entry["merchant_prev_action"] = parsed.intent
            entry["merchant_choices"] = self._choice_dicts(cands)
            entry["merchant_item"] = 0
            entry["merchant_spoken"] = raw_merchant
            entry["needs_confirm"] = needs_confirm
            return self._ask(entry, now)
        if needs_confirm:
            return self._ask(entry, now)
        return self._commit(entry, now)

    @staticmethod
    def _choice_dicts(cands):
        return [
            {
                "RowKey": c["RowKey"],
                "name": c["name"],
                "aliases": c.get("aliases", "[]"),
                "store_type": c.get("store_type", ""),
                "category": c.get("category", ""),
            }
            for c in cands
        ]

    def _match_merchant(self, spoken):
        if not spoken or "merchants" not in PARTITIONS:
            return None, []
        merchants = self.store.rows("merchants")
        row, ambiguous = policy.match_merchant(spoken, merchants)
        if ambiguous:
            cands = [cand for _, cand in policy.merchant_candidates(spoken, merchants)[:2]]
            return None, cands
        if row is None and merchants and self._match_merchant_alias:
            compact = [
                {"key": m["RowKey"], "name": m.get("name", ""), "store_type": m.get("store_type", "")}
                for m in merchants[:40]
            ]
            guess = self._match_merchant_alias(spoken, compact)
            if isinstance(guess, dict) and guess.get("confidence") == "high" and guess.get("merchant_key"):
                hit = next((m for m in merchants if m["RowKey"] == guess["merchant_key"]), None)
                if hit:
                    aliases = policy.merchant_aliases(hit)
                    vk = policy.merchant_key(spoken)
                    if vk and vk not in aliases:
                        aliases.append(vk)
                        self.store.merge("merchants", hit["RowKey"], {"aliases": json.dumps(aliases, ensure_ascii=False)})
                    return hit, []
        return row, []

    @staticmethod
    def _apply_merchant_to_item(item, match, spoken, explicit_merchant=False):
        item["merchant"] = match["name"]
        item["merchant_key"] = match["RowKey"]
        item["merchant_detail"] = match.get("store_type") or (match.get("category") or "").split(policy.CATEGORY_SEP)[-1]
        item["merchant_spoken"] = spoken
        item["merchant_matched"] = True
        cat, m_kind, m_note = policy.resolve_merchant_defaults(match, item.get("amount_pt") or 0)
        if m_note and (not item.get("note") or policy.merchant_key(item.get("note", "")) == match["RowKey"]):
            item["note"] = m_note[:80]
        elif not explicit_merchant and policy.merchant_key(item.get("note", "")) == match["RowKey"]:
            item["note"] = match["name"][:80]
        if m_kind in ("free", "fixed") and item.get("kind") in ("free", ""):
            item["kind"] = m_kind
        if cat and item.get("category_source") != "owner" and item.get("kind") != "refund":
            item["category"] = cat
            item["category_source"] = "rule"

    @staticmethod
    def _pick_merchant_choice(text, pending):
        choices = pending.get("merchant_choices") or []
        if len(choices) < 2:
            return None
        norm = policy.normalize(text)
        if norm in ("1", "الاول", "اول", "first"):
            return choices[0]
        if norm in ("2", "التاني", "تاني", "الثاني", "second"):
            return choices[1]
        chosen, ambiguous = policy.match_merchant(text, choices)
        return chosen if chosen and not ambiguous else None

    def _resolve_merchant_choice(self, pending, chosen, now):
        idx = int(pending.get("merchant_item") or 0)
        items = pending.get("items") or []
        spoken = pending.get("merchant_spoken", "")
        if 0 <= idx < len(items):
            item = items[idx]
            explicit = bool(item.get("merchant") and policy.merchant_key(item.get("note", "")) != policy.merchant_key(item["merchant"]))
            self._apply_merchant_to_item(item, chosen, spoken, explicit_merchant=explicit)
            if item["kind"] in SPENDING_KINDS and item.get("amount_pt") is None and not item.get("lines"):
                pt, src = self._lookup_item_price(item, self.store.newest_transactions(500), {})
                if pt:
                    item["amount_pt"] = pt
                    item["estimated"] = True
                    item["price_source"] = src
        raw_rec = (items[idx].get("receipt") if 0 <= idx < len(items) else "") or pending.get("receipt")
        if raw_rec:
            try:
                parsed_receipt = json.loads(raw_rec)
                parsed_receipt["merchant"] = chosen["name"]
                if chosen.get("store_type") and not parsed_receipt.get("store_type"):
                    parsed_receipt["store_type"] = chosen["store_type"]
                if items and "lines" in items[idx] and parsed_receipt.get("v") == 2 and parsed_receipt.get("source") != "screenshot":
                    items[idx]["amount_pt"] = parsed_receipt.get("stated_total_pt")
                    rebuilt = self._assemble_spoken_receipt(
                        items[idx],
                        pending,
                        chosen["name"],
                        chosen["RowKey"],
                        items[idx].get("merchant_detail") or parsed_receipt.get("store_type") or "",
                    )
                    updated_rec = json.dumps(rebuilt, ensure_ascii=False)
                else:
                    updated_rec = json.dumps(parsed_receipt, ensure_ascii=False)
                if 0 <= idx < len(items) and items[idx].get("receipt"):
                    items[idx]["receipt"] = updated_rec
                else:
                    pending["receipt"] = updated_rec
            except ValueError:
                pass
        pending["action"] = pending.pop("merchant_prev_action", "add")
        pending.pop("merchant_choices", None)
        threshold = self.settings.confirm_threshold_pt
        needs_amount = any(item.get("amount_pt") is None for item in items)
        big = any(item.get("amount_pt") is not None and item["amount_pt"] >= threshold for item in items)
        had_est = any(item.get("estimated") for item in items)
        needs_confirm = pending.pop("needs_confirm", False) or needs_amount or big or had_est or _involves_people(items)
        if needs_confirm:
            return self._ask(pending, now)
        self.store.delete("state", "pending")
        return self._commit(pending, now)

    def _items(self, parsed):
        goals = {goal["name"]: goal for goal in self.store.rows("goals", "status eq 'active'")}
        items = []
        for item in parsed.items:
            kind = parsed.intent if parsed.intent in ("income", "transfer") else item.kind
            if parsed.intent in ("add", "person") and kind not in SPENDING_KINDS | PERSON_KINDS | {"refund"}:
                kind = "free"
            goal = goals.get(item.goal) if kind == "goal" else None
            amount = to_pt(item.amount) if item.amount is not None else None
            others = [{"person": other.person, "pt": to_pt(other.amount), "paid": other.paid} for other in item.others]
            if (kind in PERSON_KINDS and not item.person) or (amount is not None and sum(other["pt"] for other in others) > amount):
                return None
            items.append(
                {
                    "amount_pt": amount,
                    "note": item.note,
                    "kind": kind if goal or kind != "goal" else "free",
                    "category": "" if kind == "refund" else item.category,
                    "goal_id": goal["RowKey"] if goal else "",
                    "goal": goal["name"] if goal else "",
                    "person": (item.person or "") if kind in PERSON_KINDS else "",
                    "paid_by": item.paid_by or "",
                    "others": others,
                    "merchant": getattr(item, "merchant", None) or "",
                    "lines": [
                        {"name": ln.name, "qty": ln.qty, "amount": ln.amount}
                        for ln in (getattr(item, "lines", None) or ())
                    ],
                }
            )
        return items

    @staticmethod
    def _account_key(accounts, name):
        if name in accounts:
            return accounts[name]["RowKey"]
        return next(account["RowKey"] for account in accounts.values() if account.get("is_default"))

    def _balance_check(self, parsed, origin, now):
        if len(parsed.items) != 1:
            return messages.NO_AMOUNT
        stated = to_pt(parsed.items[0].amount)
        rows = self.read_accounts()
        by_name = {account["name"]: account for account in rows}
        balances = policy.account_balances(rows, self.store.rows("transactions", "deleted eq false"))
        if parsed.account in by_name:
            expected = balances[by_name[parsed.account]["RowKey"]]
        else:
            expected = sum(balances[row["RowKey"]] for row in rows if row["type"] != "investment")
        gap = expected - stated
        if not gap:
            return messages.BALANCE_MATCHES.format(stated=fmt(stated))
        item = policy.new_item(abs(gap), messages.UNLOGGED_NOTE if gap > 0 else messages.SURPLUS_NOTE, "free" if gap > 0 else "income")
        guess = ""
        if gap > 0 and self.guess:
            month_rows = self._month_rows(dates.current_month(now))
            guess = self.guess([row["note"] for row in month_rows if row["kind"] == "free" and row["note"]], fmt(gap))
        entry = origin | {
            "guess": guess,
            "action": "balance",
            "items": [item],
            "account": self._account_key(by_name, parsed.account),
            "to_account": "",
            "expected_pt": expected,
            "stated_pt": stated,
            "source": "reconcile",
            "date": dates.local_date(now),
        }
        return self._ask(entry, now)

    def _ask_trade(self, parsed, origin, now):
        """Spoken trades are the least reliable input, so they always wait for a yes."""
        trade = parsed.trade
        fields = {"side": trade.side, "ticker": trade.ticker, "quantity": trade.quantity, "price_pt": to_pt(trade.price)}
        return self._ask(origin | {"action": "trade", "trade": fields}, now)

    def _correct_last(self, parsed, suspect, now):
        if len(parsed.items) != 1 or parsed.confidence == "low" or suspect:
            return messages.NO_AMOUNT
        amount = to_pt(parsed.items[0].amount)
        if amount > MAX_SPENDING_PT:
            return messages.HELP
        rows = self.store.newest_transactions(1)
        if not rows:
            return messages.NOTHING_TO_CORRECT
        note = parsed.items[0].note or rows[0]["note"]
        fields = policy.corrected_fields(rows[0], amount)
        if fields is None:
            return messages.SPLIT_CONFUSED
        self.store.merge("transactions", rows[0]["RowKey"], fields | {"note": note})
        self.learn(rows[0], {"note": note}, now)
        month = self._free(now)
        corrected = messages.CORRECTED.format(what=messages.what(amount, note), remaining=fmt(month.remaining_pt))
        return messages.join(corrected, self._alerts(month, [rows[0]["category"]], now))

    # Saving

    @staticmethod
    def _refund_tokens(text):
        norm = policy.normalize(text or "")
        stop = {
            "refund", "return", "returned", "reimburse", "reimbursement", "cashback", "reversal",
            "استرداد", "مرتجع", "رجعت", "رجعلي", "استرجاع", "استرديت", "من", "علي", "على", "في", "for", "from", "of",
        }
        out = set()
        for tok in norm.split():
            if len(tok) > 3 and tok.startswith("ال"):
                tok = tok[2:]
            if len(tok) >= 2 and tok not in stop:
                out.add(tok)
        return out

    def _match_refund_purchase(self, item, day):
        """Find the most recent non-deleted free purchase within 60 days matching this refund's merchant or note."""
        target = date.fromisoformat(day)
        since = (target - timedelta(days=60)).isoformat()
        m_key = item.get("merchant_key") or (policy.merchant_key(item.get("merchant") or "") if item.get("merchant") else "")
        note_norm = policy.normalize(item.get("note") or "")
        note_mk = policy.merchant_key(item.get("note") or "")
        r_tokens = self._refund_tokens(item.get("note") or "")
        if not (m_key or note_norm or note_mk or r_tokens):
            return None
        rows = self.store.transactions_since(dates.day_start_ms(since))
        best = None
        for cand in rows:
            if cand.get("deleted") or cand.get("kind") != "free":
                continue
            c_day = cand.get("date") or ""
            if not (since <= c_day <= day):
                continue
            c_mk = cand.get("merchant_key") or (policy.merchant_key(cand.get("merchant") or "") if cand.get("merchant") else "")
            c_note = policy.normalize(cand.get("note") or "")
            c_m = policy.normalize(cand.get("merchant") or "")
            score = 0
            if m_key and c_mk and m_key == c_mk:
                score += 4
            if note_norm and c_note and note_norm == c_note:
                score += 3
            if (note_mk and c_mk and note_mk == c_mk) or (note_norm and c_m and note_norm == c_m) or (m_key and c_m and policy.merchant_key(c_m) == m_key):
                score += 2
            c_tokens = self._refund_tokens(cand.get("note") or "")
            if r_tokens and c_tokens and (r_tokens & c_tokens):
                score += 1
            if not score:
                continue
            rank = (score, c_day, cand.get("created_utc", ""), cand.get("RowKey", ""))
            if best is None or rank > best[0]:
                best = (rank, cand)
        return best[1] if best else None

    def _save_items(self, entry, now):
        items = entry["items"]
        people = _involves_people(items)
        balances = policy.person_balances(self.store.rows("transactions", "deleted eq false")) if people else {}
        base = {
            "created_utc": now.isoformat(),
            "date": entry["date"],
            "time": entry.get("time") or dates.local_time(now.isoformat()),
            "raw_text": entry["raw_text"],
            "source": entry["source"],
            "channel": entry["channel"],
            "account": entry["account"],
            "message_id": entry["message_id"],
            "estimated": entry["action"] == "balance",
            "group_id": uuid4().hex[:8] if people else "",
            "guess": entry.get("guess", ""),
            "agent_run_id": "",
            "sms_matched": bool(entry.get("sms_matched")),
            "sms_ref": entry.get("sms_ref", ""),
            "sms_text": entry.get("sms_text", ""),
            "reimbursed_by": "",
            "reimbursed_of": "",
            "deleted": False,
        }
        rows = []

        def add(item, kind, amount_pt, my_share_pt, shares, note=None):
            refund_of = item.get("refund_of", "")
            matched = self._match_refund_purchase(item, entry["date"]) if kind == "refund" and not refund_of else None
            if matched:
                refund_of = matched["RowKey"]
                if item.get("category_source") != "owner" and matched.get("category"):
                    item = item | {"category": matched["category"], "category_source": "rule"}
                if not item.get("merchant") and matched.get("merchant"):
                    item = item | {
                        "merchant": matched["merchant"],
                        "merchant_key": matched.get("merchant_key") or policy.merchant_key(matched["merchant"]),
                    }
            short_id = uuid4().hex[:8]
            rec_str = item.get("receipt") or (entry.get("receipt") if len(items) == 1 else "") or ""
            if kind in CATEGORIZABLE_KINDS and not item.get("category") and item.get("category_source") != "owner":
                rm = self._eval_exact_rule(item | {"kind": kind})
                if rm:
                    item = item | {
                        "category": rm.target_path,
                        "category_id": rm.target_category_id,
                        "category_source": "rule",
                        "category_confidence": 1.0,
                        "category_rule_id": rm.rule_id,
                    }
            cat = self.category(item["category"])
            cat_id = item.get("category_id") or (self._category_id_of(cat) if cat else "")
            cat_src = item.get("category_source") if cat and item.get("category_source") in ("owner", "rule") else ""
            row_doc = (
                base
                | {
                    "RowKey": time_key(dates.epoch_ms(now) + len(rows), short_id),
                    "id": short_id,
                    "amount_pt": amount_pt,
                    "my_share_pt": my_share_pt,
                    "shares": json.dumps(shares, ensure_ascii=False) if shares else "",
                    "kind": kind,
                    "category": cat,
                    "category_id": cat_id,
                    "category_source": cat_src,
                    "category_confidence": float(item.get("category_confidence") or (1.0 if cat_src in ("owner", "rule") else 0.0)),
                    "category_rule_id": item.get("category_rule_id") or "",
                    "merchant": item.get("merchant", ""),
                    "merchant_key": item.get("merchant_key", ""),
                    "estimated": bool(base["estimated"] or item.get("estimated")),
                    "note": item["note"] if note is None else note,
                    "to_account": entry["to_account"],
                    "goal_id": item["goal_id"],
                    "refund_of": refund_of,
                    "goal": item["goal"],
                }
            )
            if rec_str:
                row_doc["receipt"] = rec_str
            rows.append(row_doc)
            for share in shares:
                balances[share["person"]] = balances.get(share["person"], 0) + share["pt"]

        row_items = []
        for item in items:
            amount = item["amount_pt"]
            if item["kind"] == "to_person":
                add(item, "to_person", amount, 0, [{"person": self._person(item["person"]), "pt": amount}])
                row_items.append(item)
            elif item["kind"] == "from_person":
                add(item, "from_person", amount, 0, [{"person": self._person(item["person"]), "pt": -amount}])
                row_items.append(item)
            elif item.get("paid_by"):
                add(item, item["kind"], 0, amount, [{"person": self._person(item["paid_by"]), "pt": -amount}])
                row_items.append(item)
            else:
                shares = []
                for other in item.get("others") or []:
                    key = self._person(other["person"])
                    if other["paid"]:
                        # Their money paid for this, so it must have come in if it wasn't logged yet.
                        missing = max(0, other["pt"] - max(0, -balances.get(key, 0)))
                        if missing:
                            add(item, "from_person", missing, 0, [{"person": key, "pt": -missing}], other["person"])
                            row_items.append(None)
                    shares.append({"person": key, "pt": other["pt"]})
                add(item, item["kind"], amount, amount - sum(share["pt"] for share in shares), shares)
                row_items.append(item)
        stored_rows = [{key: value for key, value in row.items() if key != "goal"} for row in rows]
        if (
            entry.get("source") != "sms"
            and entry.get("action") != "balance"
            and len(stored_rows) == 1
            and stored_rows[0]["kind"] in SPENDING_KINDS
            and not stored_rows[0].get("shares")
        ):
            single_rec = stored_rows[0].get("receipt") or ""
            merged_sms = self._try_reverse_sms_match(stored_rows[0], entry, receipt_json=single_rec, now=now)
            if merged_sms:
                src_item = row_items[0] or {}
                if single_rec:
                    try:
                        rec_d = json.loads(single_rec)
                        self.learn_prices(rec_d, merged_sms["date"], row_key=merged_sms["RowKey"])
                        if rec_d.get("merchant"):
                            self.record_merchant(rec_d, merged_sms["date"], category=merged_sms.get("category", ""), spoken=src_item.get("merchant_spoken", ""), row_key=merged_sms["RowKey"], amount_pt=merged_sms["amount_pt"], kind=merged_sms["kind"], note=merged_sms.get("note", ""), category_source=merged_sms.get("category_source", ""))
                    except ValueError:
                        pass
                elif merged_sms.get("merchant"):
                    self.record_merchant({"merchant": merged_sms["merchant"]}, merged_sms["date"], category=merged_sms.get("category", ""), spoken=src_item.get("merchant_spoken", ""), row_key=merged_sms["RowKey"], amount_pt=merged_sms["amount_pt"], kind=merged_sms["kind"], note=merged_sms.get("note", ""), category_source=merged_sms.get("category_source", ""))
                saved_out = _saved_rows.get()
                if saved_out is not None:
                    saved_out.append(merged_sms)
                return [merged_sms], None
        self.store.add_transactions(stored_rows)
        for row, src_item in zip(stored_rows, row_items, strict=True):
            if src_item is None or row["kind"] not in SPENDING_KINDS:
                continue
            row_receipt = None
            if row.get("receipt"):
                try:
                    row_receipt = json.loads(row["receipt"])
                except ValueError:
                    row_receipt = None
            if isinstance(row_receipt, dict):
                if row_receipt.get("merchant"):
                    self.record_merchant(
                        row_receipt,
                        row["date"],
                        category=row["category"],
                        spoken=src_item.get("merchant_spoken", ""),
                        row_key=row["RowKey"],
                        amount_pt=row["amount_pt"],
                        kind=row["kind"],
                        note=row["note"],
                        category_source=row.get("category_source", ""),
                    )
                self.learn_prices(row_receipt, row["date"], row_key=row["RowKey"])
            elif row.get("merchant"):
                self.record_merchant(
                    {"merchant": row["merchant"], "store_type": src_item.get("merchant_detail", "")},
                    row["date"],
                    category=row["category"],
                    spoken=src_item.get("merchant_spoken", ""),
                    row_key=row["RowKey"],
                    amount_pt=row["amount_pt"],
                    kind=row["kind"],
                    note=row["note"],
                    category_source=row.get("category_source", ""),
                )
        saved_out = _saved_rows.get()
        if saved_out is not None:
            saved_out.extend(stored_rows)
        reimb_prop = None
        if len(stored_rows) == 1 and stored_rows[0]["kind"] in ("free", "fixed", "income", "from_person"):
            reimb_prop = self._check_reimbursement(stored_rows[0], now)
            if reimb_prop:
                entry["_reimburse_proposal"] = reimb_prop
        collected = _new_income.get()
        if collected is not None and self.mode() == "income":
            skip_ids = {reimb_prop["transfer_id"]} if reimb_prop else set()
            collected += [row["RowKey"] for row in rows if row["kind"] == "income" and row["amount_pt"] > 0 and row["RowKey"] not in skip_ids]
        rec_rows = [row for row in rows if row.get("receipt")]
        if rec_rows:
            self._remember_receipt(rec_rows[-1]["RowKey"], now)
        spending = _new_spending.get()
        if spending is not None:
            spending += [row["RowKey"] for row in rows if row["kind"] == "free" and row["amount_pt"] > 0]
        enrich = _new_enrich.get()
        if enrich is not None:
            enrich += [
                row["RowKey"]
                for row in stored_rows
                if (row.get("category_source") not in ("owner", "rule") and row["kind"] in CATEGORIZABLE_KINDS and not row.get("category"))
                or bool(row.get("receipt"))
            ]
        return rows, balances if people else None

    @staticmethod
    def _receipt_item_names(row):
        raw = (row or {}).get("receipt")
        if not raw:
            return ()
        try:
            rec = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            return ()
        if not isinstance(rec, dict):
            return ()
        names = [
            str(ln.get("name") or ln.get("original") or "").strip()
            for ln in (rec.get("lines") or ())
            if isinstance(ln, dict) and str(ln.get("name") or ln.get("original") or "").strip()
        ]
        return tuple(names[:10])

    def _rule_category(self, row):
        row_kind = (row or {}).get("kind", "free")
        note_raw = (row.get("note") or "").strip()
        note_norm = policy.normalize(note_raw)
        if not note_norm:
            return ""
        lessons, _ = self._learned_data()
        matching_lessons = [
            lesson
            for lesson in lessons
            if lesson.get("category")
            and (lesson.get("kind", "free") == row_kind or (row_kind == "refund" and lesson.get("kind", "free") == "free"))
            and note_norm in {policy.normalize(x) for x in (lesson.get("was") or "", lesson.get("note") or "") if x}
        ]
        if matching_lessons:
            return max(matching_lessons, key=lambda item: item.get("updated_utc", ""))["category"]
        return ""

    def _category_usage(self):
        """[(path, entries)] for every stored category, as the fit step sees the owner's tree."""
        used = Counter(row["category"] for row in self.store.newest_transactions(HABIT_ROWS) if row.get("category") and not row.get("deleted"))
        return [(path, used.get(path, 0)) for path in self.all_categories()]

    def _call_suggest_category(self, row, now=None, *, force_ai=False):
        """Pass `now` and `force_ai` out-of-band so 1-arg suggest_category test doubles stay compatible."""
        now_tok = _suggest_now.set(now)
        force_tok = _suggest_force_ai.set(force_ai)
        try:
            return self.suggest_category(row)
        finally:
            _suggest_force_ai.reset(force_tok)
            _suggest_now.reset(now_tok)

    def _fit_and_clean_category(self, proposed, note="", merchant=""):
        """Step 2 + code validation: fit a proposed label to the owner's tree and return its canonical path or ''."""
        chosen = (proposed or "").strip()
        if not chosen or not policy.category_key(chosen):
            return ""
        if self._fit_category:
            chosen = (self._fit_category(label=chosen, tree=self._category_usage(), note=note, merchant=merchant) or "").strip()
        if not chosen:
            return ""
        by_key = {policy.category_key(c): c for c in self.all_categories()}
        existing = by_key.get(policy.category_key(chosen))
        if existing:
            return existing
        cleaned = policy.category_path(chosen)
        return cleaned if policy.category_key(cleaned) else ""

    def _eval_exact_rule(self, row):
        nodes = taxonomy.load_nodes(self.store)
        rules = self.store.rows("catrules") if "catrules" in PARTITIONS else ()
        merchants = self.store.rows("merchants") if "merchants" in PARTITIONS else ()
        lessons = self.store.rows("lessons")
        match = catrules.evaluate_rules(row, rules, merchants=merchants, lessons=lessons, nodes_by_id=nodes)
        return match if (match and match.scope == "exact") else None

    def _category_id_of(self, label):
        if not label:
            return ""
        node = taxonomy.resolve_node(taxonomy.load_nodes(self.store), label)
        return node["id"] if node else ""

    def suggest_category(self, row, now=None, *, force_ai=False):
        """Suggest a category path using deterministic rules + LangGraph categorizer (dry-run)."""
        row_kind = (row or {}).get("kind", "free")
        if not row or row_kind not in CATEGORIZABLE_KINDS:
            return ""
        effective_force = force_ai or _suggest_force_ai.get()
        effective_now = (_suggest_now.get() if now is None else now) or datetime.now(UTC)
        if self._fit_category is None:
            from falousi import categorizer

            if not effective_force:
                rm = self._eval_exact_rule(row)
                if rm:
                    return rm.target_path
            if not (self._categorize_decision or self._categorize):
                return ""
            if not ((row.get("note") or "").strip() or (row.get("merchant") or "").strip()):
                return ""
            res = categorizer.run_categorize_graph(self, row, now=effective_now, dry_run=True, force_ai=effective_force)
            return res.get("category") or ""
        if not effective_force:
            merchant_key = row.get("merchant_key") or ""
            if merchant_key and "merchants" in PARTITIONS:
                merchant = self.store.get("merchants", merchant_key)
                if merchant:
                    resolved_cat, _, _ = policy.resolve_explicit_merchant_rule(merchant, row.get("amount_pt") or 0)
                    if resolved_cat:
                        return resolved_cat
            ruled = self._rule_category(row)
            if ruled:
                return ruled
        note_raw = (row.get("note") or "").strip()
        merchant_name = (row.get("merchant") or "").strip()
        if not self._categorize or not (note_raw or merchant_name):
            return ""
        if usage.over_cap(self.store, effective_now):
            return ""
        query = f"{note_raw} {merchant_name}".strip()
        examples = [] if effective_force else self.examples(query, only_matching=True)
        chosen = (
            self._categorize(
                note=note_raw,
                examples=examples,
                merchant=merchant_name,
                kind=row_kind,
                amount=round(row["amount_pt"] / 100, 2) if row.get("amount_pt") else None,
                items=self._receipt_item_names(row),
            )
            or ""
        ).strip()
        return self._fit_and_clean_category(chosen, note=note_raw, merchant=merchant_name)

    def categorize_month(self, month, now):
        """Auto-categorize uncategorized spending entries for a month (or 'all'), recording one undoable audit run."""
        from falousi import categorizer

        rows = self.store.rows("transactions", "deleted eq false") if month == "all" else self.month_rows(month)
        targets = [
            row
            for row in rows
            if row.get("kind") in CATEGORIZABLE_KINDS and not (row.get("category") or "").strip() and row.get("category_source") != "owner"
        ]
        res = categorizer.categorize_batch(self, targets, now=now)
        return {"count": res["count"], "undo": res["undo"]}

    def learn_prices(self, receipt, day, row_key=""):
        """Record real printed/owner line prices in the prices table."""
        if "prices" not in PARTITIONS:
            return 0
        return prices.record(self.store, receipt, day, row_key=row_key)

    def record_merchant(self, receipt, day, category="", spoken="", row_key="", amount_pt=0, kind="", note="", category_source=""):
        """Create or update canonical merchant memory when a merchant entry or receipt is saved or edited."""
        if "merchants" not in PARTITIONS or not isinstance(receipt, dict):
            return ""
        raw_name = (receipt.get("merchant") or "").strip()[:80]
        if not raw_name or raw_name == messages.SCREENSHOT_NOTE:
            return ""
        merchants = self.store.rows("merchants")
        match, ambiguous = policy.match_merchant(raw_name, merchants)
        if match is None and ambiguous:
            exact_key = policy.merchant_key(raw_name)
            match = next((m for m in merchants if m["RowKey"] == exact_key), None)
        cat = "" if category_source == "ai" else (self.category(category) if category else "")
        store_type = (receipt.get("store_type") or "").strip()[:80]
        if match:
            key = match["RowKey"]
            try:
                seen_ids = json.loads(match.get("seen_ids") or "[]")
                if not isinstance(seen_ids, list):
                    seen_ids = []
            except (TypeError, ValueError):
                seen_ids = []
            if row_key and row_key in seen_ids:
                return key
            if row_key:
                seen_ids = (seen_ids + [row_key])[-100:]
            aliases = policy.merchant_aliases(match)
            for variant in (raw_name, spoken):
                vk = policy.merchant_key(variant)
                if vk and vk not in aliases:
                    aliases.append(vk)
            try:
                cat_counts = json.loads(match.get("category_counts") or "{}")
                if not isinstance(cat_counts, dict):
                    cat_counts = {}
            except (TypeError, ValueError):
                cat_counts = {}
            if not cat_counts and match.get("category"):
                cat_counts = {match["category"]: max(1, int(match.get("count") or 1))}
            if cat:
                cat_counts[cat] = int(cat_counts.get(cat) or 0) + 1
            best_cat = max(cat_counts, key=lambda k: (int(cat_counts[k]), k == cat)) if cat_counts else (match.get("category") or "")
            patch = {
                "name": match.get("name") or raw_name,
                "aliases": json.dumps(aliases, ensure_ascii=False),
                "store_type": match.get("store_type") or store_type,
                "category": best_cat,
                "category_counts": json.dumps(cat_counts, ensure_ascii=False),
                "count": int(match.get("count") or 0) + 1,
                "last_date": max(match.get("last_date") or "", day),
            }
            if amount_pt > 0 and (cat or note) and match.get("rule_mode") != "fixed" and (len(cat_counts) > 1 or match.get("rule_mode") == "variable"):
                rules = policy.upsert_amount_rule(policy.merchant_amount_rules(match), amount_pt, cat, kind, note)
                patch["amount_rules"] = json.dumps(rules, ensure_ascii=False)
            if seen_ids:
                patch["seen_ids"] = json.dumps(seen_ids, ensure_ascii=False)
            self.store.merge("merchants", key, patch)
            return key
        key = policy.merchant_key(raw_name)
        if not key:
            return ""
        aliases = [key]
        if spoken:
            sk = policy.merchant_key(spoken)
            if sk and sk not in aliases:
                aliases.append(sk)
        cat_counts = {cat: 1} if cat else {}
        new_row = {
            "name": raw_name,
            "aliases": json.dumps(aliases, ensure_ascii=False),
            "store_type": store_type,
            "category": cat,
            "category_counts": json.dumps(cat_counts, ensure_ascii=False),
            "count": 1,
            "last_date": day,
        }
        if row_key:
            new_row["seen_ids"] = json.dumps([row_key], ensure_ascii=False)
        self.store.merge("merchants", key, new_row)
        return key

    def set_merchant_rule(self, merchant_name, mode, *, amount_pt=0, category="", kind="", note="", day="", row_key=""):
        """Explicitly set rule_mode ('always' -> fixed, 'amount' -> variable + amount_rule) for a merchant."""
        key = self.record_merchant({"merchant": merchant_name}, day or "2026-01-01", category=category, row_key="")
        if not key:
            return ""
        row = self.store.get("merchants", key) or {}
        cat = self.category(category) if category else row.get("category", "")
        if mode == "always":
            patch = {
                "rule_mode": "fixed",
                "category": cat,
                "default_kind": kind if kind in SPENDING_KINDS else row.get("default_kind", ""),
                "default_note": (note or row.get("default_note") or "")[:80],
            }
            self.store.merge("merchants", key, patch)
        elif mode == "amount":
            rules = policy.upsert_amount_rule(
                policy.merchant_amount_rules(row),
                amount_pt,
                cat,
                kind,
                note,
            )
            patch = {
                "rule_mode": "variable",
                "amount_rules": json.dumps(rules, ensure_ascii=False),
            }
            self.store.merge("merchants", key, patch)
        return key

    def backfill_prices_and_merchants(self):
        """Idempotently backfill prices and merchants from existing non-deleted spending rows."""
        rows = self.store.rows("transactions", "deleted eq false")
        price_count = 0
        merchant_keys = set()
        for row in rows:
            if row.get("kind") not in SPENDING_KINDS:
                continue
            rk = row.get("RowKey") or ""
            rec = None
            if row.get("receipt"):
                try:
                    rec = json.loads(row["receipt"])
                except (TypeError, ValueError):
                    rec = None
            if isinstance(rec, dict):
                price_count += self.learn_prices(rec, row.get("date") or "", row_key=rk)
                if rec.get("merchant"):
                    mk = self.record_merchant(
                        rec,
                        row.get("date") or "",
                        category=row.get("category") or "",
                        row_key=rk,
                        category_source=row.get("category_source") or "",
                    )
                    if mk:
                        merchant_keys.add(mk)
            elif row.get("merchant"):
                mk = self.record_merchant(
                    {"merchant": row["merchant"]},
                    row.get("date") or "",
                    category=row.get("category") or "",
                    row_key=rk,
                    category_source=row.get("category_source") or "",
                )
                if mk:
                    merchant_keys.add(mk)
        return {"rows": len(rows), "prices": price_count, "merchants": len(merchant_keys)}

    def _enrich_receipt_lines(self, row, now):
        """Two-step blind-then-fit AI categorization across uncategorized receipt lines, deduplicated by proposed label."""
        if not row.get("receipt") or not self._categorize_lines or usage.over_cap(self.store, now):
            return ""
        try:
            raw_receipt = json.loads(row["receipt"])
        except ValueError:
            return ""
        if not isinstance(raw_receipt, dict):
            return ""
        v2 = policy.receipt_v2(raw_receipt)
        pending_lines = [line for line in v2["lines"] if not line.get("category") and line.get("category_source") != "owner"]
        if not pending_lines:
            return ""
        merchant = v2.get("merchant") or ""
        query = f"{row.get('note') or ''} {merchant}".strip()
        chosen = self._categorize_lines(
            lines=pending_lines,
            examples=self.examples(query, only_matching=True),
            merchant=merchant,
        ) or {}
        fitted, changed = {}, False
        for line in v2["lines"]:
            if line.get("category") or line.get("category_source") == "owner":
                continue
            proposed = chosen.get(line["id"], "")
            prop_key = policy.category_key(proposed)
            if not prop_key:
                continue
            if prop_key not in fitted:
                if self._fit_category and usage.over_cap(self.store, now):
                    fitted[prop_key] = ""
                else:
                    line_note = (line.get("name") or line.get("original") or "").strip()
                    resolved = self._fit_and_clean_category(proposed, note=line_note, merchant=merchant)
                    fitted[prop_key] = self.category(resolved) if resolved else ""
            if fitted[prop_key]:
                line["category"] = fitted[prop_key]
                line["category_source"] = "ai"
                changed = True
        return json.dumps(v2, ensure_ascii=False) if changed else ""

    def enrich_entry(self, row_key, now):
        """Background enrichment: fill missing AI fields once without touching owner-chosen categories."""
        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return {"updated": False, "row": row_key}
        fields = []
        if row.get("category_source") not in ("owner", "rule") and row.get("kind") in CATEGORIZABLE_KINDS and not row.get("category"):
            if self._fit_category is None and (self._categorize_decision or self._categorize):
                from falousi import categorizer

                res = categorizer.run_categorize_graph(self, row, now=now)
                if res.get("category_id"):
                    fields.extend(["category", "category_id", "category_source"])
                elif res.get("needs_review"):
                    fields.append("category_needs_review")
            else:
                suggested = self._call_suggest_category(row, now)
                if suggested:
                    cat = self.category(suggested)
                    self.store.merge("transactions", row_key, {"category": cat, "category_id": self._category_id_of(cat), "category_source": "ai"})
                    fields.extend(["category", "category_source"])
        if self._fit_category is None:
            from falousi import categorizer

            receipt_json = categorizer.categorize_receipt_lines_v2(self, self.store.get("transactions", row_key) or row, now=now)
        else:
            receipt_json = self._enrich_receipt_lines(row, now)
        if receipt_json:
            self.store.merge("transactions", row_key, {"receipt": receipt_json})
            fields.append("receipt")
        return {"updated": bool(fields), "row": row_key, "fields": sorted(set(fields))}

    def _person(self, name):
        """People are keyed by normalized name, so spelling variants of one name stay one person."""
        key = policy.normalize(name) or name
        if not self.store.get("people", key):
            self.store.merge("people", key, {"name": name})
        return key

    def category(self, label, write=None):
        """The cleaned path in its stored spelling. Every missing node on the way is saved as a v2 node, parents first."""
        if not (label or "").strip():
            return ""
        known = self.store.get("categories", policy.category_key(label))
        if known and known.get("canonical"):
            return known["canonical"]
        nodes = taxonomy.load_nodes(self.store)
        existing = taxonomy.resolve_node(nodes, label)
        if existing:
            return existing["canonical"]
        node = taxonomy.ensure_path(self.store, label, datetime.now(UTC), write=write)
        return node["canonical"] if node else ""

    def category_key_of(self, label):
        """The key/id of a category the owner or a model named."""
        nodes = taxonomy.load_nodes(self.store)
        hit = taxonomy.resolve_node(nodes, label)
        if hit:
            return hit["id"]
        key = policy.category_key(label)
        return key if self.store.get("categories", key) else policy.category_key(policy.category_path(label))

    def rows_in_category(self, source):
        nodes = taxonomy.load_nodes(self.store)
        src_node = taxonomy.resolve_node(nodes, source)
        src_key = policy.category_key(src_node["canonical"]) if src_node else policy.category_key(source)
        return [
            row for row in self.store.rows("transactions", "deleted eq false")
            if (src_node and row.get("category_id") and taxonomy.is_descendant(nodes, row["category_id"], src_node["id"]))
            or policy.in_category(row.get("category", ""), src_key)
        ]

    def merge_category(self, audit, run_id, source, to_label, now):
        """Move the category `source` (id or key) with everything under it, entries and nodes, to `to_label`. One undoable run."""
        nodes = taxonomy.load_nodes(self.store)
        src_node = taxonomy.resolve_node(nodes, source)
        if src_node and taxonomy.is_node_id(src_node["id"]):
            moving = self.rows_in_category(src_node["id"])
            tgt_node = taxonomy.ensure_path(self.store, to_label, now, audit=audit, run_id=run_id)
            if not tgt_node:
                raise ValueError("invalid target")
            kept = taxonomy.merge_nodes(self.store, audit, run_id, src_node["id"], tgt_node["id"], now=now)
            return len(moving), kept["canonical"]
        write = lambda table, row, fields: audit.write(run_id, table, row, "category", fields, now)
        moving = self.rows_in_category(source)
        to_path = self.category(to_label, write)
        for row in moving:
            rest = policy.stored_parts(row["category"])[source.count("›") + 1 :]
            path = self.category(policy.CATEGORY_SEP.join([to_path, *rest]), write)
            audit.write(run_id, "transactions", row["RowKey"], "merge", {"category": path}, now)
        for node in self.store.rows("categories"):
            if policy.in_category(node["canonical"], source):
                rest = policy.stored_parts(node["canonical"])[source.count("›") + 1 :]
                path = self.category(policy.CATEGORY_SEP.join([to_path, *rest]), write)
                kept = self.store.get("categories", policy.category_key(path))
                if kept and node.get("limit_pt") and not kept.get("limit_pt"):
                    audit.write(run_id, "categories", kept["RowKey"], "merge", {"limit_pt": node["limit_pt"]}, now)
                self.store.delete("categories", node["RowKey"])
                audit.record(run_id, "categories", node["RowKey"], "merge", dict(node), None, now)
        return len(moving), to_path

    def delete_category(self, audit, run_id, source, now):
        """Remove `source` and everything under it; its entries become uncategorized. One undoable run."""
        nodes = taxonomy.load_nodes(self.store)
        src_node = taxonomy.resolve_node(nodes, source)
        if src_node and taxonomy.is_node_id(src_node["id"]):
            return taxonomy.delete_node(self.store, audit, run_id, src_node["id"], now=now)
        moving = self.rows_in_category(source)
        for row in moving:
            audit.write(run_id, "transactions", row["RowKey"], "delete_category", {"category": "", "category_id": "", "category_source": ""}, now)
        for node in self.store.rows("categories"):
            if policy.in_category(node["canonical"], source):
                self.store.delete("categories", node["RowKey"])
                audit.record(run_id, "categories", node["RowKey"], "delete_category", dict(node), None, now)
        return len(moving)

    def category_stats(self):
        """Every category node with its own and subtree entry counts and spending (my share), parents before children."""
        nodes = taxonomy.load_nodes(self.store)
        direct_id = {}
        direct_label = {}
        for row in self.store.rows("transactions", "deleted eq false"):
            if row.get("kind") in CATEGORIZABLE_KINDS and (row.get("category") or row.get("category_id")):
                share = policy.my_share(row)
                cid = row.get("category_id") or ""
                if cid and cid in nodes:
                    c, t = direct_id.get(cid, (0, 0))
                    direct_id[cid] = (c + 1, t + share)
                elif row.get("category"):
                    c, t = direct_label.get(row["category"], (0, 0))
                    direct_label[row["category"]] = (c + 1, t + share)
        stats = []
        for node in sorted(nodes.values(), key=lambda n: policy.stored_parts(n["canonical"])):
            nid = node["id"]
            nkey = policy.category_key(node["canonical"])
            own = [direct_id[nid]] if nid in direct_id else []
            own += [pair for label, pair in direct_label.items() if policy.category_key(label) == nkey]
            under = [pair for cid, pair in direct_id.items() if taxonomy.is_descendant(nodes, cid, nid)]
            under += [pair for label, pair in direct_label.items() if policy.in_category(label, nkey)]
            stats.append(
                {
                    "key": nid,
                    "id": nid,
                    "parent_id": node["parent_id"],
                    "canonical": node["canonical"],
                    "canonical_en": node["canonical_en"],
                    "name": node["name_ar"],
                    "name_en": node["name_en"],
                    "name_ar": node["name_ar"],
                    "parent": node["parent"],
                    "depth": node["depth"],
                    "pinned": node["pinned"],
                    "description": node["description"],
                    "limit_pt": node["limit_pt"],
                    "count": sum(c for c, _ in own),
                    "total_pt": sum(t for _, t in own),
                    "count_all": sum(c for c, _ in under),
                    "total_all_pt": sum(t for _, t in under),
                }
            )
        return stats

    def tidy_proposals(self, now):
        """Ask the model which categories to merge, move or rename. Only moves that make sense on the real tree come back; nothing is changed."""
        if not self._tidy_categories or usage.over_cap(self.store, now):
            return []
        nodes = taxonomy.load_nodes(self.store)
        proposals, seen = [], set()
        for raw in self._tidy_categories(tree=self._category_usage()) or []:
            source = taxonomy.resolve_node(nodes, raw.get("from", ""))
            target = policy.category_path(raw.get("to", ""))
            target_key = policy.category_key(target)
            if not source or not target_key or source["id"] in seen:
                continue
            src_key = policy.category_key(source["canonical"])
            if target_key == src_key or policy.in_category(target, src_key):
                continue
            seen.add(source["id"])
            existing = taxonomy.resolve_node(nodes, target)
            proposals.append({"from": source["canonical"], "to": existing["canonical"] if existing else target, "reason": str(raw.get("reason", ""))[:200]})
        return proposals[:20]

    def _save_trade(self, entry, now):
        self.save_trade(entry["trade"], entry["date"], entry["source"], entry["message_id"], now)
        return messages.SAVED_TRADE.format(**_trade_fields(entry["trade"]))

    def _saved_people_reply(self, entry, rows, balances, now):
        month = self._free(now)
        lines = "\n".join(messages.people_line(item) for item in entry["items"])
        touched = {share["person"] for row in rows for share in policy.shares_of(row)}
        names = {key: (self.store.get("people", key) or {}).get("name", key) for key in touched}
        owed = [messages.balance_line(names[key], balances.get(key, 0)) for key in sorted(touched)]
        earlier = not month.counts(entry["date"])
        counted = [row["category"] for row in rows if row["kind"] == "free" and policy.my_share(row) and not earlier]
        left = messages.LEFT.format(remaining=fmt(month.remaining_pt), budget=fmt(month.budget_pt)) if counted else ""
        return messages.join(
            messages.SAVED_PEOPLE.format(lines=lines),
            left,
            "\n".join(owed),
            (messages.SAVED_BEFORE_POOL if month.start else messages.SAVED_PREVIOUS_MONTH) if earlier else "",
            self._alerts(month, counted, now) if counted else "",
        )

    def _saved_reply(self, rows, action, now, items=None):
        month = self._free(now)
        amounts = {"remaining": fmt(month.remaining_pt), "budget": fmt(month.budget_pt)}
        first = rows[0]
        kinds = {row["kind"] for row in rows}
        first_item = items[0] if items else {}
        if len(rows) > 1:
            lines = "\n".join(messages.item_line(row["amount_pt"], row["note"]) for row in rows)
            main = messages.SAVED_MANY.format(n=len(rows), lines=lines, **amounts)
        elif first["kind"] == "income":
            main = messages.SAVED_INCOME.format(amount=fmt(first["amount_pt"]))
        elif first["kind"] == "transfer":
            account = self.store.get("accounts", first["to_account"])["name"]
            main = messages.SAVED_TRANSFER.format(amount=fmt(first["amount_pt"]), account=account)
        elif first["kind"] == "goal":
            main = messages.SAVED_GOAL.format(what=messages.what(first["amount_pt"], first["note"]), goal=first["goal"])
        elif first["kind"] == "refund":
            main = messages.SAVED_REFUND.format(what=messages.what(first["amount_pt"], first["note"]), **amounts)
        elif action == "balance":
            main = messages.BALANCE_SAVED.format(gap=fmt(first["amount_pt"]), **amounts)
        elif first.get("estimated") and first["kind"] == "free":
            if first_item.get("merchant_matched") and first.get("merchant"):
                detail = first_item.get("merchant_detail") or (first["category"].split(policy.CATEGORY_SEP)[-1] if first["category"] else "")
                label = messages.merchant_label(
                    first["merchant"],
                    detail=detail,
                    note=first.get("note", ""),
                    spoken=first_item.get("merchant_spoken", ""),
                )
                main = messages.SAVED_MERCHANT_ESTIMATED.format(amount=fmt(first["amount_pt"]), merchant=label, **amounts)
            else:
                main = messages.SAVED_ESTIMATED.format(what=messages.what(first["amount_pt"], first["note"]), **amounts)
        elif first_item.get("merchant_matched") and first.get("merchant") and first["kind"] == "free":
            detail = first_item.get("merchant_detail") or (first["category"].split(policy.CATEGORY_SEP)[-1] if first["category"] else "")
            label = messages.merchant_label(
                first["merchant"],
                detail=detail,
                note=first.get("note", ""),
                spoken=first_item.get("merchant_spoken", ""),
            )
            main = messages.SAVED_MERCHANT.format(amount=fmt(first["amount_pt"]), merchant=label, **amounts)
        else:
            main = messages.SAVED_ONE.format(what=messages.what(first["amount_pt"], first["note"]), **amounts)

        mismatch = bool(first_item.get("mismatch"))
        if not mismatch and first.get("receipt"):
            try:
                rec = json.loads(first["receipt"])
                mismatch = bool(isinstance(rec, dict) and rec.get("mismatch"))
            except (TypeError, ValueError):
                mismatch = False
        mismatch_note = messages.RECEIPT_MISMATCH if mismatch else ""
        fixed = messages.SAVED_FIXED if "fixed" in kinds else ""
        earlier = "" if month.counts(first["date"]) else messages.SAVED_BEFORE_POOL if month.start else messages.SAVED_PREVIOUS_MONTH
        counted = [row["category"] for row in rows if row["kind"] == "free" and not earlier]
        alerts = self._alerts(month, counted, now) if counted else ""
        return messages.join(main, mismatch_note, fixed, earlier, alerts)

    # Month numbers

    def _month_rows(self, key, live_rows=None):
        rows = live_rows if live_rows is not None else self.store.transactions_since(dates.month_start_ms(key))
        return [row for row in rows if row["date"].startswith(key)]

    def _month(self, now, create=True, live_rows=None):
        key = dates.current_month(now)
        free = [row for row in self._month_rows(key, live_rows=live_rows) if row["kind"] in ("free", "refund")]
        return Month(key, free, self._budget(key, create=create))

    def _free(self, now, create=True, live_rows=None):
        """The free number replies show: this calendar month, or in income mode the pool since it started."""
        config = self._config(create=create)
        if config.get("budget_mode") != "income":
            return self._month(now, create=create, live_rows=live_rows)
        start = config["pool_start"]
        rows = live_rows if live_rows is not None else self.store.transactions_since(dates.day_start_ms(start))
        # ponytail: reads every entry since the pool started; fine for one person, add a running total if it grows slow.
        free = [row for row in rows if row["kind"] in ("free", "refund") and row["date"] >= start]
        opening = config.get("pool_opening_pt", 0) or 0
        applied = [row for row in self.splits(live_rows=live_rows) if row["date"] >= start]
        split_in = sum(row["free_pt"] for row in applied)
        return Month(
            dates.current_month(now),
            free,
            opening + split_in,
            start,
            opening_pt=opening,
            split_in_pt=split_in,
            split_count=len(applied),
        )

    def _budget(self, key, create=True):
        """Each month keeps its own number. A new month copies the latest one."""
        plan = self.store.get("plans", key)
        if plan and "free_pt" in plan:
            return plan["free_pt"]
        config = self._config(create=create)
        budget = config["monthly_budget_pt"]
        if not create and self.store.get("state", "config") is None:
            return budget
        self.store.merge("plans", key, self._carried_split(key) | {"free_pt": budget})
        return budget

    def _carried_split(self, key):
        """The whole split carries forward, so goals keep filling. A finished or dropped goal stops taking money."""
        earlier = [plan for plan in self.store.rows("plans") if plan["RowKey"] < key]
        if not earlier:
            return {}
        latest = max(earlier, key=lambda plan: plan["RowKey"])
        allocations = {}
        if self.mode() == "income":
            # Goals fill from income splits in this mode, so a new month's plan sets nothing aside by itself.
            latest = latest | {"goal_allocations": "{}"}
        splits = self.splits()
        for goal in self.store.rows("goals", "status eq 'active'"):
            left = planner.goal_view(goal, earlier, key, splits)["left_pt"]
            amount = min(left, planner.allocations(latest).get(goal["RowKey"], 0))
            if amount:
                allocations[goal["RowKey"]] = amount
        carried = {name: latest[name] for name in ("income_pt", "fixed_pt", "invest_pt", "safety_pt") if name in latest}
        return carried | {"goal_allocations": json.dumps(allocations)}

    def _alerts(self, month, categories, now):
        """Once a month per threshold, and once a month per category limit. In income mode, see _pool_alerts."""
        config = self._config()
        if month.start:
            return self._pool_alerts(month, config, categories, now)
        same_month = config.get("alerts_sent_month") == month.key
        sent80 = same_month and config.get("alert80_sent", False)
        sent100 = same_month and config.get("alert100_sent", False)
        fired = policy.budget_alert(month.used_pt, month.budget_pt, sent80, sent100)
        lines = []
        if fired == 100:
            sent100 = True
            over = -month.remaining_pt
            lines.append(messages.ALERT_NEGATIVE.format(abs_remaining=fmt(over)) if over else messages.ALERT_100)
        elif fired == 80:
            sent80 = True
            lines.append(messages.ALERT_80.format(days_left=dates.days_left(now)))

        limit_alerts, limit_lines = self._limit_alerts(month, config, categories)
        lines += limit_lines

        if lines:
            self.store.merge(
                "state",
                "config",
                {
                    "alerts_sent_month": month.key,
                    "alert80_sent": sent80,
                    "alert100_sent": sent100,
                    "limit_alerts": json.dumps(limit_alerts, ensure_ascii=False),
                },
            )
        return "\n".join(lines)

    def _pool_alerts(self, pool, config, categories, now):
        """Once per split round: the base is what the pool held right after the latest split was applied.
        Category limits stay monthly."""
        base = config.get("pool_base_pt", 0)
        sent80, sent100 = config.get("pool_alert80", False), config.get("pool_alert100", False)
        fired = policy.budget_alert(base - pool.remaining_pt, base, sent80, sent100)
        lines = []
        if fired == 100:
            over = -pool.remaining_pt
            lines.append(messages.POOL_NEGATIVE.format(abs_remaining=fmt(over)) if over else messages.POOL_100)
        elif fired == 80:
            lines.append(messages.POOL_80.format(remaining=fmt(pool.remaining_pt)))
        limit_alerts, limit_lines = self._limit_alerts(self._month(now), config, categories)
        fields = {"pool_alert80": sent80 or fired == 80, "pool_alert100": sent100 or fired == 100} if fired else {}
        if limit_lines:
            fields["limit_alerts"] = json.dumps(limit_alerts, ensure_ascii=False)
        if fields:
            self.store.merge("state", "config", fields)
        return "\n".join(lines + limit_lines)

    def _limit_alerts(self, month, config, categories):
        lines = []
        limit_alerts = json.loads(config.get("limit_alerts", "{}"))
        all_nodes = taxonomy.load_nodes(self.store)
        seen_ids = set()
        for cat in categories:
            node = taxonomy.resolve_node(all_nodes, cat)
            if node:
                seen_ids.update(node.get("ancestors", [node["id"]]))
        for nid in sorted(seen_ids):
            node = all_nodes.get(nid)
            legacy_row = self.store.get("categories", policy.category_key(node["canonical"])) if node else None
            limit = (node.get("limit_pt") if node else None) or (legacy_row.get("limit_pt") if legacy_row else None)
            if not limit or limit_alerts.get(nid) == month.key:
                continue
            used = sum(
                policy.my_share(row)
                for row in month.free_rows
                if (row.get("category_id") and taxonomy.is_descendant(all_nodes, row["category_id"], nid))
                or policy.in_category(row.get("category", ""), policy.category_key(node["canonical"]))
            )
            if used > limit:
                limit_alerts[nid] = month.key
                lines.append(messages.CATEGORY_LIMIT.format(category=node["canonical"], used=fmt(used), limit=fmt(limit)))
        return limit_alerts, lines

    # Reference data

    @staticmethod
    def _missing_starter_accounts(existing):
        have = {row["RowKey"] for row in existing}
        has_default = any(row.get("is_default") for row in existing)
        return [
            (
                key,
                {
                    "name": name,
                    "type": kind,
                    "is_default": is_default and not has_default,
                    "opening_balance_pt": 0,
                    "archived": False,
                },
            )
            for key, name, kind, is_default in FIRST_ACCOUNTS
            if key not in have
        ]

    def _config(self, create=True):
        config = self.store.get("state", "config")
        if config:
            return config
        if not create:
            return {"monthly_budget_pt": self.settings.budget_default_pt}
        for key, fields in self._missing_starter_accounts(self.store.rows("accounts")):
            self.store.merge("accounts", key, fields)
        config = {"monthly_budget_pt": self.settings.budget_default_pt}
        self.store.merge("state", "config", config)
        return config

    def read_accounts(self):
        """Stored accounts, including unseeded starter defaults in memory until config is created."""
        rows = list(self.store.rows("accounts"))
        if self.store.get("state", "config") is None:
            for key, fields in self._missing_starter_accounts(rows):
                rows.append({"RowKey": key} | fields)
        return rows

    def investment_accounts(self):
        """Active accounts of type `investment`."""
        return [row for row in self.read_accounts() if row.get("type") == "investment" and not row.get("archived")]

    def default_investment_account(self):
        """Investment account used when background email/screenshot imports cannot prompt the owner."""
        active = self.investment_accounts()
        if len(active) == 1:
            return active[0]["RowKey"]
        keys = {row["RowKey"] for row in active}
        if "thndr" in keys:
            return "thndr"
        all_inv = [row["RowKey"] for row in self.read_accounts() if row.get("type") == "investment"]
        return active[0]["RowKey"] if active else (all_inv[0] if all_inv else "thndr")

    def resolve_investment_account(self, account=None):
        """Validate an explicit investment account or silently select the sole active one."""
        accounts = self.read_accounts()
        if account:
            match = next((row for row in accounts if row["RowKey"] == account), None)
            if not match or match.get("type") != "investment":
                raise ValueError("invalid investment account")
            return match["RowKey"]
        active = [row for row in accounts if row.get("type") == "investment" and not row.get("archived")]
        if len(active) == 1:
            return active[0]["RowKey"]
        raise ValueError("investment account must be chosen")

    def category_tree(self):
        """Every category path, deepest only, as the readers see the tree."""
        return policy.category_leaves(sorted(row["canonical"] for row in self.store.rows("categories") if row.get("canonical")))

    def all_categories(self):
        """Every stored category path (parents and leaves), sorted."""
        return sorted(row["canonical"] for row in self.store.rows("categories") if row.get("canonical"))

    def _labels(self, text=""):
        return {
            "categories": self.category_tree(),
            "goals": [row["name"] for row in self.store.rows("goals", "status eq 'active'")],
            "accounts": [row["name"] for row in self.read_accounts()],
            "people": [row["name"] for row in self.store.rows("people")],
            "examples": self.examples(text),
        }

    # Learning from the owner

    def _learned_data(self):
        learned = self._learned
        if not learned or time.monotonic() - learned[0] >= HABITS_SECONDS:
            learned = self._learned = (
                time.monotonic(),
                self.store.rows("lessons"),
                policy.habits(self.store.newest_transactions(HABIT_ROWS)),
            )
        return learned[1], learned[2]

    def examples(self, text, only_matching=False):
        """The corrections and habits most relevant to this text, as capped lines for a reader's prompt.
        Lessons and habits are read once per HABITS_SECONDS, so a message's SMS reader and parser share one read."""
        lessons, habits = self._learned_data()
        return policy.relevant_examples(text, lessons, habits, only_matching=only_matching)

    def forget_lesson(self, key):
        if self.store.get("lessons", key):
            self.store.delete("lessons", key)
        self._learned = None

    def bust_caches(self):
        """Clear per-instance caches after bulk changes or restore."""
        self._learned = None
        self.store.bust_cache()

    def wipe(self):
        """Clear all stored tables and reset in-memory caches to start fresh."""
        self.store.wipe()
        self._pending_restore = None
        self.bust_caches()

    # Backup and restore

    @staticmethod
    def _safe_notify(notify, text):
        try:
            notify(text)
        except Exception as err:  # noqa: BLE001
            log.error("backup alert failed: %s", type(err).__name__)

    def send_backup(self, now, send_document=None, send_text=None):
        """Create and deliver the v2 backup document; never fail silently."""
        deliver = send_document or self._send_document
        notify = send_text or self._send_text
        filename = f"falousi-backup-{dates.local_date(now)}.json.gz"
        from falousi import export

        try:
            data = export.dump(self.store, now=now)
            if len(data) > export.MAX_BACKUP_BYTES:
                log.warning("backup skipped: too large (%d bytes)", len(data))
                if notify:
                    self._safe_notify(notify, messages.BACKUP_TOO_LARGE)
                return {"ok": False, "file": filename, "bytes": len(data), "reason": "too_large", "reply": messages.BACKUP_TOO_LARGE}
            if not deliver:
                raise RuntimeError("NoBackupTransport")
            deliver(filename, data)
            return {"ok": True, "file": filename, "bytes": len(data), "reply": ""}
        except Exception as error:  # noqa: BLE001
            error_name = type(error).__name__
            log.error("backup failed: %s", error_name)
            reply = messages.BACKUP_FAILED.format(error=error_name)
            if notify:
                self._safe_notify(notify, reply)
            return {"ok": False, "file": filename, "bytes": 0, "error": error_name, "reply": reply}

    def is_empty_for_restore(self):
        """Whether storage holds no user data (ignoring Telegram idempotency claims and restore prompts)."""
        for table in PARTITIONS:
            if table == "state":
                has_data = self.store.has_rows(
                    "state",
                    lambda row: row["RowKey"] != "pending-restore" and not str(row["RowKey"]).startswith("msg-"),
                )
            else:
                has_data = self.store.has_rows(table)
            if has_data:
                return False
        return True

    def prepare_telegram_restore(self, file_id, raw, now):
        if not self.is_empty_for_restore():
            return None, messages.RESTORE_NOT_EMPTY
        from falousi import export

        try:
            parsed = export.parse_backup(raw)
        except export.BackupError:
            return None, messages.RESTORE_INVALID
        token = secrets.token_hex(8)
        self.store.put("state", "pending-restore", {"id": token, "file_id": file_id, "at": now.isoformat()})
        self._pending_restore = (token, raw)
        return token, messages.RESTORE_ASK.format(summary=messages.backup_summary(parsed["counts"]))

    def confirm_telegram_restore(self, token, fetch_file):
        row = self.store.get("state", "pending-restore")
        if not row or row.get("id") != token:
            return messages.RESTORE_EXPIRED
        file_id = row["file_id"]
        self.store.delete("state", "pending-restore")
        if not self.is_empty_for_restore():
            self._pending_restore = None
            return messages.RESTORE_NOT_EMPTY
        cached = self._pending_restore
        self._pending_restore = None
        raw = cached[1] if cached and cached[0] == token else fetch_file(file_id)
        from falousi import export

        try:
            restored = self.restore_backup(raw, force=True)
        except export.BackupError:
            return messages.RESTORE_INVALID
        return messages.RESTORE_DONE.format(summary=messages.backup_summary(restored["counts"]))

    def cancel_telegram_restore(self, token):
        row = self.store.get("state", "pending-restore")
        if row and row.get("id") == token:
            self.store.delete("state", "pending-restore")
        self._pending_restore = None
        return messages.RESTORE_CANCELLED

    def restore_backup(self, data, *, force=False):
        from falousi import export

        result = export.restore(self.store, data, force=force)
        self.bust_caches()
        return result

    def learn(self, before, fields, now):
        """The owner changed an entry's note, category or kind: remember it as a lesson. Agent edits never come here."""
        after = dict(before) | fields
        changed = {name for name in ("note", "category", "kind") if name in fields and policy.normalize(str(fields[name])) != policy.normalize(str(before.get(name) or ""))}
        note = (after.get("note") or "").strip()
        if not changed or not note or after.get("kind") not in policy.LEARN_KINDS:
            return
        was = (before.get("note") or "").strip() if "note" in changed else ""
        if not (was or after.get("category") or after["kind"] != "free"):
            return
        key = policy.normalize(was or note)[:100]
        if not key:
            return
        known = self.store.get("lessons", key) or {}
        lesson = {"note": note[:80], "was": was[:80], "category": after.get("category") or "", "kind": after["kind"]}
        self.store.merge("lessons", key, lesson | {"count": known.get("count", 0) + 1, "updated_utc": now.isoformat()})
        self._learned = None
        lessons = sorted(self.store.rows("lessons"), key=lambda row: row.get("updated_utc", ""), reverse=True)
        for row in lessons[LESSONS_MAX:]:
            self.store.delete("lessons", row["RowKey"])

    # Inbound SMS endpoint, smart matching, reimbursements, and proposals

    def sms_notify_mode(self):
        mode = (self._config(create=False).get("sms_notify") or "all").strip()
        return mode if mode in ("all", "confirm", "off") else "all"

    def save_bank_snapshot(self, balance_pt, *, card_last4="", day="", sms_time="", now=None):
        """Record latest bank SMS balance as a read-only footnote without touching account balances."""
        if balance_pt is None or balance_pt < 0:
            return
        self.store.merge(
            "state",
            "bank_snapshot",
            {
                "balance_pt": int(balance_pt),
                "card_last4": str(card_last4 or "")[:4],
                "date": day or "",
                "time": sms_time or "",
                "updated_utc": now.isoformat() if now else "",
            },
        )

    def _has_single_combined_cash_account(self):
        liquid = [
            a for a in self.read_accounts()
            if not a.get("archived") and a.get("type") in ("cash", "bank", "wallet")
        ]
        types = {a.get("type") for a in liquid}
        return len(liquid) <= 1 or not ({"cash", "bank"} <= types)

    def _recent_live_rows(self, day_str, days=5):
        ref_day = date.fromisoformat(day_str)
        low = (ref_day - timedelta(days=days)).isoformat()
        high = (ref_day + timedelta(days=days)).isoformat()
        return self.store.rows("transactions", f"deleted eq false and date ge '{low}' and date le '{high}'")

    def _find_sms_duplicate(self, sms_ref, raw_text, day_str):
        norm = policy.normalize(raw_text)
        for row in self._recent_live_rows(day_str, days=7):
            if sms_ref and row.get("sms_ref") == sms_ref:
                return row
            seen_text = row.get("sms_text") or row.get("raw_text") or ""
            if row.get("source") == "sms" and seen_text and policy.normalize(seen_text) == norm:
                return row
        return None

    def apply_proposal(self, key, now):
        row = self.store.get("proposals", key)
        if not row or row.get("status") != "open":
            return messages.PROPOSAL_GONE
        proposals.apply(self, row["type"], json.loads(row["payload"]), now)
        self.store.merge("proposals", key, {"status": "approved"})
        return messages.PROPOSAL_APPROVED

    def reject_proposal(self, key):
        row = self.store.get("proposals", key)
        if not row or row.get("status") != "open":
            return messages.PROPOSAL_GONE
        self.store.merge("proposals", key, {"status": "rejected"})
        return messages.PROPOSAL_REJECTED

    def commit_confirmed_sms(self, payload, now):
        entry = payload.get("entry")
        if not entry:
            raise ValueError("missing sms entry")
        rows, _ = self._save_items(entry, now)
        return rows[0] if rows else None

    def _merged_share_pt(self, target, new_amt):
        shares = policy.shares_of(target)
        if target["amount_pt"] == 0 and target.get("my_share_pt", 0) > 0 and any(s["pt"] < 0 for s in shares):
            return target["my_share_pt"]
        if shares:
            return max(0, new_amt - sum(s["pt"] for s in shares))
        return new_amt

    def merge_sms_match(self, target_key, sms_fields, now):
        """Merge bank SMS authority fields onto a manually logged entry (undoable)."""
        target = self.store.get("transactions", target_key)
        if not target or target.get("deleted"):
            raise ValueError("target not found")
        new_amt = int(sms_fields.get("amount_pt") or target["amount_pt"])
        patch = {
            "amount_pt": new_amt,
            "my_share_pt": self._merged_share_pt(target, new_amt),
            "sms_matched": True,
            "source": "sms",
            "sms_ref": sms_fields.get("sms_ref", ""),
            "sms_text": sms_fields.get("sms_text", ""),
        }
        if sms_fields.get("time") and not target.get("time"):
            patch["time"] = sms_fields["time"]
        if sms_fields.get("note") and not (target.get("note") or "").strip():
            patch["note"] = sms_fields["note"][:80]
        if sms_fields.get("category") and not (target.get("category") or "").strip():
            patch["category"] = self.category(sms_fields["category"])
            patch["category_source"] = "rule"
        if sms_fields.get("merchant") and not (target.get("merchant") or "").strip():
            patch["merchant"] = sms_fields["merchant"][:80]
            patch["merchant_key"] = sms_fields.get("merchant_key") or policy.merchant_key(sms_fields["merchant"])
        run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        Audit(self.store).write(run_id, "transactions", target_key, "merge", patch, now)
        return self.store.get("transactions", target_key)

    def _pick_sms_candidate(self, probe_row, cands):
        if not cands:
            return None
        if cands[0].get("confident"):
            return cands[0]["row"]
        if not self._match_sms_candidate:
            return None
        summary = [
            {"id": c["row"]["RowKey"], "amount": c["row"]["amount_pt"] / 100, "merchant": c["row"].get("merchant", ""), "note": c["row"].get("note", ""), "date": c["row"].get("date", "")}
            for c in cands[:5]
        ]
        incoming = {"amount": probe_row["amount_pt"] / 100, "merchant": probe_row.get("merchant", ""), "note": probe_row.get("note", ""), "date": probe_row.get("date", "")}
        guess = self._match_sms_candidate(incoming, summary)
        if isinstance(guess, dict) and guess.get("confidence") == "high" and guess.get("match_id"):
            return next((c["row"] for c in cands if c["row"]["RowKey"] == guess["match_id"]), None)
        return None

    def _try_reverse_sms_match(self, candidate_row, entry, *, receipt_json="", now=None):
        """When manual/voice/receipt is logged after a bank SMS, match and merge onto the SMS row."""
        cands = policy.sms_match_candidates(candidate_row, self._recent_live_rows(entry["date"], days=2))
        chosen = self._pick_sms_candidate(candidate_row, cands)
        if chosen is None:
            return None
        patch = {"sms_matched": True}
        if (candidate_row.get("note") or "").strip():
            patch["note"] = candidate_row["note"][:80]
        if (candidate_row.get("category") or "").strip() and (candidate_row.get("category_source") == "owner" or not chosen.get("category")):
            patch["category"] = candidate_row["category"]
            patch["category_source"] = candidate_row.get("category_source") or "owner"
        if (candidate_row.get("merchant") or "").strip() and not (chosen.get("merchant") or "").strip():
            patch["merchant"] = candidate_row["merchant"][:80]
            patch["merchant_key"] = candidate_row.get("merchant_key") or policy.merchant_key(candidate_row["merchant"])
        if receipt_json:
            patch["receipt"] = receipt_json
        run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        Audit(self.store).write(run_id, "transactions", chosen["RowKey"], "merge", patch, now)
        return self.store.get("transactions", chosen["RowKey"])

    def link_reimbursement(self, expense_key, transfer_key, person_name="", now=None):
        """Link an expense (free or fixed) with a reimbursing inbound transfer so net cost is zero."""
        exp, trf = self.store.get("transactions", expense_key), self.store.get("transactions", transfer_key)
        if not exp or exp.get("deleted") or not trf or trf.get("deleted"):
            raise ValueError("entry not found")
        if exp.get("kind") not in ("free", "fixed") or trf.get("kind") not in ("income", "from_person"):
            raise ValueError("kind invalid")
        person_key = self._person(str(person_name or trf.get("merchant") or trf.get("note") or "تعويض")[:40])
        run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        audit.write(run_id, "transactions", expense_key, "reimburse", {"my_share_pt": 0, "shares": json.dumps([{"person": person_key, "pt": exp["amount_pt"]}], ensure_ascii=False), "reimbursed_by": transfer_key}, now)
        audit.write(run_id, "transactions", transfer_key, "reimburse", {"kind": "from_person", "my_share_pt": 0, "shares": json.dumps([{"person": person_key, "pt": -trf["amount_pt"]}], ensure_ascii=False), "reimbursed_of": expense_key}, now)
        for waiting in proposals.open_splits(self.store, transfer_key):
            self.store.merge("proposals", waiting["RowKey"], {"status": "rejected"})
        return run_id, self.store.get("transactions", expense_key), self.store.get("transactions", transfer_key)

    def _check_reimbursement(self, saved_row, now):
        recent = self._recent_live_rows(saved_row["date"], days=3)
        cands = policy.reimbursement_candidates(saved_row, recent)
        if not cands:
            return None
        other = cands[0]["row"]
        exp_row, trf_row = (saved_row, other) if saved_row["kind"] in ("free", "fixed") else (other, saved_row)
        for waiting in proposals.open_splits(self.store, trf_row["RowKey"]):
            self.store.merge("proposals", waiting["RowKey"], {"status": "rejected"})
        person = (trf_row.get("merchant") or trf_row.get("note") or "").strip()[:40]
        payload = {
            "expense_id": exp_row["RowKey"],
            "transfer_id": trf_row["RowKey"],
            "amount_pt": exp_row["amount_pt"],
            "transfer_pt": trf_row["amount_pt"],
            "person": person,
            "expense_note": exp_row.get("note") or exp_row.get("merchant") or "",
            "transfer_note": trf_row.get("note") or person,
            "date": exp_row["date"],
        }
        reason = messages.SMS_REIMBURSE_PROMPT.format(
            in_amt=fmt(trf_row["amount_pt"]),
            person=person or "شخص",
            exp_note=payload["expense_note"] or "مصروف",
            exp_amt=fmt(exp_row["amount_pt"]),
        )
        pid = proposals.save(self.store, "sms_reimburse", payload, reason, "", now)
        return {"proposal_id": pid, "transfer_id": trf_row["RowKey"], "reason": reason}

    def _notify_sms(self, notify, text, reply_markup=None, *, is_confirm=False):
        if not notify:
            return
        mode = self.sms_notify_mode()
        if mode == "off" or (mode == "confirm" and not is_confirm):
            return
        try:
            notify(text, reply_markup=reply_markup)
        except TypeError:
            notify(text)

    def _build_sms_entry(self, result, text, fields, day, sms_time):
        kind, amount, account, to_account = fields["kind"], fields["amount_pt"], fields["account"], fields["to_account"]
        sms_desc = (getattr(result, "payee", None) or fields["note"] or "").strip()[:80]
        sms_merchant = sms_desc if kind in ("free", "refund", "fixed") else ""
        matched_m, _ = self._match_merchant(sms_merchant) if sms_merchant else (None, [])
        cat, m_kind, m_note = policy.resolve_merchant_defaults(matched_m, amount) if matched_m else ("", "", "")
        if matched_m and m_kind in ("free", "fixed") and kind == "free":
            kind = m_kind
        note_text = m_note[:80] if (matched_m and m_note) else (sms_desc or fields["note"])
        item_cat = "" if kind == "refund" else (cat or fields["category"])
        item = policy.new_item(
            amount,
            note_text,
            kind,
            category=item_cat,
            category_source="rule" if matched_m and cat else "",
            merchant=matched_m["name"] if matched_m else sms_merchant or sms_desc,
            merchant_key=matched_m["RowKey"] if matched_m else (policy.merchant_key(sms_desc) if sms_desc else ""),
            merchant_detail=(matched_m.get("store_type") or "") if matched_m else "",
            merchant_spoken=sms_desc,
            merchant_matched=bool(matched_m),
        )
        return {
            "action": "add" if kind in ("free", "refund", "fixed") else kind,
            "items": [item],
            "account": account,
            "to_account": to_account,
            "raw_text": text[:2000],
            "sms_text": text[:2000],
            "sms_ref": (getattr(result, "reference", None) or "").strip()[:80],
            "source": "sms",
            "channel": "ios",
            "message_id": (getattr(result, "reference", None) or uuid4().hex[:12]),
            "date": day,
            "time": sms_time,
        }

    def _propose_foreign_sms(self, entry, result, currency, notify, now):
        reason = messages.SMS_CONFIRM_PROMPT.format(
            amount=result.amount,
            currency=currency,
            merchant=entry["items"][0].get("merchant") or "جهة غير محددة",
        )
        pid = proposals.save(self.store, "sms_confirm", {"entry": entry, "currency": currency, "amount": result.amount}, reason, "", now)
        self._notify_sms(notify, reason, reply_markup=messages.proposal_buttons(pid), is_confirm=True)
        return {"ok": True, "status": "confirm", "proposal_id": pid}

    def _try_forward_sms_match(self, item, text, sms_ref, day, sms_time, notify, now):
        probe = {
            "amount_pt": item["amount_pt"],
            "date": day,
            "time": sms_time,
            "kind": item["kind"],
            "note": item["note"],
            "merchant": item.get("merchant", ""),
            "merchant_key": item.get("merchant_key", ""),
            "source": "sms",
        }
        cands = policy.sms_match_candidates(probe, self._recent_live_rows(day, days=2))
        if not cands or item["kind"] not in SPENDING_KINDS:
            return None
        sms_payload = {
            "amount_pt": item["amount_pt"],
            "note": item["note"],
            "category": item.get("category", ""),
            "merchant": item.get("merchant", ""),
            "merchant_key": item.get("merchant_key", ""),
            "sms_ref": sms_ref,
            "sms_text": text[:2000],
            "time": sms_time,
        }
        chosen = self._pick_sms_candidate(probe, cands)
        if chosen:
            updated = self.merge_sms_match(chosen["RowKey"], sms_payload, now)
            what = messages.what(updated["amount_pt"], updated.get("note") or updated.get("merchant") or "")
            self._notify_sms(notify, messages.SMS_MATCHED_NOTE.format(what=what), is_confirm=False)
            return {"ok": True, "status": "matched", "entry_id": chosen["RowKey"]}
        c_row = cands[0]["row"]
        reason = messages.SMS_MATCH_PROMPT.format(
            sms_amt=fmt(item["amount_pt"]),
            merchant=item.get("merchant") or item["note"] or "عملية",
            old_note=c_row.get("note") or c_row.get("merchant") or "",
            old_amt=fmt(c_row["amount_pt"]),
        )
        pid = proposals.save(self.store, "sms_match", {"target_id": c_row["RowKey"], "sms": sms_payload, "target_note": c_row.get("note", ""), "target_amt_pt": c_row["amount_pt"], "sms_amt_pt": item["amount_pt"]}, reason, "", now)
        self._notify_sms(notify, reason, reply_markup=messages.proposal_buttons(pid), is_confirm=True)
        return {"ok": True, "status": "match_proposed", "proposal_id": pid}

    def _finish_sms_log(self, entry, notify, now):
        rows, _ = self._save_items(entry, now)
        saved_row = rows[0] if rows else None
        if entry.get("_reimburse_proposal"):
            rp = entry["_reimburse_proposal"]
            self._notify_sms(notify, rp["reason"], reply_markup=messages.proposal_buttons(rp["proposal_id"]), is_confirm=True)
            return {"ok": True, "status": "reimburse_proposed", "entry_id": saved_row["RowKey"], "proposal_id": rp["proposal_id"]}
        if saved_row:
            what = messages.what(saved_row["amount_pt"], saved_row.get("note") or saved_row.get("merchant") or "")
            self._notify_sms(notify, messages.SMS_LOGGED_NOTE.format(what=what), is_confirm=False)
        return {"ok": True, "status": "logged", "entry_id": saved_row["RowKey"] if saved_row else ""}

    def ingest_sms(self, text, *, sender="", received_at="", read_sms=None, notify=None, now=None):
        """Structured iOS Shortcut / webhook SMS pipeline with dedupe, snapshots, smart matching & reimbursement."""
        result = read_sms(text) if (read_sms and text) else None
        if not result or result.kind != "money" or not result.amount:
            return {"ok": True, "status": "ignored"}
        today = date.fromisoformat(dates.local_date(now))
        day = policy.sms_date(result.day, result.month, result.year, today)
        sms_time = getattr(result, "time", None) or dates.local_time(now.isoformat())
        sms_ref = (getattr(result, "reference", None) or "").strip()[:80]
        if result.balance is not None and result.balance >= 0:
            self.save_bank_snapshot(to_pt(result.balance), card_last4=getattr(result, "card_last4", "") or "", day=day, sms_time=sms_time, now=now)
        if self._find_sms_duplicate(sms_ref, text, day):
            return {"ok": True, "status": "duplicate"}
        if getattr(result, "kind_hint", None) == "atm_withdrawal" and self._has_single_combined_cash_account():
            return {"ok": True, "status": "balance_only"}
        fields = self.sms_fields(result)
        if isinstance(fields, str):
            return {"ok": True, "status": "ignored"}
        entry = self._build_sms_entry(result, text, fields, day, sms_time)
        currency = getattr(result, "currency", "EGP") or "EGP"
        if currency != "EGP":
            return self._propose_foreign_sms(entry, result, currency, notify, now)
        matched = self._try_forward_sms_match(entry["items"][0], text, sms_ref, day, sms_time, notify, now)
        return matched or self._finish_sms_log(entry, notify, now)
