"""Deterministic memory rule matching, specificity scoring, and time/day helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import uuid4

from falousi.domain.merchant_identity import build_alias_index, is_canonical_id
from falousi.domain.merchants import merchant_key, normalize

AMOUNT_TOLERANCE_PT = 200
TIME_WINDOWS: dict[str, tuple[str, str]] = {
    "morning": ("05:00", "11:59"),
    "afternoon": ("12:00", "16:59"),
    "evening": ("17:00", "21:59"),
    "night": ("22:00", "04:59"),
}
VALID_KINDS = ("free", "fixed", "goal", "to_person", "from_person")

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?$")
_RAW_PAYEE_FIELDS = ("raw_note", "raw_text", "merchant", "note")
_KEYWORD_FIELDS = ("note", "raw_note", "raw_text")
_ACTION_FIELDS = (
    "note",
    "merchant_id",
    "merchant_name",
    "category_id",
    "category_name",
    "kind",
    "person",
)

type _CheckResult = tuple[bool, int, str] | None


@dataclass(frozen=True, slots=True)
class MemoryMatch:
    """Winning deterministic memory rule match for a transaction entry."""

    rule_id: str
    label: str
    specificity: int
    priority: int
    reason: str
    actions: dict[str, str]
    matched_conditions: tuple[str, ...]


def new_memory_id() -> str:
    """Generate an opaque memory rule ID (`mem_<8hex>`)."""
    return f"mem_{uuid4().hex[:8]}"


def _parse_minutes(hhmm: Any) -> int | None:
    if not isinstance(hhmm, str):
        return None
    match = _TIME_RE.fullmatch(hhmm.strip())
    if match is None:
        return None
    return int(match.group(1)) * 60 + int(match.group(2))


def _in_minute_range(minute: int, start: int, end: int) -> bool:
    if start <= end:
        return start <= minute <= end
    return minute >= start or minute <= end


def _window_bounds(window: str) -> tuple[int, int] | None:
    key = str(window or "").strip().lower()
    if not key:
        return None
    pair = TIME_WINDOWS.get(key)
    if pair is None:
        parts = key.split("-")
        if len(parts) != 2:
            return None
        pair = (parts[0].strip(), parts[1].strip())
    start = _parse_minutes(pair[0])
    end = _parse_minutes(pair[1])
    if start is None or end is None:
        return None
    return start, end


def time_bucket(hhmm: str) -> str:
    """Map `'HH:MM'` to `'morning'`, `'afternoon'`, `'evening'`, `'night'`, or `''`."""
    minute = _parse_minutes(hhmm)
    if minute is None:
        return ""
    for name in TIME_WINDOWS:
        bounds = _window_bounds(name)
        if bounds is not None and _in_minute_range(minute, bounds[0], bounds[1]):
            return name
    return ""


def matches_time_window(hhmm: str, window: str) -> bool:
    """Return True when `'HH:MM'` falls inside a named bucket or `'HH:MM-HH:MM'` range."""
    minute = _parse_minutes(hhmm)
    bounds = _window_bounds(window)
    if minute is None or bounds is None:
        return False
    return _in_minute_range(minute, bounds[0], bounds[1])


def day_type_of(iso_date: str) -> str:
    """Classify an ISO date using Egypt's Fri/Sat weekend; return `''` if invalid."""
    raw = str(iso_date or "").strip()
    if not raw:
        return ""
    if len(raw) > 10 and raw[10] == "T":
        raw = raw[:10]
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        return ""
    return "weekend" if parsed.weekday() in (4, 5) else "weekday"


def _in_amount_range(amount_pt: int, min_pt: int | None, max_pt: int | None) -> bool:
    lower = amount_pt if min_pt is None else min_pt
    upper = amount_pt if max_pt is None else max_pt
    return lower <= amount_pt <= upper


def matches_amount(amount_pt: int, min_pt: int | None, max_pt: int | None) -> bool:
    """Match `amount_pt` against optional bounds; exact bounds allow `±AMOUNT_TOLERANCE_PT`."""
    if min_pt is None and max_pt is None:
        return True
    if amount_pt <= 0:
        return False
    if min_pt is not None and min_pt == max_pt:
        return abs(amount_pt - min_pt) <= AMOUNT_TOLERANCE_PT
    return _in_amount_range(amount_pt, min_pt, max_pt)


def _opt_int(value: Any) -> int | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _extract_actions(rule: dict[str, Any]) -> dict[str, str]:
    actions: dict[str, str] = {}
    for field in _ACTION_FIELDS:
        val = str(rule.get(f"set_{field}") or "").strip()
        if not val:
            continue
        if field == "kind" and val not in VALID_KINDS:
            continue
        actions[field] = val
    return actions


