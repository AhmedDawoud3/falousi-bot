"""Unit tests for deterministic memory rules and idempotent legacy migration."""

from __future__ import annotations

import json
import re
from hashlib import sha256

import pytest

import falousi.memory as memory_pkg
from falousi.memory.migrate import legacy_merchant_memories, merge_missing_legacy
from falousi.memory.rules import (
    AMOUNT_TOLERANCE_PT,
    TIME_WINDOWS,
    VALID_KINDS,
    MemoryMatch,
    day_type_of,
    evaluate_memory_rules,
    matches_amount,
    matches_time_window,
    new_memory_id,
    time_bucket,
)


def _merchants() -> list[dict]:
    return [
        {
            "RowKey": "mer_1111aaaa",
            "name": "Carrefour",
            "name_en": "Carrefour",
            "name_ar": "كارفور",
            "aliases": json.dumps(["carrefour", "كارفور", "poscarrefour"]),
        },
        {
            "RowKey": "mer_old00001",
            "name": "Carrefour Old",
            "merged_into": "mer_1111aaaa",
        },
        {
            "RowKey": "mer_2222bbbb",
            "name": "Orange",
            "name_en": "Orange",
            "name_ar": "اورنج",
            "aliases": json.dumps(["orange", "اورنج"]),
        },
    ]


def test_package_lazy_exports_and_constants():
    assert AMOUNT_TOLERANCE_PT == 200
    assert set(TIME_WINDOWS) == {"morning", "afternoon", "evening", "night"}
    assert VALID_KINDS == ("free", "fixed", "goal", "to_person", "from_person")
    assert memory_pkg.evaluate_memory_rules is evaluate_memory_rules
    assert memory_pkg.legacy_merchant_memories is legacy_merchant_memories
    with pytest.raises(AttributeError):
        _ = memory_pkg.nonexistent_symbol


def test_new_memory_id_format_and_uniqueness():
    first = new_memory_id()
    second = new_memory_id()
    assert re.fullmatch(r"mem_[0-9a-f]{8}", first)
    assert re.fullmatch(r"mem_[0-9a-f]{8}", second)
    assert first != second


@pytest.mark.parametrize(
    ("hhmm", "expected"),
    [
        ("05:00", "morning"),
        ("11:59", "morning"),
        ("12:00", "afternoon"),
        ("16:59", "afternoon"),
        ("17:00", "evening"),
        ("21:59", "evening"),
        ("22:00", "night"),
        ("23:59", "night"),
        ("00:00", "night"),
        ("04:59", "night"),
        ("09:15:30", "morning"),
        ("24:00", ""),
        ("12:60", ""),
        ("9:00", ""),
        ("", ""),
        ("invalid", ""),
    ],
)
def test_time_bucket(hhmm, expected):
    assert time_bucket(hhmm) == expected


@pytest.mark.parametrize(
    ("hhmm", "window", "expected"),
    [
        ("08:30", "morning", True),
        ("13:00", "morning", False),
        ("01:30", "night", True),
        ("22:00", "night", True),
        ("05:00", "night", False),
        ("09:30", "09:00-11:30", True),
        ("11:31", "09:00-11:30", False),
        ("23:15", "22:30-02:00", True),
        ("01:59", "22:30-02:00", True),
        ("02:01", "22:30-02:00", False),
        ("10:00", "unknown", False),
        ("10:00", "09:00-10:00-11:00", False),
        ("10:00", "25:00-26:00", False),
        ("bad", "morning", False),
    ],
)
def test_matches_time_window(hhmm, window, expected):
    assert matches_time_window(hhmm, window) is expected


@pytest.mark.parametrize(
    ("iso_date", "expected"),
    [
        ("2026-12-25", "weekend"),  # Friday
        ("2026-12-26", "weekend"),  # Saturday
        ("2026-12-27", "weekday"),  # Sunday
        ("2026-12-24", "weekday"),  # Thursday
        ("2026-12-21", "weekday"),  # Monday
        ("2026-12-25T14:30:00Z", "weekend"),
        ("2026-13-01", ""),
        ("not-a-date", ""),
        ("", ""),
    ],
)
def test_day_type_of_egypt_weekend(iso_date, expected):
    assert day_type_of(iso_date) == expected


