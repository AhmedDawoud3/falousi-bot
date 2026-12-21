"""Slice 5: Smart merchant/payee rules (fixed vs per-amount), gateway prefix stripping, and cross-script aliasing."""

import json

from helpers import Bot, add
from test_web import Client

from falousi.domain import policy


def test_gateway_prefix_stripping_in_merchant_key():
    assert policy.merchant_key("FAWRY*ALNOUR MARKET") == policy.merchant_key("AlNour Market")
    assert policy.merchant_key("PAYMOB*COZY CAFE") == policy.merchant_key("Cozy Cafe")
    assert policy.merchant_key("GEIDEA*BOOK STORE") == policy.merchant_key("Book Store")
    assert policy.merchant_key("MPGS*TRANSIT HUB") == policy.merchant_key("Transit Hub")
    assert policy.merchant_key("INSTAPAY*COACH A") == policy.merchant_key("Coach A")
    # Standalone gateway name never collapses to empty string.
    assert policy.merchant_key("Fawry") == "fawry"


def test_resolve_merchant_defaults_fixed_variable_and_auto():
    fixed_row = {
        "RowKey": "alnour",
        "name": "AlNour Market",
        "category": "أكل › بقالة",
        "default_kind": "free",
        "default_note": "بقالة النور",
        "rule_mode": "fixed",
        "count": 1,
    }
    assert policy.resolve_merchant_defaults(fixed_row, 41800) == (
        "أكل › بقالة",
        "free",
        "بقالة النور",
    )
    assert policy.resolve_merchant_defaults(fixed_row, 9500) == (
        "أكل › بقالة",
        "free",
        "بقالة النور",
    )

    variable_row = {
        "RowKey": "dealapp",
        "name": "DealApp",
        "category": "أكل › مطاعم",
        "default_kind": "free",
        "rule_mode": "variable",
        "count": 5,
        "amount_rules": json.dumps(
            [{"pt": 8600, "category": "أكل › قهوة", "kind": "free", "note": "قهوة"}],
            ensure_ascii=False,
        ),
    }
    assert policy.resolve_merchant_defaults(variable_row, 8600) == ("أكل › قهوة", "free", "قهوة")
    assert policy.resolve_merchant_defaults(variable_row, 8500) == ("أكل › قهوة", "free", "قهوة")
    assert policy.resolve_merchant_defaults(variable_row, 14000) == ("", "", "")

    auto_consistent = {
        "RowKey": "coacha",
        "name": "Coach A",
        "category": "صحة › جيم",
        "default_kind": "fixed",
        "default_note": "اشتراك الجيم",
        "rule_mode": "auto",
        "count": 2,
    }
    assert policy.resolve_merchant_defaults(auto_consistent, 40000) == (
        "صحة › جيم",
        "fixed",
        "اشتراك الجيم",
    )

    auto_conflicted = {
        "RowKey": "dealapp",
        "name": "DealApp",
        "category": "أكل › قهوة",
        "rule_mode": "auto",
        "count": 4,
        "category_counts": json.dumps({"أكل › قهوة": 2, "أكل › مطاعم": 2}, ensure_ascii=False),
    }
    assert policy.resolve_merchant_defaults(auto_conflicted, 14000) == ("", "", "")


def test_cross_script_alias_resolution_persists_zero_dollar_alias(store):
    store.merge(
        "merchants",
        "اسواقالنور",
        {
            "name": "أسواق النور",
            "aliases": "[]",
            "store_type": "بقالة",
            "category": "أكل › بقالة",
            "rule_mode": "fixed",
            "count": 3,
        },
    )

    calls = []

    def fake_alias(spoken, known):
        calls.append((spoken, [k["key"] for k in known]))
        return {"merchant_key": "اسواقالنور", "confidence": "high"}

    bot = Bot(store)
    bot.core._match_merchant_alias = fake_alias

    # First occurrence uses AI alias matcher and learns normalized Latin alias.
    reply1 = bot.say("FAWRY*ASWAQ ALNOUR 418", add(418, "FAWRY*ASWAQ ALNOUR"))
    assert "أسواق النور" in reply1
    assert len(calls) == 1
    saved = bot.saved()[-1]
    assert saved["merchant_key"] == "اسواقالنور"
    assert saved["category"] == "أكل › بقالة"
    row = store.get("merchants", "اسواقالنور")
    assert "aswaqalnour" in json.loads(row["aliases"])

    # Second occurrence matches deterministically at $0 with zero AI alias calls.
    reply2 = bot.say("FAWRY*ASWAQ ALNOUR 210", add(210, "FAWRY*ASWAQ ALNOUR"))
    assert "أسواق النور" in reply2
    assert len(calls) == 1


def test_merchants_api_and_entry_rule_learning(store):
    web = Client(store)
    created = web.post(
        "entries", {"amount": 86, "note": "قهوة", "merchant": "DealApp", "category": "أكل › قهوة"}
    )
    eid = created["entry"]["id"]

    # Mark entry with amount-specific rule on Save.
    updated = web.post(
        f"entries/{eid}",
        {
            "amount": 86,
            "note": "قهوة",
            "merchant": "DealApp",
            "category": "أكل › قهوة",
            "merchant_rule": "amount",
        },
        method="PATCH",
    )
    assert updated["ok"] is True

    listing = web.get("merchants")
    deal = next(m for m in listing["merchants"] if "dealapp" in m["aliases"])
    deal_key = deal["key"]
    assert policy.is_canonical_id(deal_key)
    assert deal["rule_mode"] == "variable"
    assert len(deal["amount_rules"]) == 1
    assert deal["amount_rules"][0]["pt"] == 8600
    assert deal["amount_rules"][0]["category"] == "أكل › قهوة"

    # Patch merchant rule_mode and defaults via Settings API.
    patched = web.post(
        f"merchants/{deal_key}",
        {
            "rule_mode": "fixed",
            "default_kind": "free",
            "default_note": "قهوة",
            "aliases": ["DealApp"],
        },
        method="PATCH",
    )
    assert patched["ok"] is True
    assert patched["merchant"]["rule_mode"] == "fixed"

    # Delete amount rule by index.
    resp = web.call("DELETE", f"/api/merchants/{deal_key}/amount-rules/0")
    assert resp.status == 200
    after = web.get("merchants")
    deal_after = next(m for m in after["merchants"] if m["key"] == deal_key)
    assert deal_after["amount_rules"] == []
