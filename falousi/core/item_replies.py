"""Refund matching and Egyptian Arabic reply formatting after saving ledger items."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from falousi.core.shared import _CoreBase
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt


class ItemRepliesMixin(_CoreBase):
    """Match refunds to recent purchases and format save confirmation replies."""

    @staticmethod
    def _refund_tokens(text: str) -> set[str]:
        norm = policy.normalize(text or "")
        stop = {
            "refund",
            "return",
            "returned",
            "reimburse",
            "reimbursement",
            "cashback",
            "reversal",
            "استرداد",
            "مرتجع",
            "رجعت",
            "رجعلي",
            "استرجاع",
            "استرديت",
            "من",
            "علي",
            "على",
            "في",
            "for",
            "from",
            "of",
        }
        out: set[str] = set()
        for tok in norm.split():
            if len(tok) > 3 and tok.startswith("ال"):
                tok = tok[2:]
            if len(tok) >= 2 and tok not in stop:
                out.add(tok)
        return out

    def _match_refund_purchase(self, item: dict[str, Any], day: str) -> dict[str, Any] | None:
        """Find most recent live free purchase within 60 days matching this refund."""
        target = date.fromisoformat(day)
        since = (target - timedelta(days=60)).isoformat()
        m_key = item.get("merchant_key") or (
            policy.merchant_key(item.get("merchant") or "") if item.get("merchant") else ""
        )
        note_norm = policy.normalize(item.get("note") or "")
        note_mk = policy.merchant_key(item.get("note") or "")
        r_tokens = self._refund_tokens(item.get("note") or "")
        if not (m_key or note_norm or note_mk or r_tokens):
            return None
        rows = self.store.transactions_since(dates.day_start_ms(since))
        best: tuple[tuple[int, str, str, str], dict[str, Any]] | None = None
        for cand in rows:
            if cand.get("deleted") or cand.get("kind") != "free":
                continue
            c_day = cand.get("date") or ""
            if not (since <= c_day <= day):
                continue
            c_mk = cand.get("merchant_key") or (
                policy.merchant_key(cand.get("merchant") or "") if cand.get("merchant") else ""
            )
            c_note = policy.normalize(cand.get("note") or "")
            c_m = policy.normalize(cand.get("merchant") or "")
            score = 0
            if m_key and c_mk and m_key == c_mk:
                score += 4
            if note_norm and c_note and note_norm == c_note:
                score += 3
            if (
                (note_mk and c_mk and note_mk == c_mk)
                or (note_norm and c_m and note_norm == c_m)
                or (m_key and c_m and policy.merchant_key(c_m) == m_key)
            ):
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

    def _saved_people_reply(
        self,
        entry: dict[str, Any],
        rows: list[dict[str, Any]],
        balances: dict[str, int],
        now: datetime,
    ) -> str:
        month = self._free(now)
        lines = "\n".join(messages.people_line(item) for item in entry["items"])
        touched = {share["person"] for row in rows for share in policy.shares_of(row)}
        names = {key: (self.store.get("people", key) or {}).get("name", key) for key in touched}
        owed = [messages.balance_line(names[key], balances.get(key, 0)) for key in sorted(touched)]
        earlier = not month.counts(entry["date"])
        counted = [
            cat
            for row in rows
            if row["kind"] == "free" and policy.my_share(row) and not earlier
            for cat in self._row_categories(row)
        ]
        left = (
            messages.LEFT.format(remaining=fmt(month.remaining_pt), budget=fmt(month.budget_pt))
            if counted
            else ""
        )
        return messages.join(
            messages.SAVED_PEOPLE.format(lines=lines),
            left,
            "\n".join(owed),
            (messages.SAVED_BEFORE_POOL if month.start else messages.SAVED_PREVIOUS_MONTH)
            if earlier
            else "",
            self._alerts(month, counted, now) if counted else "",
        )

    @staticmethod
    def _merchant_reply_label(row: dict[str, Any], first_item: dict[str, Any]) -> str:
        detail = first_item.get("merchant_detail") or (
            row["category"].split(policy.CATEGORY_SEP)[-1] if row["category"] else ""
        )
        return messages.merchant_label(
            row["merchant"],
            detail=detail,
            note=row.get("note", ""),
            spoken=first_item.get("merchant_spoken", ""),
        )

    def _saved_main_line(
        self,
        rows: list[dict[str, Any]],
        action: str,
        first_item: dict[str, Any],
        amounts: dict[str, str],
    ) -> str:
        first = rows[0]
        if len(rows) > 1:
            lines = "\n".join(messages.item_line(row["amount_pt"], row["note"]) for row in rows)
            return messages.SAVED_MANY.format(n=len(rows), lines=lines, **amounts)
        kind = first["kind"]
        if kind == "income":
            return messages.SAVED_INCOME.format(amount=fmt(first["amount_pt"]))
        if kind == "transfer":
            account = self.store.get("accounts", first["to_account"])["name"]
            return messages.SAVED_TRANSFER.format(amount=fmt(first["amount_pt"]), account=account)
        if kind == "goal":
            return messages.SAVED_GOAL.format(
                what=messages.what(first["amount_pt"], first["note"]), goal=first["goal"]
            )
        if kind == "refund":
            return messages.SAVED_REFUND.format(
                what=messages.what(first["amount_pt"], first["note"]), **amounts
            )
        if action == "balance":
            return messages.BALANCE_SAVED.format(gap=fmt(first["amount_pt"]), **amounts)
        is_merchant = (
            first_item.get("merchant_matched") and first.get("merchant") and kind == "free"
        )
        if first.get("estimated") and kind == "free":
            if is_merchant:
                return messages.SAVED_MERCHANT_ESTIMATED.format(
                    amount=fmt(first["amount_pt"]),
                    merchant=self._merchant_reply_label(first, first_item),
                    **amounts,
                )
            return messages.SAVED_ESTIMATED.format(
                what=messages.what(first["amount_pt"], first["note"]), **amounts
            )
        if is_merchant:
            return messages.SAVED_MERCHANT.format(
                amount=fmt(first["amount_pt"]),
                merchant=self._merchant_reply_label(first, first_item),
                **amounts,
            )
        return messages.SAVED_ONE.format(
            what=messages.what(first["amount_pt"], first["note"]), **amounts
        )

    @staticmethod
    def _memory_reply_line(row: dict[str, Any]) -> str:
        mem_src = row.get("memory_source") or ""
        cat_src = row.get("category_source") or ""
        reason = str(row.get("memory_reason") or row.get("category_reason") or "").strip()
        if mem_src == "rule" or (cat_src == "rule" and reason):
            return messages.memory_applied_line(
                str(row.get("note") or ""),
                str(row.get("category") or ""),
                reason,
            )
        return ""

    def _saved_reply(
        self,
        rows: list[dict[str, Any]],
        action: str,
        now: datetime,
        items: list[dict[str, Any]] | None = None,
    ) -> str:
        month = self._free(now)
        amounts = {"remaining": fmt(month.remaining_pt), "budget": fmt(month.budget_pt)}
        first = rows[0]
        first_item = items[0] if items else {}
        main = self._saved_main_line(rows, action, first_item, amounts)
        mismatch = bool(first_item.get("mismatch"))
        if not mismatch and first.get("receipt"):
            try:
                rec = json.loads(first["receipt"])
                mismatch = bool(isinstance(rec, dict) and rec.get("mismatch"))
            except (TypeError, ValueError):
                mismatch = False
        mismatch_note = messages.RECEIPT_MISMATCH if mismatch else ""
        fixed = messages.SAVED_FIXED if "fixed" in {row["kind"] for row in rows} else ""
        earlier = (
            ""
            if month.counts(first["date"])
            else messages.SAVED_BEFORE_POOL
            if month.start
            else messages.SAVED_PREVIOUS_MONTH
        )
        counted = [
            cat
            for row in rows
            if row["kind"] == "free" and not earlier
            for cat in self._row_categories(row)
        ]
        alerts = self._alerts(month, counted, now) if counted else ""
        mem_line = self._memory_reply_line(first)
        return messages.join(main, mem_line, mismatch_note, fixed, earlier, alerts)
