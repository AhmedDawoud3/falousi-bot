"""Splitting a bill: code works out each person's part (by items with VAT and service shared in proportion, by stated
amounts, or equally) and what each owes after what they paid at the counter."""

import pytest

from falousi.domain import policy

ME = policy.ME
# Items 300 + 500 + 200 = 1,000, VAT 140, service 140: total 1,280.
RECEIPT = {
    "lines": [
        {"name": "برجر", "pt": 30000},
        {"name": "بيتزا", "pt": 50000},
        {"name": "سلطة", "pt": 20000},
    ],
    "vat_pt": 14000,
    "service_pt": 14000,
    "total_pt": 128000,
}


def test_by_items_shares_vat_and_service_in_proportion():
    parts = policy.split_parts(
        128000,
        RECEIPT,
        "items",
        [{"person": "عمر", "lines": [0]}, {"person": "سارة", "lines": [2]}],
    )
    assert parts == {"عمر": 38400, "سارة": 25600, ME: 64000}  # unassigned lines are mine
    assert sum(parts.values()) == 128000


def test_by_items_without_extras_others_pay_only_their_items():
    parts = policy.split_parts(
        128000, RECEIPT, "items", [{"person": "عمر", "lines": [0]}], include_extras=False
    )
    assert parts == {"عمر": 30000, ME: 98000}


def test_by_stated_amounts_the_rest_is_mine():
    assert policy.split_parts(
        128000, RECEIPT, "amounts", [{"person": "عمر", "amount_pt": 40000}]
    ) == {"عمر": 40000, ME: 88000}
    with pytest.raises(ValueError):
        policy.split_parts(128000, RECEIPT, "amounts", [{"person": "عمر", "amount_pt": 130000}])


def test_equal_split_leaves_the_odd_piasters_on_me():
    parts = policy.split_parts(100000, None, "equal", [{"person": "عمر"}, {"person": "سارة"}])
    assert parts == {"عمر": 33333, "سارة": 33333, ME: 33334}


def test_lines_need_a_receipt_and_must_exist():
    with pytest.raises(ValueError):
        policy.split_parts(128000, None, "items", [{"person": "عمر", "lines": [0]}])
    with pytest.raises(ValueError):
        policy.split_parts(128000, RECEIPT, "items", [{"person": "عمر", "lines": [7]}])
    with pytest.raises(ValueError):
        policy.split_parts(
            128000,
            RECEIPT,
            "items",
            [{"person": "عمر", "lines": [0]}, {"person": "سارة", "lines": [0]}],
        )


def test_what_each_owes_after_what_they_paid():
    parts = {"عمر": 38400, ME: 89600}
    # I paid it all: Omar owes me his part.
    assert policy.split_balances(parts, {ME: 128000}) == (128000, 89600, {"عمر": 38400})
    # Omar paid it all: nothing left my account, and I owe him my part.
    assert policy.split_balances(parts, {"عمر": 128000}) == (0, 89600, {"عمر": -89600})
    # Each paid part at the counter.
    assert policy.split_balances(parts, {ME: 100000, "عمر": 28000}) == (
        100000,
        89600,
        {"عمر": 10400},
    )
    with pytest.raises(ValueError):
        policy.split_balances(parts, {ME: 100000})  # payments must make the total
