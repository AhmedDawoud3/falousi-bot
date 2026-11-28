"""Bank/wallet SMS prefiltering, date parsing, match scoring, and reimbursements."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from falousi.domain.merchants import (
    ALEF_FORMS,
    AMOUNT_RULE_TOLERANCE_PT,
    DIACRITICS,
    EASTERN_DIGITS,
    MERCHANT_RULE_MODES,
    match_merchant,
    merchant_aliases,
    merchant_amount_rules,
    merchant_candidates,
    merchant_key,
    normalize,
    resolve_explicit_merchant_rule,
    resolve_merchant_defaults,
    table_key,
    upsert_amount_rule,
)

# Words only a bank, card or wallet notification uses.
SMS_MARKERS = re.compile(
    r"egp|instapay|انستا ?باي|إنستا ?باي|تم (?:خصم|إضافة|اضافة|تحويل|سحب|شراء)"
    r"|رصيدك|الرصيد المتاح|حسابك|بطاقتك|بطاقة رقم|debited|credited"
    r"|purchase|withdrawal|card ending|account ending|\botp\b|رمز التحقق"
    r"|verification code|[x*#]{2,}\d{3,4}",
    re.IGNORECASE,
)
SMS_MIN_CHARS = 40
SMS_MAX_AGE_DAYS = 60

_SMS_PREFILTER_REJECT = re.compile(
    r"\b(?:otp|one[- ]time|verification\s+code|declined|canceled|cancelled"
    r"|insufficient\s+funds)\b"
    r"|رمز\s*التحقق|كود\s*التحقق|تم\s*رفض|رصيد\s*غير\s*كاف",
    re.IGNORECASE,
)
_SMS_PREFILTER_ALLOW = re.compile(
    r"\b(?:egp|usd|eur|gbp|sar|aed|debited|credited|purchase|withdrawal"
    r"|deposited|transfer|instapay|spend|spent|paid)\b"
    r"|جم|ج\.?م|جنيه|انستا ?باي|إنستا ?باي"
    r"|تم\s*(?:خصم|إضافة|اضافة|تحويل|سحب|شراء|إيداع|ايداع)"
    r"|رصيد|بطاقتك|بطاقة\s*رقم|حسابك|رقم\s*مرجعي|[x*#]{2,}\d{3,4}",
    re.IGNORECASE,
)


def looks_like_sms(text: str) -> bool:
    """A pasted bank or wallet notification: long, with a word only those use."""
    return len(text) >= SMS_MIN_CHARS and bool(SMS_MARKERS.search(text))


def stated_date(day: int | None, month: int | None, year: int | None, today: date) -> date | None:
    """The date an SMS states, or None when absent or impossible."""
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


def sms_date(day: int | None, month: int | None, year: int | None, today: date) -> str:
    """The date an SMS states, or today when it states none or one that cannot be right."""
    stated = stated_date(day, month, year, today)
    if stated and 0 <= (today - stated).days <= SMS_MAX_AGE_DAYS:
        return stated.isoformat()
    return today.isoformat()


def looks_like_money_sms(text: Any) -> bool:
    """$0 pre-filter before calling AI: rejects chat/OTPs while passing plausible bank alerts."""
    raw = str(text or "").strip().translate(EASTERN_DIGITS)
    if len(raw) < 12 or not re.search(r"\d", raw):
        return False
    if _SMS_PREFILTER_REJECT.search(raw):
        return False
    return bool(_SMS_PREFILTER_ALLOW.search(raw))


def _row_time_parts(row: dict[str, Any]) -> tuple[int, int]:
    raw_t = str(row.get("time") or "").strip()
    if not raw_t and " " in str(row.get("logged") or ""):
        raw_t = str(row["logged"]).split(" ", 1)[1][:5]
    if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", raw_t):
        return int(raw_t[:2]), int(raw_t[3:5])
    return 12, 0


def _entry_ts(row: dict[str, Any]) -> datetime | None:
    try:
        d = date.fromisoformat(str(row.get("date") or "")[:10])
    except ValueError:
        return None
    hh, mm = _row_time_parts(row)
    return datetime(d.year, d.month, d.day, hh, mm)


def _keys_similar(ka: Any, kb: Any) -> bool:
    return bool(
        ka and kb and (ka == kb or (len(ka) >= 3 and len(kb) >= 3 and (ka in kb or kb in ka)))
    )


def _text_overlap(a: Any, b: Any) -> bool:
    if _keys_similar(merchant_key(a), merchant_key(b)):
        return True
    na = set(normalize(str(a or "")).split())
    nb = set(normalize(str(b or "")).split())
    return bool(na & nb)


def _match_score(
    target: dict[str, Any], row: dict[str, Any], amt_diff: int, hours_diff: float
) -> int:
    amt_pts = 45 if amt_diff == 0 else 30 if amt_diff <= 200 else 20 if amt_diff <= 500 else 5
    tk = target.get("merchant_key") or merchant_key(target.get("merchant") or "")
    rk = row.get("merchant_key") or merchant_key(row.get("merchant") or "")
    if _keys_similar(tk, rk):
        text_pts = 40
    elif _text_overlap(
        target.get("note") or target.get("merchant"),
        row.get("note") or row.get("merchant") or row.get("category"),
    ):
        text_pts = 25
    else:
        text_pts = 0
    time_pts = 15 if hours_diff <= 4 else 8 if hours_diff <= 24 else 0
    return amt_pts + text_pts + time_pts


def _hours_apart(ts_a: datetime, row: dict[str, Any]) -> float | None:
    r_ts = _entry_ts(row)
    if r_ts is None:
        return None
    return abs((ts_a - r_ts).total_seconds()) / 3600.0


def _sms_cand_if_valid(
    target: dict[str, Any],
    row: dict[str, Any],
    amt: int,
    max_diff: int,
    t_ts: datetime,
    compat: set[str],
    t_src: str,
    tolerance_hours: float,
) -> dict[str, Any] | None:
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
    return {
        "row": row,
        "amt_diff_pt": amt_diff,
        "hours_diff": hours,
        "score": _match_score(target, row, amt_diff, hours),
    }


def sms_match_candidates(
    target: dict[str, Any], rows: list[dict[str, Any]], tolerance_hours: float = 48
) -> list[dict[str, Any]]:
    """Find live entries matching target within ±48h and max(10 EGP, 10%), ranked."""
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
        for cand in (
            _sms_cand_if_valid(target, r, amt, max_diff, t_ts, compat, t_src, tolerance_hours)
            for r in rows
        )
        if cand is not None
    ]
    cands.sort(
        key=lambda c: (
            -c["score"],
            c["amt_diff_pt"],
            c["hours_diff"],
            str(c["row"].get("RowKey") or ""),
        )
    )
    for c in cands:
        c["confident"] = False
    if len(cands) == 1:
        top = cands[0]
        top["confident"] = (
            top["amt_diff_pt"] == 0
            or (top["amt_diff_pt"] <= 500 and top["hours_diff"] <= 24)
            or top["score"] >= 50
        )
    elif len(cands) > 1:
        cands[0]["confident"] = (cands[0]["score"] - cands[1]["score"]) >= 20 and cands[0][
            "score"
        ] >= 60
    return cands


def _reimburse_pair_spec(target: dict[str, Any]) -> tuple[set[str] | None, str]:
    t_kind = target.get("kind") or ""
    if t_kind in ("free", "fixed") and not target.get("reimbursed_by"):
        return {"income", "from_person"}, "reimbursed_of"
    if t_kind in ("income", "from_person") and not target.get("reimbursed_of"):
        return {"free", "fixed"}, "reimbursed_by"
    return None, ""


def reimbursement_candidates(
    target: dict[str, Any],
    rows: list[dict[str, Any]],
    tolerance_hours: float = 72,
    tolerance_pt: int = 200,
) -> list[dict[str, Any]]:
    """Find opposite-direction expense <-> inbound transfer pairs within ±72h and ±2 EGP."""
    amt = int(target.get("amount_pt") or 0)
    t_ts = _entry_ts(target)
    want_kinds, block_field = _reimburse_pair_spec(target)
    if amt <= 0 or t_ts is None or not want_kinds:
        return []
    t_key = target.get("RowKey")
    cands: list[dict[str, Any]] = []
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


__all__ = [
    "ALEF_FORMS",
    "AMOUNT_RULE_TOLERANCE_PT",
    "DIACRITICS",
    "EASTERN_DIGITS",
    "MERCHANT_RULE_MODES",
    "SMS_MARKERS",
    "SMS_MAX_AGE_DAYS",
    "SMS_MIN_CHARS",
    "looks_like_money_sms",
    "looks_like_sms",
    "match_merchant",
    "merchant_aliases",
    "merchant_amount_rules",
    "merchant_candidates",
    "merchant_key",
    "normalize",
    "reimbursement_candidates",
    "resolve_explicit_merchant_rule",
    "resolve_merchant_defaults",
    "sms_date",
    "sms_match_candidates",
    "stated_date",
    "table_key",
    "upsert_amount_rule",
]
