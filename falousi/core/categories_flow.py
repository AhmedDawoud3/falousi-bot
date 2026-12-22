"""Category tree management, taxonomy mutations, and lesson learning."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from falousi import taxonomy, usage
from falousi.core.shared import (
    CATEGORIZABLE_KINDS,
    HABIT_ROWS,
    HABITS_SECONDS,
    LESSONS_MAX,
    _CoreBase,
    cfg,
)
from falousi.domain import policy


def _format_merchant_label(row: dict[str, Any]) -> str:
    en = str(row.get("name_en") or "").strip()
    ar = str(row.get("name_ar") or "").strip()
    if en and ar and en.lower() != ar.lower():
        return f"{en} / {ar}"
    return en or ar or str(row.get("name") or "").strip()


def _known_merchant_labels(merchants: list[dict[str, Any]], limit: int = 60) -> list[str]:
    rows = [m for m in merchants if isinstance(m, dict)]
    rows.sort(key=lambda m: str(m.get("last_date") or ""), reverse=True)
    rows.sort(key=lambda m: int(m.get("count") or 0), reverse=True)
    labels: list[str] = []
    for row in rows:
        label = _format_merchant_label(row)
        if label and label not in labels:
            labels.append(label)
        if len(labels) >= limit:
            break
    return labels


class CategoriesFlowMixin(_CoreBase):
    """Manage category taxonomy, stats, tidy proposals, and owner lessons."""

    def _person(self, name: str, friend_user_id: str = "", friend_handle: str = "") -> str:
        """People are keyed by normalized name (or existing linked Friend row)."""
        if friend_user_id:
            return self._person_for_friend(name, friend_user_id, friend_handle)
        key = policy.normalize(name) or name
        if not self.store.get("people", key):
            self.store.merge("people", key, {"name": name})
        return key

    def category(self, label: str, write: Any = None) -> str:
        """Cleaned category path in its stored spelling; creates missing v2 nodes."""
        if not (label or "").strip():
            return ""
        known = self.store.get("categories", policy.category_key(label))
        if known and known.get("canonical"):
            return known["canonical"]
        nodes = taxonomy.load_nodes(self.store)
        existing = taxonomy.resolve_node(nodes, label)
        if existing:
            return existing["canonical"]
        node = taxonomy.ensure_path(self.store, label, datetime.now(UTC), write=write)
        return node["canonical"] if node else ""

    def category_key_of(self, label: str) -> str:
        """Key/id of a category named by owner or model."""
        nodes = taxonomy.load_nodes(self.store)
        hit = taxonomy.resolve_node(nodes, label)
        if hit:
            return hit["id"]
        key = policy.category_key(label)
        return (
            key
            if self.store.get("categories", key)
            else policy.category_key(policy.category_path(label))
        )

    def rows_in_category(self, source: str) -> list[dict[str, Any]]:
        from falousi.categories.analytics_slices import row_touches_node
        from falousi.planner.slices import row_in_category

        nodes = taxonomy.load_nodes(self.store)
        src_node = taxonomy.resolve_node(nodes, source)
        src_key = (
            policy.category_key(src_node["canonical"]) if src_node else policy.category_key(source)
        )
        return [
            row
            for row in self.store.rows("transactions", "deleted eq false")
            if (src_node and row_touches_node(row, src_node["id"], nodes))
            or row_in_category(row, src_key)
        ]

    def merge_category(
        self, audit: Any, run_id: str, source: str, to_label: str, now: datetime
    ) -> tuple[int, str]:
        """Move `source` with everything under it to `to_label` in one undoable run."""
        nodes = taxonomy.load_nodes(self.store)
        src_node = taxonomy.resolve_node(nodes, source)
        if src_node and taxonomy.is_node_id(src_node["id"]):
            moving = self.rows_in_category(src_node["id"])
            tgt_node = taxonomy.ensure_path(self.store, to_label, now, audit=audit, run_id=run_id)
            if not tgt_node:
                raise ValueError("invalid target")
            kept = taxonomy.merge_nodes(
                self.store, audit, run_id, src_node["id"], tgt_node["id"], now=now
            )
            return len(moving), kept["canonical"]

        def write(table: str, row: str, fields: dict[str, Any]) -> Any:
            return audit.write(run_id, table, row, "category", fields, now)

        moving = self.rows_in_category(source)
        to_path = self.category(to_label, write)
        for row in moving:
            rest = policy.stored_parts(row["category"])[source.count("›") + 1 :]
            path = self.category(policy.CATEGORY_SEP.join([to_path, *rest]), write)
            audit.write(run_id, "transactions", row["RowKey"], "merge", {"category": path}, now)
        for node in self.store.rows("categories"):
            if policy.in_category(node["canonical"], source):
                rest = policy.stored_parts(node["canonical"])[source.count("›") + 1 :]
                path = self.category(policy.CATEGORY_SEP.join([to_path, *rest]), write)
                kept = self.store.get("categories", policy.category_key(path))
                if kept and node.get("limit_pt") and not kept.get("limit_pt"):
                    audit.write(
                        run_id,
                        "categories",
                        kept["RowKey"],
                        "merge",
                        {"limit_pt": node["limit_pt"]},
                        now,
                    )
                self.store.delete("categories", node["RowKey"])
                audit.record(run_id, "categories", node["RowKey"], "merge", dict(node), None, now)
        return len(moving), to_path

    def delete_category(self, audit: Any, run_id: str, source: str, now: datetime) -> int:
        """Remove `source` and everything under it; entries become uncategorized."""
        nodes = taxonomy.load_nodes(self.store)
        src_node = taxonomy.resolve_node(nodes, source)
        if src_node and taxonomy.is_node_id(src_node["id"]):
            return taxonomy.delete_node(self.store, audit, run_id, src_node["id"], now=now)
        moving = self.rows_in_category(source)
        for row in moving:
            audit.write(
                run_id,
                "transactions",
                row["RowKey"],
                "delete_category",
                {"category": "", "category_id": "", "category_source": ""},
                now,
            )
        for node in self.store.rows("categories"):
            if policy.in_category(node["canonical"], source):
                self.store.delete("categories", node["RowKey"])
                audit.record(
                    run_id,
                    "categories",
                    node["RowKey"],
                    "delete_category",
                    dict(node),
                    None,
                    now,
                )
        return len(moving)

    def category_stats(self, live_rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        """Every category node with own and subtree counts and my-share spending totals."""
        from falousi.categories.analytics_slices import row_ids_by_node

        nodes = taxonomy.load_nodes(self.store)
        source_rows = (
            self.store.rows("transactions", "deleted eq false") if live_rows is None else live_rows
        )
        cat_rows = [
            row
            for row in source_rows
            if row.get("kind") in CATEGORIZABLE_KINDS
            and (row.get("category") or row.get("category_id") or row.get("receipt"))
        ]
        own_pt, seen_rows, _ = row_ids_by_node(cat_rows, nodes, basis="mine")
        stats: list[dict[str, Any]] = []
        for node in sorted(nodes.values(), key=lambda n: policy.stored_parts(n["canonical"])):
            nid = node["id"]
            nkey = policy.category_key(node["canonical"])
            legacy_key = f"legacy:{nkey}"
            own_rows = seen_rows.get(nid, set()) | seen_rows.get(legacy_key, set())
            under_ids = {
                cid
                for cid in own_pt
                if cid == nid
                or taxonomy.is_descendant(nodes, cid, nid)
                or (
                    cid.startswith("legacy:")
                    and policy.in_category(cid.removeprefix("legacy:"), nkey)
                )
            }
            under_rows = {rk for cid in under_ids for rk in seen_rows.get(cid, ())}
            stats.append(
                {
                    "key": nid,
                    "id": nid,
                    "parent_id": node["parent_id"],
                    "canonical": node["canonical"],
                    "canonical_en": node["canonical_en"],
                    "name": node["name_ar"],
                    "name_en": node["name_en"],
                    "name_ar": node["name_ar"],
                    "parent": node["parent"],
                    "depth": node["depth"],
                    "pinned": node["pinned"],
                    "description": node["description"],
                    "limit_pt": node["limit_pt"],
                    "count": len(own_rows),
                    "total_pt": own_pt.get(nid, 0) + own_pt.get(legacy_key, 0),
                    "count_all": len(under_rows),
                    "total_all_pt": sum(own_pt.get(cid, 0) for cid in under_ids),
                }
            )
        return stats

    def tidy_proposals(self, now: datetime) -> list[dict[str, str]]:
        """Ask model which categories to merge/move; return validated moves on real tree."""
        if not self._tidy_categories or usage.over_cap(self.store, now):
            return []
        nodes = taxonomy.load_nodes(self.store)
        proposals_list: list[dict[str, str]] = []
        seen: set[str] = set()
        for raw in self._tidy_categories(tree=self._category_usage()) or []:
            source = taxonomy.resolve_node(nodes, raw.get("from", ""))
            target = policy.category_path(raw.get("to", ""))
            target_key = policy.category_key(target)
            if not source or not target_key or source["id"] in seen:
                continue
            src_key = policy.category_key(source["canonical"])
            if target_key == src_key or policy.in_category(target, src_key):
                continue
            seen.add(source["id"])
            existing = taxonomy.resolve_node(nodes, target)
            proposals_list.append(
                {
                    "from": source["canonical"],
                    "to": existing["canonical"] if existing else target,
                    "reason": str(raw.get("reason", ""))[:200],
                }
            )
        return proposals_list[:20]

    def category_tree(self) -> list[str]:
        """Every category path, deepest only, as the readers see the tree."""
        return policy.category_leaves(
            sorted(
                row["canonical"] for row in self.store.rows("categories") if row.get("canonical")
            )
        )

    def all_categories(self) -> list[str]:
        """Every stored category path (parents and leaves), sorted."""
        return sorted(
            row["canonical"] for row in self.store.rows("categories") if row.get("canonical")
        )

    def _labels(self, text: str = "") -> dict[str, Any]:
        people = [row["name"] for row in self.store.rows("people")]
        seen = {p.lower() for p in people}
        for friend in self._friends_list():
            handle = str(friend.get("handle") or "").strip()
            if handle:
                mention = f"@{handle}"
                if mention.lower() not in seen:
                    people.append(mention)
                    seen.add(mention.lower())
        return {
            "categories": self.category_tree(),
            "goals": [row["name"] for row in self.store.rows("goals", "status eq 'active'")],
            "accounts": [row["name"] for row in self.read_accounts()],
            "people": people,
            "examples": self.examples(text),
            "known_merchants": _known_merchant_labels(self.catalog_merchants()),
        }

    def _learned_data(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        learned = self._learned
        ttl = cfg("HABITS_SECONDS", HABITS_SECONDS)
        if not learned or time.monotonic() - learned[0] >= ttl:
            learned = self._learned = (
                time.monotonic(),
                self.store.rows("lessons"),
                policy.habits(self.store.newest_transactions(HABIT_ROWS)),
            )
        return learned[1], learned[2]

    def examples(self, text: str, only_matching: bool = False) -> list[str]:
        """Relevant corrections and habits as capped lines for reader prompts."""
        lessons, habits = self._learned_data()
        return policy.relevant_examples(text, lessons, habits, only_matching=only_matching)

    def forget_lesson(self, key: str) -> None:
        if self.store.get("lessons", key):
            self.store.delete("lessons", key)
        self._learned = None

    def learn(self, before: dict[str, Any], fields: dict[str, Any], now: datetime) -> None:
        """Record an owner edit to note/category/kind as a lesson."""
        after = dict(before) | fields
        changed = {
            name
            for name in ("note", "category", "kind")
            if name in fields
            and policy.normalize(str(fields[name])) != policy.normalize(str(before.get(name) or ""))
        }
        note = (after.get("note") or "").strip()
        if not changed or not note or after.get("kind") not in policy.LEARN_KINDS:
            return
        was = (before.get("note") or "").strip() if "note" in changed else ""
        if not (was or after.get("category") or after["kind"] != "free"):
            return
        key = policy.normalize(was or note)[:100]
        if not key:
            return
        known = self.store.get("lessons", key) or {}
        lesson = {
            "note": note[:80],
            "was": was[:80],
            "category": after.get("category") or "",
            "kind": after["kind"],
        }
        self.store.merge(
            "lessons",
            key,
            lesson | {"count": known.get("count", 0) + 1, "updated_utc": now.isoformat()},
        )
        self._learned = None
        lessons = sorted(
            self.store.rows("lessons"),
            key=lambda row: row.get("updated_utc", ""),
            reverse=True,
        )
        max_lessons = cfg("LESSONS_MAX", LESSONS_MAX)
        for row in lessons[max_lessons:]:
            self.store.delete("lessons", row["RowKey"])
