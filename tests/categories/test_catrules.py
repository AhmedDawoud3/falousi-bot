"""TDD tests for deterministic category rules (exact vs subtree) and rule suggestions."""

from datetime import UTC, datetime

from falousi import catrules, taxonomy
from falousi.storage.store import transaction_row

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def _seed_tree(store):
    from falousi.storage.audit import Audit

    audit = Audit(store)
    coffee = taxonomy.create_node(store, audit, "r0", "", "Coffee", "قهوة", NOW)
    beans = taxonomy.create_node(store, audit, "r0", coffee["id"], "Beans", "بن", NOW)
    transport = taxonomy.create_node(store, audit, "r0", "", "Transport", "مواصلات", NOW)
    return coffee, beans, transport, taxonomy.load_nodes(store)


def test_exact_vs_subtree_rule_evaluation(store):
    coffee, beans, transport, nodes = _seed_tree(store)
    rules = [
        {
            "RowKey": "cr_1",
            "name": "X Beans under Coffee",
            "match_type": "keyword",
            "pattern": "x beans",
            "scope": "subtree",
            "target_category_id": coffee["id"],
            "priority": 10,
            "enabled": True,
        },
        {
            "RowKey": "cr_2",
            "name": "X Beans exact override",
            "match_type": "keyword",
            "pattern": "x beans dark",
            "scope": "exact",
            "target_category_id": beans["id"],
            "priority": 5,
            "enabled": True,
        },
        {
            "RowKey": "cr_3",
            "name": "Uber fixed",
            "match_type": "merchant",
            "pattern": "Uber",
            "scope": "exact",
            "target_category_id": transport["id"],
            "priority": 20,
            "enabled": True,
        },
    ]

    # Higher-priority exact rule wins for "X beans dark"
    m1 = catrules.evaluate_rules(
        {"note": "Bought X Beans Dark", "kind": "free"}, rules, nodes_by_id=nodes
    )
    assert m1 is not None
    assert m1.scope == "exact"
    assert m1.target_category_id == beans["id"]
    assert m1.rule_id == "cr_2"

    # Subtree rule matches "X beans" and constrains AI under Coffee
    m2 = catrules.evaluate_rules(
        {"note": "X beans arabica", "kind": "free"}, rules, nodes_by_id=nodes
    )
    assert m2 is not None
    assert m2.scope == "subtree"
    assert m2.target_category_id == coffee["id"]
    assert m2.rule_id == "cr_1"

    # Merchant matcher normalizes POS prefixes / aliases
    m3 = catrules.evaluate_rules(
        {"note": "Ride", "merchant": "PAYMOB*UBER", "kind": "free"}, rules, nodes_by_id=nodes
    )
    assert m3 is not None
    assert m3.target_category_id == transport["id"]


def test_merchant_amount_regex_and_amount_bounds(store):
    coffee, beans, _, nodes = _seed_tree(store)
    rules = [
        {
            "RowKey": "cr_ma",
            "name": "Starbucks beans 400",
            "match_type": "merchant_amount",
            "pattern": "Starbucks",
            "scope": "exact",
            "target_category_id": beans["id"],
            "min_amount_pt": 39800,
            "max_amount_pt": 40200,
            "priority": 10,
            "enabled": True,
        },
        {
            "RowKey": "cr_rx",
            "name": "Coffee regex",
            "match_type": "regex",
            "pattern": r"\b(latte|espresso)\b",
            "scope": "subtree",
            "target_category_id": coffee["id"],
            "priority": 50,
            "enabled": True,
        },
    ]
    hit = catrules.evaluate_rules(
        {"note": "order", "merchant": "Starbucks", "amount_pt": 40000, "kind": "free"},
        rules,
        nodes_by_id=nodes,
    )
    assert hit and hit.target_category_id == beans["id"]

    miss = catrules.evaluate_rules(
        {"note": "order", "merchant": "Starbucks", "amount_pt": 9000, "kind": "free"},
        rules,
        nodes_by_id=nodes,
    )
    assert miss is None

    rx_hit = catrules.evaluate_rules(
        {"note": "Morning Latte", "amount_pt": 9000, "kind": "free"}, rules, nodes_by_id=nodes
    )
    assert rx_hit and rx_hit.rule_id == "cr_rx" and rx_hit.scope == "subtree"


def test_detect_rule_suggestion_after_threshold(store):
    coffee, _, _, nodes = _seed_tree(store)
    rows = [
        transaction_row(
            NOW,
            f"c{i}",
            date="2026-11-28",
            amount_pt=8000,
            my_share_pt=8000,
            kind="free",
            merchant="Cilantro",
            merchant_key="cilantro",
            category="قهوة",
            category_id=coffee["id"],
            category_source="ai",
            note="latte",
            account="cash",
        )
        for i in range(3)
    ]
    sugg = catrules.detect_rule_suggestion(
        rows[-1], coffee["id"], rows, rules=[], open_proposals=[], min_hits=3, nodes_by_id=nodes
    )
    assert sugg is not None
    assert sugg["match_type"] == "merchant"
    assert sugg["pattern"] == "Cilantro"
    assert sugg["target_category_id"] == coffee["id"]

    # If a rule already exists for Cilantro, no duplicate suggestion is emitted
    existing_rule = [
        {"RowKey": "cr_1", "match_type": "merchant", "pattern": "Cilantro", "enabled": True}
    ]
    assert (
        catrules.detect_rule_suggestion(
            rows[-1],
            coffee["id"],
            rows,
            rules=existing_rule,
            open_proposals=[],
            min_hits=3,
            nodes_by_id=nodes,
        )
        is None
    )
