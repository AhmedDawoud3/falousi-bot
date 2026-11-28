"""Commit, review-queue, and receipt-line classification handlers."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from falousi import proposals, usage
from falousi.categories import rules, taxonomy
from falousi.categories.nodes.prepare import record_node_span
from falousi.categories.state import CategorizeState
from falousi.domain import policy


def _apply_decision_to_tree(
    core: Any,
    audit: Any,
    run_id: str,
    decision: dict[str, Any],
    now: datetime,
) -> tuple[dict[str, Any], int]:
    action = decision["action"]
    nodes = taxonomy.load_nodes(core.store)
    if action == "assign_existing":
        node = taxonomy.resolve_node(nodes, decision["target_category_id"])
        assert node is not None
        return node, 0
    if action == "create_category":
        spec = decision["new_category"]
        if policy.CATEGORY_SEP.strip() in spec["name_ar"] and not spec.get("parent_id"):
            node = taxonomy.ensure_path(
                core.store, spec["name_ar"], now, audit=audit, run_id=run_id
            )
            assert node is not None
            return node, 0
        node = taxonomy.create_node(
            core.store,
            audit,
            run_id,
            spec.get("parent_id", ""),
            spec["name_en"],
            spec["name_ar"],
            now,
            description=spec.get("description", ""),
        )
        return node, 0
    plan = decision["split_plan"]
    created = taxonomy.split_leaf_node(
        core.store,
        audit,
        run_id,
        plan["parent_id"],
        plan["children"],
        plan["reassignments"],
        now,
    )
    return created[plan["new_entry_target_child"]], len(plan.get("reassignments") or [])


def _maybe_propose_rule(ctx: dict[str, Any], row: dict[str, Any], cat_id: str) -> str:
    core = ctx["core"]
    nodes = taxonomy.load_nodes(core.store)
    sugg = rules.detect_rule_suggestion(
        row,
        cat_id,
        ctx["transactions"],
        rules=ctx["rules"],
        open_proposals=ctx["open_proposals"],
        min_hits=ctx["guardrails"]["rule_suggest_min"],
        nodes_by_id=nodes,
    )
    if not sugg:
        return ""
    reason = (
        f"Always categorize {sugg['pattern']} under {sugg['target_path'] or cat_id} "
        f"({sugg['hits']} consistent entries)"
    )
    return proposals.save(core.store, "cat_rule_suggest", sugg, reason, "", ctx["now"])


def _write_tx_patch(ctx: dict[str, Any], row_key: Any, action: str, patch: dict[str, Any]) -> None:
    if ctx.get("dry_run") or not row_key:
        return
    if ctx.get("audit") is not None:
        ctx["audit"].write(ctx["run_id"], "transactions", row_key, action, patch, ctx["now"])
    else:
        ctx["core"].store.merge("transactions", row_key, patch)


def _join_preview_path(
    parent: dict[str, Any] | None,
    ar_part: str,
    en_part: str,
) -> dict[str, Any]:
    ar = policy.CATEGORY_SEP.join([parent["canonical"], ar_part]) if parent else ar_part
    en = policy.CATEGORY_SEP.join([parent["canonical_en"], en_part]) if parent else en_part
    return {"id": "", "canonical": ar, "canonical_en": en}


def _dry_run_split(nodes: dict[str, dict[str, Any]], decision: dict[str, Any]) -> dict[str, Any]:
    plan = decision.get("split_plan") or {}
    target_key = plan.get("new_entry_target_child")
    child = next((c for c in plan.get("children") or [] if c["key"] == target_key), {})
    return _join_preview_path(
        nodes.get(plan.get("parent_id") or ""), child.get("name_ar", ""), child.get("name_en", "")
    )


def _dry_run_node(nodes: dict[str, dict[str, Any]], decision: dict[str, Any]) -> dict[str, Any]:
    action = decision["action"]
    if action == "assign_existing":
        return taxonomy.resolve_node(nodes, decision.get("target_category_id")) or {
            "id": "",
            "canonical": "",
            "canonical_en": "",
        }
    if action == "create_category":
        spec = decision.get("new_category") or {}
        return _join_preview_path(
            nodes.get(spec.get("parent_id") or ""), spec.get("name_ar", ""), spec.get("name_en", "")
        )
    return _dry_run_split(nodes, decision)


def _resolve_commit_target(state: CategorizeState) -> dict[str, Any]:
    ctx = state["ctx"]
    rm = state.get("rule_match")
    if rm and rm.get("scope") == "exact":
        node = taxonomy.load_nodes(ctx["core"].store).get(rm["target_category_id"])
        cat_id, cat_ar, cat_en = (
            (node["id"], node["canonical"], node["canonical_en"])
            if node
            else (rm["target_category_id"], rm["target_path"], rm["target_path"])
        )
        return {
            "cat_id": cat_id,
            "cat_ar": cat_ar,
            "cat_en": cat_en,
            "source": "rule",
            "conf": 1.0,
            "reason": rm["reason"],
            "rule_id": rm["rule_id"],
            "action": "exact_rule",
            "split_count": 0,
        }
    decision = state["decision"]
    if ctx.get("dry_run"):
        node, split_count = _dry_run_node(ctx["nodes"], decision), 0
    else:
        node, split_count = _apply_decision_to_tree(
            ctx["core"], ctx["audit"], ctx["run_id"], decision, ctx["now"]
        )
    return {
        "cat_id": node["id"],
        "cat_ar": node["canonical"],
        "cat_en": node["canonical_en"],
        "source": "ai",
        "conf": float(decision.get("confidence") or 0.0),
        "reason": str(decision.get("reason") or "")[:240],
        "rule_id": rm["rule_id"] if rm else "",
        "action": decision["action"],
        "split_count": split_count,
    }


def commit(state: CategorizeState) -> dict[str, Any]:
    ctx, row = state["ctx"], state["row"]
    info = _resolve_commit_target(state)
    patch: dict[str, Any] = {
        "category_id": info["cat_id"],
        "category": info["cat_ar"],
        "category_source": info["source"],
        "category_confidence": info["conf"],
        "category_reason": info["reason"],
        "category_rule_id": info["rule_id"],
        "category_needs_review": False,
    }
    if info["source"] == "ai" and not row.get("category_ai_original_id") and info["cat_id"]:
        patch["category_ai_original_id"] = info["cat_id"]
    _write_tx_patch(ctx, row.get("RowKey"), "categorize", patch)
    rule_sugg = (
        _maybe_propose_rule(ctx, row, info["cat_id"])
        if (not ctx.get("dry_run") and info["source"] == "ai" and info["cat_id"])
        else ""
    )
    result = {
        "category_id": info["cat_id"],
        "category": info["cat_ar"],
        "category_en": info["cat_en"],
        "source": info["source"],
        "confidence": info["conf"],
        "reason": info["reason"],
        "action": info["action"],
        "needs_review": False,
        "split_count": info["split_count"],
        "proposal_id": "",
        "rule_suggestion_id": rule_sugg,
    }
    record_node_span(
        "commit", {"action": info["action"], "dry_run": bool(ctx.get("dry_run"))}, result
    )
    return {"result": result, "execution": [*state.get("execution", []), "commit"]}


def _save_split_proposal(ctx: dict[str, Any], decision: dict[str, Any]) -> str:
    plan = decision.get("split_plan")
    if decision.get("action") != "split_leaf" or not plan or ctx.get("dry_run"):
        return ""
    msg = (
        f"Split category with {len(plan.get('reassignments') or [])} entries: "
        f"{decision.get('reason') or ''}"
    )[:240]
    return proposals.save(
        ctx["core"].store, "cat_split", plan, msg, ctx.get("run_id") or "", ctx["now"]
    )


def _review_candidates(nodes: dict[str, dict[str, Any]], decision: dict[str, Any]) -> list[str]:
    cands = [c for c in (decision.get("candidate_category_ids") or []) if c in nodes][:3]
    if not cands and decision.get("target_category_id") in nodes:
        return [decision["target_category_id"]]
    return cands


def queue_review(state: CategorizeState) -> dict[str, Any]:
    ctx, row = state["ctx"], state["row"]
    decision = state.get("decision") or {}
    proposal_id = _save_split_proposal(ctx, decision)
    cands = _review_candidates(ctx["nodes"], decision)
    fallback_msg = "; ".join(state["violations"]) if state.get("violations") else "Needs review"
    patch = {
        "category_needs_review": True,
        "category_confidence": float(decision.get("confidence") or 0.0),
        "category_reason": str(decision.get("reason") or fallback_msg)[:240],
    }
    _write_tx_patch(ctx, row.get("RowKey"), "categorize_review", patch)
    result = {
        "category_id": "",
        "category": "",
        "category_en": "",
        "source": "",
        "confidence": patch["category_confidence"],
        "reason": patch["category_reason"],
        "action": decision.get("action") or "uncertain",
        "needs_review": True,
        "candidates": cands,
        "split_count": 0,
        "proposal_id": proposal_id,
        "rule_suggestion_id": "",
    }
    record_node_span("queue_review", {"action": result["action"]}, result)
    return {"result": result, "execution": [*state.get("execution", []), "queue_review"]}


def _resolve_or_create_line_node(
    store: Any,
    nodes: dict[str, dict[str, Any]],
    proposed: str,
    now: datetime,
) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]]]:
    node = taxonomy.resolve_node(nodes, proposed)
    if node:
        return node, nodes
    pid = ""
    current: dict[str, Any] | None = None
    for part in policy.category_parts(proposed):
        current = taxonomy.create_node(store, None, "", pid, part, part, now)
        pid = current["id"]
    return current, taxonomy.load_nodes(store)


def _apply_line_categories(
    store: Any,
    lines: list[dict[str, Any]],
    chosen: dict[str, str],
    now: datetime,
) -> bool:
    nodes = taxonomy.load_nodes(store)
    changed = False
    for line in lines:
        if line.get("category") or line.get("category_source") == "owner":
            continue
        proposed = (chosen.get(line["id"], "") or "").strip()
        if not proposed:
            continue
        node, nodes = _resolve_or_create_line_node(store, nodes, proposed, now)
        if node:
            line["category"], line["category_id"], line["category_source"] = (
                node["canonical"],
                node["id"],
                "ai",
            )
            changed = True
    return changed


def categorize_receipt_lines_v2(core: Any, row: dict[str, Any], *, now: datetime) -> str:
    """Classify uncategorized v2 receipt lines and ensure bilingual category_id links exist."""
    v2_raw = (
        rules._parse_json_dict(row.get("receipt"))
        if (core._categorize_lines and not usage.over_cap(core.store, now))
        else {}
    )
    if not v2_raw:
        return ""
    v2 = policy.receipt_v2(v2_raw)
    pending = [
        ln for ln in v2["lines"] if not ln.get("category") and ln.get("category_source") != "owner"
    ]
    if not pending:
        return ""
    merchant = v2.get("merchant") or ""
    examples = core.examples(f"{row.get('note', '')} {merchant}", only_matching=True)
    chosen = core._categorize_lines(lines=pending, examples=examples, merchant=merchant) or {}
    return (
        json.dumps(v2, ensure_ascii=False)
        if _apply_line_categories(core.store, v2["lines"], chosen, now)
        else ""
    )
