"""Pure rules: no storage, no model, no port (SPEC sections 5 and 7)."""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher

from falousi.money import to_pt


def new_item(amount_pt, note, kind, **fields):
    """One item of an entry waiting to be saved, with every field set."""
    defaults = {"category": "", "goal_id": "", "goal": "", "person": "", "paid_by": "", "others": []}
    return {"amount_pt": amount_pt, "note": note, "kind": kind} | defaults | fields

DIACRITICS = re.compile(r"[ً-ْٰـ]")
ALEF_FORMS = str.maketrans("أإآٱ", "اااا")
EASTERN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")
NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)(?:\s*(?:جنيه|جنية|ج|egp|le|pounds|pound)?\s*و\s*(نص|ربع))?", re.IGNORECASE)
FRACTIONS_PT = {"نص": 50, "ربع": 25}
CONFIRM_WORDS = {"ايوه", "اه", "صح", "تمام", "ok", "yes", "y", "sure", "confirm", "yeah", "yep"}
CANCEL_WORDS = {"لا", "no", "n", "cancel", "nope"}
AMOUNT = re.compile(r"\d[\d,]*(?:\.\d{1,2})?")
MAX_STORED_PT = 2_000_000_000  # table integers are 32-bit
# Words only a bank, card or wallet notification uses. The owner types short notes like «قهوة 50 جنيه».
SMS_MARKERS = re.compile(
    r"egp|instapay|انستا ?باي|إنستا ?باي|تم (?:خصم|إضافة|اضافة|تحويل|سحب|شراء)|رصيدك|الرصيد المتاح|حسابك|بطاقتك|بطاقة رقم|debited|credited"
    r"|purchase|withdrawal|card ending|account ending|\botp\b|رمز التحقق|verification code|[x*#]{2,}\d{3,4}",
    re.IGNORECASE,
)
SMS_MIN_CHARS = 40
SMS_MAX_AGE_DAYS = 60


def normalize(text):
    """Strip punctuation and diacritics, unify alef and final ha/ta marbuta forms."""
    text = DIACRITICS.sub("", text).lower().translate(ALEF_FORMS)
    text = re.sub(r"[^\w\s]", "", text)
    return " ".join(re.sub(r"ة\b", "ه", text).split())


_TABLE_UNSAFE = re.compile(r"[/\\#?\x00-\x1f\x7f-\x9f]")
_MERCHANT_DIACRITICS = re.compile(r"[\u064b-\u065f\u0670\u0640]")
_MERCHANT_FORMS = str.maketrans("أإآٱىة", "اااايه")
_MERCHANT_SEP = re.compile(r"[-_./\\|'\",:;!?#()&+*\s]+")
_GATEWAY_PREFIX = re.compile(r"^\s*(?:fawry|paymob|geidea|mpgs|instapay)\s*[*:/-]\s*|^\s*pos\s+", re.IGNORECASE)
_MERCHANT_STOP_WORDS = frozenset({
    "market",
    "supermarket",
    "super",
    "mart",
    "hypermarket",
    "store",
    "shop",
    "el",
    "al",
    "ماركت",
    "سوبر",
    "سوبرماركت",
    "هايبر",
    "هايبرماركت",
    "ال",
})


def table_key(text):
    """Make text safe for an Azure Table Storage RowKey by stripping forbidden characters."""
    return _TABLE_UNSAFE.sub("", str(text or "")).strip()[:80]


def merchant_key(name):
    """Canonical lookup key for a merchant name across Arabic, English, and gateway-prefixed variants."""
    raw = str(name or "")
    stripped = _GATEWAY_PREFIX.sub("", raw)
    target = stripped if stripped.strip() else raw
    cleaned = _MERCHANT_DIACRITICS.sub("", target).lower().translate(_MERCHANT_FORMS)
    cleaned = _MERCHANT_SEP.sub(" ", cleaned)
    cleaned = re.sub(r"[^\w\s]", "", cleaned)
    tokens = [tok for tok in cleaned.split() if tok]
    if not tokens:
        return ""
    filtered = [tok for tok in tokens if tok not in _MERCHANT_STOP_WORDS]
    chosen = filtered or tokens
    return table_key("".join(chosen))


MERCHANT_RULE_MODES = ("auto", "fixed", "variable")
AMOUNT_RULE_TOLERANCE_PT = 200


def _parse_amount_rule(item):
    if not isinstance(item, dict):
        return None
    pt = int(item.get("pt") or 0)
    if pt <= 0:
        return None
    return {
        "pt": pt,
        "category": str(item.get("category") or ""),
        "kind": str(item.get("kind") or ""),
        "note": str(item.get("note") or ""),
    }


def merchant_amount_rules(row):
    """Return parsed price-keyed rules [{pt, category, kind, note}] from a merchant row."""
    raw = (row or {}).get("amount_rules")
    if not raw:
        return []
    try:
        items = raw if isinstance(raw, list) else json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(items, list):
        return []
    return [rule for rule in (_parse_amount_rule(item) for item in items) if rule is not None]


