"""TDD tests for data-science-grade category analytics and telemetry."""

from datetime import UTC, datetime

from falousi import cat_analytics, taxonomy
from falousi.storage.audit import Audit
from falousi.storage.store import transaction_row

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def _seed_data(store):
    audit = Audit(store)
    food = taxonomy.create_node(store, audit, "r0", "", "Food", "أكل", NOW)
    coffee = taxonomy.create_node(
        store, audit, "r0", food["id"], "Coffee", "قهوة", NOW, pinned=True, limit_pt=30000
    )
    groceries = taxonomy.create_node(store, audit, "r0", food["id"], "Groceries", "بقالة", NOW)
    transport = taxonomy.create_node(store, audit, "r0", "", "Transport", "مواصلات", NOW)
    health = taxonomy.create_node(store, audit, "r0", "", "Health", "صحة", NOW)

    rows = [
        # Trailing months (Sep & Oct 2026)
        transaction_row(
            NOW,
            "s1",
            date="2026-09-05",
            amount_pt=5000,
            my_share_pt=5000,
            kind="free",
            category=coffee["canonical"],
            category_id=coffee["id"],
            category_source="rule",
            merchant="Starbucks",
            merchant_key="starbucks",
            note="latte",
            account="cash",
        ),
        transaction_row(
            NOW,
            "s2",
            date="2026-09-12",
            amount_pt=6000,
            my_share_pt=6000,
            kind="free",
            category=coffee["canonical"],
            category_id=coffee["id"],
            category_source="ai",
            category_ai_original_id=coffee["id"],
            category_confidence=0.9,
            merchant="Starbucks",
            merchant_key="starbucks",
            note="latte",
            account="cash",
        ),
        transaction_row(
            NOW,
            "s3",
            date="2026-09-20",
            amount_pt=40000,
            my_share_pt=40000,
            kind="free",
            category=groceries["canonical"],
            category_id=groceries["id"],
            category_source="owner",
            merchant="Seoudi",
            merchant_key="seoudi",
            note="groceries",
            account="cash",
        ),
        transaction_row(
            NOW,
            "o1",
            date="2026-10-04",
            amount_pt=5500,
            my_share_pt=5500,
            kind="free",
            category=coffee["canonical"],
            category_id=coffee["id"],
            category_source="rule",
            merchant="Starbucks",
            merchant_key="starbucks",
            note="latte",
            account="cash",
        ),
        transaction_row(
            NOW,
            "o2",
            date="2026-10-14",
            amount_pt=5000,
            my_share_pt=5000,
            kind="free",
            category=coffee["canonical"],
            category_id=coffee["id"],
            category_source="ai",
            category_ai_original_id=coffee["id"],
            category_confidence=0.88,
            merchant="Cilantro",
            merchant_key="cilantro",
            note="coffee",
            account="cash",
        ),
        transaction_row(
            NOW,
            "o3",
            date="2026-10-18",
            amount_pt=45000,
            my_share_pt=45000,
            kind="free",
            category=groceries["canonical"],
            category_id=groceries["id"],
            category_source="owner",
            merchant="Seoudi",
            merchant_key="seoudi",
            note="groceries",
            account="cash",
        ),
        transaction_row(
            NOW,
            "o4",
            date="2026-10-22",
            amount_pt=12000,
            my_share_pt=12000,
            kind="free",
            category=transport["canonical"],
            category_id=transport["id"],
            category_source="ai",
            category_ai_original_id=transport["id"],
            category_confidence=0.82,
            merchant="Uber",
            merchant_key="uber",
            note="uber",
            account="cash",
        ),
        # Current month (Nov 2026): coffee spikes, transport stays steady, health has 1 entry overridden by owner, 1 needs review
        transaction_row(
            NOW,
            "n1",
            date="2026-11-02",
            amount_pt=15000,
            my_share_pt=15000,
            kind="free",
            category=coffee["canonical"],
            category_id=coffee["id"],
            category_source="rule",
            merchant="Starbucks",
            merchant_key="starbucks",
            note="beans",
            account="cash",
        ),
        transaction_row(
            NOW,
            "n2",
            date="2026-11-08",
            amount_pt=25000,
            my_share_pt=25000,
            kind="free",
            category=coffee["canonical"],
            category_id=coffee["id"],
            category_source="ai",
            category_ai_original_id=coffee["id"],
            category_confidence=0.91,
            merchant="Starbucks",
            merchant_key="starbucks",
            note="coffee machine",
            account="cash",
        ),
        transaction_row(
            NOW,
            "n3",
            date="2026-11-12",
            amount_pt=42000,
            my_share_pt=42000,
            kind="free",
            category=groceries["canonical"],
            category_id=groceries["id"],
            category_source="owner",
            merchant="Seoudi",
            merchant_key="seoudi",
            note="groceries",
            account="cash",
        ),
        transaction_row(
            NOW,
            "n4",
            date="2026-11-15",
            amount_pt=10000,
            my_share_pt=10000,
            kind="free",
            category=transport["canonical"],
            category_id=transport["id"],
            category_source="owner",
            category_ai_original_id=food["id"],
            category_confidence=0.65,
            merchant="Uber",
            merchant_key="uber",
            note="uber",
            account="cash",
        ),
        transaction_row(
            NOW,
            "n5",
            date="2026-11-20",
            amount_pt=8000,
            my_share_pt=8000,
            kind="free",
            category=health["canonical"],
            category_id=health["id"],
            category_source="ai",
            category_ai_original_id=health["id"],
            category_confidence=0.78,
            merchant="El Ezaby",
            merchant_key="elezaby",
            note="pharmacy",
            account="cash",
        ),
        transaction_row(
            NOW,
            "n6",
            date="2026-11-25",
            amount_pt=3000,
            my_share_pt=3000,
            kind="free",
            category="",
            category_id="",
            category_source="",
            category_needs_review=True,
            category_confidence=0.42,
            note="misc",
            account="cash",
        ),
    ]
    store.add_transactions(rows)
    return (
        taxonomy.load_nodes(store),
        rows,
        {
            "food": food,
            "coffee": coffee,
            "groceries": groceries,
            "transport": transport,
            "health": health,
        },
    )


