"""Slice 9: Spoken purchases as v2 receipts and the price database."""

import gzip
import json

import openai.lib._parsing._completions as parsing
import pytest
from helpers import NOW, Bot, result
from pydantic import ValidationError
from test_web import Client

from falousi import parser
from falousi.capture.parser import Item, ParseResult, SpokenLine
from falousi.domain import policy, prices
from falousi.storage import export
from falousi.storage.store import PARTITIONS, TRANSACTION_DEFAULTS, time_key


def test_parser_accepts_spoken_lines_and_merchant_and_openai_strict_schema():
    parsed_total = ParseResult.model_validate(
        {
            "intent": "add",
            "items": [
                {
                    "amount": 400,
                    "note": "بقالة من دلتا",
                    "kind": "free",
                    "category": "أكل › بقالة",
                    "goal": None,
                    "merchant": "دلتا",
                    "lines": [
                        {"name": "لبن", "qty": None, "amount": None},
                        {"name": "عيش", "qty": None, "amount": None},
                        {"name": "بيض", "qty": None, "amount": None},
                    ],
                }
            ],
            "account": None,
            "to_account": None,
            "trade": None,
            "date_offset_days": 0,
            "confidence": "high",
        }
    )
    assert parsed_total.items[0].merchant == "دلتا"
    assert [ln.name for ln in parsed_total.items[0].lines] == ["لبن", "عيش", "بيض"]

    parsed_no_total = ParseResult.model_validate(
        {
            "intent": "add",
            "items": [
                {
                    "amount": None,
                    "note": "مشتريات من دلتا",
                    "kind": "free",
                    "category": "أكل › بقالة",
                    "goal": None,
                    "merchant": "دلتا",
                    "lines": [
                        {"name": "عيش", "qty": None, "amount": 20},
                        {"name": "لبن", "qty": None, "amount": 45},
                    ],
                }
            ],
            "account": None,
            "to_account": None,
            "trade": None,
            "date_offset_days": 0,
            "confidence": "high",
        }
    )
    assert parsed_no_total.items[0].amount is None
    assert parsed_no_total.items[0].lines[0].amount == 20

    # Amount=None without lines/note/merchant still fails validation
    with pytest.raises(ValidationError):
        ParseResult.model_validate(
            {
                "intent": "add",
                "items": [
                    {"amount": None, "note": "", "kind": "free", "category": "", "goal": None}
                ],
                "account": None,
                "to_account": None,
                "trade": None,
                "date_offset_days": 0,
                "confidence": "high",
            }
        )

    # Amount=None WITH a named note or merchant succeeds so fare/price lookup can resolve it
    parsed_no_amt = ParseResult.model_validate(
        {
            "intent": "add",
            "items": [
                {
                    "amount": None,
                    "note": "تاكسي للجامعة",
                    "kind": "free",
                    "category": "مواصلات › تاكسي",
                    "goal": None,
                }
            ],
            "account": None,
            "to_account": None,
            "trade": None,
            "date_offset_days": 0,
            "confidence": "medium",
        }
    )
    assert parsed_no_amt.items[0].amount is None

    assert parsing.type_to_response_format_param(ParseResult)["json_schema"]["strict"] is True
    assert (
        parsing.type_to_response_format_param(parser.UnitPriceEstimate)["json_schema"]["strict"]
        is True
    )


