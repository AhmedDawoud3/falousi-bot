"""Lending, splits and other people's money: cash, the free number and each person's balance must all agree."""

from datetime import UTC, datetime

import pytest
from helpers import add, item, result

from falousi.domain import policy

MOM = "ماما"
AHMED = "أحمد"


def other(person, amount, paid=False):
    return {"person": person, "amount": amount, "paid": paid}


def to_person(amount, person, note=""):
    return item(amount, note, "to_person") | {"person": person}


def from_person(amount, person, note=""):
    return item(amount, note, "from_person") | {"person": person}


def purchase(amount, note, others=(), paid_by=None):
    return item(amount, note) | {"others": list(others), "paid_by": paid_by}


def confirm(bot, text, *items, intent="add"):
    assert "صح؟" in bot.say(text, result(intent, items))
    return bot.say("أيوه")


def state(bot):
    """(cash in all accounts, used from the free number, each person's balance) in pounds."""
    rows = bot.saved()
    cash = sum(policy.account_balances(bot.store.rows("accounts"), rows).values()) / 100
    used = sum(policy.my_share(row) for row in rows if row["kind"] == "free") / 100
    people = {key: pt / 100 for key, pt in policy.person_balances(rows).items() if pt}
    return cash, used, people


def test_lending_moves_cash_but_not_the_free_number(bot):
    reply = confirm(bot, "سلفت أحمد 500", to_person(500, AHMED, "سلفة"), intent="person")
    assert reply == "تمام. سجلت:\n• ادّيت أحمد 500 ج\nعند أحمد 500 ج ليك."
    assert state(bot) == (-500, 0, {"احمد": 500})


def test_repayment_clears_a_loan(bot):
    confirm(bot, "سلفت", to_person(500, AHMED), intent="person")
    assert "عند أحمد 300 ج ليك." in confirm(bot, "رجعلي", from_person(200, AHMED), intent="person")
    assert "خالصين إنت وأحمد." in confirm(bot, "رجعلي", from_person(300, AHMED), intent="person")
    assert state(bot) == (0, 0, {})


def test_borrowing_then_repaying(bot):
    assert "عليك 1,000 ج لـ أحمد." in confirm(
        bot, "استلفت", from_person(1000, AHMED), intent="person"
    )
    assert state(bot) == (1000, 0, {"احمد": -1000})
    confirm(bot, "رجعت", to_person(1000, AHMED), intent="person")
    assert state(bot) == (0, 0, {})


def test_family_money_for_groceries_then_topping_it_up(bot):
    confirm(bot, "ماما إديتني", from_person(1000, MOM, "فلوس البقالة"), intent="person")
    assert state(bot) == (1000, 0, {MOM: -1000})
    reply = confirm(bot, "بقالة", purchase(1200, "بقالة", [other(MOM, 1000, True)]))
    assert "• 1,200 ج: بقالة (نصيبك 200 ج، ماما 1,000 ج)" in reply
    assert "فاضل 7,800 ج من 8,000 ج." in reply
    assert "خالصين إنت وماما." in reply
    assert state(bot) == (-200, 200, {})


def test_their_money_counts_even_if_they_handed_it_over_in_the_same_message(bot):
    reply = confirm(bot, "صاحبي إداني", purchase(250, "أكل", [other("صاحبي", 100, True)]))
    assert "فاضل 7,850 ج من 8,000 ج." in reply
    assert state(bot) == (-150, 150, {})
    assert len(bot.saved()) == 2


def test_their_part_is_only_topped_up_beyond_what_i_already_hold(bot):
    confirm(bot, "ماما إديتني", from_person(300, MOM), intent="person")
    confirm(bot, "بقالة", purchase(1200, "بقالة", [other(MOM, 1000, True)]))
    assert state(bot) == (-200, 200, {})
    assert sorted(row["amount_pt"] for row in bot.saved() if row["kind"] == "from_person") == [
        30000,
        70000,
    ]


