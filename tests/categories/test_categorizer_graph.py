"""TDD tests for the LangGraph categorizer, guardrails, dynamic splits, NL commands, and trace graph spans."""

import json
from datetime import UTC, datetime

from test_trace import saved

from falousi import categorizer, taxonomy, trace
from falousi.core import Core, Settings
from falousi.storage.audit import Audit
from falousi.storage.store import transaction_row

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def _core(store, **injected):
    return Core(store, lambda *_a, **_k: None, Settings(), **injected)


def test_exact_rule_short_circuits_graph_with_zero_llm_calls(store, traces):
    llm_calls = []
    core = _core(store, categorize=lambda **kw: llm_calls.append(kw))
    audit = Audit(store)
    coffee = taxonomy.create_node(store, audit, "r0", "", "Coffee", "قهوة", NOW)
    store.merge(
        "catrules",
        "cr_exact",
        {
            "name": "Coffee note",
            "match_type": "keyword",
            "pattern": "قهوة",
            "scope": "exact",
            "target_category_id": coffee["id"],
            "priority": 10,
            "enabled": True,
        },
    )
    tx = transaction_row(
        NOW,
        "tx1",
        date="2026-11-28",
        amount_pt=5000,
        my_share_pt=5000,
        kind="free",
        note="قهوة الصبح",
        account="cash",
    )
    store.add_transactions([tx])

    with trace.request(traces, "job", "enrich", input=tx["RowKey"]) as traced:
        res = categorizer.run_categorize_graph(core, tx, now=NOW)
        traced.root.output = res

    assert llm_calls == []
    assert res["category_id"] == coffee["id"]
    assert res["source"] == "rule"
    assert res["confidence"] == 1.0
    saved_tx = store.get("transactions", tx["RowKey"])
    assert saved_tx["category_id"] == coffee["id"]
    assert saved_tx["category_source"] == "rule"

    rows, blobs = saved(traces)
    assert len(rows) == 1
    doc = json.loads(blobs[f"{rows[0]['RowKey']}/trace.json"])
    graph_span = next(s for s in doc["root"]["children"] if s["kind"] == "graph")
    assert len(graph_span["fields"]["graph"]["nodes"]) >= 5
    assert "match_rules" in graph_span["fields"]["graph"]["execution"]
    assert "commit" in graph_span["fields"]["graph"]["execution"]
    assert "decide_action" not in graph_span["fields"]["graph"]["execution"]


def test_subtree_rule_and_verifier_retry_loop(store, traces):
    audit = Audit(store)
    coffee = taxonomy.create_node(store, audit, "r0", "", "Coffee", "قهوة", NOW)
    other = taxonomy.create_node(store, audit, "r0", "", "Groceries", "بقالة", NOW)
    store.merge(
        "catrules",
        "cr_sub",
        {
            "name": "X beans under Coffee",
            "match_type": "keyword",
            "pattern": "x beans",
            "scope": "subtree",
            "target_category_id": coffee["id"],
            "priority": 10,
            "enabled": True,
        },
    )
    tx = transaction_row(
        NOW,
        "txsub",
        date="2026-11-28",
        amount_pt=35000,
        my_share_pt=35000,
        kind="free",
        note="X beans roast",
        account="cash",
    )
    store.add_transactions([tx])

    attempts = []

    def fake_decide(payload):
        attempts.append(payload)
        if len(attempts) == 1:
            # First attempt violates subtree rule by picking Groceries!
            return {
                "action": "assign_existing",
                "target_category_id": other["id"],
                "confidence": 0.9,
                "reason": "wrong branch",
            }
        # Second attempt (after verifier violation feedback) respects Coffee subtree and creates Coffee > Beans
        return {
            "action": "create_category",
            "new_category": {
                "parent_id": coffee["id"],
                "name_en": "Beans",
                "name_ar": "بن",
                "description": "Coffee beans",
            },
            "confidence": 0.92,
            "reason": "Coffee beans under Coffee",
        }

    core = _core(store, categorize=fake_decide)
    with trace.request(traces, "job", "enrich", input=tx["RowKey"]):
        res = categorizer.run_categorize_graph(core, tx, now=NOW)

    assert len(attempts) == 2
    assert attempts[1]["violations"]
    assert res["category"] == "قهوة › بن"
    assert res["source"] == "ai"
    assert store.get("transactions", tx["RowKey"])["category_id"] == res["category_id"]


