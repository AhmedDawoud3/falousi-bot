"""Tests for Slice 2: atomic entry+receipt PATCH, safe receipt totals, bulk ops, and entries summary."""

import json

from helpers import NOW
from test_web import Client

from falousi import planner
from falousi.storage.store import transaction_row


def test_atomic_patch_entry_with_receipt_goal_time_and_undo(store):
    web = Client(store)
    goal = web.post("goals", {"name": "Laptop", "price": 10000, "priority": 1})
    goal_id = goal["id"]

    created = web.post(
        "entries", {"amount": 200, "note": "Groceries", "kind": "free", "account": "cash"}
    )
    key = created["entry"]["id"]

    # Unknown goal_id rejected
    assert (
        web.call("PATCH", f"/api/entries/{key}", {"kind": "goal", "goal_id": "missing"}).status
        == 400
    )

    # Atomic PATCH updating entry fields + receipt + merchant + HH:MM:SS time
    res = web.post(
        f"entries/{key}",
        {
            "amount": 215,
            "note": "Weekly shop",
            "merchant": "Sample Market",
            "category": "Food › Grocery",
            "time": "14:35:22",
            "receipt": {
                "store_type": "Grocery",
                "payment": "Card",
                "vat_pt": 1500,
                "service_pt": 0,
                "delivery_pt": 0,
                "discount_pt": 0,
                "lines": [
                    {"id": "l1", "name": "Milk", "qty": 2, "unit_pt": 5000, "category": "Food"},
                ],
            },
        },
        method="PATCH",
    )
    assert res["ok"] is True
    assert (
        res["entry"]["amount_pt"] == 21500
    )  # Entry amount is NOT silently overwritten by line total
    assert res["receipt_total_pt"] == 11500
    assert res["mismatch_pt"] == 11500 - 21500
    assert res["entry"]["time"] == "14:35"
    assert res["entry"]["merchant"] == "Sample Market"
    assert res["entry"]["receipt"]["merchant"] == "Sample Market"
    assert res["entry"]["receipt"]["lines"][0]["pt"] == 10000
    assert res["undo"]["changes"] == 1

    # Goal assignment works when kind=goal, and clears when changed back to free
    goal_res = web.post(f"entries/{key}", {"kind": "goal", "goal_id": goal_id}, method="PATCH")
    assert goal_res["entry"]["goal_id"] == goal_id
    back_res = web.post(f"entries/{key}", {"kind": "free"}, method="PATCH")
    assert back_res["entry"]["goal_id"] == ""

    # Undo the first atomic edit (note: undo reverses last audit step; test undo on the atomic run directly)
    run_id = res["undo"]["run_id"]
    undone = web.post(f"runs/{run_id}/undo")
    assert undone["undone"] == 1
    reverted = web.get(f"entries/{key}")["entry"]
    assert reverted["amount_pt"] == 20000
    assert reverted["note"] == "Groceries"
    assert "receipt" not in reverted


def test_receipt_without_priced_lines_or_sync_false_preserves_amount(store):
    web = Client(store)
    row = transaction_row(
        NOW,
        "mrec1",
        date="2026-10-15",
        amount_pt=8500,
        my_share_pt=8500,
        kind="free",
        note="Coffee - Cafe A",
        merchant="Cafe A",
        source="text",
        channel="web",
        message_id="m1",
        account="cash",
        receipt=json.dumps({"v": 2, "merchant": "Cafe A", "lines": [], "total_pt": 8500}),
    )
    store.add_transactions([row])
    key = row["RowKey"]

    # Editing merchant with empty lines in atomic PATCH never zeroes amount_pt
    res = web.post(
        f"entries/{key}",
        {"merchant": "Cafe B", "receipt": {"store_type": "Cafe", "lines": []}},
        method="PATCH",
    )
    assert res["entry"]["amount_pt"] == 8500
    assert res["entry"]["merchant"] == "Cafe B"
    assert res["entry"]["receipt"]["merchant"] == "Cafe B"

    # PATCH /receipt with empty or unpriced lines also never zeroes amount_pt
    r1 = web.post(f"entries/{key}/receipt", {"merchant": "Cafe B", "lines": []}, method="PATCH")
    assert r1["entry"]["amount_pt"] == 8500

    r2 = web.post(
        f"entries/{key}/receipt",
        {"merchant": "Cafe B", "lines": [{"id": "l1", "name": "Latte", "qty": 1, "unit_pt": None}]},
        method="PATCH",
    )
    assert r2["entry"]["amount_pt"] == 8500

    # PATCH /receipt with priced lines and sync_amount=False keeps entry amount_pt intact
    r3 = web.post(
        f"entries/{key}/receipt",
        {
            "merchant": "Cafe B",
            "sync_amount": False,
            "lines": [{"id": "l1", "name": "Latte", "qty": 1, "unit_pt": 7000}],
        },
        method="PATCH",
    )
    assert r3["entry"]["amount_pt"] == 8500
    assert r3["entry"]["receipt"]["total_pt"] == 7000
    assert r3["mismatch_pt"] == 7000 - 8500