def test_prices_lookup_priority_order(store):
    # Tier 1: same item + same merchant (unit_pt when count < 3, median_pt when count >= 3)
    store.merge(
        "prices",
        prices.price_row_key("لبن", "دلتا"),
        {
            "item": "لبن",
            "item_key": "لبن",
            "merchant": "دلتا",
            "merchant_key": "دلتا",
            "unit_pt": 4800,
            "median_pt": 4500,
            "count": 2,
            "last_date": "2026-10-12",
            "source": "printed",
        },
    )
    est_calls = []

    def fake_est(name):
        est_calls.append(name)
        return 9900

    pt, src = prices.lookup(store, "لبن", "دلتا", estimate=fake_est)
    assert (pt, src) == (4800, "merchant_history") and not est_calls

    store.merge("prices", prices.price_row_key("لبن", "دلتا"), {"count": 3})
    pt, src = prices.lookup(store, "لبن", "دلتا", estimate=fake_est)
    assert (pt, src) == (4500, "merchant_history") and not est_calls

    # Tier 2: same item at any merchant (median of medians)
    store.merge(
        "prices",
        prices.price_row_key("بيض", "سعودي"),
        {
            "item": "بيض",
            "item_key": "بيض",
            "merchant": "سعودي",
            "merchant_key": "سعودي",
            "unit_pt": 15000,
            "median_pt": 14000,
            "count": 2,
            "source": "printed",
        },
    )
    store.merge(
        "prices",
        prices.price_row_key("بيض", "كارفور"),
        {
            "item": "بيض",
            "item_key": "بيض",
            "merchant": "كارفور",
            "merchant_key": "كارفور",
            "unit_pt": 17000,
            "median_pt": 16000,
            "count": 2,
            "source": "owner",
        },
    )
    pt, src = prices.lookup(store, "بيض", "دلتا", estimate=fake_est)
    assert (pt, src) == (15000, "any_merchant") and not est_calls

    # Tier 3: similar item at this merchant first, then any merchant
    store.merge(
        "prices",
        prices.price_row_key("زبادي يوناني", "دلتا"),
        {
            "item": "زبادي يوناني",
            "item_key": "زبادي يوناني",
            "merchant": "دلتا",
            "merchant_key": "دلتا",
            "unit_pt": 4200,
            "median_pt": 4000,
            "count": 4,
            "source": "printed",
        },
    )
    store.merge(
        "prices",
        prices.price_row_key("زبادي يوناني", "سعودي"),
        {
            "item": "زبادي يوناني",
            "item_key": "زبادي يوناني",
            "merchant": "سعودي",
            "merchant_key": "سعودي",
            "unit_pt": 5000,
            "median_pt": 5000,
            "count": 1,
            "source": "printed",
        },
    )
    pt, src = prices.lookup(store, "زبادي", "دلتا", estimate=fake_est)
    assert (pt, src) == (4000, "similar") and not est_calls

    pt, src = prices.lookup(store, "جبنة شيدر", "دلتا", estimate=fake_est)
    assert (pt, src) == (9900, "estimate") and est_calls == ["جبنة شيدر"]


