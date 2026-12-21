"""Slice 8: Merchants memory, normalization, silent matching, and ambiguity flow."""

import gzip
import json

from helpers import NOW, Bot, add
from test_receipts import receipt
from test_web import Client

from falousi import telegram
from falousi.capture.readers import ReceiptLine
from falousi.domain import policy
from falousi.storage import export
from falousi.storage.store import PARTITIONS


def test_merchant_key_normalizes_arabic_and_english_variants():
    expected_ar = policy.merchant_key("عماد الدين ماركت")
    assert expected_ar == policy.merchant_key("سوبر ماركت عماد الدّين")
    assert expected_ar == policy.merchant_key("عمـاد الديـن")
    assert expected_ar == policy.merchant_key("عماد الدين")

    assert policy.merchant_key("Delta Supermarket") == "delta"
    assert policy.merchant_key("El-Delta Market") == "delta"
    assert policy.merchant_key("el delta") == "delta"

    assert policy.merchant_key("ألبان البركة") == policy.merchant_key("البان البركه")
    assert policy.merchant_key("شركة المصرى") == policy.merchant_key("شركه المصري")

    unsafe = policy.merchant_key("A/B\\C#D?E\n")
    assert all(ch not in unsafe for ch in "/\\#?\n")


def test_matching_variants_aliases_and_unknown(store):
    merchants = [
        {
            "RowKey": "عمادالدين",
            "name": "عماد الدين ماركت",
            "aliases": json.dumps(["emadeldin"], ensure_ascii=False),
            "store_type": "بقالة",
            "category": "أكل › بقالة",
            "count": 4,
            "last_date": "2026-10-10",
        },
        {
            "RowKey": "دلتا",
            "name": "سوبر ماركت دلتا",
            "aliases": json.dumps(["delta"], ensure_ascii=False),
            "store_type": "سوبرماركت",
            "category": "أكل › بقالة",
            "count": 2,
            "last_date": "2026-10-12",
        },
    ]

    hit1, amb1 = policy.match_merchant("سوبر ماركت عماد الدّين", merchants)
    assert hit1["RowKey"] == "عمادالدين" and amb1 is False

    hit2, amb2 = policy.match_merchant("Emad El-Din Market", merchants)
    assert hit2["RowKey"] == "عمادالدين" and amb2 is False

    hit3, amb3 = policy.match_merchant("الدلتا", merchants)
    assert hit3["RowKey"] == "دلتا" and amb3 is False

    hit4, amb4 = policy.match_merchant("دلتا المعادي", merchants)
    assert hit4["RowKey"] == "دلتا" and amb4 is False

    merchants2 = [
        {"RowKey": "اولادرجب", "name": "أولاد رجب", "aliases": "[]", "count": 5},
    ]
    hit5, amb5 = policy.match_merchant("ولاد رجب", merchants2)
    assert hit5["RowKey"] == "اولادرجب" and amb5 is False

    miss, amb_miss = policy.match_merchant("صيدلية العزبي", merchants)
    assert miss is None and amb_miss is False


def test_ambiguous_pair_returns_ambiguous_and_uses_ask_flow(store):
    merchants = [
        {
            "RowKey": "كارفورالمعادي",
            "name": "كارفور المعادي",
            "aliases": "[]",
            "store_type": "سوبرماركت",
            "category": "أكل › بقالة",
            "count": 3,
            "last_date": "2026-10-10",
        },
        {
            "RowKey": "كارفورالتجمع",
            "name": "كارفور التجمع",
            "aliases": "[]",
            "store_type": "سوبرماركت",
            "category": "أكل › بقالة",
            "count": 3,
            "last_date": "2026-10-11",
        },
    ]
    row, ambiguous = policy.match_merchant("كارفور", merchants)
    assert row is None and ambiguous is True

    for m in merchants:
        store.merge("merchants", m["RowKey"], {k: v for k, v in m.items() if k != "RowKey"})

    bot = Bot(store)
    ask = bot.say("كارفور 400", add(400, "كارفور"))
    assert "قصدك" in ask and "كارفور المعادي" in ask and "كارفور التجمع" in ask
    assert not bot.saved()

    reply = bot.say("كارفور المعادي")
    assert "سجلت 400" in reply and "كارفور المعادي" in reply
    [saved] = bot.saved()
    assert saved["merchant"] == "كارفور المعادي"
    assert saved["merchant_key"] == "كارفورالمعادي"
    assert saved["category"] == "أكل › بقالة"


