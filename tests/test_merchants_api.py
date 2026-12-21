"""Tests for Merchants v2 API, alias resolution across entry/home/import flows, and CSV export."""

import csv
import io
import json
from datetime import date

from helpers import NOW
from test_web import Client

from falousi import imports
from falousi.capture.readers import SmsResult
from falousi.storage.audit import Audit
from falousi.storage.store import transaction_row


def _seed_merchant(store, row_key, name, *, name_en="", name_ar="", aliases=(), **extra):
    payload = {
        "name": name,
        "name_en": name_en,
        "name_ar": name_ar,
        "aliases": json.dumps(list(aliases), ensure_ascii=False),
        "count": extra.pop("count", 1),
        "last_date": extra.pop("last_date", "2026-10-15"),
    } | extra
    store.merge("merchants", row_key, payload)
    return store.get("merchants", row_key)


def _seed_tx(
    store,
    short_id,
    amount_pt,
    *,
    kind="free",
    merchant="",
    merchant_key="",
    merchant_id="",
    **extra,
):
    row = transaction_row(
        NOW,
        short_id,
        date=extra.pop("date", "2026-10-15"),
        amount_pt=amount_pt,
        my_share_pt=extra.pop("my_share_pt", amount_pt),
        kind=kind,
        note=extra.pop("note", merchant or "item"),
        merchant=merchant,
        merchant_key=merchant_key,
        merchant_id=merchant_id,
        source="form",
        channel="web",
        message_id=short_id,
        account="cash",
        **extra,
    )
    store.add_transactions([row])
    return row


def test_merchants_list_aggregates_live_spending_via_alias_index(store):
    _seed_merchant(
        store,
        "mer_aaaa1111",
        "Amazon",
        name_en="Amazon",
        name_ar="امازون",
        aliases=["amazon", "امازون"],
        store_type="online",
        count=3,
    )
    _seed_merchant(
        store,
        "mer_bbbb2222",
        "Old Amazon",
        aliases=["oldamazon"],
        merged_into="mer_aaaa1111",
        count=1,
    )
    _seed_tx(store, "tx1", 10000, merchant="امازون", merchant_key="امازون")
    _seed_tx(store, "tx2", 25000, my_share_pt=15000, merchant="Amazon", merchant_id="mer_aaaa1111")
    _seed_tx(store, "tx3", 5000, merchant="Old Amazon", merchant_id="mer_bbbb2222")
    _seed_tx(store, "tx4", 9000, merchant="Amazon", merchant_id="mer_aaaa1111", deleted=True)
    _seed_tx(store, "tx5", 8000, kind="refund", merchant="Amazon", merchant_id="mer_aaaa1111")

    web = Client(store)
    listing = web.get("merchants")["merchants"]
    assert len(listing) == 1
    item = listing[0]
    assert item["id"] == "mer_aaaa1111"
    assert item["key"] == "mer_aaaa1111"
    assert item["name"] == "Amazon"
    assert item["name_en"] == "Amazon"
    assert item["name_ar"] == "امازون"
    assert item["store_type"] == "online"
    assert item["total_pt"] == 10000 + 15000 + 5000
    assert item["memory_count"] == 0


def test_patch_merchant_by_alias_replaces_aliases_and_updates_bilingual_fields(store, monkeypatch):
    _seed_merchant(
        store,
        "mer_11112222",
        "Amazon",
        name_en="Amazon",
        aliases=["amazon", "امازون", "oldalias"],
        amount_rules=json.dumps([{"pt": 5000, "category": "أكل", "kind": "free", "note": "n"}]),
    )
    calls = []
    real_merge = store.merge

    def spy_merge(table, row, fields, *, replace_aliases=False):
        if table == "merchants":
            calls.append((row, replace_aliases))
        return real_merge(table, row, fields, replace_aliases=replace_aliases)

    monkeypatch.setattr(store, "merge", spy_merge)
    web = Client(store)
    res = web.post(
        "merchants/امازون",
        {
            "name": "Amazon Egypt",
            "name_en": "Amazon Egypt",
            "name_ar": "امازون مصر",
            "store_type": "ecommerce",
            "aliases": ["Amazon EG", "امازون مصر"],
            "rule_mode": "mixed",
            "category": "تسوق",
            "default_kind": "free",
            "default_note": "طلب اونلاين",
        },
        method="PATCH",
    )
    assert res["ok"] is True
    assert calls == [("mer_11112222", True)]
    m = res["merchant"]
    assert m["id"] == "mer_11112222"
    assert m["name"] == "Amazon Egypt"
    assert m["name_en"] == "Amazon Egypt"
    assert m["name_ar"] == "امازون مصر"
    assert m["store_type"] == "ecommerce"
    assert m["aliases"] == ["amazoneg", "امازونمصر"]
    assert m["rule_mode"] == "mixed"
    assert m["default_kind"] == "free"
    assert m["default_note"] == "طلب اونلاين"

    # Invalid aliases payload rejected with 400
    assert web.call("PATCH", "/api/merchants/mer_11112222", {"aliases": "bad"}).status == 400
    # Delete amount rule via alias URL
    del_rule = web.call("DELETE", "/api/merchants/amazoneg/amount-rules/0")
    assert del_rule.status == 200
    assert json.loads(del_rule.body)["merchant"]["amount_rules"] == []


