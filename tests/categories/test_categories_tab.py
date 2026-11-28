"""Categories tab backend: tree stats, move/rename/merge, delete, AI tidy proposals, and AI re-categorize by ids."""

import json
from datetime import UTC, datetime

from falousi import auth, parser, webapi
from falousi.core import Core, Settings
from falousi.storage.store import transaction_row

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


def _setup(store, **injected):
    core = Core(store, lambda *_a, **_k: parser.UNKNOWN, Settings(), **injected)
    return core, webapi.WebApi(core, "test-secret", "https://x", None)


def _call(api, method, path, payload=None):
    headers = {
        "origin": "https://x",
        "content-type": "application/json",
        "cookie": auth.session_cookie("test-secret", NOW).split(";")[0],
    }
    body = json.dumps(payload).encode() if payload is not None else b""
    resp = api.handle(method, path, {}, headers, body, NOW)
    return resp.status, json.loads(resp.body) if resp.body else None


def _row(store, key, category, amount_pt=10000, source="owner", note="x"):
    row = transaction_row(
        NOW,
        key,
        date="2026-10-10",
        amount_pt=amount_pt,
        my_share_pt=amount_pt,
        kind="free",
        category=category,
        category_source=source,
        note=note,
        source="form",
        channel="web",
        message_id=key,
        account="cash",
    )
    store.add_transactions([row])
    return row["RowKey"]


def _cat(store, key):
    return store.get("transactions", key)["category"]


def test_tree_reports_counts_and_totals_with_rollups(store):
    core, api = _setup(store)
    core.category("أكل › قهوة")
    core.category("مواصلات")
    _row(store, "a", "أكل › قهوة", 5000)
    _row(store, "b", "أكل › قهوة", 7000)
    _row(store, "c", "أكل", 1000)
    status, body = _call(api, "GET", "/api/categories")
    nodes = {n["canonical"]: n for n in body["categories"]}
    assert status == 200
    assert (nodes["أكل › قهوة"]["count"], nodes["أكل › قهوة"]["total_pt"]) == (2, 12000)
    assert (nodes["أكل"]["count"], nodes["أكل"]["count_all"], nodes["أكل"]["total_all_pt"]) == (
        1,
        3,
        13000,
    )
    assert nodes["مواصلات"]["count_all"] == 0


def test_move_renames_subtree_and_entries_and_undo_restores(store):
    core, api = _setup(store)
    core.category("أكل › قهوة › بن")
    a = _row(store, "a", "أكل › قهوة › بن")
    b = _row(store, "b", "أكل › قهوة")
    status, body = _call(
        api, "POST", "/api/categories/move", {"from": "أكل › قهوة", "to": "مشروبات › كافيه"}
    )
    assert status == 200 and body["moved"] == 2
    assert _cat(store, a) == "مشروبات › كافيه › بن"
    assert _cat(store, b) == "مشروبات › كافيه"
    assert "أكل › قهوة" not in core.all_categories()
    _call(api, "POST", f"/api/runs/{body['undo']['run_id']}/undo")
    assert _cat(store, a) == "أكل › قهوة › بن"
    assert "أكل › قهوة" in core.all_categories()


def test_move_into_itself_or_unknown_source_is_rejected(store):
    core, api = _setup(store)
    core.category("أكل › قهوة")
    assert (
        _call(api, "POST", "/api/categories/move", {"from": "أكل", "to": "أكل › قهوة › بن"})[0]
        == 400
    )
    assert _call(api, "POST", "/api/categories/move", {"from": "nope", "to": "x"})[0] == 400


def test_delete_leaves_entries_uncategorized_and_undo_restores(store):
    core, api = _setup(store)
    core.category("أكل › قهوة")
    a = _row(store, "a", "أكل › قهوة")
    status, body = _call(api, "POST", "/api/categories/delete", {"path": "أكل"})
    assert status == 200 and body["moved"] == 1
    assert _cat(store, a) == ""
    assert core.all_categories() == []
    _call(api, "POST", f"/api/runs/{body['undo']['run_id']}/undo")
    assert _cat(store, a) == "أكل › قهوة"
    assert "أكل › قهوة" in core.all_categories()


def test_tidy_returns_only_valid_proposals_and_changes_nothing(store):
    seen = []

    def tidy(tree):
        seen.append(tree)
        return [
            {"from": "قهوه", "to": "أكل › قهوة", "reason": "same thing"},
            {"from": "أكل", "to": "أكل › قهوة › بن", "reason": "inside itself"},
            {"from": "ghost", "to": "x", "reason": "unknown"},
            {"from": "تاكسي", "to": "تاكسي", "reason": "no-op"},
        ]

    core, api = _setup(store, tidy_categories=tidy)
    for path in ("أكل › قهوة", "قهوه", "تاكسي"):
        core.category(path)
    a = _row(store, "a", "قهوه")
    status, body = _call(api, "POST", "/api/categories/tidy")
    assert status == 200
    assert body["proposals"] == [{"from": "قهوه", "to": "أكل › قهوة", "reason": "same thing"}]
    assert ("قهوه", 1) in seen[0]
    assert _cat(store, a) == "قهوه"


def test_bulk_ai_categorize_ignores_current_category_marks_ai_and_undoes(store):
    __core, api = _setup(store, categorize=lambda **_k: "مواصلات › تاكسي")
    a = _row(store, "a", "أكل", source="owner", note="مشوار")
    b = _row(store, "b", "", source="", note="رحلة")
    status, body = _call(api, "POST", "/api/entries/bulk", {"action": "categorize", "ids": [a, b]})
    assert status == 200 and body["count"] == 2
    assert _cat(store, a) == _cat(store, b) == "مواصلات › تاكسي"
    assert store.get("transactions", a)["category_source"] == "ai"
    _call(api, "POST", f"/api/runs/{body['undo']['run_id']}/undo")
    assert _cat(store, a) == "أكل" and _cat(store, b) == ""
