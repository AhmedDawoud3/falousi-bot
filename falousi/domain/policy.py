"""Pure rules: no storage, no model, no port (SPEC sections 5 and 7)."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Any

from falousi.domain.balances import (
    account_balances,
    corrected_fields,
    display_amount,
    free_delta,
    my_share,
    person_balances,
    person_formula_breakdown,
    shares_of,
)
from falousi.domain.examples import (
    CATEGORY_DEPTH,
    CATEGORY_MAX,
    CATEGORY_PART,
    CATEGORY_SEP,
    CATEGORY_SPLIT,
    EXAMPLE_PART,
    EXAMPLES_MAX,
    HABIT_MIN,
    LEARN_KINDS,
    NOT_EXAMPLE,
    category_key,
    category_leaves,
    category_parts,
    category_path,
    clean_example,
    habit_line,
    habits,
    in_category,
    lesson_line,
    relevant_examples,
    stored_parts,
)
from falousi.domain.merchant_identity import (
    CANONICAL_ID_RE,
    build_alias_index,
    detect_duplicate_clusters,
    ensure_bilingual_fields,
    is_canonical_id,
    is_raw_bank_label,
    match_merchant_v2,
    merchant_display_name,
    new_merchant_id,
)
from falousi.domain.money import to_pt
from falousi.domain.receipts import (
    ME,
    RECEIPT_DAYS_BACK,
    _parts_by_items,
    line_pt,
    missing_prices,
    receipt_date,
    receipt_fields,
    receipt_note,
    receipt_total,
    receipt_v2,
    reconcile_spoken_lines,
    split_balances,
    split_parts,
)
from falousi.domain.sms_rules import (
    ALEF_FORMS,
    AMOUNT_RULE_TOLERANCE_PT,
    DIACRITICS,
    EASTERN_DIGITS,
    MERCHANT_RULE_MODES,
    SMS_MARKERS,
    SMS_MAX_AGE_DAYS,
    SMS_MIN_CHARS,
    looks_like_money_sms,
    looks_like_sms,
    match_merchant,
    merchant_aliases,
    merchant_amount_rules,
    merchant_candidates,
    merchant_key,
    normalize,
    reimbursement_candidates,
    resolve_explicit_merchant_rule,
    resolve_merchant_defaults,
    sms_date,
    sms_match_candidates,
    stated_date,
    table_key,
    upsert_amount_rule,
)

__all__ = [
    "ALEF_FORMS",
    "AMOUNT",
    "AMOUNT_RULE_TOLERANCE_PT",
    "CANCEL_WORDS",
    "CANONICAL_ID_RE",
    "CATEGORY_DEPTH",
    "CATEGORY_MAX",
    "CATEGORY_PART",
    "CATEGORY_SEP",
    "CATEGORY_SPLIT",
    "CONFIRM_WORDS",
    "DIACRITICS",
    "DUPLICATE_MINUTES",
    "EASTERN_DIGITS",
    "EXAMPLES_MAX",
    "EXAMPLE_PART",
    "FRACTIONS_PT",
    "HABIT_MIN",
    "LEARN_KINDS",
    "MAX_STORED_PT",
    "ME",
    "MERCHANT_RULE_MODES",
    "NOT_EXAMPLE",
    "NUMBER",
    "RECEIPT_DAYS_BACK",
    "SMS_MARKERS",
    "SMS_MAX_AGE_DAYS",
    "SMS_MIN_CHARS",
    "UNUSUAL_HISTORY",
    "UNUSUAL_TIMES",
    "_parts_by_items",
    "account_balances",
    "amounts_match_digits",
    "budget_alert",
    "build_alias_index",
    "category_key",
    "category_leaves",
    "category_parts",
    "category_path",
    "clean_example",
    "confirmation_word",
    "corrected_fields",
    "detect_duplicate_clusters",
    "digit_amounts",
    "display_amount",
    "ensure_bilingual_fields",
    "entry_flags",
    "free_delta",
    "habit_line",
    "habits",
    "in_category",
    "is_canonical_id",
    "is_raw_bank_label",
    "lesson_line",
    "line_pt",
    "looks_like_money_sms",
    "looks_like_sms",
    "match_merchant",
    "match_merchant_v2",
    "merchant_aliases",
    "merchant_amount_rules",
    "merchant_candidates",
    "merchant_display_name",
    "merchant_key",
    "missing_prices",
    "my_share",
    "new_item",
    "new_merchant_id",
    "normalize",
    "parse_amount",
    "person_balances",
    "person_formula_breakdown",
    "receipt_date",
    "receipt_fields",
    "receipt_note",
    "receipt_total",
    "receipt_v2",
    "reconcile_spoken_lines",
    "reimbursement_candidates",
    "relevant_examples",
    "resolve_explicit_merchant_rule",
    "resolve_merchant_defaults",
    "shares_of",
    "sms_date",
    "sms_match_candidates",
    "split_balances",
    "split_parts",
    "stated_date",
    "stored_parts",
    "table_key",
    "upsert_amount_rule",
    "within_a_fifth",
]


def new_item(amount_pt: int, note: str, kind: str, **fields: Any) -> dict[str, Any]:
    """One item of an entry waiting to be saved, with every field set."""
    defaults: dict[str, Any] = {
        "category": "",
        "goal_id": "",
        "goal": "",
        "person": "",
        "paid_by": "",
        "others": [],
    }
    return {"amount_pt": amount_pt, "note": note, "kind": kind} | defaults | fields


NUMBER = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)(?:\s*(?:جنيه|جنية|ج|egp|le|pounds|pound)?\s*و\s*(نص|ربع))?",
    re.IGNORECASE,
)
FRACTIONS_PT = {"نص": 50, "ربع": 25}
CONFIRM_WORDS = {"ايوه", "اه", "صح", "تمام", "ok", "yes", "y", "sure", "confirm", "yeah", "yep"}
CANCEL_WORDS = {"لا", "no", "n", "cancel", "nope"}
AMOUNT = re.compile(r"\d[\d,]*(?:\.\d{1,2})?")
MAX_STORED_PT = 2_000_000_000  # table integers are 32-bit


def _is_emoji_only(text: str) -> bool:
    """True when text contains at least one emoji and no letters, standalone numbers, or symbols."""
    stripped = text.strip()
    if not stripped:
        return False
    has_emoji = False
    for idx, ch in enumerate(stripped):
        if ch.isspace():
            continue
        cat = unicodedata.category(ch)
        if cat == "So" or ch == "\u20e3":
            has_emoji = True
        elif not (
            cat in ("Mn", "Sk", "Cf")
            or cat.startswith("P")
            or (ch in "0123456789#*" and "\u20e3" in stripped[idx + 1 : idx + 3])
        ):
            return False
    return has_emoji


def confirmation_word(text: str) -> str | None:
    """Return 'yes', 'no', or None for an owner confirmation reply."""
    word = normalize(text)
    if word in CONFIRM_WORDS:
        return "yes"
    if word in CANCEL_WORDS:
        return "no"
    return "yes" if _is_emoji_only(text) else None


def parse_amount(text: str) -> int | None:
    """A typed amount in piasters, or None."""
    cleaned = text.translate(EASTERN_DIGITS).strip()
    return to_pt(cleaned.replace(",", "")) if AMOUNT.fullmatch(cleaned) else None


def digit_amounts(text: str) -> set[int]:
    """Every amount the digits in text could mean, allowing following «ونص» or «وربع»."""
    amounts: set[int] = set()
    for digits, fraction in NUMBER.findall(text.translate(EASTERN_DIGITS)):
        amount = to_pt(digits.replace(",", ""))
        amounts.add(amount)
        if fraction:
            amounts.add(amount + FRACTIONS_PT[fraction])
    return amounts


def amounts_match_digits(text: str, amounts_pt: list[int]) -> bool:
    """With no digits in the text there is nothing to compare against."""
    written = digit_amounts(text)
    return not written or all(amount in written for amount in amounts_pt)


def budget_alert(used_pt: int, budget_pt: int, sent80: bool, sent100: bool) -> int | None:
    """Which alert this save fires, if any. Crossing both fires only 100."""
    if sent100:
        return None
    if used_pt >= budget_pt:
        return 100
    return 80 if not sent80 and used_pt * 5 >= budget_pt * 4 else None


def within_a_fifth(value_pt: int, known_pt: int | None) -> bool:
    """False when a value moved >20% or has no earlier value, so a screenshot needs confirm."""
    return known_pt is not None and abs(value_pt - known_pt) * 5 <= known_pt


DUPLICATE_MINUTES = 30
UNUSUAL_TIMES = 3
UNUSUAL_HISTORY = 3


def entry_flags(
    row: dict[str, Any], nearby: list[dict[str, Any]], same_note: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Detect duplicate entries within 30m or amounts >= 3x historical median."""
    note = normalize(row.get("note", ""))
    amount = my_share(row)
    created = datetime.fromisoformat(row["created_utc"])
    flags: list[dict[str, Any]] = []
    for other in nearby:
        if (
            other["RowKey"] == row["RowKey"]
            or other.get("deleted")
            or my_share(other) != amount
            or normalize(other.get("note", "")) != note
        ):
            continue
        delta_sec = (created - datetime.fromisoformat(other["created_utc"])).total_seconds()
        if 0 <= delta_sec <= DUPLICATE_MINUTES * 60:
            flags.append({"kind": "duplicate", "of": other["RowKey"]})
            break
    earlier = sorted(
        my_share(other)
        for other in same_note
        if other["RowKey"] != row["RowKey"] and normalize(other.get("note", "")) == note
    )
    if len(earlier) >= UNUSUAL_HISTORY:
        middle = len(earlier) // 2
        usual = (
            earlier[middle] if len(earlier) % 2 else (earlier[middle - 1] + earlier[middle]) // 2
        )
        if usual > 0 and amount >= UNUSUAL_TIMES * usual:
            flags.append({"kind": "unusual", "usual_pt": usual})
    return flags
