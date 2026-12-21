"""Canonical bilingual merchant identity, alias indexing, and duplicate clustering."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any
from uuid import uuid4

from falousi.domain.merchants import merchant_aliases, merchant_key

CANONICAL_ID_RE = re.compile(r"^mer_[0-9a-f]{8}$")
_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_GATEWAY_LABEL_RE = re.compile(
    r"^\s*(?:fawry|paymob|geidea|mpgs|instapay)\s*[*:/-]|^\s*pos\s+",
    re.IGNORECASE,
)
_ALL_CAPS_WORD_RE = re.compile(r"^[A-Z]{2,}(?:[0-9*.-]*)$")


def new_merchant_id() -> str:
    """Generate an opaque canonical merchant ID (`mer_<8hex>`)."""
    return f"mer_{uuid4().hex[:8]}"


def is_canonical_id(key: Any) -> bool:
    """Return True when `key` matches the opaque `mer_<8hex>` canonical format."""
    return bool(CANONICAL_ID_RE.match(str(key or "").strip()))


def merchant_display_name(row: dict[str, Any] | None, lang: str = "ar") -> str:
    """Pick the best display name for `lang` ('ar' or 'en') without post-hoc translation."""
    if not row:
        return ""
    primary = str(row.get("name_ar" if lang == "ar" else "name_en") or "").strip()
    secondary = str(row.get("name_en" if lang == "ar" else "name_ar") or "").strip()
    fallback = str(row.get("name") or "").strip()
    return primary or fallback or secondary


def is_raw_bank_label(text: Any) -> bool:
    """Return True when `text` looks like a raw gateway/POS/ALL-CAPS bank SMS payee."""
    raw = str(text or "").strip()
    if not raw or _ARABIC_RE.search(raw):
        return False
    if _GATEWAY_LABEL_RE.search(raw):
        return True
    cleaned = re.sub(r"[^A-Za-z0-9\s]", " ", raw)
    tokens = [tok for tok in cleaned.split() if tok]
    if len(tokens) < 3:
        return False
    caps_words = sum(1 for tok in tokens if _ALL_CAPS_WORD_RE.match(tok))
    return caps_words >= 3 and caps_words / len(tokens) >= 0.75


def _row_keys(row: dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    rk = str(row.get("RowKey") or "").strip()
    if rk:
        keys.add(rk)
    for field in ("name", "name_en", "name_ar"):
        mk = merchant_key(row.get(field) or "")
        if mk:
            keys.add(mk)
    for alias in merchant_aliases(row):
        ak = merchant_key(alias) or str(alias).strip()
        if ak:
            keys.add(ak)
    return keys


def _resolve_target(row_key: str, by_rk: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    seen: set[str] = set()
    cur_key = row_key
    while cur_key and cur_key not in seen:
        seen.add(cur_key)
        row = by_rk.get(cur_key)
        if not row:
            return None
        redirect = str(row.get("merged_into") or "").strip()
        if not redirect:
            return row
        cur_key = redirect
    return None


def build_alias_index(merchants: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map every RowKey, normalized name/name_en/name_ar, and alias to its canonical row."""
    by_rk = {str(r.get("RowKey") or "").strip(): r for r in merchants if r.get("RowKey")}
    index: dict[str, dict[str, Any]] = {}
    for row in merchants:
        rk = str(row.get("RowKey") or "").strip()
        target = _resolve_target(rk, by_rk)
        if not target:
            continue
        index[rk] = target
        for key in _row_keys(row):
            index.setdefault(key, target)
    return index


def _canonical_rows(merchants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in merchants if not str(row.get("merged_into") or "").strip()]


def _similarity(left: str, right: str) -> float:
    ratio = SequenceMatcher(None, left, right).ratio()
    if len(left) >= 3 and len(right) >= 3 and (left in right or right in left):
        contain = 0.8 + 0.2 * (min(len(left), len(right)) / max(len(left), len(right)))
        return max(ratio, contain)
    return ratio


def _candidate_score(key: str, row: dict[str, Any]) -> float:
    return max((_similarity(key, cand) for cand in _row_keys(row)), default=0.0)


def _fuzzy_candidates_v2(
    key: str, rows: list[dict[str, Any]]
) -> list[tuple[float, dict[str, Any]]]:
    scored = [(score, row) for row in rows if (score := _candidate_score(key, row)) >= 0.8]
    scored.sort(
        key=lambda pair: (
            -pair[0],
            -int(pair[1].get("count") or 0),
            str(pair[1].get("RowKey") or ""),
        )
    )
    return scored


def _exact_index_hit(
    text: str, index: dict[str, dict[str, Any]]
) -> tuple[dict[str, Any] | None, str]:
    if text in index:
        return index[text], ""
    key = merchant_key(text)
    if key and key in index:
        return index[key], key
    return None, key


