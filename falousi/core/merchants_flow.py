"""Merchant memory, price memory, merchant rules, and historical backfill."""

from __future__ import annotations

import json
from typing import Any

from falousi import trace
from falousi.core.shared import SPENDING_KINDS, _CoreBase
from falousi.domain import merchant_identity, messages, policy, prices
from falousi.storage.store import PARTITIONS


def _decode_json(raw: Any, default: Any) -> Any:
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return default
    return parsed if type(parsed) is type(default) else default


def _compact_merchant_cand(m: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": m["RowKey"],
        "name": m.get("name", ""),
        "name_en": m.get("name_en", ""),
        "name_ar": m.get("name_ar", ""),
        "store_type": m.get("store_type", ""),
        "count": int(m.get("count") or 0),
        "last_date": str(m.get("last_date") or ""),
    }


def _merge_llm_names(match: dict[str, Any], guess: dict[str, Any], spoken: str) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    aliases = policy.merchant_aliases(match)
    vk = policy.merchant_key(spoken)
    if vk and vk not in aliases:
        aliases.append(vk)
        patch["aliases"] = json.dumps(aliases, ensure_ascii=False)
    for field in ("name_en", "name_ar"):
        val = str(guess.get(field) or "").strip()[:80]
        if val and not match.get(field):
            patch[field] = val
    return patch


def _resolved_hit(row: dict[str, Any], source: str) -> dict[str, Any]:
    mk = str(row["RowKey"])
    return {"row": row, "candidates": [], "source": source, "merchant_id": mk, "key": mk}


def _should_add_amount_rule(
    match: dict[str, Any], amount_pt: int, cat: str, note: str, cat_counts: dict[str, int]
) -> bool:
    if amount_pt <= 0 or not (cat or note):
        return False
    if match.get("rule_mode") in ("fixed", "mixed"):
        return False
    return len(cat_counts) > 1 or match.get("rule_mode") == "variable"


def _updated_cat_counts(match: dict[str, Any], cat: str) -> tuple[dict[str, int], str]:
    cat_counts: dict[str, int] = _decode_json(match.get("category_counts") or "{}", {})
    if not cat_counts and match.get("category"):
        cat_counts = {match["category"]: max(1, int(match.get("count") or 1))}
    if cat:
        cat_counts[cat] = int(cat_counts.get(cat) or 0) + 1
    best_cat = (
        max(cat_counts, key=lambda k: (int(cat_counts[k]), k == cat))
        if cat_counts
        else str(match.get("category") or "")
    )
    return cat_counts, best_cat


def _append_alias_variants(aliases: list[str], variants: tuple[str, ...]) -> list[str]:
    out = list(aliases)
    for variant in variants:
        vk = policy.merchant_key(variant)
        if vk and vk not in out:
            out.append(vk)
    return out


def _rule_patch(
    mode: str,
    row: dict[str, Any],
    cat: str,
    kind: str,
    note: str,
    amount_pt: int,
) -> dict[str, Any]:
    default_kind = kind if kind in SPENDING_KINDS else row.get("default_kind", "")
    if mode == "always":
        return {
            "rule_mode": "fixed",
            "category": cat,
            "default_kind": default_kind,
            "default_note": (note or row.get("default_note") or "")[:80],
        }
    if mode == "mixed":
        return {
            "rule_mode": "mixed",
            "category": cat,
            "default_kind": default_kind,
            "default_note": "",
        }
    if mode == "amount":
        rules = policy.upsert_amount_rule(
            policy.merchant_amount_rules(row), amount_pt, cat, kind, note
        )
        return {"rule_mode": "variable", "amount_rules": json.dumps(rules, ensure_ascii=False)}
    return {}


