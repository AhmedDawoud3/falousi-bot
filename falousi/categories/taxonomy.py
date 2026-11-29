"""Delete/split operations, legacy-to-v2 migration, and full taxonomy facade exports."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from falousi.categories.taxonomy_lines import clear_deleted_lines, link_line_categories
from falousi.categories.taxonomy_mutations import (
    _apply_tree_change,
    _delete_node_row,
    _finish_tree_sync,
    _insert_v2_node,
    _reassign_merged_txs,
    _rename_patch,
    _validate_move,
    create_node,
    ensure_path,
    merge_nodes,
    move_node,
    rename_node,
)
from falousi.categories.taxonomy_nodes import (
    NODE_ID_RE,
    _chain_for,
    _find_name_match,
    _legacy_path_fields,
    _name_match_skip,
    _node_fallback_names,
    _node_shares_name,
    _norm_pair,
    _part_text,
    _refresh_all_nodes,
    _row_sync_patch,
    _sync_receipt_lines,
    _write_node,
    _write_tx,
    compute_paths,
    find_duplicate_sibling,
    find_pinned_conflict,
    is_descendant,
    is_node_id,
    load_nodes,
    make_node_id,
    normalize_node,
    resolve_node,
    sync_transaction_paths,
)
from falousi.domain import policy


def _clear_deleted_txs(
    store: Any,
    audit: Any,
    run_id: str,
    subtree_ids: set[str],
    subtree_paths: set[str],
    now: datetime | None,
) -> int:
    blank: dict[str, Any] = {
        "category": "",
        "category_id": "",
        "category_source": "",
        "category_confidence": 0.0,
        "category_reason": "",
        "category_rule_id": "",
        "category_needs_review": False,
    }
    moved = 0
    for row in store.rows("transactions", "deleted eq false"):
        row_hit = (
            row.get("category_id") in subtree_ids
            or policy.category_key(row.get("category", "")) in subtree_paths
        )
        patch: dict[str, Any] = dict(blank) if row_hit else {}
        rec_json = clear_deleted_lines(row, subtree_ids, subtree_paths)
        if rec_json:
            patch["receipt"] = rec_json
        if patch:
            _write_tx(store, audit, run_id, row["RowKey"], "delete_category", patch, now)
            moved += 1
    return moved


def delete_node(
    store: Any,
    audit: Any,
    run_id: str,
    node_id: str,
    *,
    now: datetime | None = None,
) -> int:
    """Delete a category subtree and clear category fields on affected transactions."""
    nodes = load_nodes(store)
    if node_id not in nodes:
        raise ValueError("unknown node_id")
    subtree_ids = {nid for nid in nodes if is_descendant(nodes, nid, node_id)}
    subtree_paths = {policy.category_key(nodes[nid]["canonical"]) for nid in subtree_ids}
    moved = _clear_deleted_txs(store, audit, run_id, subtree_ids, subtree_paths, now)
    for nid in sorted(subtree_ids, key=lambda i: -nodes[i]["depth"]):
        raw = store.get("categories", nid)
        if raw:
            _delete_node_row(store, audit, run_id, raw, now)
    return moved


def _split_reassign_patch(
    move: dict[str, Any],
    target: dict[str, Any],
    row: dict[str, Any],
) -> dict[str, Any]:
    return {
        "category_id": target["id"],
        "category": target["canonical"],
        "category_source": move.get("source") or row.get("category_source") or "ai",
        "category_reason": str(move.get("reason") or row.get("category_reason") or "")[:240],
        "category_needs_review": False,
    }


def split_leaf_node(
    store: Any,
    audit: Any,
    run_id: str,
    parent_id: str,
    children: Sequence[dict[str, Any]],
    reassignments: Sequence[dict[str, Any]],
    now: datetime | None,
) -> dict[str, dict[str, Any]]:
    """Create child categories under `parent_id` and reassign target rows in one audit run."""
    created = {
        str(s.get("key") or s.get("name_en") or s.get("name_ar")): create_node(
            store, audit, run_id, parent_id, s.get("name_en", ""), s.get("name_ar", ""), now
        )
        for s in children
    }
    for move in reassignments:
        target = created.get(move["target_child"])
        row = store.get("transactions", move["row_key"])
        if target and row and not row.get("deleted"):
            _write_tx(
                store,
                audit,
                run_id,
                row["RowKey"],
                "split_category",
                _split_reassign_patch(move, target, row),
                now,
            )
    return created


def _insert_legacy_part(
    store: Any,
    parent_id: str,
    part: str,
    raw: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    nodes = {nid: n for nid, n in load_nodes(store).items() if is_node_id(nid)}
    clean_en = _part_text(raw.get("name_en") or part)
    clean_ar = _part_text(raw.get("name") or part)
    return _insert_v2_node(
        store,
        None,
        "",
        nodes,
        parent_id,
        clean_en,
        clean_ar,
        now,
        pinned=bool(raw.get("pinned", False)),
        description=raw.get("description", ""),
        limit_pt=int(raw.get("limit_pt") or 0),
    )


def _ensure_legacy_chain(
    store: Any,
    parts: Sequence[str],
    raw_by_key: dict[str, dict[str, Any]],
    key_to_id: dict[str, str],
    now: datetime,
) -> tuple[str, int]:
    parent_id, built_parts, migrated = "", [], 0
    for part in parts:
        built_parts.append(part)
        ckey = policy.category_key(policy.CATEGORY_SEP.join(built_parts))
        if ckey in key_to_id:
            parent_id = key_to_id[ckey]
            continue
        raw = raw_by_key.get(ckey, {})
        node = _insert_legacy_part(store, parent_id, part, raw, now)
        key_to_id[ckey] = parent_id = node["id"]
        if ckey in raw_by_key and not is_node_id(raw["RowKey"]):
            store.delete("categories", raw["RowKey"])
        migrated += 1
    return parent_id, migrated


def _migrate_legacy_rows(
    store: Any,
    legacy: Sequence[dict[str, Any]],
    key_to_id: dict[str, str],
    now: datetime,
) -> int:
    raw_by_key = {policy.category_key(r.get("canonical") or r["RowKey"]): r for r in legacy}
    migrated = 0
    ordered = sorted(
        legacy, key=lambda r: len(policy.stored_parts(r.get("canonical") or r["RowKey"]))
    )
    for row in ordered:
        parts = policy.stored_parts(row.get("canonical") or row["RowKey"])
        if not parts:
            store.delete("categories", row["RowKey"])
            continue
        migrated += _ensure_legacy_chain(store, parts, raw_by_key, key_to_id, now)[1]
    return migrated


def _link_tx_categories(
    store: Any,
    all_nodes: dict[str, dict[str, Any]],
    key_to_id: dict[str, str],
    now: datetime,
) -> tuple[int, int]:
    migrated, linked = 0, 0
    for tx in store.rows("transactions", "deleted eq false"):
        patch: dict[str, Any] = {}
        cat = (tx.get("category") or "").strip()
        if cat and tx.get("category_id") not in all_nodes:
            ckey = policy.category_key(cat)
            cid = key_to_id.get(ckey)
            if not cid and policy.stored_parts(cat):
                cid, added = _ensure_legacy_chain(
                    store, policy.stored_parts(cat), {}, key_to_id, now
                )
                migrated += added
                all_nodes = load_nodes(store)
            if cid and cid in all_nodes:
                patch = {"category_id": cid, "category": all_nodes[cid]["canonical"]}
        rec_json, line_added, all_nodes = link_line_categories(
            store, tx, all_nodes, key_to_id, now, _ensure_legacy_chain, load_nodes
        )
        migrated += line_added
        if rec_json:
            patch["receipt"] = rec_json
        if patch:
            store.merge("transactions", tx["RowKey"], patch)
            linked += 1
    return migrated, linked


def migrate_categories_v2(store: Any, now: datetime | None = None) -> dict[str, int]:
    """Idempotently migrate legacy path-keyed category rows and link `category_id`."""
    now = now or datetime.now(UTC)
    rows = store.rows("categories")
    legacy = [r for r in rows if not is_node_id(r["RowKey"])]
    v2_nodes = compute_paths([r for r in rows if is_node_id(r["RowKey"])])
    key_to_id = {
        policy.category_key(n["canonical"]): nid for nid, n in v2_nodes.items() if n["canonical"]
    }
    migrated = _migrate_legacy_rows(store, legacy, key_to_id, now)
    all_nodes = load_nodes(store)
    for nid, n in all_nodes.items():
        key_to_id.setdefault(policy.category_key(n["canonical"]), nid)
    extra_nodes, linked = _link_tx_categories(store, all_nodes, key_to_id, now)
    return {"migrated_nodes": migrated + extra_nodes, "linked_transactions": linked}


__all__ = [
    "NODE_ID_RE",
    "_apply_tree_change",
    "_chain_for",
    "_clear_deleted_txs",
    "_delete_node_row",
    "_ensure_legacy_chain",
    "_find_name_match",
    "_finish_tree_sync",
    "_insert_legacy_part",
    "_insert_v2_node",
    "_legacy_path_fields",
    "_link_tx_categories",
    "_migrate_legacy_rows",
    "_name_match_skip",
    "_node_fallback_names",
    "_node_shares_name",
    "_norm_pair",
    "_part_text",
    "_reassign_merged_txs",
    "_refresh_all_nodes",
    "_rename_patch",
    "_row_sync_patch",
    "_split_reassign_patch",
    "_sync_receipt_lines",
    "_validate_move",
    "_write_node",
    "_write_tx",
    "compute_paths",
    "create_node",
    "delete_node",
    "ensure_path",
    "find_duplicate_sibling",
    "find_pinned_conflict",
    "is_descendant",
    "is_node_id",
    "load_nodes",
    "make_node_id",
    "merge_nodes",
    "migrate_categories_v2",
    "move_node",
    "normalize_node",
    "rename_node",
    "resolve_node",
    "split_leaf_node",
    "sync_transaction_paths",
]
