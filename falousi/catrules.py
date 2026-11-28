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


def _parse_json_dict(raw):
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _receipt_item_text(row):
    rec = _parse_json_dict((row or {}).get("receipt"))
    lines = rec.get("lines") or ()
    return " ".join(str(ln.get("name") or ln.get("original") or "") for ln in lines if isinstance(ln, dict))


def _row_search_text(row):
    parts = (row.get("note") or "", row.get("merchant") or "", _receipt_item_text(row))
    return " ".join(p for p in parts if p).strip()


def _parse_bound(val):
    return None if val in (None, "", 0) else int(val)


def _bounds_ok(amount_pt, lo, hi):
    if lo is not None and hi is not None and lo == hi:
        return abs(amount_pt - lo) <= policy.AMOUNT_RULE_TOLERANCE_PT
    return (lo is None or amount_pt >= lo) and (hi is None or amount_pt <= hi)


def _amount_in_bounds(amount_pt, rule):
    lo = _parse_bound(rule.get("min_amount_pt"))
    hi = _parse_bound(rule.get("max_amount_pt"))
    if lo is None and hi is None:
        return True
    return amount_pt > 0 and _bounds_ok(amount_pt, lo, hi)


def _row_merchant_key(row):
    return row.get("merchant_key") or policy.merchant_key(row.get("merchant") or "")


def _matches_merchant(row, pattern, merchants_by_key):
    pat_key = policy.merchant_key(pattern)
    if not pat_key:
        return False
    row_mk = _row_merchant_key(row)
    if row_mk == pat_key or pat_key == policy.merchant_key(row.get("note") or ""):
        return True
    mrow = merchants_by_key.get(row_mk)
    return bool(mrow and any((policy.merchant_key(a) or a) == pat_key for a in policy.merchant_aliases(mrow)))


def _match_regex(pattern, text):
    try:
        return bool(re.search(pattern, text, re.IGNORECASE))
    except re.error:
        return False


def _match_pattern(row, mtype, pattern, amount_pt, merchants_by_key):
    if mtype == "merchant":
        return _matches_merchant(row, pattern, merchants_by_key)
    if mtype == "merchant_amount":
        return amount_pt > 0 and _matches_merchant(row, pattern, merchants_by_key)
    if mtype == "keyword":
        needle = policy.normalize(pattern)
        return bool(needle and needle in policy.normalize(_row_search_text(row)))
    if mtype == "regex":
        return _match_regex(pattern, _row_search_text(row))
    return False


def _rule_matches_row(row, rule, merchants_by_key):
    if not rule.get("enabled", True):
        return False
    kf = (rule.get("kind_filter") or "").strip()
    if kf and row.get("kind") != kf:
        return False
    amount_pt = int(row.get("amount_pt") or 0)
    pattern = str(rule.get("pattern") or "").strip()
    if not pattern or not _amount_in_bounds(amount_pt, rule):
        return False
    return _match_pattern(row, rule.get("match_type"), pattern, amount_pt, merchants_by_key)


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
    mk = _row_merchant_key(row)
    mrow = merchants_by_key.get(mk)
    cat, _, _ = policy.resolve_explicit_merchant_rule(mrow, int(row.get("amount_pt") or 0)) if mrow else ("", "", "")
    if not cat:
        return None
    tid, tpath = _resolve_target(cat, nodes_by_id)
    return RuleMatch(rule_id=f"merchant:{mk}", scope="exact", target_category_id=tid, target_path=tpath, reason=f"Matched merchant rule: {mrow.get('name') or mk}")


def _lesson_matches(les, note_norm, row_kind):
    if not les.get("category"):
        return False
    lkind = les.get("kind", "free")
    if lkind != row_kind and not (row_kind == "refund" and lkind == "free"):
        return False
    keys = (les.get("was") or "", les.get("note") or "")
    return any(note_norm == policy.normalize(x) for x in keys if x)


def _lesson_fallback(row, lessons, nodes_by_id):
    note_norm = policy.normalize(row.get("note") or "")
    if not note_norm or not lessons:
        return None
    row_kind = row.get("kind", "free")
    hits = [les for les in lessons if _lesson_matches(les, note_norm, row_kind)]
    if not hits:
        return None
    best = max(hits, key=lambda item: item.get("updated_utc", ""))
    tid, tpath = _resolve_target(best["category"], nodes_by_id)
    return RuleMatch(rule_id=f"lesson:{best.get('RowKey') or note_norm}", scope="exact", target_category_id=tid, target_path=tpath, reason="Matched owner correction")


def _rule_sort_key(rule):
    return (int(rule.get("priority") or 100), 0 if rule.get("scope") == "exact" else 1, str(rule.get("RowKey") or ""))