def _receipt_payload_for_backfill(
    row: dict[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    rec = _decode_json(row["receipt"], {}) if row.get("receipt") else None
    if isinstance(rec, dict) and rec:
        rec_arg = rec if rec.get("merchant") else None
        return rec, rec_arg
    return None, ({"merchant": row["merchant"]} if row.get("merchant") else None)


class MerchantsFlowMixin(_CoreBase):
    """Record canonical merchants, explicit merchant rules, and item prices."""

    def catalog_merchants(self) -> list[dict[str, Any]]:
        """Personal merchant rows overlaid onto shared canonical store facts."""
        personal = {row["RowKey"]: row for row in self.store.rows("merchants")}
        shared_fn = getattr(self.store, "shared_merchants", None)
        for item in shared_fn() if callable(shared_fn) else ():
            personal.setdefault(item["RowKey"], item)
        return list(personal.values())

    def _match_via_llm(self, spoken: str, merchants: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not (merchants and self._match_merchant_alias):
            return None
        compact = sorted(
            (_compact_merchant_cand(m) for m in merchants),
            key=lambda r: (-r["count"], r["key"]),
        )[:60]
        guess = self._match_merchant_alias(spoken, compact)
        if not (
            isinstance(guess, dict)
            and guess.get("confidence") == "high"
            and guess.get("merchant_key")
        ):
            return None
        hit = next((m for m in merchants if m["RowKey"] == guess["merchant_key"]), None)
        if not hit:
            return None
        patch = _merge_llm_names(hit, guess, spoken)
        if patch:
            self.store.merge("merchants", hit["RowKey"], patch)
            hit = {**hit, **patch}
        return _resolved_hit(hit, "llm")

    def resolve_merchant(
        self, raw_name: str, *, allow_llm: bool = True, store_type: str = ""
    ) -> dict[str, Any]:
        """Unified merchant resolution across every write path (exact -> alias -> fuzzy -> LLM)."""
        spoken = str(raw_name or "").strip()[:80]
        if not spoken or spoken == messages.SCREENSHOT_NOTE or "merchants" not in PARTITIONS:
            return {"row": None, "candidates": [], "source": "none", "merchant_id": "", "key": ""}
        merchants = self.catalog_merchants()
        match, ambiguous = merchant_identity.match_merchant_v2(spoken, merchants)
        if ambiguous:
            cands = [cand for _, cand in policy.merchant_candidates(spoken, merchants)[:2]]
            result: dict[str, Any] = {
                "row": None,
                "candidates": cands,
                "source": "ambiguous",
                "merchant_id": "",
                "key": "",
            }
        elif match is not None:
            result = _resolved_hit(match, "exact")
        elif allow_llm and (llm_hit := self._match_via_llm(spoken, merchants)):
            result = llm_hit
        else:
            result = {
                "row": None,
                "candidates": [],
                "source": "new",
                "merchant_id": "",
                "key": policy.merchant_key(spoken),
                "store_type": store_type,
            }
        trace.decision(
            "resolve_merchant",
            {"raw": spoken, "allow_llm": allow_llm, "catalog": len(merchants)},
            {
                "source": result["source"],
                "merchant_id": result["merchant_id"],
                "candidates": len(result["candidates"] or ()),
            },
            matched=result["row"] is not None,
            source=result["source"],
        )
        return result

    def learn_prices(self, receipt: dict[str, Any], day: str, row_key: str = "") -> int:
        """Record real printed/owner line prices in the prices table."""
        if "prices" not in PARTITIONS:
            return 0
        return prices.record(self.store, receipt, day, row_key=row_key)

    @staticmethod
    def _existing_merchant_patch(
        match: dict[str, Any],
        raw_name: str,
        store_type: str,
        cat: str,
        spoken: str,
        day: str,
        amount_pt: int,
        kind: str,
        note: str,
        seen_ids: list[str],
    ) -> dict[str, Any]:
        norm = merchant_identity.ensure_bilingual_fields(match)
        cat_counts, best_cat = _updated_cat_counts(match, cat)
        patch: dict[str, Any] = {
            "name": match.get("name") or raw_name,
            "name_en": norm["name_en"],
            "name_ar": norm["name_ar"],
            "aliases": json.dumps(
                _append_alias_variants(norm["aliases"], (raw_name, spoken)), ensure_ascii=False
            ),
            "store_type": match.get("store_type") or store_type,
            "category": best_cat,
            "category_counts": json.dumps(cat_counts, ensure_ascii=False),
            "count": int(match.get("count") or 0) + 1,
            "last_date": max(match.get("last_date") or "", day),
        }
        if _should_add_amount_rule(match, amount_pt, cat, note, cat_counts):
            rules = policy.upsert_amount_rule(
                policy.merchant_amount_rules(match), amount_pt, cat, kind, note
            )
            patch["amount_rules"] = json.dumps(rules, ensure_ascii=False)
        if seen_ids:
            patch["seen_ids"] = json.dumps(seen_ids, ensure_ascii=False)
        return patch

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
        next_seen = [*seen_ids, row_key][-100:] if row_key else seen_ids
        patch = self._existing_merchant_patch(
            match, raw_name, store_type, cat, spoken, day, amount_pt, kind, note, next_seen
        )
        self.store.merge("merchants", key, patch)
        return key

    def _create_merchant(
        self, raw_name: str, store_type: str, cat: str, spoken: str, day: str, row_key: str
    ) -> str:
        base_key = policy.merchant_key(raw_name)
        if not base_key:
            return ""
        key = merchant_identity.new_merchant_id()
        norm = merchant_identity.ensure_bilingual_fields({"RowKey": key, "name": raw_name})
        aliases = _append_alias_variants(norm["aliases"], (base_key, spoken))
        new_row: dict[str, Any] = {
            "name": raw_name,
            "name_en": norm["name_en"],
            "name_ar": norm["name_ar"],
            "aliases": json.dumps(aliases, ensure_ascii=False),
            "store_type": store_type,
            "category": cat,
            "category_counts": json.dumps({cat: 1} if cat else {}, ensure_ascii=False),
            "count": 1,
            "last_date": day,
        }
        if row_key:
            new_row["seen_ids"] = json.dumps([row_key], ensure_ascii=False)
        self.store.merge("merchants", key, new_row)
        return key

    def _find_record_match(
        self, raw_name: str, store_type: str, allow_llm: bool
    ) -> dict[str, Any] | None:
        resolved = self.resolve_merchant(raw_name, allow_llm=allow_llm, store_type=store_type)
        if resolved["row"] is not None:
            return resolved["row"]
        if resolved["source"] != "ambiguous":
            return None
        exact_key = policy.merchant_key(raw_name)
        return next((m for m in self.catalog_merchants() if m["RowKey"] == exact_key), None)

    def _resolve_record_cat(self, category: str, category_source: str) -> str:
        if category_source == "ai" or not category:
            return ""
        return self.category(category)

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
        *,
        allow_llm: bool = False,
    ) -> str:
        """Create or update canonical bilingual merchant memory."""
        raw_name = (receipt.get("merchant") or "").strip()[:80] if isinstance(receipt, dict) else ""
        if "merchants" not in PARTITIONS or not raw_name or raw_name == messages.SCREENSHOT_NOTE:
            return ""
        store_type = (receipt.get("store_type") or "").strip()[:80]
        cat = self._resolve_record_cat(category, category_source)
        match = self._find_record_match(raw_name, store_type, allow_llm)
        if match:
            return self._update_existing_merchant(
                match, raw_name, store_type, cat, spoken, day, row_key, amount_pt, kind, note
            )
        return self._create_merchant(raw_name, store_type, cat, spoken, day, row_key)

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
        patch = _rule_patch(mode, row, cat, kind, note, amount_pt)
        if patch:
            self.store.merge("merchants", key, patch)
        return key

    def _backfill_one_row(self, row: dict[str, Any]) -> tuple[int, str]:
        rk = row.get("RowKey") or ""
        rec, rec_arg = _receipt_payload_for_backfill(row)
        p_cnt = self.learn_prices(rec, row.get("date") or "", row_key=rk) if rec is not None else 0
        if not rec_arg:
            return p_cnt, ""
        mk = self.record_merchant(
            rec_arg,
            row.get("date") or "",
            category=row.get("category") or "",
            row_key=rk,
            category_source=row.get("category_source") or "",
        )
        return p_cnt, mk

    def backfill_prices_and_merchants(self) -> dict[str, int]:
        """Idempotently backfill prices and merchants from live spending rows."""
        rows = self.store.rows("transactions", "deleted eq false")
        price_count = 0
        merchant_keys: set[str] = set()
        for row in rows:
            if row.get("kind") not in SPENDING_KINDS:
                continue
            p_cnt, mk = self._backfill_one_row(row)
            price_count += p_cnt
            if mk:
                merchant_keys.add(mk)
        return {"rows": len(rows), "prices": price_count, "merchants": len(merchant_keys)}