def test_dynamic_leaf_split_and_undo(store):
    audit = Audit(store)
    food = taxonomy.create_node(store, audit, "r0", "", "Food", "أكل", NOW)
    coffee = taxonomy.create_node(store, audit, "r0", food["id"], "Coffee", "قهوة", NOW)
    tx1 = transaction_row(
        NOW,
        "c1",
        date="2026-11-26",
        amount_pt=5000,
        my_share_pt=5000,
        kind="free",
        category=coffee["canonical"],
        category_id=coffee["id"],
        category_source="ai",
        note="latte cup",
        account="cash",
    )
    tx2 = transaction_row(
        NOW,
        "c2",
        date="2026-11-28",
        amount_pt=32000,
        my_share_pt=32000,
        kind="free",
        note="coffee beans 250g",
        account="cash",
    )
    store.add_transactions([tx1, tx2])

    def fake_decide(_payload):
        return {
            "action": "split_leaf",
            "split_plan": {
                "parent_id": coffee["id"],
                "children": [
                    {"key": "drinks", "name_en": "Drinks", "name_ar": "مشروبات"},
                    {"key": "beans", "name_en": "Beans", "name_ar": "بن"},
                ],
                "reassignments": [
                    {"row_key": tx1["RowKey"], "target_child": "drinks", "reason": "coffee cup"},
                ],
                "new_entry_target_child": "beans",
            },
            "confidence": 0.91,
            "reason": "Split Coffee into Drinks and Beans",
        }

    core = _core(store, categorize=fake_decide)
    res = categorizer.run_categorize_graph(core, tx2, now=NOW)
    assert res["action"] == "split_leaf"
    assert res["category"] == "أكل › قهوة › بن"
    assert store.get("transactions", tx1["RowKey"])["category"] == "أكل › قهوة › مشروبات"
    assert store.get("transactions", tx2["RowKey"])["category"] == "أكل › قهوة › بن"


def test_pinned_node_conflict_and_large_split_guardrail(store):
    audit = Audit(store)
    food = taxonomy.create_node(store, audit, "r0", "", "Food", "أكل", NOW)
    pinned_coffee = taxonomy.create_node(store, audit, "r0", "", "Coffee", "قهوة", NOW, pinned=True)
    tx = transaction_row(
        NOW,
        "p1",
        date="2026-11-28",
        amount_pt=5000,
        my_share_pt=5000,
        kind="free",
        note="iced latte",
        account="cash",
    )
    store.add_transactions([tx])

    attempts = []

    def decide_conflict(_payload):
        attempts.append(1)
        if len(attempts) == 1:
            return {
                "action": "create_category",
                "new_category": {"parent_id": food["id"], "name_en": "Coffee", "name_ar": "قهوة"},
                "confidence": 0.9,
                "reason": "try under food",
            }
        return {
            "action": "assign_existing",
            "target_category_id": pinned_coffee["id"],
            "confidence": 0.9,
            "reason": "use pinned Coffee",
        }

    core = _core(store, categorize=decide_conflict)
    res = categorizer.run_categorize_graph(core, tx, now=NOW)
    assert len(attempts) == 2
    assert res["category_id"] == pinned_coffee["id"]

    # Large split exceeding max_auto_split creates a cat_split proposal instead of mutating!
    store.merge("state", "config", {"cat_max_auto_split": 2})
    txs = [
        transaction_row(
            NOW,
            f"big{i}",
            date="2026-11-28",
            amount_pt=4000,
            my_share_pt=4000,
            kind="free",
            category=pinned_coffee["canonical"],
            category_id=pinned_coffee["id"],
            category_source="ai",
            note=f"cup {i}",
            account="cash",
        )
        for i in range(3)
    ]
    store.add_transactions(txs)
    new_tx = transaction_row(
        NOW,
        "big_new",
        date="2026-11-28",
        amount_pt=25000,
        my_share_pt=25000,
        kind="free",
        note="beans pack",
        account="cash",
    )
    store.add_transactions([new_tx])

    def decide_big_split(_payload):
        return {
            "action": "split_leaf",
            "split_plan": {
                "parent_id": pinned_coffee["id"],
                "children": [
                    {"key": "drinks", "name_en": "Drinks", "name_ar": "مشروبات"},
                    {"key": "beans", "name_en": "Beans", "name_ar": "بن"},
                ],
                "reassignments": [
                    {"row_key": r["RowKey"], "target_child": "drinks", "reason": "drink"}
                    for r in txs
                ],
                "new_entry_target_child": "beans",
            },
            "confidence": 0.9,
            "reason": "large split",
        }

    core2 = _core(store, categorize=decide_big_split)
    res2 = categorizer.run_categorize_graph(core2, new_tx, now=NOW)
    assert res2["needs_review"] is True
    assert res2["proposal_id"]
    assert any(p["type"] == "cat_split" and p["status"] == "open" for p in store.rows("proposals"))


