"""Transaction item row construction, reverse SMS merging, and post-save hooks."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi import trace
from falousi.core.shared import (
    CATEGORIZABLE_KINDS,
    SPENDING_KINDS,
    _CoreBase,
    _involves_people,
    _new_enrich,
    _new_income,
    _new_spending,
    _saved_rows,
)
from falousi.domain import dates, policy
from falousi.storage.store import PARTITIONS, time_key


class ItemSaverMixin(_CoreBase):
    """Build transaction rows, apply rules/refunds, merge SMS, and fire collection hooks."""

    def _apply_refund_match(self, item: dict[str, Any], kind: str, day: str) -> dict[str, Any]:
        refund_of = item.get("refund_of", "")
        if kind != "refund" or refund_of:
            return item
        matched = self._match_refund_purchase(item, day)
        if not matched:
            return item
        updated = item | {"refund_of": matched["RowKey"]}
        if updated.get("category_source") != "owner" and matched.get("category"):
            updated |= {"category": matched["category"], "category_source": "rule"}
        if not updated.get("merchant") and matched.get("merchant"):
            updated |= {
                "merchant": matched["merchant"],
                "merchant_key": (
                    matched.get("merchant_key") or policy.merchant_key(matched["merchant"])
                ),
            }
        return updated

    @staticmethod
    def _merchant_rule_fields(
        matched_m: dict[str, Any] | None,
        *,
        cat_applied: bool,
        note_applied: bool,
        kind_applied: bool,
    ) -> dict[str, Any]:
        if not matched_m:
            return {}
        applied = [
            name
            for name, ok in (
                ("category", cat_applied),
                ("kind", kind_applied),
                ("note", note_applied),
            )
            if ok
        ]
        if not applied:
            return {}
        reason = "merchant + amount" if matched_m.get("rule_mode") == "variable" else "merchant"
        out: dict[str, Any] = {
            "memory_rule_id": f"merchant:{matched_m['RowKey']}",
            "memory_source": "rule",
            "memory_reason": reason,
            "memory_fields": json.dumps(applied, ensure_ascii=False),
            "memory_confidence": 1.0,
        }
        if cat_applied:
            out |= {
                "category_source": "rule",
                "category_reason": reason,
                "category_confidence": 1.0,
            }
        return out

    def _has_store_table(self, name: str) -> bool:
        if name not in PARTITIONS:
            return False
        tables = getattr(self.store, "tables", None)
        return True if tables is None else name in tables

    def _apply_mem_category(self, updated: dict[str, Any], kind: str, match: Any) -> bool:
        if (
            kind not in CATEGORIZABLE_KINDS
            or updated.get("category")
            or updated.get("category_source") == "owner"
        ):
            return False
        cid = match.actions.get("category_id", "").strip()
        cname = match.actions.get("category_name", "").strip()
        if not (cid or cname):
            return False
        from falousi import taxonomy

        nodes = taxonomy.load_nodes(self.store)
        node = nodes.get(cid) if cid else taxonomy.resolve_node(nodes, cname)
        if node:
            cid, cname = str(node["id"]), cname or str(node.get("canonical") or "")
        if not cname:
            return False
        updated |= {
            "category": cname,
            "category_id": cid,
            "category_source": "rule",
            "category_rule_id": match.rule_id,
            "category_reason": match.reason,
            "category_confidence": 1.0,
        }
        return True

    def _apply_mem_merchant(
        self, updated: dict[str, Any], match: Any, merchants: list[dict[str, Any]]
    ) -> list[str]:
        changed: list[str] = []
        mid = match.actions.get("merchant_id", "").strip()
        mname = match.actions.get("merchant_name", "").strip()
        if mid and not updated.get("merchant_id"):
            updated["merchant_id"] = mid
            changed.append("merchant_id")
            if not mname:
                found = next((m for m in merchants if str(m.get("RowKey") or "") == mid), None)
                mname = policy.merchant_display_name(found) if found else ""
        if mname and not updated.get("merchant"):
            updated["merchant"] = mname
            updated["merchant_key"] = updated.get("merchant_key") or policy.merchant_key(mname)
            changed.append("merchant")
        return changed

    @staticmethod
    def _merge_mem_fields(existing: Any, added: list[str]) -> str:
        try:
            prev = json.loads(existing) if isinstance(existing, str) and existing else []
        except ValueError:
            prev = []
        merged = sorted({*(prev if isinstance(prev, list) else []), *added})
        return json.dumps(merged, ensure_ascii=False)

    def _apply_memory_rule(
        self,
        item: dict[str, Any],
        kind: str,
        amount_pt: int,
        base: dict[str, Any],
        note: str | None,
    ) -> tuple[dict[str, Any], str, str]:
        eff_note = item["note"] if note is None else note
        if note is not None:
            return item, eff_note, kind
        merchants = self.catalog_merchants() if self._has_store_table("merchants") else []
        stored = self.store.rows("memories") if self._has_store_table("memories") else []
        from falousi.memory import evaluate_memory_rules, merge_missing_legacy

        rules = [*stored, *merge_missing_legacy(stored, merchants)]
        probe = {
            "merchant_id": item.get("merchant_id") or item.get("merchant_key") or "",
            "merchant": item.get("merchant", ""),
            "note": eff_note,
            "raw_note": item.get("raw_note", ""),
            "raw_text": base.get("raw_text", ""),
            "amount_pt": amount_pt,
            "time": base.get("time", ""),
            "date": base.get("date", ""),
            "account": base.get("account", ""),
        }
        match = evaluate_memory_rules(probe, rules, merchants)
        trace.decision(
            "memory_rule_fast_path",
            {"merchant": probe["merchant"], "note": eff_note, "rules": len(rules)},
            {"rule_id": match.rule_id, "reason": match.reason} if match else None,
            matched=match is not None,
        )
        if not match:
            return item, eff_note, kind
        updated = dict(item)
        changed = self._apply_mem_merchant(updated, match, merchants)
        new_note = match.actions.get("note", "").strip()
        if new_note and (not eff_note.strip() or policy.is_raw_bank_label(eff_note)):
            old_note = eff_note.strip()
            if old_note and old_note != new_note and not str(updated.get("raw_note") or "").strip():
                updated["raw_note"] = old_note
            eff_note = new_note
            changed.append("note")
        new_kind = match.actions.get("kind", "").strip()
        if kind == "free" and new_kind == "fixed":
            kind = new_kind
            changed.append("kind")
        if self._apply_mem_category(updated, kind, match):
            changed.append("category")
        if not changed:
            return updated, eff_note, kind
        updated |= {
            "memory_rule_id": match.rule_id,
            "memory_source": "rule",
            "memory_reason": match.reason,
            "memory_fields": self._merge_mem_fields(updated.get("memory_fields"), changed),
            "memory_confidence": 1.0,
        }
        return updated, eff_note, kind

    def _apply_exact_rule(self, item: dict[str, Any], kind: str) -> dict[str, Any]:
        if (
            kind not in CATEGORIZABLE_KINDS
            or item.get("category")
            or item.get("category_source") == "owner"
        ):
            return item
        rm = self._eval_exact_rule(item | {"kind": kind})
        trace.decision(
            "exact_category_rule",
            {"merchant": item.get("merchant", ""), "note": item.get("note", ""), "kind": kind},
            {"rule_id": rm.rule_id, "target": rm.target_path} if rm else None,
            matched=rm is not None,
        )
        if not rm:
            return item
        return item | {
            "category": rm.target_path,
            "category_id": rm.target_category_id,
            "category_source": "rule",
            "category_confidence": 1.0,
            "category_rule_id": rm.rule_id,
            "category_reason": rm.reason,
        }

    def _build_row_doc(
        self,
        base: dict[str, Any],
        entry: dict[str, Any],
        item: dict[str, Any],
        kind: str,
        amount_pt: int,
        my_share_pt: int,
        shares: list[dict[str, Any]],
        note: str | None,
        single_receipt: str,
        now: datetime,
        offset: int,
    ) -> dict[str, Any]:
        item = self._apply_refund_match(item, kind, entry["date"])
        item, eff_note, kind = self._apply_memory_rule(item, kind, amount_pt, base, note)
        item = self._apply_exact_rule(item, kind)
        short_id = uuid4().hex[:8]
        rec_str = item.get("receipt") or single_receipt or ""
        cat = self.category(item["category"])
        cat_id = item.get("category_id") or (self._category_id_of(cat) if cat else "")
        cat_src = (
            item.get("category_source")
            if cat and item.get("category_source") in ("owner", "rule")
            else ""
        )
        doc = base | {
            "RowKey": time_key(dates.epoch_ms(now) + offset, short_id),
            "id": short_id,
            "amount_pt": amount_pt,
            "my_share_pt": my_share_pt,
            "shares": json.dumps(shares, ensure_ascii=False) if shares else "",
            "kind": kind,
            "category": cat,
            "category_id": cat_id,
            "category_source": cat_src,
            "category_confidence": float(
                item.get("category_confidence") or (1.0 if cat_src in ("owner", "rule") else 0.0)
            ),
            "category_rule_id": item.get("category_rule_id") or "",
            "category_reason": item.get("category_reason") or "",
            "merchant": item.get("merchant", ""),
            "merchant_key": item.get("merchant_key", ""),
            "merchant_id": item.get("merchant_id") or item.get("merchant_key") or "",
            "estimated": bool(base["estimated"] or item.get("estimated")),
            "note": eff_note,
            "raw_note": item.get("raw_note", ""),
            "memory_rule_id": item.get("memory_rule_id") or "",
            "memory_source": item.get("memory_source") or "",
            "memory_reason": item.get("memory_reason") or "",
            "memory_fields": item.get("memory_fields") or "",
            "memory_confidence": float(item.get("memory_confidence") or 0.0),
            "to_account": entry["to_account"],
            "goal_id": item["goal_id"],
            "refund_of": item.get("refund_of", ""),
            "goal": item["goal"],
        }
        if rec_str:
            doc["receipt"] = rec_str
        return doc

    def _record_row_merchant_and_prices(
        self,
        row: dict[str, Any],
        src_item: dict[str, Any],
        *,
        allow_store_type: bool = False,
    ) -> None:
        receipt_dict = None
        if row.get("receipt"):
            try:
                parsed = json.loads(row["receipt"])
                receipt_dict = parsed if isinstance(parsed, dict) else None
            except ValueError:
                receipt_dict = None
        merchant_payload: dict[str, Any] | None = None
        if receipt_dict is not None:
            if receipt_dict.get("merchant"):
                merchant_payload = receipt_dict
        elif row.get("merchant"):
            merchant_payload = {"merchant": row["merchant"]}
            if allow_store_type:
                merchant_payload["store_type"] = src_item.get("merchant_detail", "")
        if merchant_payload is not None:
            self.record_merchant(
                merchant_payload,
                row["date"],
                category=row.get("category", ""),
                spoken=src_item.get("merchant_spoken", ""),
                row_key=row["RowKey"],
                amount_pt=row["amount_pt"],
                kind=row["kind"],
                note=row.get("note", ""),
                category_source=row.get("category_source", ""),
            )
        if receipt_dict is not None:
            self.learn_prices(receipt_dict, row["date"], row_key=row["RowKey"])

    def _collect_save_hooks(
        self,
        entry: dict[str, Any],
        rows: list[dict[str, Any]],
        stored_rows: list[dict[str, Any]],
        now: datetime,
    ) -> None:
        reimb_prop = None
        if len(stored_rows) == 1 and stored_rows[0]["kind"] in (
            "free",
            "fixed",
            "income",
            "from_person",
        ):
            reimb_prop = self._check_reimbursement(stored_rows[0], now)
            if reimb_prop:
                entry["_reimburse_proposal"] = reimb_prop
        collected = _new_income.get()
        if collected is not None and self.mode() == "income":
            skip_ids = {reimb_prop["transfer_id"]} if reimb_prop else set()
            collected += [
                row["RowKey"]
                for row in rows
                if row["kind"] == "income"
                and row["amount_pt"] > 0
                and row["RowKey"] not in skip_ids
            ]
        rec_rows = [row for row in rows if row.get("receipt")]
        if rec_rows:
            self._remember_receipt(rec_rows[-1]["RowKey"], now)
        spending = _new_spending.get()
        if spending is not None:
            spending += [
                row["RowKey"] for row in rows if row["kind"] == "free" and row["amount_pt"] > 0
            ]
        enrich = _new_enrich.get()
        if enrich is not None:
            enrich += [
                row["RowKey"]
                for row in stored_rows
                if (
                    row.get("category_source") not in ("owner", "rule")
                    and row["kind"] in CATEGORIZABLE_KINDS
                    and not row.get("category")
                )
                or bool(row.get("receipt"))
            ]

    def _expand_item_rows(
        self,
        base: dict[str, Any],
        entry: dict[str, Any],
        balances: dict[str, int],
        now: datetime,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any] | None]]:
        items = entry["items"]
        single_receipt = entry.get("receipt", "") if len(items) == 1 else ""
        rows: list[dict[str, Any]] = []
        row_items: list[dict[str, Any] | None] = []

        def emit(
            item: dict[str, Any],
            kind: str,
            amount_pt: int,
            my_share_pt: int,
            shares: list[dict[str, Any]],
            note: str | None = None,
            src: dict[str, Any] | None = None,
        ) -> None:
            doc = self._build_row_doc(
                base,
                entry,
                item,
                kind,
                amount_pt,
                my_share_pt,
                shares,
                note,
                single_receipt,
                now,
                len(rows),
            )
            rows.append(doc)
            row_items.append(src)
            for share in shares:
                balances[share["person"]] = balances.get(share["person"], 0) + share["pt"]

        for item in items:
            amount = item["amount_pt"]
            if item["kind"] in ("to_person", "from_person"):
                sign = 1 if item["kind"] == "to_person" else -1
                pkey = self._person(
                    item["person"],
                    item.get("person_friend_id", ""),
                    item.get("person_friend_handle", ""),
                )
                emit(
                    item, item["kind"], amount, 0, [{"person": pkey, "pt": sign * amount}], src=item
                )
            elif item.get("paid_by"):
                pkey = self._person(
                    item["paid_by"],
                    item.get("paid_by_friend_id", ""),
                    item.get("paid_by_friend_handle", ""),
                )
                emit(item, item["kind"], 0, amount, [{"person": pkey, "pt": -amount}], src=item)
            else:
                shares: list[dict[str, Any]] = []
                for other in item.get("others") or []:
                    key = self._person(
                        other["person"],
                        other.get("friend_user_id", ""),
                        other.get("friend_handle", ""),
                    )
                    if other["paid"]:
                        missing = max(0, other["pt"] - max(0, -balances.get(key, 0)))
                        if missing:
                            emit(
                                item,
                                "from_person",
                                missing,
                                0,
                                [{"person": key, "pt": -missing}],
                                other["person"],
                            )
                    shares.append({"person": key, "pt": other["pt"]})
                emit(
                    item,
                    item["kind"],
                    amount,
                    amount - sum(share["pt"] for share in shares),
                    shares,
                    src=item,
                )
        return rows, row_items

    def _save_items(
        self, entry: dict[str, Any], now: datetime
    ) -> tuple[list[dict[str, Any]], dict[str, int] | None]:
        items = entry["items"]
        people = _involves_people(items)
        balances = (
            policy.person_balances(self.store.rows("transactions", "deleted eq false"))
            if people
            else {}
        )
        base: dict[str, Any] = {
            "created_utc": now.isoformat(),
            "date": entry["date"],
            "time": entry.get("time") or dates.local_time(now.isoformat()),
            "raw_text": entry["raw_text"],
            "source": entry["source"],
            "channel": entry["channel"],
            "account": entry["account"],
            "message_id": entry["message_id"],
            "estimated": entry["action"] == "balance",
            "group_id": uuid4().hex[:8] if people else "",
            "guess": entry.get("guess", ""),
            "agent_run_id": "",
            "sms_matched": bool(entry.get("sms_matched")),
            "sms_ref": entry.get("sms_ref", ""),
            "sms_text": entry.get("sms_text", ""),
            "reimbursed_by": "",
            "reimbursed_of": "",
            "deleted": False,
        }
        rows, row_items = self._expand_item_rows(base, entry, balances, now)
        stored_rows = [{k: v for k, v in row.items() if k != "goal"} for row in rows]
        if (
            entry.get("source") != "sms"
            and entry.get("action") != "balance"
            and len(stored_rows) == 1
            and stored_rows[0]["kind"] in SPENDING_KINDS
            and not stored_rows[0].get("shares")
        ):
            single_rec = stored_rows[0].get("receipt") or ""
            merged_sms = self._try_reverse_sms_match(
                stored_rows[0], entry, receipt_json=single_rec, now=now
            )
            if merged_sms:
                self._record_row_merchant_and_prices(merged_sms, row_items[0] or {})
                saved_out = _saved_rows.get()
                if saved_out is not None:
                    saved_out.append(merged_sms)
                return [merged_sms], None
        self.store.add_transactions(stored_rows)
        for row, src_item in zip(stored_rows, row_items, strict=True):
            if src_item is not None and row["kind"] in SPENDING_KINDS:
                self._record_row_merchant_and_prices(row, src_item, allow_store_type=True)
        saved_out = _saved_rows.get()
        if saved_out is not None:
            saved_out.extend(stored_rows)
        self._collect_save_hooks(entry, rows, stored_rows, now)
        self._emit_friend_splits(stored_rows, row_items, now)
        return rows, balances if people else None
