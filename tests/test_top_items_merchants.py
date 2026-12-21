"""Slice 10: Top items, top merchants, line-level categories, and drill-down filters."""

import json

from test_web import Client

from falousi import cat_analytics, planner
from falousi.domain import dates, policy
from falousi.storage.store import TRANSACTION_DEFAULTS, time_key


def _tx(
    idx,
    day,
    amount_pt,
    *,
    note="",
    category="",
    merchant="",
    merchant_key="",
    receipt=None,
    kind="free",
    my_share_pt=None,
):
    rec_json = (
        json.dumps(receipt, ensure_ascii=False) if isinstance(receipt, dict) else (receipt or "")
    )
    row = TRANSACTION_DEFAULTS | {
        "id": f"e{idx}",
        "created_utc": f"{day}T12:00:00+02:00",
        "date": day,
        "amount_pt": amount_pt,
        "my_share_pt": amount_pt if my_share_pt is None else my_share_pt,
        "kind": kind,
        "category": category,
        "merchant": merchant,
        "merchant_key": merchant_key,
        "note": note,
        "source": "text",
        "channel": "web",
        "account": "cash",
        "receipt": rec_json,
    }
    row["RowKey"] = time_key(dates.day_start_ms(day) + 3_600_000 + idx * 1000, row["id"])
    return row


def test_top_items_and_top_merchants_aggregation():
    rows = [
        _tx(
            1,
            "2026-10-05",
            30000,
            note="سعودي",
            category="أكل › بقالة",
            merchant="سعودي ماركت",
            merchant_key="سعوديماركت",
            receipt={
                "v": 2,
                "merchant": "سعودي ماركت",
                "lines": [
                    {
                        "id": "l1",
                        "name": "جهينة لبن",
                        "original": "جهينة لبن",
                        "item_key": "لبن",
                        "qty": 2,
                        "unit_pt": 5000,
                        "pt": 10000,
                    },
                    {
                        "id": "l2",
                        "name": "شامبو",
                        "original": "شامبو",
                        "item_key": "شامبو",
                        "qty": 1,
                        "unit_pt": 20000,
                        "pt": 20000,
                    },
                ],
                "total_pt": 30000,
            },
        ),
        _tx(
            2,
            "2026-10-06",
            12000,
            note="دلتا",
            category="أكل › بقالة",
            merchant="سوبر ماركت دلتا",
            merchant_key="دلتا",
            receipt={
                "v": 2,
                "merchant": "سوبر ماركت دلتا",
                "lines": [
                    {
                        "id": "l1",
                        "name": "لبن",
                        "original": "لبن",
                        "item_key": "لبن",
                        "qty": 1,
                        "unit_pt": 5000,
                        "pt": 5000,
                    },
                    {
                        "id": "l2",
                        "name": "عيش",
                        "original": "عيش",
                        "item_key": "عيش",
                        "qty": 1,
                        "unit_pt": 7000,
                        "pt": 7000,
                    },
                ],
                "total_pt": 12000,
            },
        ),
        _tx(3, "2026-10-07", 8000, note="قهوة", category="أكل › قهوة"),
        _tx(4, "2026-10-08", 6000, note="قهوة", category="أكل › قهوة"),
    ]
    items = planner.top_items(rows, basis="mine", limit=5, sort="amount")
    by_key = {item["key"]: item for item in items}
    assert by_key["شامبو"]["total_pt"] == 20000 and by_key["شامبو"]["count"] == 1
    assert by_key["لبن"]["total_pt"] == 15000 and by_key["لبن"]["count"] == 2
    assert (
        by_key[policy.normalize("قهوة")]["total_pt"] == 14000
        and by_key[policy.normalize("قهوة")]["count"] == 2
    )
    assert items[0]["key"] == "شامبو"

    by_count = planner.top_items(rows, sort="count")
    assert by_count[0]["count"] == 2

    merchants = planner.top_merchants(rows, limit=5, sort="amount")
    assert [m["key"] for m in merchants] == ["سعوديماركت", "دلتا"]
    assert merchants[0]["total_pt"] == 30000 and merchants[0]["name"] == "سعودي ماركت"
    assert merchants[1]["total_pt"] == 12000
    assert planner.top_notes(rows)[0]["note"] == "سعودي"


