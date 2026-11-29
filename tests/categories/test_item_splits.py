"""End-to-end tests for per-item receipt splits, mixed merchants, memory, rollups, and tools."""

from __future__ import annotations

import json
from datetime import timedelta
from urllib.parse import quote

from helpers import NOW, Bot, add, item, result

from falousi import auth, webapi
from falousi.agent.tools import QueryTransactions, SplitEntryCategories, SplitSlice, Toolbox
from falousi.categories import analytics_slices, line_classifier, rules, taxonomy
from falousi.core import Core, Settings
from falousi.domain import policy, receipts
from falousi.planner import breakdowns, slices
from falousi.storage.audit import Audit
from falousi.storage.store import time_key

SECRET = "test-session-secret"
BASE = "https://app.example"
STORED_HASH = auth.hash_password("a-long-test-password")


class ApiClient:
    """Minimal authenticated WebApi harness for integration assertions."""

    def __init__(self, store, *, categorize_lines_v2=None):
        self.core = Core(
            store,
            lambda _text, **_kw: add(0),
            Settings(),
            categorize_lines_v2=categorize_lines_v2,
        )
        self.api = webapi.WebApi(
            self.core,
            SECRET,
            BASE,
            lambda _audio, _ctype: "قهوة بخمسين",
            password_hash=STORED_HASH,
        )
        self.cookie = auth.session_cookie(SECRET, NOW).split(";")[0]

    def call(self, method, path, data=None, query=None):
        headers = {"origin": BASE, "cookie": self.cookie}
        body = json.dumps(data or {}).encode() if data is not None else b"{}"
        return self.api.handle(method, path, query or {}, headers, body, NOW)

    def get(self, path, query=None):
        res = self.call("GET", f"/api/{path}", query=query)
        assert res.status == 200, (path, res.body)
        return json.loads(res.body)

    def post(self, path, data=None, method="POST"):
        res = self.call(method, f"/api/{path}", data=data)
        assert res.status == 200, (path, res.body)
        return json.loads(res.body)


def _put_tx(store, row_id, *, amount_pt, my_share_pt=None, category="بقالة", cat_id="", receipt=""):
    store.put(
        "transactions",
        row_id,
        {
            "kind": "free",
            "amount_pt": amount_pt,
            "my_share_pt": my_share_pt,
            "note": "سعودي",
            "merchant": "سعودي",
            "category": category,
            "category_id": cat_id,
            "category_source": "owner" if category else "",
            "receipt": receipt,
            "account": "cash",
            "date": NOW.isoformat(),
            "month": "2026-10",
            "created_utc": NOW.isoformat(),
            "deleted": False,
        },
    )


def _ik(name: str) -> str:
    return policy.table_key(policy.normalize(name))[:80]


def _receipt_json(
    lines,
    *,
    vat_pt=0,
    service_pt=0,
    delivery_pt=0,
    discount_pt=0,
    stated_total_pt=0,
    source="text",
):
    return json.dumps(
        {
            "v": 2,
            "merchant": "سعودي",
            "source": source,
            "lines": lines,
            "vat_pt": vat_pt,
            "service_pt": service_pt,
            "delivery_pt": delivery_pt,
            "discount_pt": discount_pt,
            "stated_total_pt": stated_total_pt,
        },
        ensure_ascii=False,
    )