def match_merchant_v2(
    raw: str, merchants: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, bool]:
    """Resolve raw text or canonical ID to one merchant row; returns `(row, is_ambiguous)`."""
    text = str(raw or "").strip()
    if not text or not merchants:
        return None, False
    hit, key = _exact_index_hit(text, build_alias_index(merchants))
    if hit is not None:
        return hit, False
    candidates = _fuzzy_candidates_v2(key, _canonical_rows(merchants)) if key else []
    if not candidates:
        return None, False
    is_amb = len(candidates) >= 2 and (candidates[0][0] - candidates[1][0]) <= 0.05 + 1e-9
    return (None, True) if is_amb else (candidates[0][1], False)


def _pair_reason(left: dict[str, Any], right: dict[str, Any]) -> tuple[str, float] | None:
    left_keys = _row_keys(left)
    right_keys = _row_keys(right)
    shared = left_keys & right_keys
    if shared:
        return f"shared_alias:{sorted(shared)[0]}", 1.0
    l_name = merchant_key(left.get("name_en") or left.get("name") or "")
    r_name = merchant_key(right.get("name_en") or right.get("name") or "")
    if not (l_name and r_name):
        return None
    score = _similarity(l_name, r_name)
    if score >= 0.86:
        return "fuzzy_name", round(score, 3)
    return None


def _cluster_rank(row: dict[str, Any]) -> tuple[int, int, int, str]:
    is_canon = 1 if is_canonical_id(row.get("RowKey")) else 0
    bilingual = int(bool(row.get("name_en")) and bool(row.get("name_ar")))
    count = int(row.get("count") or 0)
    return (-is_canon, -bilingual, -count, str(row.get("RowKey") or ""))


def _find_root(parent: dict[str, str], item: str) -> str:
    while parent[item] != item:
        parent[item] = parent[parent[item]]
        item = parent[item]
    return item


def _collect_pair_reasons(
    active: list[dict[str, Any]], parent: dict[str, str]
) -> dict[tuple[str, str], tuple[str, float]]:
    reasons: dict[tuple[str, str], tuple[str, float]] = {}
    for i, left in enumerate(active):
        lk = str(left.get("RowKey") or "")
        for right in active[i + 1 :]:
            rk = str(right.get("RowKey") or "")
            hit = _pair_reason(left, right) if (lk and rk) else None
            if hit is None:
                continue
            rl, rr = _find_root(parent, lk), _find_root(parent, rk)
            if rl != rr:
                parent[rr] = rl
            reasons[(lk, rk)] = hit
    return reasons


def _cluster_reason(
    row_keys: set[str], reasons: dict[tuple[str, str], tuple[str, float]]
) -> tuple[str, float]:
    for (lk, rk), info in reasons.items():
        if lk in row_keys and rk in row_keys:
            return info
    return "shared_alias", 1.0


def detect_duplicate_clusters(merchants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cluster duplicate merchant rows deterministically by shared alias or high similarity."""
    active = _canonical_rows(merchants)
    parent = {str(r["RowKey"]): str(r["RowKey"]) for r in active if r.get("RowKey")}
    reasons = _collect_pair_reasons(active, parent)
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in active:
        rk = str(row.get("RowKey") or "")
        if rk:
            groups.setdefault(_find_root(parent, rk), []).append(row)
    clusters: list[dict[str, Any]] = []
    for rows in groups.values():
        if len(rows) < 2:
            continue
        ranked = sorted(rows, key=_cluster_rank)
        rsn, conf = _cluster_reason({str(r["RowKey"]) for r in rows}, reasons)
        clusters.append(
            {"target": ranked[0], "sources": ranked[1:], "reason": rsn, "confidence": conf}
        )
    return clusters


def _infer_bilingual_names(name: str, name_ar: str, name_en: str) -> tuple[str, str]:
    has_ar = bool(_ARABIC_RE.search(name))
    if name and not name_ar and has_ar:
        name_ar = name
    if name and not name_en and not has_ar and _LATIN_RE.search(name):
        name_en = name
    return name_ar, name_en


def _collect_aliases(row: dict[str, Any], variants: tuple[Any, ...]) -> list[str]:
    aliases = list(merchant_aliases(row))
    for variant in variants:
        vk = merchant_key(variant)
        if vk and vk not in aliases:
            aliases.append(vk)
    return aliases


def ensure_bilingual_fields(row: dict[str, Any]) -> dict[str, Any]:
    """Return a normalized dict adding `name_en`, `name_ar`, and self-key inside `aliases`."""
    name = str(row.get("name") or "").strip()
    name_ar, name_en = _infer_bilingual_names(
        name,
        str(row.get("name_ar") or "").strip(),
        str(row.get("name_en") or "").strip(),
    )
    aliases = _collect_aliases(row, (row.get("RowKey"), name, name_en, name_ar))
    return {
        **row,
        "name": name or name_en or name_ar,
        "name_en": name_en,
        "name_ar": name_ar,
        "aliases": aliases,
    }