def test_spoken_receipt_scaling_exact_sum_and_mismatch(store):
    store.merge(
        "merchants",
        "دلتا",
        {
            "name": "سوبر ماركت دلتا",
            "aliases": '["دلتا"]',
            "store_type": "بقالة",
            "category": "أكل › بقالة",
            "count": 1,
            "last_date": "2026-10-10",
        },
    )
    store.merge(
        "prices",
        prices.price_row_key("لبن", "دلتا"),
        {
            "item": "لبن",
            "item_key": "لبن",
            "merchant": "دلتا",
            "merchant_key": "دلتا",
            "unit_pt": 5000,
            "median_pt": 5000,
            "count": 1,
            "source": "printed",
        },
    )
    store.merge(
        "prices",
        prices.price_row_key("بيض", "دلتا"),
        {
            "item": "بيض",
            "item_key": "بيض",
            "merchant": "دلتا",
            "merchant_key": "دلتا",
            "unit_pt": 10000,
            "median_pt": 10000,
            "count": 1,
            "source": "printed",
        },
    )
    bot = Bot(store)
    bot.core._estimate_price = lambda name: 10000
    parsed = result(
        items=[
            Item(
                amount=400,
                note="لبن وعيش وبيض",
                kind="free",
                category="",
                goal=None,
                merchant="دلتا",
                lines=[
                    SpokenLine(name="عيش", qty=1, amount=100),  # real price: 10000
                    SpokenLine(name="لبن"),  # lookup: 5000 weight (1/3 of remaining 30000)
                    SpokenLine(name="بيض"),  # lookup: 10000 weight (2/3 of remaining 30000)
                ],
            )
        ]
    )
    bot.say("اشتريت عيش ب 100 ولبن وبيض من دلتا ب 400", parsed)
    [row] = bot.saved()
    assert row["amount_pt"] == 40000
    assert row["source"] == "text"
    rec = json.loads(row["receipt"])
    assert rec["v"] == 2 and rec["source"] == "text"
    assert rec["merchant"] == "سوبر ماركت دلتا"
    pts = [ln["pt"] for ln in rec["lines"]]
    assert sum(pts) == 40000
    assert pts[0] == 10000 and pts[1] == 10000 and pts[2] == 20000
    assert rec["lines"][0]["price_source"] == "owner"
    assert rec["lines"][1]["price_source"] == "merchant_history"

    # Real-price lines over stated total keep stated total, leave guessed null, and flag mismatch
    parsed_over = result(
        items=[
            Item(
                amount=100,
                note="لبن وعصير",
                kind="free",
                category="",
                goal=None,
                merchant="دلتا",
                lines=[
                    SpokenLine(name="عصير", qty=1, amount=150),
                    SpokenLine(name="لبن"),
                ],
            )
        ]
    )
    reply_over = bot.say("عصير 150 ولبن من دلتا كله 100", parsed_over)
    over_row = bot.saved()[0]
    assert over_row["amount_pt"] == 10000
    over_rec = json.loads(over_row["receipt"])
    assert over_rec["mismatch"] is True
    assert over_rec["lines"][1]["unit_pt"] is None and over_rec["lines"][1]["pt"] is None
    assert (
        "مجموع" in reply_over
        or "فرق" in reply_over
        or "أكبر" in reply_over
        or over_rec["stated_total_pt"] == 10000
    )

    # Editable through Web ReceiptEditor endpoint
    web = Client(store)
    patched = web.post(
        f"entries/{row['RowKey']}/receipt",
        {"merchant": rec["merchant"], "store_type": rec["store_type"], "lines": rec["lines"]},
        method="PATCH",
    )
    assert patched["entry"]["receipt"]["v"] == 2


def test_spoken_receipt_no_total_estimates_or_asks(store):
    bot = Bot(store)
    bot.core._estimate_price = lambda name: 4500 if "لبن" in name else None
    parsed_est = result(
        items=[
            Item(
                amount=None,
                note="عيش ولبن",
                kind="free",
                category="",
                goal=None,
                merchant="دلتا",
                lines=[
                    SpokenLine(name="عيش", amount=20),
                    SpokenLine(name="لبن"),
                ],
            )
        ]
    )
    reply = bot.say("عيش 20 ولبن من دلتا", parsed_est)
    [row] = bot.saved()
    assert row["amount_pt"] == 6500
    assert row["estimated"] is True
    assert "حوالي" in reply

    # No total and estimate returns None -> uses _ask flow
    parsed_unknown = result(
        items=[
            Item(
                amount=None,
                note="كاكاو",
                kind="free",
                category="",
                goal=None,
                merchant="دلتا",
                lines=[SpokenLine(name="كاكاو")],
            )
        ]
    )
    ask = bot.say("اشتريت كاكاو من دلتا", parsed_unknown)
    assert "صح؟" in ask and len(bot.saved()) == 1


def test_merchant_only_spoken_entry_note_and_category(store):
    store.merge(
        "merchants",
        "عمادالدين",
        {
            "name": "عماد الدين ماركت",
            "aliases": '["عمادالدين"]',
            "store_type": "بقالة",
            "category": "أكل › بقالة",
            "count": 2,
            "last_date": "2026-10-10",
        },
    )
    bot = Bot(store)
    parsed = result(
        items=[
            Item(
                amount=400,
                note="",
                kind="free",
                category="",
                goal=None,
                merchant="عماد الدين",
                lines=[],
            )
        ]
    )
    bot.say("اشتريت من عماد الدين ب400", parsed)
    [row] = bot.saved()
    assert row["amount_pt"] == 40000
    assert row["note"] == "بقالة - عماد الدين ماركت"
    assert row["category"] == "أكل › بقالة"
    assert row["merchant"] == "عماد الدين ماركت"
    rec = json.loads(row["receipt"])
    assert rec["v"] == 2 and rec["merchant"] == "عماد الدين ماركت"


