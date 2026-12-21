"""Guarded write tool handlers: ledger mutations and category restructuring."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date as date_cls
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi.agent.tools.meta_ops import (
    ASK_FIRST,
    MAX_UNASKED_CHANGES,
    Guard,
    MetaOpsMixin,
    _NoGuard,
)
from falousi.domain import dates, policy
from falousi.domain.money import to_pt
from falousi.storage.store import transaction_row

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _valid_iso_date(value: Any) -> str | None:
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        return None
    try:
        return date_cls.fromisoformat(value).isoformat()
    except ValueError:
        return None


class WriteOpsMixin(MetaOpsMixin):
    """Guarded transaction and category write tools writing through the audit log."""

    def _input_key(self, label: str) -> str:
        raise NotImplementedError

    def _writer(self, run_id: str, now: datetime) -> Callable[[str, str, dict[str, Any]], None]:
        return lambda table, row, fields: self.audit.write(
            run_id, table, row, "category", fields, now
        )

    def _resolve_account(self, given: str | None) -> str | None:
        needle = (given or "").strip()
        if not needle:
            return None
        needle_low = needle.casefold()
        needle_norm = policy.normalize(needle)
        active = [row for row in self.core.read_accounts() if not row.get("archived")]
        for row in active:
            if row["RowKey"].casefold() == needle_low:
                return row["RowKey"]
        for row in active:
            name = row.get("name", "")
            if name.casefold() == needle_low or (
                needle_norm and policy.normalize(name) == needle_norm
            ):
                return row["RowKey"]
        return None

    @staticmethod
    def _apply_income_edit(row: dict[str, Any], args: Any, fields: dict[str, Any]) -> None:
        if args.amount is not None:
            eff_amount = to_pt(args.amount)
        elif row["amount_pt"] == 0 and row.get("my_share_pt"):
            eff_amount = row["my_share_pt"]
        else:
            eff_amount = row["amount_pt"]
        if args.amount is not None or row["amount_pt"] != eff_amount:
            fields["amount_pt"] = eff_amount
        if "kind" in fields or args.amount is not None:
            fields["my_share_pt"] = eff_amount
        if "kind" in fields:
            fields |= {
                "category": "",
                "category_source": "",
                "goal_id": "",
                "refund_of": "",
                "to_account": "",
                "shares": "",
            }
        elif args.category is not None:
            fields |= {"category": "", "category_source": ""}

    def _apply_edit_kind_and_amount(
        self,
        row: dict[str, Any],
        args: Any,
        fields: dict[str, Any],
        run_id: str,
        now: datetime,
    ) -> str | None:
        if args.kind is not None and args.kind != row["kind"]:
            if row["kind"] in ("to_person", "from_person"):
                return "Can't change kind of a person transfer."
            fields["kind"] = args.kind
        eff_kind = args.kind or row["kind"]
        if eff_kind == "income":
            self._apply_income_edit(row, args, fields)
            return None
        if args.amount is not None:
            corrected = policy.corrected_fields(row, to_pt(args.amount))
            if corrected is None:
                return "Other people's parts no longer fit in that amount."
            fields |= corrected
        if args.category is not None:
            fields["category"] = self.core.category(args.category, self._writer(run_id, now))
        if "kind" in fields:
            for key in ("goal_id", "refund_of", "to_account"):
                if row.get(key):
                    fields[key] = ""
        return None

    def _merchant_fields(self, raw: str | None) -> dict[str, str]:
        merchant = (raw or "").strip()[:80]
        if not merchant:
            return {"merchant": "", "merchant_key": "", "merchant_id": ""}
        resolved = self.core.resolve_merchant(merchant, allow_llm=False)
        matched = resolved.get("row")
        if matched is not None:
            mk = str(matched["RowKey"])
            return {
                "merchant": str(matched.get("name") or merchant)[:80],
                "merchant_key": mk,
                "merchant_id": mk,
            }
        return {
            "merchant": merchant,
            "merchant_key": str(resolved.get("key") or policy.merchant_key(merchant)),
            "merchant_id": "",
        }

    def _edit_fields(
        self,
        row: dict[str, Any],
        args: Any,
        run_id: str,
        now: datetime,
    ) -> tuple[dict[str, Any] | None, str | None]:
        fields: dict[str, Any] = {}
        if args.date is not None:
            valid_date = _valid_iso_date(args.date)
            if not valid_date:
                return None, "Invalid date; use YYYY-MM-DD."
            fields["date"] = valid_date
        if args.account is not None:
            resolved_acc = self._resolve_account(args.account)
            if not resolved_acc:
                return None, f"Unknown account: {args.account}."
            fields["account"] = resolved_acc
        if args.note is not None:
            fields["note"] = args.note
        if args.merchant is not None:
            fields |= self._merchant_fields(args.merchant)
        err = self._apply_edit_kind_and_amount(row, args, fields, run_id, now)
        if err:
            return None, err
        return fields, None

    def _tool_AddTransaction(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        if args.date is not None:
            entry_date = _valid_iso_date(args.date)
            if not entry_date:
                return {"error": "Invalid date; use YYYY-MM-DD."}
        else:
            entry_date = dates.local_date(now)
        if args.account is not None:
            account = self._resolve_account(args.account)
            if not account:
                return {"error": f"Unknown account: {args.account}."}
        else:
            account = self.core.default_account()
        guard = self._guard(run_id)
        if refused := guard.refuse():
            return refused
        category = (
            ""
            if args.kind == "income"
            else self.core.category(args.category, self._writer(run_id, now))
        )
        merchant_fields = self._merchant_fields(args.merchant) if args.merchant else {}
        row = transaction_row(
            now,
            uuid4().hex[:8],
            date=entry_date,
            amount_pt=to_pt(args.amount),
            my_share_pt=to_pt(args.amount),
            kind=args.kind,
            category=category,
            note=args.note,
            source="agent",
            channel="system",
            account=account,
            message_id=run_id,
            agent_run_id=run_id,
        )
        fields = {"PartitionKey": "t"} | row | merchant_fields
        key = fields["RowKey"]
        self.store.add_transactions([{k: v for k, v in fields.items() if k != "PartitionKey"}])
        self.audit.record(run_id, "transactions", key, "add", None, fields, now)
        guard.done(entry_id=key)
        return {"ok": True, "id": key}

    def _tool_EditTransaction(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        row = self.store.get("transactions", args.id)
        if not row or row.get("deleted"):
            return {"error": "No such entry."}
        if refused := self._guard(run_id).refuse(entry_id=args.id):
            return refused
        fields, err = self._edit_fields(row, args, run_id, now)
        if err:
            return {"error": err}
        self.audit.write(run_id, "transactions", args.id, "edit", fields, now)
        self._guard(run_id).done()
        return {"ok": True}

    def _tool_DeleteTransaction(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        row = self.store.get("transactions", args.id)
        if not row:
            return {"error": "No such entry."}
        if refused := self._guard(run_id).refuse(entry_id=args.id):
            return refused
        self.audit.write(run_id, "transactions", args.id, "delete", {"deleted": True}, now)
        self._guard(run_id).done()
        return {"ok": True}

    def _tool_MergeCategories(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        source = self._input_key(args.from_label)
        target = policy.category_key(policy.category_path(args.to_label))
        if not source or not target or policy.in_category(args.to_label, source):
            return {"error": "Those categories can't be merged."}
        moving = [
            row
            for row in self.store.rows("transactions", "deleted eq false")
            if policy.in_category(row.get("category", ""), source)
        ]
        if refused := self._guard(run_id).refuse(count=len(moving)):
            return refused
        moved, to_path = self.core.merge_category(self.audit, run_id, source, args.to_label, now)
        self._guard(run_id).done(moved)
        return {"ok": True, "moved": moved, "into": to_path}

    def _tool_RestructureCategories(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        from falousi.categories import apply_category_command, preview_category_command

        preview = preview_category_command(self.core, args.instruction, now=now)
        if not preview.get("operations"):
            return {"error": "Could not resolve any category operation from that instruction."}
        if refused := self._guard(run_id).refuse(count=max(1, preview.get("affected_entries", 0))):
            return refused
        res = apply_category_command(self.core, preview["operations"], now=now)
        self._guard(run_id).done(max(1, preview.get("affected_entries", 0)))
        return {"ok": True, "summary": preview.get("summary", ""), **res}

    def _build_split_line(self, idx: int, sl: Any, writer: Any) -> dict[str, Any]:
        cat = self.core.category(sl.category, writer)
        cat_id = self.core._category_id_of(cat) if cat else ""
        raw_name = (sl.name or "").strip()
        name = raw_name or (policy.stored_parts(cat) or [cat])[-1]
        ik = policy.table_key(policy.normalize(raw_name))[:80] if raw_name else ""
        pt_val = to_pt(sl.amount)
        return {
            "id": f"l{idx}",
            "name": name[:80],
            "original": raw_name[:120],
            "item_key": ik,
            "qty": 1,
            "unit": "each",
            "unit_pt": pt_val,
            "pt": pt_val,
            "category": cat,
            "category_id": cat_id,
            "category_source": "owner" if cat else "",
            "price_source": "owner",
        }

    def _base_split_receipt(
        self, row: dict[str, Any], lines: list[dict[str, Any]], gross_pt: int
    ) -> dict[str, Any]:
        old_raw = None
        if row.get("receipt"):
            try:
                old_raw = json.loads(row["receipt"])
            except (TypeError, ValueError):
                old_raw = None
        base_rec = policy.receipt_v2(old_raw if isinstance(old_raw, dict) else {})
        return policy.receipt_v2(
            base_rec
            | {
                "merchant": base_rec.get("merchant") or row.get("merchant") or "",
                "lines": lines,
                "stated_total_pt": gross_pt,
            }
        )

    def _remainder_patch(self, remainder_category: str | None, writer: Any) -> dict[str, Any]:
        if remainder_category is None:
            return {}
        rem_cat = self.core.category(remainder_category, writer)
        rem_cid = self.core._category_id_of(rem_cat) if rem_cat else ""
        return {
            "category": rem_cat,
            "category_id": rem_cid,
            "category_source": "owner" if rem_cat else "",
            "category_needs_review": False,
        }

    def _tool_SplitEntryCategories(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        from falousi import categorizer

        row = self.store.get("transactions", args.id)
        if not row or row.get("deleted"):
            return {"error": "No such entry."}
        if row.get("kind") not in ("free", "fixed", "goal", "refund"):
            return {"error": "Only spending or refund entries can be split across categories."}
        if refused := self._guard(run_id).refuse(entry_id=args.id):
            return refused
        gross_pt = policy.display_amount(row)
        if sum(to_pt(s.amount) for s in args.slices) > gross_pt:
            return {"error": "Split slice amounts exceed the entry total."}
        writer = self._writer(run_id, now)
        lines = [self._build_split_line(idx, sl, writer) for idx, sl in enumerate(args.slices, 1)]
        v2 = self._base_split_receipt(row, lines, gross_pt)
        patch: dict[str, Any] = {"receipt": json.dumps(v2, ensure_ascii=False)} | (
            self._remainder_patch(args.remainder_category, writer)
        )
        self.audit.write(run_id, "transactions", args.id, "split_categories", patch, now)
        if categorizer.learn_receipt_lines(self.store, v2, row.get("kind", "free"), now):
            self.core._learned = None
        self._guard(run_id).done()
        return {
            "ok": True,
            "id": args.id,
            "slices": len(lines),
            "remainder_pt": max(0, gross_pt - v2["total_pt"]),
        }


__all__ = [
    "ASK_FIRST",
    "MAX_UNASKED_CHANGES",
    "Guard",
    "WriteOpsMixin",
    "_NoGuard",
    "_valid_iso_date",
]
