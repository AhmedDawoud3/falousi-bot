"""TDD tests for v2 bilingual first-class taxonomy nodes, operations, and migration."""

from datetime import UTC, datetime

import pytest

from falousi import taxonomy
from falousi.storage.audit import Audit
from falousi.storage.store import transaction_row

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def test_node_id_and_path_computation():
    nid = taxonomy.make_node_id()
    assert nid.startswith("cat_") and len(nid) == 12
    assert taxonomy.is_node_id(nid)
    assert not taxonomy.is_node_id("اكل›قهوه")

    nodes = [
        {
            "RowKey": "cat_food0001",
            "parent_id": "",
            "name_en": "Food",
            "name_ar": "أكل",
            "pinned": False,
            "limit_pt": 0,
        },
        {
            "RowKey": "cat_coff0001",
            "parent_id": "cat_food0001",
            "name_en": "Coffee",
            "name_ar": "قهوة",
            "pinned": False,
            "limit_pt": 50000,
        },
        {
            "RowKey": "cat_bean0001",
            "parent_id": "cat_coff0001",
            "name_en": "Beans",
            "name_ar": "بن",
            "pinned": True,
            "limit_pt": 0,
        },
    ]
    computed = taxonomy.compute_paths(nodes)
    assert computed["cat_food0001"]["canonical"] == "أكل"
    assert computed["cat_food0001"]["canonical_en"] == "Food"
    assert computed["cat_food0001"]["depth"] == 0
    assert computed["cat_coff0001"]["canonical"] == "أكل › قهوة"
    assert computed["cat_coff0001"]["canonical_en"] == "Food › Coffee"
    assert computed["cat_coff0001"]["parent"] == "أكل"
    assert computed["cat_coff0001"]["depth"] == 1
    assert computed["cat_bean0001"]["canonical"] == "أكل › قهوة › بن"
    assert computed["cat_bean0001"]["canonical_en"] == "Food › Coffee › Beans"
    assert computed["cat_bean0001"]["ancestors"] == ["cat_food0001", "cat_coff0001", "cat_bean0001"]
    assert taxonomy.is_descendant(computed, "cat_bean0001", "cat_food0001")
    assert not taxonomy.is_descendant(computed, "cat_food0001", "cat_bean0001")


def test_duplicate_sibling_and_pinned_conflict_detection():
    nodes = taxonomy.compute_paths(
        [
            {
                "RowKey": "cat_food",
                "parent_id": "",
                "name_en": "Food",
                "name_ar": "أكل",
                "pinned": False,
            },
            {
                "RowKey": "cat_cof",
                "parent_id": "",
                "name_en": "Coffee",
                "name_ar": "قهوة",
                "pinned": True,
            },
            {
                "RowKey": "cat_tea",
                "parent_id": "cat_food",
                "name_en": "Tea",
                "name_ar": "شاي",
                "pinned": False,
            },
        ]
    )
    assert taxonomy.find_duplicate_sibling(nodes, "cat_food", "Tea", "شاي")["id"] == "cat_tea"
    assert taxonomy.find_duplicate_sibling(nodes, "cat_food", "tea", "شاى")["id"] == "cat_tea"
    assert (
        taxonomy.find_duplicate_sibling(nodes, "cat_food", "Tea", "شاي", exclude_id="cat_tea")
        is None
    )
    assert taxonomy.find_pinned_conflict(nodes, "cat_food", "Coffee", "قهوة")["id"] == "cat_cof"
    assert taxonomy.find_pinned_conflict(nodes, "", "Coffee", "قهوة") is None


