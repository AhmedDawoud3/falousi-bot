"""Slice 25: unit-aware (kg / pcs / each) price recording and lookups."""

import json
from datetime import timedelta

from helpers import NOW, Bot, result

from falousi import policy, prices
from falousi.capture.parser import Item, SpokenLine


def test_infer_and_record_units_for_kg_pcs_and_each(store):
    bot = Bot(store)
    parsed = result(
        items=[
            Item(
                amount=None,
                note="مشتريات دلتا",
                kind="free",
                category="",
                goal=None,
                merchant="دلتا",
                lines=[
                    SpokenLine(name="جبنة رومي", qty=0.5, amount=200),  # -> 400 EGP/kg
                    SpokenLine(name="تونة", qty=2, amount=120),        # -> 60 EGP/pcs
                    SpokenLine(name="عيش", qty=None, amount=20),       # -> 20 EGP/each
                ],
            )
        ]
    )
    bot.say("نص كيلو جبنة رومي ب200 و2 تونة ب120 وعيش ب20 من دلتا", parsed)
    [row] = bot.saved()
    rec = json.loads(row["receipt"])
    lines = rec["lines"]
    assert [(ln["unit"], ln["unit_pt"]) for ln in lines] == [
        ("kg", 40_000),
        ("pcs", 6_000),
        ("each", 2_000),
    ]

    # Round-trip through receipt_v2 preserves "each" even though v2 defaults qty to 1
    round_trip = policy.receipt_v2(rec)
    assert [ln["unit"] for ln in round_trip["lines"]] == ["kg", "pcs", "each"]

    by_key = {r["item_key"]: r for r in store.rows("prices")}
    k_cheese = policy.table_key(policy.normalize("جبنة رومي"))
    k_tuna = policy.table_key(policy.normalize("تونة"))
    k_bread = policy.table_key(policy.normalize("عيش"))
    assert by_key[k_cheese]["unit"] == "kg" and by_key[k_cheese]["unit_pt"] == 40_000
    assert by_key[k_tuna]["unit"] == "pcs" and by_key[k_tuna]["unit_pt"] == 6_000
    assert by_key[k_bread]["unit"] == "each" and by_key[k_bread]["unit_pt"] == 2_000


def test_lookup_skips_mismatched_unit_and_falls_back_to_next_tier(store):
    # At "دلتا", "جبنة رومي" was only priced per kg (400 EGP/kg).
    # At generic merchant "_", "جبنة رومي" was bought pre-packed with unit="each" (45 EGP).
    bot = Bot(store)
    kg_rec = {
        "v": 2,
        "merchant": "دلتا",
        "lines": [
            {
                "id": "l1",
                "name": "جبنة رومي",
                "qty": 0.5,
                "unit": "kg",
                "unit_pt": 40_000,
                "pt": 20_000,
                "price_source": "owner",
            }
        ],
    }
    each_rec = {
        "v": 2,
        "merchant": "",
        "lines": [
            {
                "id": "l1",
                "name": "جبنة رومي",
                "qty": None,
                "unit_pt": 4_500,
                "pt": 4_500,
                "price_source": "owner",
            }
        ],
    }
    assert bot.core.learn_prices(kg_rec, "2026-10-14", row_key="tx_kg") == 1
    assert bot.core.learn_prices(each_rec, "2026-10-14", row_key="tx_each") == 1

    # Asking for "each" at "دلتا" skips Delta's "kg" row and falls back to "_" "each" (any_merchant)
    est_calls = []
    pt, src = prices.lookup(
        store,
        "جبنة رومي",
        merchant_key="دلتا",
        display_name="جبنة رومي",
        unit="each",
        estimate=lambda n: (est_calls.append(n), 9_900)[1],
    )
    assert (pt, src) == (4_500, "any_merchant")
    assert not est_calls

    # Asking for "pcs" skips both "kg" and "each" and falls back to estimate (never returning 40_000)
    pt_pcs, src_pcs = prices.lookup(
        store,
        "جبنة رومي",
        merchant_key="دلتا",
        display_name="جبنة رومي",
        unit="pcs",
        estimate=lambda n: 9_900,
    )
    assert (pt_pcs, src_pcs) == (9_900, "estimate")

    # Both units can coexist for the same merchant without overwriting each other
    each_delta = {
        "v": 2,
        "merchant": "دلتا",
        "lines": [
            {
                "id": "l1",
                "name": "جبنة رومي",
                "qty": None,
                "unit_pt": 5_000,
                "pt": 5_000,
                "price_source": "printed",
            }
        ],
    }
    bot.core.learn_prices(each_delta, "2026-10-15", row_key="tx_each_delta")
    assert prices.lookup(store, "جبنة رومي", "دلتا", unit="kg")[:2] == (40_000, "merchant_history")
    assert prices.lookup(store, "جبنة رومي", "دلتا", unit="each")[:2] == (5_000, "merchant_history")


def test_spoken_receipt_uses_unit_for_kg_estimate_vs_each_fallback(store):
    bot = Bot(store)
    bot.core.learn_prices(
        {
            "v": 2,
            "merchant": "دلتا",
            "lines": [
                {
                    "id": "l1",
                    "name": "جبنة رومي",
                    "qty": 0.5,
                    "unit": "kg",
                    "unit_pt": 40_000,
                    "pt": 20_000,
                    "price_source": "owner",
                }
            ],
        },
        "2026-10-14",
        row_key="tx_hist_kg",
    )
    bot.core._estimate_price = lambda _name: 6_000

    # Quarter kilo uses kg history (400 EGP/kg -> 100 EGP)
    parsed_kg = result(
        items=[
            Item(
                amount=None,
                note="جبنة رومي",
                kind="free",
                category="",
                goal=None,
                merchant="دلتا",
                lines=[SpokenLine(name="جبنة رومي", qty=0.25)],
            )
        ]
    )
    bot.say("ربع كيلو جبنة رومي من دلتا", parsed_kg, at=NOW)
    [kg_row] = bot.saved()
    assert kg_row["amount_pt"] == 10_000

    # No qty ("each") at the same merchant does NOT get 400 EGP per kilo
    parsed_each = result(
        items=[
            Item(
                amount=None,
                note="جبنة رومي",
                kind="free",
                category="",
                goal=None,
                merchant="دلتا",
                lines=[SpokenLine(name="جبنة رومي", qty=None)],
            )
        ]
    )
    bot.say("جبنة رومي من دلتا", parsed_each, at=NOW + timedelta(minutes=1))
    each_row = bot.saved()[0]  # reverse-chronological newest row
    assert each_row["amount_pt"] == 6_000
