"""SMS-manual transaction matching and expense-reimbursement linking."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi import proposals, trace
from falousi.core.shared import _CoreBase
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt
from falousi.storage.audit import Audit
from falousi.storage.store import time_key


class ReimburseFlowMixin(_CoreBase):
    """Merge SMS authority onto manual rows and link mutual reimbursements."""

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
        with trace.system_writes():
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
        trace.decision(
            "sms_reverse_match",
            {"amount_pt": candidate_row.get("amount_pt"), "date": entry["date"]},
            {"matched_row": chosen["RowKey"]} if chosen else {"candidates": len(cands)},
            matched=chosen is not None,
            candidates=len(cands),
        )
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
        with trace.system_writes():
            Audit(self.store).write(
                run_id, "transactions", chosen["RowKey"], "merge", patch, eff_now
            )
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
        with trace.system_writes():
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
        trace.decision(
            "reimbursement_check",
            {"row_key": saved_row.get("RowKey", ""), "amount_pt": saved_row.get("amount_pt", 0)},
            {"matched_row": cands[0]["row"]["RowKey"]} if cands else None,
            matched=bool(cands),
            candidates=len(cands),
        )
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
