"""Category batch rebuild, custom category rules, learned lessons, and merchant CRUD routes."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from urllib.parse import unquote
from uuid import uuid4

from pydantic import ValidationError

from falousi.api.helpers import (
    CATEGORY_KINDS,
    Invalid,
    Response,
    _ApiHost,
    _empty,
    _json,
    _month,
    _text,
    entry_view,
)
from falousi.domain import policy
from falousi.storage import store as store_mod


class CatRulesRoutesMixin(_ApiHost):
    """Manage batch category rebuilds, custom catrules, learned lessons, and merchants."""

    def rebuild_categories(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        from falousi import categorizer

        data = self._body(body)
        raw_month = data.get("month") or "all"
        month = "all" if raw_month == "all" else _month(raw_month)
        dry_run = bool(data.get("dry_run", True))
        include_owner = bool(data.get("include_owner", False))
        rows = (
            self.store.rows("transactions", "deleted eq false")
            if month == "all"
            else self.core.month_rows(month)
        )
        targets = [r for r in rows if r.get("kind") in CATEGORY_KINDS]
        return _json(
            categorizer.categorize_batch(
                self.core,
                targets,
                now=now,
                dry_run=dry_run,
                include_owner=include_owner,
                force_ai=True,
            )
        )

    @staticmethod
    def _catrule_view(row: dict[str, Any], nodes: dict[str, Any] | None = None) -> dict[str, Any]:
        nid = row.get("target_category_id") or ""
        node = (nodes or {}).get(nid) or {}
        return {
            "id": row["RowKey"],
            "name": row.get("name") or row.get("pattern") or "",
            "match_type": row.get("match_type") or "keyword",
            "pattern": row.get("pattern") or "",
            "scope": row.get("scope") or "exact",
            "target_category_id": nid,
            "target_path": node.get("canonical") or nid,
            "target_path_en": node.get("canonical_en") or node.get("canonical") or nid,
            "priority": int(row.get("priority") or 100),
            "min_amount_pt": row.get("min_amount_pt"),
            "max_amount_pt": row.get("max_amount_pt"),
            "kind_filter": row.get("kind_filter") or "",
            "enabled": bool(row.get("enabled", True)),
            "hits": int(row.get("hits") or 0),
        }

    def list_catrules(self, **_: Any) -> Response:
        from falousi import catrules, taxonomy

        return _json({"rules": catrules.list_views(self.store, taxonomy.load_nodes(self.store))})

    def create_catrule(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        from falousi import catrules, taxonomy

        data = self._body(body)
        try:
            validated = catrules.CategoryRuleInput.model_validate(data)
        except ValidationError as err:
            raise Invalid("rule") from err
        nodes = taxonomy.load_nodes(self.store)
        if validated.target_category_id not in nodes:
            raise Invalid("target_category_id")
        rid = f"cr_{uuid4().hex[:8]}"
        self.store.merge(
            "catrules", rid, validated.model_dump() | {"created_utc": now.isoformat(), "hits": 0}
        )
        return _json(
            {"ok": True, "rule": self._catrule_view(self.store.get("catrules", rid), nodes)}
        )

    def patch_catrule(self, rule_id: str, *, body: bytes, **_: Any) -> Response:
        from falousi import catrules, taxonomy

        row = self.store.get("catrules", rule_id)
        if not row:
            return _empty(404)
        keys = (
            "name",
            "match_type",
            "pattern",
            "scope",
            "target_category_id",
            "priority",
            "min_amount_pt",
            "max_amount_pt",
            "kind_filter",
            "enabled",
        )
        merged = {k: row[k] for k in keys if k in row} | self._body(body)
        try:
            validated = catrules.CategoryRuleInput.model_validate(merged)
        except ValidationError as err:
            raise Invalid("rule") from err
        nodes = taxonomy.load_nodes(self.store)
        if validated.target_category_id not in nodes:
            raise Invalid("target_category_id")
        self.store.merge("catrules", rule_id, validated.model_dump())
        return _json(
            {"ok": True, "rule": self._catrule_view(self.store.get("catrules", rule_id), nodes)}
        )

    def delete_catrule(self, rule_id: str, **_: Any) -> Response:
        if not self.store.get("catrules", rule_id):
            return _empty(404)
        self.store.delete("catrules", rule_id)
        return _json({"ok": True})

    def test_catrule(self, *, body: bytes, **_: Any) -> Response:
        from falousi import catrules

        data = self._body(body)
        try:
            validated = catrules.CategoryRuleInput.model_validate(data)
        except ValidationError as err:
            raise Invalid("rule") from err
        txs = self.store.rows("transactions", "deleted eq false")
        merchants = self.store.rows("merchants") if "merchants" in store_mod.PARTITIONS else ()
        matches = catrules.test_rule_against_rows(validated.model_dump(), txs, merchants=merchants)
        return _json(
            {"count": len(matches), "sample": [entry_view(r, self._names()) for r in matches[:15]]}
        )

    def learned(self, **_: Any) -> Response:
        lessons = sorted(
            self.store.rows("lessons"), key=lambda row: row.get("updated_utc", ""), reverse=True
        )
        return _json(
            {
                "lessons": [
                    {
                        "key": row["RowKey"],
                        "was": row.get("was", ""),
                        "note": row["note"],
                        "category": row.get("category", ""),
                        "kind": row["kind"],
                        "count": row.get("count", 1),
                    }
                    for row in lessons
                ],
                "notes": [
                    {"id": row["RowKey"], "text": row["text"]}
                    for row in self.store.rows("agentnotes")
                ],
            }
        )

    def delete_lesson(self, key: str, **_: Any) -> Response:
        self.core.forget_lesson(unquote(key))
        return _json({"ok": True})

    @staticmethod
    def _merchant_view(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "key": row["RowKey"],
            "name": row.get("name") or row["RowKey"],
            "store_type": row.get("store_type", ""),
            "category": row.get("category", ""),
            "rule_mode": row.get("rule_mode") or "auto",
            "default_kind": row.get("default_kind", ""),
            "default_note": row.get("default_note", ""),
            "aliases": policy.merchant_aliases(row),
            "amount_rules": policy.merchant_amount_rules(row),
            "count": int(row.get("count") or 0),
            "last_date": row.get("last_date", ""),
        }

    def merchants_list(self, **_: Any) -> Response:
        rows = sorted(
            self.store.rows("merchants"),
            key=lambda r: (-(int(r.get("count") or 0)), r.get("name", "")),
        )
        return _json({"merchants": [self._merchant_view(r) for r in rows]})

    def _build_merchant_patch(self, data: dict[str, Any]) -> dict[str, Any]:
        patch: dict[str, Any] = {}
        if "rule_mode" in data:
            mode = str(data["rule_mode"] or "auto")
            if mode not in policy.MERCHANT_RULE_MODES:
                raise Invalid("rule_mode")
            patch["rule_mode"] = mode
        if "category" in data:
            cat = _text(data["category"] or "", "category", policy.CATEGORY_MAX)
            patch["category"] = self.core.category(cat) if cat else ""
        if "default_kind" in data:
            dk = str(data["default_kind"] or "")
            if dk and dk not in ("free", "fixed"):
                raise Invalid("default_kind")
            patch["default_kind"] = dk
        if "default_note" in data:
            patch["default_note"] = _text(data["default_note"] or "", "default_note", 80)
        if "name" in data:
            patch["name"] = _text(data["name"], "name", 80, True)
        if "aliases" in data and isinstance(data["aliases"], list):
            keys = list(
                dict.fromkeys(
                    ak for ak in (policy.merchant_key(str(a)) for a in data["aliases"]) if ak
                )
            )
            patch["aliases"] = json.dumps(keys, ensure_ascii=False)
        return patch

    def patch_merchant(self, raw_key: str, *, body: bytes, **_: Any) -> Response:
        key = unquote(raw_key)
        if not self.store.get("merchants", key):
            return _empty(404)
        patch = self._build_merchant_patch(self._body(body))
        if patch:
            self.store.merge("merchants", key, patch)
        return _json(
            {"ok": True, "merchant": self._merchant_view(self.store.get("merchants", key))}
        )

    def delete_merchant_rule(self, raw_key: str, idx_str: str, **_: Any) -> Response:
        key = unquote(raw_key)
        row = self.store.get("merchants", key)
        if not row:
            return _empty(404)
        idx = int(idx_str)
        rules = policy.merchant_amount_rules(row)
        if idx < 0 or idx >= len(rules):
            return _empty(404)
        rules.pop(idx)
        self.store.merge("merchants", key, {"amount_rules": json.dumps(rules, ensure_ascii=False)})
        updated = self.store.get("merchants", key)
        return _json({"ok": True, "merchant": self._merchant_view(updated)})
