"""Category management, merchant/lesson learning, price memory, and AI enrichment."""

from __future__ import annotations

import json
import time
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from falousi import catrules, taxonomy, usage
from falousi.core.shared import (
    CATEGORIZABLE_KINDS,
    HABIT_ROWS,
    HABITS_SECONDS,
    LESSONS_MAX,
    SPENDING_KINDS,
    _CoreBase,
    _suggest_force_ai,
    _suggest_now,
    cfg,
)
from falousi.domain import messages, policy, prices
from falousi.storage.store import PARTITIONS


class CategoriesFlowMixin(_CoreBase):
    """Handle categorization, merchant memory, price memory, and lesson learning."""

    @staticmethod
    def _receipt_item_names(row: dict[str, Any] | None) -> tuple[str, ...]:
        raw = (row or {}).get("receipt")
        if not raw:
            return ()
        try:
            rec = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            return ()
        if not isinstance(rec, dict):
            return ()
        names = [
            str(ln.get("name") or ln.get("original") or "").strip()
            for ln in (rec.get("lines") or ())
            if isinstance(ln, dict) and str(ln.get("name") or ln.get("original") or "").strip()
        ]
        return tuple(names[:10])

    def _rule_category(self, row: dict[str, Any]) -> str:
        row_kind = (row or {}).get("kind", "free")
        note_raw = (row.get("note") or "").strip()
        note_norm = policy.normalize(note_raw)
        if not note_norm:
            return ""
        lessons, _ = self._learned_data()
        matching_lessons = [
            lesson
            for lesson in lessons
            if lesson.get("category")
            and (
                lesson.get("kind", "free") == row_kind
                or (row_kind == "refund" and lesson.get("kind", "free") == "free")
            )
            and note_norm
            in {
                policy.normalize(x)
                for x in (lesson.get("was") or "", lesson.get("note") or "")
                if x
            }
        ]
        if matching_lessons:
            return max(matching_lessons, key=lambda item: item.get("updated_utc", ""))["category"]
        return ""

    def _category_usage(self) -> list[tuple[str, int]]:
        """[(path, entries)] for every stored category."""
        used = Counter(
            row["category"]
            for row in self.store.newest_transactions(HABIT_ROWS)
            if row.get("category") and not row.get("deleted")
        )
        return [(path, used.get(path, 0)) for path in self.all_categories()]

    def _call_suggest_category(
        self, row: dict[str, Any], now: datetime | None = None, *, force_ai: bool = False
    ) -> str:
        """Pass `now` and `force_ai` via ContextVar so 1-arg doubles stay compatible."""
        now_tok = _suggest_now.set(now)
        force_tok = _suggest_force_ai.set(force_ai)
        try:
            return self.suggest_category(row)
        finally:
            _suggest_force_ai.reset(force_tok)
            _suggest_now.reset(now_tok)

    def _fit_and_clean_category(self, proposed: str, note: str = "", merchant: str = "") -> str:
        """Fit a proposed label to the owner's tree and return its canonical path or ''."""
        chosen = (proposed or "").strip()
        if not chosen or not policy.category_key(chosen):
            return ""
        if self._fit_category:
            chosen = (
                self._fit_category(
                    label=chosen, tree=self._category_usage(), note=note, merchant=merchant
                )
                or ""
            ).strip()
        if not chosen:
            return ""
        by_key = {policy.category_key(c): c for c in self.all_categories()}
        existing = by_key.get(policy.category_key(chosen))
        if existing:
            return existing
        cleaned = policy.category_path(chosen)
        return cleaned if policy.category_key(cleaned) else ""

    def _eval_exact_rule(self, row: dict[str, Any]) -> Any:
        nodes = taxonomy.load_nodes(self.store)
        rules = self.store.rows("catrules") if "catrules" in PARTITIONS else ()
        merchants = self.store.rows("merchants") if "merchants" in PARTITIONS else ()
        lessons = self.store.rows("lessons")
        match = catrules.evaluate_rules(
            row, rules, merchants=merchants, lessons=lessons, nodes_by_id=nodes
        )
        return match if (match and match.scope == "exact") else None

    def _category_id_of(self, label: str) -> str:
        if not label:
            return ""
        node = taxonomy.resolve_node(taxonomy.load_nodes(self.store), label)
        return node["id"] if node else ""

    def suggest_category(
        self,
        row: dict[str, Any] | None,
        now: datetime | None = None,
        *,
        force_ai: bool = False,
    ) -> str:
        """Suggest a category path using deterministic rules + LangGraph categorizer."""
        row_kind = (row or {}).get("kind", "free")
        if not row or row_kind not in CATEGORIZABLE_KINDS:
            return ""
        effective_force = force_ai or _suggest_force_ai.get()
        effective_now = (_suggest_now.get() if now is None else now) or datetime.now(UTC)
        if self._fit_category is None:
            from falousi import categorizer

            if not effective_force:
                rm = self._eval_exact_rule(row)
                if rm:
                    return rm.target_path
            if not (self._categorize_decision or self._categorize):
                return ""
            if not ((row.get("note") or "").strip() or (row.get("merchant") or "").strip()):
                return ""
            res = categorizer.run_categorize_graph(
                self, row, now=effective_now, dry_run=True, force_ai=effective_force
            )
            return res.get("category") or ""
        if not effective_force:
            merchant_key = row.get("merchant_key") or ""
            if merchant_key and "merchants" in PARTITIONS:
                merchant = self.store.get("merchants", merchant_key)
                if merchant:
                    resolved_cat, _, _ = policy.resolve_explicit_merchant_rule(
                        merchant, row.get("amount_pt") or 0
                    )
                    if resolved_cat:
                        return resolved_cat
            ruled = self._rule_category(row)
            if ruled:
                return ruled
        note_raw = (row.get("note") or "").strip()
        merchant_name = (row.get("merchant") or "").strip()
        if not self._categorize or not (note_raw or merchant_name):
            return ""
        from falousi import usage

        if usage.over_cap(self.store, effective_now):
            return ""
        query = f"{note_raw} {merchant_name}".strip()
        examples = [] if effective_force else self.examples(query, only_matching=True)
        chosen = (
            self._categorize(
                note=note_raw,
                examples=examples,
                merchant=merchant_name,
                kind=row_kind,
                amount=round(row["amount_pt"] / 100, 2) if row.get("amount_pt") else None,
                items=self._receipt_item_names(row),
            )
            or ""
        ).strip()
        return self._fit_and_clean_category(chosen, note=note_raw, merchant=merchant_name)

    def categorize_month(self, month: str, now: datetime) -> dict[str, Any]:
        """Auto-categorize uncategorized spending entries for a month (or 'all')."""
        from falousi import categorizer

        rows = (
            self.store.rows("transactions", "deleted eq false")
            if month == "all"
            else self.month_rows(month)
        )
        targets = [
            row
            for row in rows
            if row.get("kind") in CATEGORIZABLE_KINDS
            and not (row.get("category") or "").strip()
            and row.get("category_source") != "owner"
        ]
        res = categorizer.categorize_batch(self, targets, now=now)
        return {"count": res["count"], "undo": res["undo"]}

    def learn_prices(self, receipt: dict[str, Any], day: str, row_key: str = "") -> int:
        """Record real printed/owner line prices in the prices table."""
        if "prices" not in PARTITIONS:
            return 0
        return prices.record(self.store, receipt, day, row_key=row_key)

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
        merchants = self.store.rows("merchants")
        match, ambiguous = policy.match_merchant(raw_name, merchants)
        if match is None and ambiguous:
            exact_key = policy.merchant_key(raw_name)
            match = next((m for m in merchants if m["RowKey"] == exact_key), None)
        cat = "" if category_source == "ai" else (self.category(category) if category else "")
        store_type = (receipt.get("store_type") or "").strip()[:80]
        if match:
            key = match["RowKey"]
            try:
                seen_ids = json.loads(match.get("seen_ids") or "[]")
                if not isinstance(seen_ids, list):
                    seen_ids = []
            except (TypeError, ValueError):
                seen_ids = []
            if row_key and row_key in seen_ids:
                return key
            if row_key:
                seen_ids = [*seen_ids, row_key][-100:]
            aliases = policy.merchant_aliases(match)
            for variant in (raw_name, spoken):
                vk = policy.merchant_key(variant)
                if vk and vk not in aliases:
                    aliases.append(vk)
            try:
                cat_counts = json.loads(match.get("category_counts") or "{}")
                if not isinstance(cat_counts, dict):
                    cat_counts = {}
            except (TypeError, ValueError):
                cat_counts = {}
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
                and match.get("rule_mode") != "fixed"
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
        """Set rule_mode ('always' -> fixed, 'amount' -> variable + amount_rule)."""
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
                if rec.get("merchant"):
                    mk = self.record_merchant(
                        rec,
                        row.get("date") or "",
                        category=row.get("category") or "",
                        row_key=rk,
                        category_source=row.get("category_source") or "",
                    )
                    if mk:
                        merchant_keys.add(mk)
            elif row.get("merchant"):
                mk = self.record_merchant(
                    {"merchant": row["merchant"]},
                    row.get("date") or "",
                    category=row.get("category") or "",
                    row_key=rk,
                    category_source=row.get("category_source") or "",
                )
                if mk:
                    merchant_keys.add(mk)
        return {"rows": len(rows), "prices": price_count, "merchants": len(merchant_keys)}

    def _enrich_receipt_lines(self, row: dict[str, Any], now: datetime) -> str:
        from falousi import usage

        if not row.get("receipt") or not self._categorize_lines or usage.over_cap(self.store, now):
            return ""
        try:
            raw_receipt = json.loads(row["receipt"])
        except ValueError:
            return ""
        if not isinstance(raw_receipt, dict):
            return ""
        v2 = policy.receipt_v2(raw_receipt)
        pending_lines = [
            line
            for line in v2["lines"]
            if not line.get("category") and line.get("category_source") != "owner"
        ]
        if not pending_lines:
            return ""
        merchant = v2.get("merchant") or ""
        query = f"{row.get('note') or ''} {merchant}".strip()
        chosen = (
            self._categorize_lines(
                lines=pending_lines,
                examples=self.examples(query, only_matching=True),
                merchant=merchant,
            )
            or {}
        )
        fitted: dict[str, str] = {}
        changed = False
        for line in v2["lines"]:
            if line.get("category") or line.get("category_source") == "owner":
                continue
            proposed = chosen.get(line["id"], "")
            prop_key = policy.category_key(proposed)
            if not prop_key:
                continue
            if prop_key not in fitted:
                if self._fit_category and usage.over_cap(self.store, now):
                    fitted[prop_key] = ""
                else:
                    line_note = (line.get("name") or line.get("original") or "").strip()
                    resolved = self._fit_and_clean_category(
                        proposed, note=line_note, merchant=merchant
                    )
                    fitted[prop_key] = self.category(resolved) if resolved else ""
            if fitted[prop_key]:
                line["category"] = fitted[prop_key]
                line["category_source"] = "ai"
                changed = True
        return json.dumps(v2, ensure_ascii=False) if changed else ""

    def enrich_entry(self, row_key: str, now: datetime) -> dict[str, Any]:
        """Background enrichment: fill missing AI fields once without overwriting owner choices."""
        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return {"updated": False, "row": row_key}
        fields: list[str] = []
        if (
            row.get("category_source") not in ("owner", "rule")
            and row.get("kind") in CATEGORIZABLE_KINDS
            and not row.get("category")
        ):
            if self._fit_category is None and (self._categorize_decision or self._categorize):
                from falousi import categorizer

                res = categorizer.run_categorize_graph(self, row, now=now)
                if res.get("category_id"):
                    fields.extend(["category", "category_id", "category_source"])
                elif res.get("needs_review"):
                    fields.append("category_needs_review")
            else:
                suggested = self._call_suggest_category(row, now)
                if suggested:
                    cat = self.category(suggested)
                    self.store.merge(
                        "transactions",
                        row_key,
                        {
                            "category": cat,
                            "category_id": self._category_id_of(cat),
                            "category_source": "ai",
                        },
                    )
                    fields.extend(["category", "category_source"])
        if self._fit_category is None:
            from falousi import categorizer

            receipt_json = categorizer.categorize_receipt_lines_v2(
                self, self.store.get("transactions", row_key) or row, now=now
            )
        else:
            receipt_json = self._enrich_receipt_lines(row, now)
        if receipt_json:
            self.store.merge("transactions", row_key, {"receipt": receipt_json})
            fields.append("receipt")
        return {"updated": bool(fields), "row": row_key, "fields": sorted(set(fields))}

    def _person(self, name: str) -> str:
        """People are keyed by normalized name."""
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
        nodes = taxonomy.load_nodes(self.store)
        src_node = taxonomy.resolve_node(nodes, source)
        src_key = (
            policy.category_key(src_node["canonical"]) if src_node else policy.category_key(source)
        )
        return [
            row
            for row in self.store.rows("transactions", "deleted eq false")
            if (
                src_node
                and row.get("category_id")
                and taxonomy.is_descendant(nodes, row["category_id"], src_node["id"])
            )
            or policy.in_category(row.get("category", ""), src_key)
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

    def category_stats(self) -> list[dict[str, Any]]:
        """Every category node with own and subtree counts and my-share spending totals."""
        nodes = taxonomy.load_nodes(self.store)
        direct_id: dict[str, tuple[int, int]] = {}
        direct_label: dict[str, tuple[int, int]] = {}
        for row in self.store.rows("transactions", "deleted eq false"):
            if row.get("kind") in CATEGORIZABLE_KINDS and (
                row.get("category") or row.get("category_id")
            ):
                share = policy.my_share(row)
                cid = row.get("category_id") or ""
                if cid and cid in nodes:
                    c, t = direct_id.get(cid, (0, 0))
                    direct_id[cid] = (c + 1, t + share)
                elif row.get("category"):
                    c, t = direct_label.get(row["category"], (0, 0))
                    direct_label[row["category"]] = (c + 1, t + share)
        stats: list[dict[str, Any]] = []
        for node in sorted(nodes.values(), key=lambda n: policy.stored_parts(n["canonical"])):
            nid = node["id"]
            nkey = policy.category_key(node["canonical"])
            own = [direct_id[nid]] if nid in direct_id else []
            own += [
                pair for label, pair in direct_label.items() if policy.category_key(label) == nkey
            ]
            under = [
                pair for cid, pair in direct_id.items() if taxonomy.is_descendant(nodes, cid, nid)
            ]
            under += [
                pair for label, pair in direct_label.items() if policy.in_category(label, nkey)
            ]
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
                    "count": sum(c for c, _ in own),
                    "total_pt": sum(t for _, t in own),
                    "count_all": sum(c for c, _ in under),
                    "total_all_pt": sum(t for _, t in under),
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
        return {
            "categories": self.category_tree(),
            "goals": [row["name"] for row in self.store.rows("goals", "status eq 'active'")],
            "accounts": [row["name"] for row in self.read_accounts()],
            "people": [row["name"] for row in self.store.rows("people")],
            "examples": self.examples(text),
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
