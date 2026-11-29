"""Merchant key normalization, amount rules, aliases, and fuzzy matching."""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from typing import Any

DIACRITICS = re.compile(r"[ً-ْٰـ]")
ALEF_FORMS = str.maketrans("أإآٱ", "اااا")
EASTERN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")

MERCHANT_RULE_MODES = ("auto", "fixed", "mixed", "variable")
AMOUNT_RULE_TOLERANCE_PT = 200

_TABLE_UNSAFE = re.compile(r"[/\\#?\x00-\x1f\x7f-\x9f]")
_MERCHANT_DIACRITICS = re.compile(r"[\u064b-\u065f\u0670\u0640]")
_MERCHANT_FORMS = str.maketrans("أإآٱىة", "اااايه")
_MERCHANT_SEP = re.compile(r"[-_./\\|'\",:;!?#()&+*\s]+")
_GATEWAY_PREFIX = re.compile(
    r"^\s*(?:fawry|paymob|geidea|mpgs|instapay)\s*[*:/-]\s*|^\s*pos\s+",
    re.IGNORECASE,
)
_MERCHANT_STOP_WORDS = frozenset(
    {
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
    }
)


def normalize(text: str) -> str:
    """Strip punctuation and diacritics, unify alef and final ha/ta marbuta forms."""
    cleaned = DIACRITICS.sub("", text).lower().translate(ALEF_FORMS)
    cleaned = re.sub(r"[^\w\s]", "", cleaned)
    return " ".join(re.sub(r"ة\b", "ه", cleaned).split())


def table_key(text: Any) -> str:
    """Make text safe for an Azure Table Storage RowKey by stripping forbidden characters."""
    return _TABLE_UNSAFE.sub("", str(text or "")).strip()[:80]


def merchant_key(name: Any) -> str:
    """Canonical lookup key for a merchant across Arabic, English, and gateway prefixes."""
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


def _parse_amount_rule(item: Any) -> dict[str, Any] | None:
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


def merchant_amount_rules(row: dict[str, Any] | None) -> list[dict[str, Any]]:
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


def upsert_amount_rule(
    rules: list[dict[str, Any]],
    amount_pt: int,
    category: str,
    kind: str = "",
    note: str = "",
) -> list[dict[str, Any]]:
    """Insert or update a price-keyed rule around amount_pt (keeps latest 20 entries)."""
    if amount_pt <= 0 or not (category or note):
        return list(rules)
    cleaned = [dict(r) for r in rules if abs(int(r.get("pt") or 0) - amount_pt) > 50]
    cleaned.append(
        {
            "pt": int(amount_pt),
            "category": category,
            "kind": kind or "free",
            "note": (note or "")[:80],
        }
    )
    return cleaned[-20:]


def _best_amount_rule(row: dict[str, Any], amount_pt: int) -> dict[str, Any] | None:
    rules = merchant_amount_rules(row)
    if amount_pt <= 0 or not rules:
        return None
    matches = [r for r in rules if abs(r["pt"] - amount_pt) <= AMOUNT_RULE_TOLERANCE_PT]
    return min(matches, key=lambda r: abs(r["pt"] - amount_pt)) if matches else None


def _has_conflicting_categories(row: dict[str, Any]) -> bool:
    try:
        counts = json.loads((row or {}).get("category_counts") or "{}")
        return isinstance(counts, dict) and len(counts) > 1
    except (TypeError, ValueError):
        return False


def resolve_merchant_defaults(
    row: dict[str, Any] | None, amount_pt: int = 0
) -> tuple[str, str, str]:
    """Resolve (category, default_kind, default_note) across fixed, per-amount, or auto modes."""
    if not row:
        return "", "", ""
    mode = (row.get("rule_mode") or "auto").strip()
    cat = row.get("category") or ""
    dkind = row.get("default_kind") or ""
    dnote = row.get("default_note") or ""
    if mode == "fixed":
        return cat, dkind, dnote
    if mode == "mixed":
        return cat, dkind, ""
    best = _best_amount_rule(row, amount_pt)
    if best:
        return best["category"] or cat, best["kind"] or dkind, best["note"] or dnote
    if mode == "variable" or _has_conflicting_categories(row):
        return "", "", ""
    return cat, dkind, dnote


def resolve_explicit_merchant_rule(
    row: dict[str, Any] | None, amount_pt: int = 0
) -> tuple[str, str, str]:
    """Resolve (category, default_kind, default_note) only for explicit rules, never auto."""
    if not row:
        return "", "", ""
    mode = (row.get("rule_mode") or "auto").strip()
    cat = row.get("category") or ""
    dkind = row.get("default_kind") or ""
    dnote = row.get("default_note") or ""
    if mode == "fixed":
        return cat, dkind, dnote
    if mode == "mixed":
        return cat, dkind, ""
    best = _best_amount_rule(row, amount_pt)
    if best:
        return best["category"] or cat, best["kind"] or dkind, best["note"] or dnote
    return "", "", ""


def merchant_aliases(row: dict[str, Any] | None) -> list[str]:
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


def merchant_candidates(
    spoken: str, merchants: list[dict[str, Any]]
) -> list[tuple[float, dict[str, Any]]]:
    """Rank fuzzy merchant candidates (score, row) with score >= 0.8."""
    key = merchant_key(spoken)
    if not key or not merchants:
        return []
    scored: list[tuple[float, dict[str, Any]]] = []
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
    scored.sort(
        key=lambda pair: (
            -pair[0],
            -(int(pair[1].get("count") or 0)),
            str(pair[1].get("RowKey") or ""),
        )
    )
    return scored


def match_merchant(
    spoken: str, merchants: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, bool]:
    """Match a spoken merchant name to a row: exact key, alias, then fuzzy (>= 0.8)."""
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
