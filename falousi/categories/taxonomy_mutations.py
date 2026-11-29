"""Audit-backed category tree mutations: create, rename, move, and merge."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from falousi.categories.taxonomy_lines import merge_receipt_lines
from falousi.categories.taxonomy_nodes import (
    _part_text,
    _refresh_all_nodes,
    _write_node,
    _write_tx,
    find_duplicate_sibling,
    is_descendant,
    load_nodes,
    make_node_id,
    resolve_node,
    sync_transaction_paths,
)
from falousi.domain import policy


def _insert_v2_node(
    store: Any,
    audit: Any,
    run_id: str,
    nodes: dict[str, dict[str, Any]],
    parent_id: str,
    name_en: str,
    name_ar: str,
    now: datetime | None,
    *,
    pinned: bool = False,
    description: str = "",
    limit_pt: int = 0,
    write: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    parent_node = nodes.get(parent_id)
    canonical = (
        policy.CATEGORY_SEP.join([parent_node["canonical"], name_ar]) if parent_node else name_ar
    )
    canonical_en = (
        policy.CATEGORY_SEP.join([parent_node["canonical_en"], name_en]) if parent_node else name_en
    )
    nid = make_node_id()
    stamp = (now or datetime.now(UTC)).isoformat()
    fields: dict[str, Any] = {
        "parent_id": parent_id,
        "name_en": name_en,
        "name_ar": name_ar,
        "name": name_ar,
        "canonical": canonical,
        "canonical_en": canonical_en,
        "parent": parent_node["canonical"] if parent_node else "",
        "pinned": bool(pinned),
        "description": str(description or "")[:240],
        "limit_pt": int(limit_pt or 0),
        "created_utc": stamp,
    }
    _write_node(store, audit, run_id, nid, fields, now, write=write)
    return load_nodes(store)[nid]


def create_node(
    store: Any,
    audit: Any,
    run_id: str,
    parent_id: str | None,
    name_en: str,
    name_ar: str,
    now: datetime | None,
    *,
    pinned: bool = False,
    description: str = "",
    limit_pt: int = 0,
    write: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    nodes = load_nodes(store)
    clean_pid = parent_id or ""
    if clean_pid and clean_pid not in nodes:
        raise ValueError("unknown parent_id")
    clean_en = _part_text(name_en) or _part_text(name_ar)
    clean_ar = _part_text(name_ar) or clean_en
    if not clean_ar:
        raise ValueError("category name required")
    dup = find_duplicate_sibling(nodes, clean_pid, clean_en, clean_ar)
    if dup:
        return dup
    return _insert_v2_node(
        store,
        audit,
        run_id,
        nodes,
        clean_pid,
        clean_en,
        clean_ar,
        now,
        pinned=pinned,
        description=description,
        limit_pt=limit_pt,
        write=write,
    )


def ensure_path(
    store: Any,
    label: str,
    now: datetime | None,
    *,
    audit: Any = None,
    run_id: str = "",
    write: Callable[..., Any] | None = None,
) -> dict[str, Any] | None:
    """Ensure every segment of `label` exists as a node, returning the deepest node."""
    nodes = load_nodes(store)
    hit = resolve_node(nodes, label)
    if hit:
        return hit
    parts = policy.category_parts(label)
    if not parts:
        return None
    parent_id = ""
    current: dict[str, Any] | None = None
    for part in parts:
        current = create_node(store, audit, run_id, parent_id, part, part, now, write=write)
        parent_id = current["id"]
    return current


def _rename_patch(
    name_en: str | None,
    name_ar: str | None,
    description: str | None,
    pinned: bool | None,
    limit_pt: int | None,
) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    if name_en is not None and _part_text(name_en):
        patch["name_en"] = _part_text(name_en)
    if name_ar is not None and _part_text(name_ar):
        patch["name_ar"] = patch["name"] = _part_text(name_ar)
    if description is not None:
        patch["description"] = str(description)[:240]
    if pinned is not None:
        patch["pinned"] = bool(pinned)
    if limit_pt is not None:
        patch["limit_pt"] = max(0, int(limit_pt))
    return patch


def _apply_tree_change(
    store: Any,
    audit: Any,
    run_id: str,
    nodes: dict[str, dict[str, Any]],
    node_id: str,
    patch: dict[str, Any],
    now: datetime | None,
) -> dict[str, Any]:
    old_key_to_id = {
        policy.category_key(n["canonical"]): nid for nid, n in nodes.items() if n["canonical"]
    }
    _write_node(store, audit, run_id, node_id, patch, now)
    refreshed = _refresh_all_nodes(store, audit, run_id, now)
    sync_transaction_paths(store, audit, run_id, refreshed, now, old_key_to_id)
    return refreshed[node_id]


def rename_node(
    store: Any,
    audit: Any,
    run_id: str,
    node_id: str,
    *,
    name_en: str | None = None,
    name_ar: str | None = None,
    description: str | None = None,
    pinned: bool | None = None,
    limit_pt: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    nodes = load_nodes(store)
    node = nodes.get(node_id)
    if not node:
        raise ValueError("unknown node_id")
    patch = _rename_patch(name_en, name_ar, description, pinned, limit_pt)
    return _apply_tree_change(store, audit, run_id, nodes, node_id, patch, now) if patch else node


def _validate_move(nodes: dict[str, dict[str, Any]], node_id: str, new_parent_id: str) -> None:
    if node_id not in nodes:
        raise ValueError("unknown node_id")
    if new_parent_id and new_parent_id not in nodes:
        raise ValueError("unknown parent_id")
    if new_parent_id == node_id or is_descendant(nodes, new_parent_id, node_id):
        raise ValueError("cannot move category into itself or descendant")


def move_node(
    store: Any,
    audit: Any,
    run_id: str,
    node_id: str,
    new_parent_id: str | None,
    *,
    pinned: bool | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    nodes = load_nodes(store)
    clean_pid = new_parent_id or ""
    _validate_move(nodes, node_id, clean_pid)
    node = nodes[node_id]
    dup = find_duplicate_sibling(
        nodes, clean_pid, node["name_en"], node["name_ar"], exclude_id=node_id
    )
    if dup:
        return merge_nodes(store, audit, run_id, node_id, dup["id"], now=now)
    patch: dict[str, Any] = {"parent_id": clean_pid}
    if pinned is not None:
        patch["pinned"] = bool(pinned)
    return _apply_tree_change(store, audit, run_id, nodes, node_id, patch, now)


def _delete_node_row(
    store: Any,
    audit: Any,
    run_id: str,
    row: dict[str, Any],
    now: datetime | None,
) -> None:
    store.delete("categories", row["RowKey"])
    if audit is not None:
        audit.record(run_id, "categories", row["RowKey"], "category_delete", dict(row), None, now)


def _reassign_merged_txs(
    store: Any,
    audit: Any,
    run_id: str,
    src: dict[str, Any],
    tgt: dict[str, Any],
    now: datetime | None,
) -> None:
    src_id, src_key = src["id"], policy.category_key(src["canonical"])
    for row in store.rows("transactions", "deleted eq false"):
        same_legacy = (
            not row.get("category_id") and policy.category_key(row.get("category", "")) == src_key
        )
        patch: dict[str, Any] = {}
        if row.get("category_id") == src_id or same_legacy:
            patch = {"category_id": tgt["id"], "category": tgt["canonical"]}
        rec_json = merge_receipt_lines(row, src_id, src_key, tgt)
        if rec_json:
            patch["receipt"] = rec_json
        if patch:
            _write_tx(store, audit, run_id, row["RowKey"], "merge", patch, now)


def _finish_tree_sync(
    store: Any,
    audit: Any,
    run_id: str,
    nodes: dict[str, dict[str, Any]],
    now: datetime | None,
) -> dict[str, dict[str, Any]]:
    old_key_to_id = {
        policy.category_key(n["canonical"]): nid for nid, n in nodes.items() if n["canonical"]
    }
    refreshed = _refresh_all_nodes(store, audit, run_id, now)
    sync_transaction_paths(store, audit, run_id, refreshed, now, old_key_to_id)
    return refreshed


def merge_nodes(
    store: Any,
    audit: Any,
    run_id: str,
    source_id: str,
    target_id: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Move all transactions and children from `source_id` into `target_id`, then delete."""
    nodes = load_nodes(store)
    if (
        source_id not in nodes
        or target_id not in nodes
        or source_id == target_id
        or is_descendant(nodes, target_id, source_id)
    ):
        raise ValueError("invalid merge source or target")
    src, tgt = nodes[source_id], nodes[target_id]
    if src.get("limit_pt") and not tgt.get("limit_pt"):
        _write_node(store, audit, run_id, target_id, {"limit_pt": src["limit_pt"]}, now)
    for child in [n for n in nodes.values() if n["parent_id"] == source_id]:
        move_node(store, audit, run_id, child["id"], target_id, now=now)
    _reassign_merged_txs(store, audit, run_id, src, tgt, now)
    raw = store.get("categories", source_id)
    if raw:
        _delete_node_row(store, audit, run_id, raw, now)
    return _finish_tree_sync(store, audit, run_id, nodes, now)[target_id]
