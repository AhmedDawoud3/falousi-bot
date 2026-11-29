"""Pending confirmations, amount answers, balance checks, spoken trades, and last-entry edits."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from falousi.core.shared import (
    MAX_SPENDING_PT,
    PENDING_MINUTES,
    SPENDING_KINDS,
    _CoreBase,
    _involves_people,
    _pending_what,
    _question,
)
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt, to_pt


class PendingFlowMixin(_CoreBase):
    """Manage confirmation state transitions, commits, balance checks, and corrections."""

    def _live_pending(self, now: datetime) -> tuple[str, dict[str, Any] | None]:
        """The waiting entry, or a notice that it expired."""
        entry = self._pending()
        if entry and datetime.fromisoformat(entry["expires_at"]) <= now:
            self.store.delete("state", "pending")
            return messages.EXPIRED.format(what=_pending_what(entry)), None
        return "", entry

    def _around_pending(self, now: datetime, reply: Any) -> str:
        """A reply with any expired question notice before and active reminder after."""
        lead, pending = self._live_pending(now)
        return messages.join(lead, reply(), self._reminder(pending))

    def _pending(self) -> dict[str, Any] | None:
        row = self.store.get("state", "pending")
        return json.loads(row["data"]) if row else None

    def _ask(self, entry: dict[str, Any], now: datetime) -> str:
        """One entry waits at a time; a new question replaces the old one."""
        self._config()
        replaced = self._pending()
        entry["expires_at"] = (now + timedelta(minutes=PENDING_MINUTES)).isoformat()
        self.store.put("state", "pending", {"data": json.dumps(entry, ensure_ascii=False)})
        notice = messages.CANCELLED.format(what=_pending_what(replaced)) if replaced else ""
        return messages.join(notice, _question(entry))

    def _reminder(self, pending: dict[str, Any] | None) -> str:
        current = self._pending() if pending else None
        if current and pending and current["message_id"] == pending["message_id"]:
            return messages.REMINDER.format(what=_pending_what(pending))
        return ""

    def pending_question(self, now: datetime) -> str:
        entry = self._pending()
        if not entry or datetime.fromisoformat(entry["expires_at"]) <= now:
            return ""
        return _question(entry)

    def pending_choices(self, now: datetime) -> list[str]:
        """Return candidate choices when active pending is an ambiguous merchant or friend."""
        entry = self._pending()
        if not entry or datetime.fromisoformat(entry["expires_at"]) <= now:
            return []
        if entry.get("action") == "merchant":
            return [c["name"] for c in (entry.get("merchant_choices") or []) if c.get("name")]
        if entry.get("action") == "friend":
            return [c["label"] for c in (entry.get("friend_choices") or []) if c.get("label")]
        return []

    def pending_question_meta(
        self, now: datetime, reply: str = "", text: str = ""
    ) -> dict[str, Any] | None:
        """Return structured metadata for an active pending prompt or NO_AMOUNT reply."""
        entry = self._pending()
        if entry and datetime.fromisoformat(entry["expires_at"]) > now:
            action = entry.get("action")
            if action in ("merchant", "friend"):
                raw = entry.get(f"{action}_choices") or []
                key = "name" if action == "merchant" else "label"
                return {
                    "type": action,
                    "choices": [c[key] for c in raw if c.get(key)],
                    "has_pending": True,
                }
            items = entry.get("items") or []
            if entry.get("action") not in ("trade", "screenshot") and any(
                item.get("amount_pt") is None for item in items
            ):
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

    def note_pending_message(self, message_id: Any) -> None:
        """Record a Telegram message id that displayed the current confirmation prompt."""
        pending = self._pending() if message_id else None
        if not pending:
            return
        ids = pending.setdefault("ask_message_ids", [])
        if message_id not in ids:
            ids.append(message_id)
            pending["ask_message_ids"] = ids[-20:]
            self.store.put("state", "pending", {"data": json.dumps(pending, ensure_ascii=False)})

    def confirm_pending_reaction(self, message_id: Any, now: datetime) -> str:
        """Confirm a waiting entry when the owner adds an emoji reaction to its prompt message."""
        pending = self._pending()
        if not pending or message_id not in pending.get("ask_message_ids", []):
            return ""
        if not self.store.claim("react", message_id):
            return ""
        lead, live = self._live_pending(now)
        if not live:
            return lead
        if live.get("action") in ("merchant", "friend") or (
            live.get("action") not in ("trade", "screenshot")
            and any(item.get("amount_pt") is None for item in live.get("items", []))
        ):
            return messages.join(lead, _question(live))
        self.store.delete("state", "pending")
        return messages.join(lead, self._commit(live, now))

    def _answer_with_amount(
        self, pending: dict[str, Any], parsed: Any, suspect: bool, now: datetime
    ) -> str | None:
        """A bare amount or spoken correction answers a pending question."""
        said = parsed.items[0] if len(parsed.items) == 1 else None
        if (
            not said
            or said.amount is None
            or not (parsed.intent == "correct_last" or (parsed.intent == "add" and not said.note))
        ):
            return None
        items = pending.get("items", [])
        amount = to_pt(said.amount)
        replaceable = (
            pending["action"] not in ("balance", "screenshot")
            and len(items) == 1
            and not _involves_people(items)
        )
        if (
            suspect
            or not replaceable
            or (items[0]["kind"] in SPENDING_KINDS and amount > MAX_SPENDING_PT)
        ):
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
                    raw_unit = Decimal(amount) / Decimal(str(qty))
                    lines[0]["unit_pt"] = int(raw_unit.quantize(Decimal(1), rounding=ROUND_HALF_UP))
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

    def _commit(self, entry: dict[str, Any], now: datetime) -> str:
        self._config()
        if entry["action"] == "trade":
            return self._save_trade(entry, now)
        if entry["action"] == "screenshot":
            inv_acc = self.default_investment_account()
            for value in entry["values"]:
                extras = {
                    name: amount
                    for name, amount in value.items()
                    if name not in ("ticker", "value_pt")
                }
                self.save_valuation(
                    inv_acc,
                    value["ticker"],
                    value["value_pt"],
                    entry["date"],
                    "screenshot",
                    now,
                    **extras,
                )
            return messages.SCREENSHOT_SAVED
        rows, balances = self._save_items(entry, now)
        if balances is not None:
            return self._saved_people_reply(entry, rows, balances, now)
        return self._saved_reply(rows, entry["action"], now, items=entry["items"])

    def _balance_check(self, parsed: Any, origin: dict[str, Any], now: datetime) -> str:
        if len(parsed.items) != 1:
            return messages.NO_AMOUNT
        stated = to_pt(parsed.items[0].amount)
        rows = self.read_accounts()
        by_name = {account["name"]: account for account in rows}
        balances = policy.account_balances(
            rows, self.store.rows("transactions", "deleted eq false")
        )
        if parsed.account in by_name:
            expected = balances[by_name[parsed.account]["RowKey"]]
        else:
            expected = sum(balances[row["RowKey"]] for row in rows if row["type"] != "investment")
        gap = expected - stated
        if not gap:
            return messages.BALANCE_MATCHES.format(stated=fmt(stated))
        item = policy.new_item(
            abs(gap),
            messages.UNLOGGED_NOTE if gap > 0 else messages.SURPLUS_NOTE,
            "free" if gap > 0 else "income",
        )
        guess = ""
        if gap > 0 and self.guess:
            month_rows = self._month_rows(dates.current_month(now))
            guess = self.guess(
                [row["note"] for row in month_rows if row["kind"] == "free" and row["note"]],
                fmt(gap),
            )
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

    def _ask_trade(self, parsed: Any, origin: dict[str, Any], now: datetime) -> str:
        """Spoken trades are unreliable input, so they always wait for confirmation."""
        trade = parsed.trade
        fields = {
            "side": trade.side,
            "ticker": trade.ticker,
            "quantity": trade.quantity,
            "price_pt": to_pt(trade.price),
        }
        return self._ask(origin | {"action": "trade", "trade": fields}, now)

    def _correct_last(self, parsed: Any, suspect: bool, now: datetime) -> str:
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
        corrected = messages.CORRECTED.format(
            what=messages.what(amount, note), remaining=fmt(month.remaining_pt)
        )
        return messages.join(corrected, self._alerts(month, [rows[0]["category"]], now))