def test_duplicate_scan_merge_and_audit_undo(store):
    _seed_merchant(
        store,
        "mer_12345678",
        "Carrefour",
        name_en="Carrefour",
        name_ar="كارفور",
        aliases=["carrefour", "كارفور"],
        count=4,
    )
    _seed_merchant(
        store,
        "كارفور",
        "كارفور",
        name_ar="كارفور",
        aliases=["كارفور"],
        count=2,
    )
    tx = _seed_tx(store, "cf1", 40000, merchant="كارفور", merchant_key="كارفور")

    web = Client(store)
    assert (
        web.call("POST", "/api/merchants/merge", {"source_ids": [], "target_id": "x"}).status == 400
    )
    assert (
        web.call(
            "POST", "/api/merchants/merge", {"source_ids": ["missing"], "target_id": "mer_12345678"}
        ).status
        == 404
    )

    scan = web.post("merchants/duplicates")
    assert len(scan["clusters"]) == 1
    cluster = scan["clusters"][0]
    assert cluster["target"]["id"] == "mer_12345678"
    assert [s["id"] for s in cluster["sources"]] == ["كارفور"]
    assert cluster["affected_entries"] == 1
    assert "total_pt" in cluster["target"]

    merged = web.post(
        "merchants/merge",
        {"source_ids": ["كارفور"], "target_id": "mer_12345678"},
    )
    assert merged["ok"] is True
    assert merged["target_id"] == "mer_12345678"
    assert merged["merged"] == 1
    assert merged["updated_entries"] == 1
    run_id = merged["undo"]["run_id"]
    assert merged["undo"]["changes"] >= 3
    assert store.get("merchants", "كارفور") is None
    assert store.get("transactions", tx["RowKey"])["merchant_id"] == "mer_12345678"

    undone = Audit(store).undo(run_id)
    assert undone >= 3
    assert store.get("merchants", "كارفور") is not None
    assert store.get("transactions", tx["RowKey"])["merchant_id"] == ""


def test_delete_merchant_with_and_without_clear_refs(store):
    _seed_merchant(store, "mer_del00001", "Shop A", aliases=["shopa", "محلأ"])
    tx = _seed_tx(
        store,
        "da1",
        12000,
        merchant="Shop A",
        merchant_key="mer_del00001",
        merchant_id="mer_del00001",
    )

    web = Client(store)
    assert web.call("DELETE", "/api/merchants/unknown-id").status == 404

    res = web.call("DELETE", "/api/merchants/محلأ", query={"clear_refs": "true"})
    assert res.status == 200
    body = json.loads(res.body)
    assert body["ok"] is True
    assert body["deleted"] == "mer_del00001"
    assert body["cleared_entries"] == 1
    assert body["undo"]["changes"] == 2
    assert store.get("merchants", "mer_del00001") is None
    after_tx = store.get("transactions", tx["RowKey"])
    assert (after_tx["merchant"], after_tx["merchant_key"], after_tx["merchant_id"]) == ("", "", "")

    Audit(store).undo(body["undo"]["run_id"])
    assert store.get("merchants", "mer_del00001") is not None


