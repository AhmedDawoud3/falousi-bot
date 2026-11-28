"""Evaluation harness for Falousi Categorizer v2 (LangGraph pipeline + rules + guardrails).

Usage:
  .venv\\Scripts\\python.exe scripts\\eval_categorizer.py --offline
  .venv\\Scripts\\python.exe scripts\\eval_categorizer.py --live
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from azure.core.exceptions import ResourceNotFoundError

from falousi import categorizer
from falousi.capture.parser import UNKNOWN
from falousi.core import Core, Settings
from falousi.domain import policy
from falousi.storage.store import Store, transaction_row


class _MemTable:
    def __init__(self):
        self._rows = {}

    def get_entity(self, _pk, rk):
        if rk not in self._rows:
            raise ResourceNotFoundError(rk)
        return dict(self._rows[rk])

    def upsert_entity(self, entity, mode="merge"):
        rk = entity["RowKey"]
        self._rows[rk] = (
            dict(entity) if mode == "replace" else ({**self._rows.get(rk, {}), **entity})
        )

    def create_entity(self, entity):
        self._rows[entity["RowKey"]] = dict(entity)

    def update_entity(self, entity, mode="merge", **_kw):
        self.upsert_entity(entity, mode=mode)

    def delete_entity(self, _pk, rk):
        self._rows.pop(rk, None)

    def list_entities(self, **_kw):
        return [dict(v) for v in self._rows.values()]

    def query_entities(self, where, **_kw):
        rows = list(self._rows.values())
        if where == "deleted eq false":
            rows = [r for r in rows if not r.get("deleted")]
        elif where == "status eq 'open'":
            rows = [r for r in rows if r.get("status") == "open"]
        return [dict(r) for r in rows]

    def submit_transaction(self, ops):
        for op, ent in ops:
            if op == "delete":
                self._rows.pop(ent["RowKey"], None)
            else:
                self.upsert_entity(ent)


class _MemService:
    def __init__(self):
        self._tables = {}

    def get_table_client(self, name):
        return self._tables.setdefault(name, _MemTable())

    def create_table_if_not_exists(self, name):
        return self.get_table_client(name)


FIXTURES_PATH = ROOT / "tests" / "fixtures" / "categorize_cases.jsonl"
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)

SEED_CATS = [
    ("cat_food", "", "Food", "أكل", True),
    ("cat_coffee", "cat_food", "Coffee", "قهوة", False),
    ("cat_groceries", "cat_food", "Groceries", "مقاضي", False),
    ("cat_transport", "", "Transport", "مواصلات", True),
    ("cat_bills", "", "Bills", "فواتير", True),
    ("cat_subscriptions", "cat_bills", "Subscriptions", "اشتراكات", False),
    ("cat_health", "", "Health", "صحة", True),
]


def _seed_store():
    store = Store(_MemService())
    by_id = {}
    for cid, pid, en, ar, pinned in SEED_CATS:
        parent = by_id.get(pid)
        canon_ar = f"{parent['canonical']}{policy.CATEGORY_SEP}{ar}" if parent else ar
        canon_en = f"{parent['canonical_en']}{policy.CATEGORY_SEP}{en}" if parent else en
        row = {
            "id": cid,
            "parent_id": pid,
            "name_en": en,
            "name_ar": ar,
            "canonical": canon_ar,
            "canonical_en": canon_en,
            "name": ar,
            "parent": parent["canonical"] if parent else "",
            "pinned": pinned,
            "description": "",
            "limit_pt": 0,
            "created_utc": NOW.isoformat(),
        }
        store.put("categories", cid, row)
        by_id[cid] = row
    return store


def _offline_decide(payload):
    entry = payload["entry"]
    text = f"{entry.get('note', '')} {entry.get('merchant', '')}".lower()
    allowed_root = payload.get("allowed_root_id") or ""
    if "غامض" in text or "لحد في كافيه" in text:
        return {"action": "uncertain", "confidence": 0.35, "reason": "ambiguous note"}
    if allowed_root == "cat_coffee":
        return {
            "action": "create_category",
            "new_category": {
                "parent_id": "cat_coffee",
                "name_en": "Coffee Beans",
                "name_ar": "بن قهوة",
            },
            "confidence": 0.91,
            "reason": "coffee beans under subtree rule",
        }
    if "مطحون" in text or "abou auf" in text:
        return {
            "action": "split_leaf",
            "target_category_id": "cat_coffee",
            "split_plan": {
                "parent_id": "cat_coffee",
                "children": [
                    {"key": "drinks", "name_en": "Coffee Drinks", "name_ar": "مشروبات قهوة"},
                    {"key": "beans", "name_en": "Coffee Beans", "name_ar": "بن قهوة"},
                ],
                "reassignments": [],
                "new_entry_target_child": "beans",
            },
            "confidence": 0.88,
            "reason": "split leaf between beans and drinks",
        }
    for kw, cid in (
        ("starbucks", "cat_coffee"),
        ("costa", "cat_coffee"),
        ("koshary", "cat_food"),
        ("talabat", "cat_food"),
        ("فطار", "cat_food"),
        ("total", "cat_transport"),
        ("uber", "cat_transport"),
        ("ezaby", "cat_health"),
        ("دكتور", "cat_health"),
        ("spinneys", "cat_groceries"),
        ("خضار", "cat_groceries"),
        ("netflix", "cat_subscriptions"),
        ("كهرباء", "cat_bills"),
    ):
        if kw in text:
            return {
                "action": "assign_existing",
                "target_category_id": cid,
                "confidence": 0.92,
                "reason": f"matched {kw}",
            }
    if "جيم" in text:
        return {
            "action": "create_category",
            "new_category": {"parent_id": "cat_health", "name_en": "Fitness", "name_ar": "رياضة"},
            "confidence": 0.86,
            "reason": "fitness",
        }
    return {
        "action": "create_category",
        "new_category": {"parent_id": "", "name_en": "Other Spend", "name_ar": "مصاريف أخرى"},
        "confidence": 0.85,
        "reason": "new leaf",
    }


def run_eval(cases, *, live=False):
    passed = 0
    rule_hits = 0
    review_count = 0
    failures = []
    for case in cases:
        store = _seed_store()
        if case.get("rule"):
            rule = case["rule"]
            store.put(
                "catrules",
                f"rule_{case['id']}",
                {
                    "name": case["id"],
                    "match_type": rule["match_type"],
                    "pattern": rule["pattern"],
                    "scope": rule.get("scope", "exact"),
                    "target_category_id": rule["target_category_id"],
                    "priority": 10,
                    "min_amount_pt": rule.get("min_amount_pt"),
                    "max_amount_pt": rule.get("max_amount_pt"),
                    "kind_filter": rule.get("kind_filter") or "",
                    "enabled": True,
                    "hits": 0,
                },
            )
        row = transaction_row(
            NOW,
            f"ev_{case['id']}",
            date="2026-11-28",
            amount_pt=case["amount_pt"],
            my_share_pt=case["amount_pt"],
            kind=case["kind"],
            note=case["note"],
            merchant=case.get("merchant", ""),
            account="cash",
        )
        store.add_transactions([row])
        decide_fn = _offline_decide
        if live:
            from openai import AzureOpenAI

            client = AzureOpenAI(
                azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
                api_key=os.environ["AZURE_OPENAI_API_KEY"],
                api_version="2024-10-21",
            )
            decide_fn = partial(
                categorizer.llm_decide_category,
                client,
                os.environ.get("PARSE_DEPLOYMENT", "gpt-4.1"),
            )
        core = Core(store, lambda *_a, **_k: UNKNOWN, Settings(), categorize_decision=decide_fn)
        res = categorizer.run_categorize_graph(core, row, now=NOW)
        if res.get("source") == "rule":
            rule_hits += 1
        if res.get("needs_review"):
            review_count += 1
        bad_review = case.get("expected_review") is True and not res.get("needs_review")
        bad_target = (
            case.get("expected_target")
            and not res.get("needs_review")
            and res.get("category_id") != case["expected_target"]
            and case.get("expected_action") != "split_leaf"
        )
        bad_rule = case.get("expected_action") == "exact_rule" and res.get("source") != "rule"
        ok = not (bad_review or bad_target or bad_rule)
        if ok:
            passed += 1
        else:
            failures.append({"id": case["id"], "expected": case, "got": res})
    return {
        "total": len(cases),
        "passed": passed,
        "pass_rate_pct": round((passed / len(cases)) * 100, 1) if cases else 0.0,
        "rule_hits": rule_hits,
        "needs_review": review_count,
        "failures": failures,
    }


def main():
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument(
        "--offline", action="store_true", help="Run deterministic offline harness (default)"
    )
    mode.add_argument("--live", action="store_true", help="Run live against Azure OpenAI env vars")
    args = ap.parse_args()
    cases = [
        json.loads(line)
        for line in FIXTURES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary = run_eval(cases, live=bool(args.live))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if not summary["failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