def test_create_promote_split_merge_and_undo_syncs_transactions(store):
    audit = Audit(store)
    r1 = "run_create_1"
    food = taxonomy.create_node(store, audit, r1, "", "Food", "أكل", NOW)
    coffee = taxonomy.create_node(store, audit, r1, food["id"], "Coffee", "قهوة", NOW)
    tx1 = transaction_row(
        NOW,
        "tx1",
        date="2026-11-28",
        amount_pt=5000,
        my_share_pt=5000,
        kind="free",
        category=coffee["canonical"],
        category_id=coffee["id"],
        category_source="ai",
        note="latte",
        account="cash",
    )
    tx2 = transaction_row(
        NOW,
        "tx2",
        date="2026-11-28",
        amount_pt=6000,
        my_share_pt=6000,
        kind="free",
        category=coffee["canonical"],
        category_id=coffee["id"],
        category_source="ai",
        note="espresso",
        account="cash",
    )
    tx3 = transaction_row(
        NOW,
        "tx3",
        date="2026-11-28",
        amount_pt=30000,
        my_share_pt=30000,
        kind="free",
        category="",
        category_id="",
        category_source="",
        note="brazilian beans",
        account="cash",
    )
    store.add_transactions([tx1, tx2, tx3])

    # Split leaf Coffee into Drinks and Beans, reassigning tx1 & tx2 to Drinks and tx3 to Beans
    r2 = "run_split_1"
    created = taxonomy.split_leaf_node(
        store,
        audit,
        r2,
        coffee["id"],
        children=[
            {"key": "drinks", "name_en": "Drinks", "name_ar": "مشروبات"},
            {"key": "beans", "name_en": "Beans", "name_ar": "بن"},
        ],
        reassignments=[
            {"row_key": tx1["RowKey"], "target_child": "drinks", "reason": "cup"},
            {"row_key": tx2["RowKey"], "target_child": "drinks", "reason": "cup"},
            {"row_key": tx3["RowKey"], "target_child": "beans", "reason": "beans"},
        ],
        now=NOW,
    )
    drinks_id = created["drinks"]["id"]
    beans_id = created["beans"]["id"]
    assert store.get("transactions", tx1["RowKey"])["category"] == "أكل › قهوة › مشروبات"
    assert store.get("transactions", tx1["RowKey"])["category_id"] == drinks_id
    assert store.get("transactions", tx3["RowKey"])["category"] == "أكل › قهوة › بن"
    assert store.get("transactions", tx3["RowKey"])["category_id"] == beans_id

    # Now promote Coffee to top-level (pinned=True) -> all descendants and transactions sync paths!
    r3 = "run_promote_1"
    taxonomy.move_node(store, audit, r3, coffee["id"], "", pinned=True, now=NOW)
    assert store.get("categories", coffee["id"])["pinned"] is True
    assert store.get("categories", coffee["id"])["canonical"] == "قهوة"
    assert store.get("categories", coffee["id"])["canonical_en"] == "Coffee"
    assert store.get("transactions", tx1["RowKey"])["category"] == "قهوة › مشروبات"
    assert store.get("transactions", tx3["RowKey"])["category"] == "قهوة › بن"

    # Undo promote restores Food › Coffee › ...
    audit.undo(r3)
    assert store.get("categories", coffee["id"])["parent_id"] == food["id"]
    assert store.get("transactions", tx1["RowKey"])["category"] == "أكل › قهوة › مشروبات"

    # Undo split restores tx1/tx2 to Food › Coffee and removes Drinks/Beans nodes
    audit.undo(r2)
    assert store.get("transactions", tx1["RowKey"])["category_id"] == coffee["id"]
    assert store.get("transactions", tx1["RowKey"])["category"] == "أكل › قهوة"
    assert store.get("transactions", tx3["RowKey"])["category_id"] == ""
    assert store.get("categories", drinks_id) is None


def test_migrate_legacy_categories_is_idempotent(store):
    store.merge(
        "categories", "اكل", {"canonical": "أكل", "parent": "", "name": "أكل", "limit_pt": 100000}
    )
    store.merge(
        "categories",
        "اكل›قهوه",
        {"canonical": "أكل › قهوة", "parent": "أكل", "name": "قهوة", "limit_pt": 40000},
    )
    tx = transaction_row(
        NOW,
        "leg1",
        date="2026-11-28",
        amount_pt=5000,
        my_share_pt=5000,
        kind="free",
        category="أكل › قهوة",
        category_source="owner",
        note="latte",
        account="cash",
    )
    store.add_transactions([tx])

    res1 = taxonomy.migrate_categories_v2(store)
    assert res1["migrated_nodes"] == 2
    assert res1["linked_transactions"] == 1

    nodes = taxonomy.load_nodes(store)
    assert len(nodes) == 2
    assert all(taxonomy.is_node_id(k) for k in nodes)
    coffee_node = next(n for n in nodes.values() if n["canonical"] == "أكل › قهوة")
    assert coffee_node["limit_pt"] == 40000
    assert coffee_node["parent_id"] != ""
    assert store.get("transactions", tx["RowKey"])["category_id"] == coffee_node["id"]

    # Second call is a complete no-op
    res2 = taxonomy.migrate_categories_v2(store)
    assert res2 == {"migrated_nodes": 0, "linked_transactions": 0}


def test_move_node_rejects_self_or_descendant_cycle(store):
    audit = Audit(store)
    r = "run_cyc"
    a = taxonomy.create_node(store, audit, r, "", "Food", "أكل", NOW)
    b = taxonomy.create_node(store, audit, r, a["id"], "Coffee", "قهوة", NOW)
    with pytest.raises(ValueError):
        taxonomy.move_node(store, audit, r, a["id"], b["id"], now=NOW)