def upsert_amount_rule(rules, amount_pt, category, kind="", note=""):
    """Insert or update a price-keyed rule around amount_pt (keeps latest 20 entries)."""
    if amount_pt <= 0 or not (category or note):
        return list(rules)
    cleaned = [dict(r) for r in rules if abs(int(r.get("pt") or 0) - amount_pt) > 50]
    cleaned.append({"pt": int(amount_pt), "category": category, "kind": kind or "free", "note": (note or "")[:80]})
    return cleaned[-20:]


def _best_amount_rule(row, amount_pt):
    rules = merchant_amount_rules(row)
    if amount_pt <= 0 or not rules:
        return None
    matches = [r for r in rules if abs(r["pt"] - amount_pt) <= AMOUNT_RULE_TOLERANCE_PT]
    return min(matches, key=lambda r: abs(r["pt"] - amount_pt)) if matches else None


def _has_conflicting_categories(row):
    try:
        counts = json.loads((row or {}).get("category_counts") or "{}")
        return isinstance(counts, dict) and len(counts) > 1
    except (TypeError, ValueError):
        return False


def resolve_merchant_defaults(row, amount_pt=0):
    """Resolve (category, default_kind, default_note) respecting fixed vs per-amount vs auto mode."""
    if not row:
        return "", "", ""
    mode = (row.get("rule_mode") or "auto").strip()
    cat, dkind, dnote = row.get("category") or "", row.get("default_kind") or "", row.get("default_note") or ""
    if mode == "fixed":
        return cat, dkind, dnote
    best = _best_amount_rule(row, amount_pt)
    if best:
        return best["category"] or cat, best["kind"] or dkind, best["note"] or dnote
    if mode == "variable" or _has_conflicting_categories(row):
        return "", "", ""
    return cat, dkind, dnote


def resolve_explicit_merchant_rule(row, amount_pt=0):
    """Resolve (category, default_kind, default_note) ONLY for explicit owner rules (fixed mode or matching amount_rule), never passive auto memory."""
    if not row:
        return "", "", ""
    mode = (row.get("rule_mode") or "auto").strip()
    cat, dkind, dnote = row.get("category") or "", row.get("default_kind") or "", row.get("default_note") or ""
    if mode == "fixed":
        return cat, dkind, dnote
    best = _best_amount_rule(row, amount_pt)
    if best:
        return best["category"] or cat, best["kind"] or dkind, best["note"] or dnote
    return "", "", ""


def merchant_aliases(row):
    """Return a merchant row's aliases as a normalized list of strings."""
    raw = (row or {}).get("aliases")
    if not raw:
        return []
    if isinstance(raw, list):
        items = raw
    else:
        try:
            loaded = json.loads(raw)
        except (TypeError, ValueError):
            return []
        items = loaded if isinstance(loaded, list) else []
    return [str(item) for item in items if str(item or "").strip()]


def merchant_candidates(spoken, merchants):
    """Rank fuzzy merchant candidates (score, row) with score >= 0.8 via SequenceMatcher or containment."""
    key = merchant_key(spoken)
    if not key or not merchants:
        return []
    scored = []
    for row in merchants:
        keys = [row.get("RowKey") or "", merchant_key(row.get("name") or "")]
        keys.extend(merchant_key(a) or str(a) for a in merchant_aliases(row))
        best = 0.0
        for cand in {k for k in keys if k}:
            ratio = SequenceMatcher(None, key, cand).ratio()
            if len(key) >= 3 and len(cand) >= 3 and (key in cand or cand in key):
                contain = 0.8 + 0.2 * (min(len(key), len(cand)) / max(len(key), len(cand)))
                score = max(ratio, contain)
            else:
                score = ratio
            best = max(best, score)
        if best >= 0.8:
            scored.append((best, row))
    scored.sort(key=lambda pair: (-pair[0], -(int(pair[1].get("count") or 0)), str(pair[1].get("RowKey") or "")))
    return scored


def match_merchant(spoken, merchants):
    """Match a spoken merchant name to a stored row: exact key, alias, then fuzzy (>= 0.8).
    Returns (row | None, ambiguous: bool)."""
    key = merchant_key(spoken)
    if not key or not merchants:
        return None, False
    exact = [
        row
        for row in merchants
        if row.get("RowKey") == key or merchant_key(row.get("name") or "") == key
    ]
    if len(exact) == 1:
        return exact[0], False
    if len(exact) > 1:
        return None, True
    alias_hits = [
        row
        for row in merchants
        if any((merchant_key(alias) or alias) == key for alias in merchant_aliases(row))
    ]
    if len(alias_hits) == 1:
        return alias_hits[0], False
    if len(alias_hits) > 1:
        return None, True
    candidates = merchant_candidates(spoken, merchants)
    if not candidates:
        return None, False
    if len(candidates) >= 2 and (candidates[0][0] - candidates[1][0]) <= 0.05 + 1e-9:
        return None, True
    return candidates[0][1], False