def test_entries_add_patch_receipt_filter_and_home_merchant_items(store):
    _seed_merchant(
        store,
        "mer_amz00001",
        "Amazon",
        name_en="Amazon",
        name_ar="امازون",
        aliases=["amazon", "امازون"],
        count=5,
    )
    _seed_merchant(
        store,
        "mer_zara0001",
        "Zara",
        name_en="Zara",
        aliases=["zara"],
        count=1,
    )
    web = Client(store)

    # POST /api/entries with merchant alias resolves canonically
    e1 = web.post("entries", {"amount": 120, "note": "book", "merchant": "امازون"})
    e1_row = store.get("transactions", e1["entry"]["id"])
    assert e1_row["merchant"] == "Amazon"
    assert e1_row["merchant_key"] == "mer_amz00001"
    assert e1_row["merchant_id"] == "mer_amz00001"

    # POST /api/entries with explicit merchant_id
    e2 = web.post("entries", {"amount": 300, "note": "shirt", "merchant_id": "mer_zara0001"})
    e2_row = store.get("transactions", e2["entry"]["id"])
    assert e2_row["merchant"] == "Zara"
    assert e2_row["merchant_id"] == "mer_zara0001"

    # PATCH /api/entries/:id routes manual merchant alias through resolve_merchant
    e3 = web.post("entries", {"amount": 90, "note": "cable"})
    eid3 = e3["entry"]["id"]
    patched = web.post(f"entries/{eid3}", {"merchant": "امازون"}, method="PATCH")
    assert patched["ok"] is True
    e3_row = store.get("transactions", eid3)
    assert e3_row["merchant"] == "Amazon"
    assert e3_row["merchant_key"] == "mer_amz00001"
    assert e3_row["merchant_id"] == "mer_amz00001"

    # PATCH /api/entries/:id/receipt also routes alias through resolve_merchant
    rec_res = web.post(
        f"entries/{eid3}/receipt", {"merchant": "امازون", "lines": []}, method="PATCH"
    )
    assert rec_res["entry"]["merchant"] == "Amazon"
    assert rec_res["entry"]["receipt"]["merchant"] == "Amazon"

    # GET /api/entries?merchant=<legacy_or_canon>
    by_alias = web.get("entries", query={"merchant": "امازون"})["entries"]
    by_canon = web.get("entries", query={"merchant": "mer_amz00001"})["entries"]
    assert {e["id"] for e in by_alias} == {e1_row["RowKey"], eid3}
    assert {e["id"] for e in by_canon} == {e1_row["RowKey"], eid3}

    # GET /api/home keeps string list and adds sorted merchant_items
    home = web.get("home")
    assert home["merchants"] == ["Amazon", "Zara"]
    assert [m["id"] for m in home["merchant_items"]] == ["mer_amz00001", "mer_zara0001"]
    assert home["merchant_items"][0]["name_ar"] == "امازون"
    assert "امازون" in home["merchant_items"][0]["aliases"]


def test_csv_sms_import_preserves_merchant_and_csv_export_includes_column(store):
    _seed_merchant(
        store,
        "mer_cf000001",
        "Carrefour",
        name_en="Carrefour",
        name_ar="كارفور",
        aliases=["carrefour", "كارفور"],
        count=1,
    )
    today = date(2026, 10, 15)
    mapping = imports.empty_mapping().model_copy(
        update={"date": 0, "amount": 1, "note": 2, "merchant": 3}
    )
    imports.check_mapping(mapping, 4)
    found, skipped = imports.apply_mapping(
        [["05/10/2026", "-200", "groceries", "كارفور"]],
        mapping,
        today,
        {},
        "cash",
    )
    assert skipped == []
    assert found[0]["merchant"] == "كارفور"

    web = Client(store)
    web.api.read_sms = lambda _text: SmsResult(
        kind="money",
        direction="spend",
        amount=75,
        merchant=None,
        payee="Fresh Mart",
        day=6,
        month=10,
        year=2026,
        confidence="high",
    )
    sms_preview = web.post("import/sms", {"text": "Debit EGP 75 at Fresh Mart 06/10"})
    assert sms_preview["rows"][0]["merchant"] == "Fresh Mart"

    saved_csv = web.call("POST", "/api/import", {"source": "file", "rows": found})
    assert saved_csv.status == 200
    saved_sms = web.call("POST", "/api/import", {"source": "sms", "rows": sms_preview["rows"]})
    assert saved_sms.status == 200

    txs = {row["note"]: row for row in web.bot.saved()}
    cf_tx = txs["groceries"]
    assert cf_tx["merchant"] == "Carrefour"
    assert cf_tx["merchant_key"] == "mer_cf000001"
    assert cf_tx["merchant_id"] == "mer_cf000001"
    assert int(store.get("merchants", "mer_cf000001")["count"]) == 2
    assert any(m.get("name") == "Fresh Mart" for m in store.rows("merchants"))

    exported = web.call("GET", "/api/export", query={"month": "2026-10"})
    assert exported.status == 200
    parsed = list(csv.reader(io.StringIO(exported.body.decode("utf-8-sig"), newline="")))
    assert parsed[0][-1] == "merchant"
    assert {row[-1] for row in parsed[1:]} == {"Carrefour", "Fresh Mart"}
