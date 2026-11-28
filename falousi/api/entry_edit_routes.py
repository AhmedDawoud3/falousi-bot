"""Single-entry editing: core fields, shares, transfers, receipt attachment, and merchant sync."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi.api.helpers import (
    CATEGORY_KINDS,
    FORM_KINDS,
    Invalid,
    Response,
    _ApiHost,
    _date,
    _empty,
    _json,
    _parse_receipt,
    _pt,
    _text,
    _time,
    entry_view,
)
from falousi.domain import dates, policy
from falousi.storage import store as store_mod


class EntryEditRoutesMixin(_ApiHost):
    """Handle PATCH /entries/<id> field validation, audit recording, and merchant learning."""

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

    def _edit_core_fields(self, data: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if "note" in data:
            fields["note"] = _text(data["note"], "note")
        if "date" in data:
            fields["date"] = _date(data["date"])
        if "time" in data:
            fields["time"] = _time(data["time"])
        if "account" in data:
            if not self.store.get("accounts", data["account"]):
                raise Invalid("account")
            fields["account"] = data["account"]
        if "kind" in data:
            if data["kind"] not in FORM_KINDS:
                raise Invalid("kind")
            fields["kind"] = data["kind"]
        eff_kind = fields.get("kind", row["kind"])
        if "category" in data or "category_id" in data:
            if eff_kind in CATEGORY_KINDS:
                from falousi import taxonomy

                cat_val, cat_id = "", ""
                if data.get("category_id"):
                    node = taxonomy.load_nodes(self.store).get(str(data["category_id"]).strip())
                    if node:
                        cat_id, cat_val = node["id"], node["canonical"]
                if not cat_val and "category" in data:
                    cat_val = self.core.category(
                        _text(data["category"], "category", policy.CATEGORY_MAX)
                    )
                    cat_id = self.core._category_id_of(cat_val) if cat_val else ""
                fields |= {
                    "category": cat_val,
                    "category_id": cat_id,
                    "category_source": "owner" if cat_val else "",
                    "category_confidence": 1.0 if cat_val else 0.0,
                    "category_needs_review": False,
                }
            else:
                fields |= {
                    "category": "",
                    "category_id": "",
                    "category_source": "",
                    "category_needs_review": False,
                }
        elif eff_kind not in CATEGORY_KINDS and (row.get("category") or row.get("category_source")):
            fields |= {
                "category": "",
                "category_id": "",
                "category_source": "",
                "category_needs_review": False,
            }
        if eff_kind != "refund" and row.get("refund_of"):
            fields["refund_of"] = ""
        if eff_kind == "goal":
            if "goal_id" in data:
                gid = _text(data["goal_id"] or "", "goal", 40)
                if gid and not self.store.get("goals", gid):
                    raise Invalid("goal")
                fields["goal_id"] = gid
        elif row.get("goal_id") or "goal_id" in data:
            fields["goal_id"] = ""
        return fields

    def _edit_transfer_and_shares(
        self, data: dict[str, Any], row: dict[str, Any], fields: dict[str, Any]
    ) -> None:
        eff_kind = fields.get("kind", row["kind"])
        eff_account = fields.get("account", row["account"])
        if "amount" in data:
            eff_amount = _pt(data["amount"])
        elif row["amount_pt"] == 0 and row.get("my_share_pt"):
            eff_amount = row["my_share_pt"]
        else:
            eff_amount = row["amount_pt"]

        if eff_kind == "transfer":
            to_acc = (
                _text(data.get("to_account") or "", "to_account", 40)
                if "to_account" in data
                else row.get("to_account", "")
            )
            if not to_acc or to_acc == eff_account or not self.store.get("accounts", to_acc):
                raise Invalid("to_account")
            fields["to_account"] = to_acc
        else:
            if data.get("to_account"):
                raise Invalid("to_account")
            if row.get("to_account") or "to_account" in data:
                fields["to_account"] = ""

        if eff_kind in ("to_person", "from_person"):
            person_key = self._resolve_person_key(data, row)
            sign = 1 if eff_kind == "to_person" else -1
            fields["amount_pt"] = eff_amount
            fields["my_share_pt"] = 0
            fields["shares"] = json.dumps(
                [{"person": person_key, "pt": sign * eff_amount}], ensure_ascii=False
            )
        elif eff_kind in ("transfer", "income", "refund"):
            if data.get("shares"):
                raise Invalid("shares")
            if "amount" in data or row["amount_pt"] != eff_amount:
                fields["amount_pt"] = eff_amount
            fields["my_share_pt"] = eff_amount
            if row.get("shares") or "shares" in data:
                fields["shares"] = ""
        elif "shares" in data or "paid_by" in data or "person" in data:
            fields |= self._parse_edit_shares(data, row, eff_amount)
        elif "kind" in fields and row["kind"] in ("to_person", "from_person"):
            fields["amount_pt"] = eff_amount
            fields["my_share_pt"] = eff_amount
            fields["shares"] = ""
        elif "amount" in data:
            corrected = policy.corrected_fields(row, eff_amount)
            if corrected is None:
                raise Invalid("others")
            fields |= corrected

    def _edit_receipt_and_merchant(
        self, data: dict[str, Any], row: dict[str, Any], fields: dict[str, Any]
    ) -> dict[str, Any] | None:
        built_v2 = None
        if "merchant" in data:
            m = _text(data["merchant"], "merchant")
            fields["merchant"] = m
            fields["merchant_key"] = policy.merchant_key(m) if m else ""
        if "receipt" in data:
            raw_rec = data["receipt"]
            if raw_rec is None:
                fields["receipt"] = ""
            elif isinstance(raw_rec, dict):
                rec_in = dict(raw_rec)
                if "merchant" in fields:
                    rec_in["merchant"] = fields["merchant"]
                elif row.get("merchant") and "merchant" not in rec_in:
                    rec_in["merchant"] = row["merchant"]
                if "time" in fields:
                    rec_in["time"] = fields["time"]
                built_v2, _, _, _ = self._build_receipt_v2(row, rec_in)
                fields["receipt"] = json.dumps(built_v2, ensure_ascii=False)
                if built_v2.get("merchant") and "merchant" not in fields:
                    fields["merchant"] = built_v2["merchant"]
                    fields["merchant_key"] = policy.merchant_key(built_v2["merchant"])
            else:
                raise Invalid("receipt")
        elif "merchant" in fields and row.get("receipt"):
            existing = _parse_receipt(row.get("receipt"))
            if existing:
                existing["merchant"] = fields["merchant"]
                built_v2 = policy.receipt_v2(existing)
                fields["receipt"] = json.dumps(built_v2, ensure_ascii=False)
        return built_v2

    def _sync_merchant_after_edit(
        self,
        data: dict[str, Any],
        row: dict[str, Any],
        fields: dict[str, Any],
        built_v2: dict[str, Any] | None,
        row_key: str,
    ) -> None:
        day = fields.get("date") or row["date"]
        cat = fields.get("category") if "category" in fields else row.get("category", "")
        eff_kind = fields.get("kind", row["kind"])
        eff_note = fields.get("note", row.get("note", ""))
        eff_amt = fields.get("amount_pt", row.get("amount_pt", 0))
        eff_merchant = (built_v2.get("merchant") if built_v2 else "") or fields.get(
            "merchant", row.get("merchant", "")
        )
        eff_cat_src = (
            "owner"
            if ("category" in fields or row.get("category_source") == "owner")
            else row.get("category_source", "")
        )
        if built_v2:
            self.core.learn_prices(built_v2, day, row_key=row_key)
        payload = (
            built_v2
            if (built_v2 and built_v2.get("merchant"))
            else ({"merchant": eff_merchant} if (not built_v2 and eff_merchant) else None)
        )
        if payload:
            self.core.record_merchant(
                payload,
                day,
                category=cat,
                row_key=row_key,
                amount_pt=eff_amt,
                kind=eff_kind,
                note=eff_note,
                category_source=eff_cat_src,
            )
        rule_choice = data.get("merchant_rule")
        if rule_choice in ("always", "amount") and eff_merchant:
            self.core.set_merchant_rule(
                eff_merchant,
                rule_choice,
                amount_pt=eff_amt,
                category=cat,
                kind=eff_kind,
                note=eff_note,
                day=day,
                row_key=row_key,
            )

    def edit_entry(self, row_key: str, *, body: bytes, now: datetime, **_: Any) -> Response:
        from falousi.storage.audit import Audit

        data = self._body(body)
        row = self.store.get("transactions", row_key)
        if not row:
            return _empty(404)
        fields = self._edit_core_fields(data, row)
        self._edit_transfer_and_shares(data, row, fields)
        built_v2 = self._edit_receipt_and_merchant(data, row, fields)
        run_id = ""
        if fields:
            run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
            Audit(self.store).write(run_id, "transactions", row_key, "edit", fields, now)
            self.core.learn(row, fields, now)
        self._sync_merchant_after_edit(data, row, fields, built_v2, row_key)
        updated = self.store.get("transactions", row_key)
        view = entry_view(updated, self._names())
        rec = view.get("receipt")
        rec_total = rec.get("total_pt") if rec else None
        has_priced = bool(rec and any(ln.get("pt") is not None for ln in (rec.get("lines") or ())))
        mismatch = (
            (rec_total - view["amount_pt"])
            if (
                rec
                and (has_priced or rec_total)
                and rec_total is not None
                and rec_total != view["amount_pt"]
            )
            else 0
        )
        out: dict[str, Any] = {
            "ok": True,
            "entry": view,
            "receipt_total_pt": rec_total,
            "mismatch_pt": mismatch,
        }
        if run_id:
            out["undo"] = {"run_id": run_id, "changes": 1}
        return _json(out)