def _is_emoji_only(text):
    """True when text contains at least one emoji and no letters, standalone numbers, or non-emoji symbols."""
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
        elif not (cat in ("Mn", "Sk", "Cf") or cat.startswith("P") or (ch in "0123456789#*" and "\u20e3" in stripped[idx + 1 : idx + 3])):
            return False
    return has_emoji


def confirmation_word(text):
    word = normalize(text)
    if word in CONFIRM_WORDS:
        return "yes"
    if word in CANCEL_WORDS:
        return "no"
    return "yes" if _is_emoji_only(text) else None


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


def free_delta(row):
    """Signed contribution to free-spending totals: refunds reduce free spend."""
    share = my_share(row)
    return -share if row.get("kind") == "refund" else share


def within_a_fifth(value_pt, known_pt):
    """False when a value moved more than 20% or has no earlier value, so a screenshot must be confirmed."""
    return known_pt is not None and abs(value_pt - known_pt) * 5 <= known_pt


def my_share(row):
    """What a row really cost the owner. Older rows have no split, so all of it was theirs."""
    return row.get("my_share_pt", row["amount_pt"])


def display_amount(row):
    """The amount to show: what left the pocket or, when someone else paid, the owner's part."""
    return row["amount_pt"] or my_share(row)


def shares_of(row):
    return json.loads(row.get("shares") or "[]")


def person_balances(rows):
    """Per person: positive means they owe the owner, negative means the owner owes or holds money for them."""
    balances = defaultdict(int)
    for row in rows:
        for share in shares_of(row):
            balances[share["person"]] += share["pt"]
    return balances


def person_formula_breakdown(rows):
    """Exact per-person and overall share totals for People formula popovers (SPEC section 10)."""
    positive = defaultdict(int)
    negative = defaultdict(int)
    balances = defaultdict(int)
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


def corrected_fields(row, amount_pt):
    """The fields a corrected amount changes, or None when other people's parts no longer fit inside it."""
    shares = shares_of(row)
    if row["kind"] in ("to_person", "from_person"):
        sign = 1 if row["kind"] == "to_person" else -1
        moved = [{"person": share["person"], "pt": sign * amount_pt} for share in shares]
        return {"amount_pt": amount_pt, "shares": json.dumps(moved, ensure_ascii=False)}
    if not row["amount_pt"] and shares:  # someone else paid, so no cash moved
        moved = [{"person": share["person"], "pt": -amount_pt} for share in shares]
        return {"my_share_pt": amount_pt, "shares": json.dumps(moved, ensure_ascii=False)}
    others = sum(share["pt"] for share in shares if share["pt"] > 0)
    if others > amount_pt:
        return None
    return {"amount_pt": amount_pt, "my_share_pt": amount_pt - others}


def looks_like_sms(text):
    """A pasted bank or wallet notification: long, with a word only those use. A false match costs one model call."""
    return len(text) >= SMS_MIN_CHARS and bool(SMS_MARKERS.search(text))


def stated_date(day, month, year, today):
    """The date an SMS states, or None when it states none or an impossible one.
    Without a year it is the latest such date not after today."""
    if not day or not month:
        return None
    if year is not None and year < 100:
        year += 2000
    try:
        stated = date(year or today.year, month, day)
        if year is None and stated > today:
            stated = date(today.year - 1, month, day)
    except ValueError:
        return None
    return stated


def sms_date(day, month, year, today):
    """The date an SMS states, or today when it states none or one that can't be right."""
    stated = stated_date(day, month, year, today)
    return stated.isoformat() if stated and 0 <= (today - stated).days <= SMS_MAX_AGE_DAYS else today.isoformat()


# Categories are paths of any depth, «أكل › قهوة › بن». A flat label is a one-part path.
CATEGORY_SEP = " › "
CATEGORY_DEPTH = 4
CATEGORY_PART = 30
CATEGORY_MAX = CATEGORY_DEPTH * CATEGORY_PART + (CATEGORY_DEPTH - 1) * len(CATEGORY_SEP)
CATEGORY_SPLIT = re.compile(r"[›>/\\]")


def category_parts(label):
    """The cleaned parts of a path: at most 4, each at most 30 characters, empty parts dropped."""
    parts = (part.strip()[:CATEGORY_PART].strip() for part in CATEGORY_SPLIT.split(label or ""))
    return [part for part in parts if part][:CATEGORY_DEPTH]


def category_path(label):
    return CATEGORY_SEP.join(category_parts(label))


