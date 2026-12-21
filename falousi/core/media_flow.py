"""Screenshots, receipts, voice quota limits, and Telegram SMS intake."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from falousi import planner, trace
from falousi.core.shared import (
    MAX_SPENDING_PT,
    SMS_KINDS,
    _CoreBase,
    _holding_fields,
)
from falousi.domain import dates, messages, policy
from falousi.domain.money import to_pt


class MediaFlowMixin(_CoreBase):
    """Handle screenshot/receipt parsing, voice quota tracking, and Telegram SMS intake."""

    def handle_screenshot(self, result: Any, channel: str, message_id: Any, now: datetime) -> str:
        """Save a read screenshot when close to last known values, else ask confirmation."""
        return self._around_pending(
            now, lambda: self._read_screenshot(result, channel, str(message_id), now)
        )

    def _read_screenshot(self, result: Any, channel: str, message_id: str, now: datetime) -> str:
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
        close = all(
            policy.within_a_fifth(value["value_pt"], known.get((inv_acc, value["ticker"])))
            for value in values
        )
        from falousi import readers

        adds_up = all(readers.holding_adds_up(row) for row in result.holdings)
        entry = origin | {"action": "screenshot", "values": values}
        if close and adds_up and result.confidence != "low":
            return self._commit(entry, now)
        return self._ask(entry, now)

    def _receipt_account(self, result: Any) -> str:
        accounts = [row for row in self.read_accounts() if not row.get("archived")]
        stated = policy.normalize(getattr(result, "receipt_account", None) or "")
        if stated:
            for row in accounts:
                if (
                    policy.normalize(row["name"]) == stated
                    or policy.normalize(row["RowKey"]) == stated
                ):
                    return row["RowKey"]
        payment = (getattr(result, "receipt_payment", None) or "").lower()
        if any(word in payment for word in ("نقد", "كاش", "cash")):
            cash = [row["RowKey"] for row in accounts if row.get("type") == "cash"]
            if len(cash) == 1:
                return cash[0]
        if any(
            word in payment
            for word in ("visa", "master", "meeza", "card", "فيزا", "ماستر", "بطاق", "كارت")
        ):
            banks = [row["RowKey"] for row in accounts if row.get("type") == "bank"]
            if len(banks) == 1:
                return banks[0]
        return self.default_account()

    def _read_receipt(self, result: Any, origin: dict[str, Any], now: datetime) -> str:
        """Save clear receipt or attach it to a matching SMS-logged entry."""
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
        m_key = (
            matched_merchant["RowKey"]
            if matched_merchant
            else (
                policy.merchant_key(merchant)
                if merchant and merchant != messages.SCREENSHOT_NOTE
                else ""
            )
        )
        merchant_detail = (
            (
                matched_merchant.get("store_type")
                or (matched_merchant.get("category") or "").split(policy.CATEGORY_SEP)[-1]
            )
            if matched_merchant
            else (getattr(result, "receipt_store_type", None) or "")
        )
        receipt = json.dumps(policy.receipt_fields(result, canonical_merchant), ensure_ascii=False)
        logged = [
            row
            for row in self._same_amount(total, day)
            if row.get("source") == "sms" and not row.get("receipt")
        ]
        resolved_cat = (
            policy.resolve_explicit_merchant_rule(matched_merchant, total)[0]
            if matched_merchant
            else ""
        )
        category = resolved_cat or result.receipt_category or ""
        cat_src = "rule" if matched_merchant and resolved_cat else ""
        rule_meta = self._merchant_rule_fields(
            matched_merchant, cat_applied=bool(cat_src), note_applied=False, kind_applied=False
        )
        if matched_merchant and resolved_cat:
            trace.decision(
                "receipt_merchant_rule",
                {"merchant": canonical_merchant, "amount_pt": total},
                {"category": resolved_cat},
                matched=True,
                category=resolved_cat,
            )
        trace.decision(
            "receipt_sms_attach",
            {"amount_pt": total, "day": day},
            {"sms_row": logged[0]["RowKey"]} if logged else None,
            matched=bool(logged),
        )
        if logged:
            row = logged[0]
            fields: dict[str, Any] = {"receipt": receipt, "note": note}
            if m_key:
                fields["merchant"] = canonical_merchant
                fields["merchant_key"] = m_key
                fields["merchant_id"] = matched_merchant["RowKey"] if matched_merchant else ""
            if rt:
                fields["time"] = rt
            if category:
                fields["category"] = self.category(category)
                fields |= rule_meta
            with trace.system_writes():
                self.store.merge("transactions", row["RowKey"], fields)
                self.record_merchant(
                    json.loads(receipt),
                    row["date"],
                    category=fields.get("category") or row.get("category") or "",
                    spoken=merchant,
                    category_source=fields.get("category_source")
                    or row.get("category_source")
                    or "",
                )
            self._remember_receipt(row["RowKey"], now)
            return messages.RECEIPT_ATTACHED.format(what=messages.what(total, note))
        item = policy.new_item(
            total,
            note,
            "free",
            category=category,
            merchant=canonical_merchant
            if merchant and merchant != messages.SCREENSHOT_NOTE
            else "",
            merchant_key=m_key,
            merchant_id=matched_merchant["RowKey"] if matched_merchant else "",
            merchant_detail=merchant_detail,
            merchant_spoken=merchant,
            merchant_matched=bool(matched_merchant),
            **rule_meta,
        )
        entry = origin | {
            "action": "add",
            "items": [item],
            "account": self._receipt_account(result),
            "to_account": "",
            "date": day,
            "time": rt,
            "receipt": receipt,
        }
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

    def _remember_receipt(self, row_key: str, now: datetime) -> None:
        self.store.merge("state", "last-receipt", {"row": row_key, "at": now.isoformat()})

    def handle_sms(
        self, result: Any, text: str, channel: str, message_id: Any, now: datetime
    ) -> str:
        """A bank or wallet SMS saves without asking unless duplicate or possibly misread."""
        return self._around_pending(
            now, lambda: self._read_sms(result, text, channel, str(message_id), now)
        )

    def sms_fields(self, result: Any) -> dict[str, Any] | str:
        """Entry fields a read SMS represents, or a reply string explaining why ignored."""
        kind = (
            "refund"
            if (result.kind == "money" and getattr(result, "refund", False))
            else SMS_KINDS.get(result.direction)
        )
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

    def _read_sms(
        self, result: Any, text: str, channel: str, message_id: str, now: datetime
    ) -> str:
        fields = self.sms_fields(result)
        if isinstance(fields, str):
            return fields
        kind = fields["kind"]
        amount = fields["amount_pt"]
        account = fields["account"]
        to_account = fields["to_account"]
        sms_merchant = fields["note"] if kind in ("free", "refund") else ""
        matched_m, _cands = self._match_merchant(sms_merchant) if sms_merchant else (None, [])
        cat, m_kind, m_note = (
            policy.resolve_merchant_defaults(matched_m, amount) if matched_m else ("", "", "")
        )
        orig_kind = kind
        if matched_m and m_kind in ("free", "fixed") and kind == "free":
            kind = m_kind
        note_text = m_note[:80] if (matched_m and m_note) else fields["note"]
        raw_note = (
            fields["note"] if (matched_m and m_note and m_note[:80] != fields["note"]) else ""
        )
        item_cat = "" if kind == "refund" else (cat or fields["category"])
        rule_meta = self._merchant_rule_fields(
            matched_m,
            cat_applied=bool(matched_m and cat and kind != "refund"),
            note_applied=bool(matched_m and m_note and m_note[:80] != fields["note"]),
            kind_applied=bool(
                matched_m
                and m_kind in ("free", "fixed")
                and orig_kind == "free"
                and m_kind != orig_kind
            ),
        )
        item = policy.new_item(
            amount,
            note_text,
            kind,
            raw_note=raw_note,
            category=item_cat,
            merchant=matched_m["name"] if matched_m else sms_merchant,
            merchant_key=(
                matched_m["RowKey"]
                if matched_m
                else (policy.merchant_key(sms_merchant) if sms_merchant else "")
            ),
            merchant_id=matched_m["RowKey"] if matched_m else "",
            merchant_detail=(
                (
                    matched_m.get("store_type")
                    or (matched_m.get("category") or "").split(policy.CATEGORY_SEP)[-1]
                )
                if matched_m
                else ""
            ),
            merchant_spoken=sms_merchant,
            merchant_matched=bool(matched_m),
            **rule_meta,
        )
        today = date.fromisoformat(dates.local_date(now))
        entry: dict[str, Any] = {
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
            entry["duplicate"] = {
                "earlier": messages.what(amount, earlier["note"]),
                "date": earlier["date"],
            }
            return self._ask(entry, now)
        misread = not policy.amounts_match_digits(text, [amount]) or not policy.digit_amounts(text)
        if (
            misread
            or result.confidence == "low"
            or (kind in ("free", "refund") and amount > MAX_SPENDING_PT)
        ):
            return self._ask(entry, now)
        return messages.join(messages.SMS_FROM, self._commit(entry, now))

    def _same_amount(self, amount_pt: int, day: str) -> list[dict[str, Any]]:
        """Live entries of this amount dated within +-1 day."""
        stated = date.fromisoformat(day)
        low, high = (stated + timedelta(days=offset) for offset in (-1, 1))
        where = (
            f"deleted eq false and amount_pt eq {amount_pt} "
            f"and date ge '{low}' and date le '{high}'"
        )
        return self.store.rows("transactions", where)

    def voice_refusal(self, seconds: int, now: datetime) -> str | None:
        """Reply refusing this voice note, or None after recording its quota usage."""
        if seconds > self.settings.max_voice_seconds:
            return messages.VOICE_TOO_LONG.format(n=self.settings.max_voice_seconds)
        row = f"usage-{dates.local_date(now)}"
        usage = self.store.get("state", row) or {}
        if usage.get("voice_count", 0) >= self.settings.daily_voice_limit:
            return messages.DAILY_LIMIT
        self.store.merge(
            "state",
            row,
            {
                "voice_count": usage.get("voice_count", 0) + 1,
                "voice_seconds": usage.get("voice_seconds", 0) + seconds,
            },
        )
        return None