def test_proportional_extras_remainder_and_shared_bill_slices(store):
    audit = Audit(store)
    food = taxonomy.create_node(store, audit, "r0", "", "Food", "أكل", NOW)
    coffee = taxonomy.create_node(store, audit, "r0", food["id"], "Coffee", "قهوة", NOW)
    drinks = taxonomy.create_node(store, audit, "r0", food["id"], "Drinks", "مشروبات", NOW)
    groceries = taxonomy.create_node(store, audit, "r0", food["id"], "Groceries", "بقالة", NOW)

    # Lines sum to 40000 pt (400 EGP), +4000 pt extras => 44000 pt scaled across lines;
    # remainder of 80000 pt entry goes to fallback (Groceries). Then shared half => my_share_pt=40000.
    rec = _receipt_json(
        [
            {
                "id": "l1",
                "name": "بن",
                "pt": 30000,
                "category": coffee["canonical"],
                "category_id": coffee["id"],
            },
            {
                "id": "l2",
                "name": "بيبسي",
                "pt": 10000,
                "category": drinks["canonical"],
                "category_id": drinks["id"],
            },
        ],
        vat_pt=4000,
        stated_total_pt=80000,
    )
    _put_tx(
        store,
        "tx1",
        amount_pt=80000,
        my_share_pt=40000,
        category=groceries["canonical"],
        cat_id=groceries["id"],
        receipt=rec,
    )
    row = store.get("transactions", "tx1")
    nodes = taxonomy.load_nodes(store)

    node_slices = analytics_slices.row_category_slices(row, nodes, basis="mine")
    by_id = dict(node_slices)
    assert sum(by_id.values()) == 40000
    assert by_id[coffee["id"]] == 16500
    assert by_id[drinks["id"]] == 5500
    assert by_id[groceries["id"]] == 18000

    cats = breakdowns.by_category([row], basis="mine")
    assert len(cats) == 1
    assert cats[0]["category"] == food["canonical"]
    assert cats[0]["total_pt"] == 40000
    assert {c["category"]: c["total_pt"] for c in cats[0]["children"]} == {
        coffee["canonical"]: 16500,
        drinks["canonical"]: 5500,
        groceries["canonical"]: 18000,
    }
    assert slices.row_in_category(row, policy.category_key(coffee["canonical"]))
    assert (
        slices.row_category_pt(row, policy.category_key(coffee["canonical"]), basis="mine") == 16500
    )


def test_mixed_merchant_mode_and_partial_spoken_split(store):
    api = ApiClient(store)
    _put_tx(store, "tx_seed", amount_pt=80000, category="بقالة")
    mkey = policy.merchant_key("سعودي")
    store.merge("merchants", mkey, {"name": "سعودي"})
    patched = api.post(
        f"merchants/{quote(mkey, safe='')}",
        {"rule_mode": "mixed", "category": "بقالة", "default_kind": "free"},
        method="PATCH",
    )
    assert patched["merchant"]["rule_mode"] == "mixed"

    merchant_row = store.get("merchants", mkey)
    cat, kind, note = policy.resolve_merchant_defaults(merchant_row, amount_pt=80000)
    assert (cat, kind, note) == ("بقالة", "free", "")

    lines, total_pt, mismatch = receipts.reconcile_spoken_lines(
        [{"name": "بن", "qty": 1, "unit_pt": 35000, "pt": 35000, "price_source": "owner"}],
        stated_total_pt=80000,
    )
    assert len(lines) == 1
    assert total_pt == 80000
    assert mismatch is False

    _, _, over_mismatch = receipts.reconcile_spoken_lines(
        [{"name": "بن", "qty": 1, "unit_pt": 90000, "pt": 90000, "price_source": "owner"}],
        stated_total_pt=80000,
    )
    assert over_mismatch is True

    bot = Bot(store)
    bot.say(
        "دفعت 800 في سعودي منهم بن بـ 350",
        parsed=result(
            items=[
                item(800, "سعودي", "free")
                | {
                    "merchant": "سعودي",
                    "lines": [{"name": "بن", "qty": 1, "amount": 350}],
                }
            ]
        ),
    )
    saved = bot.saved()
    assert len(saved) == 2  # tx_seed + new spoken entry
    newest = max(saved, key=lambda r: r.get("created_utc", r.get("date", "")))
    parsed_rec = json.loads(newest["receipt"])
    assert parsed_rec["stated_total_pt"] == 80000
    assert parsed_rec["mismatch"] is False