def stored_parts(label):
    """The parts of a saved path, split only on the separator Core.category writes, nothing cut. `category_parts`
    cleans new input; this reads what is stored, so an old flat label with a "/" or over 30 characters stays one part."""
    return [part.strip() for part in (label or "").split("›") if part.strip()]


def category_key(label):
    """The table key of a saved path: each part normalized. A flat label keeps the key it always had."""
    return "›".join(normalize(part) for part in stored_parts(label))


def in_category(label, key):
    """True when the label is the node `key` or anywhere under it."""
    own = category_key(label)
    return bool(key) and (own == key or own.startswith(key + "›"))


def category_leaves(paths):
    """Only the deepest paths; their parents are implied."""
    keys = {category_key(path) for path in paths}
    return [path for path in paths if not any(other.startswith(category_key(path) + "›") for other in keys)]


# Learning: the owner's corrections and habits become short example lines in the readers' prompts.
# They are data, built and capped here, so a note can never smuggle an instruction or a long text in.
LEARN_KINDS = {"free", "fixed", "goal", "income"}
EXAMPLES_MAX = 12
EXAMPLE_PART = 40
HABIT_MIN = 2
NOT_EXAMPLE = re.compile(r"[^\w\s›.\-]")


def clean_example(text):
    """Letters, digits, spaces and the path separator only, cut short."""
    return " ".join(NOT_EXAMPLE.sub(" ", str(text or "")).split())[:EXAMPLE_PART]


def lesson_line(row):
    """One correction, like «أهوام» → note «قهوة», category «أكل › قهوة», kind free."""
    parts = []
    if row.get("was"):
        parts.append(f"note «{clean_example(row['note'])}»")
    if row.get("category"):
        parts.append(f"category «{' › '.join(clean_example(part) for part in stored_parts(row['category']))}»")
    parts.append(f"kind {row['kind']}")
    return f"«{clean_example(row.get('was') or row['note'])}» → " + ", ".join(parts)


def habits(rows):
    """The owner's usual category per note, from recent entries: at least twice, and the most common label."""
    seen = defaultdict(lambda: defaultdict(int))
    spelled = {}
    for row in rows:
        note, category = (row.get("note") or "").strip(), row.get("category") or ""
        if row.get("kind") in LEARN_KINDS and note and category and row.get("source") != "agent" and row.get("category_source") != "ai":
            key = normalize(note)
            seen[key][(category, row["kind"])] += 1
            spelled.setdefault(key, note)
    found = []
    for key, labels in seen.items():
        (category, kind), times = max(labels.items(), key=lambda pair: pair[1])
        if times >= HABIT_MIN:
            found.append({"key": key, "note": spelled[key], "category": category, "kind": kind, "count": times})
    return sorted(found, key=lambda habit: -habit["count"])


def habit_line(habit):
    path = " › ".join(clean_example(part) for part in stored_parts(habit["category"]))
    return f"«{clean_example(habit['note'])}» → category «{path}», kind {habit['kind']} ({habit['count']} times)"


def relevant_examples(text, lessons, usual, limit=EXAMPLES_MAX, only_matching=False):
    """Lessons, then habits, that share a word with the text come first; when `only_matching` is set, only
    matching examples are returned so unrelated habits never bias classification."""
    words = {word for word in normalize(text).split() if len(word) > 1}

    def hits(trigger):
        return len(words & set(normalize(trigger).split()))

    taught = {normalize(row.get("was") or row["note"]) for row in lessons}
    ranked = [(hits(row.get("was") or row["note"]), 1, row.get("updated_utc", ""), lesson_line(row)) for row in lessons]
    ranked += [(hits(habit["note"]), 0, f"{habit['count']:06d}", habit_line(habit)) for habit in usual if habit["key"] not in taught]
    if only_matching:
        ranked = [entry for entry in ranked if entry[0] > 0]
    ranked.sort(key=lambda entry: (entry[0] > 0, entry[1], entry[2]), reverse=True)
    return [entry[3] for entry in ranked[:limit]]


DUPLICATE_MINUTES = 30
UNUSUAL_TIMES = 3
UNUSUAL_HISTORY = 3


def entry_flags(row, nearby, same_note):
    """What may be wrong with a new spending entry, decided by code before any model sees it: the same amount and
    note logged up to DUPLICATE_MINUTES before it (a likely duplicate; the earlier one is the original), or UNUSUAL_TIMES the median of at least UNUSUAL_HISTORY
    earlier entries with that note. `nearby` and `same_note` may include the row itself."""
    note, amount, created = normalize(row.get("note", "")), my_share(row), datetime.fromisoformat(row["created_utc"])
    flags = []
    for other in nearby:
        if other["RowKey"] == row["RowKey"] or other.get("deleted") or my_share(other) != amount or normalize(other.get("note", "")) != note:
            continue
        if 0 <= (created - datetime.fromisoformat(other["created_utc"])).total_seconds() <= DUPLICATE_MINUTES * 60:
            flags.append({"kind": "duplicate", "of": other["RowKey"]})
            break
    earlier = sorted(my_share(other) for other in same_note if other["RowKey"] != row["RowKey"] and normalize(other.get("note", "")) == note)
    if len(earlier) >= UNUSUAL_HISTORY:
        middle = len(earlier) // 2
        usual = earlier[middle] if len(earlier) % 2 else (earlier[middle - 1] + earlier[middle]) // 2
        if usual > 0 and amount >= UNUSUAL_TIMES * usual:
            flags.append({"kind": "unusual", "usual_pt": usual})
    return flags