def test_prices_learn_only_printed_or_owner_and_backfill_idempotent(store):
    assert "prices" in PARTITIONS
    # Guessed lines must NOT enter prices table
    guessed_rec = {
        "v": 2,
        "merchant": "دلتا",
        "lines": [
            {
                "id": "l1",
                "name": "شاي",
                "original": "شاي",
                "item_key": "شاي",
                "qty": 1,
                "unit_pt": 5000,
                "pt": 5000,
                "price_source": "estimate",
            },
            {
                "id": "l2",
                "name": "سكر",
                "original": "سكر",
                "item_key": "سكر",
                "qty": 1,
                "unit_pt": 3500,
                "pt": 3500,
                "price_source": "merchant_history",
            },
            {
                "id": "l3",
                "name": "زيت",
                "original": "زيت",
                "item_key": "زيت",
                "qty": 1,
                "unit_pt": 8000,
                "pt": 8000,
                "price_source": "any_merchant",
            },
            {
                "id": "l4",
                "name": "رز",
                "original": "رز",
                "item_key": "رز",
                "qty": 1,
                "unit_pt": 3000,
                "pt": 3000,
                "price_source": "similar",
            },
            {
                "id": "l5",
                "name": "ملح",
                "original": "ملح",
                "item_key": "ملح",
                "qty": 1,
                "unit_pt": 500,
                "pt": 500,
                "price_source": "owner",
            },
        ],
    }
    bot = Bot(store)
    learned = bot.core.learn_prices(guessed_rec, "2026-10-15", row_key="tx1")
    assert learned == 1
    assert len(store.rows("prices")) == 1
    assert store.rows("prices")[0]["item_key"] == "ملح"

    # Table-unsafe characters in item/merchant stripped cleanly
    unsafe_key = prices.price_row_key("شاي/اخضر#؟\\test", "م/ح#؟\\ل")
    assert all(ch not in unsafe_key for ch in "/\\#?")

    # Idempotent backfill across existing transactions
    tx_key = time_key(1_760_531_400_000, "bf1")
    store.merge(
        "transactions",
        tx_key,
        TRANSACTION_DEFAULTS
        | {
            "id": "bf1",
            "created_utc": NOW.isoformat(),
            "date": "2026-10-14",
            "amount_pt": 4200,
            "my_share_pt": 4200,
            "kind": "free",
            "note": "لبن",
            "source": "screenshot",
            "channel": "telegram",
            "account": "cash",
            "receipt": json.dumps(
                {
                    "merchant": "مترو/المعادي",
                    "lines": [{"name": "جهينة لبن", "item": "لبن", "pt": 4200}],
                    "total_pt": 4200,
                },
                ensure_ascii=False,
            ),
        },
    )
    first_counts = bot.core.backfill_prices_and_merchants()
    second_counts = bot.core.backfill_prices_and_merchants()
    assert first_counts["prices"] >= 1 and second_counts["prices"] >= 1
    p_row = next(r for r in store.rows("prices") if r["item_key"] == "لبن")
    assert p_row["count"] == 1
    m_row, amb = policy.match_merchant_v2("مترو/المعادي", store.rows("merchants"))
    assert m_row is not None and not amb and m_row["count"] == 1

    dumped = json.loads(gzip.decompress(export.dump(store)).decode())
    assert "prices" in dumped["tables"]


