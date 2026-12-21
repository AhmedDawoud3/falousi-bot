"""Receipt line editing, shared split parsing, and reimbursement candidate/linking routes."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from falousi.api.helpers import (
    Invalid,
    ReceiptLineInput,
    ReceiptPatch,
    Response,
    _ApiHost,
    _empty,
    _json,
    _parse_receipt,
    _pt,
    _text,
    entry_view,
)
from falousi.domain import dates, policy
from falousi.storage import store as store_mod


class EntryReceiptRoutesMixin(_ApiHost):
    """Handle receipt patching, shared bill validation helpers, and reimbursements."""

    def _resolve_manual_merchant(self, raw_merchant: str) -> dict[str, str]:
        return self.core.resolve_merchant_fields(raw_merchant, allow_llm=True)

    def _resolve_person_key(self, data: dict[str, Any], row: dict[str, Any]) -> str:
        if data.get("person"):
            return self.core._person(_text(data["person"], "person", 40, True))
        if "person" in data:
            raise Invalid("person")
        raw_shares = data.get("shares")
        if (
            isinstance(raw_shares, list)
            and len(raw_shares) == 1
            and isinstance(raw_shares[0], dict)
            and raw_shares[0].get("person")
        ):
            return self.core._person(_text(raw_shares[0]["person"], "person", 40, True))
        existing = policy.shares_of(row)
        if existing:
            return existing[0]["person"]
        raise Invalid("person")

    def _parse_share_item(self, item: Any) -> dict[str, Any] | None:
        if not isinstance(item, dict):
            raise Invalid("shares")
        p_name = _text(item.get("person"), "person", 40, True)
        if item.get("pt") is not None:
            val = item["pt"]
            if isinstance(val, bool) or not isinstance(val, int) or abs(val) > policy.MAX_STORED_PT:
                raise Invalid("shares")
            spt = val
        else:
            amt = item.get("amount")
            if amt is None:
                raise Invalid("shares")
            try:
                raw_num = float(amt)
            except (TypeError, ValueError) as error:
                raise Invalid("shares") from error
            spt = -_pt(-raw_num, "shares", 0) if raw_num < 0 else _pt(amt, "shares", 0)
        return {"person": self.core._person(p_name), "pt": spt} if spt else None

    def _parse_edit_shares(
        self, data: dict[str, Any], row: dict[str, Any], eff_amount: int
    ) -> dict[str, Any]:
        if "shares" in data:
            raw_shares = data["shares"]
            if not isinstance(raw_shares, list):
                raise Invalid("shares")
        else:
            raw_shares = policy.shares_of(row)
        paid_by = _text(data.get("paid_by", ""), "paid_by", 40)
        parsed = [entry for s in raw_shares if (entry := self._parse_share_item(s)) is not None]
        if paid_by and paid_by != "me":
            payer = (
                parsed[0]["person"]
                if (paid_by == "other" and parsed)
                else self.core._person(
                    paid_by if paid_by != "other" else _text(data.get("person"), "person", 40, True)
                )
            )
            return {
                "amount_pt": 0,
                "my_share_pt": eff_amount,
                "shares": json.dumps([{"person": payer, "pt": -eff_amount}], ensure_ascii=False),
            }
        if not parsed:
            return {"amount_pt": eff_amount, "my_share_pt": eff_amount, "shares": ""}
        if all(s["pt"] < 0 for s in parsed) and (
            data.get("amount") == 0 or ("amount" not in data and row.get("amount_pt") == 0)
        ):
            return {
                "amount_pt": 0,
                "my_share_pt": sum(-s["pt"] for s in parsed),
                "shares": json.dumps(parsed, ensure_ascii=False),
            }
        if any(s["pt"] < 0 for s in parsed):
            raise Invalid("shares")
        others = sum(s["pt"] for s in parsed)
        if others > eff_amount:
            raise Invalid("others")
        return {
            "amount_pt": eff_amount,
            "my_share_pt": eff_amount - others,
            "shares": json.dumps(parsed, ensure_ascii=False),
        }

    def reimburse_candidates_view(self, row_key: str, **_: Any) -> Response:
        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        names = self._names()
        recent = self.core._recent_live_rows(row["date"], days=3)
        cands = policy.reimbursement_candidates(row, recent)
        return _json({"candidates": [entry_view(c["row"], names) for c in cands]})

    def reimburse_entry(self, row_key: str, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        other_id = _text(
            data.get("other_id") or data.get("transfer_id") or "", "transfer_id", 80, True
        )
        person = _text(data.get("person") or "", "person", 40)
        row = self.store.get("transactions", row_key)
        other = self.store.get("transactions", other_id)
        if not row or row.get("deleted") or not other or other.get("deleted"):
            return _empty(404)
        exp_id, trf_id = (
            (row_key, other_id) if row["kind"] in ("free", "fixed") else (other_id, row_key)
        )
        try:
            run_id, exp_u, trf_u = self.core.link_reimbursement(
                exp_id, trf_id, person_name=person, now=now
            )
        except ValueError as error:
            raise Invalid(str(error)) from error
        names = self._names()
        return _json(
            {
                "ok": True,
                "expense": entry_view(exp_u, names),
                "transfer": entry_view(trf_u, names),
                "undo": {"run_id": run_id},
            }
        )

    def _build_receipt_line(
        self, index: int, item: ReceiptLineInput, old_by_id: dict[str, dict[str, Any]]
    ) -> dict[str, Any]:
        from falousi import taxonomy
        from falousi.domain.prices import infer_unit

        line_id = item.id or f"l{index + 1}"
        prev = old_by_id.get(line_id, {})
        cat, cat_id = "", ""
        if item.category_id:
            node = taxonomy.load_nodes(self.store).get(item.category_id)
            if node:
                cat, cat_id = node["canonical"], node["id"]
        if not cat and item.category:
            cat = self.core.category(item.category)
            cat_id = self.core._category_id_of(cat) if cat else ""
        if cat != prev.get("category", ""):
            cat_src = "owner" if cat else ""
        else:
            cat_src = prev.get("category_source") or ("owner" if cat else "")
        if item.unit_pt is None:
            price_src = "none"
        elif item.unit_pt != prev.get("unit_pt") or not prev:
            price_src = "owner"
        else:
            price_src = prev.get("price_source") or "owner"
        qty: float = int(item.qty) if float(item.qty).is_integer() else item.qty
        line_unit = (
            "kg"
            if not float(item.qty).is_integer()
            else ("pcs" if qty != 1 else infer_unit(item.qty, item.unit or prev.get("unit", "")))
        )
        raw_name = item.name or ((policy.stored_parts(cat) or [""])[-1] if cat else "")
        raw_orig = item.original or (item.name if item.name else "")
        ik = item.item_key or (
            policy.normalize(raw_orig or item.name)[:80] if (raw_orig or item.name) else ""
        )
        return {
            "id": line_id,
            "name": raw_name,
            "original": raw_orig,
            "item_key": ik,
            "qty": qty,
            "unit": line_unit,
            "unit_pt": item.unit_pt,
            "pt": policy.line_pt({"qty": qty, "unit_pt": item.unit_pt}),
            "category": cat,
            "category_id": cat_id,
            "category_source": cat_src,
            "price_source": price_src,
        }

    def _build_receipt_v2(
        self, row: dict[str, Any], data: dict[str, Any]
    ) -> tuple[dict[str, Any], int, bool, ReceiptPatch]:
        try:
            patch = ReceiptPatch.model_validate(data)
        except ValidationError as error:
            raise Invalid("receipt") from error
        old_raw = _parse_receipt(row.get("receipt"))
        old = policy.receipt_v2(old_raw) if old_raw else policy.receipt_v2({})
        old_by_id = {line["id"]: line for line in old["lines"]}
        lines = [
            self._build_receipt_line(index, item, old_by_id)
            for index, item in enumerate(patch.lines)
        ]
        v2: dict[str, Any] = {
            "v": 2,
            "merchant": patch.merchant,
            "store_type": patch.store_type,
            "time": patch.time,
            "payment": patch.payment,
            "source": patch.source or old.get("source") or "",
            "lines": lines,
            "vat_pt": patch.vat_pt,
            "service_pt": patch.service_pt,
            "delivery_pt": patch.delivery_pt,
            "discount_pt": patch.discount_pt,
            "stated_total_pt": patch.stated_total_pt,
        }
        total_pt = policy.receipt_total(v2)
        v2["total_pt"] = total_pt
        has_priced = any(line.get("pt") is not None for line in lines)
        return v2, total_pt, has_priced, patch

    def patch_receipt(self, row_key: str, *, body: bytes, now: datetime, **_: Any) -> Response:
        from falousi.storage.audit import Audit

        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        data = self._body(body)
        v2, total_pt, has_priced, patch = self._build_receipt_v2(row, data)
        is_sms = row.get("source") == "sms"
        if is_sms or not patch.sync_amount or not has_priced:
            fields: dict[str, Any] = {}
        else:
            corrected = policy.corrected_fields(row, total_pt)
            if corrected is None:
                raise Invalid("others")
            fields = corrected
        if patch.merchant:
            resolved = self._resolve_manual_merchant(patch.merchant)
            fields |= resolved
            v2["merchant"] = resolved["merchant"]
        fields["receipt"] = json.dumps(v2, ensure_ascii=False)
        if patch.time:
            fields["time"] = patch.time
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        Audit(self.store).write(run_id, "transactions", row_key, "edit", fields, now)
        from falousi import categorizer

        if categorizer.learn_receipt_lines(self.store, v2, row.get("kind", "free"), now):
            self.core._learned = None
        self.core.learn_prices(v2, row["date"], row_key=row_key)
        self.core.record_merchant(
            v2,
            row["date"],
            row.get("category", ""),
            spoken=patch.merchant,
            row_key=row_key,
            category_source=row.get("category_source", ""),
        )
        updated = self.store.get("transactions", row_key)
        stated = (
            int(row["amount_pt"])
            if (is_sms or not patch.sync_amount or not has_priced)
            else v2["stated_total_pt"]
        )
        mismatch_pt = (
            total_pt - stated
            if stated is not None and (has_priced or total_pt > 0) and total_pt != stated
            else 0
        )
        return _json(
            {
                "entry": entry_view(updated, self._names()),
                "mismatch_pt": mismatch_pt,
                "undo": {"run_id": run_id, "changes": 1},
            }
        )