RECEIPT_DAYS_BACK = 60


def receipt_date(printed, today):
    """The receipt's own date when it is a real date within RECEIPT_DAYS_BACK days and not in the future; else today."""
    try:
        when = date.fromisoformat(printed or "")
    except ValueError:
        return today.isoformat()
    return when.isoformat() if today - timedelta(days=RECEIPT_DAYS_BACK) <= when <= today else today.isoformat()


def receipt_note(result):
    """Best Arabic summary note for a receipt: recognized items + store, or store type fallback when items are opaque."""
    note = (getattr(result, "receipt_note", None) or "").strip()
    merchant = (getattr(result, "receipt_merchant", None) or "").strip()
    store_type = (getattr(result, "receipt_store_type", None) or "").strip()
    lines = getattr(result, "receipt_lines", None) or []

    known_items = []
    seen = set()
    unknown_count = 0
    for line in lines:
        if getattr(line, "amount", 0) < 0:
            continue
        label = (getattr(line, "item", None) or "").strip()
        if label:
            key = normalize(label) or label
            if key not in seen:
                seen.add(key)
                known_items.append(label)
        else:
            unknown_count += 1

    if (
        note
        and (not merchant or normalize(note) != normalize(merchant))
        and (not known_items or any(normalize(item) in normalize(note) for item in known_items))
    ):
        return note[:80]

    place = merchant or note
    summary = ""
    if known_items:
        shown = " و".join(known_items[:2])
        summary = f"{shown} ومشتريات" if (len(known_items) > 2 or unknown_count > 0) else shown
    elif store_type:
        summary = store_type if store_type.startswith("مشتريات") else f"مشتريات {store_type}"

    if summary and place:
        if normalize(summary) in normalize(place):
            return place[:80]
        return f"{summary} - {place}"[:80]
    return (place or summary)[:80]


def receipt_fields(result, merchant):
    """What a read receipt keeps on its entry, in piasters, so a split and chat can use every extracted detail."""
    lines = []
    for line in result.receipt_lines:
        row = {"name": line.name.strip()[:60], "pt": to_pt(line.amount)}
        item = (getattr(line, "item", None) or "").strip()
        if item:
            row["item"] = item[:60]
        qty = getattr(line, "quantity", None)
        if qty is not None:
            row["qty"] = qty
        lines.append(row)
    data = {
        "merchant": merchant,
        "lines": lines,
        "vat_pt": to_pt(result.receipt_vat or 0),
        "service_pt": to_pt(result.receipt_service or 0),
        "total_pt": to_pt(result.receipt_amount),
    }
    store_type = (getattr(result, "receipt_store_type", None) or "").strip()
    if store_type:
        data["store_type"] = store_type[:40]
    printed_date = (getattr(result, "receipt_date", None) or "").strip()
    if printed_date:
        data["date"] = printed_date[:16]
    printed_time = (getattr(result, "receipt_time", None) or "").strip()
    if printed_time:
        data["time"] = printed_time[:16]
    payment = (getattr(result, "receipt_payment", None) or "").strip()
    if payment:
        data["payment"] = payment[:40]
    delivery = getattr(result, "receipt_delivery", None)
    if delivery:
        data["delivery_pt"] = to_pt(delivery)
    discount = getattr(result, "receipt_discount", None)
    if discount:
        data["discount_pt"] = to_pt(discount)
    return data


