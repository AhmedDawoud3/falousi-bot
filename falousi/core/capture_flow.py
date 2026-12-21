"""Natural-language text intake, dispatch, item preparation, and price lookups."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from falousi import trace
from falousi.core.shared import (
    MAX_SPENDING_PT,
    PERSON_KINDS,
    SPENDING_KINDS,
    _CoreBase,
    _fare_tokens,
    _history_fare_pt,
    _involves_people,
    _pending_what,
    _question,
)
from falousi.domain import dates, friends_match, messages, policy, prices
from falousi.domain.money import to_pt


class CaptureFlowMixin(_CoreBase):
    """Handle natural-language logging dispatch and item preparation."""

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
            if pending.get("action") in ("merchant", "friend"):
                if word == "no":
                    self.store.delete("state", "pending")
                    return messages.join(
                        lead, messages.CANCELLED.format(what=_pending_what(pending))
                    )
                if pending["action"] == "merchant":
                    chosen = self._pick_merchant_choice(text, pending)
                    if chosen:
                        return messages.join(
                            lead, self._resolve_merchant_choice(pending, chosen, now)
                        )
                else:
                    chosen = friends_match.pick_friend_choice(
                        text, pending.get("friend_choices") or []
                    )
                    if chosen:
                        return messages.join(
                            lead, self._resolve_friend_choice(pending, chosen, now)
                        )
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
        note = (item.get("note") or "").strip()
        mk = item.get("merchant_key") or (
            policy.merchant_key(item.get("merchant") or "") if item.get("merchant") else ""
        )
        pt, src = self._resolve_item_price(item, note, mk, recent_rows, est_cache)
        trace.decision(
            "price_lookup",
            {"note": note, "merchant_key": mk},
            {"amount_pt": pt, "source": src},
            matched=bool(pt),
            source=src,
        )
        return pt, src

    def _resolve_item_price(
        self,
        item: dict[str, Any],
        note: str,
        mk: str,
        recent_rows: list[dict[str, Any]],
        est_cache: dict[tuple[Any, str], int | None],
    ) -> tuple[int | None, str]:
        pt = _history_fare_pt(item, recent_rows)
        if pt and pt > 0:
            return pt, "tx_history"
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
        asked = self._maybe_ask_friend(entry, parsed.intent, needs_confirm, now)
        if asked:
            return asked
        if needs_confirm:
            return self._ask(entry, now)
        return self._commit(entry, now)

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
