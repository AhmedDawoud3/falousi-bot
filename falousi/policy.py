"""Pure rules: no storage, no model, no port (SPEC sections 5 and 7)."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from typing import Any

from falousi.money import to_pt
from falousi.receipts import (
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
from falousi.sms_rules import (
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
    "category_key",
    "category_leaves",
    "category_parts",
    "category_path",
    "clean_example",
    "confirmation_word",
    "corrected_fields",
    "digit_amounts",
    "display_amount",
    "entry_flags",
    "free_delta",
    "habit_line",
    "habits",
    "in_category",
    "lesson_line",
    "line_pt",
    "looks_like_money_sms",
    "looks_like_sms",
    "match_merchant",
    "merchant_aliases",
    "merchant_amount_rules",
    "merchant_candidates",
    "merchant_key",
    "missing_prices",
    "my_share",
    "new_item",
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


def account_balances(
    accounts: list[dict[str, Any]], transactions: list[dict[str, Any]]
) -> dict[str, int]:
    """Opening balance + income/refunds - spending +- transfers, for non-deleted rows."""
    balances = {account["RowKey"]: account.get("opening_balance_pt", 0) for account in accounts}
    for row in transactions:
        if row["kind"] in ("income", "from_person", "refund"):
            balances[row["account"]] += row["amount_pt"]
        else:
            balances[row["account"]] -= row["amount_pt"]
            if row["kind"] == "transfer":
                balances[row["to_account"]] += row["amount_pt"]
    return balances


def free_delta(row: dict[str, Any]) -> int:
    """Signed contribution to free-spending totals: refunds reduce free spend."""
    share = my_share(row)
    return -share if row.get("kind") == "refund" else share


def within_a_fifth(value_pt: int, known_pt: int | None) -> bool:
    """False when a value moved >20% or has no earlier value, so a screenshot needs confirm."""
    return known_pt is not None and abs(value_pt - known_pt) * 5 <= known_pt


def my_share(row: dict[str, Any]) -> int:
    """What a row really cost the owner. Older rows have no split, so all of it was theirs."""
    return row.get("my_share_pt", row["amount_pt"])


def display_amount(row: dict[str, Any]) -> int:
    """The amount to show: what left the pocket or, when someone else paid, the owner's part."""
    return row["amount_pt"] or my_share(row)


def shares_of(row: dict[str, Any]) -> list[dict[str, Any]]:
    """Decode JSON share entries on a transaction row."""
    return json.loads(row.get("shares") or "[]")


