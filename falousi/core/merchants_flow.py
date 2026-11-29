"""Merchant memory, price memory, merchant rules, and historical backfill."""

from __future__ import annotations

import json
from typing import Any

from falousi.core.shared import SPENDING_KINDS, _CoreBase
from falousi.domain import messages, policy, prices
from falousi.storage.store import PARTITIONS


def _decode_json(raw: Any, default: Any) -> Any:
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return default
    return parsed if type(parsed) is type(default) else default


class MerchantsFlowMixin(_CoreBase):
    """Record canonical merchants, explicit merchant rules, and item prices."""

    def catalog_merchants(self) -> list[dict[str, Any]]:
        """Personal merchant rows overlaid onto shared canonical store facts."""
        personal = {row["RowKey"]: row for row in self.store.rows("merchants")}
        shared_fn = getattr(self.store, "shared_merchants", None)
        for item in shared_fn() if callable(shared_fn) else ():
            personal.setdefault(item["RowKey"], item)
        return list(personal.values())

    def learn_prices(self, receipt: dict[str, Any], day: str, row_key: str = "") -> int:
        """Record real printed/owner line prices in the prices table."""
        if "prices" not in PARTITIONS:
            return 0
        return prices.record(self.store, receipt, day, row_key=row_key)

    def _update_existing_merchant(
        self,
        match: dict[str, Any],
        raw_name: str,
        store_type: str,
        cat: str,
        spoken: str,
        day: str,
        row_key: str,
        amount_pt: int,
        kind: str,
        note: str,
    ) -> str:
        key = match["RowKey"]
        seen_ids: list[str] = _decode_json(match.get("seen_ids") or "[]", [])
        if row_key and row_key in seen_ids:
            return key
        if row_key:
            seen_ids = [*seen_ids, row_key][-100:]
        aliases = policy.merchant_aliases(match)
        for variant in (raw_name, spoken):
            vk = policy.merchant_key(variant)
            if vk and vk not in aliases:
                aliases.append(vk)
        cat_counts: dict[str, int] = _decode_json(match.get("category_counts") or "{}", {})
        if not cat_counts and match.get("category"):
            cat_counts = {match["category"]: max(1, int(match.get("count") or 1))}
        if cat:
            cat_counts[cat] = int(cat_counts.get(cat) or 0) + 1
        best_cat = (
            max(cat_counts, key=lambda k: (int(cat_counts[k]), k == cat))
            if cat_counts
            else (match.get("category") or "")
        )
        patch: dict[str, Any] = {
            "name": match.get("name") or raw_name,
            "aliases": json.dumps(aliases, ensure_ascii=False),
            "store_type": match.get("store_type") or store_type,
            "category": best_cat,
            "category_counts": json.dumps(cat_counts, ensure_ascii=False),
            "count": int(match.get("count") or 0) + 1,
            "last_date": max(match.get("last_date") or "", day),
        }
        if (
            amount_pt > 0
            and (cat or note)
            and match.get("rule_mode") not in ("fixed", "mixed")
            and (len(cat_counts) > 1 or match.get("rule_mode") == "variable")
        ):
            rules = policy.upsert_amount_rule(
                policy.merchant_amount_rules(match), amount_pt, cat, kind, note
            )
            patch["amount_rules"] = json.dumps(rules, ensure_ascii=False)
        if seen_ids:
            patch["seen_ids"] = json.dumps(seen_ids, ensure_ascii=False)
        self.store.merge("merchants", key, patch)
        return key

    def record_merchant(
        self,
        receipt: dict[str, Any],
        day: str,
        category: str = "",
        spoken: str = "",
        row_key: str = "",
        amount_pt: int = 0,
        kind: str = "",
        note: str = "",
        category_source: str = "",
    ) -> str:
        """Create or update canonical merchant memory."""
        if "merchants" not in PARTITIONS or not isinstance(receipt, dict):
            return ""
        raw_name = (receipt.get("merchant") or "").strip()[:80]
        if not raw_name or raw_name == messages.SCREENSHOT_NOTE:
            return ""
        merchants = self.catalog_merchants()
        match, ambiguous = policy.match_merchant(raw_name, merchants)
        if match is None and ambiguous:
            exact_key = policy.merchant_key(raw_name)
            match = next((m for m in merchants if m["RowKey"] == exact_key), None)
        cat = "" if category_source == "ai" else (self.category(category) if category else "")
        store_type = (receipt.get("store_type") or "").strip()[:80]
        if match:
            return self._update_existing_merchant(
                match, raw_name, store_type, cat, spoken, day, row_key, amount_pt, kind, note
            )
        key = policy.merchant_key(raw_name)
        if not key:
            return ""
        aliases = [key]
        if spoken:
            sk = policy.merchant_key(spoken)
            if sk and sk not in aliases:
                aliases.append(sk)
        cat_counts = {cat: 1} if cat else {}
        new_row: dict[str, Any] = {
            "name": raw_name,
            "aliases": json.dumps(aliases, ensure_ascii=False),
            "store_type": store_type,
            "category": cat,
            "category_counts": json.dumps(cat_counts, ensure_ascii=False),
            "count": 1,
            "last_date": day,
        }
        if row_key:
            new_row["seen_ids"] = json.dumps([row_key], ensure_ascii=False)
        self.store.merge("merchants", key, new_row)
        return key

    def set_merchant_rule(
        self,
        merchant_name: str,
        mode: str,
        *,
        amount_pt: int = 0,
        category: str = "",
        kind: str = "",
        note: str = "",
        day: str = "",
        row_key: str = "",
    ) -> str:
        """Set rule_mode ('always' -> fixed, 'mixed' -> mixed, 'amount' -> variable)."""
        key = self.record_merchant(
            {"merchant": merchant_name}, day or "2026-01-01", category=category, row_key=""
        )
        if not key:
            return ""
        row = self.store.get("merchants", key) or {}
        cat = self.category(category) if category else row.get("category", "")
        if mode == "always":
            patch = {
                "rule_mode": "fixed",
                "category": cat,
                "default_kind": kind if kind in SPENDING_KINDS else row.get("default_kind", ""),
                "default_note": (note or row.get("default_note") or "")[:80],
            }
            self.store.merge("merchants", key, patch)
        elif mode == "mixed":
            patch = {
                "rule_mode": "mixed",
                "category": cat,
                "default_kind": kind if kind in SPENDING_KINDS else row.get("default_kind", ""),
                "default_note": "",
            }
            self.store.merge("merchants", key, patch)
        elif mode == "amount":
            rules = policy.upsert_amount_rule(
                policy.merchant_amount_rules(row), amount_pt, cat, kind, note
            )
            patch = {
                "rule_mode": "variable",
                "amount_rules": json.dumps(rules, ensure_ascii=False),
            }
            self.store.merge("merchants", key, patch)
        return key

    def backfill_prices_and_merchants(self) -> dict[str, int]:
        """Idempotently backfill prices and merchants from live spending rows."""
        rows = self.store.rows("transactions", "deleted eq false")
        price_count = 0
        merchant_keys: set[str] = set()
        for row in rows:
            if row.get("kind") not in SPENDING_KINDS:
                continue
            rk = row.get("RowKey") or ""
            rec = None
            if row.get("receipt"):
                try:
                    rec = json.loads(row["receipt"])
                except (TypeError, ValueError):
                    rec = None
            if isinstance(rec, dict):
                price_count += self.learn_prices(rec, row.get("date") or "", row_key=rk)
                rec_arg: dict[str, Any] | None = rec if rec.get("merchant") else None
            else:
                rec_arg = {"merchant": row["merchant"]} if row.get("merchant") else None
            if rec_arg:
                mk = self.record_merchant(
                    rec_arg,
                    row.get("date") or "",
                    category=row.get("category") or "",
                    row_key=rk,
                    category_source=row.get("category_source") or "",
                )
                if mk:
                    merchant_keys.add(mk)
        return {"rows": len(rows), "prices": price_count, "merchants": len(merchant_keys)}