@pytest.mark.parametrize(
    ("amount_pt", "min_pt", "max_pt", "expected"),
    [
        (10000, None, None, True),
        (0, None, None, True),
        (0, 10000, 10000, False),
        (0, 100, 100, False),
        (10000, 10000, 10000, True),
        (10200, 10000, 10000, True),
        (9800, 10000, 10000, True),
        (10201, 10000, 10000, False),
        (9799, 10000, 10000, False),
        (5000, 5000, None, True),
        (4999, 5000, None, False),
        (8000, None, 8000, True),
        (8001, None, 8000, False),
        (6000, 5000, 8000, True),
        (4999, 5000, 8000, False),
        (8001, 5000, 8000, False),
        (6000, 9000, 5000, False),
    ],
)
def test_matches_amount(amount_pt, min_pt, max_pt, expected):
    assert matches_amount(amount_pt, min_pt, max_pt) is expected


def test_evaluate_empty_disabled_no_condition_and_no_action_rules():
    entry = {"merchant": "Carrefour", "amount_pt": 5000, "note": "groceries"}
    assert evaluate_memory_rules(entry, [], _merchants()) is None
    rules = [
        {"RowKey": "r_off", "enabled": False, "merchant_id": "mer_1111aaaa", "set_note": "x"},
        {"RowKey": "r_nocond", "set_note": "x"},
        {"RowKey": "r_noact", "merchant_id": "mer_1111aaaa"},
        {"RowKey": "r_badkind", "merchant_id": "mer_1111aaaa", "set_kind": "invalid_kind"},
        {"RowKey": "r_sympat", "raw_payee_pattern": "***", "set_note": "x"},
    ]
    assert evaluate_memory_rules(entry, rules, _merchants()) is None


def test_evaluate_merchant_alias_and_merged_redirect():
    rules = [
        {
            "RowKey": "mem_car",
            "label": "Carrefour groceries",
            "merchant_id": "mer_old00001",
            "set_category_name": "Groceries",
            "set_kind": "free",
        }
    ]
    entry = {"merchant": "كارفور", "amount_pt": 15000}
    match = evaluate_memory_rules(entry, rules, _merchants())
    assert isinstance(match, MemoryMatch)
    assert match.rule_id == "mem_car"
    assert match.specificity == 40
    assert match.reason == "merchant"
    assert match.matched_conditions == ("merchant",)
    assert match.actions == {"category_name": "Groceries", "kind": "free"}


def test_evaluate_all_conditions_and_specificity_score():
    rules = [
        {
            "RowKey": "mem_full",
            "label": "Weekend Orange recharge",
            "merchant_id": "mer_2222bbbb",
            "raw_payee_pattern": "FAWRY*ORANGE",
            "min_amount_pt": 10000,
            "max_amount_pt": 10000,
            "keyword": "رصيد",
            "time_window": "evening",
            "day_type": "weekend",
            "account_id": "acc_cib",
            "priority": 3,
            "set_category_name": "Bills",
            "set_note": "Phone credit",
            "set_kind": "fixed",
            "set_person": "Ahmed",
            "set_merchant_id": "mer_2222bbbb",
            "set_merchant_name": "Orange",
            "set_category_id": "cat_bills",
        }
    ]
    entry = {
        "merchant": "اورنج",
        "raw_text": "POS Fawry*Orange EG",
        "note": "شحن رصيد",
        "amount_pt": 10150,
        "time": "19:30",
        "date": "2026-12-25",
        "account": "acc_cib",
    }
    match = evaluate_memory_rules(entry, rules, _merchants())
    assert match is not None
    # 40 + 35 + 20 + 30 + 10 + 5 + 5 = 145
    assert match.specificity == 145
    assert match.priority == 3
    assert match.matched_conditions == (
        "merchant",
        "raw_payee",
        "keyword",
        "amount",
        "time",
        "day",
        "account",
    )
    assert match.reason == "merchant + raw_payee + keyword + amount + time + day + account"
    assert match.actions["person"] == "Ahmed"
    assert match.actions["category_id"] == "cat_bills"


