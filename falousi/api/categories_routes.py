"""Categories taxonomy CRUD, v2 commands/review, rules, lessons, and merchants routes."""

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
    _entry_sort_key,
    _json,
    _pt,
    _text,
    entry_view,
)
from falousi.domain import dates, policy
from falousi.storage import store as store_mod


class CategoriesRoutesMixin(_ApiHost):
    """Handle categories, taxonomy commands, rules, lessons, and merchants endpoints."""

    def create_category(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        from falousi import taxonomy

        data = self._body(body)
        parent_id = _text(data.get("parent_id", ""), "parent_id", 80)
        name_en = _text(data.get("name_en", ""), "name_en", policy.CATEGORY_PART)
        name_ar = _text(data.get("name_ar", ""), "name_ar", policy.CATEGORY_PART)
        if not (name_en or name_ar):
            raise Invalid("name")
        limit = data.get("limit")
        limit_pt = _pt(limit, "limit", 0) if limit else 0
        audit, run_id = self._category_run(now)
        try:
            node = taxonomy.create_node(
                self.store,
                audit,
                run_id,
                parent_id,
                name_en or name_ar,
                name_ar or name_en,
                now,
                pinned=bool(data.get("pinned", False)),
                description=_text(data.get("description", ""), "description", 240),
                limit_pt=limit_pt,
            )
        except ValueError as err:
            raise Invalid(str(err)) from err
        return _json({"ok": True, "category": node, "undo": {"run_id": run_id, "changes": 1}})

    def edit_category(
        self, key: str, *, body: bytes, now: datetime | None = None, **_: Any
    ) -> Response:
        from falousi import taxonomy

        data = self._body(body)
        raw_key = unquote(key)
        nodes = taxonomy.load_nodes(self.store)
        node = taxonomy.resolve_node(nodes, raw_key)
        target_key = node["id"] if node else raw_key
        if not self.store.get("categories", target_key):
            return _empty(404)
        if not any(k in data for k in ("name_en", "name_ar", "parent_id", "pinned", "description")):
            limit = data.get("limit")
            self.store.merge(
                "categories", target_key, {"limit_pt": _pt(limit, "limit", 0) if limit else 0}
            )
            return _json({"ok": True, "category": taxonomy.load_nodes(self.store).get(target_key)})
        eff_now = now or datetime.now(dates.TZ)
        audit, run_id = self._category_run(eff_now)
        try:
            if "parent_id" in data:
                taxonomy.move_node(
                    self.store,
                    audit,
                    run_id,
                    target_key,
                    _text(data.get("parent_id") or "", "parent_id", 80),
                    pinned=data.get("pinned"),
                    now=eff_now,
                )
            limit = data.get("limit")
            updated = taxonomy.rename_node(
                self.store,
                audit,
                run_id,
                target_key,
                name_en=(
                    _text(data["name_en"], "name_en", policy.CATEGORY_PART)
                    if "name_en" in data
                    else None
                ),
                name_ar=(
                    _text(data["name_ar"], "name_ar", policy.CATEGORY_PART)
                    if "name_ar" in data
                    else None
                ),
                description=(
                    _text(data["description"], "description", 240)
                    if "description" in data
                    else None
                ),
                pinned=bool(data["pinned"])
                if "pinned" in data and "parent_id" not in data
                else None,
                limit_pt=(_pt(limit, "limit", 0) if limit else 0) if "limit" in data else None,
                now=eff_now,
            )
        except ValueError as err:
            raise Invalid(str(err)) from err
        return _json({"ok": True, "category": updated, "undo": {"run_id": run_id, "changes": 1}})

    def categories_tree(self, **_: Any) -> Response:
        txs = self.store.rows("transactions", "deleted eq false")
        needs_review_count = sum(
            1 for r in txs if r.get("kind") in CATEGORY_KINDS and r.get("category_needs_review")
        )
        open_props = [
            p
            for p in self.store.rows("proposals", "status eq 'open'")
            if p.get("type") in ("cat_split", "cat_rule_suggest")
        ]
        return _json(
            {
                "categories": self.core.category_stats(),
                "needs_review_count": needs_review_count,
                "open_proposals_count": len(open_props),
            }
        )

    def _category_source(self, label: Any) -> str:
        key = self.core.category_key_of(
            _text(label, "category", policy.CATEGORY_MAX, required=True)
        )
        if not self.store.get("categories", key):
            raise Invalid("category")
        return key

    def _category_run(self, now: datetime) -> tuple[Any, str]:
        from falousi.storage.audit import Audit

        return Audit(self.store), store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])

    def move_category(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        from falousi import taxonomy

        data = self._body(body)
        source = self._category_source(data.get("from"))
        target = policy.category_path(
            _text(data.get("to"), "to", policy.CATEGORY_MAX, required=True)
        )
        nodes = taxonomy.load_nodes(self.store)
        src_node = nodes.get(source)
        src_key = policy.category_key(src_node["canonical"]) if src_node else source
        if (
            not policy.category_key(target)
            or policy.category_key(target) == src_key
            or policy.in_category(target, src_key)
        ):
            raise Invalid("to")
        audit, run_id = self._category_run(now)
        moved, into = self.core.merge_category(audit, run_id, source, target, now)
        return _json(
            {"ok": True, "moved": moved, "into": into, "undo": {"run_id": run_id, "changes": 1}}
        )

    def delete_category(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        source = self._category_source(data.get("path"))
        audit, run_id = self._category_run(now)
        moved = self.core.delete_category(audit, run_id, source, now)
        return _json({"ok": True, "moved": moved, "undo": {"run_id": run_id, "changes": 1}})

    def tidy_categories(self, *, now: datetime, **_: Any) -> Response:
        return _json({"proposals": self.core.tidy_proposals(now)})

    def _run_category_command(self, fn: Any, body: bytes, key: str, now: datetime) -> Response:
        from falousi import categorizer

        data = self._body(body)
        val = (
            _text(data.get("instruction"), "instruction", 400, True)
            if key == "instruction"
            else data.get("operations")
        )
        if key == "operations" and (not isinstance(val, list) or not val):
            raise Invalid("operations")
        try:
            return _json(fn(categorizer, self.core, val, now=now))
        except (ValidationError, ValueError) as err:
            raise Invalid("command" if key == "instruction" else "operations") from err

    def preview_category_command(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        return self._run_category_command(
            lambda mod, core, val, *, now: mod.preview_category_command(core, val, now=now),
            body,
            "instruction",
            now,
        )

    def apply_category_command(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        return self._run_category_command(
            lambda mod, core, val, *, now: mod.apply_category_command(core, val, now=now),
            body,
            "operations",
            now,
        )

    def rebuild_categories(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        from falousi import categorizer
        from falousi.api.helpers import _month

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

    def categories_review(self, **_: Any) -> Response:
        from falousi import taxonomy

        nodes = taxonomy.load_nodes(self.store)
        txs = [
            r
            for r in self.store.rows("transactions", "deleted eq false")
            if r.get("kind") in CATEGORY_KINDS and r.get("category_needs_review")
        ]
        entries = [
            entry_view(r, self._names()) for r in sorted(txs, key=_entry_sort_key, reverse=True)
        ]
        open_props = [
            {
                "id": p["RowKey"],
                "type": p["type"],
                "payload": json.loads(p["payload"]),
                "reason": p["reason"],
                "created_utc": p.get("created_utc", ""),
            }
            for p in self.store.rows("proposals", "status eq 'open'")
            if p.get("type") in ("cat_split", "cat_rule_suggest")
        ]
        return _json(
            {"entries": entries, "proposals": open_props, "categories": list(nodes.values())}
        )

    def resolve_category_review(
        self, row_key: str, *, body: bytes, now: datetime, **_: Any
    ) -> Response:
        from falousi import catrules, taxonomy
        from falousi.storage.audit import Audit

        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        data = self._body(body)
        nodes = taxonomy.load_nodes(self.store)
        cat_id = _text(data.get("category_id", ""), "category_id", 80)
        cat_label = _text(data.get("category", ""), "category", policy.CATEGORY_MAX)
        node = nodes.get(cat_id) if cat_id else None
        if not node and cat_label:
            node = taxonomy.ensure_path(self.store, cat_label, now)
        if not node:
            raise Invalid("category")
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        patch = {
            "category_id": node["id"],
            "category": node["canonical"],
            "category_source": "owner",
            "category_confidence": 1.0,
            "category_needs_review": False,
        }
        Audit(self.store).write(run_id, "transactions", row_key, "resolve_review", patch, now)
        self.core.learn(row, {"category": node["canonical"]}, now)
        rule_created = None
        if data.get("save_rule"):
            pattern = _text(
                data.get("pattern") or row.get("merchant") or row.get("note") or "",
                "pattern",
                120,
                True,
            )
            match_type = data.get("match_type") or (
                "merchant" if row.get("merchant") else "keyword"
            )
            validated = catrules.CategoryRuleInput.model_validate(
                {
                    "name": f"{pattern} → {node['name_en']}",
                    "match_type": match_type,
                    "pattern": pattern,
                    "scope": data.get("scope") or "exact",
                    "target_category_id": node["id"],
                    "priority": int(data.get("priority") or 50),
                }
            )
            rid = f"cr_{uuid4().hex[:8]}"
            self.store.merge(
                "catrules",
                rid,
                validated.model_dump() | {"created_utc": now.isoformat(), "hits": 1},
            )
            rule_created = self._catrule_view(
                self.store.get("catrules", rid), taxonomy.load_nodes(self.store)
            )
        updated = self.store.get("transactions", row_key)
        return _json(
            {
                "ok": True,
                "entry": entry_view(updated, self._names()),
                "rule": rule_created,
                "undo": {"run_id": run_id, "changes": 1},
            }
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
        self.core.forget_lesson(key)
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
