"""Merchant directory, bilingual metadata editing, duplicate scanning, and merge routes."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from urllib.parse import unquote

from falousi.api.helpers import (
    SPENDING_KINDS,
    Invalid,
    Response,
    _ApiHost,
    _empty,
    _json,
    _parse_receipt,
    _text,
)
from falousi.domain import merchant_identity, policy
from falousi.storage import store as store_mod


def _audit_changes(store: Any, run_id: str) -> int:
    return len(store.rows("audit", f"run_id eq '{run_id}'"))


def _clean_aliases(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        raise Invalid("aliases")
    keys = (policy.merchant_key(str(item)) for item in raw)
    return list(dict.fromkeys(ak for ak in keys if ak))


def _row_merchant_candidates(tx: dict[str, Any]) -> tuple[str, str, str]:
    rec = _parse_receipt(tx.get("receipt"))
    raw_m = str(tx.get("merchant") or (rec.get("merchant") if rec else "") or "")
    mid = str(tx.get("merchant_id") or "").strip()
    mk = str(tx.get("merchant_key") or "").strip()
    return mid, mk, policy.merchant_key(raw_m) if raw_m else ""


def _merchant_error_status(err: ValueError) -> int:
    return (
        404 if str(err) in ("target_not_found", "sources_not_found", "merchant_not_found") else 400
    )


def _validate_rule_mode(value: Any) -> str:
    mode = str(value or "auto")
    if mode not in policy.MERCHANT_RULE_MODES:
        raise Invalid("rule_mode")
    return mode


def _validate_default_kind(value: Any) -> str:
    dk = str(value or "")
    if dk and dk not in ("free", "fixed"):
        raise Invalid("default_kind")
    return dk


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_merge_body(data: dict[str, Any]) -> tuple[list[str], str]:
    raw_sources = data.get("source_ids")
    target_id = data.get("target_id")
    if not isinstance(raw_sources, list) or not raw_sources:
        raise Invalid("source_ids")
    if not all(_is_nonempty_str(item) for item in raw_sources):
        raise Invalid("source_ids")
    if not isinstance(target_id, str) or not target_id.strip():
        raise Invalid("target_id")
    return [str(item).strip() for item in raw_sources], target_id.strip()


def _text_patch_fields(data: dict[str, Any]) -> dict[str, Any]:
    specs = (
        ("default_note", 80, False),
        ("store_type", 80, False),
        ("name", 80, True),
        ("name_en", 80, False),
        ("name_ar", 80, False),
    )
    out: dict[str, Any] = {}
    for field, limit, required in specs:
        if field in data:
            raw = data[field] if required else (data[field] or "")
            out[field] = _text(raw, field, limit, required)
    return out


def _rule_patch_fields(core: Any, data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "rule_mode" in data:
        out["rule_mode"] = _validate_rule_mode(data["rule_mode"])
    if "category" in data:
        cat = _text(data["category"] or "", "category", policy.CATEGORY_MAX)
        out["category"] = core.category(cat) if cat else ""
    if "default_kind" in data:
        out["default_kind"] = _validate_default_kind(data["default_kind"])
    return out


class MerchantsRoutesMixin(_ApiHost):
    """Serve enriched merchant lists, edits, duplicate scans, merges, and deletion."""

    @staticmethod
    def _merchant_view(
        row: dict[str, Any],
        *,
        total_pt: int = 0,
        memory_count: int = 0,
    ) -> dict[str, Any]:
        norm = merchant_identity.ensure_bilingual_fields(row)
        rk = str(row["RowKey"])
        return {
            "id": rk,
            "key": rk,
            "name": norm["name"] or rk,
            "name_en": norm["name_en"],
            "name_ar": norm["name_ar"],
            "aliases": policy.merchant_aliases(row),
            "store_type": row.get("store_type", ""),
            "count": int(row.get("count") or 0),
            "total_pt": total_pt,
            "last_date": row.get("last_date", ""),
            "rule_mode": row.get("rule_mode") or "auto",
            "category": row.get("category", ""),
            "default_kind": row.get("default_kind", ""),
            "default_note": row.get("default_note", ""),
            "amount_rules": policy.merchant_amount_rules(row),
            "memory_count": memory_count,
        }

    def _merchant_totals(self, merchants: list[dict[str, Any]]) -> dict[str, int]:
        alias_index = merchant_identity.build_alias_index(merchants)
        totals: dict[str, int] = {}
        for tx in self.store.rows("transactions", "deleted eq false"):
            if tx.get("kind") not in SPENDING_KINDS:
                continue
            cands = _row_merchant_candidates(tx)
            canon = next((alias_index[c] for c in cands if c and c in alias_index), None)
            if canon is None:
                continue
            cid = str(canon["RowKey"])
            totals[cid] = totals.get(cid, 0) + policy.my_share(tx)
        return totals

    def _memory_counts(self) -> dict[str, int]:
        if "memories" not in store_mod.PARTITIONS:
            return {}
        counts: dict[str, int] = {}
        for mem in self.store.rows("memories"):
            mid = str(mem.get("merchant_id") or "").strip()
            if mid:
                counts[mid] = counts.get(mid, 0) + 1
        return counts

    def _resolve_merchant_key(self, raw_key: str) -> str | None:
        decoded = unquote(raw_key).strip()
        if not decoded:
            return None
        merchants = self.store.rows("merchants")
        index = merchant_identity.build_alias_index(merchants)
        hit = index.get(decoded) or index.get(policy.merchant_key(decoded))
        return str(hit["RowKey"]) if hit is not None else None

    def _view_with_stats(
        self,
        row: dict[str, Any],
        totals: dict[str, int],
        mem_counts: dict[str, int],
    ) -> dict[str, Any]:
        rk = str(row["RowKey"])
        return self._merchant_view(
            row, total_pt=totals.get(rk, 0), memory_count=mem_counts.get(rk, 0)
        )

    def merchants_list(self, **_: Any) -> Response:
        all_rows = self.store.rows("merchants")
        totals = self._merchant_totals(all_rows)
        mem_counts = self._memory_counts()
        active = sorted(
            (r for r in all_rows if not r.get("merged_into")),
            key=lambda r: (-(int(r.get("count") or 0)), str(r.get("name") or "")),
        )
        return _json({"merchants": [self._view_with_stats(r, totals, mem_counts) for r in active]})

    def scan_duplicate_merchants(self, *, now: datetime, **_: Any) -> Response:
        raw_clusters = self.core.scan_duplicate_merchants(now)
        all_rows = self.store.rows("merchants")
        totals = self._merchant_totals(all_rows)
        mem_counts = self._memory_counts()
        clusters = [self._cluster_view(c, totals, mem_counts) for c in raw_clusters]
        return _json({"clusters": clusters})

    def _cluster_view(
        self,
        cluster: dict[str, Any],
        totals: dict[str, int],
        mem_counts: dict[str, int],
    ) -> dict[str, Any]:
        out: dict[str, Any] = {
            "target": self._view_with_stats(cluster["target"], totals, mem_counts),
            "sources": [
                self._view_with_stats(src, totals, mem_counts) for src in cluster["sources"]
            ],
            "reason": cluster.get("reason", ""),
            "confidence": float(cluster.get("confidence") or 0.0),
            "affected_entries": int(cluster.get("affected_entries") or 0),
        }
        for field in ("name_en", "name_ar"):
            if cluster.get(field):
                out[field] = str(cluster[field])
        return out

    def _audited_merchant_op(self, action: Any, fields: tuple[str, ...]) -> Response:
        try:
            res = action()
        except ValueError as err:
            return _json({"error": str(err)}, _merchant_error_status(err))
        run_id = res["run_id"]
        payload: dict[str, Any] = {"ok": True}
        for key in fields:
            payload[key] = res[key]
        payload["undo"] = {"run_id": run_id, "changes": _audit_changes(self.store, run_id)}
        return _json(payload)

    def merge_merchants_route(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        source_ids, target_id = _validate_merge_body(self._body(body))
        return self._audited_merchant_op(
            lambda: self.core.merge_merchants(source_ids, target_id, now=now),
            ("target_id", "merged", "updated_entries"),
        )

    def _build_merchant_patch(self, data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        patch = _text_patch_fields(data) | _rule_patch_fields(self.core, data)
        replace_aliases = False
        if "aliases" in data:
            patch["aliases"] = json.dumps(_clean_aliases(data["aliases"]), ensure_ascii=False)
            replace_aliases = True
        return patch, replace_aliases

    def _single_merchant_response(self, key: str) -> Response:
        all_rows = self.store.rows("merchants")
        updated = self.store.get("merchants", key)
        totals = self._merchant_totals(all_rows)
        mem_counts = self._memory_counts()
        return _json({"ok": True, "merchant": self._view_with_stats(updated, totals, mem_counts)})

    def patch_merchant(self, raw_key: str, *, body: bytes, **_: Any) -> Response:
        key = self._resolve_merchant_key(raw_key)
        if not key:
            return _empty(404)
        patch, replace_aliases = self._build_merchant_patch(self._body(body))
        if patch:
            self.store.merge("merchants", key, patch, replace_aliases=replace_aliases)
        return self._single_merchant_response(key)

    def delete_merchant_route(
        self, raw_key: str, *, query: dict[str, Any], now: datetime, **_: Any
    ) -> Response:
        key = self._resolve_merchant_key(raw_key)
        if not key:
            return _empty(404)
        clear_refs = str(query.get("clear_refs") or "") in ("1", "true")
        return self._audited_merchant_op(
            lambda: self.core.delete_merchant(key, now=now, clear_refs=clear_refs),
            ("deleted", "cleared_entries"),
        )

    def delete_merchant_rule(self, raw_key: str, idx_str: str, **_: Any) -> Response:
        key = self._resolve_merchant_key(raw_key)
        if not key:
            return _empty(404)
        row = self.store.get("merchants", key)
        if not row:
            return _empty(404)
        idx = int(idx_str)
        rules = policy.merchant_amount_rules(row)
        if idx < 0 or idx >= len(rules):
            return _empty(404)
        rules.pop(idx)
        self.store.merge("merchants", key, {"amount_rules": json.dumps(rules, ensure_ascii=False)})
        return self._single_merchant_response(key)
