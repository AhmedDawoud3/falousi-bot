"""Pure deterministic category rules engine: exact locks, subtree constraints, and rule suggestions."""

import json
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from falousi import policy

MATCH_TYPES = ("merchant", "keyword", "merchant_amount", "regex")
RULE_SCOPES = ("exact", "subtree")
SUGGEST_MIN_DEFAULT = 3


@dataclass(frozen=True)
class RuleMatch:
    rule_id: str
    scope: str
    target_category_id: str
    target_path: str
    reason: str


class CategoryRuleInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    match_type: Literal["merchant", "keyword", "merchant_amount", "regex"]
    pattern: str = Field(min_length=1, max_length=120)
    scope: Literal["exact", "subtree"] = "exact"
    target_category_id: str = Field(min_length=1, max_length=80)
    priority: int = Field(default=100, ge=1, le=9999)
    min_amount_pt: int | None = Field(default=None, ge=0)
    max_amount_pt: int | None = Field(default=None, ge=0)
    kind_filter: Literal["", "free", "fixed", "goal", "refund"] = ""
    enabled: bool = True

    @field_validator("name", "pattern", "target_category_id", mode="before")
    @classmethod
    def strip_text(cls, value):
        return str(value or "").strip()

    @field_validator("pattern")
    @classmethod
    def validate_regex(cls, value, info):
        if info.data.get("match_type") == "regex":
            try:
                re.compile(value, re.IGNORECASE)
            except re.error as err:
                raise ValueError(f"invalid regex: {err}") from err
        return value


def _receipt_item_text(row):
    raw = (row or {}).get("receipt")
    if not raw:
        return ""
    try:
        rec = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return ""
    lines = rec.get("lines") or () if isinstance(rec, dict) else ()
    return " ".join(str(ln.get("name") or ln.get("original") or "") for ln in lines if isinstance(ln, dict))


def _row_search_text(row):
    parts = [row.get("note") or "", row.get("merchant") or "", _receipt_item_text(row)]
    return " ".join(p for p in parts if p).strip()


def _amount_in_bounds(amount_pt, rule):
    lo = rule.get("min_amount_pt")
    hi = rule.get("max_amount_pt")
    if lo is None and hi is None:
        return True
    if amount_pt <= 0:
        return False
    if lo is not None and hi is not None and int(lo) == int(hi):
        return abs(amount_pt - int(lo)) <= policy.AMOUNT_RULE_TOLERANCE_PT
    if lo is not None and amount_pt < int(lo):
        return False
    return not (hi is not None and amount_pt > int(hi))


def _matches_merchant(row, pattern, merchants_by_key):
    pat_key = policy.merchant_key(pattern)
    if not pat_key:
        return False
    row_mk = row.get("merchant_key") or policy.merchant_key(row.get("merchant") or "")
    if row_mk == pat_key:
        return True
    mrow = merchants_by_key.get(row_mk)
    if mrow and any((policy.merchant_key(a) or a) == pat_key for a in policy.merchant_aliases(mrow)):
        return True
    return pat_key == policy.merchant_key(row.get("note") or "")


def _rule_matches_row(row, rule, merchants_by_key):
    if not rule.get("enabled", True):
        return False
    kf = (rule.get("kind_filter") or "").strip()
    if kf and row.get("kind") != kf:
        return False
    amount_pt = int(row.get("amount_pt") or 0)
    if not _amount_in_bounds(amount_pt, rule):
        return False
    mtype = rule.get("match_type")
    pattern = str(rule.get("pattern") or "").strip()
    if not pattern:
        return False
    if mtype == "merchant":
        return _matches_merchant(row, pattern, merchants_by_key)
    if mtype == "merchant_amount":
        return amount_pt > 0 and _matches_merchant(row, pattern, merchants_by_key)
    if mtype == "keyword":
        hay = policy.normalize(_row_search_text(row))
        needle = policy.normalize(pattern)
        return bool(needle and needle in hay)
    if mtype == "regex":
        try:
            return bool(re.search(pattern, _row_search_text(row), re.IGNORECASE))
        except re.error:
            return False
    return False


def _resolve_target(target_ref, nodes_by_id):
    if not target_ref:
        return "", ""
    if nodes_by_id and target_ref in nodes_by_id:
        return target_ref, nodes_by_id[target_ref]["canonical"]
    if nodes_by_id:
        tkey = policy.category_key(target_ref)
        for nid, node in nodes_by_id.items():
            if tkey and tkey == policy.category_key(node["canonical"]):
                return nid, node["canonical"]
    return target_ref, target_ref


