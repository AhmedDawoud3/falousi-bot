"""Preparation nodes: feature extraction and local similarity evidence retrieval."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

from falousi import trace
from falousi.categories import taxonomy
from falousi.categories.state import CANDIDATE_LEAVES_LIMIT, SIBLINGS_PER_LEAF, CategorizeState
from falousi.domain import policy

record_node_span = trace.record_graph_node_span


def node_summary(node: dict[str, Any], counts: dict[str, int]) -> dict[str, Any]:
    return {
        "id": node["id"],
        "parent_id": node["parent_id"],
        "name_en": node["name_en"],
        "name_ar": node["name_ar"],
        "canonical": node["canonical"],
        "canonical_en": node["canonical_en"],
        "pinned": bool(node.get("pinned")),
        "count": counts.get(node["id"], 0),
    }


def _bigrams(text: str) -> set[str]:
    norm = policy.normalize(text or "")
    if len(norm) >= 2:
        return {norm[i : i + 2] for i in range(len(norm) - 1)}
    return set(norm.split())


def _text_similarity(a: str, b: str) -> float:
    ba, bb = _bigrams(a), _bigrams(b)
    if not ba or not bb:
        return 0.0
    return len(ba & bb) / len(ba | bb)


def extract_context(state: CategorizeState) -> dict[str, Any]:
    row = state["row"]
    core = state["ctx"]["core"]
    exec_log = [*state.get("execution", []), "extract_context"]
    with trace.graph_node("extract_context", {"row_key": row.get("RowKey", "")}) as sp:
        items = core._receipt_item_names(row)[:10] if hasattr(core, "_receipt_item_names") else []
        features: dict[str, Any] = {
            "row_key": row.get("RowKey", ""),
            "note": (row.get("note") or "").strip(),
            "merchant": (row.get("merchant") or "").strip(),
            "merchant_key": row.get("merchant_key")
            or policy.merchant_key(row.get("merchant") or ""),
            "kind": row.get("kind", "free"),
            "amount_pt": int(row.get("amount_pt") or 0),
            "items": items,
        }
        sp.output = features
    return {"entry_features": features, "execution": exec_log, "retries": 0, "violations": []}


def _candidate_tree_nodes(
    nodes: dict[str, dict[str, Any]],
    allowed_root_id: str,
    counts: dict[str, int],
) -> list[dict[str, Any]]:
    eligible = [
        n
        for n in nodes.values()
        if not allowed_root_id or taxonomy.is_descendant(nodes, n["id"], allowed_root_id)
    ]
    return [node_summary(n, counts) for n in sorted(eligible, key=lambda x: x["canonical"])]


def _bucket_by_category(
    nodes: dict[str, dict[str, Any]],
    txs: Sequence[dict[str, Any]],
    allowed_root_id: str,
) -> dict[str, list[dict[str, Any]]]:
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tx in txs:
        cid = tx.get("category_id") or ""
        if cid in nodes and (
            not allowed_root_id or taxonomy.is_descendant(nodes, cid, allowed_root_id)
        ):
            by_cat[cid].append(
                {
                    "row_key": tx["RowKey"],
                    "note": tx.get("note", ""),
                    "merchant": tx.get("merchant", ""),
                    "amount_egp": round((tx.get("amount_pt") or 0) / 100, 2),
                }
            )
    return by_cat


def _sibling_samples(
    nodes: dict[str, dict[str, Any]],
    txs: Sequence[dict[str, Any]],
    query: str,
    allowed_root_id: str,
) -> dict[str, list[dict[str, Any]]]:
    by_cat = _bucket_by_category(nodes, txs, allowed_root_id)
    scored: list[tuple[float, int, str, list[dict[str, Any]]]] = []
    for cid, entries in by_cat.items():
        node = nodes[cid]
        node_sim = _text_similarity(query, f"{node['canonical']} {node['canonical_en']}")
        entry_sims = (_text_similarity(query, f"{e['note']} {e['merchant']}") for e in entries[:15])
        scored.append(
            (max([node_sim, *entry_sims]), len(entries), cid, entries[:SIBLINGS_PER_LEAF])
        )
    scored.sort(key=lambda item: (-item[0], -item[1]))
    return {cid: entries for _, _, cid, entries in scored[:CANDIDATE_LEAVES_LIMIT]}


def _similar_entries_for_query(
    txs: Sequence[dict[str, Any]],
    feat: dict[str, Any],
) -> list[dict[str, Any]]:
    query = f"{feat['note']} {feat['merchant']} {' '.join(feat['items'])}".strip()
    ranked = sorted(
        (
            (
                _text_similarity(query, f"{tx.get('note', '')} {tx.get('merchant', '')}"),
                tx.get("category_source") == "owner",
                tx,
            )
            for tx in txs
            if tx.get("category_id") and tx["RowKey"] != feat["row_key"]
        ),
        key=lambda item: (-item[0], -int(item[1])),
    )
    return [
        {
            "row_key": tx["RowKey"],
            "note": tx.get("note", ""),
            "merchant": tx.get("merchant", ""),
            "category_id": tx.get("category_id", ""),
            "category": tx.get("category", ""),
            "source": tx.get("category_source", ""),
            "score": round(sim, 3),
        }
        for sim, _, tx in ranked[:10]
        if sim > 0.15
    ]


def retrieve_evidence(state: CategorizeState) -> dict[str, Any]:
    ctx = state["ctx"]
    nodes, txs, feat = ctx["nodes"], ctx["transactions"], state["entry_features"]
    allowed_root = state.get("allowed_root_id") or ""
    query = f"{feat['note']} {feat['merchant']} {' '.join(feat['items'])}".strip()
    exec_log = [*state.get("execution", []), "retrieve_evidence"]
    with trace.graph_node(
        "retrieve_evidence", {"query": query, "allowed_root_id": allowed_root}
    ) as sp:
        counts = Counter(tx.get("category_id") for tx in txs if tx.get("category_id"))
        evidence = {
            "tree": _candidate_tree_nodes(nodes, allowed_root, counts),
            "allowed_root": node_summary(nodes[allowed_root], counts)
            if allowed_root in nodes
            else None,
            "pinned_nodes": [node_summary(n, counts) for n in nodes.values() if n.get("pinned")],
            "similar_entries": _similar_entries_for_query(txs, feat),
            "leaf_siblings": _sibling_samples(nodes, txs, query, allowed_root),
        }
        sp.output = {
            "tree_nodes": len(evidence["tree"]),
            "similar": len(evidence["similar_entries"]),
            "sibling_buckets": len(evidence["leaf_siblings"]),
        }
    return {"evidence": evidence, "execution": exec_log}
