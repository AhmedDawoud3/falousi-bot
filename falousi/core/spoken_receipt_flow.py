"""Spoken itemized receipt assembly and interactive merchant disambiguation."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from falousi.core.shared import (
    MAX_SPENDING_PT,
    SPENDING_KINDS,
    _CoreBase,
    _involves_people,
)
from falousi.domain import messages, policy, prices
from falousi.domain.money import to_pt
from falousi.storage.store import PARTITIONS


class SpokenReceiptFlowMixin(_CoreBase):
    """Build v2 receipts from spoken line items and resolve merchant choices."""

    def _assemble_spoken_receipt(
        self,
        item: dict[str, Any],
        origin: dict[str, Any],
        canonical_merchant: str,
        merchant_key: str,
        detail: str,
    ) -> dict[str, Any]:
        """Build a v2 receipt dict from spoken lines, looking up and reconciling unit prices."""
        stated_total_pt = item["amount_pt"]
        spoken_lines = item.get("lines") or []
        built_lines: list[dict[str, Any]] = []
        for index, sl in enumerate(spoken_lines, 1):
            name = (sl.get("name") or "").strip()[:80]
            qty_raw = sl.get("qty")
            unit = prices.infer_unit(qty_raw, sl.get("unit") or "")
            qty: float = (
                1
                if qty_raw is None
                else (int(qty_raw) if float(qty_raw).is_integer() else float(qty_raw))
            )
            ik = policy.table_key(policy.normalize(name))
            raw_amount = sl.get("amount")
            if raw_amount is not None:
                pt_val = to_pt(raw_amount)
                raw_unit = Decimal(pt_val) / Decimal(str(qty or 1))
                unit_pt: int | None = int(raw_unit.quantize(Decimal(1), rounding=ROUND_HALF_UP))
                pt: int | None = pt_val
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
                    int(
                        (Decimal(unit_pt) * Decimal(str(qty or 1))).quantize(
                            Decimal(1), rounding=ROUND_HALF_UP
                        )
                    )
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
            built_lines, final_total_pt, mismatch = policy.reconcile_spoken_lines(
                built_lines, stated_total_pt
            )
            if stated_total_pt is None and final_total_pt is not None:
                estimated = any(
                    line.get("price_source") not in ("owner", "printed") for line in built_lines
                )
        item["amount_pt"] = final_total_pt
        item["estimated"] = estimated
        item["mismatch"] = mismatch
        raw_merchant = (item.get("merchant") or "").strip()[:80]
        if not built_lines:
            prefix = (detail or "مشتريات").strip()
            note_mk = policy.merchant_key(item["note"])
            if not item["note"] or note_mk in (
                policy.merchant_key(canonical_merchant),
                policy.merchant_key(raw_merchant),
            ):
                item["note"] = (
                    f"{prefix} - {canonical_merchant}"[:80] if canonical_merchant else item["note"]
                )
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

    def _spoken_receipt(
        self,
        item: dict[str, Any],
        parsed: Any,
        suspect: bool,
        account: str,
        to_account: str,
        origin: dict[str, Any],
        now: datetime,
    ) -> str:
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
        receipt = self._assemble_spoken_receipt(
            item, origin, canonical_merchant, merchant_key, detail
        )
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
    def _choice_dicts(cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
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

    def _match_merchant(self, spoken: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        if not spoken or "merchants" not in PARTITIONS:
            return None, []
        merchants = self.store.rows("merchants")
        row, ambiguous = policy.match_merchant(spoken, merchants)
        if ambiguous:
            cands = [cand for _, cand in policy.merchant_candidates(spoken, merchants)[:2]]
            return None, cands
        if row is None and merchants and self._match_merchant_alias:
            compact = [
                {
                    "key": m["RowKey"],
                    "name": m.get("name", ""),
                    "store_type": m.get("store_type", ""),
                }
                for m in merchants[:40]
            ]
            guess = self._match_merchant_alias(spoken, compact)
            if (
                isinstance(guess, dict)
                and guess.get("confidence") == "high"
                and guess.get("merchant_key")
            ):
                hit = next((m for m in merchants if m["RowKey"] == guess["merchant_key"]), None)
                if hit:
                    aliases = policy.merchant_aliases(hit)
                    vk = policy.merchant_key(spoken)
                    if vk and vk not in aliases:
                        aliases.append(vk)
                        self.store.merge(
                            "merchants",
                            hit["RowKey"],
                            {"aliases": json.dumps(aliases, ensure_ascii=False)},
                        )
                    return hit, []
        return row, []

    @staticmethod
    def _apply_merchant_to_item(
        item: dict[str, Any],
        match: dict[str, Any],
        spoken: str,
        explicit_merchant: bool = False,
    ) -> None:
        item["merchant"] = match["name"]
        item["merchant_key"] = match["RowKey"]
        item["merchant_detail"] = (
            match.get("store_type") or (match.get("category") or "").split(policy.CATEGORY_SEP)[-1]
        )
        item["merchant_spoken"] = spoken
        item["merchant_matched"] = True
        cat, m_kind, m_note = policy.resolve_merchant_defaults(match, item.get("amount_pt") or 0)
        if m_note and (
            not item.get("note") or policy.merchant_key(item.get("note", "")) == match["RowKey"]
        ):
            item["note"] = m_note[:80]
        elif not explicit_merchant and policy.merchant_key(item.get("note", "")) == match["RowKey"]:
            item["note"] = match["name"][:80]
        if m_kind in ("free", "fixed") and item.get("kind") in ("free", ""):
            item["kind"] = m_kind
        if cat and item.get("category_source") != "owner" and item.get("kind") != "refund":
            item["category"] = cat
            item["category_source"] = "rule"

    @staticmethod
    def _pick_merchant_choice(text: str, pending: dict[str, Any]) -> dict[str, Any] | None:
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

    def _resolve_merchant_choice(
        self, pending: dict[str, Any], chosen: dict[str, Any], now: datetime
    ) -> str:
        idx = int(pending.get("merchant_item") or 0)
        items = pending.get("items") or []
        spoken = pending.get("merchant_spoken", "")
        if 0 <= idx < len(items):
            item = items[idx]
            explicit = bool(
                item.get("merchant")
                and policy.merchant_key(item.get("note", ""))
                != policy.merchant_key(item["merchant"])
            )
            self._apply_merchant_to_item(item, chosen, spoken, explicit_merchant=explicit)
            if (
                item["kind"] in SPENDING_KINDS
                and item.get("amount_pt") is None
                and not item.get("lines")
            ):
                pt, src = self._lookup_item_price(item, self.store.newest_transactions(500), {})
                if pt:
                    item["amount_pt"] = pt
                    item["estimated"] = True
                    item["price_source"] = src
        raw_rec = (items[idx].get("receipt") if 0 <= idx < len(items) else "") or pending.get(
            "receipt"
        )
        if raw_rec:
            try:
                parsed_receipt = json.loads(raw_rec)
                parsed_receipt["merchant"] = chosen["name"]
                if chosen.get("store_type") and not parsed_receipt.get("store_type"):
                    parsed_receipt["store_type"] = chosen["store_type"]
                if (
                    items
                    and "lines" in items[idx]
                    and parsed_receipt.get("v") == 2
                    and parsed_receipt.get("source") != "screenshot"
                ):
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
        big = any(
            item.get("amount_pt") is not None and item["amount_pt"] >= threshold for item in items
        )
        had_est = any(item.get("estimated") for item in items)
        needs_confirm = (
            pending.pop("needs_confirm", False)
            or needs_amount
            or big
            or had_est
            or _involves_people(items)
        )
        if needs_confirm:
            return self._ask(pending, now)
        self.store.delete("state", "pending")
        return self._commit(pending, now)
