"""Category rule UI views and automatic merchant-rule suggestion detection."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from falousi.domain import policy

SUGGEST_MIN_DEFAULT = 3


def _parse_json_dict(raw: Any) -> dict[str, Any]:
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _row_merchant_key(row: dict[str, Any]) -> str:
    return row.get("merchant_key") or policy.merchant_key(row.get("merchant") or "")


def _has_merchant_rule(rules: Sequence[dict[str, Any]], mk: str) -> bool:
    return any(
        rule.get("enabled", True)
        and rule.get("match_type") in ("merchant", "merchant_amount")
        and policy.merchant_key(rule.get("pattern") or "") == mk
        for rule in rules or ()
    )


def _has_open_rule_proposal(open_proposals: Sequence[dict[str, Any]], mk: str) -> bool:
    for prop in open_proposals or ():
        if prop.get("status") != "open" or prop.get("type") != "cat_rule_suggest":
            continue
        if policy.merchant_key(_parse_json_dict(prop.get("payload")).get("pattern") or "") == mk:
            return True
    return False


def _consistent_merchant_hits(
    all_txs: Sequence[dict[str, Any]],
    mk: str,
    assigned_cat_id: str,
    row_key: Any,
) -> int:
    count = 0
    for tx in all_txs:
        if tx.get("deleted") or _row_merchant_key(tx) != mk:
            continue
        if tx.get("category_id") == assigned_cat_id or tx.get("RowKey") == row_key:
            count += 1
    return count


def _suggestion_dict(
    merchant: str,
    mk: str,
    assigned_cat_id: str,
    hits: int,
    node: dict[str, Any],
) -> dict[str, Any]:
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


def list_views(store: Any, nodes: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Return sorted formatted rule views without duplicating route mapping logic."""
    rows = sorted(
        store.rows("catrules"),
        key=lambda r: (int(r.get("priority") or 100), r.get("name", "")),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        nid = r.get("target_category_id") or ""
        node = nodes.get(nid) or {}
        out.append(
            {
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
            }
        )
    return out


def detect_rule_suggestion(
    row: dict[str, Any],
    assigned_cat_id: str,
    all_txs: Sequence[dict[str, Any]],
    *,
    rules: Sequence[dict[str, Any]] = (),
    open_proposals: Sequence[dict[str, Any]] = (),
    min_hits: int = SUGGEST_MIN_DEFAULT,
    nodes_by_id: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Suggest a merchant rule once `min_hits` consistent assignments accumulate."""
    merchant = (row.get("merchant") or "").strip()
    mk = _row_merchant_key(row)
    if (
        not mk
        or not assigned_cat_id
        or _has_merchant_rule(rules, mk)
        or _has_open_rule_proposal(open_proposals, mk)
    ):
        return None
    hits = _consistent_merchant_hits(all_txs, mk, assigned_cat_id, row.get("RowKey"))
    if hits < max(2, int(min_hits)):
        return None
    return _suggestion_dict(
        merchant, mk, assigned_cat_id, hits, (nodes_by_id or {}).get(assigned_cat_id) or {}
    )