def test_item_memory_per_line_rules_and_bilingual_v2_classifier(store):
    audit = Audit(store)
    food = taxonomy.create_node(store, audit, "r0", "", "Food", "أكل", NOW)
    coffee = taxonomy.create_node(store, audit, "r0", food["id"], "Coffee", "قهوة", NOW)
    bakery = taxonomy.create_node(store, audit, "r0", food["id"], "Bakery", "مخبوزات", NOW)

    # 1. Owner edit teaches item:<ik> across stores
    rec = {
        "v": 2,
        "lines": [
            {
                "id": "l1",
                "name": "بن تركي",
                "item_key": _ik("بن تركي"),
                "pt": 20000,
                "category": coffee["canonical"],
                "category_id": coffee["id"],
                "category_source": "owner",
            },
            {
                "id": "l2",
                "name": "",
                "item_key": "",
                "pt": 10000,
                "category": bakery["canonical"],
                "category_id": bakery["id"],
                "category_source": "owner",
            },
        ],
    }
    learned = line_classifier.learn_receipt_lines(store, rec, "free", NOW)
    assert learned == 1
    assert store.get("lessons", f"item:{_ik('بن تركي')}") is not None

    # 2. Custom regex rule for "كرواسون" works per-line without hijacking whole receipt
    rule_id = "rule_croissant"
    store.put(
        "catrules",
        rule_id,
        {
            "match_type": "regex",
            "pattern": "كرواسون",
            "target_category_id": bakery["id"],
            "kind_filter": "free",
            "priority": 10,
            "enabled": True,
        },
    )
    mixed_rec = _receipt_json(
        [
            {"id": "a", "name": "بن تركي", "item_key": _ik("بن تركي"), "pt": 25000},
            {"id": "b", "name": "كرواسون جبنة", "item_key": "كرواسون جبنة", "pt": 8000},
            {"id": "c", "name": "تورتة شوكولاتة", "item_key": "تورتة شوكولاتة", "pt": 15000},
        ],
        stated_total_pt=60000,
    )
    _put_tx(store, "tx_carrefour", amount_pt=60000, category="بقالة", receipt=mixed_rec)
    row = store.get("transactions", "tx_carrefour")
    all_rules = list(store.rows("catrules", "enabled eq true"))
    assert rules.evaluate_rules(row, all_rules) is None  # itemized receipt not hijacked

    # 3. Remaining unknown line routes to v2 bilingual classifier + creates missing node
    llm_calls = []

    def fake_lines_v2(payload):
        llm_calls.append(payload)
        return {
            "decisions": [
                {
                    "line_id": ln["id"],
                    "action": "create_category",
                    "target_category_id": "",
                    "new_category": {
                        "parent_id": food["id"],
                        "name_en": "Sweets",
                        "name_ar": "حلويات",
                        "description": "Desserts and cakes",
                    },
                    "confidence": 0.9,
                }
                for ln in payload["lines"]
            ]
        }

    core = Core(store, lambda _t, **_k: add(0), Settings(), categorize_lines_v2=fake_lines_v2)
    _, updated_count = line_classifier.classify_receipt_lines(
        core, row, now=NOW, audit=audit, run_id="run_cls"
    )
    assert updated_count == 3
    assert len(llm_calls) == 1
    assert [ln["id"] for ln in llm_calls[0]["lines"]] == ["c"]

    after = json.loads(store.get("transactions", "tx_carrefour")["receipt"])
    line_cats = {ln["id"]: ln["category"] for ln in after["lines"]}
    assert line_cats["a"] == coffee["canonical"]
    assert line_cats["b"] == bakery["canonical"]
    assert line_cats["c"] == f"أكل{policy.CATEGORY_SEP}حلويات"

    # 4. URL-encoded DELETE /api/lessons/item%3A... works
    api = ApiClient(store)
    lesson_key = quote(f"item:{_ik('بن تركي')}", safe="")
    res = api.call("DELETE", f"/api/lessons/{lesson_key}")
    assert res.status == 200
    assert store.get("lessons", f"item:{_ik('بن تركي')}") is None


