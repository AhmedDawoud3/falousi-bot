"""What-if: code works out what one change does to money now, the monthly saving, a year out, runway and goals."""

import pytest

from falousi import planner

MONEY = {"cash_pt": 50_000_00, "investments_pt": 20_000_00, "people_pt": 0, "total_pt": 70_000_00}
PLAN = {
    "income_pt": 30_000_00,
    "free_pt": 10_000_00,
    "fixed_pt": 8_000_00,
}  # saving 12,000 a month, spend 18,000
GOALS = [
    {"id": "g1", "name": "عربية", "priority": 1, "left_pt": 60_000_00, "monthly_pt": 6_000_00},
    {"id": "g2", "name": "سفر", "priority": 2, "left_pt": 12_000_00, "monthly_pt": 4_000_00},
]


def run(kind, amount_pt):
    return planner.what_if(kind, amount_pt, MONEY, PLAN, GOALS, "2026-11")


def test_nothing_changed_is_the_baseline():
    view = run("purchase", 0)
    assert view["before"] == view["after"]
    before = view["before"]
    assert (before["cash_pt"], before["monthly_saving_pt"], before["in_12_months_pt"]) == (
        50_000_00,
        12_000_00,
        50_000_00 + 12 * 12_000_00,
    )
    assert before["runway_months"] == 50_000_00 // 18_000_00
    assert [goal["ready_month"] for goal in before["goals"]] == ["2027-09", "2027-02"]


def test_a_purchase_comes_out_of_cash_now():
    after = run("purchase", 30_000_00)["after"]
    assert after["cash_pt"] == 20_000_00
    assert after["in_12_months_pt"] == 20_000_00 + 12 * 12_000_00
    assert after["runway_months"] == 1
    assert after["short_by_pt"] == 0
    assert run("purchase", 80_000_00)["after"]["short_by_pt"] == 30_000_00


def test_a_recurring_cost_eats_the_saving_and_slows_goals():
    after = run("recurring_cost", 4_000_00)["after"]
    assert after["monthly_saving_pt"] == 8_000_00
    assert after["runway_months"] == 50_000_00 // 22_000_00
    # 10,000 of goal money a month no longer fits in 8,000: each goal gets 80% of its share.
    assert [goal["monthly_pt"] for goal in after["goals"]] == [4_800_00, 3_200_00]
    assert [goal["ready_month"] for goal in after["goals"]] == ["2027-12", "2027-03"]
    assert after["goals_fit"] is False


def test_a_negative_recurring_cost_is_a_saving():
    assert run("recurring_cost", -2_000_00)["after"]["monthly_saving_pt"] == 14_000_00


def test_less_income_can_stop_the_goals():
    after = run("income_change", -15_000_00)["after"]
    assert after["monthly_saving_pt"] == -3_000_00
    assert [goal["ready_month"] for goal in after["goals"]] == [None, None]
    assert after["in_12_months_pt"] == 50_000_00 - 36_000_00


def test_selling_investments_moves_value_into_cash():
    after = run("sell_investments", 5_000_00)["after"]
    assert (after["cash_pt"], after["investments_pt"]) == (55_000_00, 15_000_00)
    with pytest.raises(ValueError):
        run("sell_investments", 25_000_00)  # more than is invested


def test_with_nothing_spent_there_is_no_runway_figure():
    view = planner.what_if(
        "purchase", 0, MONEY, {"income_pt": 0, "free_pt": 0, "fixed_pt": 0}, [], "2026-11"
    )
    assert view["before"]["runway_months"] is None and view["before"]["goals_fit"] is True
