"""TDD tests for v2 Category Intelligence, Rules CRUD, NL Commands, Review Queue, and Analytics WebAPI."""

import json
from datetime import UTC, datetime

from falousi import auth, parser, webapi
from falousi.core import Core, Settings
from falousi.storage.store import transaction_row

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def _setup(store, **injected):
    core = Core(store, lambda *_a, **_k: parser.UNKNOWN, Settings(), **injected)
    return core, webapi.WebApi(core, "test-secret", "https://x", None)


def _call(api, method, path, payload=None, query=None):
    headers = {
        "origin": "https://x",
        "content-type": "application/json",
        "cookie": auth.session_cookie("test-secret", NOW).split(";")[0],
    }
    body = json.dumps(payload).encode() if payload is not None else b""
    resp = api.handle(method, path, query or {}, headers, body, NOW)
    return resp.status, json.loads(resp.body) if resp.body else None


def test_categories_crud_and_pin_and_guardrails_settings(store):
    _, api = _setup(store)
    st, created = _call(
        api, "POST", "/api/categories", {"name_en": "Food", "name_ar": "أكل", "limit": 500}
    )
    assert st == 200
    food_id = created["category"]["id"]
    assert created["category"]["limit_pt"] == 50000

    st2, child = _call(
        api,
        "POST",
        "/api/categories",
        {"parent_id": food_id, "name_en": "Coffee", "name_ar": "قهوة"},
    )
    assert st2 == 200
    coffee_id = child["category"]["id"]

    # Add an entry under Coffee, then promote & pin Coffee via PATCH
    st_e, entry_res = _call(
        api,
        "POST",
        "/api/entries",
        {"amount": 50, "note": "latte", "kind": "free", "category": "أكل › قهوة"},
    )
    assert st_e == 200
    eid = entry_res["entry"]["id"]

    st3, patched = _call(
        api,
        "PATCH",
        f"/api/categories/{coffee_id}",
        {"parent_id": "", "pinned": True, "name_en": "Specialty Coffee"},
    )
    assert st3 == 200
    assert patched["category"]["pinned"] is True
    assert patched["category"]["canonical_en"] == "Specialty Coffee"
    assert store.get("transactions", eid)["category"] == "قهوة"

    # Settings guardrails round-trip
    st_s, _ = _call(
        api,
        "PATCH",
        "/api/settings",
        {"cat_confidence_threshold": 0.8, "cat_max_auto_split": 10, "cat_rule_suggest_min": 4},
    )
    assert st_s == 200
    _, cfg = _call(api, "GET", "/api/settings")
    assert cfg["cat_confidence_threshold"] == 0.8
    assert cfg["cat_max_auto_split"] == 10
    assert cfg["cat_rule_suggest_min"] == 4


def test_catrules_crud_and_test_endpoint(store):
    _, api = _setup(store)
    _, cat = _call(api, "POST", "/api/categories", {"name_en": "Coffee", "name_ar": "قهوة"})
    cid = cat["category"]["id"]
    store.add_transactions(
        [
            transaction_row(
                NOW,
                "r1",
                date="2026-11-28",
                amount_pt=8000,
                my_share_pt=8000,
                kind="free",
                note="X beans blend",
                account="cash",
            ),
            transaction_row(
                NOW,
                "r2",
                date="2026-11-28",
                amount_pt=5000,
                my_share_pt=5000,
                kind="free",
                note="uber trip",
                account="cash",
            ),
        ]
    )

    st, res = _call(
        api,
        "POST",
        "/api/catrules",
        {
            "name": "X Beans rule",
            "match_type": "keyword",
            "pattern": "x beans",
            "scope": "subtree",
            "target_category_id": cid,
            "priority": 10,
        },
    )
    assert st == 200
    rid = res["rule"]["id"]

    st_t, test_res = _call(
        api,
        "POST",
        "/api/catrules/test",
        {
            "match_type": "keyword",
            "pattern": "x beans",
            "scope": "subtree",
            "target_category_id": cid,
            "name": "test",
        },
    )
    assert st_t == 200 and test_res["count"] == 1

    _, lst = _call(api, "GET", "/api/catrules")
    assert len(lst["rules"]) == 1 and lst["rules"][0]["id"] == rid

    st_p, patched = _call(
        api, "PATCH", f"/api/catrules/{rid}", {"scope": "exact", "enabled": False}
    )
    assert (
        st_p == 200 and patched["rule"]["scope"] == "exact" and patched["rule"]["enabled"] is False
    )

    st_d, _ = _call(api, "DELETE", f"/api/catrules/{rid}")
    assert st_d == 200
    assert _call(api, "GET", "/api/catrules")[1]["rules"] == []


def test_command_rebuild_review_and_analytics_endpoints(store):
    _, api = _setup(
        store,
        categorize=lambda _payload: {
            "action": "create_category",
            "new_category": {"parent_id": "", "name_en": "Coffee", "name_ar": "قهوة"},
            "confidence": 0.9,
            "reason": "coffee note",
        },
        tidy_categories=lambda **_k: {"summary": "Pin Coffee", "operations": []},
    )
    _, cat = _call(api, "POST", "/api/categories", {"name_en": "Food", "name_ar": "أكل"})
    fid = cat["category"]["id"]
    tx = transaction_row(
        NOW,
        "rev1",
        date="2026-11-28",
        amount_pt=6000,
        my_share_pt=6000,
        kind="free",
        note="iced coffee",
        category_needs_review=True,
        category_confidence=0.45,
        category_reason="ambiguous",
        account="cash",
    )
    store.add_transactions([tx])

    # Entries needs_review filter
    _, ent = _call(api, "GET", "/api/entries", query={"month": "2026-11", "needs_review": "1"})
    assert len(ent["entries"]) == 1 and ent["entries"][0]["category_needs_review"] is True

    # Review queue & resolve (creating a deterministic rule too)
    _, rev = _call(api, "GET", "/api/categories/review")
    assert len(rev["entries"]) == 1
    st_r, resolved = _call(
        api,
        "POST",
        f"/api/categories/review/{tx['RowKey']}/resolve",
        {"category_id": fid, "save_rule": True, "pattern": "iced coffee", "match_type": "keyword"},
    )
    assert (
        st_r == 200
        and resolved["entry"]["category_id"] == fid
        and resolved["entry"]["category_needs_review"] is False
    )
    assert len(_call(api, "GET", "/api/catrules")[1]["rules"]) == 1

    # Rebuild dry_run & apply
    tx2 = transaction_row(
        NOW,
        "rb1",
        date="2026-11-28",
        amount_pt=5000,
        my_share_pt=5000,
        kind="free",
        note="espresso",
        account="cash",
    )
    store.add_transactions([tx2])
    st_dry, dry = _call(
        api, "POST", "/api/categories/rebuild", {"month": "2026-11", "dry_run": True}
    )
    assert st_dry == 200 and dry["dry_run"] is True and dry["count"] == 1
    st_go, applied = _call(
        api, "POST", "/api/categories/rebuild", {"month": "2026-11", "dry_run": False}
    )
    assert st_go == 200 and applied["count"] == 1 and applied["undo"]["run_id"]

    # Analytics & Dashboard include 7-module payload
    st_a, analytics = _call(api, "GET", "/api/categories/analytics", query={"month": "2026-11"})
    assert st_a == 200
    for key in (
        "hierarchy",
        "variance_bridge",
        "trends",
        "profiles",
        "quadrant",
        "pareto",
        "heatmaps",
        "telemetry",
    ):
        assert key in analytics
    st_d, dash = _call(api, "GET", "/api/dashboard")
    assert st_d == 200 and "category_analytics" in dash