def test_rollups_limits_filters_tree_mutations_and_agent_split(store):
    audit = Audit(store)
    food = taxonomy.create_node(store, audit, "r0", "", "Food", "أكل", NOW)
    coffee = taxonomy.create_node(
        store, audit, "r0", food["id"], "Coffee", "قهوة", NOW, limit_pt=25000
    )
    espresso = taxonomy.create_node(store, audit, "r0", food["id"], "Espresso", "إسبريسو", NOW)
    groceries = taxonomy.create_node(store, audit, "r0", food["id"], "Groceries", "بقالة", NOW)

    rec = _receipt_json(
        [
            {
                "id": "l1",
                "name": "بن",
                "pt": 30000,
                "category": coffee["canonical"],
                "category_id": coffee["id"],
            },
            {
                "id": "l2",
                "name": "شوت",
                "pt": 10000,
                "category": espresso["canonical"],
                "category_id": espresso["id"],
            },
        ],
        stated_total_pt=80000,
    )
    tx1_id = time_key(int(NOW.timestamp() * 1000), "tx1")
    _put_tx(
        store,
        tx1_id,
        amount_pt=80000,
        category=groceries["canonical"],
        cat_id=groceries["id"],
        receipt=rec,
    )

    api = ApiClient(store)
    core = api.core

    # Limits honor coffee slice (30000 > 25000)
    limit_map, alert_lines = core._limit_alerts(
        core._free(NOW),
        core._config(),
        [coffee["canonical"], espresso["canonical"], groceries["canonical"]],
    )
    assert limit_map.get(coffee["id"]) == "2026-10"
    assert any(coffee["canonical"] in ln for ln in alert_lines)

    # Stats count both fallback and line categories accurately
    stats = {s["id"]: s for s in core.category_stats()}
    assert stats[coffee["id"]]["total_pt"] == 30000
    assert stats[espresso["id"]]["total_pt"] == 10000
    assert stats[groceries["id"]]["total_pt"] == 40000

    # Entries filter & dashboard filter both match coffee slice
    entries_res = api.get("entries", query={"category_id": coffee["id"]})
    assert [r["id"] for r in entries_res["entries"]] == [tx1_id]

    dash = api.get("dashboard", query={"category": coffee["canonical"]})
    assert dash["used_pt"] == 30000

    # Merge espresso into coffee updates receipt line too
    taxonomy.merge_nodes(store, audit, "r_merge", espresso["id"], coffee["id"], now=NOW)
    merged_rec = json.loads(store.get("transactions", tx1_id)["receipt"])
    assert merged_rec["lines"][1]["category_id"] == coffee["id"]
    assert merged_rec["lines"][1]["category"] == coffee["canonical"]

    # Delete coffee node clears receipt lines referencing coffee
    api.post("categories/delete", {"path": coffee["canonical"]})
    cleared_rec = json.loads(store.get("transactions", tx1_id)["receipt"])
    assert all(ln["category_id"] == "" and ln["category"] == "" for ln in cleared_rec["lines"])

    # Categorize endpoint accepts lines and persists classified line categories
    beans = taxonomy.create_node(store, audit, "r1", food["id"], "Beans", "بن", NOW)
    ai_api = ApiClient(
        store,
        categorize_lines_v2=lambda payload: {
            "decisions": [
                {
                    "line_id": ln["id"],
                    "action": "assign_existing",
                    "target_category_id": beans["id"],
                    "confidence": 0.95,
                }
                for ln in payload["lines"]
            ]
        },
    )
    cat_res = ai_api.post(
        f"entries/{tx1_id}/categorize",
        {
            "note": "سعودي",
            "merchant": "سعودي",
            "lines": [{"id": "x1", "name": "حبوب قهوة", "pt": 35000}],
        },
    )
    assert cat_res["lines"][0]["category"] == beans["canonical"]

    # Agent SplitEntryCategories + QueryTransactions + Undo
    tb = Toolbox(ai_api.core, audit, lambda *_: True)
    split_out = tb.call(
        SplitEntryCategories,
        SplitEntryCategories(
            id=tx1_id,
            slices=[SplitSlice(name="بن", amount=350, category=beans["canonical"])],
            remainder_category=groceries["canonical"],
            reason="split supermarket coffee from groceries",
        ),
        "run_agent_split",
        NOW + timedelta(seconds=1),
    )
    assert split_out["ok"] is True
    assert split_out["remainder_pt"] == 45000

    q_out = tb.call(
        QueryTransactions,
        QueryTransactions(
            month=None,
            note_contains=None,
            kind=None,
            category=beans["canonical"],
        ),
        "run_query",
        NOW + timedelta(seconds=2),
    )
    assert q_out["count"] == 1
    assert q_out["matched_category_total"] == "350"

    bad_out = tb.call(
        SplitEntryCategories,
        SplitEntryCategories(
            id=tx1_id,
            slices=[SplitSlice(name="بن", amount=900, category=beans["canonical"])],
            reason="invalid over total",
        ),
        "run_bad",
        NOW + timedelta(seconds=3),
    )
    assert "exceed" in bad_out["error"]

    audit.undo("run_agent_split")
    undone = store.get("transactions", tx1_id)
    assert undone["category"] == groceries["canonical"]

    # Legacy unlinked receipt line category is linked cleanly by migrate_categories_v2
    leg_id = time_key(int(NOW.timestamp() * 1000) + 1, "leg1")
    _put_tx(
        store,
        leg_id,
        amount_pt=20000,
        category=groceries["canonical"],
        cat_id=groceries["id"],
        receipt=_receipt_json(
            [
                {
                    "id": "leg1",
                    "name": "بن",
                    "pt": 10000,
                    "category": beans["canonical"],
                    "category_id": "",
                }
            ]
        ),
    )
    taxonomy.migrate_categories_v2(store, now=NOW)
    migrated_rec = json.loads(store.get("transactions", leg_id)["receipt"])
    assert migrated_rec["lines"][0]["category_id"] == beans["id"]
