"""Receipt line editing and reimbursement candidate/linking routes."""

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
    _text,
    entry_view,
)
from falousi.domain import dates, policy
from falousi.storage import store as store_mod


class EntryReceiptRoutesMixin(_ApiHost):
    """Handle receipt editing and reimbursement candidate/linking endpoints."""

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
        from falousi.domain.prices import infer_unit

        line_id = item.id or f"l{index + 1}"
        prev = old_by_id.get(line_id, {})
        cat = self.core.category(item.category) if item.category else ""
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
        return {
            "id": line_id,
            "name": item.name,
            "original": item.original,
            "item_key": item.item_key or policy.normalize(item.original or item.name)[:80],
            "qty": qty,
            "unit": line_unit,
            "unit_pt": item.unit_pt,
            "pt": policy.line_pt({"qty": qty, "unit_pt": item.unit_pt}),
            "category": cat,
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
        fields["receipt"] = json.dumps(v2, ensure_ascii=False)
        if patch.merchant:
            fields["merchant"] = patch.merchant
            fields["merchant_key"] = policy.merchant_key(patch.merchant)
        if patch.time:
            fields["time"] = patch.time
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        Audit(self.store).write(run_id, "transactions", row_key, "edit", fields, now)
        self.core.learn_prices(v2, row["date"], row_key=row_key)
        self.core.record_merchant(
            v2,
            row["date"],
            row.get("category", ""),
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
