"""Category taxonomy CRUD, v2 AI commands, tidy proposals, and review queue routes."""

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
from falousi.storage.parallel import run_parallel


class CategoriesRoutesMixin(_ApiHost):
    """Handle category tree CRUD, taxonomy commands, tidy proposals, and review queue."""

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
        loaded = run_parallel(
            {
                "txs": lambda: self.store.rows("transactions", "deleted eq false"),
                "proposals": lambda: self.store.rows("proposals", "status eq 'open'"),
                "categories": lambda: self.store.rows("categories"),
            }
        )
        txs = loaded["txs"]
        needs_review_count = sum(
            1 for r in txs if r.get("kind") in CATEGORY_KINDS and r.get("category_needs_review")
        )
        open_props = [
            p for p in loaded["proposals"] if p.get("type") in ("cat_split", "cat_rule_suggest")
        ]
        return _json(
            {
                "categories": self.core.category_stats(live_rows=txs),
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

    def categories_review(self, **_: Any) -> Response:
        from falousi import taxonomy

        loaded = run_parallel(
            {
                "categories": lambda: self.store.rows("categories"),
                "txs": lambda: self.store.rows("transactions", "deleted eq false"),
                "proposals": lambda: self.store.rows("proposals", "status eq 'open'"),
                "people": lambda: self.store.rows("people"),
            }
        )
        nodes = taxonomy.load_nodes(self.store)
        txs = [
            r
            for r in loaded["txs"]
            if r.get("kind") in CATEGORY_KINDS and r.get("category_needs_review")
        ]
        names = {row["RowKey"]: row["name"] for row in loaded["people"]}
        entries = [entry_view(r, names) for r in sorted(txs, key=_entry_sort_key, reverse=True)]
        open_props = [
            {
                "id": p["RowKey"],
                "type": p["type"],
                "payload": json.loads(p["payload"]),
                "reason": p["reason"],
                "created_utc": p.get("created_utc", ""),
            }
            for p in loaded["proposals"]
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
