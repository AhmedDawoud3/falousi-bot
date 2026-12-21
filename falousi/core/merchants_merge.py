"""Audited merchant merge, deletion, and duplicate cluster scanning."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi.core.merchants_flow import _decode_json
from falousi.core.shared import _CoreBase
from falousi.domain import dates, merchant_identity, policy
from falousi.storage import store as store_mod
from falousi.storage.audit import Audit
from falousi.storage.tables import time_key


def _merge_aliases(target: dict[str, Any], sources: list[dict[str, Any]]) -> list[str]:
    merged: list[str] = []
    for row in [target, *sources]:
        for raw in (
            row.get("RowKey"),
            row.get("name"),
            row.get("name_en"),
            row.get("name_ar"),
            *policy.merchant_aliases(row),
        ):
            key = policy.merchant_key(raw) or str(raw or "").strip()
            if key and key not in merged:
                merged.append(key)
    return merged


def _append_seen(seen_ids: list[str], raw_seen: Any) -> None:
    for sid in _decode_json(raw_seen or "[]", []):
        if sid and sid not in seen_ids:
            seen_ids.append(sid)


def _accumulate_row_counts(
    row: dict[str, Any], cat_counts: dict[str, int], seen_ids: list[str]
) -> tuple[int, str]:
    for k, v in _decode_json(row.get("category_counts") or "{}", {}).items():
        cat_counts[k] = int(cat_counts.get(k) or 0) + int(v or 0)
    _append_seen(seen_ids, row.get("seen_ids"))
    return int(row.get("count") or 0), str(row.get("last_date") or "")


def _merge_counts(
    target: dict[str, Any], sources: list[dict[str, Any]]
) -> tuple[dict[str, int], str, int, list[str], str]:
    cat_counts: dict[str, int] = {}
    seen_ids: list[str] = []
    total_count = 0
    last_date = ""
    for row in [target, *sources]:
        cnt, dt = _accumulate_row_counts(row, cat_counts, seen_ids)
        total_count += cnt
        last_date = max(last_date, dt)
    best_cat = (
        max(cat_counts, key=lambda k: int(cat_counts[k]))
        if cat_counts
        else str(target.get("category") or "")
    )
    return cat_counts, best_cat, total_count, seen_ids[-100:], last_date


def _merge_amount_rules(
    target: dict[str, Any], sources: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    rules = list(policy.merchant_amount_rules(target))
    for src in sources:
        for item in policy.merchant_amount_rules(src):
            rules = policy.upsert_amount_rule(
                rules, item["pt"], item["category"], item["kind"], item["note"]
            )
    return rules


def _first_nonempty(rows: list[dict[str, Any]], field: str) -> str:
    return next((str(r.get(field) or "") for r in rows if r.get(field)), "")


def _build_merged_patch(target: dict[str, Any], sources: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = [target, *sources]
    name_en = _first_nonempty(ordered, "name_en")
    name_ar = _first_nonempty(ordered, "name_ar")
    store_type = _first_nonempty(ordered, "store_type")
    aliases = _merge_aliases(target, sources)
    cat_counts, best_cat, total_count, seen_ids, last_date = _merge_counts(target, sources)
    rules = _merge_amount_rules(target, sources)
    return {
        "name": str(target.get("name") or name_en or name_ar),
        "name_en": name_en,
        "name_ar": name_ar,
        "aliases": json.dumps(aliases, ensure_ascii=False),
        "store_type": store_type,
        "category": best_cat,
        "category_counts": json.dumps(cat_counts, ensure_ascii=False),
        "count": total_count,
        "last_date": last_date,
        "seen_ids": json.dumps(seen_ids, ensure_ascii=False),
        "amount_rules": json.dumps(rules, ensure_ascii=False),
    }


def _keys_for_row(src: dict[str, Any]) -> set[str]:
    raw_items = [
        src.get("RowKey"),
        src.get("name"),
        src.get("name_en"),
        src.get("name_ar"),
        *policy.merchant_aliases(src),
    ]
    out: set[str] = set()
    for val in raw_items:
        cleaned = policy.merchant_key(val) or str(val or "").strip()
        if cleaned:
            out.add(cleaned)
    if rk := str(src.get("RowKey") or "").strip():
        out.add(rk)
    return out


def _source_key_set(sources: list[dict[str, Any]]) -> set[str]:
    keys: set[str] = set()
    for src in sources:
        keys.update(_keys_for_row(src))
    return keys


def _row_matches_source(row: dict[str, Any], src_keys: set[str]) -> bool:
    mid = str(row.get("merchant_id") or "").strip()
    mk = str(row.get("merchant_key") or "").strip()
    raw_mk = policy.merchant_key(row.get("merchant") or "")
    return bool(
        (mid and mid in src_keys) or (mk and mk in src_keys) or (raw_mk and raw_mk in src_keys)
    )


def _compact_merchant(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": row["RowKey"],
        "name": row.get("name") or "",
        "name_en": row.get("name_en") or "",
        "name_ar": row.get("name_ar") or "",
        "store_type": row.get("store_type") or "",
        "count": int(row.get("count") or 0),
    }


def _available_sources(
    raw_keys: list[Any], tkey: str, by_key: dict[str, dict[str, Any]], claimed: set[str]
) -> list[dict[str, Any]]:
    cleaned = (str(k).strip() for k in raw_keys)
    return [by_key[k] for k in cleaned if k and k in by_key and k != tkey and k not in claimed]


def _cluster_confidence(raw_conf: Any) -> float:
    return 0.9 if raw_conf == "high" else 0.7


def _build_llm_cluster(
    item: dict[str, Any], by_key: dict[str, dict[str, Any]], claimed: set[str]
) -> dict[str, Any] | None:
    tkey = str(item.get("target_key") or "").strip()
    if tkey not in by_key or tkey in claimed:
        return None
    sources = _available_sources(item.get("source_keys") or [], tkey, by_key, claimed)
    if not sources:
        return None
    claimed.add(tkey)
    claimed.update(str(s["RowKey"]) for s in sources)
    return {
        "target": by_key[tkey],
        "sources": sources,
        "name_en": str(item.get("name_en") or ""),
        "name_ar": str(item.get("name_ar") or ""),
        "reason": str(item.get("reason") or "cross_script_llm"),
        "confidence": _cluster_confidence(item.get("confidence")),
    }


def _merge_llm_clusters(
    det_clusters: list[dict[str, Any]],
    llm_result: dict[str, Any] | None,
    by_key: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(llm_result, dict):
        return det_clusters
    claimed = {
        str(r["RowKey"])
        for c in det_clusters
        for r in [c["target"], *c["sources"]]
        if r.get("RowKey")
    }
    extra = [
        built
        for item in (llm_result.get("clusters") or [])
        if (built := _build_llm_cluster(item, by_key, claimed)) is not None
    ]
    return [*det_clusters, *extra]


def _affected_count(rows: list[dict[str, Any]], cluster: dict[str, Any]) -> int:
    src_keys = _source_key_set(cluster["sources"])
    return sum(1 for row in rows if _row_matches_source(row, src_keys))


class MerchantsMergeMixin(_CoreBase):
    """Audited merchant merging, deletion, and duplicate cluster scanning."""

    def _repoint_refs(
        self,
        audit: Audit,
        run_id: str,
        target_key: str,
        target_name: str,
        src_keys: set[str],
        now: datetime,
    ) -> int:
        updated_tx = 0
        for tx in self.store.rows("transactions", "deleted eq false"):
            if not _row_matches_source(tx, src_keys):
                continue
            tx_patch: dict[str, Any] = {
                "merchant_id": target_key,
                "merchant_key": target_key,
                "merchant": target_name,
            }
            if tx.get("receipt"):
                rec = _decode_json(tx["receipt"], {})
                if isinstance(rec, dict) and rec.get("merchant"):
                    rec["merchant"] = target_name
                    tx_patch["receipt"] = json.dumps(rec, ensure_ascii=False)
            audit.write(run_id, "transactions", tx["RowKey"], "edit", tx_patch, now)
            updated_tx += 1
        self._repoint_rules(audit, run_id, target_key, src_keys, now)
        return updated_tx

    def _repoint_catrules(
        self, audit: Audit, run_id: str, target_key: str, src_keys: set[str], now: datetime
    ) -> None:
        if "catrules" not in store_mod.PARTITIONS:
            return
        for rule in self.store.rows("catrules"):
            if rule.get("match_type") not in ("merchant", "merchant_amount"):
                continue
            pk = policy.merchant_key(rule.get("pattern") or "")
            if pk in src_keys or str(rule.get("pattern") or "") in src_keys:
                audit.write(
                    run_id, "catrules", rule["RowKey"], "edit", {"pattern": target_key}, now
                )

    def _repoint_rules(
        self, audit: Audit, run_id: str, target_key: str, src_keys: set[str], now: datetime
    ) -> None:
        self._repoint_catrules(audit, run_id, target_key, src_keys, now)
        if "memories" not in store_mod.PARTITIONS:
            return
        for mem in self.store.rows("memories"):
            if str(mem.get("merchant_id") or "") in src_keys:
                audit.write(
                    run_id, "memories", mem["RowKey"], "edit", {"merchant_id": target_key}, now
                )

    def merge_merchants(
        self, source_ids: list[str], target_id: str, *, now: datetime
    ) -> dict[str, Any]:
        """Merge source merchant rows into `target_id` with full Audit undo support."""
        target_key = str(target_id or "").strip()
        target = self.store.get("merchants", target_key)
        if not target:
            raise ValueError("target_not_found")
        clean_src_ids = list(
            dict.fromkeys(s for s in (str(x).strip() for x in source_ids) if s and s != target_key)
        )
        sources = [row for sid in clean_src_ids if (row := self.store.get("merchants", sid))]
        if not sources:
            raise ValueError("sources_not_found")
        run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        patch = _build_merged_patch(target, sources)
        audit.write(run_id, "merchants", target_key, "edit", patch, now)
        self.store.merge("merchants", target_key, patch, replace_aliases=True)
        src_keys = _source_key_set(sources)
        updated_tx = self._repoint_refs(audit, run_id, target_key, patch["name"], src_keys, now)
        delete_shared = getattr(self.store, "delete_shared_merchant", None)
        for src in sources:
            sk = str(src["RowKey"])
            audit.record(run_id, "merchants", sk, "delete", dict(src), None, now)
            self.store.delete("merchants", sk)
            if callable(delete_shared):
                delete_shared(sk)
        return {
            "ok": True,
            "target_id": target_key,
            "merged": len(sources),
            "updated_entries": updated_tx,
            "run_id": run_id,
        }

    def delete_merchant(
        self, merchant_id: str, *, now: datetime, clear_refs: bool = False
    ) -> dict[str, Any]:
        """Audited delete of a merchant row, optionally clearing references on entries."""
        key = str(merchant_id or "").strip()
        row = self.store.get("merchants", key)
        if not row:
            raise ValueError("merchant_not_found")
        run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        cleared = 0
        if clear_refs:
            src_keys = _source_key_set([row])
            for tx in self.store.rows("transactions", "deleted eq false"):
                if _row_matches_source(tx, src_keys):
                    audit.write(
                        run_id,
                        "transactions",
                        tx["RowKey"],
                        "edit",
                        {"merchant": "", "merchant_key": "", "merchant_id": ""},
                        now,
                    )
                    cleared += 1
        audit.record(run_id, "merchants", key, "delete", dict(row), None, now)
        self.store.delete("merchants", key)
        delete_shared = getattr(self.store, "delete_shared_merchant", None)
        if callable(delete_shared):
            delete_shared(key)
        return {"ok": True, "deleted": key, "cleared_entries": cleared, "run_id": run_id}

    def scan_duplicate_merchants(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Dry-run scan combining deterministic clusters with optional cross-script LLM check."""
        merchants = [
            merchant_identity.ensure_bilingual_fields(m)
            for m in self.store.rows("merchants")
            if not m.get("merged_into")
        ]
        by_key = {str(m["RowKey"]): m for m in merchants if m.get("RowKey")}
        clusters = merchant_identity.detect_duplicate_clusters(merchants)
        dedup_fn = getattr(self, "_dedup_merchants", None)
        if callable(dedup_fn) and len(merchants) >= 2:
            compact = sorted(
                (_compact_merchant(m) for m in merchants),
                key=lambda r: (-r["count"], r["key"]),
            )[:60]
            try:
                from falousi.llm import usage

                cap_ok = now is None or not usage.over_cap(self.store, now)
                if cap_ok:
                    clusters = _merge_llm_clusters(clusters, dedup_fn(compact), by_key)
            except Exception:
                pass
        tx_rows = self.store.rows("transactions", "deleted eq false")
        return [
            cluster | {"affected_entries": _affected_count(tx_rows, cluster)}
            for cluster in clusters
        ]
