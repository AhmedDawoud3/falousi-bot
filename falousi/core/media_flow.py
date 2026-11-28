"""Screenshots, receipts, voice limits, SMS ingestion, matching, and reimbursements."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any
from uuid import uuid4

from falousi import planner, proposals
from falousi.core.shared import (
    MAX_SPENDING_PT,
    SMS_KINDS,
    SPENDING_KINDS,
    _CoreBase,
    _holding_fields,
)
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt, to_pt
from falousi.storage.audit import Audit
from falousi.storage.store import time_key


class MediaFlowMixin(_CoreBase):
    """Handle screenshot/receipt intake, SMS parsing & matching, voice quotas, and proposals."""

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
        if logged:
            row = logged[0]
            fields: dict[str, Any] = {"receipt": receipt, "note": note}
            if m_key:
                fields["merchant"] = canonical_merchant
                fields["merchant_key"] = m_key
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
            merchant=canonical_merchant
            if merchant and merchant != messages.SCREENSHOT_NOTE
            else "",
            merchant_key=m_key,
            merchant_detail=merchant_detail,
            merchant_spoken=merchant,
            merchant_matched=bool(matched_merchant),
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
            merchant_key=(
                matched_m["RowKey"]
                if matched_m
                else (policy.merchant_key(sms_merchant) if sms_merchant else "")
            ),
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

    def sms_notify_mode(self) -> str:
        mode = (self._config(create=False).get("sms_notify") or "all").strip()
        return mode if mode in ("all", "confirm", "off") else "all"

    def save_bank_snapshot(
        self,
        balance_pt: int | None,
        *,
        card_last4: str = "",
        day: str = "",
        sms_time: str = "",
        now: datetime | None = None,
    ) -> None:
        """Record latest bank SMS balance as a read-only footnote."""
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

    def _has_single_combined_cash_account(self) -> bool:
        liquid = [
            a
            for a in self.read_accounts()
            if not a.get("archived") and a.get("type") in ("cash", "bank", "wallet")
        ]
        types = {a.get("type") for a in liquid}
        return len(liquid) <= 1 or not ({"cash", "bank"} <= types)

    def _recent_live_rows(self, day_str: str, days: int = 5) -> list[dict[str, Any]]:
        ref_day = date.fromisoformat(day_str)
        low = (ref_day - timedelta(days=days)).isoformat()
        high = (ref_day + timedelta(days=days)).isoformat()
        return self.store.rows(
            "transactions", f"deleted eq false and date ge '{low}' and date le '{high}'"
        )

    def _find_sms_duplicate(
        self, sms_ref: str, raw_text: str, day_str: str
    ) -> dict[str, Any] | None:
        norm = policy.normalize(raw_text)
        for row in self._recent_live_rows(day_str, days=7):
            if sms_ref and row.get("sms_ref") == sms_ref:
                return row
            seen_text = row.get("sms_text") or row.get("raw_text") or ""
            if row.get("source") == "sms" and seen_text and policy.normalize(seen_text) == norm:
                return row
        return None

    def apply_proposal(self, key: str, now: datetime) -> str:
        row = self.store.get("proposals", key)
        if not row or row.get("status") != "open":
            return messages.PROPOSAL_GONE
        proposals.apply(self, row["type"], json.loads(row["payload"]), now)
        self.store.merge("proposals", key, {"status": "approved"})
        return messages.PROPOSAL_APPROVED

    def reject_proposal(self, key: str) -> str:
        row = self.store.get("proposals", key)
        if not row or row.get("status") != "open":
            return messages.PROPOSAL_GONE
        self.store.merge("proposals", key, {"status": "rejected"})
        return messages.PROPOSAL_REJECTED

    def commit_confirmed_sms(self, payload: dict[str, Any], now: datetime) -> dict[str, Any] | None:
        entry = payload.get("entry")
        if not entry:
            raise ValueError("missing sms entry")
        rows, _ = self._save_items(entry, now)
        return rows[0] if rows else None

    @staticmethod
    def _merged_share_pt(target: dict[str, Any], new_amt: int) -> int:
        shares = policy.shares_of(target)
        if (
            target["amount_pt"] == 0
            and target.get("my_share_pt", 0) > 0
            and any(s["pt"] < 0 for s in shares)
        ):
            return target["my_share_pt"]
        if shares:
            return max(0, new_amt - sum(s["pt"] for s in shares))
        return new_amt

    def merge_sms_match(
        self, target_key: str, sms_fields: dict[str, Any], now: datetime | None = None
    ) -> dict[str, Any]:
        """Merge bank SMS authority fields onto a manually logged entry (undoable)."""
        eff_now = now or datetime.now(dates.TZ)
        target = self.store.get("transactions", target_key)
        if not target or target.get("deleted"):
            raise ValueError("target not found")
        new_amt = int(sms_fields.get("amount_pt") or target["amount_pt"])
        patch: dict[str, Any] = {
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
            patch["merchant_key"] = sms_fields.get("merchant_key") or policy.merchant_key(
                sms_fields["merchant"]
            )
        run_id = time_key(dates.epoch_ms(eff_now), uuid4().hex[:8])
        Audit(self.store).write(run_id, "transactions", target_key, "merge", patch, eff_now)
        return self.store.get("transactions", target_key) or target

    def _pick_sms_candidate(
        self, probe_row: dict[str, Any], cands: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        if not cands:
            return None
        if cands[0].get("confident"):
            return cands[0]["row"]
        if not self._match_sms_candidate:
            return None
        summary = [
            {
                "id": c["row"]["RowKey"],
                "amount": c["row"]["amount_pt"] / 100,
                "merchant": c["row"].get("merchant", ""),
                "note": c["row"].get("note", ""),
                "date": c["row"].get("date", ""),
            }
            for c in cands[:5]
        ]
        incoming = {
            "amount": probe_row["amount_pt"] / 100,
            "merchant": probe_row.get("merchant", ""),
            "note": probe_row.get("note", ""),
            "date": probe_row.get("date", ""),
        }
        guess = self._match_sms_candidate(incoming, summary)
        if isinstance(guess, dict) and guess.get("confidence") == "high" and guess.get("match_id"):
            return next((c["row"] for c in cands if c["row"]["RowKey"] == guess["match_id"]), None)
        return None

    def _try_reverse_sms_match(
        self,
        candidate_row: dict[str, Any],
        entry: dict[str, Any],
        *,
        receipt_json: str = "",
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        """When manual/voice/receipt is logged after a bank SMS, merge onto the SMS row."""
        cands = policy.sms_match_candidates(
            candidate_row, self._recent_live_rows(entry["date"], days=2)
        )
        chosen = self._pick_sms_candidate(candidate_row, cands)
        if chosen is None:
            return None
        patch: dict[str, Any] = {"sms_matched": True}
        if (candidate_row.get("note") or "").strip():
            patch["note"] = candidate_row["note"][:80]
        if (candidate_row.get("category") or "").strip() and (
            candidate_row.get("category_source") == "owner" or not chosen.get("category")
        ):
            patch["category"] = candidate_row["category"]
            patch["category_source"] = candidate_row.get("category_source") or "owner"
        if (candidate_row.get("merchant") or "").strip() and not (
            chosen.get("merchant") or ""
        ).strip():
            patch["merchant"] = candidate_row["merchant"][:80]
            patch["merchant_key"] = candidate_row.get("merchant_key") or policy.merchant_key(
                candidate_row["merchant"]
            )
        if receipt_json:
            patch["receipt"] = receipt_json
        eff_now = now or datetime.now(dates.TZ)
        run_id = time_key(dates.epoch_ms(eff_now), uuid4().hex[:8])
        Audit(self.store).write(run_id, "transactions", chosen["RowKey"], "merge", patch, eff_now)
        return self.store.get("transactions", chosen["RowKey"])

    def link_reimbursement(
        self,
        expense_key: str,
        transfer_key: str,
        person_name: str = "",
        now: datetime | None = None,
    ) -> tuple[str, dict[str, Any] | None, dict[str, Any] | None]:
        """Link an expense (free or fixed) with an inbound reimbursement so net cost is zero."""
        exp = self.store.get("transactions", expense_key)
        trf = self.store.get("transactions", transfer_key)
        if not exp or exp.get("deleted") or not trf or trf.get("deleted"):
            raise ValueError("entry not found")
        if exp.get("kind") not in ("free", "fixed") or trf.get("kind") not in (
            "income",
            "from_person",
        ):
            raise ValueError("kind invalid")
        person_key = self._person(
            str(person_name or trf.get("merchant") or trf.get("note") or "تعويض")[:40]
        )
        eff_now = now or datetime.now(dates.TZ)
        run_id = time_key(dates.epoch_ms(eff_now), uuid4().hex[:8])
        audit = Audit(self.store)
        audit.write(
            run_id,
            "transactions",
            expense_key,
            "reimburse",
            {
                "my_share_pt": 0,
                "shares": json.dumps(
                    [{"person": person_key, "pt": exp["amount_pt"]}], ensure_ascii=False
                ),
                "reimbursed_by": transfer_key,
            },
            eff_now,
        )
        audit.write(
            run_id,
            "transactions",
            transfer_key,
            "reimburse",
            {
                "kind": "from_person",
                "my_share_pt": 0,
                "shares": json.dumps(
                    [{"person": person_key, "pt": -trf["amount_pt"]}], ensure_ascii=False
                ),
                "reimbursed_of": expense_key,
            },
            eff_now,
        )
        for waiting in proposals.open_splits(self.store, transfer_key):
            self.store.merge("proposals", waiting["RowKey"], {"status": "rejected"})
        return (
            run_id,
            self.store.get("transactions", expense_key),
            self.store.get("transactions", transfer_key),
        )

    def _check_reimbursement(
        self, saved_row: dict[str, Any], now: datetime
    ) -> dict[str, Any] | None:
        recent = self._recent_live_rows(saved_row["date"], days=3)
        cands = policy.reimbursement_candidates(saved_row, recent)
        if not cands:
            return None
        other = cands[0]["row"]
        exp_row, trf_row = (
            (saved_row, other) if saved_row["kind"] in ("free", "fixed") else (other, saved_row)
        )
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

    def _notify_sms(
        self, notify: Any, text: str, reply_markup: Any = None, *, is_confirm: bool = False
    ) -> None:
        if not notify:
            return
        mode = self.sms_notify_mode()
        if mode == "off" or (mode == "confirm" and not is_confirm):
            return
        try:
            notify(text, reply_markup=reply_markup)
        except TypeError:
            notify(text)

    def _build_sms_entry(
        self, result: Any, text: str, fields: dict[str, Any], day: str, sms_time: str
    ) -> dict[str, Any]:
        kind = fields["kind"]
        amount = fields["amount_pt"]
        account = fields["account"]
        to_account = fields["to_account"]
        sms_desc = (getattr(result, "payee", None) or fields["note"] or "").strip()[:80]
        sms_merchant = sms_desc if kind in ("free", "refund", "fixed") else ""
        matched_m, _ = self._match_merchant(sms_merchant) if sms_merchant else (None, [])
        cat, m_kind, m_note = (
            policy.resolve_merchant_defaults(matched_m, amount) if matched_m else ("", "", "")
        )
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
            merchant_key=(
                matched_m["RowKey"]
                if matched_m
                else (policy.merchant_key(sms_desc) if sms_desc else "")
            ),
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

    def _propose_foreign_sms(
        self,
        entry: dict[str, Any],
        result: Any,
        currency: str,
        notify: Any,
        now: datetime,
    ) -> dict[str, Any]:
        reason = messages.SMS_CONFIRM_PROMPT.format(
            amount=result.amount,
            currency=currency,
            merchant=entry["items"][0].get("merchant") or "جهة غير محددة",
        )
        pid = proposals.save(
            self.store,
            "sms_confirm",
            {"entry": entry, "currency": currency, "amount": result.amount},
            reason,
            "",
            now,
        )
        self._notify_sms(
            notify, reason, reply_markup=messages.proposal_buttons(pid), is_confirm=True
        )
        return {"ok": True, "status": "confirm", "proposal_id": pid}

    def _try_forward_sms_match(
        self,
        item: dict[str, Any],
        text: str,
        sms_ref: str,
        day: str,
        sms_time: str,
        notify: Any,
        now: datetime,
    ) -> dict[str, Any] | None:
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
            what = messages.what(
                updated["amount_pt"], updated.get("note") or updated.get("merchant") or ""
            )
            self._notify_sms(notify, messages.SMS_MATCHED_NOTE.format(what=what), is_confirm=False)
            return {"ok": True, "status": "matched", "entry_id": chosen["RowKey"]}
        c_row = cands[0]["row"]
        reason = messages.SMS_MATCH_PROMPT.format(
            sms_amt=fmt(item["amount_pt"]),
            merchant=item.get("merchant") or item["note"] or "عملية",
            old_note=c_row.get("note") or c_row.get("merchant") or "",
            old_amt=fmt(c_row["amount_pt"]),
        )
        pid = proposals.save(
            self.store,
            "sms_match",
            {
                "target_id": c_row["RowKey"],
                "sms": sms_payload,
                "target_note": c_row.get("note", ""),
                "target_amt_pt": c_row["amount_pt"],
                "sms_amt_pt": item["amount_pt"],
            },
            reason,
            "",
            now,
        )
        self._notify_sms(
            notify, reason, reply_markup=messages.proposal_buttons(pid), is_confirm=True
        )
        return {"ok": True, "status": "match_proposed", "proposal_id": pid}

    def _finish_sms_log(self, entry: dict[str, Any], notify: Any, now: datetime) -> dict[str, Any]:
        rows, _ = self._save_items(entry, now)
        saved_row = rows[0] if rows else None
        if entry.get("_reimburse_proposal") and saved_row is not None:
            rp = entry["_reimburse_proposal"]
            self._notify_sms(
                notify,
                rp["reason"],
                reply_markup=messages.proposal_buttons(rp["proposal_id"]),
                is_confirm=True,
            )
            return {
                "ok": True,
                "status": "reimburse_proposed",
                "entry_id": saved_row["RowKey"],
                "proposal_id": rp["proposal_id"],
            }
        if saved_row:
            what = messages.what(
                saved_row["amount_pt"], saved_row.get("note") or saved_row.get("merchant") or ""
            )
            self._notify_sms(notify, messages.SMS_LOGGED_NOTE.format(what=what), is_confirm=False)
        return {
            "ok": True,
            "status": "logged",
            "entry_id": saved_row["RowKey"] if saved_row else "",
        }

    def ingest_sms(
        self,
        text: str,
        *,
        sender: str = "",
        received_at: str = "",
        read_sms: Any = None,
        notify: Any = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Structured iOS Shortcut / webhook SMS pipeline."""
        result = read_sms(text) if (read_sms and text) else None
        if not result or result.kind != "money" or not result.amount:
            return {"ok": True, "status": "ignored"}
        eff_now = now or datetime.now(dates.TZ)
        today = date.fromisoformat(dates.local_date(eff_now))
        day = policy.sms_date(result.day, result.month, result.year, today)
        sms_time = getattr(result, "time", None) or dates.local_time(eff_now.isoformat())
        sms_ref = (getattr(result, "reference", None) or "").strip()[:80]
        if result.balance is not None and result.balance >= 0:
            self.save_bank_snapshot(
                to_pt(result.balance),
                card_last4=getattr(result, "card_last4", "") or "",
                day=day,
                sms_time=sms_time,
                now=eff_now,
            )
        if self._find_sms_duplicate(sms_ref, text, day):
            return {"ok": True, "status": "duplicate"}
        if getattr(result, "kind_hint", None) == "atm_withdrawal" and (
            self._has_single_combined_cash_account()
        ):
            return {"ok": True, "status": "balance_only"}
        fields = self.sms_fields(result)
        if isinstance(fields, str):
            return {"ok": True, "status": "ignored"}
        entry = self._build_sms_entry(result, text, fields, day, sms_time)
        currency = getattr(result, "currency", "EGP") or "EGP"
        if currency != "EGP":
            return self._propose_foreign_sms(entry, result, currency, notify, eff_now)
        matched = self._try_forward_sms_match(
            entry["items"][0], text, sms_ref, day, sms_time, notify, eff_now
        )
        return matched or self._finish_sms_log(entry, notify, eff_now)