def line_pt(line):
    """Compute a receipt line's total in piasters (round half up), or None when price is missing."""
    unit_pt = line.get("unit_pt")
    if unit_pt is None:
        return None
    qty = line.get("qty")
    factor = Decimal(1) if qty is None else Decimal(str(qty))
    return int((factor * Decimal(int(unit_pt))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def receipt_total(receipt):
    """Sum known line totals plus VAT, service and delivery minus discount."""
    if not receipt:
        return 0
    lines_sum = 0
    for line in receipt.get("lines") or ():
        pt = line_pt(line) if line.get("unit_pt") is not None else line.get("pt")
        if pt is not None:
            lines_sum += int(pt)
    extras = (
        int(receipt.get("vat_pt") or 0)
        + int(receipt.get("service_pt") or 0)
        + int(receipt.get("delivery_pt") or 0)
        - int(receipt.get("discount_pt") or 0)
    )
    return max(0, lines_sum + extras)


def missing_prices(receipt):
    """Return receipt lines that do not yet have a computed price."""
    return [
        line
        for line in (receipt or {}).get("lines") or ()
        if (line_pt(line) if line.get("unit_pt") is not None else line.get("pt")) is None
    ]


def receipt_v2(old):
    """Upgrade a v1 or partial receipt dict to v2 without letting any caller inject total_pt."""
    data = dict(old or {})
    is_v2 = data.get("v") == 2
    lines = []
    for index, raw in enumerate(data.get("lines") or ()):
        item = dict(raw)
        qty_val = item.get("qty")
        raw_unit = str(item.get("unit") or "").strip().lower()
        if qty_val is not None and not float(qty_val).is_integer():
            unit = "kg"
        elif raw_unit in ("kg", "pcs", "each"):
            unit = raw_unit
        elif qty_val is None:
            unit = "each"
        else:
            unit = "pcs"
        qty = 1 if qty_val is None else (int(qty_val) if float(qty_val).is_integer() else float(qty_val))
        if "unit_pt" in item:
            unit_pt = None if item["unit_pt"] is None else int(item["unit_pt"])
        elif item.get("pt") is not None:
            unit_pt = int((Decimal(int(item["pt"])) / Decimal(str(qty or 1))).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        else:
            unit_pt = None
        name = str(item.get("name") or item.get("item") or "").strip()[:80]
        original = str(item["original"] if "original" in item else item.get("item") or "").strip()[:120]
        item_key = str(item.get("item_key") or normalize(original or name)).strip()[:80]
        lines.append(
            {
                "id": str(item.get("id") or f"l{index + 1}")[:40],
                "name": name,
                "original": original,
                "item_key": item_key,
                "qty": qty,
                "unit": unit,
                "unit_pt": unit_pt,
                "pt": line_pt({"qty": qty, "unit_pt": unit_pt}),
                "category": str(item.get("category") or "")[:80],
                "category_source": str(item.get("category_source") or ""),
                "price_source": str(item.get("price_source") or ("printed" if unit_pt is not None else "none")),
            }
        )
    stated = data["stated_total_pt"] if "stated_total_pt" in data else (data.get("total_pt") if not is_v2 and data.get("total_pt") is not None else None)
    upgraded = {
        "v": 2,
        "merchant": str(data.get("merchant") or "")[:80],
        "store_type": str(data.get("store_type") or "")[:40],
        "time": str(data.get("time") or "")[:16],
        "payment": str(data.get("payment") or "")[:40],
        "source": str(data.get("source") or ""),
        "lines": lines,
        "vat_pt": int(data.get("vat_pt") or 0),
        "service_pt": int(data.get("service_pt") or 0),
        "delivery_pt": int(data.get("delivery_pt") or 0),
        "discount_pt": int(data.get("discount_pt") or 0),
        "stated_total_pt": None if stated is None else int(stated),
    }
    upgraded["total_pt"] = receipt_total(upgraded)
    return upgraded


def reconcile_spoken_lines(lines, stated_total_pt):
    """Compute final line prices and receipt total in integer piasters.
    - Stated total given: keep stated total; keep real ('owner'/'printed') line prices; scale guessed lines
      proportionally (last takes remainder). If real lines exceed stated total, clear guessed lines and flag mismatch.
    - No stated total: require every line to have a price (else return total_pt=None to ask); sum lines in code.
    Returns (lines, total_pt | None, mismatch: bool).
    """
    real_sources = {"owner", "printed"}
    if stated_total_pt is None:
        if not lines or any(line.get("pt") is None for line in lines):
            return lines, None, False
        return lines, sum(int(line["pt"]) for line in lines), False

    stated = int(stated_total_pt)
    real_lines = [line for line in lines if line.get("price_source") in real_sources and line.get("pt") is not None]
    guessed_lines = [line for line in lines if line.get("price_source") not in real_sources]
    real_sum = sum(int(line["pt"]) for line in real_lines)
    if real_sum > stated:
        for line in guessed_lines:
            line["unit_pt"] = None
            line["pt"] = None
            line["price_source"] = "none"
        return lines, stated, True

    remaining = max(0, stated - real_sum)
    scalable = [line for line in guessed_lines if line.get("pt") is not None and int(line["pt"]) > 0]
    if scalable:
        weights = [int(line["pt"]) for line in scalable]
        total_w = sum(weights)
        used = 0
        for idx, line in enumerate(scalable):
            if idx < len(scalable) - 1:
                scaled = min(
                    remaining - used,
                    int((Decimal(remaining) * Decimal(weights[idx]) / Decimal(total_w)).quantize(Decimal(1), rounding=ROUND_HALF_UP)),
                )
                used += scaled
            else:
                scaled = max(0, remaining - used)
            qty = line.get("qty") or 1
            line["pt"] = scaled
            line["unit_pt"] = int((Decimal(scaled) / Decimal(str(qty))).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        return lines, stated, False

    mismatch = bool(lines) and not guessed_lines and real_sum != stated
    return lines, stated, mismatch


ME = ""  # the owner, in a split's parts and payments


def split_parts(total_pt, receipt, method, shares, include_extras=True):
    """Each person's part of a bill in piasters, the owner's under ME; the parts always make the total.
    items: each person's receipt lines; with `include_extras`, VAT, service and any rounding are shared in proportion to
    the lines, else the owner carries them; lines nobody claimed are the owner's. amounts: stated parts, the rest is the
    owner's. equal: everyone listed plus the owner, the odd piasters on the owner. Raises ValueError on a wrong split."""
    others = {}
    if method == "equal":
        each = total_pt // (len(shares) + 1)
        others = {share["person"]: each for share in shares}
    elif method == "amounts":
        others = {share["person"]: share["amount_pt"] for share in shares}
    elif method == "items":
        others = _parts_by_items(total_pt, receipt, shares, include_extras)
    else:
        raise ValueError("method")
    if len(others) != len(shares) or ME in others or any(pt < 0 for pt in others.values()):
        raise ValueError("people")
    mine = total_pt - sum(others.values())
    if mine < 0:
        raise ValueError("more than the total")
    return others | {ME: mine}


def _parts_by_items(total_pt, receipt, shares, include_extras):
    lines = (receipt or {}).get("lines") or []
    if not lines:
        raise ValueError("no lines")
    claimed = [index for share in shares for index in share.get("lines") or []]
    if len(set(claimed)) != len(claimed) or any(not 0 <= index < len(lines) for index in claimed):
        raise ValueError("lines")
    subtotals = {share["person"]: sum((lines[index].get("pt") or 0) for index in share.get("lines") or []) for share in shares}
    items_pt = sum((line.get("pt") or 0) for line in lines)
    extras = total_pt - items_pt if include_extras else 0  # VAT, service and the receipt's own rounding
    if items_pt <= 0:
        raise ValueError("lines")
    return {person: subtotal + extras * subtotal // items_pt for person, subtotal in subtotals.items()}


def split_balances(parts, paid):
    """From each person's part and what each paid at the counter: what left the owner's account, the owner's own part,
    and per other person what they owe the owner (positive) or the owner owes them (negative). Payments must make the
    parts' total."""
    if sum(paid.values()) != sum(parts.values()) or any(pt < 0 for pt in paid.values()):
        raise ValueError("payments")
    people = (set(parts) | set(paid)) - {ME}
    owed = {person: parts.get(person, 0) - paid.get(person, 0) for person in sorted(people)}
    return paid.get(ME, 0), parts[ME], {person: pt for person, pt in owed.items() if pt}


_SMS_PREFILTER_REJECT = re.compile(
    r"\b(?:otp|one[- ]time|verification\s+code|declined|canceled|cancelled|insufficient\s+funds)\b"
    r"|رمز\s*التحقق|كود\s*التحقق|تم\s*رفض|رصيد\s*غير\s*كاف",
    re.IGNORECASE,
)
_SMS_PREFILTER_ALLOW = re.compile(
    r"\b(?:egp|usd|eur|gbp|sar|aed|debited|credited|purchase|withdrawal|deposited|transfer|instapay|spend|spent|paid)\b"
    r"|جم|ج\.?م|جنيه|انستا ?باي|إنستا ?باي|تم\s*(?:خصم|إضافة|اضافة|تحويل|سحب|شراء|إيداع|ايداع)|رصيد|بطاقتك|بطاقة\s*رقم|حسابك|رقم\s*مرجعي|[x*#]{2,}\d{3,4}",
    re.IGNORECASE,
)


def looks_like_money_sms(text):
    """$0 pre-filter before calling AI: rejects chat/OTPs/declined texts while passing plausible bank alerts."""
    raw = str(text or "").strip().translate(EASTERN_DIGITS)
    if len(raw) < 12 or not re.search(r"\d", raw):
        return False
    if _SMS_PREFILTER_REJECT.search(raw):
        return False
    return bool(_SMS_PREFILTER_ALLOW.search(raw))


def _row_time_parts(row):
    raw_t = str(row.get("time") or "").strip()
    if not raw_t and " " in str(row.get("logged") or ""):
        raw_t = str(row["logged"]).split(" ", 1)[1][:5]
    if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", raw_t):
        return int(raw_t[:2]), int(raw_t[3:5])
    return 12, 0


def _entry_ts(row):
    try:
        d = date.fromisoformat(str(row.get("date") or "")[:10])
    except ValueError:
        return None
    hh, mm = _row_time_parts(row)
    return datetime(d.year, d.month, d.day, hh, mm)


def _keys_similar(ka, kb):
    return bool(ka and kb and (ka == kb or (len(ka) >= 3 and len(kb) >= 3 and (ka in kb or kb in ka))))


def _text_overlap(a, b):
    if _keys_similar(merchant_key(a), merchant_key(b)):
        return True
    na = set(normalize(str(a or "")).split())
    nb = set(normalize(str(b or "")).split())
    return bool(na & nb)


def _match_score(target, row, amt_diff, hours_diff):
    amt_pts = 45 if amt_diff == 0 else 30 if amt_diff <= 200 else 20 if amt_diff <= 500 else 5
    tk = target.get("merchant_key") or merchant_key(target.get("merchant") or "")
    rk = row.get("merchant_key") or merchant_key(row.get("merchant") or "")
    if _keys_similar(tk, rk):
        text_pts = 40
    elif _text_overlap(target.get("note") or target.get("merchant"), row.get("note") or row.get("merchant") or row.get("category")):
        text_pts = 25
    else:
        text_pts = 0
    time_pts = 15 if hours_diff <= 4 else 8 if hours_diff <= 24 else 0
    return amt_pts + text_pts + time_pts


def _hours_apart(ts_a, row):
    r_ts = _entry_ts(row)
    if r_ts is None:
        return None
    return abs((ts_a - r_ts).total_seconds()) / 3600.0


def _sms_cand_if_valid(target, row, amt, max_diff, t_ts, compat, t_src, tolerance_hours):
    if row.get("deleted") or row.get("sms_matched") or row.get("kind") not in compat:
        return None
    if (row.get("source") == "sms") == (t_src == "sms"):
        return None
    amt_diff = abs(int(row.get("amount_pt") or 0) - amt)
    if amt_diff > max_diff:
        return None
    hours = _hours_apart(t_ts, row)
    if hours is None or hours > tolerance_hours:
        return None
    return {"row": row, "amt_diff_pt": amt_diff, "hours_diff": hours, "score": _match_score(target, row, amt_diff, hours)}


def sms_match_candidates(target, rows, tolerance_hours=48):
    """Find live entries matching target within ±48h and max(10 EGP, 10%), ranked by confidence."""
    amt = int(target.get("amount_pt") or 0)
    t_ts = _entry_ts(target)
    if amt <= 0 or t_ts is None:
        return []
    t_kind = target.get("kind") or "free"
    t_src = target.get("source") or ""
    compat = {"free", "fixed", "goal"} if t_kind in {"free", "fixed", "goal"} else {t_kind}
    max_diff = max(1000, round(amt * 0.10))
    cands = [
        cand
        for cand in (_sms_cand_if_valid(target, r, amt, max_diff, t_ts, compat, t_src, tolerance_hours) for r in rows)
        if cand is not None
    ]
    cands.sort(key=lambda c: (-c["score"], c["amt_diff_pt"], c["hours_diff"], str(c["row"].get("RowKey") or "")))
    for c in cands:
        c["confident"] = False
    if len(cands) == 1:
        top = cands[0]
        top["confident"] = top["amt_diff_pt"] == 0 or (top["amt_diff_pt"] <= 500 and top["hours_diff"] <= 24) or top["score"] >= 50
    elif len(cands) > 1:
        cands[0]["confident"] = (cands[0]["score"] - cands[1]["score"]) >= 20 and cands[0]["score"] >= 60
    return cands


def _reimburse_pair_spec(target):
    t_kind = target.get("kind") or ""
    if t_kind in ("free", "fixed") and not target.get("reimbursed_by"):
        return {"income", "from_person"}, "reimbursed_of"
    if t_kind in ("income", "from_person") and not target.get("reimbursed_of"):
        return {"free", "fixed"}, "reimbursed_by"
    return None, ""


def reimbursement_candidates(target, rows, tolerance_hours=72, tolerance_pt=200):
    """Find opposite-direction expense <-> inbound transfer pairs within ±72h and ±2 EGP."""
    amt = int(target.get("amount_pt") or 0)
    t_ts = _entry_ts(target)
    want_kinds, block_field = _reimburse_pair_spec(target)
    if amt <= 0 or t_ts is None or not want_kinds:
        return []
    t_key = target.get("RowKey")
    cands = []
    for row in rows:
        if row.get("deleted") or row.get("kind") not in want_kinds or row.get(block_field):
            continue
        if t_key and row.get("RowKey") == t_key:
            continue
        diff = abs(int(row.get("amount_pt") or 0) - amt)
        hours = _hours_apart(t_ts, row) if diff <= tolerance_pt else None
        if hours is not None and hours <= tolerance_hours:
            cands.append({"row": row, "amt_diff_pt": diff, "hours_diff": hours})
    cands.sort(key=lambda c: (c["amt_diff_pt"], c["hours_diff"], str(c["row"].get("RowKey") or "")))
    return cands
