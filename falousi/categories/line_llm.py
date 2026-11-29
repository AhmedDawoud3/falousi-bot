"""Foundry LLM decision and taxonomy resolution helpers for receipt lines."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from falousi.categories import taxonomy
from falousi.categories.nodes.apply import _join_preview_path
from falousi.categories.nodes.prepare import node_summary
from falousi.categories.schemas import CategorizeLinesDecision
from falousi.domain import policy
from falousi.llm.prompts import render_prompt
from falousi.llm.structured import parse_structured

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


def llm_decide_lines(
    client: Any,
    deployment: str,
    payload: dict[str, Any],
    *,
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, Any] | None:
    """Closed Foundry LLM call returning a CategorizeLinesDecision dict or None."""
    messages = [
        {"role": "system", "content": render_prompt(PROMPTS_DIR, "decide_lines")},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    parsed = parse_structured(
        client,
        deployment,
        messages=messages,
        response_format=CategorizeLinesDecision,
        fallback=None,
        timeout=25,
        on_usage=on_usage,
        subject="receipt lines decision",
    )
    return parsed.model_dump() if parsed is not None else None


def assign_line(ln: dict[str, Any], node: dict[str, Any], source: str) -> None:
    """Attach canonical path, node ID, and attribution source to a receipt line dict."""
    ln["category"] = node["canonical"]
    ln["category_id"] = node["id"]
    ln["category_source"] = source


def _assign_existing_node(
    nodes: dict[str, dict[str, Any]],
    target_id: str | None,
    allowed_root: str,
) -> dict[str, Any] | None:
    node = taxonomy.resolve_node(nodes, target_id)
    if not node:
        return None
    if allowed_root and not taxonomy.is_descendant(nodes, node["id"], allowed_root):
        return None
    return node


def _resolve_create_parent(
    nodes: dict[str, dict[str, Any]], raw_parent: Any, allowed_root: str
) -> str:
    pid = str(raw_parent or "").strip()
    if pid and pid not in nodes:
        pid = ""
    if allowed_root and (not pid or not taxonomy.is_descendant(nodes, pid, allowed_root)):
        return allowed_root
    return pid


def _create_or_preview_node(
    store: Any,
    nodes: dict[str, dict[str, Any]],
    spec: dict[str, Any],
    allowed_root: str,
    dry_run: bool,
    created_cache: dict[tuple[str, str, str], dict[str, Any]],
    audit: Any,
    run_id: str,
    now: datetime,
) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]]]:
    name_ar = str(spec.get("name_ar") or spec.get("name_en") or "").strip()
    name_en = str(spec.get("name_en") or name_ar).strip()
    if not name_ar:
        return None, nodes
    pid = _resolve_create_parent(nodes, spec.get("parent_id"), allowed_root)
    dup = taxonomy.find_duplicate_sibling(nodes, pid, name_en, name_ar)
    if dup:
        return dup, nodes
    ckey = (pid, policy.normalize(name_en), policy.normalize(name_ar))
    if ckey in created_cache:
        return created_cache[ckey], nodes
    if dry_run:
        preview = _join_preview_path(nodes.get(pid), name_ar, name_en)
        created_cache[ckey] = preview
        return preview, nodes
    node = taxonomy.create_node(
        store,
        audit,
        run_id,
        pid,
        name_en,
        name_ar,
        now,
        description=str(spec.get("description") or ""),
    )
    created_cache[ckey] = node
    return node, taxonomy.load_nodes(store)


def _resolve_v2_decision(
    store: Any,
    nodes: dict[str, dict[str, Any]],
    dec: dict[str, Any],
    allowed_root: str,
    dry_run: bool,
    created_cache: dict[tuple[str, str, str], dict[str, Any]],
    audit: Any,
    run_id: str,
    now: datetime,
) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]]]:
    action = dec.get("action")
    if action == "assign_existing":
        return _assign_existing_node(nodes, dec.get("target_category_id"), allowed_root), nodes
    if action != "create_category":
        return None, nodes
    return _create_or_preview_node(
        store,
        nodes,
        dec.get("new_category") or {},
        allowed_root,
        dry_run,
        created_cache,
        audit,
        run_id,
        now,
    )


def _resolve_legacy_proposed(
    store: Any,
    nodes: dict[str, dict[str, Any]],
    proposed: str,
    dry_run: bool,
    audit: Any,
    run_id: str,
    now: datetime,
) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]]]:
    clean = policy.category_path(proposed)
    if not clean:
        return None, nodes
    hit = taxonomy.resolve_node(nodes, clean)
    if hit:
        return hit, nodes
    if dry_run:
        return {"id": "", "canonical": clean, "canonical_en": clean}, nodes
    node = taxonomy.ensure_path(store, clean, now, audit=audit, run_id=run_id)
    return node, taxonomy.load_nodes(store)


def run_v2_lines_ai(
    core: Any,
    fn_v2: Any,
    v2: dict[str, Any],
    merchant: str,
    pending: list[dict[str, Any]],
    allowed_roots: dict[str, str],
    examples: list[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    *,
    dry_run: bool,
    audit: Any,
    run_id: str,
    now: datetime,
) -> int:
    """Classify pending receipt lines via the bilingual v2 LLM taxonomy endpoint."""
    txs = core.store.rows("transactions", "deleted eq false")
    counts = Counter(tx.get("category_id") for tx in txs if tx.get("category_id"))
    payload = {
        "merchant": merchant,
        "store_type": v2.get("store_type") or "",
        "tree": [
            node_summary(n, counts) for n in sorted(nodes.values(), key=lambda x: x["canonical"])
        ],
        "examples": examples,
        "lines": [
            {
                "id": ln["id"],
                "name": ln.get("name", ""),
                "original": ln.get("original", ""),
                "pt": ln.get("pt"),
                "allowed_root_id": allowed_roots.get(ln["id"], ""),
            }
            for ln in pending
        ],
    }
    raw = fn_v2(payload) or {}
    by_id = {d.get("line_id"): d for d in (raw.get("decisions") or ()) if isinstance(d, dict)}
    changed = 0
    created_cache: dict[tuple[str, str, str], dict[str, Any]] = {}
    for ln in pending:
        dec = by_id.get(ln["id"])
        if not dec:
            continue
        node, nodes = _resolve_v2_decision(
            core.store,
            nodes,
            dec,
            allowed_roots.get(ln["id"], ""),
            dry_run,
            created_cache,
            audit,
            run_id,
            now,
        )
        if node:
            assign_line(ln, node, "ai")
            changed += 1
    return changed


def run_legacy_lines_ai(
    core: Any,
    fn_legacy: Any,
    merchant: str,
    pending: list[dict[str, Any]],
    examples: list[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    *,
    dry_run: bool,
    audit: Any,
    run_id: str,
    now: datetime,
) -> int:
    """Fallback classification using legacy `categorize_lines` callable."""
    chosen = fn_legacy(lines=pending, examples=examples, merchant=merchant) or {}
    changed = 0
    for ln in pending:
        proposed = (chosen.get(ln["id"], "") or "").strip()
        if not proposed:
            continue
        node, nodes = _resolve_legacy_proposed(
            core.store, nodes, proposed, dry_run, audit, run_id, now
        )
        if node:
            assign_line(ln, node, "ai")
            changed += 1
    return changed