def _first_custom_rule_match(row, rules, merchants_by_key, nodes_by_id):
    for rule in sorted(rules or (), key=_rule_sort_key):
        if not _rule_matches_row(row, rule, merchants_by_key):
            continue
        tid, tpath = _resolve_target(rule.get("target_category_id") or "", nodes_by_id)
        if tid:
            return RuleMatch(
                rule_id=str(rule.get("RowKey") or ""),
                scope="subtree" if rule.get("scope") == "subtree" else "exact",
                target_category_id=tid,
                target_path=tpath,
                reason=f"Matched rule: {rule.get('name') or rule.get('pattern')}",
            )
    return None


def evaluate_rules(row, rules, *, merchants=(), lessons=(), nodes_by_id=None):
    """Return highest-priority matching RuleMatch (exact or subtree), or None."""
    if not row:
        return None
    merchants_by_key = {m["RowKey"]: m for m in merchants if m.get("RowKey")}
    return (
        _first_custom_rule_match(row, rules, merchants_by_key, nodes_by_id)
        or _explicit_merchant_fallback(row, merchants_by_key, nodes_by_id)
        or _lesson_fallback(row, lessons, nodes_by_id)
    )


def test_rule_against_rows(rule, rows, merchants=()):
    merchants_by_key = {m["RowKey"]: m for m in merchants if m.get("RowKey")}
    return [row for row in rows if not row.get("deleted") and _rule_matches_row(row, rule, merchants_by_key)]


def _has_merchant_rule(rules, mk):
    return any(
        rule.get("enabled", True)
        and rule.get("match_type") in ("merchant", "merchant_amount")
        and policy.merchant_key(rule.get("pattern") or "") == mk
        for rule in rules or ()
    )


def _has_open_rule_proposal(open_proposals, mk):
    for prop in open_proposals or ():
        if prop.get("status") != "open" or prop.get("type") != "cat_rule_suggest":
            continue
        if policy.merchant_key(_parse_json_dict(prop.get("payload")).get("pattern") or "") == mk:
            return True
    return False


def _consistent_merchant_hits(all_txs, mk, assigned_cat_id, row_key):
    count = 0
    for tx in all_txs:
        if tx.get("deleted") or _row_merchant_key(tx) != mk:
            continue
        if tx.get("category_id") == assigned_cat_id or tx.get("RowKey") == row_key:
            count += 1
    return count


def _suggestion_dict(merchant, mk, assigned_cat_id, hits, node):
    label = node.get("name_en") or node.get("canonical") or assigned_cat_id
    pat = merchant or mk
    return {
        "name": f"{pat} → {label}",
        "match_type": "merchant",
        "pattern": pat,
        "scope": "exact",
        "target_category_id": assigned_cat_id,
        "target_path": node.get("canonical") or "",
        "hits": hits,
    }


def list_views(store, nodes):
    """Return sorted formatted rule views without duplicating route mapping logic."""
    rows = sorted(store.rows("catrules"), key=lambda r: (int(r.get("priority") or 100), r.get("name", "")))
    out = []
    for r in rows:
        nid = r.get("target_category_id") or ""
        node = nodes.get(nid) or {}
        out.append({
            "id": r["RowKey"],
            "name": r.get("name") or r.get("pattern") or "",
            "match_type": r.get("match_type") or "keyword",
            "pattern": r.get("pattern") or "",
            "scope": r.get("scope") or "exact",
            "target_category_id": nid,
            "target_path": node.get("canonical") or nid,
            "target_path_en": node.get("canonical_en") or node.get("canonical") or nid,
            "priority": int(r.get("priority") or 100),
            "min_amount_pt": r.get("min_amount_pt"),
            "max_amount_pt": r.get("max_amount_pt"),
            "kind_filter": r.get("kind_filter") or "",
            "enabled": bool(r.get("enabled", True)),
            "hits": int(r.get("hits") or 0),
        })
    return out


def detect_rule_suggestion(row, assigned_cat_id, all_txs, *, rules=(), open_proposals=(), min_hits=SUGGEST_MIN_DEFAULT, nodes_by_id=None):
    """Suggest a merchant rule once `min_hits` consistent assignments accumulate without an existing rule or open proposal."""
    merchant = (row.get("merchant") or "").strip()
    mk = _row_merchant_key(row)
    if not mk or not assigned_cat_id or _has_merchant_rule(rules, mk) or _has_open_rule_proposal(open_proposals, mk):
        return None
    hits = _consistent_merchant_hits(all_txs, mk, assigned_cat_id, row.get("RowKey"))
    if hits < max(2, int(min_hits)):
        return None
    return _suggestion_dict(merchant, mk, assigned_cat_id, hits, (nodes_by_id or {}).get(assigned_cat_id) or {})