def _resolve_id(raw: Any, alias_index: dict[str, dict[str, Any]]) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    hit = alias_index.get(text) or alias_index.get(merchant_key(text))
    if hit is not None:
        return str(hit.get("RowKey") or "").strip()
    return text if is_canonical_id(text) else (merchant_key(text) or text)


def _check_merchant(
    rule: dict[str, Any],
    entry: dict[str, Any],
    alias_index: dict[str, dict[str, Any]],
) -> _CheckResult:
    rule_mid = _resolve_id(rule.get("merchant_id"), alias_index)
    if not rule_mid:
        return None
    candidates = (
        _resolve_id(entry.get("merchant_id"), alias_index),
        _resolve_id(entry.get("merchant"), alias_index),
    )
    return (rule_mid in candidates, 40, "merchant")


def _check_text(
    rule: dict[str, Any],
    entry: dict[str, Any],
    rule_key: str,
    entry_fields: tuple[str, ...],
    weight: int,
    tag: str,
) -> _CheckResult:
    pattern = normalize(str(rule.get(rule_key) or ""))
    if not pattern:
        return None
    hit = any(pattern in normalize(str(entry.get(field) or "")) for field in entry_fields)
    return (hit, weight, tag)


def _check_amount(rule: dict[str, Any], entry: dict[str, Any]) -> _CheckResult:
    min_pt = _opt_int(rule.get("min_amount_pt"))
    max_pt = _opt_int(rule.get("max_amount_pt"))
    if min_pt is None and max_pt is None:
        return None
    amount_pt = _opt_int(entry.get("amount_pt"))
    if amount_pt is None or not matches_amount(amount_pt, min_pt, max_pt):
        return (False, 0, "amount")
    is_exact = min_pt is not None and max_pt is not None and min_pt == max_pt
    return (True, 30 if is_exact else 15, "amount")


def _check_time(rule: dict[str, Any], entry: dict[str, Any]) -> _CheckResult:
    window = str(rule.get("time_window") or "").strip()
    if not window:
        return None
    return (matches_time_window(str(entry.get("time") or ""), window), 10, "time")


def _check_day(rule: dict[str, Any], entry: dict[str, Any]) -> _CheckResult:
    expected = str(rule.get("day_type") or "").strip().lower()
    if not expected:
        return None
    return (day_type_of(str(entry.get("date") or "")) == expected, 5, "day")


def _check_account(rule: dict[str, Any], entry: dict[str, Any]) -> _CheckResult:
    expected = str(rule.get("account_id") or "").strip()
    if not expected:
        return None
    return (str(entry.get("account") or "").strip() == expected, 5, "account")


def _score_conditions(
    rule: dict[str, Any],
    entry: dict[str, Any],
    alias_index: dict[str, dict[str, Any]],
) -> tuple[int, tuple[str, ...]]:
    checks = (
        _check_merchant(rule, entry, alias_index),
        _check_text(rule, entry, "raw_payee_pattern", _RAW_PAYEE_FIELDS, 35, "raw_payee"),
        _check_text(rule, entry, "keyword", _KEYWORD_FIELDS, 20, "keyword"),
        _check_amount(rule, entry),
        _check_time(rule, entry),
        _check_day(rule, entry),
        _check_account(rule, entry),
    )
    score = 0
    matched: list[str] = []
    for result in checks:
        if result is None:
            continue
        ok, points, tag = result
        if not ok:
            return 0, ()
        score += points
        matched.append(tag)
    return score, tuple(matched)


def _evaluate_rule(
    rule: dict[str, Any],
    entry: dict[str, Any],
    alias_index: dict[str, dict[str, Any]],
) -> MemoryMatch | None:
    if rule.get("enabled") is False:
        return None
    actions = _extract_actions(rule)
    if not actions:
        return None
    specificity, matched = _score_conditions(rule, entry, alias_index)
    if not matched:
        return None
    return MemoryMatch(
        rule_id=str(rule.get("RowKey") or rule.get("id") or "").strip(),
        label=str(rule.get("label") or "").strip(),
        specificity=specificity,
        priority=_opt_int(rule.get("priority")) or 0,
        reason=" + ".join(matched),
        actions=actions,
        matched_conditions=matched,
    )


def evaluate_memory_rules(
    entry: dict[str, Any],
    rules: list[dict[str, Any]],
    merchants: list[dict[str, Any]],
) -> MemoryMatch | None:
    """Return the highest-specificity matching memory rule for `entry`, or None."""
    if not rules:
        return None
    alias_index = build_alias_index(merchants)
    matches = [h for r in rules if (h := _evaluate_rule(r, entry, alias_index)) is not None]
    if not matches:
        return None
    return min(matches, key=lambda item: (-item.specificity, -item.priority, item.rule_id))