def test_low_confidence_routes_to_review_and_rule_suggestion_after_threshold(store):
    audit = Audit(store)
    coffee = taxonomy.create_node(store, audit, "r0", "", "Coffee", "قهوة", NOW)
    ambig = transaction_row(
        NOW,
        "amb1",
        date="2026-11-28",
        amount_pt=9000,
        my_share_pt=9000,
        kind="free",
        note="misc payment",
        account="cash",
    )
    store.add_transactions([ambig])
    core = _core(
        store,
        categorize=lambda _p: {
            "action": "assign_existing",
            "target_category_id": coffee["id"],
            "confidence": 0.45,
            "reason": "unclear",
            "candidate_category_ids": [coffee["id"]],
        },
    )
    res = categorizer.run_categorize_graph(core, ambig, now=NOW)
    assert res["needs_review"] is True
    assert store.get("transactions", ambig["RowKey"])["category_needs_review"] is True

    # 3 consistent assignments for merchant "Starbucks" emit a cat_rule_suggest proposal
    for i in range(2):
        store.add_transactions(
            [
                transaction_row(
                    NOW,
                    f"sb{i}",
                    date="2026-11-28",
                    amount_pt=7000,
                    my_share_pt=7000,
                    kind="free",
                    merchant="Starbucks",
                    merchant_key="starbucks",
                    category="قهوة",
                    category_id=coffee["id"],
                    category_source="ai",
                    note="coffee",
                    account="cash",
                )
            ]
        )
    sb3 = transaction_row(
        NOW,
        "sb3",
        date="2026-11-28",
        amount_pt=7500,
        my_share_pt=7500,
        kind="free",
        merchant="Starbucks",
        merchant_key="starbucks",
        note="latte",
        account="cash",
    )
    store.add_transactions([sb3])
    core2 = _core(
        store,
        categorize=lambda _p: {
            "action": "assign_existing",
            "target_category_id": coffee["id"],
            "confidence": 0.95,
            "reason": "Starbucks coffee",
        },
    )
    res3 = categorizer.run_categorize_graph(core2, sb3, now=NOW)
    assert res3["rule_suggestion_id"]
    assert any(p["type"] == "cat_rule_suggest" for p in store.rows("proposals"))


def test_nl_category_command_preview_and_apply(store):
    audit = Audit(store)
    food = taxonomy.create_node(store, audit, "r0", "", "Food", "أكل", NOW)
    coffee = taxonomy.create_node(store, audit, "r0", food["id"], "Coffee", "قهوة", NOW)
    beans = taxonomy.create_node(store, audit, "r0", coffee["id"], "Beans", "بن", NOW)
    tx = transaction_row(
        NOW,
        "nl1",
        date="2026-11-28",
        amount_pt=20000,
        my_share_pt=20000,
        kind="free",
        category=beans["canonical"],
        category_id=beans["id"],
        category_source="ai",
        note="beans",
        account="cash",
    )
    store.add_transactions([tx])

    core = _core(
        store,
        tidy_categories=lambda **_kw: {
            "summary": "Promote Coffee to top-level",
            "operations": [{"op": "promote", "target_id": coffee["id"], "pin": True}],
        },
    )
    preview = categorizer.preview_category_command(
        core, "I want Coffee to be its own category", now=NOW
    )
    assert preview["affected_entries"] == 1
    assert any(item["after"] == "قهوة › بن" for item in preview["before_after"])
    applied = categorizer.apply_category_command(core, preview["operations"], now=NOW)
    assert applied["undo"]["run_id"]
    assert store.get("categories", coffee["id"])["pinned"] is True
    assert store.get("transactions", tx["RowKey"])["category"] == "قهوة › بن"


