"""LangGraph categorization engine, dynamic leaf splitting, guardrail verifier, and NL taxonomy commands."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from functools import cache
from typing import Any, Literal, TypedDict
from uuid import uuid4

from pydantic import BaseModel, Field

from falousi import catrules, dates, policy, proposals, taxonomy, trace, usage
from falousi.audit import Audit
from falousi.store import time_key

DEFAULT_CONFIDENCE_THRESHOLD = 0.70
DEFAULT_MAX_AUTO_SPLIT = 15
DEFAULT_RULE_SUGGEST_MIN = 3
MAX_VERIFY_RETRIES = 1
CANDIDATE_LEAVES_LIMIT = 6
SIBLINGS_PER_LEAF = 12


class NewCategorySpec(BaseModel):
    parent_id: str = ""
    name_en: str = Field(min_length=1, max_length=40)
    name_ar: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=240)


class SplitChildSpec(BaseModel):
    key: str = Field(min_length=1, max_length=40)
    name_en: str = Field(min_length=1, max_length=40)
    name_ar: str = Field(min_length=1, max_length=40)


class EntryReassignment(BaseModel):
    row_key: str = Field(min_length=1, max_length=80)
    target_child: str = Field(min_length=1, max_length=40)
    reason: str = Field(default="", max_length=200)


class SplitPlan(BaseModel):
    parent_id: str = Field(min_length=1, max_length=80)
    children: list[SplitChildSpec] = Field(min_length=2, max_length=6)
    reassignments: list[EntryReassignment] = Field(default_factory=list)
    new_entry_target_child: str = Field(min_length=1, max_length=40)


class RuleSuggestionSpec(BaseModel):
    match_type: Literal["merchant", "keyword"]
    pattern: str = Field(min_length=1, max_length=80)
    scope: Literal["exact", "subtree"] = "exact"


class CategorizeDecision(BaseModel):
    action: Literal["assign_existing", "create_category", "split_leaf", "uncertain"]
    target_category_id: str = ""
    new_category: NewCategorySpec | None = None
    split_plan: SplitPlan | None = None
    candidate_category_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = Field(default="", max_length=240)
    suggest_rule: RuleSuggestionSpec | None = None


class CategoryCommandOp(BaseModel):
    op: Literal["promote", "reparent", "merge", "rename", "split", "delete", "pin"]
    target_id: str = Field(min_length=1, max_length=80)
    new_parent_id: str = ""
    into_id: str = ""
    name_en: str = ""
    name_ar: str = ""
    pin: bool | None = None
    children: list[SplitChildSpec] = Field(default_factory=list)


class CategoryCommandPlan(BaseModel):
    summary: str = Field(default="", max_length=240)
    operations: list[CategoryCommandOp] = Field(default_factory=list, max_length=10)


class CategorizeState(TypedDict, total=False):
    ctx: dict[str, Any]
    row: dict[str, Any]
    entry_features: dict[str, Any]
    rule_match: dict[str, Any] | None
    allowed_root_id: str
    evidence: dict[str, Any]
    decision: dict[str, Any]
    violations: list[str]
    verdict: str
    retries: int
    result: dict[str, Any]
    execution: list[str]


def guardrails_from_config(config):
    cfg = config or {}
    return {
        "confidence_threshold": float(cfg.get("cat_confidence_threshold") or DEFAULT_CONFIDENCE_THRESHOLD),
        "max_auto_split": int(cfg.get("cat_max_auto_split") or DEFAULT_MAX_AUTO_SPLIT),
        "rule_suggest_min": int(cfg.get("cat_rule_suggest_min") or DEFAULT_RULE_SUGGEST_MIN),
    }


def _bigrams(text):
    norm = policy.normalize(text or "")
    return {norm[i : i + 2] for i in range(max(0, len(norm) - 1))} if len(norm) >= 2 else set(norm.split())


def _text_similarity(a, b):
    ba, bb = _bigrams(a), _bigrams(b)
    if not ba or not bb:
        return 0.0
    return len(ba & bb) / len(ba | bb)


def _node_summary(node, counts):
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


def _record_node_span(name, input_data, output_data):
    with trace.step(name, "graph_node", input=input_data) as sp:
        sp.output = output_data


def _node_extract_context(state):
    row = state["row"]
    core = state["ctx"]["core"]
    items = core._receipt_item_names(row)[:10] if hasattr(core, "_receipt_item_names") else []
    features = {
        "row_key": row.get("RowKey", ""),
        "note": (row.get("note") or "").strip(),
        "merchant": (row.get("merchant") or "").strip(),
        "merchant_key": row.get("merchant_key") or policy.merchant_key(row.get("merchant") or ""),
        "kind": row.get("kind", "free"),
        "amount_pt": int(row.get("amount_pt") or 0),
        "items": items,
    }
    exec_log = [*state.get("execution", []), "extract_context"]
    _record_node_span("extract_context", {"row_key": features["row_key"]}, features)
    return {"entry_features": features, "execution": exec_log, "retries": 0, "violations": []}


def _node_match_rules(state):
    ctx = state["ctx"]
    row = state["row"]
    exec_log = [*state.get("execution", []), "match_rules"]
    if ctx.get("force_ai"):
        _record_node_span("match_rules", {"force_ai": True}, {"match": None})
        return {"rule_match": None, "allowed_root_id": "", "execution": exec_log}
    match = catrules.evaluate_rules(
        row,
        ctx["rules"],
        merchants=ctx["merchants"],
        lessons=ctx["lessons"],
        nodes_by_id=ctx["nodes"],
    )
    match_dict = (
        {
            "rule_id": match.rule_id,
            "scope": match.scope,
            "target_category_id": match.target_category_id,
            "target_path": match.target_path,
            "reason": match.reason,
        }
        if match
        else None
    )
    allowed_root = match.target_category_id if (match and match.scope == "subtree") else ""
    _record_node_span("match_rules", {"note": row.get("note", "")}, match_dict)
    return {"rule_match": match_dict, "allowed_root_id": allowed_root, "execution": exec_log}


def _route_after_rules(state):
    rm = state.get("rule_match")
    if rm and rm.get("scope") == "exact":
        return "exact_rule"
    return "needs_ai"


def _candidate_tree_nodes(nodes, allowed_root_id, counts):
    eligible = [
        n for n in nodes.values()
        if not allowed_root_id or taxonomy.is_descendant(nodes, n["id"], allowed_root_id)
    ]
    return [_node_summary(n, counts) for n in sorted(eligible, key=lambda x: x["canonical"])]


def _bucket_by_category(nodes, txs, allowed_root_id):
    by_cat = defaultdict(list)
    for tx in txs:
        cid = tx.get("category_id") or ""
        if cid in nodes and (not allowed_root_id or taxonomy.is_descendant(nodes, cid, allowed_root_id)):
            by_cat[cid].append({"row_key": tx["RowKey"], "note": tx.get("note", ""), "merchant": tx.get("merchant", ""), "amount_egp": round((tx.get("amount_pt") or 0) / 100, 2)})
    return by_cat


def _sibling_samples(nodes, txs, query, allowed_root_id):
    by_cat = _bucket_by_category(nodes, txs, allowed_root_id)
    scored = []
    for cid, entries in by_cat.items():
        node = nodes[cid]
        node_sim = _text_similarity(query, f"{node['canonical']} {node['canonical_en']}")
        entry_sims = (_text_similarity(query, f"{e['note']} {e['merchant']}") for e in entries[:15])
        scored.append((max([node_sim, *entry_sims]), len(entries), cid, entries[:SIBLINGS_PER_LEAF]))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    return {cid: entries for _, _, cid, entries in scored[:CANDIDATE_LEAVES_LIMIT]}


def _similar_entries_for_query(txs, feat):
    query = f"{feat['note']} {feat['merchant']} {' '.join(feat['items'])}".strip()
    ranked = sorted(
        (
            (_text_similarity(query, f"{tx.get('note', '')} {tx.get('merchant', '')}"), tx.get("category_source") == "owner", tx)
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


def _node_retrieve_evidence(state):
    ctx = state["ctx"]
    nodes, txs, feat = ctx["nodes"], ctx["transactions"], state["entry_features"]
    allowed_root = state.get("allowed_root_id") or ""
    counts = Counter(tx.get("category_id") for tx in txs if tx.get("category_id"))
    query = f"{feat['note']} {feat['merchant']} {' '.join(feat['items'])}".strip()
    evidence = {
        "tree": _candidate_tree_nodes(nodes, allowed_root, counts),
        "allowed_root": _node_summary(nodes[allowed_root], counts) if allowed_root in nodes else None,
        "pinned_nodes": [_node_summary(n, counts) for n in nodes.values() if n.get("pinned")],
        "similar_entries": _similar_entries_for_query(txs, feat),
        "leaf_siblings": _sibling_samples(nodes, txs, query, allowed_root),
    }
    exec_log = [*state.get("execution", []), "retrieve_evidence"]
    _record_node_span("retrieve_evidence", {"query": query, "allowed_root_id": allowed_root}, {"tree_nodes": len(evidence["tree"]), "similar": len(evidence["similar_entries"]), "sibling_buckets": len(evidence["leaf_siblings"])})
    return {"evidence": evidence, "execution": exec_log}


def _decision_from_string(raw, ctx):
    path = policy.category_path(raw.strip())
    if not path:
        return {"action": "uncertain", "confidence": 0.0, "reason": "empty"}
    nodes = ctx["nodes"]
    existing = taxonomy.resolve_node(nodes, path)
    if existing:
        return {"action": "assign_existing", "target_category_id": existing["id"], "confidence": 0.85, "reason": "suggested"}
    parts = policy.category_parts(path)
    parent_id = ""
    for depth in range(len(parts) - 1, 0, -1):
        parent_node = taxonomy.resolve_node(nodes, policy.CATEGORY_SEP.join(parts[:depth]))
        if parent_node:
            parent_id = parent_node["id"]
            rest = policy.CATEGORY_SEP.join(parts[depth:])
            return {"action": "create_category", "new_category": {"parent_id": parent_id, "name_en": rest, "name_ar": rest}, "confidence": 0.85, "reason": "suggested"}
    return {"action": "create_category", "new_category": {"parent_id": "", "name_en": path, "name_ar": path}, "confidence": 0.85, "reason": "suggested"}


def _invoke_decision_llm(core, payload, ctx):
    fn = getattr(core, "_categorize_decision", None) or core._categorize
    if not fn:
        return None
    try:
        raw = fn(payload)
    except TypeError:
        raw = fn(
            note=payload["entry"]["note"],
            examples=ctx.get("examples", ()),
            merchant=payload["entry"]["merchant"],
            kind=payload["entry"]["kind"],
            amount=round(payload["entry"]["amount_pt"] / 100, 2) if payload["entry"]["amount_pt"] else None,
            items=tuple(payload["entry"]["items"]),
        )
    if isinstance(raw, str):
        return _decision_from_string(raw, ctx)
    if isinstance(raw, BaseModel):
        return raw.model_dump()
    return raw if isinstance(raw, dict) else None


def _node_decide_action(state):
    ctx = state["ctx"]
    core = ctx["core"]
    now = ctx["now"]
    exec_log = [*state.get("execution", []), "decide_action"]
    if usage.over_cap(core.store, now):
        decision = {"action": "uncertain", "confidence": 0.0, "reason": "AI monthly cap reached"}
        _record_node_span("decide_action", {"capped": True}, decision)
        return {"decision": decision, "execution": exec_log}
    payload = {
        "entry": state["entry_features"],
        "allowed_root_id": state.get("allowed_root_id") or "",
        "evidence": state.get("evidence") or {},
        "violations": state.get("violations") or [],
    }
    raw = _invoke_decision_llm(core, payload, ctx) or {"action": "uncertain", "confidence": 0.0, "reason": "no model output"}
    try:
        validated = CategorizeDecision.model_validate(raw).model_dump()
    except Exception:  # noqa: BLE001
        validated = {"action": "uncertain", "confidence": 0.0, "reason": "invalid decision schema"}
    _record_node_span("decide_action", {"violations": payload["violations"], "retry": state.get("retries", 0)}, validated)
    return {"decision": validated, "execution": exec_log}


def _check_assign_action(decision, nodes, allowed_root):
    tid = decision.get("target_category_id") or ""
    node = taxonomy.resolve_node(nodes, tid)
    if not node:
        return ["target_category_id does not exist in the category tree"]
    if allowed_root and not taxonomy.is_descendant(nodes, node["id"], allowed_root):
        return [f"target_category_id {node['id']} must stay inside allowed_root {allowed_root}"]
    return []


def _subtree_allows(nodes, pid, allowed_root):
    return not allowed_root or pid == allowed_root or taxonomy.is_descendant(nodes, pid, allowed_root)


def _check_create_action(decision, nodes, allowed_root):
    spec = decision.get("new_category")
    if not spec:
        return ["new_category spec is required for create_category"]
    pid = spec.get("parent_id") or ""
    if pid and pid not in nodes:
        return [f"parent_id {pid} does not exist"]
    if not _subtree_allows(nodes, pid, allowed_root):
        return [f"new category parent {pid} must stay inside allowed_root {allowed_root}"]
    conflict = taxonomy.find_pinned_conflict(nodes, pid, spec.get("name_en", ""), spec.get("name_ar", ""))
    if conflict:
        return [f"cannot recreate pinned category '{conflict['canonical_en']}' ({conflict['id']}) under parent {pid or 'root'}"]
    return []


def _split_child_keys(plan):
    return {c["key"] for c in plan.get("children") or []}


def _check_split_action(decision, nodes, allowed_root, ctx):
    plan = decision.get("split_plan")
    if not plan:
        return [], False
    pid = plan.get("parent_id") or ""
    if pid not in nodes:
        return [f"split parent_id {pid} does not exist"], False
    if allowed_root and not taxonomy.is_descendant(nodes, pid, allowed_root):
        return [f"split parent_id {pid} must stay inside allowed_root {allowed_root}"], False
    if plan.get("new_entry_target_child") not in _split_child_keys(plan):
        return ["new_entry_target_child must match one of split_plan.children"], False
    oversized = len(plan.get("reassignments") or []) > ctx["guardrails"]["max_auto_split"]
    return [], oversized


def _compute_verdict(action, decision, violations, oversized, retries, threshold):
    if violations and retries < MAX_VERIFY_RETRIES:
        return "retry"
    low_conf = float(decision.get("confidence") or 0.0) < threshold
    return "propose" if (violations or action == "uncertain" or low_conf or oversized) else "valid"


def _node_verify_guardrails(state):
    ctx = state["ctx"]
    decision = state.get("decision") or {}
    action = decision.get("action") or "uncertain"
    allowed_root = state.get("allowed_root_id") or ""
    retries = int(state.get("retries") or 0)
    violations, oversized = [], False
    if action == "assign_existing":
        violations = _check_assign_action(decision, ctx["nodes"], allowed_root)
    elif action == "create_category":
        violations = _check_create_action(decision, ctx["nodes"], allowed_root)
    elif action == "split_leaf":
        violations, oversized = _check_split_action(decision, ctx["nodes"], allowed_root, ctx)
    verdict = _compute_verdict(action, decision, violations, oversized, retries, ctx["guardrails"]["confidence_threshold"])
    exec_log = [*state.get("execution", []), "verify_guardrails"]
    _record_node_span("verify_guardrails", {"action": action, "confidence": decision.get("confidence", 0)}, {"verdict": verdict, "violations": violations, "oversized": oversized})
    return {"violations": violations, "verdict": verdict, "retries": retries + (1 if verdict == "retry" else 0), "execution": exec_log}


def _route_after_verify(state):
    return state.get("verdict") or "propose"


def _apply_decision_to_tree(core, audit, run_id, decision, row, now):
    action = decision["action"]
    nodes = taxonomy.load_nodes(core.store)
    if action == "assign_existing":
        node = taxonomy.resolve_node(nodes, decision["target_category_id"])
        return node, 0
    if action == "create_category":
        spec = decision["new_category"]
        if policy.CATEGORY_SEP.strip() in spec["name_ar"] and not spec.get("parent_id"):
            node = taxonomy.ensure_path(core.store, spec["name_ar"], now, audit=audit, run_id=run_id)
            return node, 0
        node = taxonomy.create_node(core.store, audit, run_id, spec.get("parent_id", ""), spec["name_en"], spec["name_ar"], now, description=spec.get("description", ""))
        return node, 0
    plan = decision["split_plan"]
    created = taxonomy.split_leaf_node(core.store, audit, run_id, plan["parent_id"], plan["children"], plan["reassignments"], now)
    return created[plan["new_entry_target_child"]], len(plan.get("reassignments") or [])


def _maybe_propose_rule(ctx, row, cat_id):
    core = ctx["core"]
    nodes = taxonomy.load_nodes(core.store)
    sugg = catrules.detect_rule_suggestion(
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
    reason = f"Always categorize {sugg['pattern']} under {sugg['target_path'] or cat_id} ({sugg['hits']} consistent entries)"
    return proposals.save(core.store, "cat_rule_suggest", sugg, reason, "", ctx["now"])


def _write_tx_patch(ctx, row_key, action, patch):
    if ctx.get("dry_run") or not row_key:
        return
    if ctx.get("audit") is not None:
        ctx["audit"].write(ctx["run_id"], "transactions", row_key, action, patch, ctx["now"])
    else:
        ctx["core"].store.merge("transactions", row_key, patch)


def _join_preview_path(parent, ar_part, en_part):
    ar = policy.CATEGORY_SEP.join([parent["canonical"], ar_part]) if parent else ar_part
    en = policy.CATEGORY_SEP.join([parent["canonical_en"], en_part]) if parent else en_part
    return {"id": "", "canonical": ar, "canonical_en": en}


def _dry_run_split(nodes, decision):
    plan = decision.get("split_plan") or {}
    target_key = plan.get("new_entry_target_child")
    child = next((c for c in plan.get("children") or [] if c["key"] == target_key), {})
    return _join_preview_path(nodes.get(plan.get("parent_id") or ""), child.get("name_ar", ""), child.get("name_en", ""))


def _dry_run_node(nodes, decision):
    action = decision["action"]
    if action == "assign_existing":
        return taxonomy.resolve_node(nodes, decision.get("target_category_id")) or {"id": "", "canonical": "", "canonical_en": ""}
    if action == "create_category":
        spec = decision.get("new_category") or {}
        return _join_preview_path(nodes.get(spec.get("parent_id") or ""), spec.get("name_ar", ""), spec.get("name_en", ""))
    return _dry_run_split(nodes, decision)


def _resolve_commit_target(state):
    ctx = state["ctx"]
    rm = state.get("rule_match")
    if rm and rm.get("scope") == "exact":
        node = taxonomy.load_nodes(ctx["core"].store).get(rm["target_category_id"])
        cat_id, cat_ar, cat_en = (node["id"], node["canonical"], node["canonical_en"]) if node else (rm["target_category_id"], rm["target_path"], rm["target_path"])
        return {"cat_id": cat_id, "cat_ar": cat_ar, "cat_en": cat_en, "source": "rule", "conf": 1.0, "reason": rm["reason"], "rule_id": rm["rule_id"], "action": "exact_rule", "split_count": 0}
    decision = state["decision"]
    if ctx.get("dry_run"):
        node, split_count = _dry_run_node(ctx["nodes"], decision), 0
    else:
        node, split_count = _apply_decision_to_tree(ctx["core"], ctx["audit"], ctx["run_id"], decision, state["row"], ctx["now"])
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


def _node_commit(state):
    ctx, row = state["ctx"], state["row"]
    info = _resolve_commit_target(state)
    patch = {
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
    rule_sugg = _maybe_propose_rule(ctx, row, info["cat_id"]) if (not ctx.get("dry_run") and info["source"] == "ai" and info["cat_id"]) else ""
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
    _record_node_span("commit", {"action": info["action"], "dry_run": bool(ctx.get("dry_run"))}, result)
    return {"result": result, "execution": [*state.get("execution", []), "commit"]}


def _save_split_proposal(ctx, decision):
    plan = decision.get("split_plan")
    if decision.get("action") != "split_leaf" or not plan or ctx.get("dry_run"):
        return ""
    msg = f"Split category with {len(plan.get('reassignments') or [])} entries: {decision.get('reason') or ''}"[:240]
    return proposals.save(ctx["core"].store, "cat_split", plan, msg, ctx.get("run_id") or "", ctx["now"])


def _review_candidates(nodes, decision):
    cands = [c for c in (decision.get("candidate_category_ids") or []) if c in nodes][:3]
    if not cands and decision.get("target_category_id") in nodes:
        return [decision["target_category_id"]]
    return cands


def _node_queue_review(state):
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
    _record_node_span("queue_review", {"action": result["action"]}, result)
    return {"result": result, "execution": [*state.get("execution", []), "queue_review"]}


@cache
def _compile_graph():
    from langgraph.graph import END, START, StateGraph

    builder = StateGraph(CategorizeState)
    for name, fn in (
        ("extract_context", _node_extract_context),
        ("match_rules", _node_match_rules),
        ("retrieve_evidence", _node_retrieve_evidence),
        ("decide_action", _node_decide_action),
        ("verify_guardrails", _node_verify_guardrails),
        ("commit", _node_commit),
        ("queue_review", _node_queue_review),
    ):
        builder.add_node(name, fn)
    builder.add_edge(START, "extract_context")
    builder.add_edge("extract_context", "match_rules")
    builder.add_conditional_edges("match_rules", _route_after_rules, {"exact_rule": "commit", "needs_ai": "retrieve_evidence"})
    builder.add_edge("retrieve_evidence", "decide_action")
    builder.add_edge("decide_action", "verify_guardrails")
    builder.add_conditional_edges("verify_guardrails", _route_after_verify, {"retry": "decide_action", "valid": "commit", "propose": "queue_review"})
    builder.add_edge("commit", END)
    builder.add_edge("queue_review", END)
    return builder.compile()


def _extract_topology(compiled):
    drawable = compiled.get_graph()
    nodes = [
        {"id": nid, "label": nid.replace("_", " ").title(), "type": "boundary" if nid in ("__start__", "__end__") else "node"}
        for nid in drawable.nodes
    ]
    edges = [
        {
            "source": edge.source,
            "target": edge.target,
            "conditional": bool(getattr(edge, "conditional", False)),
            "label": str(getattr(edge, "data", "") or ""),
        }
        for edge in drawable.edges
    ]
    return {"nodes": nodes, "edges": edges}


def run_categorize_graph(core, row, *, now, dry_run=False, force_ai=False, audit=None, run_id=None):
    """Execute the LangGraph categorization pipeline for one row and emit trace graph metadata."""
    compiled = _compile_graph()
    topology = _extract_topology(compiled)
    config = core._config(create=False)
    nodes = taxonomy.load_nodes(core.store)
    txs = core.store.rows("transactions", "deleted eq false")
    rules = core.store.rows("catrules") if "catrules" in core.store.tables else []
    merchants = core.store.rows("merchants") if "merchants" in core.store.tables else []
    lessons = core.store.rows("lessons")
    open_props = core.store.rows("proposals", "status eq 'open'")
    query = f"{row.get('note') or ''} {row.get('merchant') or ''}".strip()
    examples = [] if force_ai else core.examples(query, only_matching=True)
    ctx = {
        "core": core,
        "now": now,
        "dry_run": dry_run,
        "force_ai": force_ai,
        "audit": audit,
        "run_id": run_id or time_key(dates.epoch_ms(now), uuid4().hex[:8]),
        "nodes": nodes,
        "transactions": txs,
        "rules": rules,
        "merchants": merchants,
        "lessons": lessons,
        "open_proposals": open_props,
        "examples": examples,
        "guardrails": guardrails_from_config(config),
    }
    with trace.step("categorize_graph", "graph", input={"row_key": row.get("RowKey", ""), "note": row.get("note", "")}) as sp:
        final = compiled.invoke({"ctx": ctx, "row": row, "execution": []})
        res = dict(final.get("result") or {})
        sp.fields["graph"] = topology | {"execution": final.get("execution", [])}
        sp.output = res
        return res


def categorize_batch(core, rows, *, now, dry_run=False, include_owner=False, force_ai=False):
    """Run LangGraph sequentially across rows inside one undoable Audit run."""
    run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
    audit = Audit(core.store)
    results = []
    changed = 0
    for row in rows:
        if not include_owner and row.get("category_source") == "owner":
            continue
        res = run_categorize_graph(core, row, now=now, dry_run=dry_run, force_ai=force_ai, audit=audit, run_id=run_id)
        results.append({"row_key": row["RowKey"], "note": row.get("note", "")} | res)
        if not res.get("needs_review") and (res.get("category_id") or res.get("category")):
            changed += 1
    return {
        "count": changed,
        "total": len(results),
        "dry_run": dry_run,
        "results": results,
        "undo": {"run_id": run_id, "changes": changed} if (changed and not dry_run) else None,
    }


def _resolve_or_create_line_node(store, nodes, proposed, now):
    node = taxonomy.resolve_node(nodes, proposed)
    if node:
        return node, nodes
    pid = ""
    for part in policy.category_parts(proposed):
        node = taxonomy.create_node(store, None, "", pid, part, part, now)
        pid = node["id"]
    return node, taxonomy.load_nodes(store)


def _apply_line_categories(store, lines, chosen, now):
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
            line["category"], line["category_id"], line["category_source"] = node["canonical"], node["id"], "ai"
            changed = True
    return changed


def categorize_receipt_lines_v2(core, row, *, now):
    """Classify uncategorized v2 receipt lines and ensure bilingual category_id links exist."""
    v2_raw = catrules._parse_json_dict(row.get("receipt")) if (core._categorize_lines and not usage.over_cap(core.store, now)) else {}
    if not v2_raw:
        return ""
    v2 = policy.receipt_v2(v2_raw)
    pending = [ln for ln in v2["lines"] if not ln.get("category") and ln.get("category_source") != "owner"]
    if not pending:
        return ""
    merchant = v2.get("merchant") or ""
    examples = core.examples(f"{row.get('note', '')} {merchant}", only_matching=True)
    chosen = core._categorize_lines(lines=pending, examples=examples, merchant=merchant) or {}
    return json.dumps(v2, ensure_ascii=False) if _apply_line_categories(core.store, v2["lines"], chosen, now) else ""


def _preview_reparent(op, node, nodes, subtree):
    parent = taxonomy.resolve_node(nodes, op.new_parent_id) if op.op == "reparent" else None
    prefix = f"{parent['canonical']} › " if parent else ""
    base_len = len(node["canonical"])
    return [{"id": nid, "before": nodes[nid]["canonical"], "after": prefix + node["name_ar"] + nodes[nid]["canonical"][base_len:]} for nid in subtree]


def _preview_merge(op, node, nodes, _subtree):
    tgt = taxonomy.resolve_node(nodes, op.into_id)
    return [{"id": node["id"], "before": node["canonical"], "after": tgt["canonical"]}] if tgt else []


def _preview_rename(op, node, _nodes, _subtree):
    prefix = f"{node['parent']} › " if node["parent"] else ""
    return [{"id": node["id"], "before": node["canonical"], "after": prefix + (op.name_ar or node["name_ar"])}]


def _preview_simple(after_label):
    return lambda _op, node, _nodes, _subtree: [{"id": node["id"], "before": node["canonical"], "after": after_label(node)}]


_PREVIEW_DISPATCH = {
    "promote": _preview_reparent,
    "reparent": _preview_reparent,
    "merge": _preview_merge,
    "rename": _preview_rename,
    "delete": _preview_simple(lambda _n: "(uncategorized)"),
    "pin": _preview_simple(lambda n: f"{n['canonical']} [pinned]"),
}


def _preview_op_changes(op, node, nodes, subtree):
    fn = _PREVIEW_DISPATCH.get(op.op)
    return fn(op, node, nodes, subtree) if fn else []


def _simulate_command_preview(ops, nodes, txs):
    affected, before_after, warnings = set(), [], []
    for op in ops:
        node = taxonomy.resolve_node(nodes, op.target_id)
        if not node:
            warnings.append(f"Unknown category: {op.target_id}")
            continue
        subtree = [nid for nid in nodes if taxonomy.is_descendant(nodes, nid, node["id"])]
        for tx in txs:
            if tx.get("category_id") in subtree or policy.in_category(tx.get("category", ""), node["canonical"]):
                affected.add(tx["RowKey"])
        before_after.extend(_preview_op_changes(op, node, nodes, subtree))
    return {"affected_entries": len(affected), "before_after": before_after, "warnings": warnings}


def _invoke_command_planner(core, instruction, nodes):
    payload = {
        "instruction": str(instruction or "")[:400],
        "tree": [_node_summary(n, {}) for n in sorted(nodes.values(), key=lambda x: x["canonical"])],
    }
    fn = getattr(core, "_plan_category_command", None) or core._tidy_categories
    if not fn:
        return None
    try:
        raw = fn(payload)
    except TypeError:
        raw = fn(tree=[(n["canonical"], 0) for n in nodes.values()])
    if isinstance(raw, BaseModel):
        return raw.model_dump()
    return raw if isinstance(raw, dict) else None


def preview_category_command(core, instruction, *, now):
    """Parse an owner NL taxonomy instruction and return a validated dry-run diff without mutating storage."""
    nodes = taxonomy.load_nodes(core.store)
    txs = core.store.rows("transactions", "deleted eq false")
    raw = _invoke_command_planner(core, instruction, nodes) or {"summary": "", "operations": []}
    plan = CategoryCommandPlan.model_validate(raw)
    sim = _simulate_command_preview(plan.operations, nodes, txs)
    return {
        "summary": plan.summary,
        "operations": [op.model_dump() for op in plan.operations],
        **sim,
    }


def _exec_move(core, audit, run_id, op, nodes, node, now):
    pin_flag = True if op.pin is None else op.pin
    parent = taxonomy.resolve_node(nodes, op.new_parent_id) if op.op == "reparent" else None
    taxonomy.move_node(core.store, audit, run_id, node["id"], parent["id"] if parent else "", pinned=pin_flag, now=now)


def _exec_merge(core, audit, run_id, op, nodes, node, now):
    tgt = taxonomy.resolve_node(nodes, op.into_id)
    if tgt:
        taxonomy.merge_nodes(core.store, audit, run_id, node["id"], tgt["id"], now=now)


def _exec_rename(core, audit, run_id, op, _nodes, node, now):
    pin_flag = op.pin if op.op == "rename" else (True if op.pin is None else op.pin)
    taxonomy.rename_node(core.store, audit, run_id, node["id"], name_en=op.name_en or None, name_ar=op.name_ar or None, pinned=pin_flag, now=now)


def _exec_delete(core, audit, run_id, _op, _nodes, node, now):
    taxonomy.delete_node(core.store, audit, run_id, node["id"], now=now)


_EXEC_DISPATCH = {
    "promote": _exec_move,
    "reparent": _exec_move,
    "merge": _exec_merge,
    "rename": _exec_rename,
    "pin": _exec_rename,
    "delete": _exec_delete,
}


def _execute_command_op(core, audit, run_id, op, nodes, node, now):
    fn = _EXEC_DISPATCH.get(op.op)
    if fn:
        fn(core, audit, run_id, op, nodes, node, now)


def apply_category_command(core, operations, *, now):
    """Execute validated taxonomy command operations inside a single undoable Audit run."""
    run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
    audit = Audit(core.store)
    applied = 0
    for raw_op in operations:
        op = CategoryCommandOp.model_validate(raw_op)
        nodes = taxonomy.load_nodes(core.store)
        node = taxonomy.resolve_node(nodes, op.target_id)
        if not node:
            continue
        _execute_command_op(core, audit, run_id, op, nodes, node, now)
        applied += 1
    core.bust_caches()
    return {"applied": applied, "undo": {"run_id": run_id, "changes": applied} if applied else None}


def _llm_structured(client, deployment, prompt, payload, response_format, timeout, on_usage=None):
    import openai

    try:
        completion = client.chat.completions.parse(
            model=deployment,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            response_format=response_format,
            timeout=timeout,
        )
    except (openai.OpenAIError, Exception):  # noqa: BLE001
        return None
    if on_usage:
        on_usage(completion.usage)
    parsed = completion.choices[0].message.parsed
    return parsed.model_dump() if parsed else None


_DECIDE_PROMPT = (
    "You are an Egyptian personal-finance taxonomy classifier.\n"
    "Decide how to categorize the entry below using the existing bilingual category tree, sibling entry examples, and pinned nodes.\n"
    "Actions:\n"
    "- assign_existing: pick an existing node's `id` (`target_category_id`).\n"
    "- create_category: create a clean new Arabic + English node (`new_category: {parent_id, name_en, name_ar, description}`).\n"
    "- split_leaf: when a leaf category holds mixed items (e.g. Coffee has cups and now beans arrive), split it into 2-4 sub-leaves and reassign the existing sibling entries (`reassignments` using exact `row_key`) plus `new_entry_target_child`.\n"
    "- uncertain: when the description is genuinely ambiguous; list up to 3 `candidate_category_ids` and set low confidence (<0.70).\n"
    "Rules:\n"
    "- If `allowed_root_id` is non-empty, you MUST stay inside that subtree.\n"
    "- NEVER create a duplicate sibling or recreate a pinned node under another parent.\n"
    "- If `violations` is non-empty, fix every listed violation."
)

_COMMAND_PROMPT = (
    "Translate the owner's category-tree instruction into exact operations over the given `tree` nodes.\n"
    "Each operation uses existing node IDs (`target_id`, `new_parent_id`, `into_id`) from `tree`.\n"
    "Examples: 'Make Coffee its own category' -> op='promote' on the Coffee node id with pin=true.\n"
    "'Move Tea under Drinks' -> op='reparent' target_id=Tea, new_parent_id=Drinks."
)


def llm_decide_category(client, deployment, payload, *, on_usage=None):
    """Closed Foundry LLM call returning CategorizeDecision dict or None."""
    return _llm_structured(client, deployment, _DECIDE_PROMPT, payload, CategorizeDecision, 25, on_usage=on_usage)


def llm_plan_category_command(client, deployment, payload, *, on_usage=None):
    """Closed Foundry LLM call translating an owner's NL taxonomy instruction into CategoryCommandPlan."""
    return _llm_structured(client, deployment, _COMMAND_PROMPT, payload, CategoryCommandPlan, 20, on_usage=on_usage)