def _explicit_merchant_fallback(row, merchants_by_key, nodes_by_id):
    mk = row.get("merchant_key") or policy.merchant_key(row.get("merchant") or "")
    mrow = merchants_by_key.get(mk)
    if not mrow:
        return None
    cat, _, _ = policy.resolve_explicit_merchant_rule(mrow, int(row.get("amount_pt") or 0))
    if not cat:
        return None
    tid, tpath = _resolve_target(cat, nodes_by_id)
    return RuleMatch(rule_id=f"merchant:{mk}", scope="exact", target_category_id=tid, target_path=tpath, reason=f"Matched merchant rule: {mrow.get('name') or mk}")


def _lesson_fallback(row, lessons, nodes_by_id):
    note_norm = policy.normalize(row.get("note") or "")
    row_kind = row.get("kind", "free")
    if not note_norm or not lessons:
        return None
    hits = [
        les for les in lessons
        if les.get("category")
        and (les.get("kind", "free") == row_kind or (row_kind == "refund" and les.get("kind", "free") == "free"))
        and note_norm in {policy.normalize(x) for x in (les.get("was") or "", les.get("note") or "") if x}
    ]
    if not hits:
        return None
    best = max(hits, key=lambda item: item.get("updated_utc", ""))
    tid, tpath = _resolve_target(best["category"], nodes_by_id)
    return RuleMatch(rule_id=f"lesson:{best.get('RowKey') or note_norm}", scope="exact", target_category_id=tid, target_path=tpath, reason="Matched owner correction")


def evaluate_rules(row, rules, *, merchants=(), lessons=(), nodes_by_id=None):
    """Return highest-priority matching RuleMatch (exact or subtree), or None."""
    if not row:
        return None
    merchants_by_key = {m["RowKey"]: m for m in merchants if m.get("RowKey")}
    ordered = sorted(rules or (), key=lambda r: (int(r.get("priority") or 100), 0 if r.get("scope") == "exact" else 1, str(r.get("RowKey") or "")))
    for rule in ordered:
        if _rule_matches_row(row, rule, merchants_by_key):
            tid, tpath = _resolve_target(rule.get("target_category_id") or "", nodes_by_id)
            if tid:
                return RuleMatch(
                    rule_id=str(rule.get("RowKey") or ""),
                    scope="subtree" if rule.get("scope") == "subtree" else "exact",
                    target_category_id=tid,
                    target_path=tpath,
                    reason=f"Matched rule: {rule.get('name') or rule.get('pattern')}",
                )
    return _explicit_merchant_fallback(row, merchants_by_key, nodes_by_id) or _lesson_fallback(row, lessons, nodes_by_id)


def test_rule_against_rows(rule, rows, merchants=()):
    merchants_by_key = {m["RowKey"]: m for m in merchants if m.get("RowKey")}
    return [row for row in rows if not row.get("deleted") and _rule_matches_row(row, rule, merchants_by_key)]


def detect_rule_suggestion(row, assigned_cat_id, all_txs, *, rules=(), open_proposals=(), min_hits=SUGGEST_MIN_DEFAULT, nodes_by_id=None):
    """Suggest a merchant rule once `min_hits` consistent assignments accumulate without an existing rule or open proposal."""
    merchant = (row.get("merchant") or "").strip()
    mk = row.get("merchant_key") or policy.merchant_key(merchant)
    if not mk or not assigned_cat_id:
        return None
    for rule in rules or ():
        if rule.get("enabled", True) and rule.get("match_type") in ("merchant", "merchant_amount") and policy.merchant_key(rule.get("pattern") or "") == mk:
            return None
    for prop in open_proposals or ():
        if prop.get("status") == "open" and prop.get("type") == "cat_rule_suggest":
            try:
                p = json.loads(prop.get("payload") or "{}")
            except (TypeError, ValueError):
                p = {}
            if policy.merchant_key(p.get("pattern") or "") == mk:
                return None
    matches = [
        tx for tx in all_txs
        if not tx.get("deleted") and (tx.get("merchant_key") or policy.merchant_key(tx.get("merchant") or "")) == mk
    ]
    consistent = [tx for tx in matches if (tx.get("category_id") or "") == assigned_cat_id or tx.get("RowKey") == row.get("RowKey")]
    if len(consistent) < max(2, int(min_hits)):
        return None
    node = (nodes_by_id or {}).get(assigned_cat_id) or {}
    return {
        "name": f"{merchant or mk} → {node.get('name_en') or node.get('canonical') or assigned_cat_id}",
        "match_type": "merchant",
        "pattern": merchant or mk,
        "scope": "exact",
        "target_category_id": assigned_cat_id,
        "target_path": node.get("canonical") or "",
        "hits": len(consistent),
    }
