"""Transaction saving, form entries, refunds, shared settlements, imports, and trades."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any
from uuid import uuid4

from falousi import dates, messages, policy
from falousi.core.shared import (
    CATEGORIZABLE_KINDS,
    SPENDING_KINDS,
    _CoreBase,
    _involves_people,
    _new_enrich,
    _new_income,
    _new_spending,
    _saved_rows,
    _trade_fields,
)
from falousi.money import fmt
from falousi.store import time_key, transaction_row


class LedgerFlowMixin(_CoreBase):
    """Handle persistence of transactions, shared bills, imports, trades, and valuations."""

    @contextmanager
    def collecting_income(self) -> Generator[list[str]]:
        """Collect income keys saved inside this block for off-request split proposals."""
        keys: list[str] = []
        token = _new_income.set(keys)
        try:
            yield keys
        finally:
            _new_income.reset(token)

    @contextmanager
    def collecting_spending(self) -> Generator[list[str]]:
        """Collect free-spending keys saved inside this block for Agent.check_entries."""
        keys: list[str] = []
        token = _new_spending.set(keys)
        try:
            yield keys
        finally:
            _new_spending.reset(token)

    @contextmanager
    def collecting_enrich(self) -> Generator[list[str]]:
        """Collect transaction keys queued for background categorization/enrichment."""
        keys: list[str] = []
        token = _new_enrich.set(keys)
        try:
            yield keys
        finally:
            _new_enrich.reset(token)

    @contextmanager
    def collecting_saved(self) -> Generator[list[dict[str, Any]]]:
        """Collect transaction rows written via _save_items inside this block."""
        rows: list[dict[str, Any]] = []
        token = _saved_rows.set(rows)
        try:
            yield rows
        finally:
            _saved_rows.reset(token)

    def _set_deleted(self, row_key: str, deleted: bool) -> int:
        row = self.store.get("transactions", row_key)
        if not row or bool(row.get("deleted")) == deleted:
            return 0
        group = row.get("group_id")
        together = self.store.rows("transactions", f"group_id eq '{group}'") if group else [row]
        targets = [each for each in together if bool(each.get("deleted")) != deleted]
        for each in targets:
            self.store.merge("transactions", each["RowKey"], {"deleted": deleted})
        return len(targets)

    def delete_entry(self, row_key: str) -> int:
        """Soft-delete an entry and its group siblings; return number of rows updated."""
        return self._set_deleted(row_key, True)

    def restore_entry(self, row_key: str) -> int:
        """Restore a soft-deleted entry and its group siblings; return count restored."""
        return self._set_deleted(row_key, False)

    def save_form_entry(
        self,
        item: dict[str, Any],
        account: str,
        to_account: str,
        entry_date: str,
        message_id: str,
        now: datetime,
        time: str = "",
    ) -> dict[str, Any]:
        """Form entries are typed, so they save immediately without confirmation."""
        entry = {
            "action": item["kind"] if item["kind"] in ("income", "transfer") else "add",
            "items": [item],
            "account": account,
            "to_account": to_account,
            "raw_text": item["note"],
            "source": "form",
            "channel": "web",
            "message_id": message_id or uuid4().hex[:8],
            "date": entry_date,
            "time": time,
        }
        rows, _ = self._save_items(entry, now)
        month = self._free(now)
        return {
            "saved": len(rows),
            "remaining_pt": month.remaining_pt,
            "budget_pt": month.budget_pt,
            "alerts": self._alerts(
                month, [row["category"] for row in rows if row["kind"] == "free"], now
            ),
        }

    def settle_person(self, key: str, balance: int, now: datetime) -> None:
        """Forgive what they owe (my free spending) or keep what I hold (income)."""
        name = (self.store.get("people", key) or {}).get("name", key)
        kind, mine = ("free", balance) if balance > 0 else ("income", 0)
        short_id = uuid4().hex[:8]
        row = transaction_row(
            now,
            short_id,
            date=dates.local_date(now),
            amount_pt=0,
            my_share_pt=mine,
            shares=json.dumps([{"person": key, "pt": -balance}], ensure_ascii=False),
            kind=kind,
            note=name,
            source="form",
            channel="web",
            account=self.default_account(),
            message_id=short_id,
        )
        self.store.add_transactions([row])

    def mark_duplicates(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Flag import rows likely already logged by date/amount or identical SMS text."""
        if not rows:
            return rows
        first = min(date.fromisoformat(row["date"]) for row in rows) - timedelta(days=1)
        last = max(date.fromisoformat(row["date"]) for row in rows) + timedelta(days=1)
        near = f"date ge '{first.isoformat()}' and date le '{last.isoformat()}'"
        live = self.store.rows(
            "transactions", f"deleted eq false and (({near}) or source eq 'sms')"
        )
        days: dict[int, list[date]] = {}
        for row in live:
            days.setdefault(row["amount_pt"], []).append(date.fromisoformat(row["date"]))
        texts = {
            row["raw_text"] for row in live if row.get("source") == "sms" and row.get("raw_text")
        }
        for row in rows:
            day = date.fromisoformat(row["date"])
            is_near = any(abs((day - other).days) <= 1 for other in days.get(row["amount_pt"], []))
            row["duplicate"] = is_near or bool(row["raw_text"] and row["raw_text"] in texts)
        return rows

    def save_import(
        self,
        rows: list[dict[str, Any]],
        source: str,
        now: datetime,
        import_id: str | None = None,
    ) -> dict[str, Any]:
        """Save checked rows as one idempotent import batch."""
        batch_id = import_id or uuid4().hex[:12]
        earlier = self.store.rows("transactions", f"import_id eq '{batch_id}'")
        if earlier:
            now = datetime.fromisoformat(earlier[0]["created_utc"])
        categories: dict[str, str] = {}
        saved: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            short_id = hashlib.sha256(f"{batch_id}-{index}".encode()).hexdigest()[:8]
            label = row["category"]
            if label not in categories:
                categories[label] = self.category(label)
            saved.append(
                transaction_row(
                    now,
                    short_id,
                    index,
                    date=row["date"],
                    amount_pt=row["amount_pt"],
                    my_share_pt=row["amount_pt"],
                    kind=row["kind"],
                    category=categories[label],
                    note=row["note"],
                    raw_text=row["raw_text"],
                    source=source,
                    channel="web",
                    account=row["account"],
                    to_account=row["to_account"],
                    message_id=batch_id,
                    import_id=batch_id,
                )
            )
        self.store.add_transactions(saved, overwrite=True)
        return {"import_id": batch_id, "saved": len(saved)}

    def imports(self) -> list[dict[str, Any]]:
        """Every import batch newest first with live row counts and kind totals."""
        batches: dict[str, dict[str, Any]] = {}
        for row in self.store.rows("transactions", "import_id gt ''"):
            batch = batches.setdefault(
                row["import_id"],
                {
                    "id": row["import_id"],
                    "source": row["source"],
                    "created_utc": row["created_utc"],
                    "count": 0,
                    "live": 0,
                    "totals": {},
                },
            )
            batch["count"] += 1
            if not row["deleted"]:
                batch["live"] += 1
                batch["totals"][row["kind"]] = (
                    batch["totals"].get(row["kind"], 0) + row["amount_pt"]
                )
        return sorted(batches.values(), key=lambda batch: batch["created_utc"], reverse=True)

    def undo_import(self, import_id: str) -> int:
        rows = self.store.rows("transactions", f"import_id eq '{import_id}' and deleted eq false")
        self.store.mark_deleted([row["RowKey"] for row in rows])
        return len(rows)

    def save_trade(
        self,
        trade: dict[str, Any],
        trade_date: str,
        source: str,
        source_ref: str,
        now: datetime,
        account: str | None = None,
    ) -> None:
        short_id = uuid4().hex[:8]
        chosen = account or trade.get("account") or self.default_investment_account()
        self.store.merge(
            "trades",
            time_key(dates.epoch_ms(now), short_id),
            {
                "account": chosen,
                "ticker": trade["ticker"],
                "side": trade["side"],
                "quantity": float(trade["quantity"]),
                "price_pt": trade["price_pt"],
                "fees_pt": trade.get("fees_pt", 0),
                "trade_date": trade_date,
                "source": source,
                "source_ref": source_ref,
                "deleted": False,
            },
        )

    def save_valuation(
        self,
        account: str,
        ticker: str,
        value_pt: int,
        as_of: str,
        source: str,
        now: datetime,
        **extras: Any,
    ) -> None:
        self._config()
        short_id = uuid4().hex[:8]
        fields = {
            "account": account,
            "ticker": ticker,
            "value_pt": value_pt,
            "as_of": as_of,
            "source": source,
        } | extras
        self.store.merge("valuations", time_key(dates.epoch_ms(now), short_id), fields)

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
        rows: list[dict[str, Any]] = []

        def add(
            item: dict[str, Any],
            kind: str,
            amount_pt: int,
            my_share_pt: int,
            shares: list[dict[str, Any]],
            note: str | None = None,
        ) -> None:
            refund_of = item.get("refund_of", "")
            matched = (
                self._match_refund_purchase(item, entry["date"])
                if kind == "refund" and not refund_of
                else None
            )
            if matched:
                refund_of = matched["RowKey"]
                if item.get("category_source") != "owner" and matched.get("category"):
                    item = item | {"category": matched["category"], "category_source": "rule"}
                if not item.get("merchant") and matched.get("merchant"):
                    item = item | {
                        "merchant": matched["merchant"],
                        "merchant_key": (
                            matched.get("merchant_key") or policy.merchant_key(matched["merchant"])
                        ),
                    }
            short_id = uuid4().hex[:8]
            rec_str = item.get("receipt") or (entry.get("receipt") if len(items) == 1 else "") or ""
            if (
                kind in CATEGORIZABLE_KINDS
                and not item.get("category")
                and item.get("category_source") != "owner"
            ):
                rm = self._eval_exact_rule(item | {"kind": kind})
                if rm:
                    item = item | {
                        "category": rm.target_path,
                        "category_id": rm.target_category_id,
                        "category_source": "rule",
                        "category_confidence": 1.0,
                        "category_rule_id": rm.rule_id,
                    }
            cat = self.category(item["category"])
            cat_id = item.get("category_id") or (self._category_id_of(cat) if cat else "")
            cat_src = (
                item.get("category_source")
                if cat and item.get("category_source") in ("owner", "rule")
                else ""
            )
            row_doc = base | {
                "RowKey": time_key(dates.epoch_ms(now) + len(rows), short_id),
                "id": short_id,
                "amount_pt": amount_pt,
                "my_share_pt": my_share_pt,
                "shares": json.dumps(shares, ensure_ascii=False) if shares else "",
                "kind": kind,
                "category": cat,
                "category_id": cat_id,
                "category_source": cat_src,
                "category_confidence": float(
                    item.get("category_confidence")
                    or (1.0 if cat_src in ("owner", "rule") else 0.0)
                ),
                "category_rule_id": item.get("category_rule_id") or "",
                "merchant": item.get("merchant", ""),
                "merchant_key": item.get("merchant_key", ""),
                "estimated": bool(base["estimated"] or item.get("estimated")),
                "note": item["note"] if note is None else note,
                "to_account": entry["to_account"],
                "goal_id": item["goal_id"],
                "refund_of": refund_of,
                "goal": item["goal"],
            }
            if rec_str:
                row_doc["receipt"] = rec_str
            rows.append(row_doc)
            for share in shares:
                balances[share["person"]] = balances.get(share["person"], 0) + share["pt"]

        row_items: list[dict[str, Any] | None] = []
        for item in items:
            amount = item["amount_pt"]
            if item["kind"] == "to_person":
                add(
                    item,
                    "to_person",
                    amount,
                    0,
                    [{"person": self._person(item["person"]), "pt": amount}],
                )
                row_items.append(item)
            elif item["kind"] == "from_person":
                add(
                    item,
                    "from_person",
                    amount,
                    0,
                    [{"person": self._person(item["person"]), "pt": -amount}],
                )
                row_items.append(item)
            elif item.get("paid_by"):
                add(
                    item,
                    item["kind"],
                    0,
                    amount,
                    [{"person": self._person(item["paid_by"]), "pt": -amount}],
                )
                row_items.append(item)
            else:
                shares: list[dict[str, Any]] = []
                for other in item.get("others") or []:
                    key = self._person(other["person"])
                    if other["paid"]:
                        missing = max(0, other["pt"] - max(0, -balances.get(key, 0)))
                        if missing:
                            add(
                                item,
                                "from_person",
                                missing,
                                0,
                                [{"person": key, "pt": -missing}],
                                other["person"],
                            )
                            row_items.append(None)
                    shares.append({"person": key, "pt": other["pt"]})
                add(
                    item,
                    item["kind"],
                    amount,
                    amount - sum(share["pt"] for share in shares),
                    shares,
                )
                row_items.append(item)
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
                src_item = row_items[0] or {}
                if single_rec:
                    try:
                        rec_d = json.loads(single_rec)
                        self.learn_prices(rec_d, merged_sms["date"], row_key=merged_sms["RowKey"])
                        if rec_d.get("merchant"):
                            self.record_merchant(
                                rec_d,
                                merged_sms["date"],
                                category=merged_sms.get("category", ""),
                                spoken=src_item.get("merchant_spoken", ""),
                                row_key=merged_sms["RowKey"],
                                amount_pt=merged_sms["amount_pt"],
                                kind=merged_sms["kind"],
                                note=merged_sms.get("note", ""),
                                category_source=merged_sms.get("category_source", ""),
                            )
                    except ValueError:
                        pass
                elif merged_sms.get("merchant"):
                    self.record_merchant(
                        {"merchant": merged_sms["merchant"]},
                        merged_sms["date"],
                        category=merged_sms.get("category", ""),
                        spoken=src_item.get("merchant_spoken", ""),
                        row_key=merged_sms["RowKey"],
                        amount_pt=merged_sms["amount_pt"],
                        kind=merged_sms["kind"],
                        note=merged_sms.get("note", ""),
                        category_source=merged_sms.get("category_source", ""),
                    )
                saved_out = _saved_rows.get()
                if saved_out is not None:
                    saved_out.append(merged_sms)
                return [merged_sms], None
        self.store.add_transactions(stored_rows)
        for row, src_item in zip(stored_rows, row_items, strict=True):
            if src_item is None or row["kind"] not in SPENDING_KINDS:
                continue
            row_receipt = None
            if row.get("receipt"):
                try:
                    row_receipt = json.loads(row["receipt"])
                except ValueError:
                    row_receipt = None
            if isinstance(row_receipt, dict):
                if row_receipt.get("merchant"):
                    self.record_merchant(
                        row_receipt,
                        row["date"],
                        category=row["category"],
                        spoken=src_item.get("merchant_spoken", ""),
                        row_key=row["RowKey"],
                        amount_pt=row["amount_pt"],
                        kind=row["kind"],
                        note=row["note"],
                        category_source=row.get("category_source", ""),
                    )
                self.learn_prices(row_receipt, row["date"], row_key=row["RowKey"])
            elif row.get("merchant"):
                self.record_merchant(
                    {
                        "merchant": row["merchant"],
                        "store_type": src_item.get("merchant_detail", ""),
                    },
                    row["date"],
                    category=row["category"],
                    spoken=src_item.get("merchant_spoken", ""),
                    row_key=row["RowKey"],
                    amount_pt=row["amount_pt"],
                    kind=row["kind"],
                    note=row["note"],
                    category_source=row.get("category_source", ""),
                )
        saved_out = _saved_rows.get()
        if saved_out is not None:
            saved_out.extend(stored_rows)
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
        return rows, balances if people else None

    def _save_trade(self, entry: dict[str, Any], now: datetime) -> str:
        self.save_trade(entry["trade"], entry["date"], entry["source"], entry["message_id"], now)
        return messages.SAVED_TRADE.format(**_trade_fields(entry["trade"]))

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
            row["category"]
            for row in rows
            if row["kind"] == "free" and policy.my_share(row) and not earlier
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
        kinds = {row["kind"] for row in rows}
        first_item = items[0] if items else {}
        if len(rows) > 1:
            lines = "\n".join(messages.item_line(row["amount_pt"], row["note"]) for row in rows)
            main = messages.SAVED_MANY.format(n=len(rows), lines=lines, **amounts)
        elif first["kind"] == "income":
            main = messages.SAVED_INCOME.format(amount=fmt(first["amount_pt"]))
        elif first["kind"] == "transfer":
            account = self.store.get("accounts", first["to_account"])["name"]
            main = messages.SAVED_TRANSFER.format(amount=fmt(first["amount_pt"]), account=account)
        elif first["kind"] == "goal":
            main = messages.SAVED_GOAL.format(
                what=messages.what(first["amount_pt"], first["note"]), goal=first["goal"]
            )
        elif first["kind"] == "refund":
            main = messages.SAVED_REFUND.format(
                what=messages.what(first["amount_pt"], first["note"]), **amounts
            )
        elif action == "balance":
            main = messages.BALANCE_SAVED.format(gap=fmt(first["amount_pt"]), **amounts)
        elif first.get("estimated") and first["kind"] == "free":
            if first_item.get("merchant_matched") and first.get("merchant"):
                detail = first_item.get("merchant_detail") or (
                    first["category"].split(policy.CATEGORY_SEP)[-1] if first["category"] else ""
                )
                label = messages.merchant_label(
                    first["merchant"],
                    detail=detail,
                    note=first.get("note", ""),
                    spoken=first_item.get("merchant_spoken", ""),
                )
                main = messages.SAVED_MERCHANT_ESTIMATED.format(
                    amount=fmt(first["amount_pt"]), merchant=label, **amounts
                )
            else:
                main = messages.SAVED_ESTIMATED.format(
                    what=messages.what(first["amount_pt"], first["note"]), **amounts
                )
        elif (
            first_item.get("merchant_matched") and first.get("merchant") and first["kind"] == "free"
        ):
            detail = first_item.get("merchant_detail") or (
                first["category"].split(policy.CATEGORY_SEP)[-1] if first["category"] else ""
            )
            label = messages.merchant_label(
                first["merchant"],
                detail=detail,
                note=first.get("note", ""),
                spoken=first_item.get("merchant_spoken", ""),
            )
            main = messages.SAVED_MERCHANT.format(
                amount=fmt(first["amount_pt"]), merchant=label, **amounts
            )
        else:
            main = messages.SAVED_ONE.format(
                what=messages.what(first["amount_pt"], first["note"]), **amounts
            )

        mismatch = bool(first_item.get("mismatch"))
        if not mismatch and first.get("receipt"):
            try:
                rec = json.loads(first["receipt"])
                mismatch = bool(isinstance(rec, dict) and rec.get("mismatch"))
            except (TypeError, ValueError):
                mismatch = False
        mismatch_note = messages.RECEIPT_MISMATCH if mismatch else ""
        fixed = messages.SAVED_FIXED if "fixed" in kinds else ""
        earlier = (
            ""
            if month.counts(first["date"])
            else messages.SAVED_BEFORE_POOL
            if month.start
            else messages.SAVED_PREVIOUS_MONTH
        )
        counted = [row["category"] for row in rows if row["kind"] == "free" and not earlier]
        alerts = self._alerts(month, counted, now) if counted else ""
        return messages.join(main, mismatch_note, fixed, earlier, alerts)
