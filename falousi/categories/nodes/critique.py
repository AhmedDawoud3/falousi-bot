"""Guardrail verification and critique node."""

from __future__ import annotations

from typing import Any

from falousi import trace
from falousi.categories import taxonomy
from falousi.categories.state import MAX_VERIFY_RETRIES, CategorizeState


def _check_assign_action(
    decision: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
    allowed_root: str,
) -> list[str]:
    tid = decision.get("target_category_id") or ""
    node = taxonomy.resolve_node(nodes, tid)
    if not node:
        return ["target_category_id does not exist in the category tree"]
    if allowed_root and not taxonomy.is_descendant(nodes, node["id"], allowed_root):
        return [f"target_category_id {node['id']} must stay inside allowed_root {allowed_root}"]
    return []


def _subtree_allows(nodes: dict[str, dict[str, Any]], pid: str, allowed_root: str) -> bool:
    return (
        not allowed_root or pid == allowed_root or taxonomy.is_descendant(nodes, pid, allowed_root)
    )


def _check_create_action(
    decision: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
    allowed_root: str,
) -> list[str]:
    spec = decision.get("new_category")
    if not spec:
        return ["new_category spec is required for create_category"]
    pid = spec.get("parent_id") or ""
    if pid and pid not in nodes:
        return [f"parent_id {pid} does not exist"]
    if not _subtree_allows(nodes, pid, allowed_root):
        return [f"new category parent {pid} must stay inside allowed_root {allowed_root}"]
    conflict = taxonomy.find_pinned_conflict(
        nodes, pid, spec.get("name_en", ""), spec.get("name_ar", "")
    )
    if conflict:
        msg = (
            f"cannot recreate pinned category '{conflict['canonical_en']}' "
            f"({conflict['id']}) under parent {pid or 'root'}"
        )
        return [msg]
    return []


def _split_child_keys(plan: dict[str, Any]) -> set[str]:
    return {c["key"] for c in plan.get("children") or []}


def _check_split_action(
    decision: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
    allowed_root: str,
    ctx: dict[str, Any],
) -> tuple[list[str], bool]:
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


def _compute_verdict(
    action: str,
    decision: dict[str, Any],
    violations: list[str],
    oversized: bool,
    retries: int,
    threshold: float,
) -> str:
    if violations and retries < MAX_VERIFY_RETRIES:
        return "retry"
    low_conf = float(decision.get("confidence") or 0.0) < threshold
    return "propose" if (violations or action == "uncertain" or low_conf or oversized) else "valid"


def verify_guardrails(state: CategorizeState) -> dict[str, Any]:
    ctx = state["ctx"]
    decision = state.get("decision") or {}
    action = decision.get("action") or "uncertain"
    allowed_root = state.get("allowed_root_id") or ""
    retries = int(state.get("retries") or 0)
    exec_log = [*state.get("execution", []), "verify_guardrails"]
    with trace.graph_node(
        "verify_guardrails", {"action": action, "confidence": decision.get("confidence", 0)}
    ) as sp:
        violations: list[str] = []
        oversized = False
        if action == "assign_existing":
            violations = _check_assign_action(decision, ctx["nodes"], allowed_root)
        elif action == "create_category":
            violations = _check_create_action(decision, ctx["nodes"], allowed_root)
        elif action == "split_leaf":
            violations, oversized = _check_split_action(decision, ctx["nodes"], allowed_root, ctx)
        verdict = _compute_verdict(
            action,
            decision,
            violations,
            oversized,
            retries,
            ctx["guardrails"]["confidence_threshold"],
        )
        sp.output = {"verdict": verdict, "violations": violations, "oversized": oversized}
    return {
        "violations": violations,
        "verdict": verdict,
        "retries": retries + (1 if verdict == "retry" else 0),
        "execution": exec_log,
    }
