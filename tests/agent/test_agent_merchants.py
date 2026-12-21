"""Merchant tools and filters for the chat agent."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from helpers import NOW, Bot
from test_agent import Model, tool_results

from falousi.agent import CHAT_TOOLS, READ_TOOLS, Agent
from falousi.agent.tools.formatters import format_entry
from falousi.agent.tools.schemas import ACCESS, ListMerchants
from falousi.domain.money import fmt
from falousi.storage.store import transaction_row


def _seed_merchant(store, row_key: str, **fields) -> None:
    base = {
        "name": "",
        "name_en": "",
        "name_ar": "",
        "aliases": "[]",
        "store_type": "",
        "rule_mode": "auto",
        "category": "",
        "count": 0,
        "last_date": "",
        "merged_into": "",
    }
    store.merge("merchants", row_key, base | fields)


def _seed_tx(store, short_id: str, offset: int, amount_pt: int, **fields) -> dict:
    row = transaction_row(
        NOW,
        short_id,
        offset=offset,
        date="2026-10-15",
        amount_pt=amount_pt,
        my_share_pt=amount_pt,
        kind="free",
        category="أكل › بقالة",
        note=short_id,
        source="manual",
        channel="web",
        account="cash",
        message_id=short_id,
        **fields,
    )
    store.add_transactions([row])
    return row


@pytest.fixture
def setup(store):
    bot = Bot(store)

    def make(*turns):
        model = Model(*turns)
        return Agent(bot.core, model, "parse", [].append), model

    return SimpleNamespace(bot=bot, make=make, store=store)


def test_list_merchants_schema_and_sorting(setup):
    assert ListMerchants in ACCESS["read"]
    assert ListMerchants in READ_TOOLS
    assert ListMerchants in CHAT_TOOLS

    _seed_merchant(
        setup.store,
        "mer_00000001",
        name="Carrefour",
        name_en="Carrefour",
        name_ar="كارفور",
        aliases=json.dumps(["كارفور", "carrefour"], ensure_ascii=False),
        store_type="supermarket",
        rule_mode="mixed",
        category="أكل › بقالة",
        count=12,
        last_date="2026-10-15",
    )
    _seed_merchant(
        setup.store,
        "mer_00000002",
        name="Beta",
        name_en="Beta",
        name_ar="بيتا",
        count=5,
        last_date="2026-10-10",
    )
    _seed_merchant(
        setup.store,
        "mer_00000003",
        name="Alpha",
        name_en="Alpha",
        name_ar="الفا",
        count=5,
        last_date="2026-10-11",
    )
    _seed_merchant(
        setup.store,
        "mer_00000004",
        name="Carrefour Old",
        count=99,
        merged_into="mer_00000001",
    )

    agent, model = setup.make([("ListMerchants", {})], "تمام")
    assert agent.run("daily", "job", NOW) == "تمام"
    merchants = tool_results(model)[0]["merchants"]
    assert [m["id"] for m in merchants] == ["mer_00000001", "mer_00000003", "mer_00000002"]
    assert merchants[0] == {
        "id": "mer_00000001",
        "name": "Carrefour",
        "name_en": "Carrefour",
        "name_ar": "كارفور",
        "aliases": ["كارفور", "carrefour"],
        "store_type": "supermarket",
        "rule_mode": "mixed",
        "category": "أكل › بقالة",
        "count": 12,
        "last_date": "2026-10-15",
    }


def test_list_merchants_caps_at_100(setup):
    for idx in range(105):
        _seed_merchant(setup.store, f"mer_{idx:08x}", name=f"Shop {idx:03d}", count=idx)
    agent, model = setup.make([("ListMerchants", {})], "تمام")
    agent.run("daily", "job", NOW)
    merchants = tool_results(model)[0]["merchants"]
    assert len(merchants) == 100
    assert merchants[0]["count"] == 104


def test_query_transactions_filters_by_merchant_alias_and_formats_fields(setup):
    _seed_merchant(
        setup.store,
        "mer_aaaaaaaa",
        name="Carrefour",
        name_en="Carrefour",
        name_ar="كارفور",
        aliases=json.dumps(["كارفور", "carrefour"], ensure_ascii=False),
        count=4,
    )
    _seed_merchant(
        setup.store,
        "mer_old_aaaa",
        name="Carrefour Old",
        merged_into="mer_aaaaaaaa",
    )
    _seed_tx(
        setup.store,
        "tx1",
        1,
        10000,
        merchant="Carrefour",
        merchant_id="mer_aaaaaaaa",
        merchant_key="mer_aaaaaaaa",
    )
    _seed_tx(setup.store, "tx2", 2, 20000, merchant="كارفور")
    _seed_tx(setup.store, "tx3", 3, 30000, merchant="POS CARREFOUR")
    _seed_tx(setup.store, "tx4", 4, 40000, merchant_id="mer_old_aaaa")
    _seed_tx(setup.store, "tx5", 5, 50000, merchant="Seoudi", merchant_key="seoudi")

    query_calls = [
        (
            "QueryTransactions",
            {
                "month": None,
                "category": None,
                "note_contains": None,
                "kind": None,
                "merchant": needle,
            },
        )
        for needle in ("كارفور", "Carrefour", "mer_aaaaaaaa", "seoudi")
    ]
    agent, model = setup.make(query_calls, "تمام")
    agent.run("daily", "job", NOW)
    ar_res, en_res, id_res, uncat_res = tool_results(model)
    assert ar_res["count"] == 4
    assert en_res["count"] == 4
    assert id_res["count"] == 4
    assert uncat_res["count"] == 1
    assert uncat_res["entries"][0]["merchant"] == "Seoudi"
    assert "merchant_id" not in uncat_res["entries"][0]

    by_note = {entry["note"]: entry for entry in ar_res["entries"]}
    assert by_note["tx1"]["merchant"] == "Carrefour"
    assert by_note["tx1"]["merchant_id"] == "mer_aaaaaaaa"
    assert "merchant" not in format_entry(
        transaction_row(NOW, "tx0", date="2026-10-15", amount_pt=100, my_share_pt=100, kind="free"),
        {},
    )


def test_spending_by_merchant_groups_bilingual_variants(setup):
    _seed_merchant(
        setup.store,
        "mer_bbbbbbbb",
        name="Seoudi",
        name_en="Seoudi",
        name_ar="سعودي",
        aliases=json.dumps(["سعودي", "seoudi"], ensure_ascii=False),
    )
    _seed_tx(
        setup.store,
        "s1",
        1,
        15000,
        merchant="Seoudi",
        merchant_id="mer_bbbbbbbb",
        merchant_key="mer_bbbbbbbb",
    )
    _seed_tx(setup.store, "s2", 2, 25000, merchant="سعودي")
    _seed_tx(setup.store, "s3", 3, 5000, merchant="Cafe")

    agent, model = setup.make([("SpendingBy", {"group": "merchant", "month": "2026-10"})], "تمام")
    agent.run("daily", "job", NOW)
    groups = tool_results(model)[0]["groups"]
    assert groups == [
        {
            "id": "mer_bbbbbbbb",
            "name": "Seoudi",
            "name_en": "Seoudi",
            "name_ar": "سعودي",
            "total": fmt(40000),
            "count": 2,
        },
        {
            "id": "cafe",
            "name": "Cafe",
            "name_en": "",
            "name_ar": "",
            "total": fmt(5000),
            "count": 1,
        },
    ]


def test_add_and_edit_transaction_resolve_merchant(setup):
    _seed_merchant(
        setup.store,
        "mer_cccccccc",
        name="Carrefour",
        name_en="Carrefour",
        name_ar="كارفور",
        aliases=json.dumps(["كارفور", "carrefour"], ensure_ascii=False),
    )
    add_known = (
        "AddTransaction",
        {
            "amount": 120,
            "note": "مقاضي",
            "kind": "free",
            "category": "أكل › بقالة",
            "merchant": "كارفور",
            "reason": "طلب",
        },
    )
    add_new = (
        "AddTransaction",
        {
            "amount": 50,
            "note": "شاي",
            "kind": "free",
            "category": "أكل › مشروبات",
            "merchant": "Local Cafe",
            "reason": "طلب",
        },
    )
    agent, model = setup.make([add_known, add_new], "تمام")
    agent.run("daily", "job", NOW)
    known_id, new_id = (item["id"] for item in tool_results(model))

    known_row = setup.store.get("transactions", known_id)
    assert known_row["merchant"] == "Carrefour"
    assert known_row["merchant_key"] == "mer_cccccccc"
    assert known_row["merchant_id"] == "mer_cccccccc"

    new_row = setup.store.get("transactions", new_id)
    assert new_row["merchant"] == "Local Cafe"
    assert new_row["merchant_key"] == "localcafe"
    assert new_row["merchant_id"] == ""

    edit_set = (
        "EditTransaction",
        {"id": new_id, "merchant": "كارفور", "reason": "تعديل تاجر"},
    )
    edit_keep = ("EditTransaction", {"id": known_id, "note": "مقاضي بيت", "reason": "تعديل ملاحظة"})
    agent2, _ = setup.make([edit_set, edit_keep], "تمام")
    agent2.run("daily", "job", NOW)

    edited_row = setup.store.get("transactions", new_id)
    assert edited_row["merchant"] == "Carrefour"
    assert edited_row["merchant_key"] == "mer_cccccccc"
    assert edited_row["merchant_id"] == "mer_cccccccc"

    kept_row = setup.store.get("transactions", known_id)
    assert kept_row["merchant"] == "Carrefour"
    assert kept_row["merchant_id"] == "mer_cccccccc"

    edit_clear = ("EditTransaction", {"id": new_id, "merchant": "", "reason": "مسح تاجر"})
    agent3, _ = setup.make([edit_clear], "تمام")
    agent3.run("daily", "job", NOW)
    cleared_row = setup.store.get("transactions", new_id)
    assert cleared_row["merchant"] == ""
    assert cleared_row["merchant_key"] == ""
    assert cleared_row["merchant_id"] == ""
