"""First-class bilingual category taxonomy with stable node IDs, pinning, splits, and migration."""

import json
import re
from uuid import uuid4

from falousi import planner, policy

NODE_ID_RE = re.compile(r"^cat_[0-9a-f]{8}$")


def make_node_id():
    return f"cat_{uuid4().hex[:8]}"


def is_node_id(key):
    return bool(NODE_ID_RE.fullmatch(str(key or "")))


def _part_text(value):
    return str(value or "").strip()[: policy.CATEGORY_PART].strip()


def _norm_pair(name_en, name_ar):
    return policy.normalize(name_en or ""), policy.normalize(name_ar or "")


def _node_fallback_names(row, canonical):
    parts_ar = policy.stored_parts(canonical)
    raw_ar = row.get("name_ar") or row.get("name") or (parts_ar[-1] if parts_ar else canonical)
    fallback_ar = _part_text(raw_ar)
    fallback_en = _part_text(row.get("name_en") or fallback_ar)
    return fallback_ar, fallback_en


def normalize_node(row):
    """Normalize a stored category row (v2 cat_* or legacy path-keyed) into a uniform node dict."""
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


def _chain_for(nid, by_id):
    chain, seen = [], set()
    cur = nid
    while cur and cur in by_id and cur not in seen:
        seen.add(cur)
        chain.append(by_id[cur])
        cur = by_id[cur]["parent_id"]
    chain.reverse()
    return chain


def _legacy_path_fields(node):
    parts = policy.stored_parts(node["canonical"])
    en_parts = policy.stored_parts(node["canonical_en"]) or parts
    return node | {
        "canonical": policy.CATEGORY_SEP.join(parts) if parts else node["canonical"],
        "canonical_en": policy.CATEGORY_SEP.join(en_parts) if en_parts else node["canonical_en"],
        "parent": policy.CATEGORY_SEP.join(parts[:-1]) if len(parts) > 1 else "",
        "depth": max(0, len(parts) - 1),
        "ancestors": [node["id"]],
    }


def compute_paths(rows):
    """Compute canonical Arabic/English paths, parent, depth, and ancestors from parent_id links."""
    by_id = {}
    for raw in rows:
        node = normalize_node(raw)
        if node["id"]:
            by_id[node["id"]] = node
    out = {}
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


def load_nodes(store):
    return compute_paths(store.rows("categories"))


def is_descendant(nodes_by_id, candidate_id, ancestor_id):
    if not candidate_id or not ancestor_id:
        return False
    node = nodes_by_id.get(candidate_id)
    return bool(node and ancestor_id in node.get("ancestors", []))


def resolve_node(nodes_by_id, ref):
    """Find a node by cat_* ID, exact canonical path (AR or EN), or normalized category_key."""
    text = str(ref or "").strip()
    if not text:
        return None
    if text in nodes_by_id:
        return nodes_by_id[text]
    ref_key = policy.category_key(text)
    for node in nodes_by_id.values():
        if text in (node["canonical"], node["canonical_en"]):
            return node
        if ref_key and ref_key in (policy.category_key(node["canonical"]), policy.category_key(node["canonical_en"])):
            return node
    return None


def _name_match_skip(node, target_parent, pinned_only, exclude_id):
    same_parent = node["parent_id"] == target_parent
    if pinned_only:
        return not node.get("pinned") or same_parent
    return node["id"] == exclude_id or not same_parent


def _node_shares_name(node, n_en, n_ar):
    c_en, c_ar = _norm_pair(node["name_en"], node["name_ar"])
    return bool((n_en and n_en == c_en) or (n_ar and n_ar == c_ar))


def _find_name_match(nodes_by_id, parent_id, name_en, name_ar, *, pinned_only=False, exclude_id=""):
    n_en, n_ar = _norm_pair(name_en, name_ar)
    target_parent = parent_id or ""
    for node in nodes_by_id.values():
        if not _name_match_skip(node, target_parent, pinned_only, exclude_id) and _node_shares_name(node, n_en, n_ar):
            return node
    return None


