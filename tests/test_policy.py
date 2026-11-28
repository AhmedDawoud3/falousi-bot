import pytest

from falousi.domain.policy import (
    account_balances,
    amounts_match_digits,
    budget_alert,
    confirmation_word,
    digit_amounts,
    normalize,
    parse_amount,
)


@pytest.mark.parametrize(
    "word",
    [
        "أيوه",
        "ايوه",
        "أيوة",
        "أيوه.",
        "آه",
        "اه",
        "أه",
        "صح",
        "صح!",
        "تمام",
        "تمام.",
        "OK",
        "ok",
        "❤️",
        "❤",
        "👍",
        "👍🏽",
        "🔥",
        "✅",
        "🎉",
        "🫶",
        "❤️🔥",
        "1️⃣",
        "❤️!",
        "أيوه ❤️",
    ],
)
def test_confirm_words(word):
    assert confirmation_word(word) == "yes"


@pytest.mark.parametrize("word", ["لا", "لأ", "لأ.", "لا!", "لا ❤️"])
def test_cancel_words(word):
    assert confirmation_word(word) == "no"


@pytest.mark.parametrize(
    "text",
    [
        "أيوه قهوة بخمسين",
        "لا غلط خمسة وسبعين",
        "لا ألفين",
        "قهوة",
        "",
        "   ",
        "صح كده",
        "?",
        "...",
        "-",
        "$",
        "+",
        "50",
        "قهوة ☕",
        "2300 👍",
    ],
)
def test_longer_messages_are_not_answers(text):
    assert confirmation_word(text) is None


def test_normalize_strips_diacritics_and_unifies_forms():
    assert normalize("  أَيُّوة،  يا  عم! ") == "ايوه يا عم"
    assert normalize("بنزين/سولار") == "بنزينسولار"
    assert normalize("قهوة") == normalize("قهوه")
    assert normalize("") == ""


@pytest.mark.parametrize(
    "text, amount",
    [("8000", 800000), ("8,000", 800000), ("٨٠٠٠", 800000), ("12.5", 1250), (" 50 ", 5000)],
)
def test_parse_amount(text, amount):
    assert parse_amount(text) == amount


@pytest.mark.parametrize("text", ["", "abc", "-5", "1.234", "8000 جنيه", "1e5"])
def test_parse_amount_rejects(text):
    assert parse_amount(text) is None


def test_digit_amounts():
    assert digit_amounts("قهوة بخمسين") == set()
    assert digit_amounts("قهوة 50 جنيه") == {5000}
    assert digit_amounts("2,300.") == {230000}
    assert digit_amounts("٤٥ جنيه") == {4500}
    assert digit_amounts("50 و 15") == {5000, 1500}


def test_digits_followed_by_a_fraction_word():
    assert 550 in digit_amounts("شاي 5 جنيه ونص")
    assert 125 in digit_amounts("1 جنيه وربع")
    assert 550 in digit_amounts("5 ونص")


@pytest.mark.parametrize(
    "text, amounts, matches",
    [
        ("قهوة بخمسين", [5000], True),
        ("قهوة 50", [5000], True),
        ("قهوة 50", [6000], False),
        ("قهوة 50 وسندوتش 15", [5000, 1500], True),
        ("قهوة 50 وسندوتش بخمستاشر", [5000, 1500], False),
        ("شاي 5 جنيه ونص", [550], True),
        ("لا غلط، آآ 75.", [7500], True),
        ("أي حاجة 50", [], True),
    ],
)
def test_amounts_must_match_written_digits(text, amounts, matches):
    assert amounts_match_digits(text, amounts) is matches


@pytest.mark.parametrize(
    "used, sent80, sent100, fired",
    [
        (6399, False, False, None),
        (6400, False, False, 80),
        (6400, True, False, None),
        (7999, False, False, 80),
        (8000, False, False, 100),
        (9000, False, False, 100),
        (9000, True, False, 100),
        (9000, True, True, None),
        (9000, False, True, None),
    ],
)
def test_budget_alert(used, sent80, sent100, fired):
    assert budget_alert(used, 8000, sent80, sent100) == fired


def test_account_balances():
    accounts = [{"RowKey": "cash", "opening_balance_pt": 1000}, {"RowKey": "bank"}]
    rows = [
        {"kind": "income", "account": "bank", "amount_pt": 500},
        {"kind": "free", "account": "cash", "amount_pt": 100},
        {"kind": "fixed", "account": "cash", "amount_pt": 50},
        {"kind": "goal", "account": "bank", "amount_pt": 20},
        {"kind": "transfer", "account": "bank", "to_account": "cash", "amount_pt": 30},
    ]
    assert account_balances(accounts, rows) == {"cash": 880, "bank": 450}
