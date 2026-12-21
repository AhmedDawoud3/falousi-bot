"""iOS Shortcut / webhook SMS ingestion pipeline, bank snapshots, and proposals."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any
from uuid import uuid4

from falousi import proposals, trace
from falousi.core.shared import SPENDING_KINDS, _CoreBase
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt, to_pt


class SmsIngestFlowMixin(_CoreBase):
    """Handle structured bank SMS ingestion, snapshots, proposals, and forward matching."""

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
        found: dict[str, Any] | None = None
        for row in self._recent_live_rows(day_str, days=7):
            if sms_ref and row.get("sms_ref") == sms_ref:
                found = row
                break
            seen_text = row.get("sms_text") or row.get("raw_text") or ""
            if row.get("source") == "sms" and seen_text and policy.normalize(seen_text) == norm:
                found = row
                break
        trace.decision(
            "sms_dedup_check",
            {"sms_ref": sms_ref, "day": day_str},
            {"duplicate_row": found["RowKey"]} if found else None,
            matched=found is not None,
        )
        return found

    def apply_proposal(self, key: str, now: datetime) -> str:
        row = self.store.get("proposals", key)
        if not row or row.get("status") != "open":
            return messages.PROPOSAL_GONE
        payload = json.loads(row["payload"])
        proposals.apply(self, row["type"], payload, now)
        self.store.merge("proposals", key, {"status": "approved"})
        if row["type"] == "friend_request":
            return messages.FRIEND_REQUEST_APPROVED
        if row["type"] == "friend_split":
            return messages.FRIEND_SPLIT_SAVED.format(share=fmt(int(payload.get("share_pt") or 0)))
        return messages.PROPOSAL_APPROVED

    def reject_proposal(self, key: str) -> str:
        row = self.store.get("proposals", key)
        if not row or row.get("status") != "open":
            return messages.PROPOSAL_GONE
        proposals.on_reject(self, row["type"], json.loads(row["payload"]), datetime.now(dates.TZ))
        self.store.merge("proposals", key, {"status": "rejected"})
        if row["type"] == "friend_request":
            return messages.FRIEND_REQUEST_REJECTED
        return messages.PROPOSAL_REJECTED

    def commit_confirmed_sms(self, payload: dict[str, Any], now: datetime) -> dict[str, Any] | None:
        entry = payload.get("entry")
        if not entry:
            raise ValueError("missing sms entry")
        rows, _ = self._save_items(entry, now)
        return rows[0] if rows else None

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
        orig_kind = kind
        if matched_m and m_kind in ("free", "fixed") and kind == "free":
            kind = m_kind
        base_note = sms_desc or fields["note"]
        note_text = m_note[:80] if (matched_m and m_note) else base_note
        raw_note = sms_desc if (matched_m and m_note and m_note[:80] != sms_desc) else ""
        item_cat = "" if kind == "refund" else (cat or fields["category"])
        rule_meta = self._merchant_rule_fields(
            matched_m,
            cat_applied=bool(matched_m and cat and kind != "refund"),
            note_applied=bool(matched_m and m_note and m_note[:80] != base_note),
            kind_applied=bool(
                matched_m
                and m_kind in ("free", "fixed")
                and orig_kind == "free"
                and m_kind != orig_kind
            ),
        )
        if matched_m:
            trace.decision(
                "sms_merchant_rule",
                {"merchant": matched_m.get("name", ""), "amount_pt": amount},
                {
                    "rule_id": rule_meta.get("memory_rule_id", ""),
                    "fields": rule_meta.get("memory_fields", ""),
                }
                if rule_meta
                else None,
                matched=bool(rule_meta),
            )
        item = policy.new_item(
            amount,
            note_text,
            kind,
            raw_note=raw_note,
            category=item_cat,
            merchant=matched_m["name"] if matched_m else sms_merchant or sms_desc,
            merchant_key=(
                matched_m["RowKey"]
                if matched_m
                else (policy.merchant_key(sms_desc) if sms_desc else "")
            ),
            merchant_id=matched_m["RowKey"] if matched_m else "",
            merchant_detail=(matched_m.get("store_type") or "") if matched_m else "",
            merchant_spoken=sms_desc,
            merchant_matched=bool(matched_m),
            **rule_meta,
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
            trace.decision(
                "sms_forward_match",
                {"amount_pt": item["amount_pt"], "day": day},
                {"candidates": len(cands)},
                matched=False,
                candidates=len(cands),
            )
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
        trace.decision(
            "sms_forward_match",
            {"amount_pt": item["amount_pt"], "day": day},
            {"matched_row": chosen["RowKey"]} if chosen else {"candidates": len(cands)},
            matched=chosen is not None,
            candidates=len(cands),
        )
        if chosen:
            with trace.system_writes():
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
            notice = messages.SMS_LOGGED_NOTE.format(what=what)
            mem_line = self._memory_reply_line(saved_row)
            self._notify_sms(notify, messages.join(notice, mem_line), is_confirm=False)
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