def test_paying_for_a_friend_who_owes_their_part(bot):
    assert "عند أحمد 200 ج ليك." in confirm(bot, "أكل", purchase(300, "أكل", [other(AHMED, 200)]))
    assert state(bot) == (-300, 100, {"احمد": 200})


def test_splitting_between_three(bot):
    confirm(bot, "قسمنا", purchase(300, "أكل", [other(AHMED, 100), other("محمد", 100)]))
    assert state(bot) == (-300, 100, {"احمد": 100, "محمد": 100})


def test_someone_else_paid_for_me(bot):
    reply = confirm(bot, "أحمد دفعلي", purchase(100, "أكل", paid_by=AHMED))
    assert "(دفعهم أحمد، وعليك ترجعهم)" in reply
    assert "عليك 100 ج لـ أحمد." in reply
    assert state(bot) == (0, 100, {"احمد": -100})
    assert "فاضل 7,900 ج" in bot.command("/month").text


def test_several_steps_in_one_message(bot):
    steps = [
        from_person(500, MOM),
        purchase(300, "خضار", [other(MOM, 300, True)]),
        to_person(200, MOM),
    ]
    assert "خالصين إنت وماما." in confirm(bot, "ماما إديتني", *steps, intent="person")
    assert state(bot) == (0, 0, {})


def test_a_bought_thing_with_borrowed_money_is_my_own_spending(bot):
    confirm(bot, "سلفني", from_person(300, AHMED), purchase(300, "دوا"), intent="person")
    assert state(bot) == (0, 300, {"احمد": -300})


def test_people_entries_always_ask_even_when_small(bot):
    assert "صح؟" in bot.say("سلفت", result("person", [to_person(5, AHMED)]))
    assert not bot.saved()


def test_person_kind_with_no_person_is_refused(bot):
    assert bot.say("سلفت", result("person", [item(50, "", "to_person")])) == (
        "مفهمتش التقسيمة. قولها تاني بالمبالغ وأسماء الناس."
    )


def test_their_parts_cannot_exceed_the_price(bot):
    assert "مفهمتش" in bot.say("أكل", result("add", [purchase(100, "أكل", [other(AHMED, 200)])]))
    assert not bot.pending()


def test_a_number_cannot_replace_a_split_while_it_waits(bot):
    bot.say("أكل", result("add", [purchase(300, "أكل", [other(AHMED, 200)])]))
    assert "نصيبك 100 ج" in bot.say("400", add(400, note="", confidence="low"))
    assert bot.pending()
    assert bot.say("لأ").startswith("لغيت")
    assert state(bot) == (0, 0, {})


def test_digit_mismatch_on_a_part_still_shows_it(bot):
    assert "أحمد 200 ج" in bot.say(
        "أكل 300 وأحمد 100", result("add", [purchase(300, "أكل", [other(AHMED, 200)])])
    )


def test_undo_removes_every_row_of_a_compound_message(bot):
    confirm(bot, "صاحبي", purchase(250, "أكل", [other("صاحبي", 100, True)]))
    assert bot.command("/undo").text == "مسحت: 250 ج على «أكل»."
    assert state(bot) == (0, 0, {})
    assert not bot.saved()


def test_undo_keeps_single_items_separate(bot):
    bot.say("سندوتش", result(items=[item(15, "سندوتش"), item(5, "ميه")]))
    bot.command("/undo")
    assert [row["note"] for row in bot.saved()] == ["سندوتش"]


def test_correcting_a_split_keeps_their_part(bot):
    confirm(bot, "أكل", purchase(300, "أكل", [other(AHMED, 200)]))
    bot.say("لا غلط", result("correct_last", [item(350)]))
    assert state(bot) == (-350, 150, {"احمد": 200})


def test_correcting_a_loan_changes_the_balance(bot):
    confirm(bot, "سلفت", to_person(500, AHMED), intent="person")
    bot.say("لا غلط", result("correct_last", [item(600)]))
    assert state(bot) == (-600, 0, {"احمد": 600})