def find_duplicate_sibling(nodes_by_id, parent_id, name_en, name_ar, exclude_id=""):
    return _find_name_match(nodes_by_id, parent_id, name_en, name_ar, exclude_id=exclude_id)


def find_pinned_conflict(nodes_by_id, parent_id, name_en, name_ar):
    """Return a pinned node elsewhere in the tree that shares the same EN or AR name."""
    return _find_name_match(nodes_by_id, parent_id, name_en, name_ar, pinned_only=True)


def _write_tx(store, audit, run_id, rk, action, patch, now):
    if audit is not None:
        audit.write(run_id, "transactions", rk, action, patch, now)
    else:
        store.merge("transactions", rk, patch)


def _write_node(store, audit, run_id, nid, fields, now, write=None):
    if audit is not None:
        audit.write(run_id, "categories", nid, "category", fields, now)
    elif write is not None:
        write("categories", nid, fields)
    else:
        store.merge("categories", nid, fields)


def _refresh_all_nodes(store, audit, run_id, now):
    computed = load_nodes(store)
    for nid, node in computed.items():
        raw = store.get("categories", nid) or {}
        updates = {f: node[f] for f in ("canonical", "canonical_en", "parent") if raw.get(f) != node[f]}
        if updates:
            _write_node(store, audit, run_id, nid, updates, now)
    return computed


def _sync_receipt_lines(row, nodes_by_id):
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


def _row_sync_patch(row, nodes_by_id, old_key_to_id):
    patch = {}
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


def sync_transaction_paths(store, audit, run_id, nodes_by_id, now, old_key_to_id=None):
    """Update denormalized `category` path strings on transactions whose `category_id` moved or renamed."""
    updated = 0
    for row in store.rows("transactions", "deleted eq false"):
        patch = _row_sync_patch(row, nodes_by_id, old_key_to_id)
        if patch:
            _write_tx(store, audit, run_id, row["RowKey"], "category_sync", patch, now)
            updated += 1
    return updated


def _insert_v2_node(store, audit, run_id, nodes, parent_id, name_en, name_ar, now, *, pinned=False, description="", limit_pt=0, write=None):
    parent_node = nodes.get(parent_id)
    canonical = policy.CATEGORY_SEP.join([parent_node["canonical"], name_ar]) if parent_node else name_ar
    canonical_en = policy.CATEGORY_SEP.join([parent_node["canonical_en"], name_en]) if parent_node else name_en
    nid = make_node_id()
    fields = {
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
        "created_utc": now.isoformat(),
    }
    _write_node(store, audit, run_id, nid, fields, now, write=write)
    return load_nodes(store)[nid]


def create_node(store, audit, run_id, parent_id, name_en, name_ar, now, *, pinned=False, description="", limit_pt=0, write=None):
    nodes = load_nodes(store)
    parent_id = parent_id or ""
    if parent_id and parent_id not in nodes:
        raise ValueError("unknown parent_id")
    clean_en = _part_text(name_en) or _part_text(name_ar)
    clean_ar = _part_text(name_ar) or clean_en
    if not clean_ar:
        raise ValueError("category name required")
    dup = find_duplicate_sibling(nodes, parent_id, clean_en, clean_ar)
    if dup:
        return dup
    return _insert_v2_node(store, audit, run_id, nodes, parent_id, clean_en, clean_ar, now, pinned=pinned, description=description, limit_pt=limit_pt, write=write)


def ensure_path(store, label, now, *, audit=None, run_id="", write=None):
    """Ensure every segment of `label` exists as a category node, returning the deepest node or None."""
    nodes = load_nodes(store)
    hit = resolve_node(nodes, label)
    if hit:
        return hit
    parts = policy.category_parts(label)
    if not parts:
        return None
    parent_id = ""
    current = None
    for part in parts:
        current = create_node(store, audit, run_id, parent_id, part, part, now, write=write)
        parent_id = current["id"]
    return current


def _rename_patch(name_en, name_ar, description, pinned, limit_pt):
    patch = {}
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


