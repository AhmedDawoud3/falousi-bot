"""Rule evaluation, AI category suggestions, receipt line enrichment, and batch categorization."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from typing import Any

from falousi import catrules, taxonomy, trace, usage
from falousi.core.shared import (
    CATEGORIZABLE_KINDS,
    HABIT_ROWS,
    _CoreBase,
    _suggest_force_ai,
    _suggest_now,
)
from falousi.domain import policy
from falousi.storage.store import PARTITIONS


class EnrichmentFlowMixin(_CoreBase):
    """Suggest categories, evaluate exact rules, and enrich transactions/receipts."""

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
        note_norm = policy.normalize((row.get("note") or "").strip())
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

    def _suggest_v2(
        self, row: dict[str, Any], effective_now: datetime, effective_force: bool
    ) -> str:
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

    def suggest_category(
        self,
        row: dict[str, Any] | None,
        now: datetime | None = None,
        *,
        force_ai: bool = False,
    ) -> str:
        """Suggest a category path using deterministic rules + LangGraph categorizer."""
        from datetime import UTC

        row_kind = (row or {}).get("kind", "free")
        if not row or row_kind not in CATEGORIZABLE_KINDS:
            return ""
        effective_force = force_ai or _suggest_force_ai.get()
        effective_now = (_suggest_now.get() if now is None else now) or datetime.now(UTC)
        if self._categorize_decision is not None or self._fit_category is None:
            return self._suggest_v2(row, effective_now, effective_force)
        if not effective_force:
            merchant_key = row.get("merchant_key") or ""
            merchant = (
                self.store.get("merchants", merchant_key)
                if merchant_key and "merchants" in PARTITIONS
                else None
            )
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

    def _enrich_receipt_lines(self, row: dict[str, Any], now: datetime) -> str:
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

    def _should_run_memory_graph(self, row: dict[str, Any]) -> bool:
        if row.get("deleted"):
            return False
        if getattr(self, "_suggest_memory", None) is not None:
            return True
        tables = getattr(self.store, "tables", None)
        has_mem = "memories" in PARTITIONS and (tables is None or "memories" in tables)
        if has_mem and self.store.rows("memories"):
            return True
        if not ("merchants" in PARTITIONS and (tables is None or "merchants" in tables)):
            return False
        from falousi.memory.migrate import legacy_merchant_memories

        return bool(legacy_merchant_memories(self.store.rows("merchants")))

    def _enrich_memory(
        self, row: dict[str, Any], row_key: str, now: datetime
    ) -> tuple[dict[str, Any], list[str]]:
        if not self._should_run_memory_graph(row):
            return row, []
        from falousi.memory import run_memory_graph

        res = run_memory_graph(self, row, now=now)
        changed = list((res.get("changes") or {}).keys())
        return (self.store.get("transactions", row_key) or row), changed

    def _enrich_category(self, row: dict[str, Any], row_key: str, now: datetime) -> list[str]:
        if (
            row.get("category_source") in ("owner", "rule")
            or row.get("kind") not in CATEGORIZABLE_KINDS
            or row.get("category")
        ):
            return []
        use_v2 = self._categorize_decision is not None or self._fit_category is None
        if use_v2 and (self._categorize_decision or self._categorize):
            from falousi import categorizer

            res = categorizer.run_categorize_graph(self, row, now=now)
            if res.get("category_id"):
                return ["category", "category_id", "category_source"]
            return ["category_needs_review"] if res.get("needs_review") else []
        suggested = self._call_suggest_category(row, now)
        if not suggested:
            return []
        cat = self.category(suggested)
        self.store.merge(
            "transactions",
            row_key,
            {"category": cat, "category_id": self._category_id_of(cat), "category_source": "ai"},
        )
        return ["category", "category_source"]

    def _enrich_receipt(self, row: dict[str, Any], row_key: str, now: datetime) -> list[str]:
        if self._categorize_lines_v2 is not None or self._fit_category is None:
            from falousi import categorizer

            receipt_json = categorizer.categorize_receipt_lines_v2(
                self, self.store.get("transactions", row_key) or row, now=now
            )
        else:
            receipt_json = self._enrich_receipt_lines(row, now)
        if not receipt_json:
            return []
        self.store.merge("transactions", row_key, {"receipt": receipt_json})
        return ["receipt"]

    def enrich_entry(self, row_key: str, now: datetime) -> dict[str, Any]:
        """Background enrichment: fill missing AI fields once without overwriting owner choices."""
        with trace.system_writes():
            row = self.store.get("transactions", row_key)
            if not row or row.get("deleted"):
                return {"updated": False, "row": row_key}
            row, fields = self._enrich_memory(row, row_key, now)
            fields.extend(self._enrich_category(row, row_key, now))
            fields.extend(self._enrich_receipt(row, row_key, now))
            if fields:
                trace_id = trace.current_id()
                if trace_id:
                    self.store.merge("transactions", row_key, {"enrich_trace": trace_id})
                    fields.append("enrich_trace")
            return {"updated": bool(fields), "row": row_key, "fields": sorted(set(fields))}
