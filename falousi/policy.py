"""Pure rules: no storage, no model, no port (SPEC sections 5 and 7)."""

import re

from falousi.money import to_pt

DIACRITICS = re.compile(r"[ً-ْٰـ]")
ALEF_FORMS = str.maketrans("أإآٱ", "اااا")
EASTERN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")
NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)(?:\s*(?:جنيه|جنية|ج)?\s*و\s*(نص|ربع))?")
FRACTIONS_PT = {"نص": 50, "ربع": 25}
CONFIRM_WORDS = {"ايوه", "اه", "صح", "تمام", "ok"}
CANCEL_WORDS = {"لا"}
AMOUNT = re.compile(r"\d[\d,]*(?:\.\d{1,2})?")


def normalize(text):
    """Strip punctuation and diacritics, unify alef and final ha/ta marbuta forms."""
    text = DIACRITICS.sub("", text).lower().translate(ALEF_FORMS)
    text = re.sub(r"[^\w\s]", "", text)
    return " ".join(re.sub(r"ة\b", "ه", text).split())


def confirmation_word(text):
    word = normalize(text)
    return "yes" if word in CONFIRM_WORDS else "no" if word in CANCEL_WORDS else None


def parse_amount(text):
    """A typed amount in piasters, or None."""
    text = text.translate(EASTERN_DIGITS).strip()
    return to_pt(text.replace(",", "")) if AMOUNT.fullmatch(text) else None


def digit_amounts(text):
    """Every amount the digits in the text could mean, allowing a following «ونص» or «وربع»."""
    amounts = set()
    for digits, fraction in NUMBER.findall(text.translate(EASTERN_DIGITS)):
        amount = to_pt(digits.replace(",", ""))
        amounts.add(amount)
        if fraction:
            amounts.add(amount + FRACTIONS_PT[fraction])
    return amounts


def amounts_match_digits(text, amounts_pt):
    """With no digits in the text there is nothing to compare against."""
    written = digit_amounts(text)
    return not written or all(amount in written for amount in amounts_pt)


def budget_alert(used_pt, budget_pt, sent80, sent100):
    """Which alert this save fires, if any. Crossing both fires only 100."""
    if sent100:
        return None
    if used_pt >= budget_pt:
        return 100
    return 80 if not sent80 and used_pt * 5 >= budget_pt * 4 else None


def account_balances(accounts, transactions):
    """Opening balance + income - spending +- transfers, for non-deleted rows."""
    balances = {account["RowKey"]: account.get("opening_balance_pt", 0) for account in accounts}
    for row in transactions:
        if row["kind"] == "income":
            balances[row["account"]] += row["amount_pt"]
        else:
            balances[row["account"]] -= row["amount_pt"]
            if row["kind"] == "transfer":
                balances[row["to_account"]] += row["amount_pt"]
    return balances