def test_command_ops_receipt_sync_and_llm_wrappers(store):
    import json
    from types import SimpleNamespace

    audit = Audit(store)
    food = taxonomy.create_node(store, audit, "r0", "", "Food", "أكل", NOW)
    drinks = taxonomy.create_node(store, audit, "r0", "", "Drinks", "مشروبات", NOW)
    coffee = taxonomy.create_node(store, audit, "r0", food["id"], "Coffee", "قهوة", NOW)
    tea = taxonomy.create_node(store, audit, "r0", food["id"], "Tea", "شاي", NOW)
    rec = json.dumps(
        {
            "v": 2,
            "lines": [
                {
                    "id": "l1",
                    "name": "latte",
                    "pt": 5000,
                    "category_id": coffee["id"],
                    "category": coffee["canonical"],
                }
            ],
        }
    )
    tx = transaction_row(
        NOW,
        "rc1",
        date="2026-11-28",
        amount_pt=5000,
        my_share_pt=5000,
        kind="free",
        category=coffee["canonical"],
        category_id=coffee["id"],
        category_source="ai",
        note="latte",
        receipt=rec,
        account="cash",
    )
    store.add_transactions([tx])

    core = _core(store)
    ops = [
        {"op": "reparent", "target_id": coffee["id"], "new_parent_id": drinks["id"]},
        {"op": "rename", "target_id": coffee["id"], "name_en": "Espresso", "name_ar": "إسبريسو"},
        {"op": "pin", "target_id": coffee["id"], "pin": True},
        {"op": "merge", "target_id": tea["id"], "into_id": coffee["id"]},
        {"op": "delete", "target_id": drinks["id"]},
    ]
    sim = categorizer._simulate_command_preview(
        [categorizer.CategoryCommandOp.model_validate(o) for o in ops]
        + [categorizer.CategoryCommandOp(op="pin", target_id="missing")],
        taxonomy.load_nodes(store),
        store.rows("transactions"),
    )
    assert sim["warnings"] and sim["before_after"]
    res = categorizer.apply_category_command(core, ops, now=NOW)
    assert res["applied"] == 5

    # Mocked LLM structured wrappers
    usage_hits = []
    parsed_dec = categorizer.CategorizeDecision(
        action="uncertain", confidence=0.3, reason="unclear"
    )
    parsed_cmd = categorizer.CategoryCommandPlan(summary="noop", operations=[])

    class _FakeCompletions:
        def __init__(self, obj):
            self.obj = obj

        def parse(self, **_kw):
            return SimpleNamespace(
                usage={"total_tokens": 5},
                choices=[SimpleNamespace(message=SimpleNamespace(parsed=self.obj))],
            )

    c1 = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions(parsed_dec)))
    c2 = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions(parsed_cmd)))
    assert (
        categorizer.llm_decide_category(c1, "dep", {"entry": {}}, on_usage=usage_hits.append)[
            "action"
        ]
        == "uncertain"
    )
    assert (
        categorizer.llm_plan_category_command(
            c2, "dep", {"instruction": "x"}, on_usage=usage_hits.append
        )["summary"]
        == "noop"
    )
    assert len(usage_hits) == 2

    class _Boom:
        def parse(self, **_kw):
            raise RuntimeError("boom")

    assert (
        categorizer.llm_decide_category(
            SimpleNamespace(chat=SimpleNamespace(completions=_Boom())), "dep", {}
        )
        is None
    )