def test_matched_merchant_applies_canonical_fields_adds_alias_and_shows_match_reply(store):
    store.merge(
        "merchants",
        "عمادالدين",
        {
            "name": "عماد الدين ماركت",
            "aliases": json.dumps(["عمادالدين"], ensure_ascii=False),
            "store_type": "بقالة",
            "category": "أكل › بقالة",
            "count": 2,
            "last_date": "2026-10-10",
        },
    )
    bot = Bot(store)
    reply = bot.say("اماد الدين 400", add(400, "اماد الدين"))
    assert "سجلت 400" in reply and "عماد الدين ماركت" in reply and "(بقالة)" in reply

    [saved] = bot.saved()
    assert saved["merchant"] == "عماد الدين ماركت"
    assert saved["merchant_key"] == "عمادالدين"
    assert saved["category"] == "أكل › بقالة"

    updated_m = store.get("merchants", "عمادالدين")
    aliases = json.loads(updated_m["aliases"])
    assert policy.merchant_key("اماد الدين") in aliases
    assert updated_m["count"] == 3

    # Web capture returns reply, entry, undo; home lists known merchants
    web = Client(store)
    web.bot.scripted = add(400, "عماد الدين")
    res = web.post("message", {"id": "w1", "text": "عماد الدين 400"})
    assert "سجلت 400" in res["reply"] and "عماد الدين ماركت" in res["reply"]
    assert res["entry"]["merchant"] == "عماد الدين ماركت"
    assert res["undo"]["run_id"]
    home = web.get("home")
    assert "عماد الدين ماركت" in home["merchants"]

    # Telegram attaches inline undo button on matched merchant save
    sent = []

    class Tg:
        def call(self, method, **params):
            sent.append((method, params))
            return {"message_id": 99}

    bot.scripted = add(400, "عماد الدين")
    telegram.handle_update(
        {"message": {"message_id": 88, "chat": {"id": 7}, "text": "عماد الدين 400"}},
        bot.core,
        Tg(),
        None,
        7,
        NOW,
    )
    assert any(p.get("reply_markup") for m, p in sent if m == "sendMessage")


def test_unknown_merchant_creates_new_row_and_backup_covers_merchants(store):
    assert "merchants" in PARTITIONS
    bot = Bot(store)
    r = receipt(
        receipt_amount=200,
        receipt_note="جورميه",
        receipt_merchant="جورميه مصر",
        receipt_store_type="بقالة",
        receipt_lines=[ReceiptLine(name="جبنة", amount=200)],
        receipt_vat=0,
        receipt_service=0,
        receipt_category="أكل › بقالة",
    )
    bot.core.handle_screenshot(r, "telegram", "u1", NOW)
    key = policy.merchant_key("جورميه مصر")
    row, amb = policy.match_merchant_v2("جورميه مصر", store.rows("merchants"))
    assert row is not None and amb is False
    assert policy.is_canonical_id(row["RowKey"])
    assert row["name"] == "جورميه مصر"
    assert row["name_ar"] == "جورميه مصر"
    assert row["store_type"] == "بقالة"
    assert row["category"] == "أكل › بقالة"
    assert row["count"] == 1
    assert key in json.loads(row["aliases"])

    # Export covers merchants
    dumped = json.loads(gzip.decompress(export.dump(store)).decode())
    assert row["RowKey"] in {m["RowKey"] for m in dumped["tables"]["merchants"]}
