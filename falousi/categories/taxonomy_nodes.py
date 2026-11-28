"""Category taxonomy node normalization, path resolution, conflict checks, and tx syncing."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi import planner
from falousi.domain import policy

NODE_ID_RE = re.compile(r"^cat_[0-9a-f]{8}$")


def make_node_id() -> str:
    return f"cat_{uuid4().hex[:8]}"


def is_node_id(key: Any) -> bool:
    return bool(NODE_ID_RE.fullmatch(str(key or "")))


def _part_text(value: Any) -> str:
    return str(value or "").strip()[: policy.CATEGORY_PART].strip()


def _norm_pair(name_en: str, name_ar: str) -> tuple[str, str]:
    return policy.normalize(name_en or ""), policy.normalize(name_ar or "")


def _node_fallback_names(row: dict[str, Any], canonical: str) -> tuple[str, str]:
    parts_ar = policy.stored_parts(canonical)
    raw_ar = row.get("name_ar") or row.get("name") or (parts_ar[-1] if parts_ar else canonical)
    fallback_ar = _part_text(raw_ar)
    fallback_en = _part_text(row.get("name_en") or fallback_ar)
    return fallback_ar, fallback_en


def normalize_node(row: dict[str, Any]) -> dict[str, Any]:
    """Normalize a stored category row (`cat_*` or legacy path-keyed) into a uniform node dict."""
    nid = str(row.get("RowKey") or row.get("id") or "")
    canonical = str(row.get("canonical") or "")
    fallback_ar, fallback_en = _node_fallback_names(row, canonical)
    return {
        "id": nid,
        "RowKey": nid,
        "parent_id": str(row.get("parent_id") or ""),
        "name_en": fallback_en,
        "name_ar": fallback_ar,
        "name": fallback_ar,
        "canonical": canonical or fallback_ar,
        "canonical_en": str(row.get("canonical_en") or fallback_en),
        "parent": str(row.get("parent") or ""),
        "pinned": bool(row.get("pinned", False)),
        "description": str(row.get("description") or "")[:240],
        "limit_pt": int(row.get("limit_pt") or 0) or None,
        "created_utc": str(row.get("created_utc") or ""),
        "depth": 0,
        "ancestors": [nid] if nid else [],
    }


def _chain_for(nid: str, by_id: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    cur = nid
    while cur and cur in by_id and cur not in seen:
        seen.add(cur)
        chain.append(by_id[cur])
        cur = by_id[cur]["parent_id"]
    chain.reverse()
    return chain


def _legacy_path_fields(node: dict[str, Any]) -> dict[str, Any]:
    parts = policy.stored_parts(node["canonical"])
    en_parts = policy.stored_parts(node["canonical_en"]) or parts
    return node | {
        "canonical": policy.CATEGORY_SEP.join(parts) if parts else node["canonical"],
        "canonical_en": policy.CATEGORY_SEP.join(en_parts) if en_parts else node["canonical_en"],
        "parent": policy.CATEGORY_SEP.join(parts[:-1]) if len(parts) > 1 else "",
        "depth": max(0, len(parts) - 1),
        "ancestors": [node["id"]],
    }


def compute_paths(rows: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Compute canonical Arabic/English paths, parent, depth, and ancestors from `parent_id`."""
    by_id: dict[str, dict[str, Any]] = {}
    for raw in rows:
        node = normalize_node(raw)
        if node["id"]:
            by_id[node["id"]] = node
    out: dict[str, dict[str, Any]] = {}
    for nid, node in by_id.items():
        if not is_node_id(nid) and not node["parent_id"]:
            out[nid] = _legacy_path_fields(node)
            continue
        chain = _chain_for(nid, by_id)
        ar_parts = [n["name_ar"] for n in chain]
        en_parts = [n["name_en"] for n in chain]
        out[nid] = node | {
            "canonical": policy.CATEGORY_SEP.join(ar_parts),
            "canonical_en": policy.CATEGORY_SEP.join(en_parts),
            "parent": policy.CATEGORY_SEP.join(ar_parts[:-1]),
            "depth": max(0, len(chain) - 1),
            "ancestors": [n["id"] for n in chain],
        }
    return out


def load_nodes(store: Any) -> dict[str, dict[str, Any]]:
    return compute_paths(store.rows("categories"))


def is_descendant(
    nodes_by_id: dict[str, dict[str, Any]],
    candidate_id: str | None,
    ancestor_id: str | None,
) -> bool:
    if not candidate_id or not ancestor_id:
        return False
    node = nodes_by_id.get(candidate_id)
    return bool(node and ancestor_id in node.get("ancestors", []))


def resolve_node(
    nodes_by_id: dict[str, dict[str, Any]],
    ref: Any,
) -> dict[str, Any] | None:
    """Find a node by `cat_*` ID, exact canonical path (AR/EN), or normalized key."""
    text = str(ref or "").strip()
    if not text:
        return None
    if text in nodes_by_id:
        return nodes_by_id[text]
    ref_key = policy.category_key(text)
    for node in nodes_by_id.values():
        if text in (node["canonical"], node["canonical_en"]):
            return node
        if ref_key and ref_key in (
            policy.category_key(node["canonical"]),
            policy.category_key(node["canonical_en"]),
        ):
            return node
    return None