def test_round_trip_without_amount_uses_past_tx_history_and_confirms(store):
    from helpers import add

    bot = Bot(store)
    bot.say("تاكسي للجامعة ب45", add(45, "تاكسي للجامعة", category="مواصلات › تاكسي"))
    assert len(bot.saved()) == 1

    round_trip = result(
        items=[
            Item(
                amount=None,
                note="تاكسي للجامعة",
                kind="free",
                category="مواصلات › تاكسي",
                goal=None,
            ),
            Item(
                amount=None,
                note="تاكسي من الجامعة",
                kind="free",
                category="مواصلات › تاكسي",
                goal=None,
            ),
        ],
        confidence="medium",
    )
    ask = bot.say("تاكسي رايح جاي للجامعة", round_trip)
    assert "سمعت 2:" in ask
    assert "تاكسي للجامعة" in ask and "تاكسي من الجامعة" in ask
    assert "حوالي 45 ج" in ask and "المجموع: حوالي 90 ج" in ask
    assert len(bot.saved()) == 1

    confirm_reply = bot.say("أيوه")
    assert "سجلت 2:" in confirm_reply
    saved = bot.saved()
    assert len(saved) == 3
    trips = [r for r in saved if r.get("estimated")]
    assert [
        (r["note"], r["amount_pt"], r["estimated"]) for r in sorted(trips, key=lambda r: r["note"])
    ] == [
        ("تاكسي للجامعة", 4500, True),
        ("تاكسي من الجامعة", 4500, True),
    ]


def test_round_trip_without_history_caches_ai_estimate_and_allows_cancel(store):
    est_calls = []

    bot = Bot(store)
    bot.core._estimate_price = lambda name: est_calls.append(name) or 5500
    round_trip = result(
        items=[
            Item(
                amount=None,
                note="تاكسي للجامعة",
                kind="free",
                category="مواصلات › تاكسي",
                goal=None,
            ),
            Item(
                amount=None,
                note="تاكسي من الجامعة",
                kind="free",
                category="مواصلات › تاكسي",
                goal=None,
            ),
        ],
        confidence="medium",
    )
    ask = bot.say("تاكسي رايح جاي للجامعة", round_trip)
    assert est_calls == ["تاكسي للجامعة"]
    assert "حوالي 55 ج" in ask and "المجموع: حوالي 110 ج" in ask
    assert len(bot.saved()) == 0

    cancel = bot.say("لأ")
    assert "لغيت" in cancel and len(bot.saved()) == 0


def test_multi_item_note_saves_separate_transactions_and_matches_merchant(store):
    store.merge(
        "merchants",
        "كوستا",
        {
            "name": "كوستا",
            "aliases": '["كوستا"]',
            "store_type": "كافيه",
            "category": "أكل › قهوة",
            "rule_mode": "fixed",
            "count": 2,
        },
    )
    bot = Bot(store)
    multi = result(
        items=[
            Item(
                amount=40, note="تاكسي للجامعة", kind="free", category="مواصلات › تاكسي", goal=None
            ),
            Item(
                amount=50,
                note="قهوة من كوستا",
                kind="free",
                category="",
                goal=None,
                merchant="كوستا",
            ),
        ],
    )
    reply = bot.say("خدت تاكسي للجامعة ب40 وبعدين جبت قهوة من كوستا ب50", multi)
    assert "سجلت 2:" in reply
    saved = bot.saved()
    assert len(saved) == 2
    by_note = {r["note"]: r for r in saved}
    assert by_note["تاكسي للجامعة"]["amount_pt"] == 4000
    assert by_note["تاكسي للجامعة"]["category"] == "مواصلات › تاكسي"
    assert by_note["تاكسي للجامعة"]["merchant"] == ""
    assert by_note["قهوة من كوستا"]["amount_pt"] == 5000
    assert by_note["قهوة من كوستا"]["merchant"] == "كوستا"
    assert by_note["قهوة من كوستا"]["category"] == "أكل › قهوة"
    assert json.loads(by_note["قهوة من كوستا"]["receipt"])["merchant"] == "كوستا"