def test_bulk_entries_categorize_and_delete_with_undo(store):
    web = Client(store)
    e1 = web.post("entries", {"amount": 50, "note": "Coffee", "kind": "free"})["entry"]["id"]
    e2 = web.post("entries", {"amount": 80, "note": "Lunch", "kind": "free"})["entry"]["id"]
    e3 = web.post("entries", {"amount": 1000, "note": "Pay", "kind": "income"})["entry"]["id"]

    # Validation checks
    assert web.call("POST", "/api/entries/bulk", {"action": "bad", "ids": [e1]}).status == 400
    assert web.call("POST", "/api/entries/bulk", {"action": "delete", "ids": []}).status == 400
    assert (
        web.call("POST", "/api/entries/bulk", {"action": "delete", "ids": ["x"] * 101}).status
        == 400
    )
    assert (
        web.call(
            "POST", "/api/entries/bulk", {"action": "categorize", "ids": [e1], "category": ""}
        ).status
        == 400
    )

    # Bulk categorize skips income rows
    cat_res = web.post(
        "entries/bulk", {"action": "categorize", "ids": [e1, e2, e3], "category": "Food › Dining"}
    )
    assert cat_res["ok"] is True
    assert cat_res["count"] == 2
    assert web.get(f"entries/{e1}")["entry"]["category"] == "Food › Dining"
    assert web.get(f"entries/{e2}")["entry"]["category"] == "Food › Dining"
    assert web.get(f"entries/{e3}")["entry"]["category"] == ""

    # Undo bulk categorize
    web.post(f"runs/{cat_res['undo']['run_id']}/undo")
    assert web.get(f"entries/{e1}")["entry"]["category"] == ""
    assert web.get(f"entries/{e2}")["entry"]["category"] == ""

    # Bulk delete + undo
    del_res = web.post("entries/bulk", {"action": "delete", "ids": [e1, e2]})
    assert del_res["ok"] is True
    assert del_res["count"] == 2
    assert [e["id"] for e in web.get("entries")["entries"]] == [e3]

    web.post(f"runs/{del_res['undo']['run_id']}/undo")
    assert len(web.get("entries")["entries"]) == 3


def test_entries_source_filter_summary_and_view_fields(store):
    web = Client(store)
    r_free = transaction_row(
        NOW,
        "f1",
        date="2026-10-15",
        amount_pt=10000,
        my_share_pt=6000,
        kind="free",
        note="Dinner",
        source="form",
        channel="web",
        message_id="f1",
        account="cash",
    )
    r_fixed = transaction_row(
        NOW,
        "x1",
        date="2026-10-15",
        amount_pt=50000,
        my_share_pt=50000,
        kind="fixed",
        note="Internet",
        source="sms",
        channel="sms",
        message_id="x1",
        account="cash",
        raw_text="Sample bank debit 500.00 EGP at ISP",
        sms_matched=True,
    )
    r_inc = transaction_row(
        NOW,
        "i1",
        date="2026-10-15",
        amount_pt=200000,
        my_share_pt=200000,
        kind="income",
        note="Bonus",
        source="form",
        channel="web",
        message_id="i1",
        account="cash",
    )
    r_ref = transaction_row(
        NOW,
        "r1",
        date="2026-10-15",
        amount_pt=2000,
        my_share_pt=2000,
        kind="refund",
        note="Refund",
        source="form",
        channel="web",
        message_id="r1",
        account="cash",
    )
    store.add_transactions([r_free, r_fixed, r_inc, r_ref])

    # Pure helper check
    summary = planner.entries_summary([r_free, r_fixed, r_inc, r_ref])
    assert summary == {
        "spent_pt": 6000 + 50000 - 2000,
        "income_pt": 200000,
        "free_pt": 6000 - 2000,
        "fixed_pt": 50000,
        "goal_pt": 0,
        "net_pt": 200000 - (6000 + 50000 - 2000),
        "count": 4,
    }

    all_res = web.get("entries", query={"month": "2026-10"})
    assert all_res["summary"] == summary

    sms_res = web.get("entries", query={"month": "2026-10", "source": "sms"})
    assert len(sms_res["entries"]) == 1
    sms_entry = sms_res["entries"][0]
    assert sms_entry["sms_matched"] is True
    assert sms_entry["sms_text"] == "Sample bank debit 500.00 EGP at ISP"
    assert sms_entry["goal_id"] == ""
    assert sms_entry["reimbursed_by"] == ""
    assert sms_entry["reimbursed_of"] == ""
    assert sms_res["summary"]["count"] == 1
    assert sms_res["summary"]["fixed_pt"] == 50000

    form_res = web.get("entries", query={"month": "2026-10", "source": "form"})
    assert all(e["sms_text"] == "" for e in form_res["entries"])
