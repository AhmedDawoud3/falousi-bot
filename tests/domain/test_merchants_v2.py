"""Tests for bilingual canonical merchant identity, alias indexing, and duplicate clustering."""

from __future__ import annotations

import json

import pytest

from falousi.domain import merchant_identity as mi


def test_new_merchant_id_and_canonical_check():
    mid = mi.new_merchant_id()
    assert mid.startswith("mer_")
    assert len(mid) == 12
    assert mi.is_canonical_id(mid) is True
    assert mi.is_canonical_id("amazon") is False
    assert mi.is_canonical_id("امازون") is False
    assert mi.is_canonical_id("mer_bad") is False


def test_merchant_display_name_prefers_requested_language():
    row = {"RowKey": "mer_12345678", "name": "Amazon", "name_en": "Amazon", "name_ar": "أمازون"}
    assert mi.merchant_display_name(row, "ar") == "أمازون"
    assert mi.merchant_display_name(row, "en") == "Amazon"
    assert mi.merchant_display_name({"name": "DealApp"}, "ar") == "DealApp"
    assert mi.merchant_display_name({"name": "أمازون"}, "en") == "أمازون"
    assert mi.merchant_display_name(None, "ar") == ""


def test_is_raw_bank_label_detects_card_and_gateway_strings():
    assert mi.is_raw_bank_label("AHMED GAMIL MOHAMED GHAMRY ABDELK") is True
    assert mi.is_raw_bank_label("FAWRY*ALNOUR MARKET") is True
    assert mi.is_raw_bank_label("PAYMOB*COZY CAFE 1234") is True
    assert mi.is_raw_bank_label("INSTAPAY*OMAR ALI") is True
    assert mi.is_raw_bank_label("POS 44123 CARREFOUR MAADI") is True
    assert mi.is_raw_bank_label("قهوة مع أحمد") is False
    assert mi.is_raw_bank_label("Amazon order") is False
    assert mi.is_raw_bank_label("Iced Latte") is False
    assert mi.is_raw_bank_label("") is False


def test_build_alias_index_maps_keys_names_aliases_and_merged_into():
    canon = {
        "RowKey": "mer_aaaa1111",
        "name": "Amazon",
        "name_en": "Amazon",
        "name_ar": "أمازون",
        "aliases": json.dumps(["امازون", "amzn"], ensure_ascii=False),
        "count": 5,
    }
    legacy_redirect = {
        "RowKey": "امازون",
        "name": "امازون",
        "merged_into": "mer_aaaa1111",
    }
    idx = mi.build_alias_index([canon, legacy_redirect])
    assert idx["mer_aaaa1111"]["RowKey"] == "mer_aaaa1111"
    assert idx["amazon"]["RowKey"] == "mer_aaaa1111"
    assert idx["امازون"]["RowKey"] == "mer_aaaa1111"
    assert idx["amzn"]["RowKey"] == "mer_aaaa1111"


def test_match_merchant_v2_resolves_cross_script_aliases_and_fuzzy():
    merchants = [
        {
            "RowKey": "mer_11111111",
            "name": "Amazon",
            "name_en": "Amazon",
            "name_ar": "أمازون",
            "aliases": json.dumps(["امازون", "amzn"], ensure_ascii=False),
            "count": 8,
        },
        {
            "RowKey": "mer_22222222",
            "name": "كارفور المعادي",
            "name_ar": "كارفور المعادي",
            "aliases": "[]",
            "count": 3,
        },
        {
            "RowKey": "mer_33333333",
            "name": "كارفور التجمع",
            "name_ar": "كارفور التجمع",
            "aliases": "[]",
            "count": 3,
        },
    ]
    hit, amb = mi.match_merchant_v2("mer_11111111", merchants)
    assert hit and hit["RowKey"] == "mer_11111111" and amb is False

    hit_ar, amb_ar = mi.match_merchant_v2("امازون", merchants)
    assert hit_ar and hit_ar["RowKey"] == "mer_11111111" and amb_ar is False

    hit_en, amb_en = mi.match_merchant_v2("FAWRY*AMAZON", merchants)
    assert hit_en and hit_en["RowKey"] == "mer_11111111" and amb_en is False

    amb_hit, is_amb = mi.match_merchant_v2("كارفور", merchants)
    assert amb_hit is None and is_amb is True

    miss, miss_amb = mi.match_merchant_v2("صيدلية العزبي", merchants)
    assert miss is None and miss_amb is False


def test_detect_duplicate_clusters_groups_shared_alias_or_fuzzy_pairs():
    merchants = [
        {
            "RowKey": "mer_11111111",
            "name": "Amazon",
            "name_en": "Amazon",
            "name_ar": "أمازون",
            "aliases": json.dumps(["امازون"], ensure_ascii=False),
            "count": 10,
        },
        {
            "RowKey": "امازون",
            "name": "امازون",
            "aliases": "[]",
            "count": 2,
        },
        {
            "RowKey": "delta",
            "name": "Delta Market",
            "aliases": "[]",
            "count": 4,
        },
        {
            "RowKey": "deltamarkets",
            "name": "Delta Markets",
            "aliases": "[]",
            "count": 1,
        },
        {
            "RowKey": "starbucks",
            "name": "Starbucks",
            "aliases": "[]",
            "count": 7,
        },
    ]
    clusters = mi.detect_duplicate_clusters(merchants)
    assert len(clusters) == 2
    by_target = {c["target"]["RowKey"]: [s["RowKey"] for s in c["sources"]] for c in clusters}
    assert by_target["mer_11111111"] == ["امازون"]
    assert by_target["delta"] == ["deltamarkets"]


def test_ensure_bilingual_fields_normalizes_legacy_row():
    ar_row = {"RowKey": "امازون", "name": "امازون", "aliases": "[]"}
    patched_ar = mi.ensure_bilingual_fields(ar_row)
    assert patched_ar["name_ar"] == "امازون"
    assert patched_ar["name_en"] == ""
    assert "امازون" in patched_ar["aliases"]

    en_row = {"RowKey": "amazon", "name": "Amazon", "aliases": json.dumps(["amzn"])}
    patched_en = mi.ensure_bilingual_fields(en_row)
    assert patched_en["name_en"] == "Amazon"
    assert patched_en["name_ar"] == ""
    assert "amazon" in patched_en["aliases"] and "amzn" in patched_en["aliases"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", False),
        ("قهوة", False),
        ("FAWRY*TEST", True),
        ("PAYMOB*COFFEE HOUSE", True),
        ("GEIDEA*SHOP 123", True),
        ("MPGS*AIRLINES", True),
        ("INSTAPAY*AHMED ALI", True),
        ("POS 9981 CARREFOUR", True),
        ("MOHAMED AHMED HASSAN IBRAHIM", True),
        ("Ahmed Mohamed", False),
        ("Amazon", False),
        ("Netflix subscription", False),
        ("شراء أونلاين", False),
        ("ABCD", False),
        ("AB CD EF GH", True),
    ],
)
def test_parametrized_is_raw_bank_label(text: str, expected: bool):
    assert mi.is_raw_bank_label(text) is expected


@pytest.mark.parametrize("name", ["Amazon", "أمازون", "DealApp", "كارفور المعادي", "Café 101"])
def test_parametrized_canonical_display_never_empty_when_named(name: str):
    row = {"name": name}
    assert mi.merchant_display_name(row, "ar") == name
    assert mi.merchant_display_name(row, "en") == name
