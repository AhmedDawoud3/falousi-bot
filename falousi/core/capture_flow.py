"""Text capture, pending confirmation, spoken receipts, merchant picking, and edits."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from falousi.core.shared import (
    MAX_SPENDING_PT,
    PENDING_MINUTES,
    PERSON_KINDS,
    SPENDING_KINDS,
    _CoreBase,
    _fare_tokens,
    _history_fare_pt,
    _involves_people,
    _pending_what,
    _question,
)
from falousi.domain import dates, messages, policy, prices
from falousi.domain.money import fmt, to_pt
from falousi.storage.store import PARTITIONS


class CaptureFlowMixin(_CoreBase):
    """Handle natural-language logging, pending confirmations, and merchant resolution."""

    def handle_text(
        self,
        text: str,
        source: str,
        channel: str,
        message_id: Any,
        now: datetime,
        on_ask: Any = None,
    ) -> str:
        """Process incoming owner text, resolving any active confirmation prompt first."""
        lead, pending = self._live_pending(now)
        if pending:
            word = policy.confirmation_word(text)
            if pending.get("action") == "merchant":
                if word == "no":
                    self.store.delete("state", "pending")
                    return messages.join(
                        lead, messages.CANCELLED.format(what=_pending_what(pending))
                    )
                chosen = self._pick_merchant_choice(text, pending)
                if chosen:
                    return messages.join(lead, self._resolve_merchant_choice(pending, chosen, now))
            elif word:
                if (
                    word == "yes"
                    and pending.get("action") not in ("trade", "screenshot")
                    and any(item.get("amount_pt") is None for item in pending.get("items", []))
                ):
                    return messages.join(lead, _question(pending))
                self.store.delete("state", "pending")
                if word == "yes":
                    return messages.join(lead, self._commit(pending, now))
                return messages.join(lead, messages.CANCELLED.format(what=_pending_what(pending)))

        parsed = self.parse(text, **self._labels(text))
        said = (
            [item.amount for item in parsed.items if item.amount is not None]
            + [other.amount for item in parsed.items for other in item.others]
            + [
                line.amount
                for item in parsed.items
                for line in (getattr(item, "lines", None) or ())
                if line.amount is not None
            ]
        )
        suspect = not policy.amounts_match_digits(text, [to_pt(amount) for amount in said])
        if pending:
            answer = self._answer_with_amount(pending, parsed, suspect, now)
            if answer:
                return messages.join(lead, answer)

        origin = {
            "raw_text": text,
            "source": source,
            "channel": channel,
            "message_id": str(message_id),
            "date": dates.local_date(now, parsed.date_offset_days),
            "time": parsed.time or dates.local_time(now.isoformat()),
        }
        return messages.join(
            lead, self._dispatch(parsed, suspect, origin, now, on_ask), self._reminder(pending)
        )

    def _live_pending(self, now: datetime) -> tuple[str, dict[str, Any] | None]:
        """The waiting entry, or a notice that it expired."""
        entry = self._pending()
        if entry and datetime.fromisoformat(entry["expires_at"]) <= now:
            self.store.delete("state", "pending")
            return messages.EXPIRED.format(what=_pending_what(entry)), None
        return "", entry

    def _around_pending(self, now: datetime, reply: Any) -> str:
        """A reply with any expired question notice before and active reminder after."""
        lead, pending = self._live_pending(now)
        return messages.join(lead, reply(), self._reminder(pending))

    def _pending(self) -> dict[str, Any] | None:
        row = self.store.get("state", "pending")
        return json.loads(row["data"]) if row else None

    def _ask(self, entry: dict[str, Any], now: datetime) -> str:
        """One entry waits at a time; a new question replaces the old one."""
        self._config()
        replaced = self._pending()
        entry["expires_at"] = (now + timedelta(minutes=PENDING_MINUTES)).isoformat()
        self.store.put("state", "pending", {"data": json.dumps(entry, ensure_ascii=False)})
        notice = messages.CANCELLED.format(what=_pending_what(replaced)) if replaced else ""
        return messages.join(notice, _question(entry))

    def _reminder(self, pending: dict[str, Any] | None) -> str:
        current = self._pending() if pending else None
        if current and pending and current["message_id"] == pending["message_id"]:
            return messages.REMINDER.format(what=_pending_what(pending))
        return ""

    def pending_question(self, now: datetime) -> str:
        entry = self._pending()
        if not entry or datetime.fromisoformat(entry["expires_at"]) <= now:
            return ""
        return _question(entry)

    def pending_choices(self, now: datetime) -> list[str]:
        """Return candidate choices when the active pending prompt is an ambiguous merchant."""
        entry = self._pending()
        if (
            not entry
            or datetime.fromisoformat(entry["expires_at"]) <= now
            or entry.get("action") != "merchant"
        ):
            return []
        return [c["name"] for c in (entry.get("merchant_choices") or []) if c.get("name")]

    def pending_question_meta(
        self, now: datetime, reply: str = "", text: str = ""
    ) -> dict[str, Any] | None:
        """Return structured metadata for an active pending prompt or NO_AMOUNT reply."""
        entry = self._pending()
        if entry and datetime.fromisoformat(entry["expires_at"]) > now:
            if entry.get("action") == "merchant":
                return {
                    "type": "merchant",
                    "choices": [
                        c["name"] for c in (entry.get("merchant_choices") or []) if c.get("name")
                    ],
                    "has_pending": True,
                }
            items = entry.get("items") or []
            if entry.get("action") not in ("trade", "screenshot") and any(
                item.get("amount_pt") is None for item in items
            ):
                return {
                    "type": "amount",
                    "choices": [],
                    "has_pending": True,
                    "note": items[0].get("note", "") if items else "",
                }
            return {"type": "confirm", "choices": [], "has_pending": True}
        if reply and messages.NO_AMOUNT in reply:
            return {"type": "amount", "choices": [], "has_pending": False, "seed": text}
        return None

    def note_pending_message(self, message_id: Any) -> None:
        """Record a Telegram message id that displayed the current confirmation prompt."""
        pending = self._pending() if message_id else None
        if not pending:
            return
        ids = pending.setdefault("ask_message_ids", [])
        if message_id not in ids:
            ids.append(message_id)
            pending["ask_message_ids"] = ids[-20:]
            self.store.put("state", "pending", {"data": json.dumps(pending, ensure_ascii=False)})

    def confirm_pending_reaction(self, message_id: Any, now: datetime) -> str:
        """Confirm a waiting entry when the owner adds an emoji reaction to its prompt message."""
        pending = self._pending()
        if not pending or message_id not in pending.get("ask_message_ids", []):
            return ""
        if not self.store.claim("react", message_id):
            return ""
        lead, live = self._live_pending(now)
        if not live:
            return lead
        if live.get("action") == "merchant" or (
            live.get("action") not in ("trade", "screenshot")
            and any(item.get("amount_pt") is None for item in live.get("items", []))
        ):
            return messages.join(lead, _question(live))
        self.store.delete("state", "pending")
        return messages.join(lead, self._commit(live, now))

    def _answer_with_amount(
        self, pending: dict[str, Any], parsed: Any, suspect: bool, now: datetime
    ) -> str | None:
        """A bare amount or spoken correction answers a pending question."""
        said = parsed.items[0] if len(parsed.items) == 1 else None
        if (
            not said
            or said.amount is None
            or not (parsed.intent == "correct_last" or (parsed.intent == "add" and not said.note))
        ):
            return None
        items = pending.get("items", [])
        amount = to_pt(said.amount)
        replaceable = (
            pending["action"] not in ("balance", "screenshot")
            and len(items) == 1
            and not _involves_people(items)
        )
        if (
            suspect
            or not replaceable
            or (items[0]["kind"] in SPENDING_KINDS and amount > MAX_SPENDING_PT)
        ):
            return _question(pending)
        items[0]["amount_pt"] = amount
        items[0]["estimated"] = False
        items[0]["note"] = said.note or items[0]["note"]
        if pending.get("receipt"):
            try:
                rec = json.loads(pending["receipt"])
            except (TypeError, ValueError):
                rec = None
            if isinstance(rec, dict) and rec.get("v") == 2:
                rec["stated_total_pt"] = amount
                lines = rec.get("lines") or []
                if len(lines) == 1 and lines[0].get("pt") is None:
                    qty = lines[0].get("qty") or 1
                    lines[0]["pt"] = amount
                    raw_unit = Decimal(amount) / Decimal(str(qty))
                    lines[0]["unit_pt"] = int(raw_unit.quantize(Decimal(1), rounding=ROUND_HALF_UP))
                    lines[0]["price_source"] = "owner"
                    rec["total_pt"] = amount
                    rec["mismatch"] = False
                    items[0]["mismatch"] = False
                elif lines:
                    reconciled, total_pt, mismatch = policy.reconcile_spoken_lines(lines, amount)
                    rec["lines"] = reconciled
                    rec["total_pt"] = amount if total_pt is None else total_pt
                    rec["mismatch"] = mismatch
                    items[0]["mismatch"] = mismatch
                else:
                    rec["total_pt"] = amount
                    rec["mismatch"] = False
                pending["receipt"] = json.dumps(rec, ensure_ascii=False)
        self.store.delete("state", "pending")
        return self._commit(pending, now)

    def _commit(self, entry: dict[str, Any], now: datetime) -> str:
        self._config()
        if entry["action"] == "trade":
            return self._save_trade(entry, now)
        if entry["action"] == "screenshot":
            inv_acc = self.default_investment_account()
            for value in entry["values"]:
                extras = {
                    name: amount
                    for name, amount in value.items()
                    if name not in ("ticker", "value_pt")
                }
                self.save_valuation(
                    inv_acc,
                    value["ticker"],
                    value["value_pt"],
                    entry["date"],
                    "screenshot",
                    now,
                    **extras,
                )
            return messages.SCREENSHOT_SAVED
        rows, balances = self._save_items(entry, now)
        if balances is not None:
            return self._saved_people_reply(entry, rows, balances, now)
        return self._saved_reply(rows, entry["action"], now, items=entry["items"])

    def _dispatch(
        self,
        parsed: Any,
        suspect: bool,
        origin: dict[str, Any],
        now: datetime,
        on_ask: Any = None,
    ) -> str:
        match parsed.intent:
            case "add" | "income" | "transfer" | "person":
                return self._log(parsed, suspect, origin, now)
            case "balance_check":
                return self._balance_check(parsed, origin, now)
            case "trade":
                return self._ask_trade(parsed, origin, now)
            case "correct_last":
                return self._correct_last(parsed, suspect, now)
            case "undo":
                return self._undo()
            case "remaining":
                return self._month_summary(now)
            case "ask" | "request" if on_ask:
                return on_ask(origin["raw_text"])
            case _:
                return messages.HELP

    def _lookup_item_price(
        self,
        item: dict[str, Any],
        recent_rows: list[dict[str, Any]],
        est_cache: dict[tuple[Any, str], int | None],
    ) -> tuple[int | None, str]:
        """Three-tier price lookup: past transactions -> prices table -> AI estimate."""
        pt = _history_fare_pt(item, recent_rows)
        if pt and pt > 0:
            return pt, "tx_history"
        note = (item.get("note") or "").strip()
        mk = item.get("merchant_key") or (
            policy.merchant_key(item.get("merchant") or "") if item.get("merchant") else ""
        )
        ik = policy.table_key(policy.normalize(note))
        if ik or note:
            table_pt, _ = prices.lookup(
                self.store, ik or note, merchant_key=mk, display_name=note, estimate=None
            )
            if table_pt and table_pt > 0:
                return int(table_pt), "price_history"
        tokens = _fare_tokens(note)
        cache_key = (frozenset(tokens) if tokens else policy.normalize(note), mk)
        if cache_key in est_cache:
            cached = est_cache[cache_key]
            return (int(cached), "estimate") if cached and cached > 0 else (None, "none")
        if self._estimate_price and (note or item.get("merchant")):
            merchant = (item.get("merchant") or "").strip()
            query = (
                f"{note} ({merchant})"
                if (note and merchant and merchant not in note)
                else (note or merchant)
            )
            est_pt = self._estimate_price(query)
            est_cache[cache_key] = est_pt
            if est_pt and est_pt > 0:
                return int(est_pt), "estimate"
        return None, "none"

    def _prepare_log_items(
        self, parsed: Any, items: list[dict[str, Any]], origin: dict[str, Any]
    ) -> tuple[tuple[int, str, list[dict[str, Any]]] | None, bool]:
        need_history = any(
            item["kind"] in SPENDING_KINDS and item["amount_pt"] is None and not item.get("lines")
            for item in items
        )
        recent_rows = self.store.newest_transactions(500) if need_history else []
        est_cache: dict[tuple[Any, str], int | None] = {}
        had_omitted = False
        pending_choice: tuple[int, str, list[dict[str, Any]]] | None = None
        for idx, (parsed_item, item) in enumerate(zip(parsed.items, items, strict=True)):
            if item["kind"] not in SPENDING_KINDS | {"refund"}:
                continue
            explicit = (getattr(parsed_item, "merchant", None) or "").strip()[:80]
            spoken = explicit or item["note"]
            cands: list[dict[str, Any]] = []
            if spoken:
                match, cands = self._match_merchant(spoken)
                if cands and pending_choice is None:
                    pending_choice = (idx, spoken, cands)
                elif match:
                    self._apply_merchant_to_item(
                        item, match, spoken, explicit_merchant=bool(explicit)
                    )
                elif explicit:
                    item["merchant"] = explicit
                    item["merchant_key"] = policy.merchant_key(explicit)
                    item["merchant_matched"] = False
            if (
                item["kind"] in SPENDING_KINDS
                and item["amount_pt"] is None
                and not item.get("lines")
            ):
                had_omitted = True
                pt, src = self._lookup_item_price(item, recent_rows, est_cache)
                if pt:
                    item["amount_pt"] = pt
                    item["estimated"] = True
                    item["price_source"] = src
            if not cands and item["kind"] in SPENDING_KINDS and (item.get("lines") or explicit):
                if item.get("lines") and item["amount_pt"] is None:
                    had_omitted = True
                rec = self._assemble_spoken_receipt(
                    item,
                    origin,
                    item.get("merchant") or "",
                    item.get("merchant_key") or "",
                    item.get("merchant_detail") or "",
                )
                item["receipt"] = json.dumps(rec, ensure_ascii=False)
        return pending_choice, had_omitted

    def _log(self, parsed: Any, suspect: bool, origin: dict[str, Any], now: datetime) -> str:
        if not parsed.items:
            return messages.NO_AMOUNT
        items = self._items(parsed)
        if items is None:
            return messages.SPLIT_CONFUSED
        if any(
            item["kind"] in SPENDING_KINDS | {"refund"}
            and item["amount_pt"] is not None
            and item["amount_pt"] > MAX_SPENDING_PT
            for item in items
        ):
            return messages.HELP
        accounts = {account["name"]: account for account in self.read_accounts()}
        account = self._account_key(accounts, parsed.account)
        to_account = ""
        if parsed.intent == "transfer":
            to_account = (
                accounts[parsed.to_account]["RowKey"] if parsed.to_account in accounts else ""
            )
            if not to_account or to_account == account:
                return messages.HELP
        if (
            len(parsed.items) == 1
            and items[0]["kind"] in SPENDING_KINDS
            and (items[0].get("merchant") or items[0].get("lines"))
            and (items[0]["amount_pt"] is not None or items[0].get("lines"))
        ):
            return self._spoken_receipt(items[0], parsed, suspect, account, to_account, origin, now)
        entry = origin | {
            "action": parsed.intent,
            "items": items,
            "account": account,
            "to_account": to_account,
        }
        pending_choice, had_omitted = self._prepare_log_items(parsed, items, origin)
        if any(
            item["kind"] in SPENDING_KINDS | {"refund"}
            and item["amount_pt"] is not None
            and item["amount_pt"] > MAX_SPENDING_PT
            for item in items
        ):
            return messages.HELP
        threshold = self.settings.confirm_threshold_pt
        big = any(
            item["amount_pt"] is not None and item["amount_pt"] >= threshold for item in items
        )
        needs_confirm = (
            had_omitted
            or any(
                item["kind"] in SPENDING_KINDS | {"refund"} and item["amount_pt"] is None
                for item in items
            )
            or parsed.confidence == "low"
            or suspect
            or big
            or _involves_people(items)
        )
        if pending_choice:
            idx, spoken, cands = pending_choice
            entry["action"] = "merchant"
            entry["merchant_prev_action"] = parsed.intent
            entry["merchant_choices"] = self._choice_dicts(cands)
            entry["merchant_item"] = idx
            entry["merchant_spoken"] = spoken
            entry["needs_confirm"] = needs_confirm
            return self._ask(entry, now)
        if needs_confirm:
            return self._ask(entry, now)
        return self._commit(entry, now)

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

    def _items(self, parsed: Any) -> list[dict[str, Any]] | None:
        goals = {goal["name"]: goal for goal in self.store.rows("goals", "status eq 'active'")}
        items: list[dict[str, Any]] = []
        for item in parsed.items:
            kind = parsed.intent if parsed.intent in ("income", "transfer") else item.kind
            if parsed.intent in ("add", "person") and kind not in SPENDING_KINDS | PERSON_KINDS | {
                "refund"
            }:
                kind = "free"
            goal = goals.get(item.goal) if kind == "goal" else None
            amount = to_pt(item.amount) if item.amount is not None else None
            others = [
                {"person": other.person, "pt": to_pt(other.amount), "paid": other.paid}
                for other in item.others
            ]
            if (kind in PERSON_KINDS and not item.person) or (
                amount is not None and sum(other["pt"] for other in others) > amount
            ):
                return None
            items.append(
                {
                    "amount_pt": amount,
                    "note": item.note,
                    "kind": kind if goal or kind != "goal" else "free",
                    "category": "" if kind == "refund" else item.category,
                    "goal_id": goal["RowKey"] if goal else "",
                    "goal": goal["name"] if goal else "",
                    "person": (item.person or "") if kind in PERSON_KINDS else "",
                    "paid_by": item.paid_by or "",
                    "others": others,
                    "merchant": getattr(item, "merchant", None) or "",
                    "lines": [
                        {"name": ln.name, "qty": ln.qty, "amount": ln.amount}
                        for ln in (getattr(item, "lines", None) or ())
                    ],
                }
            )
        return items

    @staticmethod
    def _account_key(accounts: dict[str, dict[str, Any]], name: str | None) -> str:
        if name in accounts:
            return accounts[name]["RowKey"]
        return next(account["RowKey"] for account in accounts.values() if account.get("is_default"))

    def _balance_check(self, parsed: Any, origin: dict[str, Any], now: datetime) -> str:
        if len(parsed.items) != 1:
            return messages.NO_AMOUNT
        stated = to_pt(parsed.items[0].amount)
        rows = self.read_accounts()
        by_name = {account["name"]: account for account in rows}
        balances = policy.account_balances(
            rows, self.store.rows("transactions", "deleted eq false")
        )
        if parsed.account in by_name:
            expected = balances[by_name[parsed.account]["RowKey"]]
        else:
            expected = sum(balances[row["RowKey"]] for row in rows if row["type"] != "investment")
        gap = expected - stated
        if not gap:
            return messages.BALANCE_MATCHES.format(stated=fmt(stated))
        item = policy.new_item(
            abs(gap),
            messages.UNLOGGED_NOTE if gap > 0 else messages.SURPLUS_NOTE,
            "free" if gap > 0 else "income",
        )
        guess = ""
        if gap > 0 and self.guess:
            month_rows = self._month_rows(dates.current_month(now))
            guess = self.guess(
                [row["note"] for row in month_rows if row["kind"] == "free" and row["note"]],
                fmt(gap),
            )
        entry = origin | {
            "guess": guess,
            "action": "balance",
            "items": [item],
            "account": self._account_key(by_name, parsed.account),
            "to_account": "",
            "expected_pt": expected,
            "stated_pt": stated,
            "source": "reconcile",
            "date": dates.local_date(now),
        }
        return self._ask(entry, now)

    def _ask_trade(self, parsed: Any, origin: dict[str, Any], now: datetime) -> str:
        """Spoken trades are unreliable input, so they always wait for confirmation."""
        trade = parsed.trade
        fields = {
            "side": trade.side,
            "ticker": trade.ticker,
            "quantity": trade.quantity,
            "price_pt": to_pt(trade.price),
        }
        return self._ask(origin | {"action": "trade", "trade": fields}, now)

    def _correct_last(self, parsed: Any, suspect: bool, now: datetime) -> str:
        if len(parsed.items) != 1 or parsed.confidence == "low" or suspect:
            return messages.NO_AMOUNT
        amount = to_pt(parsed.items[0].amount)
        if amount > MAX_SPENDING_PT:
            return messages.HELP
        rows = self.store.newest_transactions(1)
        if not rows:
            return messages.NOTHING_TO_CORRECT
        note = parsed.items[0].note or rows[0]["note"]
        fields = policy.corrected_fields(rows[0], amount)
        if fields is None:
            return messages.SPLIT_CONFUSED
        self.store.merge("transactions", rows[0]["RowKey"], fields | {"note": note})
        self.learn(rows[0], {"note": note}, now)
        month = self._free(now)
        corrected = messages.CORRECTED.format(
            what=messages.what(amount, note), remaining=fmt(month.remaining_pt)
        )
        return messages.join(corrected, self._alerts(month, [rows[0]["category"]], now))