def _apply_tree_change(store, audit, run_id, nodes, node_id, patch, now):
    old_key_to_id = {policy.category_key(n["canonical"]): nid for nid, n in nodes.items() if n["canonical"]}
    _write_node(store, audit, run_id, node_id, patch, now)
    refreshed = _refresh_all_nodes(store, audit, run_id, now)
    sync_transaction_paths(store, audit, run_id, refreshed, now, old_key_to_id)
    return refreshed[node_id]


def rename_node(store, audit, run_id, node_id, *, name_en=None, name_ar=None, description=None, pinned=None, limit_pt=None, now=None):
    nodes = load_nodes(store)
    node = nodes.get(node_id)
    if not node:
        raise ValueError("unknown node_id")
    patch = _rename_patch(name_en, name_ar, description, pinned, limit_pt)
    return _apply_tree_change(store, audit, run_id, nodes, node_id, patch, now) if patch else node


def _validate_move(nodes, node_id, new_parent_id):
    if node_id not in nodes:
        raise ValueError("unknown node_id")
    if new_parent_id and new_parent_id not in nodes:
        raise ValueError("unknown parent_id")
    if new_parent_id == node_id or is_descendant(nodes, new_parent_id, node_id):
        raise ValueError("cannot move category into itself or descendant")


def move_node(store, audit, run_id, node_id, new_parent_id, *, pinned=None, now=None):
    nodes = load_nodes(store)
    new_parent_id = new_parent_id or ""
    _validate_move(nodes, node_id, new_parent_id)
    node = nodes[node_id]
    dup = find_duplicate_sibling(nodes, new_parent_id, node["name_en"], node["name_ar"], exclude_id=node_id)
    if dup:
        return merge_nodes(store, audit, run_id, node_id, dup["id"], now=now)
    patch = {"parent_id": new_parent_id} | ({"pinned": bool(pinned)} if pinned is not None else {})
    return _apply_tree_change(store, audit, run_id, nodes, node_id, patch, now)


def _delete_node_row(store, audit, run_id, row, now):
    store.delete("categories", row["RowKey"])
    if audit is not None:
        audit.record(run_id, "categories", row["RowKey"], "category_delete", dict(row), None, now)


def _reassign_merged_txs(store, audit, run_id, src, tgt, now):
    src_id, src_key = src["id"], policy.category_key(src["canonical"])
    patch = {"category_id": tgt["id"], "category": tgt["canonical"]}
    for row in store.rows("transactions", "deleted eq false"):
        same_legacy = not row.get("category_id") and policy.category_key(row.get("category", "")) == src_key
        if row.get("category_id") == src_id or same_legacy:
            _write_tx(store, audit, run_id, row["RowKey"], "merge", patch, now)


def _finish_tree_sync(store, audit, run_id, nodes, now):
    old_key_to_id = {policy.category_key(n["canonical"]): nid for nid, n in nodes.items() if n["canonical"]}
    refreshed = _refresh_all_nodes(store, audit, run_id, now)
    sync_transaction_paths(store, audit, run_id, refreshed, now, old_key_to_id)
    return refreshed


def merge_nodes(store, audit, run_id, source_id, target_id, *, now=None):
    """Move all transactions and children from `source_id` into `target_id`, then delete `source_id`."""
    nodes = load_nodes(store)
    if source_id not in nodes or target_id not in nodes or source_id == target_id or is_descendant(nodes, target_id, source_id):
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


def _clear_deleted_txs(store, audit, run_id, subtree_ids, subtree_paths, now):
    blank = {"category": "", "category_id": "", "category_source": "", "category_confidence": 0.0, "category_reason": "", "category_rule_id": "", "category_needs_review": False}
    moved = 0
    for row in store.rows("transactions", "deleted eq false"):
        if row.get("category_id") in subtree_ids or policy.category_key(row.get("category", "")) in subtree_paths:
            _write_tx(store, audit, run_id, row["RowKey"], "delete_category", blank, now)
            moved += 1
    return moved