def person_balances(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Per person: positive means they owe the owner, negative means the owner owes them."""
    balances: dict[str, int] = defaultdict(int)
    for row in rows:
        for share in shares_of(row):
            balances[share["person"]] += share["pt"]
    return balances


def person_formula_breakdown(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Exact per-person and overall share totals for People formula popovers."""
    positive: dict[str, int] = defaultdict(int)
    negative: dict[str, int] = defaultdict(int)
    balances: dict[str, int] = defaultdict(int)
    for row in rows:
        for share in shares_of(row):
            person = share["person"]
            pt = share["pt"]
            balances[person] += pt
            if pt > 0:
                positive[person] += pt
            elif pt < 0:
                negative[person] += -pt
    owed_to_me = sum(bal for bal in balances.values() if bal > 0)
    i_owe = sum(-bal for bal in balances.values() if bal < 0)
    return {
        "people": {
            person: {
                "positive_pt": positive[person],
                "negative_pt": negative[person],
                "balance_pt": balances[person],
            }
            for person in set(balances) | set(positive) | set(negative)
        },
        "summary": {
            "owed_to_me_pt": owed_to_me,
            "i_owe_pt": i_owe,
            "net_pt": owed_to_me - i_owe,
        },
    }


def corrected_fields(row: dict[str, Any], amount_pt: int) -> dict[str, Any] | None:
    """Fields a corrected amount changes, or None if others' shares exceed amount_pt."""
    shares = shares_of(row)
    if row["kind"] in ("to_person", "from_person"):
        sign = 1 if row["kind"] == "to_person" else -1
        moved = [{"person": share["person"], "pt": sign * amount_pt} for share in shares]
        return {"amount_pt": amount_pt, "shares": json.dumps(moved, ensure_ascii=False)}
    if not row["amount_pt"] and shares:
        moved = [{"person": share["person"], "pt": -amount_pt} for share in shares]
        return {"my_share_pt": amount_pt, "shares": json.dumps(moved, ensure_ascii=False)}
    others = sum(share["pt"] for share in shares if share["pt"] > 0)
    if others > amount_pt:
        return None
    return {"amount_pt": amount_pt, "my_share_pt": amount_pt - others}


# Categories are paths of any depth, «أكل › قهوة › بن». A flat label is a one-part path.
CATEGORY_SEP = " › "
CATEGORY_DEPTH = 4
CATEGORY_PART = 30
CATEGORY_MAX = CATEGORY_DEPTH * CATEGORY_PART + (CATEGORY_DEPTH - 1) * len(CATEGORY_SEP)
CATEGORY_SPLIT = re.compile(r"[›>/\\]")


def category_parts(label: str) -> list[str]:
    """Cleaned parts of a path: at most 4, each at most 30 chars, empty parts dropped."""
    parts = (part.strip()[:CATEGORY_PART].strip() for part in CATEGORY_SPLIT.split(label or ""))
    return [part for part in parts if part][:CATEGORY_DEPTH]


def category_path(label: str) -> str:
    """Format a category label as a normalized breadcrumb path."""
    return CATEGORY_SEP.join(category_parts(label))


def stored_parts(label: str | None) -> list[str]:
    """Parts of a saved path split only on the separator without cutting."""
    return [part.strip() for part in (label or "").split("›") if part.strip()]


def category_key(label: str | None) -> str:
    """Table key of a saved path with each part normalized."""
    return "›".join(normalize(part) for part in stored_parts(label))


def in_category(label: str, key: str) -> bool:
    """True when the label is the node `key` or anywhere under it."""
    own = category_key(label)
    return bool(key) and (own == key or own.startswith(key + "›"))


def category_leaves(paths: list[str]) -> list[str]:
    """Only the deepest paths; their parents are implied."""
    keys = {category_key(path) for path in paths}
    return [
        path
        for path in paths
        if not any(other.startswith(category_key(path) + "›") for other in keys)
    ]


LEARN_KINDS = {"free", "fixed", "goal", "income"}
EXAMPLES_MAX = 12
EXAMPLE_PART = 40
HABIT_MIN = 2
NOT_EXAMPLE = re.compile(r"[^\w\s›.\-]")


def clean_example(text: Any) -> str:
    """Letters, digits, spaces and the path separator only, cut short."""
    return " ".join(NOT_EXAMPLE.sub(" ", str(text or "")).split())[:EXAMPLE_PART]


def lesson_line(row: dict[str, Any]) -> str:
    """One correction formatted as an example line."""
    parts: list[str] = []
    if row.get("was"):
        parts.append(f"note «{clean_example(row['note'])}»")
    if row.get("category"):
        cat_txt = " › ".join(clean_example(part) for part in stored_parts(row["category"]))
        parts.append(f"category «{cat_txt}»")
    parts.append(f"kind {row['kind']}")
    return f"«{clean_example(row.get('was') or row['note'])}» → " + ", ".join(parts)


def habits(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Owner's usual category per note from recent entries (>= HABIT_MIN occurrences)."""
    seen: dict[str, dict[tuple[str, str], int]] = defaultdict(lambda: defaultdict(int))
    spelled: dict[str, str] = {}
    for row in rows:
        note, category = (row.get("note") or "").strip(), row.get("category") or ""
        if (
            row.get("kind") in LEARN_KINDS
            and note
            and category
            and row.get("source") != "agent"
            and row.get("category_source") != "ai"
        ):
            key = normalize(note)
            seen[key][(category, row["kind"])] += 1
            spelled.setdefault(key, note)
    found: list[dict[str, Any]] = []
    for key, labels in seen.items():
        (category, kind), times = max(labels.items(), key=lambda pair: pair[1])
        if times >= HABIT_MIN:
            found.append(
                {
                    "key": key,
                    "note": spelled[key],
                    "category": category,
                    "kind": kind,
                    "count": times,
                }
            )
    return sorted(found, key=lambda habit: -habit["count"])


def habit_line(habit: dict[str, Any]) -> str:
    """Format one habit dict into a prompt example line."""
    path = " › ".join(clean_example(part) for part in stored_parts(habit["category"]))
    return (
        f"«{clean_example(habit['note'])}» → "
        f"category «{path}», kind {habit['kind']} ({habit['count']} times)"
    )


def relevant_examples(
    text: str,
    lessons: list[dict[str, Any]],
    usual: list[dict[str, Any]],
    limit: int = EXAMPLES_MAX,
    only_matching: bool = False,
) -> list[str]:
    """Rank lessons then habits sharing a word with text first."""
    words = {word for word in normalize(text).split() if len(word) > 1}

    def hits(trigger: str) -> int:
        return len(words & set(normalize(trigger).split()))

    taught = {normalize(row.get("was") or row["note"]) for row in lessons}
    ranked = [
        (hits(row.get("was") or row["note"]), 1, row.get("updated_utc", ""), lesson_line(row))
        for row in lessons
    ]
    ranked += [
        (hits(habit["note"]), 0, f"{habit['count']:06d}", habit_line(habit))
        for habit in usual
        if habit["key"] not in taught
    ]
    if only_matching:
        ranked = [entry for entry in ranked if entry[0] > 0]
    ranked.sort(key=lambda entry: (entry[0] > 0, entry[1], entry[2]), reverse=True)
    return [entry[3] for entry in ranked[:limit]]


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