def _name_match_skip(
    node: dict[str, Any],
    target_parent: str,
    pinned_only: bool,
    exclude_id: str,
) -> bool:
    same_parent = node["parent_id"] == target_parent
    if pinned_only:
        return not node.get("pinned") or same_parent
    return node["id"] == exclude_id or not same_parent


def _node_shares_name(node: dict[str, Any], n_en: str, n_ar: str) -> bool:
    c_en, c_ar = _norm_pair(node["name_en"], node["name_ar"])
    return bool((n_en and n_en == c_en) or (n_ar and n_ar == c_ar))


def _find_name_match(
    nodes_by_id: dict[str, dict[str, Any]],
    parent_id: str | None,
    name_en: str,
    name_ar: str,
    *,
    pinned_only: bool = False,
    exclude_id: str = "",
) -> dict[str, Any] | None:
    n_en, n_ar = _norm_pair(name_en, name_ar)
    target_parent = parent_id or ""
    for node in nodes_by_id.values():
        if not _name_match_skip(node, target_parent, pinned_only, exclude_id) and _node_shares_name(
            node, n_en, n_ar
        ):
            return node
    return None


def find_duplicate_sibling(
    nodes_by_id: dict[str, dict[str, Any]],
    parent_id: str | None,
    name_en: str,
    name_ar: str,
    exclude_id: str = "",
) -> dict[str, Any] | None:
    return _find_name_match(nodes_by_id, parent_id, name_en, name_ar, exclude_id=exclude_id)


def find_pinned_conflict(
    nodes_by_id: dict[str, dict[str, Any]],
    parent_id: str | None,
    name_en: str,
    name_ar: str,
) -> dict[str, Any] | None:
    """Return a pinned node elsewhere in the tree that shares the same EN or AR name."""
    return _find_name_match(nodes_by_id, parent_id, name_en, name_ar, pinned_only=True)


def _write_tx(
    store: Any,
    audit: Any,
    run_id: str,
    rk: str,
    action: str,
    patch: dict[str, Any],
    now: datetime | None,
) -> None:
    if audit is not None:
        audit.write(run_id, "transactions", rk, action, patch, now)
    else:
        store.merge("transactions", rk, patch)


def _write_node(
    store: Any,
    audit: Any,
    run_id: str,
    nid: str,
    fields: dict[str, Any],
    now: datetime | None,
    write: Callable[..., Any] | None = None,
) -> None:
    if audit is not None:
        audit.write(run_id, "categories", nid, "category", fields, now)
    elif write is not None:
        write("categories", nid, fields)
    else:
        store.merge("categories", nid, fields)


def _refresh_all_nodes(
    store: Any,
    audit: Any,
    run_id: str,
    now: datetime | None,
) -> dict[str, dict[str, Any]]:
    computed = load_nodes(store)
    for nid, node in computed.items():
        raw = store.get("categories", nid) or {}
        updates = {
            f: node[f] for f in ("canonical", "canonical_en", "parent") if raw.get(f) != node[f]
        }
        if updates:
            _write_node(store, audit, run_id, nid, updates, now)
    return computed


def _sync_receipt_lines(row: dict[str, Any], nodes_by_id: dict[str, dict[str, Any]]) -> str | None:
    rec = planner._parse_receipt_json(row)
    if not rec or not rec.get("lines"):
        return None
    changed = False
    for line in rec["lines"]:
        target = nodes_by_id.get(line.get("category_id") or "")
        if target and line.get("category") != target["canonical"]:
            line["category"] = target["canonical"]
            changed = True
    return json.dumps(rec, ensure_ascii=False) if changed else None


def _row_sync_patch(
    row: dict[str, Any],
    nodes_by_id: dict[str, dict[str, Any]],
    old_key_to_id: dict[str, str] | None,
) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    cid = row.get("category_id") or ""
    if not cid and old_key_to_id and row.get("category"):
        mapped = old_key_to_id.get(policy.category_key(row["category"]), "")
        if mapped in nodes_by_id:
            cid = mapped
            patch["category_id"] = cid
    node = nodes_by_id.get(cid)
    if node and row.get("category") != node["canonical"]:
        patch["category"] = node["canonical"]
    rec_json = _sync_receipt_lines(row, nodes_by_id)
    if rec_json:
        patch["receipt"] = rec_json
    return patch


def sync_transaction_paths(
    store: Any,
    audit: Any,
    run_id: str,
    nodes_by_id: dict[str, dict[str, Any]],
    now: datetime | None,
    old_key_to_id: dict[str, str] | None = None,
) -> int:
    """Update denormalized `category` paths on transactions whose category moved or renamed."""
    updated = 0
    for row in store.rows("transactions", "deleted eq false"):
        patch = _row_sync_patch(row, nodes_by_id, old_key_to_id)
        if patch:
            _write_tx(store, audit, run_id, row["RowKey"], "category_sync", patch, now)
            updated += 1
    return updated