def delete_node(store, audit, run_id, node_id, *, now=None):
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


def _split_reassign_patch(move, target, row):
    return {
        "category_id": target["id"],
        "category": target["canonical"],
        "category_source": move.get("source") or row.get("category_source") or "ai",
        "category_reason": str(move.get("reason") or row.get("category_reason") or "")[:240],
        "category_needs_review": False,
    }


def split_leaf_node(store, audit, run_id, parent_id, children, reassignments, now):
    """Create child categories under `parent_id` and assign/reassign target rows in one undoable audit run."""
    created = {
        str(s.get("key") or s.get("name_en") or s.get("name_ar")): create_node(store, audit, run_id, parent_id, s.get("name_en", ""), s.get("name_ar", ""), now)
        for s in children
    }
    for move in reassignments:
        target = created.get(move["target_child"])
        row = store.get("transactions", move["row_key"])
        if target and row and not row.get("deleted"):
            _write_tx(store, audit, run_id, row["RowKey"], "split_category", _split_reassign_patch(move, target, row), now)
    return created


def _insert_legacy_part(store, parent_id, part, raw, now):
    nodes = {nid: n for nid, n in load_nodes(store).items() if is_node_id(nid)}
    clean_en = _part_text(raw.get("name_en") or part)
    clean_ar = _part_text(raw.get("name") or part)
    return _insert_v2_node(
        store, None, "", nodes, parent_id, clean_en, clean_ar, now,
        pinned=bool(raw.get("pinned", False)),
        description=raw.get("description", ""),
        limit_pt=int(raw.get("limit_pt") or 0),
    )


def _ensure_legacy_chain(store, parts, raw_by_key, key_to_id, now):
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


def _migrate_legacy_rows(store, legacy, key_to_id, now):
    raw_by_key = {policy.category_key(r.get("canonical") or r["RowKey"]): r for r in legacy}
    migrated = 0
    for row in sorted(legacy, key=lambda r: len(policy.stored_parts(r.get("canonical") or r["RowKey"]))):
        parts = policy.stored_parts(row.get("canonical") or row["RowKey"])
        if not parts:
            store.delete("categories", row["RowKey"])
            continue
        migrated += _ensure_legacy_chain(store, parts, raw_by_key, key_to_id, now)[1]
    return migrated


def _link_tx_categories(store, all_nodes, key_to_id, now):
    migrated, linked = 0, 0
    for tx in store.rows("transactions", "deleted eq false"):
        cat = (tx.get("category") or "").strip()
        if not cat or tx.get("category_id") in all_nodes:
            continue
        ckey = policy.category_key(cat)
        cid = key_to_id.get(ckey)
        if not cid and policy.stored_parts(cat):
            cid, added = _ensure_legacy_chain(store, policy.stored_parts(cat), {}, key_to_id, now)
            migrated += added
            all_nodes = load_nodes(store)
        if cid and cid in all_nodes:
            store.merge("transactions", tx["RowKey"], {"category_id": cid, "category": all_nodes[cid]["canonical"]})
            linked += 1
    return migrated, linked


def migrate_categories_v2(store, now=None):
    """Idempotently migrate legacy path-keyed category rows to stable cat_* IDs and backfill category_id on transactions."""
    from datetime import UTC, datetime

    now = now or datetime.now(UTC)
    rows = store.rows("categories")
    legacy = [r for r in rows if not is_node_id(r["RowKey"])]
    v2_nodes = compute_paths([r for r in rows if is_node_id(r["RowKey"])])
    key_to_id = {policy.category_key(n["canonical"]): nid for nid, n in v2_nodes.items() if n["canonical"]}
    migrated = _migrate_legacy_rows(store, legacy, key_to_id, now)
    all_nodes = load_nodes(store)
    for nid, n in all_nodes.items():
        key_to_id.setdefault(policy.category_key(n["canonical"]), nid)
    extra_nodes, linked = _link_tx_categories(store, all_nodes, key_to_id, now)
    return {"migrated_nodes": migrated + extra_nodes, "linked_transactions": linked}