def test_line_level_by_category_avoids_double_counting():
    rows = [
        _tx(
            1,
            "2026-10-05",
            40000,
            note="سعودي",
            category="أكل › بقالة",
            merchant="سعودي",
            merchant_key="سعودي",
            receipt={
                "v": 2,
                "merchant": "سعودي",
                "lines": [
                    {
                        "id": "l1",
                        "name": "شامبو",
                        "item_key": "شامبو",
                        "unit_pt": 20000,
                        "pt": 20000,
                        "category": "عناية شخصية",
                    },
                    {
                        "id": "l2",
                        "name": "لبن",
                        "item_key": "لبن",
                        "unit_pt": 10000,
                        "pt": 10000,
                        "category": "أكل › بقالة",
                    },
                    {
                        "id": "l3",
                        "name": "عيش",
                        "item_key": "عيش",
                        "unit_pt": 10000,
                        "pt": 10000,
                        "category": "",
                    },
                ],
                "total_pt": 40000,
            },
        ),
        _tx(2, "2026-10-06", 5000, note="قهوة", category="أكل › قهوة"),
    ]
    tree = planner.by_category(rows)
    by_key = {node["key"]: node for node in planner.flat_categories(tree)}
    assert by_key[policy.category_key("عناية شخصية")]["total_pt"] == 20000
    assert by_key[policy.category_key("أكل › بقالة")]["total_pt"] == 20000
    assert by_key[policy.category_key("أكل › بقالة")]["count"] == 1
    assert by_key[policy.category_key("أكل › قهوة")]["total_pt"] == 5000
    assert sum(node["total_pt"] for node in tree) == 45000


def test_dashboard_returns_top_items_merchants_and_entries_filter_drilldown(store):
    store.merge(
        "merchants",
        "دلتا",
        {
            "name": "سوبر ماركت دلتا",
            "aliases": '["دلتا","دلتا ماركت"]',
            "store_type": "بقالة",
            "category": "أكل › بقالة",
            "count": 1,
            "last_date": "2026-10-10",
        },
    )
    tx1 = _tx(
        1,
        "2026-10-10",
        30000,
        note="بقالة",
        category="أكل › بقالة",
        merchant="سوبر ماركت دلتا",
        merchant_key="دلتا",
        receipt={
            "v": 2,
            "merchant": "سوبر ماركت دلتا",
            "lines": [
                {
                    "id": "l1",
                    "name": "لبن",
                    "original": "لبن",
                    "item_key": "لبن",
                    "qty": 1,
                    "unit_pt": 5000,
                    "pt": 5000,
                    "category": "أكل › بقالة",
                },
                {
                    "id": "l2",
                    "name": "شامبو",
                    "original": "شامبو",
                    "item_key": "شامبو",
                    "qty": 1,
                    "unit_pt": 25000,
                    "pt": 25000,
                    "category": "عناية شخصية",
                },
            ],
            "total_pt": 30000,
        },
    )
    tx2 = _tx(2, "2026-10-11", 4000, note="قهوة", category="أكل › قهوة")
    store.add_transactions([tx1, tx2])

    client = Client(store)
    dash = client.get("dashboard", query={"month": "2026-10"})
    assert dash["top_items"][0]["key"] == "شامبو"
    assert dash["top_merchants"][0]["key"] == "دلتا"
    flat = {node["key"]: node["total_pt"] for node in planner.flat_categories(dash["categories"])}
    assert flat[policy.category_key("عناية شخصية")] == 25000

    by_item = client.get("entries", query={"month": "2026-10", "item": "لبن"})
    assert [e["id"] for e in by_item["entries"]] == [tx1["RowKey"]]

    by_plain = client.get("entries", query={"month": "2026-10", "item": "قهوة"})
    assert [e["id"] for e in by_plain["entries"]] == [tx2["RowKey"]]

    by_merchant = client.get("entries", query={"month": "2026-10", "merchant": "دلتا ماركت"})
    assert [e["id"] for e in by_merchant["entries"]] == [tx1["RowKey"]]


def test_top_merchants_collapses_bilingual_aliases_and_merged_rows():
    merchants = [
        {
            "RowKey": "mer_a1b2c3d4",
            "name": "Amazon",
            "name_en": "Amazon",
            "name_ar": "امازون",
            "aliases": '["amazon", "امازون"]',
        },
        {
            "RowKey": "امازون",
            "name": "امازون",
            "merged_into": "mer_a1b2c3d4",
        },
    ]
    rows = [
        _tx(1, "2026-10-02", 15000, merchant="امازون", merchant_key="امازون"),
        _tx(2, "2026-10-05", 25000, merchant="Amazon", merchant_key="amazon"),
        _tx(3, "2026-10-08", 10000, merchant="", merchant_key="") | {"merchant_id": "mer_a1b2c3d4"},
    ]
    top = planner.top_merchants(rows, merchants=merchants, limit=5, sort="amount")
    assert len(top) == 1
    assert top[0] == {
        "id": "mer_a1b2c3d4",
        "key": "mer_a1b2c3d4",
        "name": "Amazon",
        "name_en": "Amazon",
        "name_ar": "امازون",
        "total_pt": 50000,
        "count": 3,
    }
    heatmap = cat_analytics.category_merchant_heatmap(rows, {}, merchants=merchants, basis="mine")
    assert heatmap["columns"] == [
        {"key": "mer_a1b2c3d4", "label": "Amazon", "name_en": "Amazon", "name_ar": "امازون"}
    ]
    assert heatmap["max_pt"] == 50000
