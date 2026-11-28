"""Entries CRUD, search/filtering, receipt editing, bulk actions, undo, and reimbursements."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from falousi import planner
from falousi.api.helpers import (
    CATEGORY_KINDS,
    FORM_KINDS,
    Invalid,
    ReceiptLineInput,
    ReceiptPatch,
    Response,
    _ApiHost,
    _date,
    _empty,
    _entry_sort_key,
    _json,
    _month,
    _parse_receipt,
    _pt,
    _text,
    _time,
    entry_view,
)
from falousi.domain import dates, policy
from falousi.storage import store as store_mod


class EntriesRoutesMixin(_ApiHost):
    """Handle transaction listing, creation, editing, receipts, bulk ops, and reimbursements."""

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

    def entries(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        month = query.get("month") or dates.current_month(now)
        from_date = (query.get("from") or "").strip()
        to_date = (query.get("to") or "").strip()
        if (from_date or to_date) and "month" not in query:
            rows = (
                self.store.transactions_since(dates.day_start_ms(from_date))
                if from_date
                else self.store.rows("transactions", "deleted eq false")
            )
            rows = [
                row
                for row in rows
                if (not from_date or row["date"] >= from_date)
                and (not to_date or row["date"] <= to_date)
            ]
        else:
            rows = (
                self.store.rows("transactions", "deleted eq false")
                if month == "all"
                else self.core.month_rows(_month(month))
            )
        account = (query.get("account") or "").strip()
        if account:
            rows = [row for row in rows if row.get("account") == account]
        category = (query.get("category") or "").strip()
        if category:
            ck = policy.category_key(category)
            rows = [
                row
                for row in rows
                if policy.in_category(row.get("category", ""), ck)
                or any(
                    policy.in_category(ln.get("category", ""), ck)
                    for ln in ((_parse_receipt(row.get("receipt")) or {}).get("lines") or [])
                )
            ]
        category_id = (query.get("category_id") or "").strip()
        if category_id:
            from falousi import taxonomy

            nodes = taxonomy.load_nodes(self.store)
            if category_id == "__uncategorized__":
                rows = [
                    r for r in rows if not (r.get("category_id") or r.get("category") or "").strip()
                ]
            else:
                node = taxonomy.resolve_node(nodes, category_id)
                nid = node["id"] if node else category_id
                npath = node["canonical"] if node else ""
                rows = [
                    r
                    for r in rows
                    if (
                        r.get("category_id")
                        and taxonomy.is_descendant(nodes, r["category_id"], nid)
                    )
                    or (
                        npath
                        and policy.in_category(r.get("category", ""), policy.category_key(npath))
                    )
                ]
        if query.get("needs_review") in ("1", "true"):
            rows = [r for r in rows if r.get("category_needs_review")]
        item = (query.get("item") or "").strip()
        if item:
            rows = self._filter_by_item(rows, item)
        merchant = (query.get("merchant") or "").strip()
        if merchant:
            rows = self._filter_by_merchant(rows, merchant)
        source = (query.get("source") or "").strip()
        if source:
            rows = [row for row in rows if row.get("source") == source]
        rows = sorted(rows, key=_entry_sort_key, reverse=True)
        names = self._names()
        return _json(
            {
                "month": month,
                "entries": [entry_view(row, names) for row in rows],
                "days": planner.day_groups(rows),
                "summary": planner.entries_summary(rows),
            }
        )

    @staticmethod
    def _filter_by_item(rows: list[dict[str, Any]], item: str) -> list[dict[str, Any]]:
        item_norm = policy.normalize(item)
        item_k = policy.table_key(item_norm) or item_norm
        filtered: list[dict[str, Any]] = []
        for row in rows:
            note = str(row.get("note") or row.get("category") or "")
            note_norm = policy.normalize(note)
            if note_norm == item_norm or (policy.table_key(note_norm) or note_norm) == item_k:
                filtered.append(row)
                continue
            rec = _parse_receipt(row.get("receipt"))
            if rec and any(
                policy.table_key(
                    policy.normalize(
                        ln.get("item_key") or ln.get("original") or ln.get("name") or ""
                    )
                )
                == item_k
                or policy.normalize(ln.get("name") or "") == item_norm
                or policy.normalize(ln.get("original") or "") == item_norm
                for ln in (rec.get("lines") or ())
            ):
                filtered.append(row)
        return filtered

    def _filter_by_merchant(
        self, rows: list[dict[str, Any]], merchant: str
    ) -> list[dict[str, Any]]:
        mk = policy.merchant_key(merchant)
        accepted = {mk} if mk else set()
        if "merchants" in store_mod.PARTITIONS:
            for m in self.store.rows("merchants"):
                keys = {m["RowKey"], policy.merchant_key(m.get("name") or "")}
                keys.update(policy.merchant_key(a) or a for a in policy.merchant_aliases(m))
                if mk and mk in keys:
                    accepted.update(k for k in keys if k)
        filtered: list[dict[str, Any]] = []
        for row in rows:
            rec = _parse_receipt(row.get("receipt"))
            rm = str(row.get("merchant") or (rec.get("merchant") if rec else "") or "")
            rmk = row.get("merchant_key") or (policy.merchant_key(rm) if rm else "")
            if (rmk and rmk in accepted) or (not accepted and rm == merchant):
                filtered.append(row)
        return filtered

    def export_csv(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        month = query.get("month") or dates.current_month(now)
        rows = (
            self.store.rows("transactions", "deleted eq false")
            if month == "all"
            else self.core.month_rows(_month(month))
        )
        from falousi.storage import export

        return Response(
            200,
            export.transactions_csv(rows),
            headers={"Content-Disposition": f'attachment; filename="falousi-{month}.csv"'},
            content_type="text/csv; charset=utf-8",
        )

    def add_entry(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        kind = data.get("kind", "free")
        if kind not in FORM_KINDS:
            raise Invalid("kind")
        others: list[dict[str, Any]] = [
            {
                "person": _text(other.get("person"), "person", 40, True),
                "pt": _pt(other.get("amount")),
                "paid": bool(other.get("paid")),
            }
            for other in data.get("others") or []
        ]
        amount = _pt(data.get("amount"))
        if sum(int(other["pt"]) for other in others) > amount:
            raise Invalid("others")
        person = _text(data.get("person", ""), "person", 40)
        if kind in ("to_person", "from_person") and not person:
            raise Invalid("person")
        cat_input = _text(data.get("category", ""), "category", policy.CATEGORY_MAX)
        item = {
            "amount_pt": amount,
            "note": _text(data.get("note", ""), "note"),
            "kind": kind,
            "category": cat_input,
            "category_source": "owner" if cat_input else "",
            "goal_id": _text(data.get("goal_id", ""), "goal", 40),
            "goal": "",
            "person": person,
            "paid_by": _text(data.get("paid_by", ""), "paid_by", 40),
            "others": others,
        }
        self.core._config()
        entry_date = _date(data.get("date") or dates.local_date(now))
        entry_time = _time(data.get("time") or dates.local_time(now.isoformat()))
        account = _text(data.get("account", ""), "account", 40) or self.core.default_account()
        to_account = _text(data.get("to_account", ""), "to_account", 40)
        if kind == "transfer" and (not to_account or to_account == account):
            raise Invalid("to_account")
        known = {row["RowKey"] for row in self.store.rows("accounts")}
        if account not in known or (to_account and to_account not in known):
            raise Invalid("account")
        with self.core.collecting_saved() as saved:
            result = self.core.save_form_entry(
                item,
                account,
                to_account,
                entry_date,
                _text(data.get("id", ""), "id", 64),
                now,
                time=entry_time,
            )
        return _json(result | (self._audit_saved(saved, now) if saved else {}))

    def _understood_view(self, view: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
        accounts = {row["RowKey"]: row["name"] for row in self.core.read_accounts()}
        receipt = view.get("receipt") or {}
        items = [line.get("name", "") for line in (receipt.get("lines") or []) if line.get("name")]
        if not items and len(rows) > 1:
            items = [row.get("note", "") for row in rows if row.get("note")]
        account_id = view.get("account") or ""
        return {
            "amount_pt": view["amount_pt"],
            "merchant": view.get("merchant") or "",
            "items": items,
            "time": view.get("time") or "",
            "account": account_id,
            "account_name": accounts.get(account_id, account_id),
            "note": view.get("note") or "",
        }

    def _audit_saved(self, rows: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
        from falousi.storage.audit import Audit

        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        for row in rows:
            audit.record(run_id, "transactions", row["RowKey"], "add", None, row, now)
        names = self._names()
        view = entry_view(rows[0], names)
        return {
            "entry": view,
            "undo": {"run_id": run_id, "changes": len(rows)},
            "understood": self._understood_view(view, rows),
        }

    def undo_run(self, run_id: str, **_: Any) -> Response:
        from falousi.storage.audit import Audit

        undone = self.agent.undo_run(run_id) if self.agent else Audit(self.store).undo(run_id)
        return _json({"undone": undone})

    def get_entry(self, row_key: str, **_: Any) -> Response:
        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        return _json({"entry": entry_view(row, self._names())})

    def categorize_entry(
        self, row_key: str, *, body: bytes = b"", now: datetime, **_: Any
    ) -> Response:
        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        draft = dict(row)
        if body:
            data = self._body(body)
            if "note" in data:
                draft["note"] = _text(data.get("note", ""), "note")
            if "merchant" in data:
                m = _text(data.get("merchant", ""), "merchant")
                draft["merchant"] = m
                draft["merchant_key"] = policy.merchant_key(m) if m else ""
            if "kind" in data and data["kind"] in CATEGORY_KINDS:
                draft["kind"] = data["kind"]
        return _json({"category": self.core._call_suggest_category(draft, now, force_ai=True)})

    def categorize_entries(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        raw_month = data.get("month") or dates.current_month(now)
        month = "all" if raw_month == "all" else _month(raw_month)
        return _json(self.core.categorize_month(month, now))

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
        parsed: list[dict[str, Any]] = []
        for s in raw_shares:
            if not isinstance(s, dict):
                raise Invalid("shares")
            p_name = _text(s.get("person"), "person", 40, True)
            if s.get("pt") is not None:
                val = s["pt"]
                if (
                    isinstance(val, bool)
                    or not isinstance(val, int)
                    or abs(val) > policy.MAX_STORED_PT
                ):
                    raise Invalid("shares")
                spt = val
            else:
                amt = s.get("amount")
                if amt is None:
                    raise Invalid("shares")
                try:
                    raw_num = float(amt)
                except (TypeError, ValueError) as error:
                    raise Invalid("shares") from error
                spt = -_pt(-raw_num, "shares", 0) if raw_num < 0 else _pt(amt, "shares", 0)
            if spt:
                parsed.append({"person": self.core._person(p_name), "pt": spt})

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

                cat_val = ""
                cat_id = ""
                if data.get("category_id"):
                    node = taxonomy.load_nodes(self.store).get(str(data["category_id"]).strip())
                    if node:
                        cat_id, cat_val = node["id"], node["canonical"]
                if not cat_val and "category" in data:
                    cat_val = self.core.category(
                        _text(data["category"], "category", policy.CATEGORY_MAX)
                    )
                    cat_id = self.core._category_id_of(cat_val) if cat_val else ""
                fields["category"] = cat_val
                fields["category_id"] = cat_id
                fields["category_source"] = "owner" if cat_val else ""
                fields["category_confidence"] = 1.0 if cat_val else 0.0
                fields["category_needs_review"] = False
            else:
                fields["category"] = ""
                fields["category_id"] = ""
                fields["category_source"] = ""
                fields["category_needs_review"] = False
        elif eff_kind not in CATEGORY_KINDS and (row.get("category") or row.get("category_source")):
            fields["category"] = ""
            fields["category_id"] = ""
            fields["category_source"] = ""
            fields["category_needs_review"] = False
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
            if built_v2.get("merchant"):
                self.core.record_merchant(
                    built_v2,
                    day,
                    category=cat,
                    row_key=row_key,
                    amount_pt=eff_amt,
                    kind=eff_kind,
                    note=eff_note,
                    category_source=eff_cat_src,
                )
        elif eff_merchant:
            self.core.record_merchant(
                {"merchant": eff_merchant},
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

    def _bulk_delete_ids(self, audit: Any, run_id: str, ids: list[str], now: datetime) -> int:
        seen: set[str] = set()
        count = 0
        for row_key in ids:
            row = self.store.get("transactions", row_key)
            if not row or row.get("deleted") or row_key in seen:
                continue
            group = row.get("group_id")
            targets = self.store.rows("transactions", f"group_id eq '{group}'") if group else [row]
            for target in targets:
                tk = target["RowKey"]
                if target.get("deleted") or tk in seen:
                    continue
                seen.add(tk)
                audit.write(run_id, "transactions", tk, "delete", {"deleted": True}, now)
                count += 1
        return count

    def _bulk_suggest_ids(self, audit: Any, run_id: str, ids: list[str], now: datetime) -> int:
        seen: set[str] = set()
        count = 0
        for row_key in ids:
            row = self.store.get("transactions", row_key)
            if (
                not row
                or row.get("deleted")
                or row_key in seen
                or row.get("kind") not in CATEGORY_KINDS
            ):
                continue
            seen.add(row_key)
            suggested = self.core._call_suggest_category(row, now, force_ai=True)
            if suggested:
                audit.write(
                    run_id,
                    "transactions",
                    row_key,
                    "edit",
                    {"category": self.core.category(suggested), "category_source": "ai"},
                    now,
                )
                count += 1
        return count

    def _bulk_categorize_ids(
        self, audit: Any, run_id: str, ids: list[str], canonical: str, now: datetime
    ) -> int:
        seen: set[str] = set()
        count = 0
        for row_key in ids:
            row = self.store.get("transactions", row_key)
            if (
                not row
                or row.get("deleted")
                or row_key in seen
                or row.get("kind") not in CATEGORY_KINDS
            ):
                continue
            seen.add(row_key)
            audit.write(
                run_id,
                "transactions",
                row_key,
                "edit",
                {"category": canonical, "category_source": "owner"},
                now,
            )
            self.core.learn(row, {"category": canonical}, now)
            count += 1
        return count

    def bulk_entries(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        from falousi.storage.audit import Audit

        data = self._body(body)
        action = data.get("action")
        if action not in ("delete", "categorize"):
            raise Invalid("action")
        raw_ids = data.get("ids")
        if (
            not isinstance(raw_ids, list)
            or not 1 <= len(raw_ids) <= 100
            or not all(isinstance(x, str) and x.strip() for x in raw_ids)
        ):
            raise Invalid("ids")
        ids = [x.strip()[:64] for x in raw_ids]
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        if action == "delete":
            count = self._bulk_delete_ids(audit, run_id, ids, now)
        elif "category" not in data:
            count = self._bulk_suggest_ids(audit, run_id, ids, now)
        else:
            cat_raw = _text(data.get("category"), "category", policy.CATEGORY_MAX, required=True)
            canonical = self.core.category(cat_raw)
            count = self._bulk_categorize_ids(audit, run_id, ids, canonical, now)
        return _json(
            {
                "ok": True,
                "count": count,
                "undo": {"run_id": run_id, "changes": count} if count else None,
            }
        )

    def delete_entry(self, row_key: str, **_: Any) -> Response:
        removed = self.core.delete_entry(row_key)
        if not removed:
            return _empty(404)
        return _json({"ok": True, "removed": removed})

    def restore_entry(self, row_key: str, **_: Any) -> Response:
        restored = self.core.restore_entry(row_key)
        if not restored:
            return _empty(404)
        return _json({"ok": True, "restored": restored})