def test_evaluate_range_specificity_and_and_semantics():
    rules = [
        {
            "RowKey": "mem_range",
            "min_amount_pt": 5000,
            "max_amount_pt": 15000,
            "time_window": "morning",
            "set_note": "range",
        },
        {
            "RowKey": "mem_exact",
            "min_amount_pt": 10000,
            "max_amount_pt": 10000,
            "set_note": "exact",
        },
        {
            "RowKey": "mem_mismatch_day",
            "merchant_id": "mer_1111aaaa",
            "day_type": "weekend",
            "set_note": "never",
        },
    ]
    entry = {"merchant": "Carrefour", "amount_pt": 10000, "time": "08:00", "date": "2026-12-21"}
    match = evaluate_memory_rules(entry, rules, _merchants())
    assert match is not None
    assert match.rule_id == "mem_exact"
    assert match.specificity == 30

    entry_range_only = {"amount_pt": 12000, "time": "08:00", "date": "2026-12-21"}
    match_range = evaluate_memory_rules(entry_range_only, rules, _merchants())
    assert match_range is not None
    assert match_range.rule_id == "mem_range"
    assert match_range.specificity == 25  # 15 (range) + 10 (time)


def test_evaluate_tie_breaking_priority_then_rule_id():
    rules = [
        {"RowKey": "mem_b", "keyword": "coffee", "priority": 1, "set_note": "b"},
        {"RowKey": "mem_a", "keyword": "coffee", "priority": 5, "set_note": "a"},
        {"RowKey": "mem_c", "keyword": "coffee", "priority": 5, "set_note": "c"},
    ]
    entry = {"note": "morning coffee", "amount_pt": 5000}
    match = evaluate_memory_rules(entry, rules, _merchants())
    assert match is not None
    assert match.rule_id == "mem_a"
    assert match.actions == {"note": "a"}


def test_legacy_merchant_memories_deterministic_and_skips_merged():
    merchants = [
        {
            "RowKey": "mer_fix",
            "name": "Netflix",
            "rule_mode": "fixed",
            "category": "Subscriptions",
            "default_note": "Monthly plan",
            "default_kind": "fixed",
            "amount_rules": json.dumps(
                [
                    {"pt": 12000, "category": "Entertainment", "kind": "fixed", "note": "Basic"},
                    {"pt": 20000, "category": "", "kind": "bad", "note": ""},
                ]
            ),
        },
        {
            "RowKey": "mer_merged",
            "name": "Old Shop",
            "merged_into": "mer_fix",
            "rule_mode": "fixed",
            "category": "Food",
        },
        {
            "RowKey": "mer_auto",
            "name": "Random Store",
            "rule_mode": "auto",
            "category": "Misc",
            "amount_rules": [{"pt": 550, "category": "Snacks", "kind": "free", "note": "Tea"}],
        },
        {
            "RowKey": "",
            "name": "Missing Key",
            "rule_mode": "fixed",
            "category": "Misc",
        },
    ]
    migrated = legacy_merchant_memories(merchants)
    expected_fixed = "mem_leg_" + sha256(b"mer_fix:fixed").hexdigest()[:8]
    expected_amt1 = "mem_leg_" + sha256(b"mer_fix:amt:12000").hexdigest()[:8]
    expected_amt2 = "mem_leg_" + sha256(b"mer_auto:amt:550").hexdigest()[:8]

    assert [r["RowKey"] for r in migrated] == [expected_fixed, expected_amt1, expected_amt2]
    assert migrated[0]["origin"] == "migrated"
    assert migrated[0]["merchant_id"] == "mer_fix"
    assert migrated[0]["set_category_name"] == "Subscriptions"
    assert migrated[0]["set_note"] == "Monthly plan"
    assert migrated[0]["set_kind"] == "fixed"
    assert migrated[0]["label"] == "Netflix"

    assert migrated[1]["min_amount_pt"] == 12000
    assert migrated[1]["max_amount_pt"] == 12000
    assert migrated[1]["label"] == "Netflix · 120 EGP"

    assert migrated[2]["label"] == "Random Store · 5.5 EGP"
    assert migrated[2]["set_category_name"] == "Snacks"


def test_merge_missing_legacy_is_idempotent_and_deduplicates():
    merchants = [
        {
            "RowKey": "mer_dup",
            "name": "Cafe",
            "rule_mode": "fixed",
            "category": "Coffee",
            "amount_rules": [
                {"pt": 6000, "category": "Coffee", "kind": "free", "note": "Latte"},
                {"pt": 6000, "category": "Coffee", "kind": "free", "note": "Latte"},
            ],
        }
    ]
    first_batch = merge_missing_legacy([], merchants)
    assert len(first_batch) == 2
    second_batch = merge_missing_legacy(first_batch, merchants)
    assert second_batch == []
    partial_batch = merge_missing_legacy([first_batch[0]], merchants)
    assert [r["RowKey"] for r in partial_batch] == [first_batch[1]["RowKey"]]
