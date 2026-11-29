"""Receipt-line JSON rewrite helpers for taxonomy delete, merge, and migration."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

from falousi.domain import policy


def _rewrite_receipt_lines(
    row: dict[str, Any], transform: Callable[[dict[str, Any]], bool]
) -> str | None:
    from falousi import planner

    rec = planner._parse_receipt_json(row)
    lines = (rec.get("lines") or ()) if rec else ()
    if not lines:
        return None
    changed = False
    for ln in lines:
        if isinstance(ln, dict) and transform(ln):
            changed = True
    return json.dumps(rec, ensure_ascii=False) if changed else None


def clear_deleted_lines(
    row: dict[str, Any], subtree_ids: set[str], subtree_paths: set[str]
) -> str | None:
    """Clear receipt line categories referencing any node in the deleted subtree."""

    def _clear(ln: dict[str, Any]) -> bool:
        if (
            ln.get("category_id") not in subtree_ids
            and policy.category_key(ln.get("category", "")) not in subtree_paths
        ):
            return False
        ln["category"] = ""
        ln["category_id"] = ""
        ln["category_source"] = ""
        return True

    return _rewrite_receipt_lines(row, _clear)


def merge_receipt_lines(
    row: dict[str, Any], src_id: str, src_key: str, tgt: dict[str, Any]
) -> str | None:
    """Reassign receipt lines matching `src_id` or legacy `src_key` to `tgt`."""

    def _repoint(ln: dict[str, Any]) -> bool:
        same_legacy = (
            not ln.get("category_id") and policy.category_key(ln.get("category", "")) == src_key
        )
        if ln.get("category_id") != src_id and not same_legacy:
            return False
        ln["category_id"] = tgt["id"]
        ln["category"] = tgt["canonical"]
        return True

    return _rewrite_receipt_lines(row, _repoint)


def link_line_categories(
    store: Any,
    tx: dict[str, Any],
    all_nodes: dict[str, dict[str, Any]],
    key_to_id: dict[str, str],
    now: datetime,
    ensure_chain: Callable[..., tuple[str, int]],
    load_nodes_fn: Callable[[Any], dict[str, dict[str, Any]]],
) -> tuple[str | None, int, dict[str, dict[str, Any]]]:
    """Ensure receipt lines have v2 `category_id` links, creating missing chain nodes if needed."""
    migrated = 0

    def _link(ln: dict[str, Any]) -> bool:
        nonlocal all_nodes, migrated
        lcat = (ln.get("category") or "").strip()
        if not lcat or ln.get("category_id") in all_nodes:
            return False
        cid = key_to_id.get(policy.category_key(lcat))
        if not cid and policy.stored_parts(lcat):
            cid, added = ensure_chain(store, policy.stored_parts(lcat), {}, key_to_id, now)
            migrated += added
            all_nodes = load_nodes_fn(store)
        if not cid or cid not in all_nodes:
            return False
        ln["category_id"] = cid
        ln["category"] = all_nodes[cid]["canonical"]
        return True

    rec_json = _rewrite_receipt_lines(tx, _link)
    return rec_json, migrated, all_nodes