def test_correcting_when_someone_else_paid(bot):
    confirm(bot, "دفعلي", purchase(100, "أكل", paid_by=AHMED))
    bot.say("لا غلط", result("correct_last", [item(120)]))
    assert state(bot) == (0, 120, {"احمد": -120})


def test_correction_below_their_part_is_refused(bot):
    confirm(bot, "أكل", purchase(300, "أكل", [other(AHMED, 200)]))
    assert "مفهمتش" in bot.say("لا غلط", result("correct_last", [item(100)]))
    assert state(bot) == (-300, 100, {"احمد": 200})


def test_people_command(bot):
    assert bot.command("/people").text == "مفيش فلوس بينك وبين حد."
    confirm(bot, "سلفت", to_person(500, AHMED), intent="person")
    confirm(bot, "ماما", from_person(1000, MOM), intent="person")
    assert (
        bot.command("/people").text
        == "الفلوس بينك وبين الناس:\n• عند أحمد 500 ج ليك.\n• عليك 1,000 ج لـ ماما."
    )


def test_spelling_variants_stay_one_person_and_reach_the_parser(bot, store):
    confirm(bot, "سلفت", to_person(500, "أحمد"), intent="person")
    confirm(bot, "رجعلي", from_person(500, "احمد"), intent="person")
    assert [row["name"] for row in store.rows("people")] == ["أحمد"]
    assert state(bot) == (0, 0, {})
    bot.say("أي حاجة")
    assert bot.labels["people"] == ["أحمد"]


def test_balance_check_counts_money_held_for_others(bot):
    confirm(bot, "ماما", from_person(1000, MOM), intent="person")
    assert bot.say("معايا", result("balance_check", [item(1000)])) == "مظبوط. معاك 1,000 ج."


def test_alerts_use_my_share_only(bot):
    bot.command("/budget 1000")
    reply = confirm(bot, "أكل", purchase(900, "أكل", [other(AHMED, 600)]))
    assert "فاضل 700 ج من 1,000 ج." in reply
    assert "صرفت 80%" not in reply
    assert "صرفت 80%" in confirm(bot, "أكل", purchase(1500, "أكل", [other(AHMED, 1000)]))


def test_entry_dated_last_month_with_a_split(bot):
    first = datetime(2026, 11, 1, 10, tzinfo=UTC)
    assert "صح؟" in bot.say(
        "امبارح", result("add", [purchase(300, "أكل", [other(AHMED, 200)])], offset=-1), at=first
    )
    assert "(اتسجل على الشهر اللي فات.)" in bot.say("أيوه", at=first)
    assert "صرفت 0 ج" in bot.command("/month", at=first).text


def test_csv_shows_my_share_and_people(bot):
    confirm(bot, "أكل", purchase(300, "أكل", [other(AHMED, 200)]))
    document = bot.command("/export").document.decode("utf-8-sig")
    assert ",300.00,أكل," in document
    assert ",100.00,احمد:200.00" in document


@pytest.mark.parametrize(
    "steps, cash, used",
    [
        ([to_person(100, AHMED)], -100, 0),
        ([from_person(100, AHMED)], 100, 0),
        ([purchase(100, "x", [other(AHMED, 40)])], -100, 60),
        ([purchase(100, "x", [other(AHMED, 40, True)])], -60, 60),
        ([purchase(100, "x", [other(AHMED, 100)])], -100, 0),
        ([purchase(100, "x", paid_by=AHMED)], 0, 100),
    ],
)
def test_every_shape_keeps_the_books_balanced(bot, steps, cash, used):
    """Cash moved, plus what people owe me, minus what I owe, always equals minus my spending."""
    confirm(bot, "x", *steps, intent="person")
    got_cash, got_used, people = state(bot)
    assert (got_cash, got_used) == (cash, used)
    assert got_cash + sum(people.values()) == -got_used