def test_hierarchy_variance_bridge_and_trends(store):
    nodes, rows, ids = _seed_data(store)
    nov = [r for r in rows if r["date"].startswith("2026-11")]
    oct_rows = [r for r in rows if r["date"].startswith("2026-10")]

    tree = cat_analytics.category_hierarchy(nov, oct_rows, nodes, basis="mine")
    assert tree[0]["id"] == ids["food"]["id"]
    assert tree[0]["total_pt"] == 82000
    assert any(n["id"] == "__uncategorized__" and n["total_pt"] == 3000 for n in tree)

    bridge = cat_analytics.variance_bridge(nov, oct_rows, nodes, basis="mine", max_drivers=3)
    assert bridge["current_total_pt"] == 103000
    assert bridge["baseline_total_pt"] == 67500
    assert bridge["net_delta_pt"] == 35500
    assert (
        sum(d["delta_pt"] for d in bridge["drivers"]) + bridge["other_delta_pt"]
        == bridge["net_delta_pt"]
    )

    trends = cat_analytics.category_trends(
        rows, nodes, ["2026-09", "2026-10", "2026-11"], kinds=("free",), basis="mine", top_k=3
    )
    assert len(trends["points"]) == 3
    assert len(trends["series"]) <= 4
    nov_pt = trends["points"][-1]
    assert sum(nov_pt["values"].values()) == 103000


def test_statistical_profiles_quadrant_heatmaps_and_telemetry(store):
    nodes, rows, ids = _seed_data(store)
    nov = [r for r in rows if r["date"].startswith("2026-11")]
    bounds = {
        "start": datetime(2026, 11, 1, tzinfo=UTC).date(),
        "end": datetime(2026, 11, 28, tzinfo=UTC).date(),
        "full_end": datetime(2026, 11, 30, tzinfo=UTC).date(),
        "anchor_month": "2026-11",
    }

    profiles = cat_analytics.category_profiles(
        nov, rows, nodes, bounds, kinds=("free",), basis="mine", trailing_months=6
    )
    coffee_p = next(p for p in profiles if p["id"] == ids["coffee"]["id"])
    assert coffee_p["total_pt"] == 40000
    assert coffee_p["count"] == 2
    assert coffee_p["median_pt"] == 20000
    assert coffee_p["p90_pt"] >= coffee_p["median_pt"]
    assert coffee_p["anomaly"] == "high"
    assert len(coffee_p["sparkline"]) >= 3

    quad = cat_analytics.frequency_ticket_quadrant(nov, nodes, basis="mine")
    assert quad["points"]
    pareto = cat_analytics.pareto_concentration(profiles)
    assert 0 < pareto["hhi"] <= 10000
    assert pareto["top3_share_pct"] >= 50.0

    wd_hm = cat_analytics.category_weekday_heatmap(nov, nodes, basis="mine")
    assert len(wd_hm["columns"]) == 7
    m_hm = cat_analytics.category_merchant_heatmap(nov, nodes, merchants=(), basis="mine")
    assert m_hm["rows"] and m_hm["columns"]

    telem = cat_analytics.classification_telemetry(
        rows,
        nodes,
        rules=[{"RowKey": "r1", "enabled": True}],
        open_proposals=[{"RowKey": "p1", "type": "cat_rule_suggest", "status": "open"}],
    )
    assert telem["total_categorizable"] == len(rows)
    assert telem["needs_review_count"] == 1
    assert telem["pinned_nodes_count"] == 1
    assert telem["active_rules_count"] == 1
    assert telem["ai_evaluated_count"] >= 5
    assert telem["ai_overridden_count"] == 1
    assert telem["ai_override_rate_pct"] > 0
